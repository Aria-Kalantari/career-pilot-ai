from __future__ import annotations

from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_none

from jobfinder.collectors.base import BaseCollector


SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"


class SerpAPIGoogleJobsCollector(BaseCollector):
    def __init__(
        self,
        api_key: str,
        queries: list[str],
        country: str = "US",
        location: str | None = None,
        limit_per_query: int = 20,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.queries = queries
        self.country = country
        self.location = location
        self.limit_per_query = limit_per_query
        self.client = client
        self.errors: list[str] = []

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
                    jobs_results = payload.get("jobs_results") or []
                    for result in jobs_results[: self.limit_per_query]:
                        parsed = self._parse_result(result, query)
                        if parsed is not None:
                            raw_jobs.append(parsed)
                            if max_results is not None and len(raw_jobs) >= max_results:
                                return raw_jobs
                except Exception as error:
                    self.errors.append(f"{query}: {error}")
        finally:
            if owns_client:
                client.close()

        return raw_jobs

    def _params_for_query(self, query: str) -> dict[str, Any]:
        params: dict[str, Any] = {
            "engine": "google_jobs",
            "q": query,
            "api_key": self.api_key,
            "gl": self.country.casefold(),
            "hl": "en",
            "num": self.limit_per_query,
        }
        if self.location:
            params["location"] = self.location
        return params

    def _parse_result(self, result: dict[str, Any], query: str) -> dict | None:
        title = _clean_string(result.get("title"))
        if title is None:
            return None

        job_id = _clean_string(result.get("job_id"))
        url = _best_job_url(result)
        if url is None and job_id is not None:
            url = f"serpapi://google_jobs/{job_id}"
        if url is None:
            return None

        detected_extensions = result.get("detected_extensions")
        if not isinstance(detected_extensions, dict):
            detected_extensions = {}

        return {
            "title": title,
            "company": _clean_string(result.get("company_name") or result.get("company")),
            "location": _clean_string(result.get("location")),
            "url": url,
            "description": _clean_string(result.get("description")),
            "source": "serpapi_google_jobs",
            "source_query": query,
            "date_posted": _clean_string(
                result.get("date_posted")
                or result.get("posted_at")
                or detected_extensions.get("posted_at")
            ),
        }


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


def _best_job_url(result: dict[str, Any]) -> str | None:
    apply_options = result.get("apply_options")
    if isinstance(apply_options, list):
        for option in apply_options:
            if isinstance(option, dict):
                url = _clean_string(option.get("link"))
                if url:
                    return url

    related_links = result.get("related_links")
    if isinstance(related_links, list):
        for link in related_links:
            if isinstance(link, dict):
                url = _clean_string(link.get("link"))
                if url:
                    return url

    return _clean_string(result.get("share_link"))


def _clean_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
