from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import Base, Job, JobProfileSource, RawJob, make_engine
from jobfinder.pipeline import (
    collect_serpapi_google_jobs_to_db,
    collect_serpapi_linkedin_public_to_db,
)


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


class FakeGoogleJobsCollector:
    last_queries: list[str] = []

    def __init__(self, *args, queries: list[str], **kwargs) -> None:
        self.queries = queries
        self.errors: list[str] = []
        FakeGoogleJobsCollector.last_queries = queries

    def collect(self) -> list[dict]:
        return [
            {
                "title": "Data Analyst Intern",
                "company": "Acme",
                "location": "Dallas, TX",
                "url": "https://example.com/jobs/shared",
                "description": "Fall 2026 internship with SQL dashboards.",
                "source": "serpapi_google_jobs",
                "source_query": self.queries[0],
                "date_posted": "2 days ago",
            }
        ]


class FakeLinkedInCollector:
    last_queries: list[str] = []

    def __init__(self, *args, queries: list[str], **kwargs) -> None:
        self.queries = queries
        self.errors: list[str] = []
        FakeLinkedInCollector.last_queries = queries

    def collect(self) -> list[dict]:
        return [
            {
                "title": "Data Science Intern",
                "company": "LinkedIn",
                "location": None,
                "url": "https://www.linkedin.com/jobs/view/shared",
                "description": "Build Python models and analyze data.",
                "source": "serpapi_linkedin_public_search",
                "source_query": self.queries[0],
                "date_posted": None,
            }
        ]


def test_google_jobs_pipeline_with_profile_uses_profile_queries(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)

    summary = collect_serpapi_google_jobs_to_db(
        "key",
        {"search": {"queries": ["global query"], "limit_per_query": 20}},
        session,
        profile_id="data_analyst",
    )
    session.commit()

    assert (
        FakeGoogleJobsCollector.last_queries[0]
        == '"Data Analyst Intern" "Fall 2026" remote intern'
    )
    assert summary["total_new_inserted"] == 1

    raw_job = session.scalar(select(RawJob))
    assert raw_job is not None
    assert raw_job.profile_id == "data_analyst"
    assert raw_job.source_query.startswith("[profile:data_analyst] ")

    profile_source = session.scalar(select(JobProfileSource))
    assert profile_source is not None
    assert profile_source.profile_id == "data_analyst"
    assert profile_source.source_query.startswith("[profile:data_analyst] ")


def test_linkedin_pipeline_with_profile_uses_profile_queries(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIWebSearchCollector", FakeLinkedInCollector)

    summary = collect_serpapi_linkedin_public_to_db(
        "key",
        {"linkedin_public_search": {"queries": ["global query"], "limit_per_query": 10}},
        session,
        profile_id="ml_ai_eval",
    )
    session.commit()

    assert (
        FakeLinkedInCollector.last_queries[0]
        == 'site:linkedin.com/jobs/view "AI Evaluation Intern" "Fall 2026" remote'
    )
    assert summary["total_new_inserted"] == 1
    raw_job = session.scalar(select(RawJob))
    assert raw_job is not None
    assert raw_job.profile_id == "ml_ai_eval"


def test_deduplication_remains_global_across_profiles(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)
    config = {"search": {"queries": ["global query"], "limit_per_query": 20}}

    first_summary = collect_serpapi_google_jobs_to_db(
        "key",
        config,
        session,
        profile_id="data_analyst",
    )
    second_summary = collect_serpapi_google_jobs_to_db(
        "key",
        config,
        session,
        profile_id="data_science",
    )
    session.commit()

    assert first_summary["total_new_inserted"] == 1
    assert second_summary["total_new_inserted"] == 0
    assert second_summary["total_duplicates"] == 1
    assert session.scalar(select(func.count()).select_from(Job)) == 1
    assert session.scalar(select(func.count()).select_from(RawJob)) == 2
    assert session.scalar(select(func.count()).select_from(JobProfileSource)) == 2
    assert {
        source.profile_id for source in session.scalars(select(JobProfileSource)).all()
    } == {"data_analyst", "data_science"}


def test_global_config_pipeline_still_works_with_profile_id_none(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)

    summary = collect_serpapi_google_jobs_to_db(
        "key",
        {"search": {"queries": ["global query"], "limit_per_query": 20}},
        session,
        profile_id=None,
    )
    session.commit()

    assert FakeGoogleJobsCollector.last_queries == ["global query"]
    assert summary["total_new_inserted"] == 1
    raw_job = session.scalar(select(RawJob))
    assert raw_job is not None
    assert raw_job.profile_id is None
    assert session.scalar(select(func.count()).select_from(JobProfileSource)) == 0


def test_profile_pipeline_merges_manual_and_generated_queries(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)

    collect_serpapi_google_jobs_to_db(
        "key",
        {"search": {"queries": ["global query"], "limit_per_query": 20}},
        session,
        profile_id="data_analyst",
    )

    assert (
        FakeGoogleJobsCollector.last_queries[0]
        == '"Data Analyst Intern" "Fall 2026" remote intern'
    )
    assert any(
        '"Data Analyst Intern" "Fall 2026" "United States" remote' in query
        for query in FakeGoogleJobsCollector.last_queries
    )
    assert any(
        '"Data Analyst Intern" "Fall 2026" Dallas' in query
        for query in FakeGoogleJobsCollector.last_queries
    )
    assert len(FakeGoogleJobsCollector.last_queries) <= 25
