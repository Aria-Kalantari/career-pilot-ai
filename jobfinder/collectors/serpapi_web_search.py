from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_none

from jobfinder.collectors.base import BaseCollector
from jobfinder.location import is_ats_or_company_url
from jobfinder.normalize import clean_duplicate_company_suffix


SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
KNOWN_COMPANY_NAMES = {
    "prizepicks": "PrizePicks",
    "sharkninja": "SharkNinja",
}


class SerpAPIWebSearchCollector(BaseCollector):
    def __init__(
        self,
        api_key: str,
        queries: list[str],
        country: str = "US",
        limit_per_query: int = 10,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.queries = queries
        self.country = country
        self.limit_per_query = limit_per_query
        self.client = client
        self.errors: list[str] = []
        self.quality_stats: dict[str, int] = {
            "total_results_seen": 0,
            "total_linkedin_results_seen": 0,
            "total_linkedin_job_view_kept": 0,
            "total_linkedin_non_job_pages_rejected": 0,
            "total_ats_or_company_url": 0,
        }

    def collect(self, max_results: int | None = None) -> list[dict]:
        raw_jobs: list[dict] = []
        if max_results is not None and max_results <= 0:
            return raw_jobs
        owns_client = self.client is None
        client = self.client or httpx.Client(timeout=20)

        try:
            for query in self.queries:
                try:
                    payload = _get_json(client, self._params_for_query(query))
                    organic_results = payload.get("organic_results") or []
                    kept_for_query = 0
                    for result in organic_results:
                        if kept_for_query >= self.limit_per_query:
                            break
                        parsed = self._parse_result(result, query)
                        if parsed is not None:
                            raw_jobs.append(parsed)
                            kept_for_query += 1
                            if max_results is not None and len(raw_jobs) >= max_results:
                                return raw_jobs
                except Exception as error:
                    self.errors.append(f"{query}: {error}")
        finally:
            if owns_client:
                client.close()

        return raw_jobs

    def _params_for_query(self, query: str) -> dict[str, Any]:
        return {
            "engine": "google",
            "q": query,
            "api_key": self.api_key,
            "gl": self.country.casefold(),
            "hl": "en",
            "num": self.limit_per_query,
        }

    def _parse_result(self, result: dict[str, Any], query: str) -> dict | None:
        self.quality_stats["total_results_seen"] += 1
        url = _clean_string(result.get("link"))
        if url is None:
            return None

        if "linkedin.com/jobs" in url.casefold():
            self.quality_stats["total_linkedin_results_seen"] += 1
            if not is_linkedin_job_view_url(url):
                self.quality_stats["total_linkedin_non_job_pages_rejected"] += 1
                return None
            self.quality_stats["total_linkedin_job_view_kept"] += 1
            return self._parse_linkedin_result(result, query, url)

        if not is_ats_or_company_url(url):
            return None
        self.quality_stats["total_ats_or_company_url"] += 1
        return self._parse_public_ats_result(result, query, url)

    def _parse_linkedin_result(self, result: dict[str, Any], query: str, url: str) -> dict:
        parsed_title = parse_linkedin_public_job_title(
            _clean_string(result.get("title")) or "LinkedIn Job Posting",
            url,
        )
        company = parsed_title["company"] or "LinkedIn"
        title = parsed_title["title"]
        description = _clean_string(result.get("snippet"))
        if description is None and company != "LinkedIn":
            description = f"Public LinkedIn job result for {title} at {company}."

        return {
            "title": title,
            "company": company,
            "location": None,
            "url": url,
            "description": description,
            "source": "serpapi_linkedin_public_search",
            "source_query": query,
            "date_posted": None,
        }

    def _parse_public_ats_result(self, result: dict[str, Any], query: str, url: str) -> dict:
        title = _clean_public_search_title(_clean_string(result.get("title")) or "Public Job Posting")
        description = _clean_string(result.get("snippet"))
        company = _company_from_public_url(url)
        return {
            "title": clean_duplicate_company_suffix(title, company),
            "company": company,
            "location": None,
            "url": url,
            "description": description,
            "source": "serpapi_web_search",
            "source_query": query,
            "date_posted": None,
        }


def is_linkedin_job_view_url(url: str) -> bool:
    """Return True only for individual public LinkedIn job posting URLs."""
    parsed = urlparse(url.strip())
    hostname = (parsed.hostname or "").casefold()
    path = parsed.path.casefold()

    if hostname != "linkedin.com" and not hostname.endswith(".linkedin.com"):
        return False
    return path.startswith("/jobs/view/") and len(path) > len("/jobs/view/")


def parse_linkedin_public_job_title(raw_title: str, url: str | None = None) -> dict[str, str | None]:
    cleaned_title = _sanitize_linkedin_title(raw_title)

    hiring_match = re.split(r"\s+hiring\s+", cleaned_title, maxsplit=1, flags=re.IGNORECASE)
    if len(hiring_match) == 2:
        company = _clean_string(hiring_match[0])
        role = _clean_linkedin_job_title(hiring_match[1])
        if company and role:
            normalized_company = normalize_company_name(company)
            return {
                "company": normalized_company,
                "title": clean_duplicate_company_suffix(role, normalized_company),
            }

    if " at " in cleaned_title:
        role, company = cleaned_title.rsplit(" at ", 1)
        role = _clean_linkedin_job_title(role)
        company = _clean_string(company)
        if role and company:
            normalized_company = normalize_company_name(company)
            return {
                "company": normalized_company,
                "title": clean_duplicate_company_suffix(role, normalized_company),
            }

    company_from_url = _company_from_linkedin_url_slug(url)
    title = _clean_linkedin_job_title(cleaned_title)
    return {
        "company": company_from_url or "LinkedIn",
        "title": clean_duplicate_company_suffix(title, company_from_url),
    }


def normalize_company_name(company: str) -> str:
    cleaned_company = re.sub(r"\s+", " ", company).strip()
    return KNOWN_COMPANY_NAMES.get(cleaned_company.casefold(), cleaned_company)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, ValueError)),
    stop=stop_after_attempt(2),
    wait=wait_none(),
    reraise=True,
)
def _get_json(client: httpx.Client, params: dict[str, Any]) -> dict[str, Any]:
    response = client.get(SERPAPI_SEARCH_URL, params=params)
    if hasattr(response, "raise_for_status"):
        response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("SerpAPI response was not a JSON object.")
    return payload


