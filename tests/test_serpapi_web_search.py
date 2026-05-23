from __future__ import annotations

from jobfinder.collectors.serpapi_web_search import SerpAPIWebSearchCollector


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class FakeClient:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.requests: list[dict] = []

    def get(self, url: str, params: dict) -> FakeResponse:
        self.requests.append({"url": url, "params": params})
        return FakeResponse(self.payload)


def test_parses_organic_results_and_keeps_only_linkedin_jobs_urls() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {
                    "title": "Data Analyst Intern - LinkedIn",
                    "link": "https://www.linkedin.com/jobs/view/123",
                    "snippet": "Fall 2026 internship.",
                },
                {
                    "title": "Company Careers",
                    "link": "https://example.com/jobs/123",
                    "snippet": "Not LinkedIn.",
                },
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector("key", ["site:linkedin.com/jobs"], client=client).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Data Analyst Intern - LinkedIn"
    assert jobs[0]["company"] == "LinkedIn"
    assert jobs[0]["location"] is None
    assert jobs[0]["url"] == "https://www.linkedin.com/jobs/view/123"
    assert jobs[0]["description"] == "Fall 2026 internship."
    assert jobs[0]["source"] == "serpapi_linkedin_public_search"
    assert jobs[0]["source_query"] == "site:linkedin.com/jobs"
    assert jobs[0]["date_posted"] is None


def test_missing_title_uses_default_title() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {
                    "link": "https://www.linkedin.com/jobs/view/123",
                    "snippet": "Snippet only.",
                }
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector("key", ["query"], client=client).collect()

    assert jobs[0]["title"] == "LinkedIn Job Posting"


def test_respects_limit_per_query_after_filtering_linkedin_results() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {"title": "One", "link": "https://example.com/not-linkedin"},
                {"title": "Two", "link": "https://www.linkedin.com/jobs/view/2"},
                {"title": "Three", "link": "https://www.linkedin.com/jobs/view/3"},
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector(
        "key",
        ["query"],
        limit_per_query=1,
        client=client,
    ).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Two"


def test_does_not_fetch_linkedin_pages() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {"title": "One", "link": "https://www.linkedin.com/jobs/view/1"},
            ]
        }
    )

    SerpAPIWebSearchCollector("key", ["query"], client=client).collect()

    assert len(client.requests) == 1
    assert client.requests[0]["params"]["engine"] == "google"
