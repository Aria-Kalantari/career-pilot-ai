from __future__ import annotations

from typing import Any


MAX_QUERIES_PER_SOURCE = 25
LINKEDIN_JOBS_VIEW_PREFIX = "site:linkedin.com/jobs/view"


def build_queries_from_search_intent(search_intent: dict[str, Any]) -> dict[str, list[str]]:
    if not search_intent:
        return {"google_jobs": [], "linkedin_public": []}

    roles = _roles(search_intent)
    primary_roles = roles[:5]
    secondary_roles = roles[5:10]
    locations = _strings(search_intent.get("locations"))
    keywords = _strings(search_intent.get("required_or_preferred_keywords"))
    employment_types = [value.casefold() for value in _strings(search_intent.get("employment_types"))]
    work_arrangements = [value.casefold() for value in _strings(search_intent.get("work_arrangements"))]

    availability = search_intent.get("availability") or {}
    if not isinstance(availability, dict):
        availability = {}
    start_date = str(availability.get("hybrid_onsite_start_date_from") or "")
    start_terms = _strings(availability.get("acceptable_start_terms"))
    remote_before_start_ok = bool(availability.get("remote_before_start_date_ok"))

    google_queries: list[str] = []
    remote_enabled = "remote" in work_arrangements or "Remote" in locations
    part_time_enabled = "part-time" in employment_types
    internship_enabled = "internship" in employment_types
    coop_enabled = "co-op" in employment_types

    for role in primary_roles:
        if remote_enabled:
            google_queries.append(f'"Remote" {_quote(role)}')
            google_queries.append(f'"Remote" {_quote(role)} "Fall 2026"')
            if remote_before_start_ok:
                for term in _preferred_terms(start_terms, ["immediate", "remote immediate"]):
                    google_queries.append(f'"Remote" {_quote(role)} {_quote(term)}')

        for location in _preferred_locations(locations):
            google_queries.append(f'{_quote(role)} "Fall 2026" {location}')
            google_queries.append(f'{_quote(role)} "August 2026" {location}')

        if start_date:
            google_queries.append(f'{_quote(role)} "August 2026"')
            google_queries.append(f'{_quote(role)} "late August 2026"')

    for role in secondary_roles[:4]:
        if remote_enabled:
            google_queries.append(f'{_quote(role)} Remote')
        for location in _preferred_locations(locations)[:2]:
            google_queries.append(f'{_quote(role)} {location}')

    if part_time_enabled:
        for role in [role for role in roles if "part-time" in role.casefold()][:3]:
            google_queries.append(f'{_quote(role)} Remote')
            google_queries.append(f'{_quote(role)} Dallas')

    if internship_enabled or coop_enabled:
        for role in primary_roles[:3]:
            google_queries.append(f'{_quote(role)} internship "Fall 2026"')
            google_queries.append(f'{_quote(role)} co-op "Fall 2026"')

    for role in primary_roles[:4]:
        for keyword in keywords[:2]:
            google_queries.append(f'{_quote(role)} {keyword}')

    google_queries = _dedupe_preserving_order(google_queries)[:MAX_QUERIES_PER_SOURCE]
    linkedin_queries = [
        query
        if query.startswith(f"{LINKEDIN_JOBS_VIEW_PREFIX} ")
        else f"{LINKEDIN_JOBS_VIEW_PREFIX} {query}"
        for query in google_queries
    ][:MAX_QUERIES_PER_SOURCE]

    return {
        "google_jobs": google_queries,
        "linkedin_public": _dedupe_preserving_order(linkedin_queries),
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
        if location in {"Dallas", "Richardson", "Plano", "Frisco", "DFW", "Texas"}
    ]
    return preferred or locations[:4]


def _preferred_terms(start_terms: list[str], wanted_terms: list[str]) -> list[str]:
    wanted = {term.casefold() for term in wanted_terms}
    return [term for term in start_terms if term.casefold() in wanted] or wanted_terms[:1]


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
