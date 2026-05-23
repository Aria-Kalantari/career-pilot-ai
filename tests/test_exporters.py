from __future__ import annotations

import csv
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import Base, Job, insert_job_if_new, make_engine, update_job_eligibility
from jobfinder.exporters.csv_exporter import CSV_COLUMNS, export_jobs_to_csv
from jobfinder.exporters.markdown_exporter import (
    DEFAULT_MARKDOWN_STATUSES,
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


def test_csv_exporter_creates_file_and_exports_jobs(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(
        session,
        title="Data Analyst Intern",
        description="Fall 2026 internship with SQL dashboards.",
        url="https://example.com/jobs/1",
    )
    output_path = tmp_path / "exports" / "jobs.csv"

    count = export_jobs_to_csv(session, output_path)

    rows = _read_csv(output_path)
    assert output_path.exists()
    assert count == 1
    assert len(rows) == 1
    assert rows[0]["title"] == "Data Analyst Intern"
    assert rows[0]["url"] == "https://example.com/jobs/1"


def test_csv_exporter_writes_expected_columns(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(
        session,
        title="Data Analyst Intern",
        description="Fall 2026 internship.",
        url="https://example.com/jobs/1",
    )
    output_path = tmp_path / "jobs.csv"

    export_jobs_to_csv(session, output_path)

    with output_path.open("r", encoding="utf-8", newline="") as csv_file:
        reader = csv.reader(csv_file)
        header = next(reader)

    assert header == CSV_COLUMNS


def test_csv_exporter_filters_eligible_and_maybe_jobs(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(
        session,
        title="Data Analyst Intern",
        description="Fall 2026 internship.",
        url="https://example.com/jobs/1",
    )
    _insert_job(
        session,
        title="Data Science Intern",
        description="Build Python models.",
        url="https://example.com/jobs/2",
    )
    _insert_job(
        session,
        title="Graphic Design Assistant",
        description="Create social media graphics.",
        url="https://example.com/jobs/3",
    )
    output_path = tmp_path / "jobs.csv"

    count = export_jobs_to_csv(
        session,
        output_path,
        eligibility_statuses=DEFAULT_MARKDOWN_STATUSES,
    )

    rows = _read_csv(output_path)
    assert count == 2
    assert {row["title"] for row in rows} == {
        "Data Analyst Intern",
        "Data Science Intern",
    }


def test_markdown_exporter_creates_file_and_includes_job_details(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(
        session,
        title="Data Analyst Intern",
        company="Acme Analytics",
        description="Fall 2026 internship with SQL dashboards.",
        url="https://example.com/jobs/1",
    )
    output_path = tmp_path / "top_jobs.md"

    count = export_top_jobs_markdown(session, output_path)

    content = output_path.read_text(encoding="utf-8")
    assert output_path.exists()
    assert count == 1
    assert "Acme Analytics" in content
    assert "Data Analyst Intern" in content
    assert "Strong role and Fall/off-cycle timing match" in content
    assert "https://example.com/jobs/1" in content


def test_markdown_exporter_excludes_skipped_jobs_by_default(
    tmp_path: Path,
    session: Session,
) -> None:
    _insert_job(
        session,
        title="Data Analyst Intern",
        description="Fall 2026 internship.",
        url="https://example.com/jobs/1",
    )
    _insert_job(
        session,
        title="Graphic Design Assistant",
        description="Create social media graphics.",
        url="https://example.com/jobs/2",
    )
    output_path = tmp_path / "top_jobs.md"

    count = export_top_jobs_markdown(session, output_path)

    content = output_path.read_text(encoding="utf-8")
    assert count == 1
    assert "Data Analyst Intern" in content
    assert "Graphic Design Assistant" not in content


def _insert_job(
    session: Session,
    *,
    title: str,
    description: str,
    url: str,
    company: str = "Acme",
    location: str = "Dallas, TX",
) -> Job:
    normalized_job = normalize_job(
        {
            "title": title,
            "company": company,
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
