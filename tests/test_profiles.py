from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from jobfinder.cli import app
from jobfinder.profiles import get_profiles_root, list_profile_ids, load_profile, load_profile_search_queries


def test_list_profile_ids_finds_example_profiles() -> None:
    assert list_profile_ids() == ["data_analyst", "data_science", "ml_ai_eval"]


def test_load_profile_loads_candidate_profile_and_resume_data() -> None:
    profile = load_profile("data_analyst")

    assert profile["profile_id"] == "data_analyst"
    assert "# Data Analyst Profile" in profile["candidate_profile"]
    assert profile["resume_data"]["profile_id"] == "data_analyst"


def test_load_profile_search_queries_loads_query_groups() -> None:
    queries = load_profile_search_queries("ml_ai_eval")

    assert "queries" in queries
    assert queries["queries"]["google_jobs"]
    assert queries["queries"]["linkedin_public"]


def test_missing_profile_raises_clear_error() -> None:
    with pytest.raises(FileNotFoundError, match="Profile not found"):
        load_profile("missing_profile")


def test_default_profile_root_is_project_relative(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    assert get_profiles_root().exists()
    assert list_profile_ids() == ["data_analyst", "data_science", "ml_ai_eval"]


def test_profiles_list_cli_command_works() -> None:
    result = CliRunner().invoke(app, ["profiles", "list"])

    assert result.exit_code == 0
    assert "Available profiles:" in result.output
    assert "- data_analyst" in result.output
    assert "- data_science" in result.output
    assert "- ml_ai_eval" in result.output


def test_collect_cli_rejects_profile_and_all_profiles_together() -> None:
    result = CliRunner().invoke(
        app,
        ["collect", "serpapi-google-jobs", "--profile", "data_analyst", "--all-profiles"],
    )

    assert result.exit_code != 0
    assert "Use either --profile or --all-profiles, not both." in result.output
