from __future__ import annotations

import re
from urllib.parse import urlparse


DEFAULT_DFW_LOCAL_AREAS = [
    "Dallas",
    "Dallas-Fort Worth",
    "DFW",
    "Richardson",
    "Plano",
    "Frisco",
    "Irving",
    "Addison",
    "Carrollton",
    "Allen",
    "McKinney",
    "Lewisville",
    "Fort Worth",
    "Arlington",
    "Denton",
    "Grapevine",
    "Coppell",
    "The Colony",
    "Farmers Branch",
]

DEFAULT_LOCATION_POLICY = {
    "country": "US",
    "remote_ok": True,
    "remote_scope": "US",
    "hybrid_onsite_allowed_only_in": DEFAULT_DFW_LOCAL_AREAS,
    "reject_non_remote_outside_local_area": True,
    "reject_non_us_unless_us_remote": True,
}

US_REMOTE_COMPATIBLE_PHRASES = [
    "remote us",
    "remote u.s.",
    "remote united states",
    "remote within united states",
    "remote within the united states",
    "united states remote",
    "u.s. remote",
    "us remote",
    "open to us-based candidates",
    "open to u.s.-based candidates",
    "open to u s based candidates",
    "u.s.-based applicants",
    "us-based applicants",
    "u s based applicants",
    "work from anywhere in the us",
    "work from anywhere in the u.s.",
    "work from anywhere in united states",
    "anywhere in the united states",
]

REMOTE_PHRASES = [
    "remote",
    "work from home",
    "work-from-home",
    "virtual",
    "distributed",
]

HYBRID_PHRASES = [
    "hybrid",
    "partially remote",
]

ONSITE_PHRASES = [
    "on-site",
    "onsite",
    "on site",
    "in-office",
    "in office",
    "office-based",
]

NON_US_KEYWORDS = [
    "canada",
    "toronto",
    "vancouver",
    "ontario",
    "british columbia",
    "montreal",
    "quebec",
    "mexico",
    "united kingdom",
    "london",
    "india",
    "europe",
    "germany",
    "france",
    "australia",
    "singapore",
    "ca.linkedin.com",
]

TEXAS_KEYWORDS = [
    "texas",
    " tx",
    ", tx",
    "austin",
    "houston",
    "san antonio",
]

US_OUT_OF_AREA_KEYWORDS = [
    "new york",
    "nyc",
    "atlanta",
    "jacksonville",
    "california",
    "san francisco",
    "los angeles",
    "san diego",
    "boston",
    "cambridge",
    "seattle",
    "chicago",
    "ohio",
    "columbus",
    "florida",
    "georgia",
    "north carolina",
    "south carolina",
    "virginia",
    "washington dc",
    "washington, dc",
    "new jersey",
    "pennsylvania",
    "colorado",
    "denver",
    "arizona",
    "phoenix",
    "illinois",
]

US_STATE_ABBREVIATIONS_OUT_OF_AREA = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
}

ATS_OR_COMPANY_DOMAINS = [
    "boards.greenhouse.io",
    "jobs.lever.co",
    "myworkdayjobs.com",
    "workdayjobs.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "icims.com",
    "jobvite.com",
    "bamboohr.com",
    "greenhouse.io",
    "lever.co",
]


