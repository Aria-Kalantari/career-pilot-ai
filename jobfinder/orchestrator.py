from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from jobfinder.ai.openai_client import get_openai_client, get_rank_model, get_reasoning_effort
from jobfinder.config import load_sources_config
from jobfinder.db import HANDSHAKE_EXPORTS_DIR
from jobfinder.exporters import export_jobs_to_csv, export_top_jobs_markdown
from jobfinder.pipeline import (
    collect_handshake_csv_to_db,
    collect_serpapi_google_jobs_to_db,
    collect_serpapi_linkedin_public_to_db,
)
from jobfinder.profiles import list_profile_ids
from jobfinder.ranking_pipeline import rank_jobs_for_all_profiles, rank_jobs_for_profile
from jobfinder.run_summary import create_run_output_dirs, write_run_summary


SUMMARY_COUNT_KEYS = (
    "total_raw_found",
    "total_raw_inserted",
    "total_normalized",
    "total_new_inserted",
    "total_duplicates",
    "total_eligible",
    "total_maybe",
    "total_skipped",
)


def run_profile_collection(
    session: Session,
    api_key: str | None = None,
    profiles: list[str] | None = None,
    all_profiles: bool = False,
    include_handshake: bool = False,
    include_serpapi_google_jobs: bool = True,
    include_serpapi_linkedin_public: bool = True,
    export_csv: bool = True,
    export_top_jobs: bool = True,
    output_date: date | None = None,
    rank: bool = False,
    rank_limit_per_profile: int = 20,
    rank_client: Any | None = None,
    rank_model: str | None = None,
    rank_reasoning_effort: str | None = None,
    max_raw_per_collector: int | None = None,
) -> dict[str, Any]:
    if profiles and all_profiles:
        raise ValueError("Use either profiles or all_profiles, not both.")

    serpapi_enabled = include_serpapi_google_jobs or include_serpapi_linkedin_public
    if serpapi_enabled and not (api_key and api_key.strip()):
        raise ValueError("SERPAPI_API_KEY is required when SerpAPI collectors are enabled.")

    run_date = output_date or date.today()
    started_at = _utc_now()
    output_paths = create_run_output_dirs(run_date)
    profile_ids = _resolve_profiles(profiles, all_profiles)
    config = load_sources_config() if serpapi_enabled else {}

    if rank and profile_ids is None:
        raise ValueError("Use --profile or --all-profiles when running with --rank.")

    summary = _empty_run_summary(
        run_date=run_date,
        started_at=started_at,
        profile_ids=profile_ids,
        output_paths=output_paths,
    )

    if include_handshake:
        _add_collector(summary, "handshake_csv")
        handshake_summary = collect_handshake_csv_to_db(HANDSHAKE_EXPORTS_DIR, session)
        summary["global"]["handshake_csv"] = handshake_summary
        _add_to_totals(summary["totals"], handshake_summary)

    if serpapi_enabled:
        if profile_ids is None:
            _run_global_serpapi_collectors(
                summary=summary,
                api_key=str(api_key),
                config=config,
                session=session,
                include_serpapi_google_jobs=include_serpapi_google_jobs,
                include_serpapi_linkedin_public=include_serpapi_linkedin_public,
                max_raw_per_collector=max_raw_per_collector,
            )
        else:
            _run_profile_serpapi_collectors(
                summary=summary,
                api_key=str(api_key),
                config=config,
                session=session,
                profile_ids=profile_ids,
                include_serpapi_google_jobs=include_serpapi_google_jobs,
                include_serpapi_linkedin_public=include_serpapi_linkedin_public,
                max_raw_per_collector=max_raw_per_collector,
            )

    if rank:
        summary["ranking"] = _run_rankings(
            session=session,
            profile_ids=profile_ids or [],
            all_profiles=all_profiles,
            rank_client=rank_client,
            rank_model=rank_model,
            rank_reasoning_effort=rank_reasoning_effort,
            rank_limit_per_profile=rank_limit_per_profile,
        )

    _write_exports(
        session=session,
        output_paths=output_paths,
        summary=summary,
        export_csv_enabled=export_csv,
        export_top_jobs_enabled=export_top_jobs,
        profile_id=_single_profile_id(profile_ids),
        ranked_only=rank,
    )

    summary["finished_at"] = _utc_now()
    write_run_summary(summary, output_paths["run_summary_json"])
    write_run_summary(summary, output_paths["latest_run_summary_json"])
    return summary


def _run_global_serpapi_collectors(
    *,
    summary: dict[str, Any],
    api_key: str,
    config: dict[str, Any],
    session: Session,
    include_serpapi_google_jobs: bool,
    include_serpapi_linkedin_public: bool,
    max_raw_per_collector: int | None,
) -> None:
    if include_serpapi_google_jobs:
        _add_collector(summary, "serpapi_google_jobs")
        google_summary = collect_serpapi_google_jobs_to_db(
            api_key,
            config,
            session,
            max_raw=max_raw_per_collector,
        )
        summary["global"]["serpapi_google_jobs"] = google_summary
        _add_to_totals(summary["totals"], google_summary)

    if include_serpapi_linkedin_public:
        _add_collector(summary, "serpapi_linkedin_public")
        linkedin_summary = collect_serpapi_linkedin_public_to_db(
            api_key,
            config,
            session,
            max_raw=max_raw_per_collector,
        )
        summary["global"]["serpapi_linkedin_public"] = linkedin_summary
        _add_to_totals(summary["totals"], linkedin_summary)


