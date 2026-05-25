from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from jobfinder.cli import app
from jobfinder.profiles import (
    get_profile_search_intent,
    get_profiles_root,
    list_profile_ids,
    load_profile,
    load_profile_search_queries,
)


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
    assert "search_intent" in queries
    assert queries["queries"]["google_jobs"]
    assert queries["queries"]["linkedin_public"]


def test_get_profile_search_intent_returns_search_intent() -> None:
    search_intent = get_profile_search_intent("data_analyst")

    assert search_intent["profile_id"] == "data_analyst"
    assert "remote" in search_intent["work_arrangements"]
    assert search_intent["availability"]["remote_before_start_date_ok"] is True


def test_profile_manual_web_queries_target_job_view_or_public_ats_pages() -> None:
    for profile_id in list_profile_ids():
        queries = load_profile_search_queries(profile_id)
        linkedin_queries = queries["queries"]["linkedin_public"]

        assert linkedin_queries
        assert all(
            query.startswith("site:linkedin.com/jobs/view ")
            or query.startswith("site:boards.greenhouse.io ")
            or query.startswith("site:jobs.lever.co ")
            or query.startswith("site:myworkdayjobs.com ")
            or query.startswith("site:workdayjobs.com ")
            for query in linkedin_queries
        )
        assert any("site:linkedin.com/jobs/view " in query for query in linkedin_queries)
        assert any("site:boards.greenhouse.io " in query for query in linkedin_queries)


def test_profiles_include_authorization_and_availability_fields() -> None:
    for profile_id in list_profile_ids():
        profile = load_profile(profile_id)
        resume_data = profile["resume_data"]

        assert resume_data["work_authorization"] == (
            "Permanent Resident (Green Card) - No U.S. sponsorship required"
        )
        assert "August 20, 2026" in resume_data["availability_date"]
        assert resume_data["remote_availability"]["remote_before_august_20_2026_ok"] is True
        assert resume_data["location_preferences"]["remote_ok"] is True
        assert "remote" in resume_data["work_arrangements"]
        assert "part-time" in resume_data["employment_types"]


def test_profiles_include_location_policy_without_street_address() -> None:
    for profile_id in list_profile_ids():
        search_intent = get_profile_search_intent(profile_id)
        location_policy = search_intent["location_policy"]

        assert location_policy["country"] == "US"
        assert location_policy["remote_ok"] is True
        assert location_policy["remote_scope"] == "US"
        assert "Dallas" in location_policy["hybrid_onsite_allowed_only_in"]
        assert "Plano" in location_policy["hybrid_onsite_allowed_only_in"]
        assert location_policy["reject_non_remote_outside_local_area"] is True
        assert location_policy["reject_non_us_unless_us_remote"] is True
        assert "address_line" not in location_policy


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


def test_profiles_preview_queries_cli_command_works() -> None:
    result = CliRunner().invoke(
        app,
        ["profiles", "preview-queries", "--profile", "data_analyst"],
    )

    assert result.exit_code == 0
    assert "Manual google_jobs queries:" in result.output
    assert "Generated google_jobs queries:" in result.output
    assert "Final merged google_jobs queries:" in result.output
    assert '"Data Analyst Intern" "Fall 2026" remote intern' in result.output
    assert "site:boards.greenhouse.io" in result.output
