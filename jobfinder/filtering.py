from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from jobfinder.location import classify_job_location_fit
from jobfinder.models import JobNormalized


ROLE_INCLUDE_KEYWORDS = [
    "data analyst",
    "data analytics",
    "business intelligence",
    "bi intern",
    "analytics intern",
    "analytics co-op",
    "analytics coop",
    "data science intern",
    "machine learning intern",
    "fp&a intern",
    "financial analyst intern",
    "ai evaluation",
    "coding benchmark",
    "model evaluation",
    "ml evaluation",
    "llm evaluation",
    "data quality",
    "algorithm evaluation",
]

TIMING_KEYWORDS = [
    "fall 2026",
    "fall",
    "september",
    "sep",
    "december",
    "dec",
    "co-op",
    "coop",
    "off-cycle",
    "4 month",
    "4-month",
    "internship",
    "intern",
]

WEAK_TIMING_KEYWORDS = {"internship", "intern"}

SEMANTIC_MAYBE_KEYWORDS = [
    "benchmark",
    "evaluation",
    "evaluator",
    "coding task",
    "code quality",
    "model response",
    "reasoning",
    "logic",
    "mathematical reasoning",
    "algorithm",
    "numerical",
    "matrix",
    "optimization",
    "data quality",
    "annotation quality",
    "llm",
    "ai model",
    "model behavior",
    "hallucination",
    "rubric",
    "test case",
    "unit test",
]

HIERARCHY_TITLE_KEYWORDS = [
    "senior",
    "staff",
    "principal",
    "manager",
    "director",
]

FULL_TIME_ONLY_KEYWORDS = [
    "full-time only",
    "full time only",
]

EXPERIENCE_MISMATCH_KEYWORDS = [
    "requires 3+ years",
    "requires 5+ years",
    "3+ years of experience",
    "5+ years of experience",
]

HARD_DEGREE_EXCLUSION_KEYWORDS = [
    "phd required",
    "ph.d. required",
    "doctorate required",
    "doctoral degree required",
    "must be enrolled in a phd program",
    "must be currently enrolled in a phd program",
    "currently pursuing a phd",
    "currently pursuing a ph.d.",
    "phd student required",
    "doctoral student required",
]

SOFT_DEGREE_WARNING_KEYWORDS = [
    "phd preferred",
    "ph.d. preferred",
    "doctoral degree preferred",
    "doctoral degree strongly preferred",
    "phd strongly preferred",
    "preference for phd candidates",
]

CITIZENSHIP_REQUIRED_KEYWORDS = [
    "us citizenship required",
    "u.s. citizenship required",
    "must be a us citizen",
    "must be a u.s. citizen",
]

CLEARANCE_EXPORT_CONTROL_KEYWORDS = [
    "security clearance required",
    "active clearance required",
    "top secret clearance",
    "secret clearance",
    "itar",
    "export control",
    "export-controlled",
]

LOW_QUALITY_WARNING_KEYWORDS = [
    "unpaid",
    "unpaid internship",
    "school credit only",
    "academic credit only",
    "commission only",
    "1099",
    "door to door",
    "door-to-door",
    "brand ambassador",
    "sales internship",
    "cold calling",
]

PRIMARY_LOW_QUALITY_KEYWORDS = [
    "commission only",
    "door to door",
    "door-to-door",
    "brand ambassador",
    "sales internship",
    "cold calling",
]

BROAD_ANALYTICS_KEYWORDS = [
    "data",
    "analytics",
    "analyst",
    "business intelligence",
    "bi",
    "machine learning",
    "ml",
    "ai",
    "sql",
    "dashboard",
    "reporting",
]

CANADA_LOCATION_KEYWORDS = [
    "canada",
    "in canada",
    "toronto",
    "vancouver",
    "ontario",
    "british columbia",
    "montreal",
    "ca.linkedin.com",
    "canada-based",
]

US_REMOTE_COMPATIBLE_KEYWORDS = [
    "remote us",
    "remote u.s.",
    "remote u s",
    "remote united states",
    "remote within united states",
    "remote within the united states",
    "open to us-based candidates",
    "open to u.s.-based candidates",
    "open to u s based candidates",
    "u.s.-based applicants",
    "us-based applicants",
    "u s based applicants",
    "work from anywhere in the us",
    "work from anywhere in the u.s.",
    "work from anywhere in the u s",
    "work from anywhere in united states",
]


@dataclass(frozen=True, kw_only=True, slots=True)
class EligibilityResult:
    eligibility_status: str
    eligibility_reason: str
    degree_filter_status: str | None
    degree_filter_reason: str | None
    citizenship_clearance_warning: bool
    citizenship_clearance_reason: str | None
    low_quality_warning: bool
    low_quality_reason: str | None
    matched_role_keywords: list[str]
    matched_timing_keywords: list[str]
    matched_semantic_keywords: list[str]
    excluded_keywords: list[str]


