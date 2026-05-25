from __future__ import annotations

import os
from pathlib import Path

import typer
from dotenv import load_dotenv

from jobfinder.ai.openai_client import (
    get_cover_model,
    get_openai_client,
    get_rank_model,
    get_reasoning_effort,
)
from jobfinder.config import load_sources_config
from jobfinder.cover_letter_pipeline import (
    compile_cover_letter_pdfs_for_all_profiles,
    compile_cover_letter_pdfs_for_profile,
    generate_cover_letters_for_all_profiles,
    generate_cover_letters_for_profile,
)
from jobfinder.db import HANDSHAKE_EXPORTS_DIR, get_session, init_database
from jobfinder.exporters import (
    export_jobs_to_csv,
    export_near_misses_markdown,
    export_top_jobs_markdown,
)
from jobfinder.exporters.markdown_exporter import DEFAULT_MARKDOWN_STATUSES
from jobfinder.orchestrator import run_profile_collection
from jobfinder.pipeline import (
    collect_handshake_csv_to_db,
    collect_serpapi_google_jobs_to_db,
    collect_serpapi_linkedin_public_to_db,
)
from jobfinder.pdf_compiler import (
    LOCKED_PDF_MESSAGE,
    LatexCompilerNotFoundError,
    find_latex_compiler,
)
from jobfinder.profiles import list_profile_ids, load_profile_search_queries
from jobfinder.query_builder import build_queries_from_search_intent, merge_manual_and_generated_queries
from jobfinder.ranking_pipeline import rank_jobs_for_all_profiles, rank_jobs_for_profile


app = typer.Typer(help="Fall Internship Finder command line interface.")
db_app = typer.Typer(help="Database commands.")
collect_app = typer.Typer(help="Collection commands.")
export_app = typer.Typer(help="Export commands.")
profiles_app = typer.Typer(help="Profile commands.")
run_app = typer.Typer(help="Daily-style orchestration commands.")
rank_app = typer.Typer(help="OpenAI ranking commands.")
cover_app = typer.Typer(help="LaTeX cover letter commands.")


@db_app.command("init")
def init_db() -> None:
    """Create the SQLite database and all Phase 1 schema tables."""
    db_path = init_database()
    typer.echo(f"Database initialized successfully at: {db_path}")


app.add_typer(db_app, name="db")


@collect_app.command("handshake-csv")
def collect_handshake_csv(
    directory: Path = typer.Option(
        HANDSHAKE_EXPORTS_DIR,
        "--directory",
        "-d",
        help="Directory containing manually exported Handshake CSV files.",
    ),
) -> None:
    """Read manually exported Handshake CSV files into the local database."""
    init_database()
    with get_session() as session:
        summary = collect_handshake_csv_to_db(directory, session)

    _print_collection_summary("Handshake CSV collection complete.", summary)


@collect_app.command("serpapi-google-jobs")
def collect_serpapi_google_jobs(
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Use search queries from profile/<profile_id>/search_queries.yaml.",
    ),
    all_profiles: bool = typer.Option(
        False,
        "--all-profiles",
        help="Run once for every valid profile folder.",
    ),
    max_raw: int | None = typer.Option(
        None,
        "--max-raw",
        min=0,
        help="Maximum collected raw jobs to process after collection.",
    ),
) -> None:
    """Collect public job postings from SerpAPI Google Jobs."""
    profile_ids = _profile_ids_for_collection(profile, all_profiles)
    api_key = _load_serpapi_api_key()
    config = load_sources_config()

    init_database()
    with get_session() as session:
        if profile_ids is None:
            summary = collect_serpapi_google_jobs_to_db(
                api_key,
                config,
                session,
                max_raw=max_raw,
            )
        else:
            summaries = {
                profile_id: collect_serpapi_google_jobs_to_db(
                    api_key,
                    config,
                    session,
                    profile_id=profile_id,
                    max_raw=max_raw,
                )
                for profile_id in profile_ids
            }

    if profile_ids is None:
        _print_collection_summary("SerpAPI Google Jobs collection complete.", summary)
    elif all_profiles:
        _print_profile_collection_summaries(
            "SerpAPI Google Jobs collection complete for all profiles.",
            summaries,
        )
    else:
        _print_collection_summary(
            f"SerpAPI Google Jobs collection complete for profile: {profile_ids[0]}",
            summaries[profile_ids[0]],
        )


