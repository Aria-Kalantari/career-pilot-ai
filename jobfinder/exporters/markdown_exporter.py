from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from jobfinder.db import Job, JobProfileMatch
from jobfinder.location import (
    DEFAULT_LOCATION_POLICY,
    classify_job_location_fit,
    is_linkedin_snippet_only,
)
from jobfinder.profiles import load_profile_search_queries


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
RECOMMENDATION_PRIORITY = {"apply": 3, "maybe": 2, "skip": 1}


@dataclass(frozen=True, slots=True)
class MarkdownJobRow:
    job: Job
    match: JobProfileMatch | None = None
    also_profiles: tuple[str, ...] = ()


def export_top_jobs_markdown(
    session: Session,
    output_path: Path,
    limit: int = 25,
    eligibility_statuses: list[str] | None = None,
    profile_id: str | None = None,
    ranked_only: bool = False,
    include_skips: bool = False,
    include_low_priority: bool = False,
    include_location_mismatch: bool = False,
    include_cover_paths: bool = True,
) -> int:
    statuses = eligibility_statuses or DEFAULT_MARKDOWN_STATUSES
    rows = _query_top_job_rows(
        session,
        statuses,
        limit,
        profile_id,
        ranked_only,
        include_skips,
        include_low_priority,
        include_location_mismatch,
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
        for index, row in enumerate(rows, start=1):
            lines.extend(_format_job(index, row, include_cover_paths=include_cover_paths))

    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return len(rows)


def export_near_misses_markdown(
    session: Session,
    output_path: Path,
    limit: int = 10,
    min_score: float = 5.0,
    profile_id: str | None = None,
    include_location_mismatch: bool = False,
    include_low_priority: bool = True,
    include_cover_paths: bool = False,
) -> dict[str, Any]:
    rows, total_candidates = _query_near_miss_rows(
        session=session,
        limit=limit,
        min_score=min_score,
        profile_id=profile_id,
        include_location_mismatch=include_location_mismatch,
        include_low_priority=include_low_priority,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Near Misses",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "These jobs did not pass the strict Top Jobs filter, but may be worth manual inspection.",
        "",
    ]

    if not rows:
        lines.append("No near-miss jobs found in this run.")
    else:
        for index, row in enumerate(rows, start=1):
            lines.extend(_format_near_miss(index, row, include_cover_paths=include_cover_paths))

    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return {
        "total_candidates_considered": total_candidates,
        "total_exported": len(rows),
        "min_score": min_score,
        "limit": limit,
        "path": str(output_path),
    }


def _query_top_job_rows(
    session: Session,
    statuses: list[str],
    limit: int,
    profile_id: str | None,
    ranked_only: bool,
    include_skips: bool,
    include_low_priority: bool,
    include_location_mismatch: bool,
) -> list[MarkdownJobRow]:
    if profile_id is not None:
        rows = [
            MarkdownJobRow(job=job, match=match)
            for job, match in _query_profile_rows(session, statuses, profile_id, ranked_only)
        ]
        if ranked_only and not include_skips:
            rows = _exclude_skip_recommendations(rows)
        if ranked_only:
            return _select_actionable_ranked_rows(
                rows,
                limit,
                include_skips=include_skips,
                include_low_priority=include_low_priority,
                include_location_mismatch=include_location_mismatch,
            )
        rows.sort(key=_ranked_sort_key)
        return rows[:limit]
    if ranked_only:
        rows = _dedupe_ranked_rows(_query_all_ranked_rows(session, statuses))
        if not include_skips:
            rows = _exclude_skip_recommendations(rows)
        return _select_actionable_ranked_rows(
            rows,
            limit,
            include_skips=include_skips,
            include_low_priority=include_low_priority,
            include_location_mismatch=include_location_mismatch,
        )

    jobs = list(session.scalars(select(Job).where(Job.eligibility_status.in_(statuses))))
    jobs.sort(key=_sort_key)
    return [MarkdownJobRow(job=job) for job in jobs[:limit]]


def _query_near_miss_rows(
    *,
    session: Session,
    limit: int,
    min_score: float,
    profile_id: str | None,
    include_location_mismatch: bool,
    include_low_priority: bool,
) -> tuple[list[MarkdownJobRow], int]:
    statuses = DEFAULT_MARKDOWN_STATUSES
    if profile_id is not None:
        rows = [
            MarkdownJobRow(job=job, match=match)
            for job, match in _query_profile_rows(session, statuses, profile_id, ranked_only=True)
        ]
    else:
        rows = _dedupe_ranked_rows(_query_all_ranked_rows(session, statuses))

    top_rows = _query_top_job_rows(
        session=session,
        statuses=statuses,
        limit=25,
        profile_id=profile_id,
        ranked_only=True,
        include_skips=False,
        include_low_priority=False,
        include_location_mismatch=False,
    )
    top_keys = {_row_key(row) for row in top_rows}

    candidates: list[MarkdownJobRow] = []
    for row in rows:
        if _row_key(row) in top_keys:
            continue
        if not _is_near_miss_candidate(
            row,
            min_score=min_score,
            include_location_mismatch=include_location_mismatch,
            include_low_priority=include_low_priority,
        ):
            continue
        candidates.append(row)

    total_candidates = len(candidates)
    candidates.sort(key=_ranked_sort_key)
    return candidates[:limit], total_candidates


def _is_near_miss_candidate(
    row: MarkdownJobRow,
    *,
    min_score: float,
    include_location_mismatch: bool,
    include_low_priority: bool,
) -> bool:
    match = row.match
    if match is None:
        return False
    if (match.apply_recommendation or "").casefold() != "maybe":
        return False
    if _score(match) < min_score:
        return False
    if (match.priority or "").casefold() == "low" and not include_low_priority:
        return False
    if not include_location_mismatch and _has_location_mismatch(row):
        return False
    return True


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
    rows: list[MarkdownJobRow],
) -> list[MarkdownJobRow]:
    return [
        row
        for row in rows
        if row.match is None or (row.match.apply_recommendation or "").casefold() != "skip"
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


def _dedupe_ranked_rows(
    rows: list[tuple[Job, JobProfileMatch | None]],
) -> list[MarkdownJobRow]:
    grouped: dict[str, list[tuple[Job, JobProfileMatch]]] = {}
    for job, match in rows:
        if match is None:
            continue
        grouped.setdefault(_dedupe_key(job), []).append((job, match))

    deduped: list[MarkdownJobRow] = []
    for group_rows in grouped.values():
        best_job, best_match = max(group_rows, key=_best_profile_key)
        also_profiles = tuple(
            sorted(
                {
                    match.profile_id
                    for _job, match in group_rows
                    if match.profile_id != best_match.profile_id
                }
            )
        )
        deduped.append(
            MarkdownJobRow(job=best_job, match=best_match, also_profiles=also_profiles)
        )
    return deduped


def _select_actionable_ranked_rows(
    rows: list[MarkdownJobRow],
    limit: int,
    *,
    include_skips: bool,
    include_low_priority: bool,
    include_location_mismatch: bool,
) -> list[MarkdownJobRow]:
    if include_skips:
        rows.sort(key=_ranked_sort_key)
        return rows[:limit]

    primary: list[MarkdownJobRow] = []
    fallback: list[MarkdownJobRow] = []

    for row in rows:
        match = row.match
        if match is None:
            continue
        if not include_location_mismatch and _has_location_mismatch(row):
            continue
        if _is_weak_snippet(row) and _score(match) < 8.0:
            continue
        if _is_primary_ranked_recommendation(match):
            primary.append(row)
        elif _is_fallback_ranked_recommendation(match):
            if include_low_priority:
                primary.append(row)
            else:
                fallback.append(row)

    primary.sort(key=_ranked_sort_key)
    fallback.sort(key=_ranked_sort_key)
    if include_low_priority:
        return primary[:limit]
    if len(primary) >= limit:
        return primary[:limit]
    return (primary + fallback[: limit - len(primary)])[:limit]


def _is_primary_ranked_recommendation(match: JobProfileMatch) -> bool:
    recommendation = (match.apply_recommendation or "").casefold()
    priority = (match.priority or "").casefold()
    score = _score(match)
    if recommendation == "apply":
        return priority in {"high", "medium"} and score >= 6.0
    if recommendation == "maybe":
        return priority in {"high", "medium"} and score >= 6.0
    return False


def _is_fallback_ranked_recommendation(match: JobProfileMatch) -> bool:
    recommendation = (match.apply_recommendation or "").casefold()
    priority = (match.priority or "").casefold()
    score = _score(match)
    if recommendation == "apply":
        return priority == "low" and score >= 6.0
    if recommendation == "maybe":
        return priority == "low" and score >= 6.0
    return False


def _has_location_mismatch(row: MarkdownJobRow) -> bool:
    fit = _row_location_fit(row)
    return str(fit.get("location_fit") or "") == "mismatch"


def _is_weak_snippet(row: MarkdownJobRow) -> bool:
    job = row.job
    return is_linkedin_snippet_only(job.source, job.url, job.description)


def _row_location_fit(row: MarkdownJobRow) -> dict[str, Any]:
    profile_id = row.match.profile_id if row.match is not None else None
    return classify_job_location_fit(
        title=row.job.title,
        location=row.job.location,
        description=row.job.description,
        url=row.job.url,
        profile_location_policy=_location_policy_for_profile(profile_id),
    )


def _location_policy_for_profile(profile_id: str | None) -> dict[str, Any]:
    if profile_id is None:
        return DEFAULT_LOCATION_POLICY
    try:
        profile_queries = load_profile_search_queries(profile_id)
    except (FileNotFoundError, ValueError):
        return DEFAULT_LOCATION_POLICY
    search_intent = profile_queries.get("search_intent") or {}
    if not isinstance(search_intent, dict):
        return DEFAULT_LOCATION_POLICY
    location_policy = search_intent.get("location_policy")
    return location_policy if isinstance(location_policy, dict) else DEFAULT_LOCATION_POLICY


def _best_profile_key(row: tuple[Job, JobProfileMatch]) -> tuple[float, int, int, float, int]:
    job, match = row
    return (
        _score(match),
        RANK_PRIORITY.get(match.priority or "", 0),
        RECOMMENDATION_PRIORITY.get((match.apply_recommendation or "").casefold(), 0),
        _timestamp(job.date_found or job.first_seen_at),
        job.id,
    )


def _dedupe_key(job: Job) -> str:
    return job.canonical_url or job.dedupe_hash or str(job.id)


def _row_key(row: MarkdownJobRow) -> str:
    return _dedupe_key(row.job)


def _score(match: JobProfileMatch) -> float:
    return float(match.final_fit_score if match.final_fit_score is not None else -1)


def _sort_key(job: Job) -> tuple[int, float, float]:
    return (
        STATUS_PRIORITY.get(job.eligibility_status or "", 99),
        -float(job.fit_score if job.fit_score is not None else -1),
        -_timestamp(job.date_found or job.first_seen_at),
    )


def _ranked_sort_key(row: MarkdownJobRow) -> tuple[int, float, int, int, float]:
    job = row.job
    match = row.match
    if match is None:
        return (1, 0, 0, 0, -_timestamp(job.date_found or job.first_seen_at))
    return (
        0,
        -_score(match),
        -RECOMMENDATION_PRIORITY.get((match.apply_recommendation or "").casefold(), 0),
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


def _format_job(
    index: int,
    row: MarkdownJobRow,
    *,
    include_cover_paths: bool,
) -> list[str]:
    job = row.job
    match = row.match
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
        if row.also_profiles:
            _append_field(lines, "Best profile", match.profile_id)
            _append_field(lines, "Also matched", ", ".join(row.also_profiles))
        else:
            _append_field(lines, "Profile", match.profile_id)
        _append_field(lines, "Fit score", match.final_fit_score)
        _append_field(lines, "Recommendation", match.apply_recommendation)
        _append_field(lines, "Priority", match.priority)
        _append_field(lines, "Why it matches", match.fit_reason)
        if include_cover_paths:
            _append_field(
                lines,
                "Cover letter TEX",
                _existing_path_text(match.cover_letter_tex_path),
            )
            _append_field(
                lines,
                "Cover letter PDF",
                _existing_path_text(match.cover_letter_pdf_path),
            )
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


def _format_near_miss(
    index: int,
    row: MarkdownJobRow,
    *,
    include_cover_paths: bool,
) -> list[str]:
    job = row.job
    match = row.match
    company = job.company or "Unknown Company"
    title = job.title or "Unknown Title"
    lines = [
        f"## {index}. {company} - {title}",
        "",
    ]

    if match is not None:
        if row.also_profiles:
            _append_plain_field(lines, "Best profile", match.profile_id)
            _append_plain_field(lines, "Also matched", ", ".join(row.also_profiles))
        else:
            _append_plain_field(lines, "Profile", match.profile_id)
        _append_plain_field(lines, "Fit score", match.final_fit_score)
        _append_plain_field(lines, "Recommendation", match.apply_recommendation)
        _append_plain_field(lines, "Priority", match.priority)
    _append_plain_field(lines, "Location", job.location or "Unknown")
    _append_plain_field(lines, "Source", job.source)
    _append_plain_field(lines, "URL", job.url)
    if match is not None:
        _append_plain_field(lines, "Why it almost matched", match.fit_reason or job.eligibility_reason)
        _append_plain_field(lines, "Why it was not top actionable", _near_miss_reason(row))
        _append_plain_field(lines, "Warnings", _json_list_as_text(match.warnings_json))
        _append_plain_field(lines, "Matched skills", _json_list_as_text(match.matched_skills_json))
        _append_plain_field(
            lines,
            "Missing requirements",
            _json_list_as_text(match.missing_requirements_json),
        )
        if include_cover_paths:
            _append_plain_field(
                lines,
                "Cover letter TEX",
                _existing_path_text(match.cover_letter_tex_path),
            )
            _append_plain_field(
                lines,
                "Cover letter PDF",
                _existing_path_text(match.cover_letter_pdf_path),
            )
    lines.append("")
    return lines


def _near_miss_reason(row: MarkdownJobRow) -> str:
    job = row.job
    match = row.match
    if match is None:
        return "No profile-specific ranking is available."

    location_fit = _row_location_fit(row)
    warnings = _json_list_values(match.warnings_json)
    missing_requirements = _json_list_values(match.missing_requirements_json)
    warning_text = " ".join(warnings).casefold()
    eligibility_text = " ".join([job.eligibility_reason or "", match.fit_reason or ""]).casefold()

    if _has_location_mismatch(row):
        return "Out-of-area or non-U.S. role without clear remote compatibility."
    if is_linkedin_snippet_only(job.source, job.url, job.description):
        return "LinkedIn snippet only; verify original posting manually."
    if location_fit.get("location_scope") == "unknown" or location_fit.get("work_arrangement") == "unknown":
        return "Location/work arrangement is unknown."
    if _score(match) < 6.0:
        return "Fit score is below the strict Top Jobs threshold."
    if (match.priority or "").casefold() == "low":
        return "Priority is low under the ranking rubric."
    if "timing" in warning_text or "no specific fall" in eligibility_text or "no confirmed fall" in warning_text:
        return "Good role fit, but timing does not clearly mention Fall 2026."
    if missing_requirements:
        return "Missing requirements need manual review."
    if (match.apply_recommendation or "").casefold() == "maybe":
        return "Recommendation is maybe rather than apply."
    return "Did not meet strict Top Jobs actionability rules."


def _append_field(lines: list[str], label: str, value: object) -> None:
    if value is None or value == "":
        return
    lines.append(f"- {label}: {value}")


def _append_plain_field(lines: list[str], label: str, value: object) -> None:
    if value is None or value == "":
        return
    lines.append(f"{label}: {value}")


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


def _json_list_values(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError:
        return [value]
    if not isinstance(loaded, list):
        return []
    return [str(item) for item in loaded]