def evaluate_job_eligibility(
    job: JobNormalized | dict[str, Any],
    profile_location_policy: dict[str, Any] | None = None,
) -> EligibilityResult:
    title = _job_value(job, "title")
    description = _job_value(job, "description")
    company = _job_value(job, "company")
    location = _job_value(job, "location")
    url = _job_value(job, "url")

    title_text = _to_search_text(title)
    combined_text = _to_search_text(" ".join([title, description]))
    context_text = _to_search_text(" ".join([title, description, company, location, url]))

    matched_role_keywords = _match_keywords(combined_text, ROLE_INCLUDE_KEYWORDS)
    matched_timing_keywords = _match_keywords(combined_text, TIMING_KEYWORDS)
    matched_semantic_keywords = _match_keywords(combined_text, SEMANTIC_MAYBE_KEYWORDS)

    hierarchy_matches = _match_title_hierarchy(title_text)
    full_time_matches = _match_keywords(combined_text, FULL_TIME_ONLY_KEYWORDS)
    experience_matches = _match_keywords(combined_text, EXPERIENCE_MISMATCH_KEYWORDS)
    hard_degree_matches = _match_keywords(combined_text, HARD_DEGREE_EXCLUSION_KEYWORDS)
    soft_degree_matches = _match_keywords(combined_text, SOFT_DEGREE_WARNING_KEYWORDS)
    citizenship_matches = _match_keywords(combined_text, CITIZENSHIP_REQUIRED_KEYWORDS)
    clearance_matches = _match_keywords(combined_text, CLEARANCE_EXPORT_CONTROL_KEYWORDS)
    low_quality_matches = _match_keywords(context_text, LOW_QUALITY_WARNING_KEYWORDS)
    primary_low_quality_matches = _match_keywords(context_text, PRIMARY_LOW_QUALITY_KEYWORDS)
    canada_location_matches = _match_keywords(context_text, CANADA_LOCATION_KEYWORDS)
    us_remote_compatible_matches = _match_keywords(context_text, US_REMOTE_COMPATIBLE_KEYWORDS)
    has_canada_location_mismatch = bool(canada_location_matches and not us_remote_compatible_matches)

    degree_filter_status = None
    degree_filter_reason = None
    if hard_degree_matches:
        degree_filter_status = "skip_degree_mismatch"
        degree_filter_reason = _matched_reason("Hard PhD requirement found", hard_degree_matches)
    elif soft_degree_matches:
        degree_filter_status = "maybe_degree_warning"
        degree_filter_reason = _matched_reason("PhD preference found", soft_degree_matches)

    citizenship_clearance_warning = bool(
        citizenship_matches or clearance_matches or has_canada_location_mismatch
    )
    citizenship_clearance_reason = None
    if citizenship_matches:
        citizenship_clearance_reason = _matched_reason(
            "U.S. citizenship requirement needs manual review",
            citizenship_matches,
        )
    elif clearance_matches:
        citizenship_clearance_reason = _matched_reason(
            "Clearance or export-control language needs manual review",
            clearance_matches,
        )
    elif has_canada_location_mismatch:
        citizenship_clearance_reason = _matched_reason(
            "Canada-based role; candidate has U.S. work authorization, not Canadian work authorization",
            canada_location_matches,
        )

    low_quality_warning = bool(low_quality_matches)
    low_quality_reason = None
    if low_quality_matches:
        low_quality_reason = _matched_reason(
            "Low-quality internship pattern found",
            low_quality_matches,
        )

    excluded_keywords = [
        *hierarchy_matches,
        *full_time_matches,
        *experience_matches,
        *hard_degree_matches,
        *primary_low_quality_matches,
    ]

    hard_status = _hard_skip_status(
        hierarchy_matches=hierarchy_matches,
        full_time_matches=full_time_matches,
        experience_matches=experience_matches,
        hard_degree_matches=hard_degree_matches,
        primary_low_quality_matches=primary_low_quality_matches,
    )
    if hard_status is not None:
        return EligibilityResult(
            eligibility_status=hard_status[0],
            eligibility_reason=hard_status[1],
            degree_filter_status=degree_filter_status,
            degree_filter_reason=degree_filter_reason,
            citizenship_clearance_warning=citizenship_clearance_warning,
            citizenship_clearance_reason=citizenship_clearance_reason,
            low_quality_warning=low_quality_warning,
            low_quality_reason=low_quality_reason,
            matched_role_keywords=matched_role_keywords,
            matched_timing_keywords=matched_timing_keywords,
            matched_semantic_keywords=matched_semantic_keywords,
            excluded_keywords=excluded_keywords,
        )

    specific_timing_matches = [
        keyword for keyword in matched_timing_keywords if keyword not in WEAK_TIMING_KEYWORDS
    ]
    broad_analytics_matches = _match_keywords(combined_text, BROAD_ANALYTICS_KEYWORDS)

    if matched_role_keywords and specific_timing_matches:
        eligibility_status = "eligible"
        eligibility_reason = _matched_reason(
            "Strong role and Fall/off-cycle timing match",
            [*matched_role_keywords, *specific_timing_matches],
        )
    elif matched_role_keywords:
        eligibility_status = "maybe"
        eligibility_reason = _matched_reason(
            "Strong role match but no specific Fall/off-cycle timing found",
            matched_role_keywords,
        )
    elif matched_timing_keywords and broad_analytics_matches:
        eligibility_status = "maybe"
        eligibility_reason = _matched_reason(
            "Timing plus broad analytics/data wording found",
            [*matched_timing_keywords, *broad_analytics_matches],
        )
    elif matched_semantic_keywords:
        eligibility_status = "maybe"
        eligibility_reason = _matched_reason(
            "Niche technical/evaluation keywords found",
            matched_semantic_keywords,
        )
    else:
        eligibility_status = "skip_unrelated"
        eligibility_reason = "No target role, timing-plus-analytics, or niche technical match found."

    if soft_degree_matches and eligibility_status != "skip_unrelated":
        eligibility_status = "maybe_degree_warning"
        eligibility_reason = f"{eligibility_reason} {degree_filter_reason}"

    if (citizenship_matches or has_canada_location_mismatch) and not eligibility_status.startswith("skip_"):
        eligibility_status = "maybe_citizenship_warning"
        eligibility_reason = f"{eligibility_reason} {citizenship_clearance_reason}"

    if profile_location_policy is not None and not eligibility_status.startswith("skip_"):
        location_fit = classify_job_location_fit(
            title=title,
            location=location,
            description=description,
            url=url,
            profile_location_policy=profile_location_policy,
        )
        fit = str(location_fit["location_fit"])
        scope = str(location_fit["location_scope"])
        if fit == "mismatch":
            eligibility_status = "maybe"
            eligibility_reason = (
                f"{eligibility_reason} Location mismatch: {location_fit['reason']}"
            )
        elif fit in {"weak", "unknown"} and scope in {
            "us_out_of_area",
            "non_us",
            "unknown",
        }:
            if eligibility_status == "eligible":
                eligibility_status = "maybe"
            eligibility_reason = (
                f"{eligibility_reason} Location confidence reduced: {location_fit['reason']}"
            )

    return EligibilityResult(
        eligibility_status=eligibility_status,
        eligibility_reason=eligibility_reason,
        degree_filter_status=degree_filter_status,
        degree_filter_reason=degree_filter_reason,
        citizenship_clearance_warning=citizenship_clearance_warning,
        citizenship_clearance_reason=citizenship_clearance_reason,
        low_quality_warning=low_quality_warning,
        low_quality_reason=low_quality_reason,
        matched_role_keywords=matched_role_keywords,
        matched_timing_keywords=matched_timing_keywords,
        matched_semantic_keywords=matched_semantic_keywords,
        excluded_keywords=excluded_keywords,
    )