@collect_app.command("serpapi-linkedin-public")
def collect_serpapi_linkedin_public(
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Use search queries from profile/<profile_id>/search_queries.yaml.",
    ),
    all_profiles: bool = typer.Option(
        False,
        "--all-profiles",
        help="Run once for every valid profile folder.",
    ),
    max_raw: int | None = typer.Option(
        None,
        "--max-raw",
        min=0,
        help="Maximum collected raw jobs to process after collection.",
    ),
) -> None:
    """Collect public LinkedIn job URLs from SerpAPI Google Search results."""
    profile_ids = _profile_ids_for_collection(profile, all_profiles)
    api_key = _load_serpapi_api_key()
    config = load_sources_config()

    init_database()
    with get_session() as session:
        if profile_ids is None:
            summary = collect_serpapi_linkedin_public_to_db(
                api_key,
                config,
                session,
                max_raw=max_raw,
            )
        else:
            summaries = {
                profile_id: collect_serpapi_linkedin_public_to_db(
                    api_key,
                    config,
                    session,
                    profile_id=profile_id,
                    max_raw=max_raw,
                )
                for profile_id in profile_ids
            }

    if profile_ids is None:
        _print_collection_summary("SerpAPI LinkedIn public search collection complete.", summary)
    elif all_profiles:
        _print_profile_collection_summaries(
            "SerpAPI LinkedIn public search collection complete for all profiles.",
            summaries,
        )
    else:
        _print_collection_summary(
            f"SerpAPI LinkedIn public search collection complete for profile: {profile_ids[0]}",
            summaries[profile_ids[0]],
        )


app.add_typer(collect_app, name="collect")


@export_app.command("csv")
def export_csv(
    output: Path = typer.Option(
        Path("outputs/latest/jobs.csv"),
        "--output",
        "-o",
        help="CSV output path.",
    ),
    only_new: bool = typer.Option(
        False,
        "--only-new/--all",
        help="Export only jobs with status 'new'.",
    ),
    eligible_only: bool = typer.Option(
        False,
        "--eligible-only",
        help="Export only eligible and maybe jobs.",
    ),
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Include ranking fields for this profile.",
    ),
    ranked_only: bool = typer.Option(
        False,
        "--ranked-only",
        help="Export only jobs with profile-specific rankings.",
    ),
    include_skips: bool = typer.Option(
        False,
        "--include-skips",
        help="When exporting ranked profile rows, include skip recommendations.",
    ),
    include_cover_paths: bool = typer.Option(
        True,
        "--include-cover-paths/--hide-cover-paths",
        help="Show existing cover-letter TEX/PDF paths when files exist.",
    ),
) -> None:
    """Export jobs from SQLite to CSV."""
    init_database()
    eligibility_statuses = DEFAULT_MARKDOWN_STATUSES if eligible_only else None
    with get_session() as session:
        count = export_jobs_to_csv(
            session=session,
            output_path=output,
            only_new=only_new,
            eligibility_statuses=eligibility_statuses,
            profile_id=profile,
            ranked_only=ranked_only,
            include_skips=include_skips,
            include_cover_paths=include_cover_paths,
        )

    typer.echo(f"Exported {count} jobs to {output}")


@export_app.command("top-jobs")
def export_top_jobs(
    output: Path = typer.Option(
        Path("outputs/latest/top_jobs.md"),
        "--output",
        "-o",
        help="Markdown output path.",
    ),
    limit: int = typer.Option(25, "--limit", "-n", help="Maximum jobs to include."),
    eligible_only: bool = typer.Option(
        False,
        "--eligible-only",
        help="Export only eligible and maybe jobs.",
    ),
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Include ranking fields for this profile.",
    ),
    ranked_only: bool = typer.Option(
        False,
        "--ranked-only",
        help="Export only jobs with profile-specific rankings.",
    ),
    include_skips: bool = typer.Option(
        False,
        "--include-skips",
        help="When exporting ranked profile rows, include skip recommendations.",
    ),
    include_low_priority: bool = typer.Option(
        False,
        "--include-low-priority",
        help="Include low-priority maybe jobs in top jobs.",
    ),
    include_location_mismatch: bool = typer.Option(
        False,
        "--include-location-mismatch",
        help="Include ranked jobs with location mismatch warnings.",
    ),
    include_cover_paths: bool = typer.Option(
        True,
        "--include-cover-paths/--hide-cover-paths",
        help="Show existing cover-letter TEX/PDF paths when files exist.",
    ),
) -> None:
    """Export a Markdown summary of top local jobs."""
    init_database()
    eligibility_statuses = DEFAULT_MARKDOWN_STATUSES if eligible_only else None
    with get_session() as session:
        count = export_top_jobs_markdown(
            session=session,
            output_path=output,
            limit=limit,
            eligibility_statuses=eligibility_statuses,
            profile_id=profile,
            ranked_only=ranked_only,
            include_skips=include_skips,
            include_low_priority=include_low_priority,
            include_location_mismatch=include_location_mismatch,
            include_cover_paths=include_cover_paths,
        )

    typer.echo(f"Exported {count} top jobs to {output}")


