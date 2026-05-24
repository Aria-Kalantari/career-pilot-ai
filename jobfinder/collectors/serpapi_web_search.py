from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_none

from jobfinder.collectors.base import BaseCollector


SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"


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
        }

    def collect(self) -> list[dict]:
        raw_jobs: list[dict] = []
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
        if url is None or "linkedin.com/jobs" not in url.casefold():
            return None
        self.quality_stats["total_linkedin_results_seen"] += 1

        if not is_linkedin_job_view_url(url):
            self.quality_stats["total_linkedin_non_job_pages_rejected"] += 1
            return None
        self.quality_stats["total_linkedin_job_view_kept"] += 1

        return {
            "title": _clean_string(result.get("title")) or "LinkedIn Job Posting",
            "company": "LinkedIn",
            "location": None,
            "url": url,
            "description": _clean_string(result.get("snippet")),
            "source": "serpapi_linkedin_public_search",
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
