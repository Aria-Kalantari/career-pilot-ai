from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest
from typer.testing import CliRunner

from jobfinder.cli import app


def test_run_daily_handshake_only_does_not_require_serpapi_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fail_if_called() -> str:
        raise AssertionError("SERPAPI key loader should not be called")

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary()

    monkeypatch.setattr("jobfinder.cli._load_serpapi_api_key", fail_if_called)
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--include-handshake",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["api_key"] is None
    assert captured["include_handshake"] is True
    assert "Daily-style run complete." in result.output


def test_run_daily_rejects_profile_and_all_profiles() -> None:
    result = CliRunner().invoke(
        app,
        ["run", "daily", "--profile", "data_analyst", "--all-profiles"],
    )

    assert result.exit_code != 0
    assert "Use either --profile or --all-profiles, not both." in result.output


def test_run_daily_missing_serpapi_key_gives_clean_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jobfinder.cli.load_dotenv", lambda: None)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)

    result = CliRunner().invoke(app, ["run", "daily"])

    assert result.exit_code == 1
    assert "SERPAPI_API_KEY must be set" in result.output


def test_run_daily_accepts_multiple_profile_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(profiles=["data_analyst", "data_science"])

    monkeypatch.setattr("jobfinder.cli._load_serpapi_api_key", lambda: "key")
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--profile",
            "data_science",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["profiles"] == ["data_analyst", "data_science"]
    assert "Profiles: data_analyst, data_science" in result.output


def test_rank_profile_missing_openai_key_gives_clean_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_client() -> object:
        raise RuntimeError("OPENAI_API_KEY must be set in your environment or .env file.")

    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_openai_client", missing_client)

    result = CliRunner().invoke(
        app,
        ["rank", "profile", "--profile", "data_analyst"],
    )

    assert result.exit_code == 1
    assert "OPENAI_API_KEY must be set" in result.output


def test_run_daily_with_rank_requires_profile_or_all_profiles() -> None:
    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--rank",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code != 0
    assert "Use --profile or --all-profiles with --rank." in result.output


def test_run_daily_with_rank_passes_ranking_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(profiles=["data_analyst"], ranked=True)

    fake_client = object()
    monkeypatch.setattr(
        "jobfinder.cli._load_openai_client_and_model",
        lambda: (fake_client, "m", "medium"),
    )
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--rank",
            "--rank-limit-per-profile",
            "7",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["rank"] is True
    assert captured["rank_limit_per_profile"] == 7
    assert captured["rank_client"] is fake_client
    assert captured["rank_model"] == "m"
    assert captured["rank_reasoning_effort"] == "medium"
    assert captured["show_existing_cover_paths"] is False
    assert captured["export_near_misses"] is True
    assert captured["near_misses_limit"] == 10
    assert captured["near_misses_min_score"] == 5.0
    assert "Ranking:" in result.output


def test_run_daily_accepts_near_misses_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(profiles=["data_science"], ranked=True, near_misses=True)

    fake_client = object()
    monkeypatch.setattr(
        "jobfinder.cli._load_openai_client_and_model",
        lambda: (fake_client, "m", "medium"),
    )
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_science",
            "--rank",
            "--near-misses-limit",
            "4",
            "--near-misses-min-score",
            "5.5",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["export_near_misses"] is True
    assert captured["near_misses_limit"] == 4
    assert captured["near_misses_min_score"] == 5.5
    assert "Near misses:" in result.output


def test_run_daily_can_disable_near_misses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(profiles=["data_science"], ranked=True, near_misses=False)

    monkeypatch.setattr(
        "jobfinder.cli._load_openai_client_and_model",
        lambda: (object(), "m", "medium"),
    )
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_science",
            "--rank",
            "--no-near-misses",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["export_near_misses"] is False


def test_export_near_misses_command_passes_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_export_near_misses_markdown(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "total_candidates_considered": 3,
            "total_exported": 2,
            "min_score": kwargs["min_score"],
            "limit": kwargs["limit"],
            "path": str(kwargs["output_path"]),
        }

    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr(
        "jobfinder.cli.export_near_misses_markdown",
        fake_export_near_misses_markdown,
    )

    result = CliRunner().invoke(
        app,
        [
            "export",
            "near-misses",
            "--profile",
            "data_science",
            "--ranked-only",
            "--limit",
            "8",
            "--min-score",
            "5.5",
            "--include-location-mismatch",
            "--no-include-low-priority",
            "--show-existing-cover-paths",
        ],
    )

    assert result.exit_code == 0
    assert captured["profile_id"] == "data_science"
    assert captured["limit"] == 8
    assert captured["min_score"] == 5.5
    assert captured["include_location_mismatch"] is True
    assert captured["include_low_priority"] is False
    assert captured["include_cover_paths"] is True
    assert "Exported 2 near misses" in result.output


