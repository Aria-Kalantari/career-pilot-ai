from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from jobfinder.db import Job, JobProfileMatch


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
    "profile_id",
    "base_fit_score",
    "final_fit_score",
    "fit_score",
    "apply_recommendation",
    "priority",
    "fit_reason",
    "matched_skills",
    "missing_requirements",
    "resume_keywords_to_emphasize",
    "cover_letter_angle",
    "location_advantage",
    "location_reason",
    "deep_technical_match",
    "deep_technical_match_reason",
    "degree_warning",
    "warnings",
    "cover_letter_tex_path",
    "cover_letter_pdf_path",
]

PRIORITY_SORT = {"high": 3, "medium": 2, "low": 1}
COVER_PATH_COLUMNS = {"cover_letter_tex_path", "cover_letter_pdf_path"}


def export_jobs_to_csv(
    session: Session,
    output_path: Path,
    only_new: bool = False,
    eligibility_statuses: list[str] | None = None,
    profile_id: str | None = None,
    ranked_only: bool = False,
    include_skips: bool = False,
    include_cover_paths: bool = True,
) -> int:
    rows = _query_job_rows(
        session,
        only_new,
        eligibility_statuses,
        profile_id,
        ranked_only,
        include_skips,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for job, match in rows:
            writer.writerow(
                {
                    column: _field_value(job, match, column, profile_id)
                    if include_cover_paths or column not in COVER_PATH_COLUMNS
                    else ""
                    for column in CSV_COLUMNS
                }
            )

    return len(rows)


def _query_job_rows(
    session: Session,
    only_new: bool,
    eligibility_statuses: list[str] | None,
    profile_id: str | None,
    ranked_only: bool,
    include_skips: bool,
) -> list[tuple[Job, JobProfileMatch | None]]:
    if profile_id is not None:
        return _query_profile_job_rows(
            session,
            only_new,
            eligibility_statuses,
            profile_id,
            ranked_only,
            include_skips,
        )
    if ranked_only:
        return _query_all_ranked_job_rows(session, only_new, eligibility_statuses, include_skips)

    statement = select(Job)
    if only_new:
        statement = statement.where(Job.status == "new")
    if eligibility_statuses is not None:
        statement = statement.where(Job.eligibility_status.in_(eligibility_statuses))
    statement = statement.order_by(Job.date_found.desc(), Job.id.desc())
    return [(job, None) for job in session.scalars(statement)]


def _query_all_ranked_job_rows(
    session: Session,
    only_new: bool,
    eligibility_statuses: list[str] | None,
    include_skips: bool,
) -> list[tuple[Job, JobProfileMatch | None]]:
    statement = select(Job, JobProfileMatch).join(JobProfileMatch, JobProfileMatch.job_id == Job.id)
    if only_new:
        statement = statement.where(Job.status == "new")
    if eligibility_statuses is not None:
        statement = statement.where(Job.eligibility_status.in_(eligibility_statuses))

    rows = [(job, match) for job, match in session.execute(statement).all()]
    if not include_skips:
        rows = _exclude_skip_recommendations(rows)
    rows.sort(key=_profile_sort_key)
    return rows


def _query_profile_job_rows(
    session: Session,
    only_new: bool,
    eligibility_statuses: list[str] | None,
    profile_id: str,
    ranked_only: bool,
    include_skips: bool,
) -> list[tuple[Job, JobProfileMatch | None]]:
    join_condition = and_(
        JobProfileMatch.job_id == Job.id,
        JobProfileMatch.profile_id == profile_id,
    )
    statement = select(Job, JobProfileMatch)
    if ranked_only:
        statement = statement.join(JobProfileMatch, join_condition)
    else:
        statement = statement.outerjoin(JobProfileMatch, join_condition)

    if only_new:
        statement = statement.where(Job.status == "new")
    if eligibility_statuses is not None:
        statement = statement.where(Job.eligibility_status.in_(eligibility_statuses))

    rows = [(job, match) for job, match in session.execute(statement).all()]
    if ranked_only and not include_skips:
        rows = _exclude_skip_recommendations(rows)
    rows.sort(key=_profile_sort_key)
    return rows


def _exclude_skip_recommendations(
    rows: list[tuple[Job, JobProfileMatch | None]],
) -> list[tuple[Job, JobProfileMatch | None]]:
    return [
        (job, match)
        for job, match in rows
        if match is None or (match.apply_recommendation or "").casefold() != "skip"
    ]


def _profile_sort_key(row: tuple[Job, JobProfileMatch | None]) -> tuple[int, float, int, float, int]:
    job, match = row
    if match is None:
        return (1, 0, 0, -_timestamp(job.date_found or job.first_seen_at), -job.id)
    return (
        0,
        -float(match.final_fit_score if match.final_fit_score is not None else -1),
        -PRIORITY_SORT.get(match.priority or "", 0),
        -_timestamp(job.date_found or job.first_seen_at),
        -job.id,
    )


def _field_value(
    job: Job,
    match: JobProfileMatch | None,
    field_name: str,
    profile_id: str | None,
) -> str:
    if match is not None:
        value = _match_field_value(match, field_name, profile_id)
        if value is not None:
            return value

    if field_name == "profile_id":
        return profile_id or ""
    if field_name == "final_fit_score":
        return str(job.fit_score) if job.fit_score is not None else ""
    if field_name == "warnings":
        return ""

    value = getattr(job, field_name, None)
    if value is None:
        return ""
    return str(value)


def _match_field_value(
    match: JobProfileMatch,
    field_name: str,
    profile_id: str | None,
) -> str | None:
    if field_name == "profile_id":
        return profile_id or match.profile_id
    if field_name == "fit_score":
        return _string_or_empty(match.final_fit_score)
    if field_name in {
        "matched_skills",
        "missing_requirements",
        "resume_keywords_to_emphasize",
        "warnings",
    }:
        json_field = f"{field_name}_json"
        return _json_list_as_text(getattr(match, json_field, None))
    if field_name in {"cover_letter_tex_path", "cover_letter_pdf_path"}:
        return _existing_path_text(getattr(match, field_name, None))

    if hasattr(match, field_name):
        return _string_or_empty(getattr(match, field_name))
    return None


def _json_list_as_text(value: str | None) -> str:
    if not value:
        return ""
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError:
        return value
    if not isinstance(loaded, list):
        return ""
    return "; ".join(str(item) for item in loaded)


def _string_or_empty(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _existing_path_text(value: str | None) -> str:
    if not value:
        return ""
    return value if Path(value).is_file() else ""


def _timestamp(value: str | None) -> float:
    if not value:
        return 0
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()
