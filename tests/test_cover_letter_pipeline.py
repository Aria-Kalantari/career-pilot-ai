from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.ai.ranker import description_hash_for_job
from jobfinder.cover_letter_pipeline import generate_cover_letters_for_profile
from jobfinder.cover_letter_pipeline import compile_cover_letter_pdfs_for_profile
from jobfinder.db import (
    Base,
    Job,
    JobProfileMatch,
    get_ranked_jobs_for_cover_letters,
    insert_job_if_new,
    make_engine,
    update_job_eligibility,
    update_cover_letter_pdf_path,
    update_cover_letter_tex_path,
    upsert_job_profile_match,
)
from jobfinder.pdf_compiler import LatexCompilationError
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


def test_get_ranked_jobs_for_cover_letters_excludes_skips_and_sorts(
    session: Session,
) -> None:
    lower = _insert_ranked_job(session, "Lower Data Analyst Intern", 7.0, "high", "apply")
    skipped = _insert_ranked_job(session, "Skipped Data Analyst Intern", 10.0, "high", "skip")
    higher = _insert_ranked_job(session, "Higher Data Analyst Intern", 9.0, "medium", "maybe")
    session.commit()

    rows = get_ranked_jobs_for_cover_letters("data_analyst", session, limit=5)

    assert [job.id for job, _match in rows] == [higher.id, lower.id]
    assert skipped.id not in [job.id for job, _match in rows]


def test_cover_letter_pipeline_generates_tex_and_updates_db(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    session.commit()
    monkeypatch.setattr("jobfinder.cover_letters.OUTPUTS_DIR", tmp_path / "outputs")

    summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(),
        model="test-model",
        limit=1,
    )
    session.commit()

    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    assert summary["total_generated"] == 1
    assert summary["total_errors"] == 0
    assert match.cover_letter_tex_path
    assert Path(match.cover_letter_tex_path).exists()
    assert "data_analyst" in match.cover_letter_tex_path


def test_cover_letter_pipeline_handles_zero_ranked_jobs(session: Session) -> None:
    summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(),
        model="test-model",
        limit=1,
    )

    assert summary["total_candidates"] == 0
    assert summary["total_generated"] == 0
    assert summary["total_errors"] == 0


def test_cover_letter_pipeline_respects_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(session, "First Data Analyst Intern", 9.0, "high", "apply")
    _insert_ranked_job(session, "Second Data Analyst Intern", 8.0, "medium", "apply")
    session.commit()
    monkeypatch.setattr("jobfinder.cover_letters.OUTPUTS_DIR", tmp_path / "outputs")

    summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(),
        model="test-model",
        limit=1,
    )

    assert summary["total_candidates"] == 1
    assert summary["total_generated"] == 1


def test_update_cover_letter_pdf_path_updates_match_row(session: Session) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None

    update_cover_letter_pdf_path(match.id, "outputs/example.pdf", session)

    session.flush()
    assert match.cover_letter_pdf_path == "outputs/example.pdf"


def test_compile_cover_letter_pdfs_for_profile_compiles_existing_tex(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)

    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr(
        "jobfinder.cover_letter_pipeline.compile_tex_to_pdf",
        lambda tex, compiler="pdflatex": tex.with_suffix(".pdf"),
    )

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 1
    assert summary["total_errors"] == 0
    assert summary["outputs"] == [str(tex_path.with_suffix(".pdf"))]
    assert match.cover_letter_pdf_path == str(tex_path.with_suffix(".pdf"))


def test_compile_cover_letter_pdfs_for_profile_skips_missing_tex(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    update_cover_letter_tex_path(match.id, str(tmp_path / "missing.tex"), session)
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 0
    assert summary["total_errors"] == 1
    assert "does not exist" in summary["errors"][0]


def test_compile_cover_letter_pdfs_for_profile_continues_after_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    first = _insert_ranked_job(session, "First Data Analyst Intern", 9.0, "high", "apply")
    second = _insert_ranked_job(session, "Second Data Analyst Intern", 8.0, "medium", "apply")
    first_match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == first.id))
    second_match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == second.id))
    assert first_match is not None
    assert second_match is not None
    first_tex = tmp_path / "first.tex"
    second_tex = tmp_path / "second.tex"
    first_tex.write_text("content", encoding="utf-8")
    second_tex.write_text("content", encoding="utf-8")
    update_cover_letter_tex_path(first_match.id, str(first_tex), session)
    update_cover_letter_tex_path(second_match.id, str(second_tex), session)

    def fake_compile(tex: Path, compiler: str = "pdflatex") -> Path:
        if tex.name == "first.tex":
            raise LatexCompilationError("bad latex")
        return tex.with_suffix(".pdf")

    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.compile_tex_to_pdf", fake_compile)

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session)

    assert summary["total_candidates"] == 2
    assert summary["total_compiled"] == 1
    assert summary["total_errors"] == 1
    assert "bad latex" in summary["errors"][0]
    assert second_match.cover_letter_pdf_path == str(second_tex.with_suffix(".pdf"))


def test_compile_cover_letter_pdfs_for_profile_respects_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    first = _insert_ranked_job(session, "First Data Analyst Intern", 9.0, "high", "apply")
    second = _insert_ranked_job(session, "Second Data Analyst Intern", 8.0, "medium", "apply")
    for job in (first, second):
        match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
        assert match is not None
        tex_path = tmp_path / f"{job.id}.tex"
        tex_path.write_text("content", encoding="utf-8")
        update_cover_letter_tex_path(match.id, str(tex_path), session)

    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr(
        "jobfinder.cover_letter_pipeline.compile_tex_to_pdf",
        lambda tex, compiler="pdflatex": tex.with_suffix(".pdf"),
    )

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session, limit=1)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 1


def _insert_ranked_job(
    session: Session,
    title: str,
    score: float,
    priority: str,
    recommendation: str,
) -> Job:
    normalized_job = normalize_job(
        {
            "title": title,
            "company": "Acme",
            "location": "Dallas, TX",
            "url": f"https://example.com/jobs/{title.replace(' ', '-').casefold()}",
            "source": "test",
            "description": "Fall 2026 internship with SQL dashboards.",
        }
    )
    job_id, _ = insert_job_if_new(normalized_job, session)
    update_job_eligibility(job_id, evaluate_job_eligibility(normalized_job), session)
    job = session.get(Job, job_id)
    assert job is not None
    upsert_job_profile_match(
        job_id=job.id,
        profile_id="data_analyst",
        model="test-model",
        description_hash=description_hash_for_job(job),
        ranking={
            "fit_score": score,
            "base_fit_score": score,
            "final_fit_score": score,
            "apply_recommendation": recommendation,
            "priority": priority,
            "fit_reason": "Strong fit.",
            "matched_skills": ["SQL", "Python"],
            "missing_requirements": [],
            "resume_keywords_to_emphasize": ["analytics"],
            "cover_letter_angle": "Emphasize dashboards.",
            "location_advantage": False,
            "location_reason": "",
            "deep_technical_match": False,
            "deep_technical_match_reason": "",
            "degree_warning": "",
            "warnings": [],
        },
        session=session,
    )
    return job


def _fake_client():
    cover = {
        "opening": "I am applying for the Data Analyst Intern role.",
        "body_paragraph_1": "I have used SQL and Python in analytics projects.",
        "body_paragraph_2": "My projects connect to reporting and data quality.",
        "body_paragraph_3": "I can support a focused internship scope.",
        "closing": "Thank you for your consideration.",
        "key_skills_to_highlight": ["SQL", "Python"],
        "cautions": [],
    }
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=cover, content=None))]
    )
    parse = lambda **_kwargs: completion
    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )
