from __future__ import annotations

import os
from pathlib import Path

import typer
from dotenv import load_dotenv

from jobfinder.config import load_sources_config
from jobfinder.db import HANDSHAKE_EXPORTS_DIR, get_session, init_database
from jobfinder.exporters import export_jobs_to_csv, export_top_jobs_markdown
from jobfinder.exporters.markdown_exporter import DEFAULT_MARKDOWN_STATUSES
from jobfinder.pipeline import (
    collect_handshake_csv_to_db,
    collect_serpapi_google_jobs_to_db,
    collect_serpapi_linkedin_public_to_db,
)
from jobfinder.profiles import list_profile_ids


app = typer.Typer(help="Fall Internship Finder command line interface.")
db_app = typer.Typer(help="Database commands.")
collect_app = typer.Typer(help="Collection commands.")
export_app = typer.Typer(help="Export commands.")
profiles_app = typer.Typer(help="Profile commands.")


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
) -> None:
    """Collect public job postings from SerpAPI Google Jobs."""
    profile_ids = _profile_ids_for_collection(profile, all_profiles)
    api_key = _load_serpapi_api_key()
    config = load_sources_config()

    init_database()
    with get_session() as session:
        if profile_ids is None:
            summary = collect_serpapi_google_jobs_to_db(api_key, config, session)
        else:
            summaries = {
                profile_id: collect_serpapi_google_jobs_to_db(
                    api_key,
                    config,
                    session,
                    profile_id=profile_id,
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
) -> None:
    """Collect public LinkedIn job URLs from SerpAPI Google Search results."""
    profile_ids = _profile_ids_for_collection(profile, all_profiles)
    api_key = _load_serpapi_api_key()
    config = load_sources_config()

    init_database()
    with get_session() as session:
        if profile_ids is None:
            summary = collect_serpapi_linkedin_public_to_db(api_key, config, session)
        else:
            summaries = {
                profile_id: collect_serpapi_linkedin_public_to_db(
                    api_key,
                    config,
                    session,
                    profile_id=profile_id,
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
        )

    typer.echo(f"Exported {count} top jobs to {output}")


app.add_typer(export_app, name="export")


@profiles_app.command("list")
def list_profiles() -> None:
    """List available profile IDs."""
    profile_ids = list_profile_ids()
    typer.echo("Available profiles:")
    for profile_id in profile_ids:
        typer.echo(f"- {profile_id}")


app.add_typer(profiles_app, name="profiles")


def main() -> None:
    app()


def _load_serpapi_api_key() -> str:
    load_dotenv()
    api_key = os.getenv("SERPAPI_API_KEY", "").strip()
    if not api_key:
        typer.echo("SERPAPI_API_KEY must be set in your environment or .env file.")
        raise typer.Exit(code=1)
    return api_key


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
    for error in summary["errors"]:
        typer.echo(f"- {error}")


def _print_profile_collection_summaries(title: str, summaries: dict[str, dict]) -> None:
    typer.echo(title)
    for profile_id, summary in summaries.items():
        typer.echo("")
        typer.echo(f"Profile: {profile_id}")
        _print_summary_counts(summary)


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
