from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from jobfinder.ai.cover_letter_generator import (
    CoverLetterError,
    generate_cover_letter_for_match,
)
from jobfinder.cover_letters import write_cover_letter_tex
from jobfinder.db import (
    get_ranked_jobs_for_cover_letters,
    update_cover_letter_tex_path,
)
from jobfinder.profiles import list_profile_ids, load_profile


def generate_cover_letters_for_profile(
    profile_id: str,
    session: Session,
    client: Any,
    model: str,
    limit: int = 5,
    min_score: float | None = None,
    include_maybe: bool = True,
    include_apply: bool = True,
    include_skips: bool = False,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile = load_profile(profile_id)
    candidates = get_ranked_jobs_for_cover_letters(
        profile_id=profile_id,
        session=session,
        limit=limit,
        min_score=min_score,
        include_maybe=include_maybe,
        include_apply=include_apply,
        include_skips=include_skips,
    )
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "total_candidates": len(candidates),
        "total_generated": 0,
        "total_errors": 0,
        "outputs": [],
        "errors": [],
    }

    for job, match in candidates:
        try:
            if (match.apply_recommendation or "").casefold() == "skip":
                raise CoverLetterError("Skipped recommendation was not generated.")
            with session.begin_nested():
                cover = generate_cover_letter_for_match(
                    job,
                    profile,
                    match,
                    client,
                    model,
                    reasoning_effort=reasoning_effort,
                )
                tex_path = write_cover_letter_tex(
                    profile_id=profile_id,
                    job_id=job.id,
                    profile=profile,
                    job=job,
                    cover=cover,
                )
                update_cover_letter_tex_path(match.id, str(tex_path), session)
            summary["total_generated"] += 1
            summary["outputs"].append(str(tex_path))
        except (CoverLetterError, Exception) as error:
            summary["total_errors"] += 1
            summary["errors"].append(f"Job {job.id}: {error}")

    return summary


def generate_cover_letters_for_all_profiles(
    session: Session,
    client: Any,
    model: str,
    limit_per_profile: int = 5,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: generate_cover_letters_for_profile(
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
        "total_generated": sum(
            summary["total_generated"] for summary in profile_summaries.values()
        ),
        "total_errors": sum(summary["total_errors"] for summary in profile_summaries.values()),
        "outputs": [
            output
            for summary in profile_summaries.values()
            for output in summary.get("outputs", [])
        ],
    }
