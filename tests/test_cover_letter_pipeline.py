from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.ai.ranker import description_hash_for_job
from jobfinder.cover_letter_pipeline import (
    clean_cover_letter_output_dir,
    compile_cover_letter_pdfs_for_profile,
    generate_cover_letters_for_profile,
)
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
from jobfinder.pdf_compiler import LOCKED_PDF_MESSAGE, LatexCompilationError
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


def test_clean_cover_letter_output_dir_removes_generated_files_only(tmp_path: Path) -> None:
    cover_root = tmp_path / "outputs" / "2026-05-24" / "cover_letters"
    profile_dir = cover_root / "data_analyst"
    profile_dir.mkdir(parents=True)
    generated_files = [
        profile_dir / "stale.tex",
        profile_dir / "stale.pdf",
        profile_dir / "stale.aux",
        profile_dir / "stale.log",
        profile_dir / "stale.out",
    ]
    for path in generated_files:
        path.write_text("generated", encoding="utf-8")
    keep_file = profile_dir / "notes.txt"
    keep_file.write_text("keep", encoding="utf-8")
    outside_file = tmp_path / "outside.tex"
    outside_file.write_text("outside", encoding="utf-8")

    summary = clean_cover_letter_output_dir("data_analyst", output_dir=cover_root)

    assert len(summary["files_removed"]) == len(generated_files)
    assert all(not path.exists() for path in generated_files)
    assert keep_file.exists()
    assert outside_file.exists()
    assert summary["errors"] == []


def test_clean_cover_letter_output_dir_preserves_tex_for_compile_cleanup(tmp_path: Path) -> None:
    cover_root = tmp_path / "outputs" / "2026-05-24" / "cover_letters"
    profile_dir = cover_root / "data_analyst"
    profile_dir.mkdir(parents=True)
    tex_path = profile_dir / "current.tex"
    pdf_path = profile_dir / "stale.pdf"
    aux_path = profile_dir / "stale.aux"
    tex_path.write_text("tex", encoding="utf-8")
    pdf_path.write_text("pdf", encoding="utf-8")
    aux_path.write_text("aux", encoding="utf-8")

    summary = clean_cover_letter_output_dir(
        "data_analyst",
        remove_tex=False,
        remove_pdf=True,
        remove_aux=True,
        output_dir=cover_root,
    )

    assert tex_path.exists()
    assert not pdf_path.exists()
    assert not aux_path.exists()
    assert len(summary["files_removed"]) == 2


def test_cover_letter_pipeline_clean_output_removes_stale_files_before_writing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    output_root = tmp_path / "outputs"
    today_dir = output_root / "2026-05-24"
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.OUTPUTS_DIR", output_root)
    monkeypatch.setattr("jobfinder.cover_letters.OUTPUTS_DIR", output_root)
    monkeypatch.setattr("jobfinder.cover_letters.date", _fixed_date())
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.date", _fixed_date())
    stale_path = today_dir / "cover_letters" / "data_analyst" / "stale.tex"
    stale_path.parent.mkdir(parents=True)
    stale_path.write_text("stale", encoding="utf-8")

    summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(),
        model="test-model",
        limit=1,
        clean_output=True,
    )

    assert summary["total_generated"] == 1
    assert not stale_path.exists()
    assert summary["cleanup"]["files_removed"] == [str(stale_path)]


def test_cover_letter_pipeline_respects_existing_tex_without_force(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    existing_tex = tmp_path / "existing.tex"
    existing_tex.write_text("stale content", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(existing_tex), session)
    monkeypatch.setattr("jobfinder.cover_letters.OUTPUTS_DIR", tmp_path / "outputs")

    summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_raising_client(),
        model="test-model",
        limit=1,
    )

    assert summary["total_candidates"] == 1
    assert summary["total_generated"] == 0
    assert summary["total_skipped_existing"] == 1
    assert existing_tex.read_text(encoding="utf-8") == "stale content"


