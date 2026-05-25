from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.ai.ranker import description_hash_for_job
from jobfinder.db import Base, Job, insert_job_if_new, make_engine, update_job_eligibility, upsert_job_profile_match
from jobfinder.filtering import evaluate_job_eligibility
from jobfinder.normalize import normalize_job
from jobfinder.orchestrator import run_profile_collection


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_orchestrator_runs_handshake_only_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_handshake_csv_to_db",
        lambda _directory, _session: _summary(raw_found=2, new=1, duplicates=1),
    )

    summary = run_profile_collection(
        session=session,
        api_key=None,
        include_handshake=True,
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        output_date=date(2026, 5, 2),
    )

    assert summary["run_date"] == "2026-05-02"
    assert summary["collectors_run"] == ["handshake_csv"]
    assert summary["totals"]["total_raw_found"] == 2
    assert summary["totals"]["total_new_inserted"] == 1
    assert summary["totals"]["total_duplicates"] == 1
    assert summary["totals"]["total_errors"] == 0
    assert Path(summary["outputs"]["latest_jobs_csv"]).exists()
    assert Path(summary["outputs"]["latest_top_jobs_md"]).exists()
    assert Path(summary["outputs"]["latest_run_summary_json"]).exists()


def test_orchestrator_requires_api_key_when_serpapi_enabled(
    session: Session,
) -> None:
    with pytest.raises(ValueError, match="SERPAPI_API_KEY"):
        run_profile_collection(
            session=session,
            api_key=None,
            include_handshake=False,
            include_serpapi_google_jobs=True,
            include_serpapi_linkedin_public=False,
        )


def test_orchestrator_all_profiles_uses_available_profiles(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    seen_profiles: list[str | None] = []
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_google_jobs_to_db",
        lambda _api_key, _config, _session, profile_id=None, max_raw=None: (
            seen_profiles.append(profile_id) or _summary()
        ),
    )

    summary = run_profile_collection(
        session=session,
        api_key="key",
        all_profiles=True,
        include_serpapi_google_jobs=True,
        include_serpapi_linkedin_public=False,
        output_date=date(2026, 5, 2),
    )

    assert seen_profiles == ["data_analyst", "data_science", "ml_ai_eval"]
    assert summary["profiles_run"] == ["data_analyst", "data_science", "ml_ai_eval"]
    assert set(summary["per_profile"]) == {"data_analyst", "data_science", "ml_ai_eval"}


def test_orchestrator_profile_list_runs_only_selected_profiles(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    seen_profiles: list[str | None] = []
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_google_jobs_to_db",
        lambda _api_key, _config, _session, profile_id=None, max_raw=None: (
            seen_profiles.append(profile_id) or _summary(raw_found=1, new=1, eligible=1)
        ),
    )

    summary = run_profile_collection(
        session=session,
        api_key="key",
        profiles=["data_analyst", "data_science"],
        include_serpapi_google_jobs=True,
        include_serpapi_linkedin_public=False,
        output_date=date(2026, 5, 2),
    )

    assert seen_profiles == ["data_analyst", "data_science"]
    assert summary["profiles_run"] == ["data_analyst", "data_science"]
    assert summary["totals"]["total_raw_found"] == 2
    assert summary["totals"]["total_new_inserted"] == 2
    assert summary["totals"]["total_eligible"] == 2


def test_orchestrator_aggregates_totals_and_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_google_jobs_to_db",
        lambda *_args, **_kwargs: _summary(raw_found=3, new=2, duplicates=1, eligible=1),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_linkedin_public_to_db",
        lambda *_args, **_kwargs: _summary(raw_found=2, new=1, maybe=1, errors=["one"]),
    )

    summary = run_profile_collection(
        session=session,
        api_key="key",
        profiles=["data_analyst"],
        include_serpapi_google_jobs=True,
        include_serpapi_linkedin_public=True,
        output_date=date(2026, 5, 2),
    )

    assert summary["totals"]["total_raw_found"] == 5
    assert summary["totals"]["total_new_inserted"] == 3
    assert summary["totals"]["total_duplicates"] == 1
    assert summary["totals"]["total_eligible"] == 1
    assert summary["totals"]["total_maybe"] == 1
    assert summary["totals"]["total_errors"] == 1