@export_app.command("near-misses")
def export_near_misses(
    output: Path = typer.Option(
        Path("outputs/latest/near_misses.md"),
        "--output",
        "-o",
        help="Markdown output path.",
    ),
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Include ranking fields for this profile.",
    ),
    all_profiles: bool = typer.Option(
        False,
        "--all-profiles",
        help="Review ranked near misses across every profile.",
    ),
    ranked_only: bool = typer.Option(
        True,
        "--ranked-only/--no-ranked-only",
        help="Accepted for consistency; near misses are always ranked rows.",
    ),
    min_score: float = typer.Option(
        5.0,
        "--min-score",
        help="Minimum final fit score to include.",
    ),
    limit: int = typer.Option(
        10,
        "--limit",
        "-n",
        help="Maximum near misses to include.",
    ),
    include_location_mismatch: bool = typer.Option(
        False,
        "--include-location-mismatch",
        help="Include clear location mismatch jobs in near misses.",
    ),
    include_low_priority: bool = typer.Option(
        True,
        "--include-low-priority/--no-include-low-priority",
        help="Include low-priority maybe jobs.",
    ),
    show_existing_cover_paths: bool = typer.Option(
        False,
        "--show-existing-cover-paths",
        help="Show existing cover-letter paths when files exist.",
    ),
) -> None:
    """Export ranked near-miss jobs for manual review."""
    if profile and all_profiles:
        raise typer.BadParameter("Use either --profile or --all-profiles, not both.")
    _ = ranked_only
    init_database()
    with get_session() as session:
        summary = export_near_misses_markdown(
            session=session,
            output_path=output,
            profile_id=None if all_profiles else profile,
            min_score=min_score,
            limit=limit,
            include_location_mismatch=include_location_mismatch,
            include_low_priority=include_low_priority,
            include_cover_paths=show_existing_cover_paths,
        )

    typer.echo(f"Exported {summary['total_exported']} near misses to {output}")


app.add_typer(export_app, name="export")


@profiles_app.command("list")
def list_profiles() -> None:
    """List available profile IDs."""
    profile_ids = list_profile_ids()
    typer.echo("Available profiles:")
    for profile_id in profile_ids:
        typer.echo(f"- {profile_id}")


@profiles_app.command("preview-queries")
def preview_profile_queries(
    profile: str = typer.Option(
        ...,
        "--profile",
        help="Profile ID to preview.",
    ),
) -> None:
    """Preview manual, generated, and merged profile queries without network calls."""
    profile_queries = load_profile_search_queries(profile)
    manual_queries = profile_queries.get("queries", {})
    generated_queries = build_queries_from_search_intent(profile_queries.get("search_intent", {}))
    merged_queries = merge_manual_and_generated_queries(profile_queries)

    typer.echo(f"Profile query preview: {profile}")
    _print_query_preview_section("google_jobs", manual_queries, generated_queries, merged_queries)
    _print_query_preview_section(
        "linkedin_public",
        manual_queries,
        generated_queries,
        merged_queries,
    )


app.add_typer(profiles_app, name="profiles")


@rank_app.command("profile")
def rank_profile(
    profile: str = typer.Option(
        ...,
        "--profile",
        help="Profile ID to rank against.",
    ),
    limit: int = typer.Option(20, "--limit", "-n", help="Maximum jobs to rank."),
) -> None:
    """Rank eligible jobs against one profile using OpenAI."""
    init_database()
    client, model, reasoning_effort = _load_openai_client_and_model()
    with get_session() as session:
        summary = rank_jobs_for_profile(
            profile_id=profile,
            session=session,
            client=client,
            model=model,
            limit=limit,
            reasoning_effort=reasoning_effort,
        )

    _print_ranking_summary(f"Ranking complete for profile: {profile}", summary)


@rank_app.command("all")
def rank_all(
    limit_per_profile: int = typer.Option(
        20,
        "--limit-per-profile",
        "-n",
        help="Maximum jobs to rank per profile.",
    ),
) -> None:
    """Rank eligible jobs against every profile using OpenAI."""
    init_database()
    client, model, reasoning_effort = _load_openai_client_and_model()
    with get_session() as session:
        summary = rank_jobs_for_all_profiles(
            session=session,
            client=client,
            model=model,
            limit_per_profile=limit_per_profile,
            reasoning_effort=reasoning_effort,
        )

    typer.echo("Ranking complete for all profiles.")
    for profile_id, profile_summary in summary["profiles"].items():
        typer.echo("")
        _print_ranking_summary(f"Profile: {profile_id}", profile_summary)


app.add_typer(rank_app, name="rank")


