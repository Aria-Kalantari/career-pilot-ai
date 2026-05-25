from __future__ import annotations

import csv
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.ai.ranker import description_hash_for_job
from jobfinder.db import (
    Base,
    Job,
    JobProfileMatch,
    insert_job_if_new,
    make_engine,
    update_job_eligibility,
    update_cover_letter_pdf_path,
    update_cover_letter_tex_path,
    upsert_job_profile_match,
)
from jobfinder.exporters.csv_exporter import export_jobs_to_csv
from jobfinder.exporters.markdown_exporter import (
    export_near_misses_markdown,
    export_top_jobs_markdown,
)
from jobfinder.filtering import evaluate_job_eligibility
from jobfinder.normalize import normalize_job


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_profile_specific_csv_export_includes_ranking_fields(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    _insert_job(session, title="Unranked Data Science Intern", url="https://example.com/jobs/2")
    session.commit()
    output_path = tmp_path / "ranked.csv"

    count = export_jobs_to_csv(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
    )

    rows = _read_csv(output_path)
    assert count == 1
    assert rows[0]["id"] == str(job.id)
    assert rows[0]["profile_id"] == "data_analyst"
    assert rows[0]["final_fit_score"] == "8.0"
    assert rows[0]["matched_skills"] == "SQL; Python"
    assert rows[0]["warnings"] == "Check timing"


def test_ranked_exports_include_cover_letter_tex_path(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    match = session.query(JobProfileMatch).filter_by(job_id=job.id).one()
    tex_path = tmp_path / "outputs" / "2026-05-24" / "cover_letters" / "example.tex"
    tex_path.parent.mkdir(parents=True)
    tex_path.write_text("tex", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    session.commit()
    csv_path = tmp_path / "ranked.csv"
    md_path = tmp_path / "ranked.md"

    export_jobs_to_csv(session, csv_path, profile_id="data_analyst", ranked_only=True)
    export_top_jobs_markdown(session, md_path, profile_id="data_analyst", ranked_only=True)

    rows = _read_csv(csv_path)
    markdown = md_path.read_text(encoding="utf-8")
    assert rows[0]["cover_letter_tex_path"] == str(tex_path)
    assert f"Cover letter TEX: {tex_path}" in markdown


def test_ranked_exports_hide_cover_letter_paths_when_disabled(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    match = session.query(JobProfileMatch).filter_by(job_id=job.id).one()
    tex_path = tmp_path / "outputs" / "2026-05-24" / "cover_letters" / "example.tex"
    pdf_path = tmp_path / "outputs" / "2026-05-24" / "cover_letters" / "example.pdf"
    tex_path.parent.mkdir(parents=True)
    tex_path.write_text("tex", encoding="utf-8")
    pdf_path.write_text("pdf", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    update_cover_letter_pdf_path(match.id, str(pdf_path), session)
    session.commit()
    csv_path = tmp_path / "ranked.csv"
    md_path = tmp_path / "ranked.md"

    export_jobs_to_csv(
        session,
        csv_path,
        profile_id="data_analyst",
        ranked_only=True,
        include_cover_paths=False,
    )
    export_top_jobs_markdown(
        session,
        md_path,
        profile_id="data_analyst",
        ranked_only=True,
        include_cover_paths=False,
    )

    rows = _read_csv(csv_path)
    markdown = md_path.read_text(encoding="utf-8")
    assert rows[0]["cover_letter_tex_path"] == ""
    assert rows[0]["cover_letter_pdf_path"] == ""
    assert "Cover letter TEX:" not in markdown
    assert "Cover letter PDF:" not in markdown


def test_ranked_exports_include_cover_letter_pdf_path(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    match = session.query(JobProfileMatch).filter_by(job_id=job.id).one()
    pdf_path = tmp_path / "outputs" / "2026-05-24" / "cover_letters" / "example.pdf"
    pdf_path.parent.mkdir(parents=True)
    pdf_path.write_text("pdf", encoding="utf-8")
    update_cover_letter_pdf_path(match.id, str(pdf_path), session)
    session.commit()
    csv_path = tmp_path / "ranked.csv"
    md_path = tmp_path / "ranked.md"

    export_jobs_to_csv(session, csv_path, profile_id="data_analyst", ranked_only=True)
    export_top_jobs_markdown(session, md_path, profile_id="data_analyst", ranked_only=True)

    rows = _read_csv(csv_path)
    markdown = md_path.read_text(encoding="utf-8")
    assert rows[0]["cover_letter_pdf_path"] == str(pdf_path)
    assert f"Cover letter PDF: {pdf_path}" in markdown


def test_ranked_markdown_omits_missing_cover_letter_paths(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    match = session.query(JobProfileMatch).filter_by(job_id=job.id).one()
    update_cover_letter_tex_path(match.id, str(tmp_path / "missing.tex"), session)
    update_cover_letter_pdf_path(match.id, str(tmp_path / "missing.pdf"), session)
    session.commit()
    csv_path = tmp_path / "ranked.csv"
    md_path = tmp_path / "ranked.md"

    export_jobs_to_csv(session, csv_path, profile_id="data_analyst", ranked_only=True)
    export_top_jobs_markdown(session, md_path, profile_id="data_analyst", ranked_only=True)

    rows = _read_csv(csv_path)
    markdown = md_path.read_text(encoding="utf-8")
    assert rows[0]["cover_letter_tex_path"] == ""
    assert rows[0]["cover_letter_pdf_path"] == ""
    assert "Cover letter TEX:" not in markdown
    assert "Cover letter PDF:" not in markdown


def test_ranked_markdown_sorts_by_score_then_priority(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Lower Score Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
    )
    _insert_ranked_job(
        session,
        title="Medium Priority Data Analyst Intern",
        url="https://example.com/jobs/2",
        score=9.0,
        priority="medium",
    )
    _insert_ranked_job(
        session,
        title="High Priority Data Analyst Intern",
        url="https://example.com/jobs/3",
        score=9.0,
        priority="high",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 3
    assert content.index("High Priority Data Analyst Intern") < content.index(
        "Medium Priority Data Analyst Intern"
    )
    assert content.index("Medium Priority Data Analyst Intern") < content.index(
        "Lower Score Data Analyst Intern"
    )
    assert "Why it matches" in content
    assert "Warnings: Check timing" in content


def test_ranked_markdown_excludes_skip_recommendations_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Actionable Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
        recommendation="apply",
    )
    _insert_ranked_job(
        session,
        title="Skipped Generic LinkedIn Result",
        url="https://example.com/jobs/2",
        score=10.0,
        priority="low",
        recommendation="skip",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 1
    assert "Actionable Data Analyst Intern" in content
    assert "Skipped Generic LinkedIn Result" not in content


def test_ranked_markdown_can_include_skip_recommendations(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Skipped Generic LinkedIn Result",
        url="https://example.com/jobs/1",
        score=10.0,
        priority="low",
        recommendation="skip",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
        include_skips=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 1
    assert "Skipped Generic LinkedIn Result" in content
    assert "Recommendation: skip" in content


def test_all_profile_top_jobs_dedupes_same_url_and_selects_best_profile(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=7.0,
        priority="medium",
        profile_id="data_analyst",
    )
    _insert_profile_match(
        session,
        job,
        profile_id="data_science",
        score=9.0,
        priority="high",
        recommendation="apply",
    )
    _insert_profile_match(
        session,
        job,
        profile_id="ml_ai_eval",
        score=6.5,
        priority="medium",
        recommendation="maybe",
    )
    session.commit()
    output_path = tmp_path / "all-ranked.md"

    count = export_top_jobs_markdown(session, output_path, ranked_only=True)

    content = output_path.read_text(encoding="utf-8")
    assert count == 1
    assert content.count("Data Analyst Intern") == 1
    assert "Best profile: data_science" in content
    assert "Also matched: data_analyst, ml_ai_eval" in content


def test_low_priority_maybe_is_deprioritized_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="High Priority Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=8.0,
        priority="high",
        recommendation="apply",
    )
    _insert_ranked_job(
        session,
        title="Low Priority Maybe Data Analyst Intern",
        url="https://example.com/jobs/2",
        score=6.5,
        priority="low",
        recommendation="maybe",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
        limit=1,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 1
    assert "High Priority Data Analyst Intern" in content
    assert "Low Priority Maybe Data Analyst Intern" not in content


def test_location_mismatch_excluded_from_top_jobs_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="New York Data Analyst Intern",
        url="https://example.com/jobs/1",
        score=9.0,
        priority="high",
        recommendation="apply",
        location="New York, NY",
        description="On-site Fall 2026 internship using SQL dashboards.",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 0
    assert "No top actionable jobs found in this run." in content


def test_near_misses_include_maybe_jobs_at_min_score(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Data Science Intern",
        url="https://example.com/jobs/near-1",
        score=5.5,
        priority="medium",
        recommendation="maybe",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        min_score=5.0,
    )

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 1
    assert "Data Science Intern" in content
    assert "Recommendation: maybe" in content
    assert "Why it was not top actionable" in content


def test_near_misses_exclude_skip_jobs(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Skipped Data Science Intern",
        url="https://example.com/jobs/near-1",
        score=5.5,
        priority="low",
        recommendation="skip",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(session, output_path, profile_id="data_analyst")

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 0
    assert "No near-miss jobs found in this run." in content
    assert "Skipped Data Science Intern" not in content


def test_near_misses_exclude_jobs_already_shown_in_top_jobs(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Top Maybe Data Analyst Intern",
        url="https://example.com/jobs/top-maybe",
        score=6.5,
        priority="medium",
        recommendation="maybe",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(session, output_path, profile_id="data_analyst")

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 0
    assert "Top Maybe Data Analyst Intern" not in content


def test_near_misses_exclude_location_mismatch_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="New York Data Analyst Intern",
        url="https://example.com/jobs/near-ny",
        score=5.5,
        priority="medium",
        recommendation="maybe",
        location="New York, NY",
        description="On-site Fall 2026 internship using SQL dashboards.",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(session, output_path, profile_id="data_analyst")

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 0
    assert "New York Data Analyst Intern" not in content


def test_near_misses_can_include_location_mismatch_when_requested(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="New York Data Analyst Intern",
        url="https://example.com/jobs/near-ny",
        score=5.5,
        priority="medium",
        recommendation="maybe",
        location="New York, NY",
        description="On-site Fall 2026 internship using SQL dashboards.",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        include_location_mismatch=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 1
    assert "New York Data Analyst Intern" in content
    assert "Out-of-area or non-U.S. role without clear remote compatibility." in content


def test_near_misses_writes_placeholder_when_empty(
    tmp_path: Path,
    session: Session,
) -> None:
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(session, output_path, profile_id="data_analyst")

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 0
    assert "No near-miss jobs found in this run." in content


def test_near_misses_hide_cover_paths_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Science Intern",
        url="https://example.com/jobs/near-cover",
        score=5.5,
        priority="medium",
        recommendation="maybe",
    )
    match = session.query(JobProfileMatch).filter_by(job_id=job.id).one()
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("tex", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    session.commit()
    output_path = tmp_path / "near_misses.md"

    export_near_misses_markdown(session, output_path, profile_id="data_analyst")

    content = output_path.read_text(encoding="utf-8")
    assert "Cover letter TEX:" not in content


def test_all_profile_near_misses_dedupe_and_show_best_profile(
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(
        session,
        title="Data Science Intern",
        url="https://example.com/jobs/shared-near",
        score=5.2,
        priority="low",
        recommendation="maybe",
        profile_id="data_analyst",
    )
    _insert_profile_match(
        session,
        job,
        profile_id="data_science",
        score=5.8,
        priority="medium",
        recommendation="maybe",
    )
    _insert_profile_match(
        session,
        job,
        profile_id="ml_ai_eval",
        score=5.1,
        priority="low",
        recommendation="maybe",
    )
    session.commit()
    output_path = tmp_path / "near_misses.md"

    summary = export_near_misses_markdown(session, output_path)

    content = output_path.read_text(encoding="utf-8")
    assert summary["total_exported"] == 1
    assert content.count("Data Science Intern") == 1
    assert "Best profile: data_science" in content
    assert "Also matched: data_analyst, ml_ai_eval" in content


def test_ranked_markdown_writes_placeholder_when_all_ranked_jobs_are_skipped(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(
        session,
        title="Skipped Generic LinkedIn Result",
        url="https://example.com/jobs/1",
        score=10.0,
        priority="low",
        recommendation="skip",
    )
    session.commit()
    output_path = tmp_path / "ranked.md"

    count = export_top_jobs_markdown(
        session,
        output_path,
        profile_id="data_analyst",
        ranked_only=True,
    )

    content = output_path.read_text(encoding="utf-8")
    assert count == 0
    assert "No top actionable jobs found in this run." in content


def _insert_ranked_job(
    session: Session,
    *,
    title: str,
    url: str,
    score: float,
    priority: str,
    recommendation: str = "apply",
    profile_id: str = "data_analyst",
    location: str = "Dallas, TX",
    description: str = "Fall 2026 internship with SQL dashboards.",
) -> Job:
    job = _insert_job(session, title=title, url=url, location=location, description=description)
    _insert_profile_match(
        session,
        job,
        profile_id=profile_id,
        score=score,
        priority=priority,
        recommendation=recommendation,
    )
    return job


def _insert_profile_match(
    session: Session,
    job: Job,
    *,
    profile_id: str,
    score: float,
    priority: str,
    recommendation: str,
) -> None:
    upsert_job_profile_match(
        job_id=job.id,
        profile_id=profile_id,
        model="test-model",
        description_hash=description_hash_for_job(job),
        ranking={
            "fit_score": score,
            "apply_recommendation": recommendation,
            "priority": priority,
            "fit_reason": "Strong match.",
            "matched_skills": ["SQL", "Python"],
            "missing_requirements": [],
            "resume_keywords_to_emphasize": ["analytics"],
            "cover_letter_angle": "Emphasize dashboards.",
            "location_advantage": False,
            "location_reason": "",
            "deep_technical_match": False,
            "deep_technical_match_reason": "",
            "degree_warning": "",
            "warnings": ["Check timing"],
        },
        session=session,
    )


def _insert_job(
    session: Session,
    *,
    title: str,
    url: str,
    location: str = "Dallas, TX",
    description: str = "Fall 2026 internship with SQL dashboards.",
) -> Job:
    normalized_job = normalize_job(
        {
            "title": title,
            "company": "Acme",
            "location": location,
            "url": url,
            "source": "test",
            "description": description,
        }
    )
    job_id, _ = insert_job_if_new(normalized_job, session)
    update_job_eligibility(job_id, evaluate_job_eligibility(normalized_job), session)
    job = session.get(Job, job_id)
    assert job is not None
    return job


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as csv_file:
        return list(csv.DictReader(csv_file))
