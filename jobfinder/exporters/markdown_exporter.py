from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from jobfinder.db import Job, JobProfileMatch


DEFAULT_MARKDOWN_STATUSES = [
    "eligible",
    "maybe",
    "maybe_degree_warning",
    "maybe_citizenship_warning",
]

STATUS_PRIORITY = {
    "eligible": 0,
    "maybe": 1,
    "maybe_degree_warning": 2,
    "maybe_citizenship_warning": 3,
}

RANK_PRIORITY = {"high": 3, "medium": 2, "low": 1}


def export_top_jobs_markdown(
    session: Session,
    output_path: Path,
    limit: int = 25,
    eligibility_statuses: list[str] | None = None,
    profile_id: str | None = None,
    ranked_only: bool = False,
    include_skips: bool = False,
) -> int:
    statuses = eligibility_statuses or DEFAULT_MARKDOWN_STATUSES
    rows = _query_top_job_rows(
        session,
        statuses,
        limit,
        profile_id,
        ranked_only,
        include_skips,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Top Jobs",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
    ]

    if not rows:
        lines.append("No top actionable jobs found in this run.")
    else:
        for index, (job, match) in enumerate(rows, start=1):
            lines.extend(_format_job(index, job, match))

    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return len(rows)


def _query_top_job_rows(
    session: Session,
    statuses: list[str],
    limit: int,
    profile_id: str | None,
    ranked_only: bool,
    include_skips: bool,
) -> list[tuple[Job, JobProfileMatch | None]]:
    if profile_id is not None:
        rows = _query_profile_rows(session, statuses, profile_id, ranked_only)
        if ranked_only and not include_skips:
            rows = _exclude_skip_recommendations(rows)
        rows.sort(key=_ranked_sort_key)
        return rows[:limit]
    if ranked_only:
        rows = _query_all_ranked_rows(session, statuses)
        if not include_skips:
            rows = _exclude_skip_recommendations(rows)
        rows.sort(key=_ranked_sort_key)
        return rows[:limit]

    jobs = list(session.scalars(select(Job).where(Job.eligibility_status.in_(statuses))))
    jobs.sort(key=_sort_key)
    return [(job, None) for job in jobs[:limit]]


def _query_profile_rows(
    session: Session,
    statuses: list[str],
    profile_id: str,
    ranked_only: bool,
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
    statement = statement.where(Job.eligibility_status.in_(statuses))
    return [(job, match) for job, match in session.execute(statement).all()]


def _exclude_skip_recommendations(
    rows: list[tuple[Job, JobProfileMatch | None]],
) -> list[tuple[Job, JobProfileMatch | None]]:
    return [
        (job, match)
        for job, match in rows
        if match is None or (match.apply_recommendation or "").casefold() != "skip"
    ]


def _query_all_ranked_rows(
    session: Session,
    statuses: list[str],
) -> list[tuple[Job, JobProfileMatch | None]]:
    statement = (
        select(Job, JobProfileMatch)
        .join(JobProfileMatch, JobProfileMatch.job_id == Job.id)
        .where(Job.eligibility_status.in_(statuses))
    )
    return [(job, match) for job, match in session.execute(statement).all()]


def _sort_key(job: Job) -> tuple[int, float, float]:
    return (
        STATUS_PRIORITY.get(job.eligibility_status or "", 99),
        -float(job.fit_score if job.fit_score is not None else -1),
        -_timestamp(job.date_found or job.first_seen_at),
    )


def _ranked_sort_key(row: tuple[Job, JobProfileMatch | None]) -> tuple[int, float, int, float]:
    job, match = row
    if match is None:
        return (1, 0, 0, -_timestamp(job.date_found or job.first_seen_at))
    return (
        0,
        -float(match.final_fit_score if match.final_fit_score is not None else -1),
        -RANK_PRIORITY.get(match.priority or "", 0),
        -_timestamp(job.date_found or job.first_seen_at),
    )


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


def _format_job(index: int, job: Job, match: JobProfileMatch | None = None) -> list[str]:
    company = job.company or "Unknown Company"
    title = job.title or "Unknown Title"
    lines = [
        f"## {index}. {company} - {title}",
        "",
    ]

    _append_field(lines, "Location", job.location)
    _append_field(lines, "Eligibility", job.eligibility_status)
    _append_field(lines, "Reason", job.eligibility_reason)
    _append_field(lines, "Degree warning", job.degree_filter_reason)
    if job.citizenship_clearance_warning:
        _append_field(lines, "Citizenship/clearance warning", job.citizenship_clearance_reason)
    if job.low_quality_warning:
        _append_field(lines, "Low-quality warning", job.low_quality_reason)
    if match is not None:
        _append_field(lines, "Profile", match.profile_id)
        _append_field(lines, "Fit score", match.final_fit_score)
        _append_field(lines, "Recommendation", match.apply_recommendation)
        _append_field(lines, "Priority", match.priority)
        _append_field(lines, "Why it matches", match.fit_reason)
        _append_field(lines, "Cover letter TEX", _existing_path_text(match.cover_letter_tex_path))
        _append_field(lines, "Cover letter PDF", _existing_path_text(match.cover_letter_pdf_path))
        _append_field(lines, "Matched skills", _json_list_as_text(match.matched_skills_json))
        _append_field(
            lines,
            "Missing requirements",
            _json_list_as_text(match.missing_requirements_json),
        )
        _append_field(lines, "Warnings", _json_list_as_text(match.warnings_json))
    else:
        _append_field(lines, "Fit score", job.fit_score)
        _append_field(lines, "Recommendation", job.apply_recommendation)
    _append_field(lines, "URL", job.url)
    lines.append("")
    return lines


def _append_field(lines: list[str], label: str, value: object) -> None:
    if value is None or value == "":
        return
    lines.append(f"- {label}: {value}")


def _existing_path_text(value: str | None) -> str:
    if not value:
        return ""
    path = Path(value)
    return value if path.is_file() else ""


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
