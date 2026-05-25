from __future__ import annotations

from jobfinder.collectors.serpapi_google_jobs import SerpAPIGoogleJobsCollector


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class FakeClient:
    def __init__(self, payloads: list[dict]) -> None:
        self.payloads = payloads
        self.requests: list[dict] = []

    def get(self, url: str, params: dict) -> FakeResponse:
        self.requests.append({"url": url, "params": params})
        return FakeResponse(self.payloads.pop(0))


def test_parses_normal_jobs_results_response() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {
                        "title": "Data Analyst Intern",
                        "company_name": "Acme",
                        "location": "Dallas, TX",
                        "description": "Fall 2026 internship.",
                        "apply_options": [{"link": "https://example.com/apply"}],
                        "detected_extensions": {"posted_at": "2 days ago"},
                    }
                ]
            }
        ]
    )

    jobs = SerpAPIGoogleJobsCollector(
        api_key="test-key",
        queries=["data analyst intern"],
        client=client,
    ).collect()

    assert jobs == [
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/apply",
            "description": "Fall 2026 internship.",
            "source": "serpapi_google_jobs",
            "source_query": "data analyst intern",
            "date_posted": "2 days ago",
        }
    ]
    assert client.requests[0]["params"]["engine"] == "google_jobs"
    assert client.requests[0]["params"]["gl"] == "us"


def test_prefers_apply_options_link() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {
                        "title": "Data Analyst Intern",
                        "apply_options": [{"link": "https://example.com/apply"}],
                        "related_links": [{"link": "https://example.com/related"}],
                    }
                ]
            }
        ]
    )

    jobs = SerpAPIGoogleJobsCollector("key", ["query"], client=client).collect()

    assert jobs[0]["url"] == "https://example.com/apply"


def test_falls_back_to_related_links() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {
                        "title": "Data Analyst Intern",
                        "related_links": [{"link": "https://example.com/related"}],
                    }
                ]
            }
        ]
    )

    jobs = SerpAPIGoogleJobsCollector("key", ["query"], client=client).collect()

    assert jobs[0]["url"] == "https://example.com/related"


def test_falls_back_to_synthetic_serpapi_url() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {
                        "title": "Data Analyst Intern",
                        "job_id": "abc123",
                    }
                ]
            }
        ]
    )

    jobs = SerpAPIGoogleJobsCollector("key", ["query"], client=client).collect()

    assert jobs[0]["url"] == "serpapi://google_jobs/abc123"


def test_handles_missing_optional_fields() -> None:
    client = FakeClient([{"jobs_results": [{"title": "Data Analyst Intern", "job_id": "1"}]}])

    jobs = SerpAPIGoogleJobsCollector("key", ["query"], client=client).collect()

    assert jobs[0]["company"] is None
    assert jobs[0]["location"] is None
    assert jobs[0]["description"] is None
    assert jobs[0]["date_posted"] is None
    assert jobs[0]["source"] == "serpapi_google_jobs"
    assert jobs[0]["source_query"] == "query"


def test_respects_limit_per_query() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {"title": "Data Analyst Intern", "job_id": "1"},
                    {"title": "Data Science Intern", "job_id": "2"},
                ]
            }
        ]
    )

    jobs = SerpAPIGoogleJobsCollector(
        "key",
        ["query"],
        limit_per_query=1,
        client=client,
    ).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Data Analyst Intern"


def test_collect_can_stop_after_max_results() -> None:
    client = FakeClient(
        [
            {
                "jobs_results": [
                    {"title": "Data Analyst Intern", "job_id": "1"},
                    {"title": "Data Science Intern", "job_id": "2"},
                ]
            },
            {
                "jobs_results": [
                    {"title": "Machine Learning Intern", "job_id": "3"},
                ]
            },
        ]
    )

    jobs = SerpAPIGoogleJobsCollector(
        "key",
        ["query one", "query two"],
        client=client,
    ).collect(max_results=1)

    assert len(jobs) == 1
    assert len(client.requests) == 1