def test_orchestrator_aggregates_location_quality_counters(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_google_jobs_to_db",
        lambda *_args, **_kwargs: _summary(
            raw_found=3,
            new=3,
            eligible=1,
            quality={
                "total_remote_us": 1,
                "total_dfw_local": 1,
                "total_us_out_of_area": 1,
                "total_location_mismatch_filtered_or_deprioritized": 1,
            },
        ),
    )

    summary = run_profile_collection(
        session=session,
        api_key="key",
        profiles=["data_analyst"],
        include_serpapi_google_jobs=True,
        include_serpapi_linkedin_public=False,
        output_date=date(2026, 5, 2),
    )

    assert summary["totals"]["total_remote_us"] == 1
    assert summary["totals"]["total_dfw_local"] == 1
    assert summary["totals"]["total_us_out_of_area"] == 1
    assert summary["totals"]["total_location_mismatch_filtered_or_deprioritized"] == 1


def test_orchestrator_handles_zero_job_collectors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.collect_serpapi_google_jobs_to_db",
        lambda *_args, **_kwargs: _summary(),
    )

    summary = run_profile_collection(
        session=session,
        api_key="key",
        include_serpapi_google_jobs=True,
        include_serpapi_linkedin_public=False,
        output_date=date(2026, 5, 2),
    )

    assert summary["totals"]["total_raw_found"] == 0
    assert summary["totals"]["total_new_inserted"] == 0
    assert Path(summary["outputs"]["run_summary_json"]).exists()


def test_orchestrator_rank_writes_ranked_exports(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(session)
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator._run_rankings",
        lambda **kwargs: _fake_ranking_summary(kwargs["session"]),
    )

    summary = run_profile_collection(
        session=session,
        api_key=None,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="test-model",
        output_date=date(2026, 5, 2),
    )

    csv_content = Path(summary["outputs"]["latest_jobs_csv"]).read_text(encoding="utf-8")
    markdown_content = Path(summary["outputs"]["latest_top_jobs_md"]).read_text(encoding="utf-8")

    assert summary["ranking"]["total_ranked"] == 1
    assert "final_fit_score" in csv_content
    assert "9.0" in csv_content
    assert "Why it matches" in markdown_content
    assert "Profile: data_analyst" in markdown_content
    assert Path(summary["outputs"]["latest_near_misses_md"]).exists()
    assert summary["near_misses"]["enabled"] is True
    assert summary["exports"]["near_misses_md_path"].endswith("near_misses.md")


def test_orchestrator_rank_writes_near_misses_by_default(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator._run_rankings",
        lambda **kwargs: _fake_ranking_summary(kwargs["session"]),
    )

    def fake_near_misses(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "total_candidates_considered": 2,
            "total_exported": 1,
            "min_score": kwargs["min_score"],
            "limit": kwargs["limit"],
            "path": str(args[1]),
        }

    monkeypatch.setattr("jobfinder.orchestrator.export_near_misses_markdown", fake_near_misses)
    _insert_job(session)

    summary = run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="test-model",
        near_misses_limit=7,
        near_misses_min_score=5.5,
        output_date=date(2026, 5, 2),
    )

    assert captured["limit"] == 7
    assert captured["min_score"] == 5.5
    assert captured["include_cover_paths"] is False
    assert summary["near_misses"]["enabled"] is True
    assert summary["near_misses"]["total_exported"] == 1


def test_orchestrator_can_disable_near_misses(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    def fail_near_misses(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("near misses export should not run")

    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr("jobfinder.orchestrator.export_near_misses_markdown", fail_near_misses)
    monkeypatch.setattr(
        "jobfinder.orchestrator._run_rankings",
        lambda **kwargs: _fake_ranking_summary(kwargs["session"]),
    )
    _insert_job(session)

    summary = run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="test-model",
        export_near_misses=False,
        output_date=date(2026, 5, 2),
    )

    assert summary["near_misses"] == {"enabled": False}


def test_orchestrator_runs_rank_cover_pdf_before_exports(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    order: list[str] = []
    _insert_job(session)
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.rank_jobs_for_profile",
        lambda profile_id, **_kwargs: order.append(f"rank:{profile_id}") or _ranking_summary(),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.generate_cover_letters_for_profile",
        lambda profile_id, **_kwargs: order.append(f"cover:{profile_id}") or _cover_summary(),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.compile_cover_letter_pdfs_for_profile",
        lambda profile_id, **_kwargs: order.append(f"pdf:{profile_id}") or _pdf_summary(),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_jobs_to_csv",
        lambda *_args, **_kwargs: order.append("csv") or 1,
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_top_jobs_markdown",
        lambda *_args, **_kwargs: order.append("markdown") or 1,
    )

    summary = run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="rank-model",
        cover_letters=True,
        cover_client=object(),
        cover_model="cover-model",
        compile_pdfs=True,
        compiler="pdflatex",
        output_date=date(2026, 5, 2),
    )

    assert order == ["rank:data_analyst", "cover:data_analyst", "pdf:data_analyst", "csv", "csv", "markdown", "markdown"]
    assert summary["ranking"]["enabled"] is True
    assert summary["cover_letters"]["total_generated"] == 1
    assert summary["pdfs"]["total_compiled"] == 1