@cover_app.command("profile")
def cover_profile(
    profile: str = typer.Option(
        ...,
        "--profile",
        help="Profile ID to generate cover letters for.",
    ),
    limit: int = typer.Option(3, "--limit", "-n", help="Maximum cover letters to generate."),
    min_score: float | None = typer.Option(
        6.0,
        "--min-score",
        help="Minimum final fit score to include.",
    ),
    include_maybe: bool = typer.Option(
        True,
        "--include-maybe/--no-include-maybe",
        help="Include maybe recommendations.",
    ),
    include_apply: bool = typer.Option(
        True,
        "--include-apply/--no-include-apply",
        help="Include apply recommendations.",
    ),
    include_skips: bool = typer.Option(
        False,
        "--include-skips",
        help="Debug only: include skipped recommendations in candidate selection.",
    ),
    include_low_priority: bool = typer.Option(
        False,
        "--include-low-priority",
        help="Include low-priority maybe recommendations when otherwise eligible.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Regenerate existing .tex files and clear stale PDF paths.",
    ),
    clean_output: bool = typer.Option(
        False,
        "--clean-output",
        help="Remove stale generated cover-letter files for this profile before generating.",
    ),
) -> None:
    """Generate LaTeX .tex cover letters for ranked jobs in one profile."""
    init_database()
    client, model, reasoning_effort = _load_openai_client_and_cover_model()
    with get_session() as session:
        summary = generate_cover_letters_for_profile(
            profile_id=profile,
            session=session,
            client=client,
            model=model,
            limit=limit,
            min_score=min_score,
            include_maybe=include_maybe,
            include_apply=include_apply,
            include_skips=include_skips,
            include_low_priority=include_low_priority,
            reasoning_effort=reasoning_effort,
            force=force,
            clean_output=clean_output,
        )

    _print_cover_letter_summary(f"Cover letters complete for profile: {profile}", summary)


@cover_app.command("all")
def cover_all(
    limit_per_profile: int = typer.Option(
        3,
        "--limit-per-profile",
        "-n",
        help="Maximum cover letters to generate per profile.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Regenerate existing .tex files and clear stale PDF paths.",
    ),
    min_score: float | None = typer.Option(
        6.0,
        "--min-score",
        help="Minimum final fit score to include.",
    ),
    include_maybe: bool = typer.Option(
        True,
        "--include-maybe/--no-include-maybe",
        help="Include maybe recommendations.",
    ),
    include_apply: bool = typer.Option(
        True,
        "--include-apply/--no-include-apply",
        help="Include apply recommendations.",
    ),
    include_skips: bool = typer.Option(
        False,
        "--include-skips",
        help="Debug only: include skipped recommendations in candidate selection.",
    ),
    include_low_priority: bool = typer.Option(
        False,
        "--include-low-priority",
        help="Include low-priority maybe recommendations when otherwise eligible.",
    ),
    clean_output: bool = typer.Option(
        False,
        "--clean-output",
        help="Remove stale generated cover-letter files for each profile before generating.",
    ),
) -> None:
    """Generate LaTeX .tex cover letters for ranked jobs in every profile."""
    init_database()
    client, model, reasoning_effort = _load_openai_client_and_cover_model()
    with get_session() as session:
        summary = generate_cover_letters_for_all_profiles(
            session=session,
            client=client,
            model=model,
            limit_per_profile=limit_per_profile,
            min_score=min_score,
            include_maybe=include_maybe,
            include_apply=include_apply,
            include_skips=include_skips,
            include_low_priority=include_low_priority,
            reasoning_effort=reasoning_effort,
            force=force,
            clean_output=clean_output,
        )

    typer.echo("Cover letters complete for all profiles.")
    typer.echo(f"Model: {summary['model']}")
    typer.echo(f"Reasoning effort: {summary.get('reasoning_effort') or 'not sent'}")
    typer.echo(f"Candidates: {summary['total_candidates']}")
    typer.echo(f"Generated: {summary['total_generated']}")
    typer.echo(f"Regenerated: {summary.get('total_regenerated', 0)}")
    typer.echo(f"Skipped existing: {summary.get('total_skipped_existing', 0)}")
    if summary.get("cleanup"):
        typer.echo(f"Cleaned files: {len(summary['cleanup'].get('files_removed', []))}")
    typer.echo(f"Errors: {summary['total_errors']}")
    for output in summary.get("outputs", []):
        typer.echo(f"- {output}")


@cover_app.command("compile-profile")
def cover_compile_profile(
    profile: str = typer.Option(
        ...,
        "--profile",
        help="Profile ID to compile cover letters for.",
    ),
    compiler: str = typer.Option(
        "pdflatex",
        "--compiler",
        help="LaTeX compiler command or path.",
    ),
    limit: int | None = typer.Option(
        None,
        "--limit",
        "-n",
        help="Maximum existing .tex cover letters to compile.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Recompile existing PDFs instead of skipping them.",
    ),
    clean_output: bool = typer.Option(
        False,
        "--clean-output",
        help="Remove stale PDFs and LaTeX auxiliary files before compiling.",
    ),
) -> None:
    """Compile existing cover letter .tex files to PDFs for one profile."""
    init_database()
    try:
        with get_session() as session:
            summary = compile_cover_letter_pdfs_for_profile(
                profile_id=profile,
                session=session,
                compiler=compiler,
                limit=limit,
                force=force,
                clean_output=clean_output,
            )
    except LatexCompilerNotFoundError as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error

    _print_pdf_compile_summary(f"Cover letter PDF compilation complete for profile: {profile}", summary)


