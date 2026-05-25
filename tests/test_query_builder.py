from __future__ import annotations

from datetime import date

from jobfinder.profiles import load_profile_search_queries
from jobfinder.query_builder import (
    MAX_QUERIES_PER_SOURCE,
    build_queries_from_search_intent,
    merge_manual_and_generated_queries,
)


def test_build_queries_from_search_intent_produces_google_and_linkedin_queries() -> None:
    queries = build_queries_from_search_intent(_search_intent())

    assert queries["google_jobs"]
    assert queries["linkedin_public"]
    assert not any(
        query.startswith("site:linkedin.com/jobs ")
        for query in queries["linkedin_public"]
    )


def test_remote_us_queries_are_generated() -> None:
    queries = build_queries_from_search_intent(_search_intent())
    google = queries["google_jobs"]

    assert any('"Data Analyst Intern" "Fall 2026" remote intern' in query for query in google)
    assert any(
        '"Data Analyst Intern" "Fall 2026" "United States" remote' in query
        for query in google
    )


def test_dfw_texas_queries_are_generated() -> None:
    queries = build_queries_from_search_intent(_search_intent())
    google = queries["google_jobs"]

    assert any('"Data Analyst Intern" "Fall 2026" Dallas' in query for query in google)
    assert any('"Data Analyst Intern" "Fall 2026" Plano' in query for query in google)
    assert any('"Data Analyst Intern" "Fall 2026" Texas' in query for query in google)


def test_public_ats_queries_are_generated() -> None:
    queries = build_queries_from_search_intent(_search_intent())
    web_queries = queries["linkedin_public"]

    assert any(query.startswith("site:boards.greenhouse.io ") for query in web_queries)
    assert any(query.startswith("site:jobs.lever.co ") for query in web_queries)
    assert any(query.startswith("site:myworkdayjobs.com ") for query in web_queries)
    assert any(query.startswith("site:workdayjobs.com ") for query in web_queries)
    assert any(query.startswith("site:linkedin.com/jobs/view ") for query in web_queries)


def test_generated_queries_do_not_target_canada() -> None:
    queries = build_queries_from_search_intent(_search_intent())
    all_queries = [*queries["google_jobs"], *queries["linkedin_public"]]

    assert not any("canada" in query.casefold() for query in all_queries)


def test_query_builder_deduplicates_and_caps_output() -> None:
    intent = _search_intent()
    intent["role_groups"]["primary"] = ["Data Analyst Intern"] * 50

    queries = build_queries_from_search_intent(intent)

    assert len(queries["google_jobs"]) <= MAX_QUERIES_PER_SOURCE
    assert len(queries["linkedin_public"]) <= MAX_QUERIES_PER_SOURCE
    assert len(queries["google_jobs"]) == len(set(queries["google_jobs"]))


def test_query_builder_handles_yaml_date_objects() -> None:
    intent = _search_intent()
    intent["availability"]["hybrid_onsite_start_date_from"] = date(2026, 8, 20)

    queries = build_queries_from_search_intent(intent)

    assert any('"Fall 2026"' in query for query in queries["google_jobs"])


def test_manual_queries_are_preserved_and_merged_with_generated() -> None:
    profile_queries = load_profile_search_queries("data_analyst")
    merged = merge_manual_and_generated_queries(profile_queries)

    assert merged["google_jobs"][0] == '"Data Analyst Intern" "Fall 2026" remote intern'
    assert merged["linkedin_public"][0].startswith("site:linkedin.com/jobs/view ")
    assert any("site:boards.greenhouse.io" in query for query in merged["linkedin_public"])
    assert len(merged["google_jobs"]) <= MAX_QUERIES_PER_SOURCE


def _search_intent() -> dict:
    return {
        "profile_id": "data_analyst",
        "employment_types": ["internship", "co-op", "part-time"],
        "work_arrangements": ["remote", "hybrid", "on-site"],
        "availability": {
            "hybrid_onsite_start_date_from": "2026-08-20",
            "remote_before_start_date_ok": True,
            "acceptable_start_terms": ["immediate", "Fall 2026", "August 2026"],
        },
        "locations": ["Remote", "Dallas", "Plano", "Frisco", "Richardson", "Texas"],
        "role_groups": {
            "primary": ["Data Analyst Intern"],
            "secondary": ["Part-Time Data Analyst"],
        },
        "required_or_preferred_keywords": ["SQL", "Python"],
    }