def _hard_skip_status(
    *,
    hierarchy_matches: list[str],
    full_time_matches: list[str],
    experience_matches: list[str],
    hard_degree_matches: list[str],
    primary_low_quality_matches: list[str],
) -> tuple[str, str] | None:
    if hierarchy_matches:
        return (
            "skip_senior",
            _matched_reason("Title contains senior/hierarchy keyword", hierarchy_matches),
        )
    if full_time_matches:
        return (
            "skip_full_time_only",
            _matched_reason("Posting says the role is full-time only", full_time_matches),
        )
    if experience_matches:
        return (
            "skip_experience_mismatch",
            _matched_reason("Posting requires several years of experience", experience_matches),
        )
    if hard_degree_matches:
        return (
            "skip_degree_mismatch",
            _matched_reason("Posting has a hard PhD/doctoral requirement", hard_degree_matches),
        )
    if primary_low_quality_matches:
        return (
            "skip_low_quality",
            _matched_reason("Posting appears primarily sales/commission/brand focused", primary_low_quality_matches),
        )
    return None


def _job_value(job: JobNormalized | dict[str, Any], key: str) -> str:
    if isinstance(job, dict):
        value = job.get(key)
    else:
        value = getattr(job, key)
    return "" if value is None else str(value)


def _match_keywords(search_text: str, keywords: list[str]) -> list[str]:
    return [keyword for keyword in keywords if _contains_phrase(search_text, keyword)]


def _match_title_hierarchy(title_text: str) -> list[str]:
    return [
        keyword
        for keyword in HIERARCHY_TITLE_KEYWORDS
        if re.search(rf"\b{re.escape(_to_search_text(keyword))}\b", title_text)
    ]


def _contains_phrase(search_text: str, phrase: str) -> bool:
    normalized_phrase = _to_search_text(phrase)
    if " " not in normalized_phrase:
        return re.search(rf"\b{re.escape(normalized_phrase)}s?\b", search_text) is not None
    return f" {normalized_phrase} " in f" {search_text} "


def _to_search_text(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _matched_reason(prefix: str, keywords: list[str]) -> str:
    return f"{prefix}: {', '.join(keywords)}."
