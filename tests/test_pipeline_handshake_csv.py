from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import Base, Job, RawJob, make_engine
from jobfinder.pipeline import collect_handshake_csv_to_db


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_collect_handshake_csv_to_db_inserts_and_classifies_jobs(
    tmp_path: Path,
    session: Session,
) -> None:
    exports_dir = tmp_path / "handshake_exports"
    exports_dir.mkdir()
    (exports_dir / "jobs.csv").write_text(
        "\n".join(
            [
                "Job Title,Employer,Location,URL,Description",
                (
                    "Data Analyst Intern,Acme,Dallas TX,https://example.com/jobs/1,"
                    "Fall 2026 internship with SQL dashboards"
                ),
                (
                    "Data Science Intern,Beta,Remote,https://example.com/jobs/2,"
                    "Build Python models and analyze data"
                ),
            ]
        ),
        encoding="utf-8",
    )

    summary = collect_handshake_csv_to_db(exports_dir, session)
    session.commit()

    assert summary["total_raw_found"] == 2
    assert summary["total_raw_inserted"] == 2
    assert summary["total_normalized"] == 2
    assert summary["total_new_inserted"] == 2
    assert summary["total_duplicates"] == 0
    assert summary["total_eligible"] == 1
    assert summary["total_maybe"] == 1
    assert summary["total_skipped"] == 0
    assert summary["errors"] == []

    assert session.scalar(select(func.count()).select_from(RawJob)) == 2
    assert session.scalar(select(func.count()).select_from(Job)) == 2

    stored_jobs = session.scalars(select(Job).order_by(Job.title)).all()
    statuses = {job.title: job.eligibility_status for job in stored_jobs}
    assert statuses == {
        "Data Analyst Intern": "eligible",
        "Data Science Intern": "maybe",
    }


def test_collect_handshake_csv_to_db_does_not_duplicate_second_run(
    tmp_path: Path,
    session: Session,
) -> None:
    exports_dir = tmp_path / "handshake_exports"
    exports_dir.mkdir()
    (exports_dir / "jobs.csv").write_text(
        "\n".join(
            [
                "title,company,location,url,description",
                (
                    "Data Analyst Intern,Acme,Dallas TX,"
                    "https://example.com/jobs/1?utm_source=handshake,"
                    "Fall 2026 internship"
                ),
            ]
        ),
        encoding="utf-8",
    )

    first_summary = collect_handshake_csv_to_db(exports_dir, session)
    session.commit()
    second_summary = collect_handshake_csv_to_db(exports_dir, session)
    session.commit()

    assert first_summary["total_new_inserted"] == 1
    assert first_summary["total_duplicates"] == 0
    assert second_summary["total_new_inserted"] == 0
    assert second_summary["total_duplicates"] == 1
    assert session.scalar(select(func.count()).select_from(RawJob)) == 2
    assert session.scalar(select(func.count()).select_from(Job)) == 1
