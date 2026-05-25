from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from jobfinder.ai.openai_client import (
    get_cover_model,
    get_openai_client,
    get_rank_model,
    get_reasoning_effort,
)
from jobfinder.config import load_sources_config
from jobfinder.cover_letter_pipeline import (
    compile_cover_letter_pdfs_for_profile,
    generate_cover_letters_for_profile,
)
from jobfinder.db import HANDSHAKE_EXPORTS_DIR
from jobfinder.exporters import (
    export_jobs_to_csv,
    export_near_misses_markdown,
    export_top_jobs_markdown,
)
from jobfinder.pipeline import (
    QUALITY_COUNT_KEYS,
    collect_handshake_csv_to_db,
    collect_serpapi_google_jobs_to_db,
    collect_serpapi_linkedin_public_to_db,
)
from jobfinder.profiles import list_profile_ids
from jobfinder.ranking_pipeline import rank_jobs_for_profile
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
    *QUALITY_COUNT_KEYS,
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
    export_near_misses: bool = True,
    output_date: date | None = None,
    rank: bool = False,
    rank_limit_per_profile: int = 20,
    rank_client: Any | None = None,
    rank_model: str | None = None,
    rank_reasoning_effort: str | None = None,
    max_raw_per_collector: int | None = None,
    cover_letters: bool = False,
    compile_pdfs: bool = False,
    cover_client: Any | None = None,
    cover_model: str | None = None,
    cover_reasoning_effort: str | None = None,
    cover_letter_limit_per_profile: int = 3,
    cover_letter_min_score: float | None = 6.0,
    include_low_priority_cover_letters: bool = False,
    clean_output: bool = False,
    force_cover_letters: bool = False,
    force_pdfs: bool = False,
    compiler: str = "pdflatex",
    include_low_priority: bool = False,
    include_location_mismatch: bool = False,
    show_existing_cover_paths: bool = False,
    near_misses_limit: int = 10,
    near_misses_min_score: float = 5.0,
) -> dict[str, Any]:
    if profiles and all_profiles:
        raise ValueError("Use either profiles or all_profiles, not both.")

    serpapi_enabled = include_serpapi_google_jobs or include_serpapi_linkedin_public
    if serpapi_enabled and not (api_key and api_key.strip()):
        raise ValueError("SERPAPI_API_KEY is required when SerpAPI collectors are enabled.")

    profile_ids = _resolve_profiles(profiles, all_profiles)
    if rank and profile_ids is None:
        raise ValueError("Use --profile or --all-profiles when running with --rank.")
    if cover_letters and profile_ids is None:
        raise ValueError("Use --profile or --all-profiles with --cover-letters.")
    if compile_pdfs and profile_ids is None:
        raise ValueError("Use --profile or --all-profiles with --compile-pdfs.")

    run_date = output_date or date.today()
    started_at = _utc_now()
    output_paths = create_run_output_dirs(run_date)
    config = load_sources_config() if serpapi_enabled else {}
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

    try:
        if rank:
            summary["ranking"] = _run_rankings(
                session=session,
                profile_ids=profile_ids or [],
                rank_client=rank_client,
                rank_model=rank_model,
                rank_reasoning_effort=rank_reasoning_effort,
                rank_limit_per_profile=rank_limit_per_profile,
            )

        if cover_letters:
            summary["cover_letters"] = _run_cover_letters(
                session=session,
                profile_ids=profile_ids or [],
                cover_client=cover_client,
                cover_model=cover_model,
                cover_reasoning_effort=cover_reasoning_effort,
                cover_letter_limit_per_profile=cover_letter_limit_per_profile,
                cover_letter_min_score=cover_letter_min_score,
                include_low_priority_cover_letters=include_low_priority_cover_letters,
                clean_output=clean_output,
                force_cover_letters=force_cover_letters,
            )

        if compile_pdfs:
            summary["pdfs"] = _run_pdf_compilation(
                session=session,
                profile_ids=profile_ids or [],
                compiler=compiler,
                cover_letter_limit_per_profile=cover_letter_limit_per_profile,
                clean_output=clean_output,
                force_pdfs=force_pdfs,
            )
    finally:
        ranked_only = bool(rank or cover_letters or compile_pdfs)
        _write_exports(
            session=session,
            output_paths=output_paths,
            summary=summary,
            export_csv_enabled=export_csv,
            export_top_jobs_enabled=export_top_jobs,
            export_near_misses_enabled=bool(export_near_misses and rank),
            profile_id=_single_profile_id(profile_ids),
            ranked_only=ranked_only,
            include_low_priority=include_low_priority,
            include_location_mismatch=include_location_mismatch,
            include_cover_paths=bool(cover_letters or compile_pdfs or show_existing_cover_paths),
            near_misses_limit=near_misses_limit,
            near_misses_min_score=near_misses_min_score,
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


def _run_rankings(
    *,
    session: Session,
    profile_ids: list[str],
    rank_client: Any | None,
    rank_model: str | None,
    rank_reasoning_effort: str | None,
    rank_limit_per_profile: int,
) -> dict[str, Any]:
    client = rank_client or get_openai_client()
    model = rank_model or get_rank_model()
    reasoning_effort = rank_reasoning_effort or get_reasoning_effort()
    profile_summaries: dict[str, dict[str, Any]] = {}

    for profile_id in profile_ids:
        try:
            profile_summaries[profile_id] = rank_jobs_for_profile(
                profile_id=profile_id,
                session=session,
                client=client,
                model=model,
                limit=rank_limit_per_profile,
                reasoning_effort=reasoning_effort,
            )
        except Exception as error:
            profile_summaries[profile_id] = {
                "profile_id": profile_id,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "total_candidates": 0,
                "total_ranked": 0,
                "total_skipped_cached": 0,
                "total_errors": 1,
                "errors": [str(error)],
            }

    errors = _stage_errors(profile_summaries)
    return {
        "enabled": True,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "profiles": profile_summaries,
        "profiles_ranked": [
            profile_id
            for profile_id, profile_summary in profile_summaries.items()
            if profile_summary.get("total_ranked", 0) > 0
        ],
        "total_candidates": _sum_profile_key(profile_summaries, "total_candidates"),
        "total_ranked": _sum_profile_key(profile_summaries, "total_ranked"),
        "total_skipped_cached": _sum_profile_key(profile_summaries, "total_skipped_cached"),
        "total_ranking_errors": _sum_profile_key(profile_summaries, "total_errors"),
        "total_errors": _sum_profile_key(profile_summaries, "total_errors"),
        "errors": errors,
    }


def _run_cover_letters(
    *,
    session: Session,
    profile_ids: list[str],
    cover_client: Any | None,
    cover_model: str | None,
    cover_reasoning_effort: str | None,
    cover_letter_limit_per_profile: int,
    cover_letter_min_score: float | None,
    include_low_priority_cover_letters: bool,
    clean_output: bool,
    force_cover_letters: bool,
) -> dict[str, Any]:
    client = cover_client or get_openai_client()
    model = cover_model or get_cover_model()
    reasoning_effort = cover_reasoning_effort or get_reasoning_effort()
    profile_summaries: dict[str, dict[str, Any]] = {}

    for profile_id in profile_ids:
        try:
            profile_summaries[profile_id] = generate_cover_letters_for_profile(
                profile_id=profile_id,
                session=session,
                client=client,
                model=model,
                limit=cover_letter_limit_per_profile,
                min_score=cover_letter_min_score,
                include_low_priority=include_low_priority_cover_letters,
                reasoning_effort=reasoning_effort,
                force=force_cover_letters,
                clean_output=clean_output,
            )
        except Exception as error:
            profile_summaries[profile_id] = {
                "profile_id": profile_id,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "total_candidates": 0,
                "total_generated": 0,
                "total_errors": 1,
                "outputs": [],
                "errors": [str(error)],
            }

    return {
        "enabled": True,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "profiles": profile_summaries,
        "total_candidates": _sum_profile_key(profile_summaries, "total_candidates"),
        "total_generated": _sum_profile_key(profile_summaries, "total_generated"),
        "total_errors": _sum_profile_key(profile_summaries, "total_errors"),
        "outputs": _stage_outputs(profile_summaries),
        "errors": _stage_errors(profile_summaries),
    }


def _run_pdf_compilation(
    *,
    session: Session,
    profile_ids: list[str],
    compiler: str,
    cover_letter_limit_per_profile: int,
    clean_output: bool,
    force_pdfs: bool,
) -> dict[str, Any]:
    profile_summaries: dict[str, dict[str, Any]] = {}

    for profile_id in profile_ids:
        try:
            profile_summaries[profile_id] = compile_cover_letter_pdfs_for_profile(
                profile_id=profile_id,
                session=session,
                compiler=compiler,
                limit=cover_letter_limit_per_profile,
                force=force_pdfs,
                clean_output=clean_output,
            )
        except Exception as error:
            profile_summaries[profile_id] = {
                "profile_id": profile_id,
                "compiler": compiler,
                "total_candidates": 0,
                "total_compiled": 0,
                "total_errors": 1,
                "outputs": [],
                "errors": [str(error)],
            }

    return {
        "enabled": True,
        "compiler": compiler,
        "profiles": profile_summaries,
        "total_candidates": _sum_profile_key(profile_summaries, "total_candidates"),
        "total_compiled": _sum_profile_key(profile_summaries, "total_compiled"),
        "total_errors": _sum_profile_key(profile_summaries, "total_errors"),
        "outputs": _stage_outputs(profile_summaries),
        "errors": _stage_errors(profile_summaries),
    }


def _write_exports(
    *,
    session: Session,
    output_paths: dict[str, Path],
    summary: dict[str, Any],
    export_csv_enabled: bool,
    export_top_jobs_enabled: bool,
    export_near_misses_enabled: bool,
    profile_id: str | None,
    ranked_only: bool,
    include_low_priority: bool,
    include_location_mismatch: bool,
    include_cover_paths: bool,
    near_misses_limit: int,
    near_misses_min_score: float,
) -> None:
    outputs = summary["outputs"]
    exports = summary["exports"]

    if export_csv_enabled:
        try:
            outputs["jobs_csv_rows"] = export_jobs_to_csv(
                session,
                output_paths["jobs_csv"],
                profile_id=profile_id,
                ranked_only=ranked_only,
                include_cover_paths=include_cover_paths,
            )
            outputs["latest_jobs_csv_rows"] = export_jobs_to_csv(
                session,
                output_paths["latest_jobs_csv"],
                profile_id=profile_id,
                ranked_only=ranked_only,
                include_cover_paths=include_cover_paths,
            )
        except Exception as error:
            exports["errors"].append(f"csv: {error}")

    if export_top_jobs_enabled:
        try:
            outputs["top_jobs_md_rows"] = export_top_jobs_markdown(
                session,
                output_paths["top_jobs_md"],
                profile_id=profile_id,
                ranked_only=ranked_only,
                include_low_priority=include_low_priority,
                include_location_mismatch=include_location_mismatch,
                include_cover_paths=include_cover_paths,
            )
            outputs["latest_top_jobs_md_rows"] = export_top_jobs_markdown(
                session,
                output_paths["latest_top_jobs_md"],
                profile_id=profile_id,
                ranked_only=ranked_only,
                include_low_priority=include_low_priority,
                include_location_mismatch=include_location_mismatch,
                include_cover_paths=include_cover_paths,
            )
        except Exception as error:
            exports["errors"].append(f"top_jobs: {error}")

    if export_near_misses_enabled:
        summary["near_misses"] = {
            "enabled": True,
            "total_candidates_considered": 0,
            "total_exported": 0,
            "min_score": near_misses_min_score,
            "limit": near_misses_limit,
            "total_errors": 0,
            "errors": [],
        }
        try:
            near_misses_summary = export_near_misses_markdown(
                session,
                output_paths["near_misses_md"],
                profile_id=profile_id,
                limit=near_misses_limit,
                min_score=near_misses_min_score,
                include_location_mismatch=include_location_mismatch,
                include_low_priority=True,
                include_cover_paths=include_cover_paths,
            )
            latest_near_misses_summary = export_near_misses_markdown(
                session,
                output_paths["latest_near_misses_md"],
                profile_id=profile_id,
                limit=near_misses_limit,
                min_score=near_misses_min_score,
                include_location_mismatch=include_location_mismatch,
                include_low_priority=True,
                include_cover_paths=include_cover_paths,
            )
            summary["near_misses"].update(
                {
                    "total_candidates_considered": near_misses_summary[
                        "total_candidates_considered"
                    ],
                    "total_exported": near_misses_summary["total_exported"],
                    "path": str(output_paths["near_misses_md"]),
                    "latest_path": str(output_paths["latest_near_misses_md"]),
                }
            )
            outputs["near_misses_md_rows"] = near_misses_summary["total_exported"]
            outputs["latest_near_misses_md_rows"] = latest_near_misses_summary[
                "total_exported"
            ]
        except Exception as error:
            message = f"near_misses: {error}"
            exports["errors"].append(message)
            summary["near_misses"]["total_errors"] = 1
            summary["near_misses"]["errors"].append(str(error))
    else:
        summary["near_misses"] = {"enabled": False}


def _empty_run_summary(
    *,
    run_date: date,
    started_at: str,
    profile_ids: list[str] | None,
    output_paths: dict[str, Path],
) -> dict[str, Any]:
    output_strings = {
        "jobs_csv": str(output_paths["jobs_csv"]),
        "top_jobs_md": str(output_paths["top_jobs_md"]),
        "near_misses_md": str(output_paths["near_misses_md"]),
        "run_summary_json": str(output_paths["run_summary_json"]),
        "latest_jobs_csv": str(output_paths["latest_jobs_csv"]),
        "latest_top_jobs_md": str(output_paths["latest_top_jobs_md"]),
        "latest_near_misses_md": str(output_paths["latest_near_misses_md"]),
        "latest_run_summary_json": str(output_paths["latest_run_summary_json"]),
    }
    return {
        "run_date": run_date.strftime("%Y-%m-%d"),
        "started_at": started_at,
        "finished_at": None,
        "profiles_run": profile_ids or [],
        "collectors_run": [],
        "totals": _empty_totals(),
        "per_profile": {},
        "global": {},
        "ranking": {"enabled": False},
        "cover_letters": {"enabled": False},
        "pdfs": {"enabled": False},
        "near_misses": {"enabled": False},
        "exports": {
            "jobs_csv_path": output_strings["jobs_csv"],
            "top_jobs_md_path": output_strings["top_jobs_md"],
            "near_misses_md_path": output_strings["near_misses_md"],
            "run_summary_path": output_strings["run_summary_json"],
            "latest_jobs_csv_path": output_strings["latest_jobs_csv"],
            "latest_top_jobs_md_path": output_strings["latest_top_jobs_md"],
            "latest_near_misses_md_path": output_strings["latest_near_misses_md"],
            "latest_run_summary_path": output_strings["latest_run_summary_json"],
            "errors": [],
        },
        "outputs": output_strings,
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


def _single_profile_id(profile_ids: list[str] | None) -> str | None:
    if profile_ids is not None and len(profile_ids) == 1:
        return profile_ids[0]
    return None


def _sum_profile_key(profile_summaries: dict[str, dict[str, Any]], key: str) -> int:
    return sum(int(profile_summary.get(key) or 0) for profile_summary in profile_summaries.values())


def _stage_outputs(profile_summaries: dict[str, dict[str, Any]]) -> list[str]:
    return [
        output
        for profile_summary in profile_summaries.values()
        for output in profile_summary.get("outputs", [])
    ]


def _stage_errors(profile_summaries: dict[str, dict[str, Any]]) -> list[str]:
    return [
        f"{profile_id}: {error}"
        for profile_id, profile_summary in profile_summaries.items()
        for error in profile_summary.get("errors", [])
    ]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