@cover_app.command("compile-all")
def cover_compile_all(
    compiler: str = typer.Option(
        "pdflatex",
        "--compiler",
        help="LaTeX compiler command or path.",
    ),
    limit_per_profile: int | None = typer.Option(
        None,
        "--limit-per-profile",
        "-n",
        help="Maximum existing .tex cover letters to compile per profile.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Recompile existing PDFs instead of skipping them.",
    ),
    clean_output: bool = typer.Option(
        False,
        "--clean-output",
        help="Remove stale PDFs and LaTeX auxiliary files for each profile before compiling.",
    ),
) -> None:
    """Compile existing cover letter .tex files to PDFs for every profile."""
    init_database()
    try:
        with get_session() as session:
            summary = compile_cover_letter_pdfs_for_all_profiles(
                session=session,
                compiler=compiler,
                limit_per_profile=limit_per_profile,
                force=force,
                clean_output=clean_output,
            )
    except LatexCompilerNotFoundError as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error

    typer.echo("Cover letter PDF compilation complete for all profiles.")
    typer.echo(f"Compiler: {summary['compiler']}")
    typer.echo(f"Candidates: {summary['total_candidates']}")
    typer.echo(f"Compiled: {summary['total_compiled']}")
    typer.echo(f"Recompiled: {summary.get('total_recompiled', 0)}")
    typer.echo(f"Skipped existing: {summary.get('total_skipped_existing', 0)}")
    if summary.get("cleanup"):
        typer.echo(f"Cleaned files: {len(summary['cleanup'].get('files_removed', []))}")
    typer.echo(f"Errors: {summary['total_errors']}")
    if _has_locked_pdf_error(summary):
        typer.echo(
            "PDF appears to be open or locked. Close Adobe Acrobat/preview pane and rerun "
            "with --force --clean-output."
        )
    for output in summary.get("outputs", []):
        typer.echo(f"- {output}")
    for error in summary.get("errors", []):
        typer.echo(f"- {error}")


app.add_typer(cover_app, name="cover")


