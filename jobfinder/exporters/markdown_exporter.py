from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobfinder.db import Job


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


def export_top_jobs_markdown(
    session: Session,
    output_path: Path,
    limit: int = 25,
    eligibility_statuses: list[str] | None = None,
) -> int:
    statuses = eligibility_statuses or DEFAULT_MARKDOWN_STATUSES
    jobs = _query_top_jobs(session, statuses, limit)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Top Jobs",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
    ]

    for index, job in enumerate(jobs, start=1):
        lines.extend(_format_job(index, job))

    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return len(jobs)


def _query_top_jobs(session: Session, statuses: list[str], limit: int) -> list[Job]:
    jobs = list(session.scalars(select(Job).where(Job.eligibility_status.in_(statuses))))
    jobs.sort(key=_sort_key)
    return jobs[:limit]


def _sort_key(job: Job) -> tuple[int, float, float]:
    return (
        STATUS_PRIORITY.get(job.eligibility_status or "", 99),
        -float(job.fit_score if job.fit_score is not None else -1),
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


def _format_job(index: int, job: Job) -> list[str]:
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
    _append_field(lines, "Fit score", job.fit_score)
    _append_field(lines, "Recommendation", job.apply_recommendation)
    _append_field(lines, "URL", job.url)
    lines.append("")
    return lines


def _append_field(lines: list[str], label: str, value: object) -> None:
    if value is None or value == "":
        return
    lines.append(f"- {label}: {value}")