def test_run_daily_accepts_cover_letter_and_pdf_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    fake_client = object()

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(
            profiles=["data_analyst"],
            ranked=True,
            cover_letters=True,
            pdfs=True,
        )

    monkeypatch.setattr("jobfinder.cli.get_openai_client", lambda: fake_client)
    monkeypatch.setattr("jobfinder.cli.get_rank_model", lambda: "rank-model")
    monkeypatch.setattr("jobfinder.cli.get_cover_model", lambda: "cover-model")
    monkeypatch.setattr("jobfinder.cli.get_reasoning_effort", lambda: "medium")
    monkeypatch.setattr("jobfinder.cli.find_latex_compiler", lambda compiler: compiler)
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--rank",
            "--cover-letters",
            "--compile-pdfs",
            "--clean-output",
            "--force-cover-letters",
            "--force-pdfs",
            "--compiler",
            "xelatex",
            "--cover-letter-limit-per-profile",
            "2",
            "--cover-letter-min-score",
            "7.5",
            "--include-low-priority-cover-letters",
            "--include-low-priority",
            "--include-location-mismatch",
            "--show-existing-cover-paths",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["rank"] is True
    assert captured["rank_client"] is fake_client
    assert captured["rank_model"] == "rank-model"
    assert captured["cover_letters"] is True
    assert captured["cover_client"] is fake_client
    assert captured["cover_model"] == "cover-model"
    assert captured["compile_pdfs"] is True
    assert captured["compiler"] == "xelatex"
    assert captured["cover_letter_limit_per_profile"] == 2
    assert captured["cover_letter_min_score"] == 7.5
    assert captured["include_low_priority_cover_letters"] is True
    assert captured["include_low_priority"] is True
    assert captured["include_location_mismatch"] is True
    assert captured["show_existing_cover_paths"] is True
    assert captured["clean_output"] is True
    assert captured["force_cover_letters"] is True
    assert captured["force_pdfs"] is True
    assert "Cover letters:" in result.output
    assert "PDFs:" in result.output


def test_run_daily_rejects_cover_letters_without_profile() -> None:
    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--cover-letters",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code != 0
    assert "Use --profile or --all-profiles with --cover-letters." in result.output


def test_run_daily_rejects_compile_pdfs_without_profile() -> None:
    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--compile-pdfs",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code != 0
    assert "Use --profile or --all-profiles with --compile-pdfs." in result.output


def test_run_daily_compile_pdfs_does_not_require_openai_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fail_if_called() -> object:
        raise AssertionError("OpenAI should not be loaded for PDF-only compilation")

    def fake_run_profile_collection(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _run_summary(profiles=["data_analyst"], pdfs=True)

    monkeypatch.setattr("jobfinder.cli.get_openai_client", fail_if_called)
    monkeypatch.setattr("jobfinder.cli.find_latex_compiler", lambda compiler: compiler)
    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fake_run_profile_collection)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--compile-pdfs",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 0
    assert captured["rank"] is False
    assert captured["cover_letters"] is False
    assert captured["compile_pdfs"] is True
    assert captured["rank_client"] is None
    assert captured["cover_client"] is None


def test_run_daily_cover_letters_missing_openai_key_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_client() -> object:
        raise RuntimeError("OPENAI_API_KEY must be set in your environment or .env file.")

    def fail_if_called(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("daily run should fail before initialization or collection")

    monkeypatch.setattr("jobfinder.cli.get_openai_client", missing_client)
    monkeypatch.setattr("jobfinder.cli.init_database", fail_if_called)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fail_if_called)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--cover-letters",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 1
    assert "OPENAI_API_KEY is required for cover letter generation." in result.output


def test_run_daily_missing_compiler_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("daily run should fail before initialization or collection")

    monkeypatch.setattr("jobfinder.cli.find_latex_compiler", lambda _compiler: None)
    monkeypatch.setattr("jobfinder.cli.init_database", fail_if_called)
    monkeypatch.setattr("jobfinder.cli.run_profile_collection", fail_if_called)

    result = CliRunner().invoke(
        app,
        [
            "run",
            "daily",
            "--profile",
            "data_analyst",
            "--compile-pdfs",
            "--no-serpapi-google-jobs",
            "--no-serpapi-linkedin-public",
        ],
    )

    assert result.exit_code == 1
    assert "No LaTeX compiler found. Install MiKTeX or TeX Live, or pass --compiler." in result.output


@contextmanager
def _fake_session():
    yield object()


def _run_summary(
    profiles: list[str] | None = None,
    ranked: bool = False,
    cover_letters: bool = False,
    pdfs: bool = False,
    near_misses: bool = False,
) -> dict[str, Any]:
    return {
        "run_date": "2026-05-02",
        "started_at": "2026-05-02T00:00:00+00:00",
        "finished_at": "2026-05-02T00:00:01+00:00",
        "profiles_run": profiles or [],
        "collectors_run": ["handshake_csv"],
        "totals": {
            "total_raw_found": 0,
            "total_raw_inserted": 0,
            "total_normalized": 0,
            "total_new_inserted": 0,
            "total_duplicates": 0,
            "total_eligible": 0,
            "total_maybe": 0,
            "total_skipped": 0,
            "total_errors": 0,
        },
        "per_profile": {},
        "global": {},
        "ranking": {
            "model": "m",
            "total_ranked": 1,
            "total_skipped_cached": 0,
            "total_errors": 0,
        }
        if ranked
        else {},
        "cover_letters": {
            "enabled": True,
            "total_generated": 1,
            "total_errors": 0,
        }
        if cover_letters
        else {"enabled": False},
        "pdfs": {
            "enabled": True,
            "total_compiled": 1,
            "total_errors": 0,
        }
        if pdfs
        else {"enabled": False},
        "near_misses": {
            "enabled": True,
            "total_exported": 2,
            "total_candidates_considered": 3,
        }
        if near_misses
        else {"enabled": False},
        "exports": {
            "jobs_csv_path": "outputs/2026-05-02/jobs.csv",
            "top_jobs_md_path": "outputs/2026-05-02/top_jobs.md",
            "near_misses_md_path": "outputs/2026-05-02/near_misses.md",
            "run_summary_path": "outputs/2026-05-02/run_summary.json",
        },
        "outputs": {
            "latest_jobs_csv": "outputs/latest/jobs.csv",
            "latest_top_jobs_md": "outputs/latest/top_jobs.md",
            "latest_near_misses_md": "outputs/latest/near_misses.md",
            "latest_near_misses_md_rows": 2 if near_misses else 0,
            "latest_run_summary_json": "outputs/latest/run_summary.json",
        },
    }
