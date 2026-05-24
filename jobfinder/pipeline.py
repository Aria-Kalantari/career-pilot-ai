from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from jobfinder.collectors.handshake_csv import collect_handshake_csv_jobs
from jobfinder.collectors.serpapi_google_jobs import SerpAPIGoogleJobsCollector
from jobfinder.collectors.serpapi_web_search import SerpAPIWebSearchCollector
from jobfinder.db import (
    insert_job_if_new,
    insert_raw_job,
    update_job_eligibility,
    upsert_job_profile_source,
)
from jobfinder.filtering import evaluate_job_eligibility
from jobfinder.normalize import normalize_job
from jobfinder.profiles import load_profile_search_queries
from jobfinder.query_builder import merge_manual_and_generated_queries


MAYBE_STATUSES = {"maybe", "maybe_degree_warning", "maybe_citizenship_warning"}


def collect_handshake_csv_to_db(directory: Path, session: Session) -> dict[str, Any]:
    raw_jobs = collect_handshake_csv_jobs(directory)
    return process_raw_jobs_to_db(raw_jobs, session)


def collect_serpapi_google_jobs_to_db(
    api_key: str,
    config: dict,
    session: Session,
    profile_id: str | None = None,
    max_raw: int | None = None,
) -> dict[str, Any]:
    search_config = config.get("search", {})
    queries = list(search_config.get("queries") or [])
    if profile_id is not None:
        queries = _profile_queries(profile_id, "google_jobs")

    collector = SerpAPIGoogleJobsCollector(
        api_key=api_key,
        queries=queries,
        country=str(search_config.get("country") or "US"),
        location=_optional_string(search_config.get("location")),
        limit_per_query=int(search_config.get("limit_per_query") or 20),
    )
    raw_jobs = _limit_raw_jobs(_with_profile_context(collector.collect(), profile_id), max_raw)
    summary = process_raw_jobs_to_db(raw_jobs, session)
    summary["errors"].extend(collector.errors)
    return summary


def collect_serpapi_linkedin_public_to_db(
    api_key: str,
    config: dict,
    session: Session,
    profile_id: str | None = None,
    max_raw: int | None = None,
) -> dict[str, Any]:
    search_config = config.get("linkedin_public_search", {})
    queries = list(search_config.get("queries") or [])
    if profile_id is not None:
        queries = _profile_queries(profile_id, "linkedin_public")

    collector = SerpAPIWebSearchCollector(
        api_key=api_key,
        queries=queries,
        country=str(search_config.get("country") or "US"),
        limit_per_query=int(search_config.get("limit_per_query") or 10),
    )
    raw_jobs = _limit_raw_jobs(_with_profile_context(collector.collect(), profile_id), max_raw)
    summary = process_raw_jobs_to_db(raw_jobs, session)
    summary["errors"].extend(collector.errors)
    quality_stats = getattr(collector, "quality_stats", None)
    if isinstance(quality_stats, dict):
        summary.update({key: int(value) for key, value in quality_stats.items()})
    return summary


def process_raw_jobs_to_db(raw_jobs: list[dict], session: Session) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "total_raw_found": len(raw_jobs),
        "total_raw_inserted": 0,
        "total_normalized": 0,
        "total_new_inserted": 0,
        "total_duplicates": 0,
        "total_eligible": 0,
        "total_maybe": 0,
        "total_skipped": 0,
        "errors": [],
    }

    for index, raw_job in enumerate(raw_jobs, start=1):
        try:
            profile_id = _optional_string(raw_job.get("profile_id"))
            source = str(raw_job.get("source") or "handshake_csv")
            source_query = _optional_string(raw_job.get("source_query"))
            with session.begin_nested():
                insert_raw_job(
                    raw_payload=raw_job,
                    source=source,
                    source_query=source_query,
                    url=_optional_string(raw_job.get("url")),
                    session=session,
                    profile_id=profile_id,
                )
            summary["total_raw_inserted"] += 1
        except Exception as error:
            summary["errors"].append(f"Row {index}: failed to insert raw job: {error}")
            continue

        try:
            with session.begin_nested():
                normalized_job = normalize_job(raw_job)

                job_id, is_new = insert_job_if_new(normalized_job, session)

                eligibility = evaluate_job_eligibility(normalized_job)
                update_job_eligibility(job_id, eligibility, session)
                if profile_id is not None:
                    upsert_job_profile_source(
                        job_id=job_id,
                        profile_id=profile_id,
                        source=source,
                        source_query=source_query,
                        session=session,
                    )

            summary["total_normalized"] += 1
            if is_new:
                summary["total_new_inserted"] += 1
            else:
                summary["total_duplicates"] += 1
            _count_eligibility(summary, eligibility.eligibility_status)
        except Exception as error:
            summary["errors"].append(f"Row {index}: {error}")

    return summary


def _count_eligibility(summary: dict[str, Any], status: str) -> None:
    if status == "eligible":
        summary["total_eligible"] += 1
    elif status in MAYBE_STATUSES:
        summary["total_maybe"] += 1
    elif status.startswith("skip_"):
        summary["total_skipped"] += 1


def _profile_queries(profile_id: str, query_group: str) -> list[str]:
    profile_queries = load_profile_search_queries(profile_id)
    merged_queries = merge_manual_and_generated_queries(profile_queries)
    queries = merged_queries.get(query_group, [])
    if not isinstance(queries, list):
        raise ValueError(f"Profile {profile_id} search query group must be a list: {query_group}")
    return [str(query) for query in queries]


def _with_profile_context(raw_jobs: list[dict], profile_id: str | None) -> list[dict]:
    if profile_id is None:
        return raw_jobs

    profiled_jobs: list[dict] = []
    for raw_job in raw_jobs:
        profiled_job = dict(raw_job)
        profiled_job["profile_id"] = profile_id
        source_query = _optional_string(profiled_job.get("source_query"))
        if source_query is not None and not source_query.startswith(f"[profile:{profile_id}]"):
            profiled_job["source_query"] = f"[profile:{profile_id}] {source_query}"
        profiled_jobs.append(profiled_job)
    return profiled_jobs


def _limit_raw_jobs(raw_jobs: list[dict], max_raw: int | None) -> list[dict]:
    if max_raw is None:
        return raw_jobs
    if max_raw < 0:
        raise ValueError("max_raw must be greater than or equal to 0.")
    return raw_jobs[:max_raw]


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