def _run_profile_serpapi_collectors(
    *,
    summary: dict[str, Any],
    api_key: str,
    config: dict[str, Any],
    session: Session,
    profile_ids: list[str],
    include_serpapi_google_jobs: bool,
    include_serpapi_linkedin_public: bool,
    max_raw_per_collector: int | None,
) -> None:
    for profile_id in profile_ids:
        profile_summary = summary["per_profile"].setdefault(profile_id, {})

        if include_serpapi_google_jobs:
            _add_collector(summary, "serpapi_google_jobs")
            google_summary = collect_serpapi_google_jobs_to_db(
                api_key,
                config,
                session,
                profile_id=profile_id,
                max_raw=max_raw_per_collector,
            )
            profile_summary["serpapi_google_jobs"] = google_summary
            _add_to_totals(summary["totals"], google_summary)

        if include_serpapi_linkedin_public:
            _add_collector(summary, "serpapi_linkedin_public")
            linkedin_summary = collect_serpapi_linkedin_public_to_db(
                api_key,
                config,
                session,
                profile_id=profile_id,
                max_raw=max_raw_per_collector,
            )
            profile_summary["serpapi_linkedin_public"] = linkedin_summary
            _add_to_totals(summary["totals"], linkedin_summary)


def _write_exports(
    *,
    session: Session,
    output_paths: dict[str, Path],
    summary: dict[str, Any],
    export_csv_enabled: bool,
    export_top_jobs_enabled: bool,
    profile_id: str | None,
    ranked_only: bool,
) -> None:
    outputs = summary["outputs"]

    if export_csv_enabled:
        outputs["jobs_csv_rows"] = export_jobs_to_csv(
            session,
            output_paths["jobs_csv"],
            profile_id=profile_id,
            ranked_only=ranked_only,
        )
        outputs["latest_jobs_csv_rows"] = export_jobs_to_csv(
            session,
            output_paths["latest_jobs_csv"],
            profile_id=profile_id,
            ranked_only=ranked_only,
        )

    if export_top_jobs_enabled:
        outputs["top_jobs_md_rows"] = export_top_jobs_markdown(
            session,
            output_paths["top_jobs_md"],
            profile_id=profile_id,
            ranked_only=ranked_only,
        )
        outputs["latest_top_jobs_md_rows"] = export_top_jobs_markdown(
            session,
            output_paths["latest_top_jobs_md"],
            profile_id=profile_id,
            ranked_only=ranked_only,
        )


def _empty_run_summary(
    *,
    run_date: date,
    started_at: str,
    profile_ids: list[str] | None,
    output_paths: dict[str, Path],
) -> dict[str, Any]:
    return {
        "run_date": run_date.strftime("%Y-%m-%d"),
        "started_at": started_at,
        "finished_at": None,
        "profiles_run": profile_ids or [],
        "collectors_run": [],
        "totals": _empty_totals(),
        "per_profile": {},
        "global": {},
        "ranking": {},
        "outputs": {
            "jobs_csv": str(output_paths["jobs_csv"]),
            "top_jobs_md": str(output_paths["top_jobs_md"]),
            "run_summary_json": str(output_paths["run_summary_json"]),
            "latest_jobs_csv": str(output_paths["latest_jobs_csv"]),
            "latest_top_jobs_md": str(output_paths["latest_top_jobs_md"]),
            "latest_run_summary_json": str(output_paths["latest_run_summary_json"]),
        },
    }


def _empty_totals() -> dict[str, int]:
    totals = {key: 0 for key in SUMMARY_COUNT_KEYS}
    totals["total_errors"] = 0
    return totals


def _add_to_totals(totals: dict[str, int], collection_summary: dict[str, Any]) -> None:
    for key in SUMMARY_COUNT_KEYS:
        totals[key] += int(collection_summary.get(key) or 0)
    totals["total_errors"] += len(collection_summary.get("errors") or [])


def _add_collector(summary: dict[str, Any], collector_name: str) -> None:
    if collector_name not in summary["collectors_run"]:
        summary["collectors_run"].append(collector_name)


def _resolve_profiles(profiles: list[str] | None, all_profiles: bool) -> list[str] | None:
    if all_profiles:
        return list_profile_ids()
    if profiles:
        return profiles
    return None


def _run_rankings(
    *,
    session: Session,
    profile_ids: list[str],
    all_profiles: bool,
    rank_client: Any | None,
    rank_model: str | None,
    rank_reasoning_effort: str | None,
    rank_limit_per_profile: int,
) -> dict[str, Any]:
    client = rank_client or get_openai_client()
    model = rank_model or get_rank_model()
    reasoning_effort = rank_reasoning_effort or get_reasoning_effort()

    if all_profiles:
        return rank_jobs_for_all_profiles(
            session=session,
            client=client,
            model=model,
            limit_per_profile=rank_limit_per_profile,
            reasoning_effort=reasoning_effort,
        )

    profile_summaries = {
        profile_id: rank_jobs_for_profile(
            profile_id=profile_id,
            session=session,
            client=client,
            model=model,
            limit=rank_limit_per_profile,
            reasoning_effort=reasoning_effort,
        )
        for profile_id in profile_ids
    }

    return {
        "model": model,
        "reasoning_effort": reasoning_effort,
        "profiles": profile_summaries,
        "total_candidates": sum(
            profile_summary["total_candidates"] for profile_summary in profile_summaries.values()
        ),
        "total_ranked": sum(
            profile_summary["total_ranked"] for profile_summary in profile_summaries.values()
        ),
        "total_skipped_cached": sum(
            profile_summary["total_skipped_cached"]
            for profile_summary in profile_summaries.values()
        ),
        "total_errors": sum(
            profile_summary["total_errors"] for profile_summary in profile_summaries.values()
        ),
    }


def _single_profile_id(profile_ids: list[str] | None) -> str | None:
    if profile_ids is not None and len(profile_ids) == 1:
        return profile_ids[0]
    return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
