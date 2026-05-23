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


@contextmanager
def _fake_session():
    yield object()


def _run_summary(profiles: list[str] | None = None) -> dict[str, Any]:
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
        "outputs": {
            "latest_jobs_csv": "outputs/latest/jobs.csv",
            "latest_top_jobs_md": "outputs/latest/top_jobs.md",
            "latest_run_summary_json": "outputs/latest/run_summary.json",
        },
    }
