from __future__ import annotations

from pathlib import Path

import typer

from jobfinder.db import HANDSHAKE_EXPORTS_DIR, get_session, init_database
from jobfinder.pipeline import collect_handshake_csv_to_db


app = typer.Typer(help="Fall Internship Finder command line interface.")
db_app = typer.Typer(help="Database commands.")
collect_app = typer.Typer(help="Collection commands.")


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

    typer.echo("Handshake CSV collection complete.")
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


app.add_typer(collect_app, name="collect")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