def _clean_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _sanitize_linkedin_title(value: str) -> str:
    text = str(value).replace(" | LinkedIn", "")
    text = text.replace("\u2026", "...")
    text = text.replace("\u00e2\u20ac\u00a6", "...")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?:\.{3}|…)+$", "", text).strip()
    return re.sub(r"\s+", " ", text).strip() or "LinkedIn Job Posting"


def _clean_linkedin_job_title(value: str) -> str:
    text = _strip_linkedin_location_suffix(value)
    text = _strip_unclosed_parenthetical_suffix(text)
    text = re.sub(r"\s+(?:in|at|for)$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*[,:\-]+\s*$", "", text).strip()
    return re.sub(r"\s+", " ", text).strip() or "LinkedIn Job Posting"


def _clean_public_search_title(value: str) -> str:
    text = str(value).replace(" | Greenhouse", "")
    text = text.replace(" | Lever", "")
    text = text.replace(" | Workday", "")
    text = re.sub(r"\s+-\s+Careers\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+\|\s+Careers\s*$", "", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip() or "Public Job Posting"


def _strip_linkedin_location_suffix(value: str) -> str:
    text = _sanitize_linkedin_title(value)
    if " in " not in text:
        return text

    before, suffix = text.rsplit(" in ", 1)
    if before.strip() and _looks_like_location_suffix(suffix):
        return before.strip()
    return text


def _strip_unclosed_parenthetical_suffix(value: str) -> str:
    text = value.strip()
    if text.count("(") > text.count(")"):
        text = re.sub(r"\s*\([^)]*$", "", text).strip()
    return text


def _looks_like_location_suffix(value: str) -> bool:
    suffix = value.strip().casefold()
    if not suffix or len(suffix) > 80:
        return False
    if "," in suffix:
        return True
    return suffix in {
        "united states",
        "remote",
        "hybrid",
        "on-site",
        "onsite",
        "worldwide",
    } or suffix.endswith(" area") or suffix.endswith(" metropolitan area")


def _company_from_linkedin_url_slug(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url.strip())
    path = parsed.path.strip("/")
    marker = "jobs/view/"
    if marker not in path:
        return None

    slug = path.split(marker, 1)[1].strip("/")
    slug = re.sub(r"-?\d+$", "", slug).strip("-")
    if "-at-" not in slug:
        return None

    company_slug = slug.rsplit("-at-", 1)[1].strip("-")
    if not company_slug:
        return None
    company = " ".join(part.capitalize() for part in company_slug.split("-") if part)
    return normalize_company_name(company)


def _company_from_public_url(url: str) -> str:
    parsed = urlparse(url.strip())
    hostname = (parsed.hostname or "").casefold()
    path_parts = [part for part in parsed.path.split("/") if part]
    if hostname.endswith("boards.greenhouse.io") and path_parts:
        return _slug_to_company(path_parts[0])
    if hostname.endswith("jobs.lever.co") and path_parts:
        return _slug_to_company(path_parts[0])
    if "myworkdayjobs.com" in hostname or "workdayjobs.com" in hostname:
        first_host_part = hostname.split(".", 1)[0]
        return _slug_to_company(first_host_part)
    return parsed.hostname or "Company Careers"


def _slug_to_company(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", " ", value).strip()
    return normalize_company_name(" ".join(part.capitalize() for part in text.split())) or "Company Careers"
