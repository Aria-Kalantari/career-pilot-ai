from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import Base, Job, JobSource, insert_job_if_new, make_engine
from jobfinder.normalize import normalize_job


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_same_canonical_url_is_not_inserted_twice(session: Session) -> None:
    first_job = normalize_job(
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/jobs/123?utm_source=search",
            "source": "serpapi",
        }
    )
    second_job = normalize_job(
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/jobs/123?ref=linkedin",
            "source": "linkedin_search",
        }
    )

    first_id, first_is_new = insert_job_if_new(first_job, session)
    second_id, second_is_new = insert_job_if_new(second_job, session)
    session.commit()

    assert first_is_new is True
    assert second_is_new is False
    assert second_id == first_id
    assert session.scalar(select(func.count()).select_from(Job)) == 1


def test_same_company_title_location_with_different_url_is_duplicate(
    session: Session,
) -> None:
    first_job = normalize_job(
        {
            "title": "Business Intelligence Intern",
            "company": "Acme",
            "location": "Plano, TX",
            "url": "https://example.com/jobs/123",
            "source": "greenhouse",
        }
    )
    second_job = normalize_job(
        {
            "title": "BI Intern",
            "company": "Acme",
            "location": "Plano, TX",
            "url": "https://careers.example.com/postings/456",
            "source": "company_careers",
        }
    )

    first_id, first_is_new = insert_job_if_new(first_job, session)
    second_id, second_is_new = insert_job_if_new(second_job, session)
    session.commit()

    assert first_is_new is True
    assert second_is_new is False
    assert second_id == first_id
    assert session.scalar(select(func.count()).select_from(Job)) == 1


def test_duplicate_jobs_record_alternate_sources(session: Session) -> None:
    first_job = normalize_job(
        {
            "title": "Data Analytics Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/jobs/123",
            "source": "serpapi",
        }
    )
    second_job = normalize_job(
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://careers.example.com/jobs/123",
            "source": "manual",
        }
    )

    job_id, _ = insert_job_if_new(first_job, session)
    duplicate_id, duplicate_is_new = insert_job_if_new(second_job, session)
    session.commit()

    sources = session.scalars(
        select(JobSource).where(JobSource.job_id == job_id).order_by(JobSource.source)
    ).all()

    assert duplicate_is_new is False
    assert duplicate_id == job_id
    assert len(sources) == 2
    assert {source.source for source in sources} == {"manual", "serpapi"}
    assert {
        source.canonical_url for source in sources
    } == {
        "https://example.com/jobs/123",
        "https://careers.example.com/jobs/123",
    }
