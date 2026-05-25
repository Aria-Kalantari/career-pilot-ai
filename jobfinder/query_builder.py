from __future__ import annotations

from typing import Any


MAX_QUERIES_PER_SOURCE = 25
LINKEDIN_JOBS_VIEW_PREFIX = "site:linkedin.com/jobs/view"
ATS_SEARCH_SITES = [
    "site:boards.greenhouse.io",
    "site:jobs.lever.co",
    "site:myworkdayjobs.com",
    "site:workdayjobs.com",
]
DFW_LOCAL_SEARCH_TERMS = ["Dallas", "Plano", "Frisco", "Richardson", "Texas"]


def build_queries_from_search_intent(search_intent: dict[str, Any]) -> dict[str, list[str]]:
    if not search_intent:
        return {"google_jobs": [], "linkedin_public": []}

    roles = _roles(search_intent)
    primary_roles = roles[:5]
    locations = _strings(search_intent.get("locations"))
    work_arrangements = [value.casefold() for value in _strings(search_intent.get("work_arrangements"))]

    google_queries: list[str] = []
    remote_enabled = "remote" in work_arrangements or "Remote" in locations

    for role in primary_roles:
        if remote_enabled:
            google_queries.append(f'{_quote(role)} "Fall 2026" remote intern')
            google_queries.append(f'{_quote(role)} "Fall 2026" "United States" remote')

    for role in primary_roles[:3]:
        for location in _preferred_locations(locations):
            google_queries.append(f'{_quote(role)} "Fall 2026" {location}')

    web_queries: list[str] = []
    for role in primary_roles:
        if remote_enabled:
            web_queries.append(f'{LINKEDIN_JOBS_VIEW_PREFIX} {_quote(role)} "Fall 2026" remote')

    for role in primary_roles[:4]:
        web_queries.append(f'{LINKEDIN_JOBS_VIEW_PREFIX} {_quote(role)} "Fall 2026" Dallas')
        web_queries.append(f'{LINKEDIN_JOBS_VIEW_PREFIX} {_quote(role)} "Fall 2026" Texas')

    for role in primary_roles[:4]:
        for site in ATS_SEARCH_SITES:
            web_queries.append(f'{site} {_quote(role)} "Fall 2026"')

    google_queries = _dedupe_preserving_order(google_queries)[:MAX_QUERIES_PER_SOURCE]
    web_queries = _dedupe_preserving_order(web_queries)[:MAX_QUERIES_PER_SOURCE]

    return {
        "google_jobs": google_queries,
        "linkedin_public": web_queries,
    }


def merge_manual_and_generated_queries(profile_queries: dict[str, Any]) -> dict[str, list[str]]:
    manual_queries = profile_queries.get("queries") or {}
    if not isinstance(manual_queries, dict):
        manual_queries = {}
    generated_queries = build_queries_from_search_intent(
        profile_queries.get("search_intent") if isinstance(profile_queries, dict) else {}
    )

    return {
        "google_jobs": _dedupe_preserving_order(
            _strings(manual_queries.get("google_jobs")) + generated_queries["google_jobs"]
        )[:MAX_QUERIES_PER_SOURCE],
        "linkedin_public": _dedupe_preserving_order(
            _strings(manual_queries.get("linkedin_public")) + generated_queries["linkedin_public"]
        )[:MAX_QUERIES_PER_SOURCE],
    }


def _roles(search_intent: dict[str, Any]) -> list[str]:
    role_groups = search_intent.get("role_groups") or {}
    if not isinstance(role_groups, dict):
        return []
    return _dedupe_preserving_order(
        _strings(role_groups.get("primary")) + _strings(role_groups.get("secondary"))
    )


def _preferred_locations(locations: list[str]) -> list[str]:
    preferred = [
        location
        for location in locations
        if location in DFW_LOCAL_SEARCH_TERMS
    ]
    return preferred or DFW_LOCAL_SEARCH_TERMS


def _quote(value: str) -> str:
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        return value
    return f'"{value}"'


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _dedupe_preserving_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = " ".join(str(value).split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped
