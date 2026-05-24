from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobfinder.ai.ranker import RankingError, description_hash_for_job, rank_job_for_profile
from jobfinder.db import (
    DEFAULT_RANK_ELIGIBLE_STATUSES,
    Job,
    get_unranked_jobs_for_profile,
    upsert_job_profile_match,
)
from jobfinder.profiles import list_profile_ids, load_profile


def rank_jobs_for_profile(
    profile_id: str,
    session: Session,
    client: Any,
    model: str,
    limit: int = 20,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile = load_profile(profile_id)
    cached_count = _cached_count(profile_id, session, model)
    unranked_jobs = get_unranked_jobs_for_profile(
        profile_id=profile_id,
        session=session,
        limit=limit,
        model=model,
    )

    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "total_candidates": len(unranked_jobs),
        "total_ranked": 0,
        "total_skipped_cached": cached_count,
        "total_errors": 0,
        "errors": [],
    }

    for job in unranked_jobs:
        try:
            with session.begin_nested():
                ranking = rank_job_for_profile(
                    job,
                    profile,
                    client,
                    model,
                    reasoning_effort=reasoning_effort,
                )
                upsert_job_profile_match(
                    job_id=job.id,
                    profile_id=profile_id,
                    model=model,
                    description_hash=description_hash_for_job(job),
                    ranking=ranking,
                    session=session,
                )
            summary["total_ranked"] += 1
        except (RankingError, Exception) as error:
            summary["total_errors"] += 1
            summary["errors"].append(f"Job {job.id}: {error}")

    return summary


def rank_jobs_for_all_profiles(
    session: Session,
    client: Any,
    model: str,
    limit_per_profile: int = 20,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: rank_jobs_for_profile(
            profile_id=profile_id,
            session=session,
            client=client,
            model=model,
            limit=limit_per_profile,
            reasoning_effort=reasoning_effort,
        )
        for profile_id in list_profile_ids()
    }

    return {
        "model": model,
        "reasoning_effort": reasoning_effort,
        "limit_per_profile": limit_per_profile,
        "profiles": profile_summaries,
        "total_candidates": sum(
            summary["total_candidates"] for summary in profile_summaries.values()
        ),
        "total_ranked": sum(summary["total_ranked"] for summary in profile_summaries.values()),
        "total_skipped_cached": sum(
            summary["total_skipped_cached"] for summary in profile_summaries.values()
        ),
        "total_errors": sum(summary["total_errors"] for summary in profile_summaries.values()),
    }


def _cached_count(profile_id: str, session: Session, model: str) -> int:
    eligible_count = session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.eligibility_status.in_(DEFAULT_RANK_ELIGIBLE_STATUSES))
    )
    unranked_count = len(
        get_unranked_jobs_for_profile(
            profile_id=profile_id,
            session=session,
            limit=None,
            model=model,
        )
    )
    return max(0, int(eligible_count or 0) - unranked_count)
