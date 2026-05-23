from __future__ import annotations

import typer

from jobfinder.db import init_database


app = typer.Typer(help="Fall Internship Finder command line interface.")
db_app = typer.Typer(help="Database commands.")


@db_app.command("init")
def init_db() -> None:
    """Create the SQLite database and all Phase 1 schema tables."""
    db_path = init_database()
    typer.echo(f"Database initialized successfully at: {db_path}")


app.add_typer(db_app, name="db")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
