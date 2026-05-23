from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import Base, Job, RawJob, make_engine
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
    def __init__(self, *args, **kwargs) -> None:
        self.errors: list[str] = []

    def collect(self) -> list[dict]:
        return [
            {
                "title": "Data Analyst Intern",
                "company": "Acme",
                "location": "Dallas, TX",
                "url": "https://example.com/jobs/1",
                "description": "Fall 2026 internship with SQL dashboards.",
                "source": "serpapi_google_jobs",
                "source_query": "query",
                "date_posted": "2 days ago",
            }
        ]


class FakeLinkedInCollector:
    def __init__(self, *args, **kwargs) -> None:
        self.errors: list[str] = []

    def collect(self) -> list[dict]:
        return [
            {
                "title": "Data Science Intern",
                "company": "LinkedIn",
                "location": None,
                "url": "https://www.linkedin.com/jobs/view/1",
                "description": "Build Python models and analyze data.",
                "source": "serpapi_linkedin_public_search",
                "source_query": "query",
                "date_posted": None,
            }
        ]


def test_serpapi_google_jobs_pipeline_inserts_and_classifies_jobs(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)

    summary = collect_serpapi_google_jobs_to_db(
        "key",
        {"search": {"queries": ["query"], "limit_per_query": 20}},
        session,
    )
    session.commit()

    assert summary["total_raw_found"] == 1
    assert summary["total_raw_inserted"] == 1
    assert summary["total_normalized"] == 1
    assert summary["total_new_inserted"] == 1
    assert summary["total_duplicates"] == 0
    assert summary["total_eligible"] == 1
    assert summary["total_maybe"] == 0
    assert summary["total_skipped"] == 0
    assert summary["errors"] == []
    assert session.scalar(select(func.count()).select_from(RawJob)) == 1
    assert session.scalar(select(func.count()).select_from(Job)) == 1
    job = session.scalar(select(Job))
    assert job is not None
    assert job.eligibility_status == "eligible"


def test_serpapi_pipeline_deduplicates_second_run(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIGoogleJobsCollector", FakeGoogleJobsCollector)
    config = {"search": {"queries": ["query"], "limit_per_query": 20}}

    first_summary = collect_serpapi_google_jobs_to_db("key", config, session)
    session.commit()
    second_summary = collect_serpapi_google_jobs_to_db("key", config, session)
    session.commit()

    assert first_summary["total_new_inserted"] == 1
    assert second_summary["total_new_inserted"] == 0
    assert second_summary["total_duplicates"] == 1
    assert session.scalar(select(func.count()).select_from(RawJob)) == 2
    assert session.scalar(select(func.count()).select_from(Job)) == 1


def test_serpapi_linkedin_public_pipeline_inserts_jobs(
    monkeypatch: pytest.MonkeyPatch,
    session: Session,
) -> None:
    monkeypatch.setattr("jobfinder.pipeline.SerpAPIWebSearchCollector", FakeLinkedInCollector)

    summary = collect_serpapi_linkedin_public_to_db(
        "key",
        {"linkedin_public_search": {"queries": ["query"], "limit_per_query": 10}},
        session,
    )
    session.commit()

    assert summary["total_raw_found"] == 1
    assert summary["total_new_inserted"] == 1
    assert summary["total_maybe"] == 1
    assert session.scalar(select(func.count()).select_from(RawJob)) == 1
    assert session.scalar(select(func.count()).select_from(Job)) == 1