@run_app.command("daily")
def run_daily(
    profile: list[str] | None = typer.Option(
        None,
        "--profile",
        help="Run with one profile ID. May be supplied multiple times.",
    ),
    all_profiles: bool = typer.Option(
        False,
        "--all-profiles",
        help="Run once for every valid profile folder.",
    ),
    include_handshake: bool = typer.Option(
        False,
        "--include-handshake/--no-handshake",
        help="Include manually exported Handshake CSV ingestion.",
    ),
    include_serpapi_google_jobs: bool = typer.Option(
        True,
        "--serpapi-google-jobs/--no-serpapi-google-jobs",
        help="Include SerpAPI Google Jobs collection.",
    ),
    include_serpapi_linkedin_public: bool = typer.Option(
        True,
        "--serpapi-linkedin-public/--no-serpapi-linkedin-public",
        help="Include SerpAPI public LinkedIn URL discovery.",
    ),
    export_csv_enabled: bool = typer.Option(
        True,
        "--export-csv/--no-export-csv",
        help="Write CSV output files.",
    ),
    export_top_jobs_enabled: bool = typer.Option(
        True,
        "--export-top-jobs/--no-export-top-jobs",
        help="Write Markdown top-jobs output files.",
    ),
    near_misses_enabled: bool = typer.Option(
        True,
        "--near-misses/--no-near-misses",
        help="Write ranked near-misses review queue when --rank is enabled.",
    ),
    near_misses_limit: int = typer.Option(
        10,
        "--near-misses-limit",
        help="Maximum near-miss jobs to include.",
    ),
    near_misses_min_score: float = typer.Option(
        5.0,
        "--near-misses-min-score",
        help="Minimum final fit score for near misses.",
    ),
    rank: bool = typer.Option(
        False,
        "--rank/--no-rank",
        help="Rank collected eligible/maybe jobs against selected profiles.",
    ),
    rank_limit_per_profile: int = typer.Option(
        20,
        "--rank-limit-per-profile",
        help="Maximum jobs to rank per profile.",
    ),
    max_raw_per_collector: int | None = typer.Option(
        None,
        "--max-raw-per-collector",
        min=0,
        help="Maximum raw jobs to process per collector after collection.",
    ),
    cover_letters: bool = typer.Option(
        False,
        "--cover-letters/--no-cover-letters",
        help="Generate cover letter .tex files for selected profiles.",
    ),
    compile_pdfs: bool = typer.Option(
        False,
        "--compile-pdfs/--no-compile-pdfs",
        help="Compile existing/generated cover letter .tex files to PDFs.",
    ),
    cover_letter_limit_per_profile: int = typer.Option(
        3,
        "--cover-letter-limit-per-profile",
        help="Maximum cover letters/PDFs to generate or compile per profile.",
    ),
    cover_letter_min_score: float = typer.Option(
        6.0,
        "--cover-letter-min-score",
        help="Minimum final fit score for automatic cover-letter generation.",
    ),
    include_low_priority_cover_letters: bool = typer.Option(
        False,
        "--include-low-priority-cover-letters",
        help="Allow low-priority maybe jobs to receive cover letters.",
    ),
    clean_output: bool = typer.Option(
        False,
        "--clean-output",
        help="Remove stale generated cover-letter artifacts for selected profiles.",
    ),
    force_cover_letters: bool = typer.Option(
        False,
        "--force-cover-letters",
        help="Regenerate cover letters even when .tex paths already exist.",
    ),
    force_pdfs: bool = typer.Option(
        False,
        "--force-pdfs",
        help="Recompile PDFs even when PDF paths already exist.",
    ),
    compiler: str = typer.Option(
        "pdflatex",
        "--compiler",
        help="LaTeX compiler command or path for PDF compilation.",
    ),
    include_low_priority: bool = typer.Option(
        False,
        "--include-low-priority",
        help="Include low-priority maybe jobs in daily top_jobs.md.",
    ),
    include_location_mismatch: bool = typer.Option(
        False,
        "--include-location-mismatch",
        help="Include location-mismatch jobs in daily top_jobs.md.",
    ),
    show_existing_cover_paths: bool = typer.Option(
        False,
        "--show-existing-cover-paths",
        help="Show existing cover-letter paths even when --cover-letters is not requested.",
    ),
) -> None:
    """Collect, dedupe, filter, and export local daily-style outputs."""
    if profile and all_profiles:
        raise typer.BadParameter("Use either --profile or --all-profiles, not both.")
    if rank and not (profile or all_profiles):
        raise typer.BadParameter("Use --profile or --all-profiles with --rank.")
    if cover_letters and not (profile or all_profiles):
        raise typer.BadParameter("Use --profile or --all-profiles with --cover-letters.")
    if compile_pdfs and not (profile or all_profiles):
        raise typer.BadParameter("Use --profile or --all-profiles with --compile-pdfs.")

    serpapi_enabled = include_serpapi_google_jobs or include_serpapi_linkedin_public
    api_key = _load_serpapi_api_key() if serpapi_enabled else None
    rank_client = None
    rank_model = None
    rank_reasoning_effort = None
    cover_client = None
    cover_model = None
    cover_reasoning_effort = None

    if compile_pdfs and find_latex_compiler(compiler) is None:
        typer.echo("No LaTeX compiler found. Install MiKTeX or TeX Live, or pass --compiler.")
        raise typer.Exit(code=1)

    if rank and not cover_letters:
        rank_client, rank_model, rank_reasoning_effort = _load_openai_client_and_model()
    elif cover_letters and not rank:
        cover_client, cover_model, cover_reasoning_effort = _load_openai_cover_for_run()
    elif rank and cover_letters:
        try:
            openai_client = get_openai_client()
            reasoning_effort = get_reasoning_effort()
            rank_client = openai_client
            rank_model = get_rank_model()
            rank_reasoning_effort = reasoning_effort
            cover_client = openai_client
            cover_model = get_cover_model()
            cover_reasoning_effort = reasoning_effort
        except RuntimeError as error:
            if cover_letters and "OPENAI_API_KEY" in str(error):
                typer.echo("OPENAI_API_KEY is required for cover letter generation.")
            else:
                typer.echo(str(error))
            raise typer.Exit(code=1) from error

    if cover_letters and not rank:
        typer.echo("Cover letters requested without --rank; using existing ranked jobs if available.")

    init_database()
    with get_session() as session:
        summary = run_profile_collection(
            session=session,
            api_key=api_key,
            profiles=profile,
            all_profiles=all_profiles,
            include_handshake=include_handshake,
            include_serpapi_google_jobs=include_serpapi_google_jobs,
            include_serpapi_linkedin_public=include_serpapi_linkedin_public,
            export_csv=export_csv_enabled,
            export_top_jobs=export_top_jobs_enabled,
            export_near_misses=bool(near_misses_enabled and rank),
            rank=rank,
            rank_limit_per_profile=rank_limit_per_profile,
            rank_client=rank_client,
            rank_model=rank_model,
            rank_reasoning_effort=rank_reasoning_effort,
            max_raw_per_collector=max_raw_per_collector,
            cover_letters=cover_letters,
            compile_pdfs=compile_pdfs,
            cover_client=cover_client,
            cover_model=cover_model,
            cover_reasoning_effort=cover_reasoning_effort,
            cover_letter_limit_per_profile=cover_letter_limit_per_profile,
            cover_letter_min_score=cover_letter_min_score,
            include_low_priority_cover_letters=include_low_priority_cover_letters,
            clean_output=clean_output,
            force_cover_letters=force_cover_letters,
            force_pdfs=force_pdfs,
            compiler=compiler,
            include_low_priority=include_low_priority,
            include_location_mismatch=include_location_mismatch,
            show_existing_cover_paths=show_existing_cover_paths,
            near_misses_limit=near_misses_limit,
            near_misses_min_score=near_misses_min_score,
        )

    _print_run_summary(summary)


app.add_typer(run_app, name="run")


def main() -> None:
    app()


def _load_serpapi_api_key() -> str:
    load_dotenv()
    api_key = os.getenv("SERPAPI_API_KEY", "").strip()
    if not api_key:
        typer.echo(
            "SERPAPI_API_KEY is required when SerpAPI collectors are enabled. "
            "SERPAPI_API_KEY must be set in your environment or .env file."
        )
        raise typer.Exit(code=1)
    return api_key


