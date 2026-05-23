from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.ai.schemas import RankingResult
from jobfinder.db import (
    Base,
    Job,
    JobProfileMatch,
    insert_job_if_new,
    make_engine,
    update_job_eligibility,
)
from jobfinder.filtering import evaluate_job_eligibility
from jobfinder.normalize import normalize_job
from jobfinder.ranking_pipeline import rank_jobs_for_profile


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_ranking_pipeline_stores_job_profile_match(session: Session) -> None:
    _insert_job(session)

    summary = rank_jobs_for_profile("data_analyst", session, _fake_client(), "test-model")
    session.commit()

    assert summary["total_candidates"] == 1
    assert summary["total_ranked"] == 1
    assert summary["total_errors"] == 0
    match = session.scalar(select(JobProfileMatch))
    assert match is not None
    assert match.profile_id == "data_analyst"
    assert match.model == "test-model"
    assert match.final_fit_score == 9.0


def test_rerunning_ranking_does_not_duplicate_current_matches(session: Session) -> None:
    _insert_job(session)

    first_summary = rank_jobs_for_profile("data_analyst", session, _fake_client(), "test-model")
    session.commit()
    second_summary = rank_jobs_for_profile("data_analyst", session, _fake_client(), "test-model")
    session.commit()

    assert first_summary["total_ranked"] == 1
    assert second_summary["total_ranked"] == 0
    assert second_summary["total_skipped_cached"] == 1
    assert session.scalar(select(func.count()).select_from(JobProfileMatch)) == 1


def _fake_client():
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=_ranking_result(), content=None))]
    )
    parse = lambda **_kwargs: completion
    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )


def _ranking_result() -> RankingResult:
    return RankingResult(
        fit_score=9.0,
        apply_recommendation="apply",
        priority="high",
        fit_reason="Excellent data analyst fit.",
        matched_skills=["SQL", "Python"],
        missing_requirements=[],
        resume_keywords_to_emphasize=["dashboards"],
        cover_letter_angle="Emphasize analytics projects.",
        location_advantage=True,
        location_reason="Dallas role.",
        deep_technical_match=False,
        deep_technical_match_reason="",
        degree_warning="",
        warnings=[],
    )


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