def test_cover_letter_pipeline_force_regenerates_existing_tex_and_clears_pdf(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    session.commit()
    monkeypatch.setattr("jobfinder.cover_letters.OUTPUTS_DIR", tmp_path / "outputs")

    first_summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(),
        model="test-model",
        limit=1,
        force=True,
    )
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    original_tex_path = Path(match.cover_letter_tex_path or "")
    original_tex_path.write_text("stale content", encoding="utf-8")
    update_cover_letter_pdf_path(match.id, str(original_tex_path.with_suffix(".pdf")), session)

    second_summary = generate_cover_letters_for_profile(
        profile_id="data_analyst",
        session=session,
        client=_fake_client(opening="I am interested in the Data Analyst Intern role."),
        model="test-model",
        limit=1,
        force=True,
    )

    assert first_summary["total_generated"] == 1
    assert second_summary["total_generated"] == 1
    assert second_summary["total_regenerated"] == 1
    assert Path(match.cover_letter_tex_path or "") == original_tex_path
    assert "stale content" not in original_tex_path.read_text(encoding="utf-8")
    assert "I am interested in the Data Analyst Intern role." in original_tex_path.read_text(
        encoding="utf-8"
    )
    assert match.cover_letter_pdf_path is None


def test_get_ranked_jobs_for_cover_letters_excludes_weak_maybes_by_default(
    session: Session,
) -> None:
    low_priority = _insert_ranked_job(
        session,
        "Low Priority Maybe Data Analyst Intern",
        7.0,
        "low",
        "maybe",
    )
    low_score = _insert_ranked_job(
        session,
        "Low Score Maybe Data Analyst Intern",
        5.5,
        "medium",
        "maybe",
    )
    canada_warning = _insert_ranked_job(
        session,
        "Canada Maybe Data Analyst Intern",
        8.0,
        "medium",
        "maybe",
        warnings=["Canada-based role; candidate has U.S. work authorization."],
    )
    medium_maybe = _insert_ranked_job(
        session,
        "Medium Maybe Data Analyst Intern",
        6.5,
        "medium",
        "maybe",
    )
    apply_job = _insert_ranked_job(session, "Apply Data Analyst Intern", 6.0, "low", "apply")

    rows = get_ranked_jobs_for_cover_letters("data_analyst", session, limit=10)

    selected_ids = {job.id for job, _match in rows}
    assert medium_maybe.id in selected_ids
    assert apply_job.id in selected_ids
    assert low_priority.id not in selected_ids
    assert low_score.id not in selected_ids
    assert canada_warning.id not in selected_ids


def test_get_ranked_jobs_for_cover_letters_include_low_priority_override(
    session: Session,
) -> None:
    low_priority = _insert_ranked_job(
        session,
        "Low Priority Maybe Data Analyst Intern",
        7.0,
        "low",
        "maybe",
    )

    rows = get_ranked_jobs_for_cover_letters(
        "data_analyst",
        session,
        limit=10,
        include_low_priority=True,
    )

    assert [job.id for job, _match in rows] == [low_priority.id]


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
        lambda tex, compiler="pdflatex", force=False: tex.with_suffix(".pdf"),
    )

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 1
    assert summary["total_errors"] == 0
    assert summary["outputs"] == [str(tex_path.with_suffix(".pdf"))]
    assert match.cover_letter_pdf_path == str(tex_path.with_suffix(".pdf"))


