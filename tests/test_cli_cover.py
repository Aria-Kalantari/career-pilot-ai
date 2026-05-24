from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest
from typer.testing import CliRunner

from jobfinder.cli import app


def test_cover_profile_command_works_with_mocked_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_pipeline(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return _summary()

    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr(
        "jobfinder.cli._load_openai_client_and_cover_model",
        lambda: (object(), "m", "medium"),
    )
    monkeypatch.setattr("jobfinder.cli.generate_cover_letters_for_profile", fake_pipeline)

    result = CliRunner().invoke(
        app,
        ["cover", "profile", "--profile", "data_analyst", "--limit", "3"],
    )

    assert result.exit_code == 0
    assert captured["profile_id"] == "data_analyst"
    assert captured["limit"] == 3
    assert captured["reasoning_effort"] == "medium"
    assert "Cover letters complete for profile: data_analyst" in result.output
    assert "Generated: 1" in result.output
    assert "outputs/2026-05-24/cover_letters/data_analyst/example.tex" in result.output


def test_cover_profile_missing_openai_key_gives_clean_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_client() -> object:
        raise RuntimeError("OPENAI_API_KEY must be set in your environment or .env file.")

    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_openai_client", missing_client)

    result = CliRunner().invoke(
        app,
        ["cover", "profile", "--profile", "data_analyst"],
    )

    assert result.exit_code == 1
    assert "OPENAI_API_KEY must be set" in result.output


def test_cover_all_command_works_with_mocked_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_pipeline(**kwargs) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "model": "m",
            "reasoning_effort": "medium",
            "total_candidates": 1,
            "total_generated": 1,
            "total_errors": 0,
            "outputs": ["outputs/2026-05-24/cover_letters/data_analyst/example.tex"],
        }

    monkeypatch.setattr("jobfinder.cli.init_database", lambda: None)
    monkeypatch.setattr("jobfinder.cli.get_session", _fake_session)
    monkeypatch.setattr(
        "jobfinder.cli._load_openai_client_and_cover_model",
        lambda: (object(), "m", "medium"),
    )
    monkeypatch.setattr("jobfinder.cli.generate_cover_letters_for_all_profiles", fake_pipeline)

    result = CliRunner().invoke(app, ["cover", "all", "--limit-per-profile", "2"])

    assert result.exit_code == 0
    assert captured["limit_per_profile"] == 2
    assert captured["reasoning_effort"] == "medium"
    assert "Cover letters complete for all profiles." in result.output
    assert "Generated: 1" in result.output


@contextmanager
def _fake_session():
    yield object()


def _summary() -> dict[str, Any]:
    return {
        "profile_id": "data_analyst",
        "model": "m",
        "reasoning_effort": "medium",
        "total_candidates": 1,
        "total_generated": 1,
        "total_errors": 0,
        "outputs": ["outputs/2026-05-24/cover_letters/data_analyst/example.tex"],
        "errors": [],
    }