def _load_openai_client_and_model() -> tuple[object, str, str]:
    try:
        return get_openai_client(), get_rank_model(), get_reasoning_effort()
    except RuntimeError as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error


def _load_openai_client_and_cover_model() -> tuple[object, str, str]:
    try:
        return get_openai_client(), get_cover_model(), get_reasoning_effort()
    except RuntimeError as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error


def _load_openai_cover_for_run() -> tuple[object, str, str]:
    try:
        return get_openai_client(), get_cover_model(), get_reasoning_effort()
    except RuntimeError as error:
        if "OPENAI_API_KEY" in str(error):
            typer.echo("OPENAI_API_KEY is required for cover letter generation.")
        else:
            typer.echo(str(error))
        raise typer.Exit(code=1) from error


def _print_collection_summary(title: str, summary: dict) -> None:
    typer.echo(title)
    _print_summary_counts(summary)


def _print_summary_counts(summary: dict) -> None:
    typer.echo(f"Raw jobs found: {summary['total_raw_found']}")
    typer.echo(f"Raw jobs inserted: {summary['total_raw_inserted']}")
    typer.echo(f"Normalized: {summary['total_normalized']}")
    typer.echo(f"New jobs inserted: {summary['total_new_inserted']}")
    typer.echo(f"Duplicates ignored: {summary['total_duplicates']}")
    typer.echo(f"Eligible: {summary['total_eligible']}")
    typer.echo(f"Maybe: {summary['total_maybe']}")
    typer.echo(f"Skipped: {summary['total_skipped']}")
    typer.echo(f"Errors: {len(summary['errors'])}")
    if "total_results_seen" in summary:
        typer.echo(f"Search results seen: {summary['total_results_seen']}")
        typer.echo(f"LinkedIn job-view URLs kept: {summary['total_linkedin_job_view_kept']}")
        typer.echo(
            "LinkedIn non-job pages rejected: "
            f"{summary['total_linkedin_non_job_pages_rejected']}"
        )
    for error in summary["errors"]:
        typer.echo(f"- {error}")


def _print_profile_collection_summaries(title: str, summaries: dict[str, dict]) -> None:
    typer.echo(title)
    for profile_id, summary in summaries.items():
        typer.echo("")
        typer.echo(f"Profile: {profile_id}")
        _print_summary_counts(summary)


def _print_run_summary(summary: dict) -> None:
    totals = summary["totals"]
    profiles_run = summary.get("profiles_run") or []
    collectors_run = summary.get("collectors_run") or []
    outputs = summary.get("outputs") or {}

    typer.echo("Daily-style run complete.")
    typer.echo(f"Run date: {summary['run_date']}")
    typer.echo(f"Profiles: {', '.join(profiles_run) if profiles_run else 'global'}")
    typer.echo(f"Collectors: {', '.join(collectors_run) if collectors_run else 'none'}")
    typer.echo(f"Raw jobs found: {totals['total_raw_found']}")
    typer.echo(f"Raw jobs inserted: {totals['total_raw_inserted']}")
    typer.echo(f"Normalized: {totals['total_normalized']}")
    typer.echo(f"New jobs inserted: {totals['total_new_inserted']}")
    typer.echo(f"Duplicates ignored: {totals['total_duplicates']}")
    typer.echo(f"Eligible: {totals['total_eligible']}")
    typer.echo(f"Maybe: {totals['total_maybe']}")
    typer.echo(f"Skipped: {totals['total_skipped']}")
    if any(
        totals.get(key, 0)
        for key in (
            "total_remote_us",
            "total_dfw_local",
            "total_texas",
            "total_us_out_of_area",
            "total_non_us",
            "total_unknown_location",
        )
    ):
        typer.echo(
            "Location quality: "
            f"remote US {totals.get('total_remote_us', 0)}, "
            f"DFW {totals.get('total_dfw_local', 0)}, "
            f"Texas {totals.get('total_texas', 0)}, "
            f"out-of-area {totals.get('total_us_out_of_area', 0)}, "
            f"non-US {totals.get('total_non_us', 0)}, "
            f"unknown {totals.get('total_unknown_location', 0)}"
        )
    typer.echo(f"Errors: {totals['total_errors']}")
    typer.echo("Outputs:")
    if "latest_jobs_csv_rows" in outputs:
        typer.echo(f"- Jobs CSV: {outputs.get('latest_jobs_csv')}")
    if "latest_top_jobs_md_rows" in outputs:
        typer.echo(f"- Top jobs Markdown: {outputs.get('latest_top_jobs_md')}")
    if "latest_near_misses_md_rows" in outputs:
        typer.echo(f"- Near misses Markdown: {outputs.get('latest_near_misses_md')}")
    typer.echo(f"- Run summary JSON: {outputs.get('latest_run_summary_json')}")
    ranking = summary.get("ranking") or {}
    if ranking and (ranking.get("enabled", True) or "total_ranked" in ranking):
        typer.echo("Ranking:")
        typer.echo(f"- Model: {ranking.get('model')}")
        typer.echo(f"- Reasoning effort: {ranking.get('reasoning_effort') or 'not sent'}")
        typer.echo(f"- Ranked: {ranking.get('total_ranked', 0)}")
        typer.echo(f"- Cached/skipped: {ranking.get('total_skipped_cached', 0)}")
        typer.echo(f"- Errors: {ranking.get('total_errors', 0)}")
    if (summary.get("cover_letters") or {}).get("enabled"):
        cover = summary["cover_letters"]
        typer.echo("Cover letters:")
        typer.echo(f"- Generated: {cover.get('total_generated', 0)}")
        typer.echo(f"- Errors: {cover.get('total_errors', 0)}")
    if (summary.get("pdfs") or {}).get("enabled"):
        pdfs = summary["pdfs"]
        typer.echo("PDFs:")
        typer.echo(f"- Compiled: {pdfs.get('total_compiled', 0)}")
        typer.echo(f"- Errors: {pdfs.get('total_errors', 0)}")
    if (summary.get("near_misses") or {}).get("enabled"):
        near_misses = summary["near_misses"]
        typer.echo("Near misses:")
        typer.echo(f"- Exported: {near_misses.get('total_exported', 0)}")
        typer.echo(f"- Candidates considered: {near_misses.get('total_candidates_considered', 0)}")