def test_compile_cover_letter_pdfs_for_profile_skips_existing_pdf_without_force(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    tex_path = tmp_path / "cover.tex"
    pdf_path = tmp_path / "cover.pdf"
    tex_path.write_text("content", encoding="utf-8")
    pdf_path.write_text("old pdf", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    update_cover_letter_pdf_path(match.id, str(pdf_path), session)
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr(
        "jobfinder.cover_letter_pipeline.compile_tex_to_pdf",
        lambda _tex, compiler="pdflatex", force=False: pytest.fail(
            "existing PDF should be skipped"
        ),
    )

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 0
    assert summary["total_skipped_existing"] == 1
    assert match.cover_letter_pdf_path == str(pdf_path)


def test_compile_cover_letter_pdfs_for_profile_clean_output_preserves_tex_and_compiles(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    output_root = tmp_path / "outputs"
    profile_dir = output_root / "2026-05-24" / "cover_letters" / "data_analyst"
    profile_dir.mkdir(parents=True)
    tex_path = profile_dir / "current.tex"
    pdf_path = profile_dir / "current.pdf"
    aux_path = profile_dir / "current.aux"
    tex_path.write_text("content", encoding="utf-8")
    pdf_path.write_text("old pdf", encoding="utf-8")
    aux_path.write_text("aux", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    update_cover_letter_pdf_path(match.id, str(pdf_path), session)
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.OUTPUTS_DIR", output_root)
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.date", _fixed_date())
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr(
        "jobfinder.cover_letter_pipeline.compile_tex_to_pdf",
        lambda tex, compiler="pdflatex", force=False: tex.with_suffix(".pdf"),
    )

    summary = compile_cover_letter_pdfs_for_profile(
        "data_analyst",
        session,
        clean_output=True,
    )

    assert tex_path.exists()
    assert not aux_path.exists()
    assert summary["total_compiled"] == 1
    assert set(summary["cleanup"]["files_removed"]) == {str(pdf_path), str(aux_path)}
    assert match.cover_letter_pdf_path == str(pdf_path)


def test_compile_cover_letter_pdfs_for_profile_force_recompiles_existing_pdf(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    job = _insert_ranked_job(session, "Data Analyst Intern", 9.0, "high", "apply")
    match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == job.id))
    assert match is not None
    tex_path = tmp_path / "cover.tex"
    pdf_path = tmp_path / "cover.pdf"
    tex_path.write_text("content", encoding="utf-8")
    pdf_path.write_text("old pdf", encoding="utf-8")
    update_cover_letter_tex_path(match.id, str(tex_path), session)
    update_cover_letter_pdf_path(match.id, str(pdf_path), session)
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr(
        "jobfinder.cover_letter_pipeline.compile_tex_to_pdf",
        lambda tex, compiler="pdflatex", force=False: tex.with_suffix(".pdf"),
    )

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session, force=True)

    assert summary["total_candidates"] == 1
    assert summary["total_compiled"] == 1
    assert summary["total_recompiled"] == 1
    assert summary["total_skipped_existing"] == 0
    assert match.cover_letter_pdf_path == str(pdf_path)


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

    def fake_compile(tex: Path, compiler: str = "pdflatex", force: bool = False) -> Path:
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


def test_compile_cover_letter_pdfs_for_profile_records_locked_pdf_and_continues(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    first = _insert_ranked_job(session, "Locked Data Analyst Intern", 9.0, "high", "apply")
    second = _insert_ranked_job(session, "Open Data Analyst Intern", 8.0, "medium", "apply")
    first_match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == first.id))
    second_match = session.scalar(select(JobProfileMatch).where(JobProfileMatch.job_id == second.id))
    assert first_match is not None
    assert second_match is not None
    first_tex = tmp_path / "locked.tex"
    second_tex = tmp_path / "open.tex"
    first_tex.write_text("content", encoding="utf-8")
    second_tex.write_text("content", encoding="utf-8")
    update_cover_letter_tex_path(first_match.id, str(first_tex), session)
    update_cover_letter_tex_path(second_match.id, str(second_tex), session)

    def fake_compile(tex: Path, compiler: str = "pdflatex", force: bool = False) -> Path:
        if tex.name == "locked.tex":
            raise LatexCompilationError(LOCKED_PDF_MESSAGE)
        return tex.with_suffix(".pdf")

    monkeypatch.setattr("jobfinder.cover_letter_pipeline.find_latex_compiler", lambda _compiler: "pdflatex")
    monkeypatch.setattr("jobfinder.cover_letter_pipeline.compile_tex_to_pdf", fake_compile)

    summary = compile_cover_letter_pdfs_for_profile("data_analyst", session, force=True)

    assert summary["total_candidates"] == 2
    assert summary["total_compiled"] == 1
    assert summary["total_errors"] == 1
    assert LOCKED_PDF_MESSAGE in summary["errors"][0]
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
        lambda tex, compiler="pdflatex", force=False: tex.with_suffix(".pdf"),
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
    warnings: list[str] | None = None,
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
            "warnings": warnings or [],
        },
        session=session,
    )
    return job


def _fixed_date():
    class FixedDate:
        @classmethod
        def today(cls):
            from datetime import date as real_date

            return real_date(2026, 5, 24)

    return FixedDate


def _fake_client(opening: str = "I am applying for the Data Analyst Intern role."):
    cover = {
        "opening": opening,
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


def _raising_client():
    def parse(**_kwargs):
        raise AssertionError("cover generation should not be called")

    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )
