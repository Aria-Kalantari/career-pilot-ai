from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobfinder.db import Job


CSV_COLUMNS = [
    "id",
    "date_found",
    "first_seen_at",
    "last_seen_at",
    "company",
    "title",
    "location",
    "source",
    "url",
    "canonical_url",
    "status",
    "eligibility_status",
    "eligibility_reason",
    "degree_filter_status",
    "degree_filter_reason",
    "citizenship_clearance_warning",
    "citizenship_clearance_reason",
    "low_quality_warning",
    "low_quality_reason",
    "fit_score",
    "apply_recommendation",
    "priority",
    "fit_reason",
    "matched_skills",
    "missing_requirements",
    "cover_letter_tex_path",
    "cover_letter_pdf_path",
]


def export_jobs_to_csv(
    session: Session,
    output_path: Path,
    only_new: bool = False,
    eligibility_statuses: list[str] | None = None,
) -> int:
    jobs = _query_jobs(session, only_new, eligibility_statuses)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for job in jobs:
            writer.writerow({column: _field_value(job, column) for column in CSV_COLUMNS})

    return len(jobs)


def _query_jobs(
    session: Session,
    only_new: bool,
    eligibility_statuses: list[str] | None,
) -> list[Job]:
    statement = select(Job)
    if only_new:
        statement = statement.where(Job.status == "new")
    if eligibility_statuses is not None:
        statement = statement.where(Job.eligibility_status.in_(eligibility_statuses))
    statement = statement.order_by(Job.date_found.desc(), Job.id.desc())
    return list(session.scalars(statement))


def _field_value(job: Job, field_name: str) -> str:
    value = getattr(job, field_name)
    if value is None:
        return ""
    return str(value)