def test_orchestrator_records_profile_stage_errors_and_still_exports(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    order: list[str] = []
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.generate_cover_letters_for_profile",
        lambda profile_id, **_kwargs: (
            (_ for _ in ()).throw(RuntimeError("cover failed"))
            if profile_id == "data_analyst"
            else _cover_summary()
        ),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.compile_cover_letter_pdfs_for_profile",
        lambda profile_id, **_kwargs: (
            (_ for _ in ()).throw(RuntimeError("pdf failed"))
            if profile_id == "data_analyst"
            else _pdf_summary()
        ),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_jobs_to_csv",
        lambda *_args, **_kwargs: order.append("csv") or 1,
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_top_jobs_markdown",
        lambda *_args, **_kwargs: order.append("markdown") or 1,
    )

    summary = run_profile_collection(
        session=session,
        profiles=["data_analyst", "data_science"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        cover_letters=True,
        cover_client=object(),
        cover_model="cover-model",
        compile_pdfs=True,
        compiler="pdflatex",
        output_date=date(2026, 5, 2),
    )

    assert summary["cover_letters"]["total_errors"] == 1
    assert summary["cover_letters"]["total_generated"] == 1
    assert "data_analyst: cover failed" in summary["cover_letters"]["errors"]
    assert summary["pdfs"]["total_errors"] == 1
    assert summary["pdfs"]["total_compiled"] == 1
    assert "data_analyst: pdf failed" in summary["pdfs"]["errors"]
    assert order == ["csv", "csv", "markdown", "markdown"]


def test_orchestrator_ranking_failure_does_not_stop_later_profiles(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    seen_profiles: list[str] = []
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")

    def fake_rank(profile_id: str, **_kwargs: Any) -> dict[str, Any]:
        seen_profiles.append(profile_id)
        if profile_id == "data_analyst":
            raise RuntimeError("rank failed")
        return _ranking_summary()

    monkeypatch.setattr("jobfinder.orchestrator.rank_jobs_for_profile", fake_rank)

    summary = run_profile_collection(
        session=session,
        profiles=["data_analyst", "data_science"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="rank-model",
        output_date=date(2026, 5, 2),
    )

    assert seen_profiles == ["data_analyst", "data_science"]
    assert summary["ranking"]["total_ranked"] == 1
    assert summary["ranking"]["total_ranking_errors"] == 1
    assert "data_analyst: rank failed" in summary["ranking"]["errors"]
    assert Path(summary["outputs"]["latest_jobs_csv"]).exists()
    assert Path(summary["outputs"]["latest_top_jobs_md"]).exists()


def test_orchestrator_passes_clean_and_force_options_to_cover_and_pdf(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.generate_cover_letters_for_profile",
        lambda **kwargs: captured.setdefault("cover", kwargs) or _cover_summary(),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.compile_cover_letter_pdfs_for_profile",
        lambda **kwargs: captured.setdefault("pdf", kwargs) or _pdf_summary(),
    )

    run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        cover_letters=True,
        cover_client=object(),
        cover_model="cover-model",
        compile_pdfs=True,
        compiler="xelatex",
        cover_letter_limit_per_profile=2,
        cover_letter_min_score=7.0,
        include_low_priority_cover_letters=True,
        clean_output=True,
        force_cover_letters=True,
        force_pdfs=True,
        output_date=date(2026, 5, 2),
    )

    assert captured["cover"]["limit"] == 2
    assert captured["cover"]["min_score"] == 7.0
    assert captured["cover"]["include_low_priority"] is True
    assert captured["cover"]["clean_output"] is True
    assert captured["cover"]["force"] is True
    assert captured["pdf"]["compiler"] == "xelatex"
    assert captured["pdf"]["limit"] == 2
    assert captured["pdf"]["clean_output"] is True
    assert captured["pdf"]["force"] is True


def test_orchestrator_hides_cover_paths_when_cover_letters_not_requested(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    captured: dict[str, list[bool]] = {"csv": [], "markdown": []}
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_jobs_to_csv",
        lambda *_args, **kwargs: captured["csv"].append(kwargs["include_cover_paths"]) or 1,
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_top_jobs_markdown",
        lambda *_args, **kwargs: captured["markdown"].append(kwargs["include_cover_paths"]) or 1,
    )

    run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        rank=True,
        rank_client=object(),
        rank_model="rank-model",
        output_date=date(2026, 5, 2),
    )

    assert captured["csv"] == [False, False]
    assert captured["markdown"] == [False, False]


def test_orchestrator_shows_cover_paths_when_cover_letters_requested(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    session: Session,
) -> None:
    captured: dict[str, list[bool]] = {"csv": [], "markdown": []}
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(
        "jobfinder.orchestrator.generate_cover_letters_for_profile",
        lambda **_kwargs: _cover_summary(),
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_jobs_to_csv",
        lambda *_args, **kwargs: captured["csv"].append(kwargs["include_cover_paths"]) or 1,
    )
    monkeypatch.setattr(
        "jobfinder.orchestrator.export_top_jobs_markdown",
        lambda *_args, **kwargs: captured["markdown"].append(kwargs["include_cover_paths"]) or 1,
    )

    run_profile_collection(
        session=session,
        profiles=["data_analyst"],
        include_serpapi_google_jobs=False,
        include_serpapi_linkedin_public=False,
        cover_letters=True,
        cover_client=object(),
        cover_model="cover-model",
        output_date=date(2026, 5, 2),
    )

    assert captured["csv"] == [True, True]
    assert captured["markdown"] == [True, True]


def _summary(
    *,
    raw_found: int = 0,
    new: int = 0,
    duplicates: int = 0,
    eligible: int = 0,
    maybe: int = 0,
    skipped: int = 0,
    errors: list[str] | None = None,
    quality: dict[str, int] | None = None,
) -> dict[str, Any]:
    summary = {
        "total_raw_found": raw_found,
        "total_raw_inserted": raw_found,
        "total_normalized": new + duplicates + eligible + maybe + skipped,
        "total_new_inserted": new,
        "total_duplicates": duplicates,
        "total_eligible": eligible,
        "total_maybe": maybe,
        "total_skipped": skipped,
        "errors": errors or [],
    }
    summary.update(quality or {})
    return summary


def _ranking_summary(errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "profile_id": "data_analyst",
        "model": "rank-model",
        "total_candidates": 1,
        "total_ranked": 1,
        "total_skipped_cached": 0,
        "total_errors": len(errors or []),
        "errors": errors or [],
    }


def _cover_summary(errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "profile_id": "data_analyst",
        "model": "cover-model",
        "total_candidates": 1,
        "total_generated": 1 if not errors else 0,
        "total_errors": len(errors or []),
        "outputs": ["outputs/2026-05-02/cover_letters/data_analyst/example.tex"],
        "errors": errors or [],
    }


def _pdf_summary(errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "profile_id": "data_analyst",
        "compiler": "pdflatex",
        "total_candidates": 1,
        "total_compiled": 1 if not errors else 0,
        "total_errors": len(errors or []),
        "outputs": ["outputs/2026-05-02/cover_letters/data_analyst/example.pdf"],
        "errors": errors or [],
    }


def _fake_ranking_summary(session: Session) -> dict[str, Any]:
    job = session.scalar(select(Job))
    assert job is not None
    upsert_job_profile_match(
        job_id=job.id,
        profile_id="data_analyst",
        model="test-model",
        description_hash=description_hash_for_job(job),
        ranking={
            "fit_score": 9.0,
            "apply_recommendation": "apply",
            "priority": "high",
            "fit_reason": "Strong profile fit.",
            "matched_skills": ["SQL"],
            "missing_requirements": [],
            "resume_keywords_to_emphasize": ["analytics"],
            "cover_letter_angle": "Emphasize analytics.",
            "location_advantage": False,
            "location_reason": "",
            "deep_technical_match": False,
            "deep_technical_match_reason": "",
            "degree_warning": "",
            "warnings": [],
        },
        session=session,
    )
    return {
        "model": "test-model",
        "profiles": {"data_analyst": {"total_ranked": 1}},
        "total_candidates": 1,
        "total_ranked": 1,
        "total_skipped_cached": 0,
        "total_errors": 0,
    }


def _insert_job(session: Session) -> Job:
    normalized_job = normalize_job(
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/jobs/1",
            "source": "test",
            "description": "Fall 2026 internship with SQL dashboards.",
        }
    )
    job_id, _ = insert_job_if_new(normalized_job, session)
    update_job_eligibility(job_id, evaluate_job_eligibility(normalized_job), session)
    job = session.get(Job, job_id)
    assert job is not None
    return job