def classify_job_location_fit(
    title: str | None,
    location: str | None,
    description: str | None,
    url: str | None,
    profile_location_policy: dict,
) -> dict:
    """Classify location fit with deterministic metro/country keyword rules."""
    policy = _merged_policy(profile_location_policy)
    text = _search_text(" ".join(_defined([title, location, description, url])))
    location_text = _search_text(location or "")

    remote = _has_any_phrase(text, REMOTE_PHRASES)
    hybrid = _has_any_phrase(text, HYBRID_PHRASES)
    onsite = _has_any_phrase(text, ONSITE_PHRASES)
    has_physical_location = bool(location_text and location_text not in {"remote", "united states", "us", "u s"})

    work_arrangement = "unknown"
    if hybrid:
        work_arrangement = "hybrid"
    elif remote:
        work_arrangement = "remote"
    elif onsite or has_physical_location:
        work_arrangement = "onsite"

    has_us_remote_compatibility = _has_any_phrase(text, US_REMOTE_COMPATIBLE_PHRASES)
    has_non_us = _has_non_us_indicator(text)
    has_dfw = _has_dfw_indicator(text, policy)
    has_texas = has_dfw or _has_texas_indicator(text, location_text)
    has_us_out_of_area = _has_us_out_of_area_indicator(text, location_text)

    location_scope = "unknown"
    if has_non_us and not has_us_remote_compatibility:
        location_scope = "non_us"
    elif work_arrangement == "remote" and (
        has_us_remote_compatibility or _location_mentions_united_states(location_text)
    ):
        location_scope = "us_remote"
    elif has_dfw:
        location_scope = "dfw_local"
    elif has_texas:
        location_scope = "texas"
    elif has_us_out_of_area:
        location_scope = "us_out_of_area"
    elif work_arrangement == "remote" and not has_non_us:
        location_scope = "us_remote" if _remote_scope_is_us(policy) else "unknown"

    warnings: list[str] = []
    location_fit = "unknown"
    reason = "Location and work arrangement are unclear."

    if work_arrangement == "remote":
        if has_non_us and not has_us_remote_compatibility:
            location_fit = "mismatch"
            reason = "Remote wording appears tied to a non-U.S. location without U.S.-remote compatibility."
            warnings.append(
                "Remote role has non-U.S. location indicators and no explicit U.S.-remote compatibility."
            )
        elif has_us_remote_compatibility or location_scope == "us_remote":
            location_fit = "strong" if has_us_remote_compatibility else "acceptable"
            reason = "Remote role appears compatible with U.S.-based candidates."
        else:
            location_fit = "weak"
            reason = "Remote role found, but U.S.-remote scope is not explicit."
            warnings.append("Remote scope is unclear; verify U.S.-based candidates are eligible.")
    elif work_arrangement in {"hybrid", "onsite"}:
        if location_scope == "dfw_local":
            location_fit = "strong"
            reason = "Hybrid/on-site role is in the DFW local target area."
        elif location_scope == "texas":
            location_fit = "weak"
            reason = "Hybrid/on-site role is in Texas but not clearly in the DFW local list."
            warnings.append("Texas role is not clearly within the DFW commute target area.")
        elif location_scope == "us_out_of_area":
            location_fit = "mismatch"
            reason = "Non-remote role is outside the DFW/Texas local target area."
            warnings.append("Non-remote out-of-area role should not be a top recommendation.")
        elif location_scope == "non_us":
            location_fit = "mismatch"
            reason = "Non-U.S. hybrid/on-site role is not compatible with this U.S.-focused search."
            warnings.append("Non-U.S. role should be skipped unless explicitly U.S.-remote compatible.")
        else:
            location_fit = "weak"
            reason = "Hybrid/on-site role has unclear local compatibility."
            warnings.append("Work arrangement suggests physical presence, but location fit is unclear.")
    else:
        if location_scope == "dfw_local":
            location_fit = "acceptable"
            reason = "Location is DFW/local, but work arrangement is not explicit."
            warnings.append("Work arrangement is unclear.")
        elif location_scope == "texas":
            location_fit = "weak"
            reason = "Location is Texas, but DFW/local fit and work arrangement are not explicit."
            warnings.append("Verify whether this Texas role is local, remote, or relocation-based.")
        elif location_scope == "us_out_of_area":
            location_fit = "weak"
            reason = "Location appears outside DFW/Texas and work arrangement is unclear."
            warnings.append("Out-of-area role needs explicit remote compatibility before applying.")
        elif location_scope == "non_us":
            location_fit = "mismatch"
            reason = "Non-U.S. role without explicit U.S.-remote compatibility."
            warnings.append("Non-U.S. role should be skipped unless U.S.-remote compatibility is explicit.")
        else:
            location_fit = "unknown"
            reason = "Location and work arrangement are unknown."
            warnings.append("Unknown location/work arrangement lowers confidence.")

    return {
        "work_arrangement": work_arrangement,
        "location_scope": location_scope,
        "location_fit": location_fit,
        "reason": reason,
        "warnings": warnings,
    }


def is_ats_or_company_url(url: str | None) -> bool:
    if not url:
        return False
    hostname = (urlparse(url).hostname or "").casefold()
    return any(hostname == domain or hostname.endswith(f".{domain}") for domain in ATS_OR_COMPANY_DOMAINS)


def is_linkedin_snippet_only(source: str | None, url: str | None, description: str | None) -> bool:
    source_text = (source or "").casefold()
    hostname = (urlparse(url or "").hostname or "").casefold()
    if "linkedin" not in source_text and "linkedin.com" not in hostname:
        return False
    return len((description or "").strip()) < 180


def _merged_policy(profile_location_policy: dict | None) -> dict:
    policy = dict(DEFAULT_LOCATION_POLICY)
    if isinstance(profile_location_policy, dict):
        policy.update(profile_location_policy)
    return policy


def _remote_scope_is_us(policy: dict) -> bool:
    return str(policy.get("remote_scope") or "").casefold() in {"us", "u.s.", "united states"}


def _location_mentions_united_states(location_text: str) -> bool:
    return location_text in {"remote united states", "united states", "us", "u s"} or (
        "united states" in location_text and "remote" in location_text
    )


def _has_dfw_indicator(text: str, policy: dict) -> bool:
    locations = policy.get("hybrid_onsite_allowed_only_in") or DEFAULT_DFW_LOCAL_AREAS
    if not isinstance(locations, list):
        locations = DEFAULT_DFW_LOCAL_AREAS
    normalized_locations = [_search_text(str(location)) for location in locations]
    return any(_contains_phrase(text, location) for location in normalized_locations if location)


def _has_texas_indicator(text: str, location_text: str) -> bool:
    if any(_contains_phrase(text, _search_text(keyword)) for keyword in TEXAS_KEYWORDS):
        return True
    return bool(re.search(r"(?:^|[,\s])tx(?:$|[,\s])", location_text))


def _has_non_us_indicator(text: str) -> bool:
    return any(_contains_phrase(text, _search_text(keyword)) for keyword in NON_US_KEYWORDS)


def _has_us_out_of_area_indicator(text: str, location_text: str) -> bool:
    if any(_contains_phrase(text, _search_text(keyword)) for keyword in US_OUT_OF_AREA_KEYWORDS):
        return True
    for abbreviation in US_STATE_ABBREVIATIONS_OUT_OF_AREA:
        if re.search(rf"(?:^|[,\s]){abbreviation.casefold()}(?:$|[,\s])", location_text):
            return True
    return False


def _has_any_phrase(text: str, phrases: list[str]) -> bool:
    return any(_contains_phrase(text, _search_text(phrase)) for phrase in phrases)


def _contains_phrase(text: str, phrase: str) -> bool:
    if not text or not phrase:
        return False
    if " " not in phrase:
        return re.search(rf"\b{re.escape(phrase)}\b", text) is not None
    return f" {phrase} " in f" {text} "


def _defined(values: list[str | None]) -> list[str]:
    return [value for value in values if value]


def _search_text(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"[^a-z0-9.]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()