def _print_ranking_summary(title: str, summary: dict) -> None:
    typer.echo(title)
    typer.echo(f"Model: {summary['model']}")
    typer.echo(f"Reasoning effort: {summary.get('reasoning_effort') or 'not sent'}")
    typer.echo(f"Candidates: {summary['total_candidates']}")
    typer.echo(f"Ranked: {summary['total_ranked']}")
    typer.echo(f"Cached/skipped: {summary['total_skipped_cached']}")
    typer.echo(f"Errors: {summary['total_errors']}")
    for error in summary["errors"]:
        typer.echo(f"- {error}")


def _print_cover_letter_summary(title: str, summary: dict) -> None:
    typer.echo(title)
    typer.echo(f"Model: {summary['model']}")
    typer.echo(f"Reasoning effort: {summary.get('reasoning_effort') or 'not sent'}")
    typer.echo(f"Candidates: {summary['total_candidates']}")
    typer.echo(f"Generated: {summary['total_generated']}")
    typer.echo(f"Regenerated: {summary.get('total_regenerated', 0)}")
    typer.echo(f"Skipped existing: {summary.get('total_skipped_existing', 0)}")
    typer.echo(f"Errors: {summary['total_errors']}")
    for output in summary.get("outputs", []):
        typer.echo(f"- {output}")
    for error in summary.get("errors", []):
        typer.echo(f"- {error}")


def _print_pdf_compile_summary(title: str, summary: dict) -> None:
    typer.echo(title)
    typer.echo(f"Compiler: {summary['compiler']}")
    typer.echo(f"Candidates: {summary['total_candidates']}")
    typer.echo(f"Compiled: {summary['total_compiled']}")
    typer.echo(f"Recompiled: {summary.get('total_recompiled', 0)}")
    typer.echo(f"Skipped existing: {summary.get('total_skipped_existing', 0)}")
    typer.echo(f"Errors: {summary['total_errors']}")
    if _has_locked_pdf_error(summary):
        typer.echo(
            "PDF appears to be open or locked. Close Adobe Acrobat/preview pane and rerun "
            "with --force --clean-output."
        )
    for output in summary.get("outputs", []):
        typer.echo(f"- {output}")
    for error in summary.get("errors", []):
        typer.echo(f"- {error}")


def _print_query_preview_section(
    source_name: str,
    manual_queries: dict,
    generated_queries: dict[str, list[str]],
    merged_queries: dict[str, list[str]],
) -> None:
    typer.echo("")
    typer.echo(f"Manual {source_name} queries:")
    _print_query_list(manual_queries.get(source_name, []))
    typer.echo("")
    typer.echo(f"Generated {source_name} queries:")
    _print_query_list(generated_queries.get(source_name, []))
    typer.echo("")
    typer.echo(f"Final merged {source_name} queries:")
    _print_query_list(merged_queries.get(source_name, []))


def _print_query_list(queries: object) -> None:
    if not isinstance(queries, list) or not queries:
        typer.echo("- none")
        return
    for query in queries:
        typer.echo(f"- {query}")


def _has_locked_pdf_error(summary: dict) -> bool:
    return any(LOCKED_PDF_MESSAGE in str(error) for error in summary.get("errors", []))


def _profile_ids_for_collection(profile: str | None, all_profiles: bool) -> list[str] | None:
    if profile and all_profiles:
        raise typer.BadParameter("Use either --profile or --all-profiles, not both.")
    if profile:
        return [profile]
    if all_profiles:
        return list_profile_ids()
    return None


if __name__ == "__main__":
    main()
