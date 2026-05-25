from __future__ import annotations

import pytest

from jobfinder.collectors.serpapi_web_search import (
    SerpAPIWebSearchCollector,
    is_linkedin_job_view_url,
    parse_linkedin_public_job_title,
)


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


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123456789",
        "https://www.linkedin.com/jobs/view/some-role-at-company-123456789",
        "https://linkedin.com/jobs/view/123456789",
        "https://uk.linkedin.com/jobs/view/123456789",
        "https://in.linkedin.com/jobs/view/some-role-at-company-123456789",
        "https://www.linkedin.com/jobs/view/123456789?trk=public_jobs_topcard-title",
    ],
)
def test_is_linkedin_job_view_url_accepts_individual_job_pages(url: str) -> None:
    assert is_linkedin_job_view_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/data-analytics-intern-jobs-ohio",
        "https://www.linkedin.com/jobs/data-intern-jobs",
        "https://www.linkedin.com/jobs/search",
        "https://www.linkedin.com/jobs/collections",
        "https://www.linkedin.com/jobs",
        "https://www.linkedin.com/jobs/",
        "https://example.com/jobs/view/123456789",
    ],
)
def test_is_linkedin_job_view_url_rejects_generic_or_non_linkedin_pages(url: str) -> None:
    assert is_linkedin_job_view_url(url) is False


def test_parse_linkedin_public_job_title_sanitizes_before_parsing() -> None:
    parsed = parse_linkedin_public_job_title(
        "  PrizePicks   hiring   Business Intelligence Intern - Fall 2026 in Atlanta, GA ... | LinkedIn  "
    )

    assert parsed == {
        "company": "PrizePicks",
        "title": "Business Intelligence Intern - Fall 2026",
    }


def test_parse_linkedin_public_job_title_removes_unicode_ellipsis() -> None:
    parsed = parse_linkedin_public_job_title(
        "Connors Group hiring Intern Analyst/Co-Op - Fall 2026 in United States…"
    )

    assert parsed == {
        "company": "Connors Group",
        "title": "Intern Analyst/Co-Op - Fall 2026",
    }


def test_parse_linkedin_public_job_title_handles_hiring_pattern_with_location() -> None:
    parsed = parse_linkedin_public_job_title(
        "PrizePicks hiring Business Intelligence Intern - Fall 2026 in Atlanta, GA | LinkedIn"
    )

    assert parsed == {
        "company": "PrizePicks",
        "title": "Business Intelligence Intern - Fall 2026",
    }


def test_parse_linkedin_public_job_title_removes_trailing_standalone_in() -> None:
    parsed = parse_linkedin_public_job_title(
        "PrizePicks hiring Business Intelligence Intern - Fall 2026 in ..."
    )

    assert parsed == {
        "company": "PrizePicks",
        "title": "Business Intelligence Intern - Fall 2026",
    }


def test_parse_linkedin_public_job_title_removes_trailing_standalone_in_for_coop() -> None:
    parsed = parse_linkedin_public_job_title(
        "Connors Group hiring Intern Analyst/Co-Op - Fall 2026 in ..."
    )

    assert parsed == {
        "company": "Connors Group",
        "title": "Intern Analyst/Co-Op - Fall 2026",
    }


def test_parse_linkedin_public_job_title_handles_hiring_pattern_without_specific_city() -> None:
    parsed = parse_linkedin_public_job_title(
        "Connors Group hiring Intern Analyst/Co-Op - Fall 2026 in United States"
    )

    assert parsed == {
        "company": "Connors Group",
        "title": "Intern Analyst/Co-Op - Fall 2026",
    }


def test_parse_linkedin_public_job_title_handles_role_at_company_pattern() -> None:
    parsed = parse_linkedin_public_job_title(
        "Fall 2026: Analytics & BI Intern, D2C (September to December) at SharkNinja | LinkedIn"
    )

    assert parsed == {
        "company": "SharkNinja",
        "title": "Fall 2026: Analytics & BI Intern, D2C (September to December)",
    }


def test_parse_linkedin_public_job_title_removes_truncated_parenthetical_suffix() -> None:
    parsed = parse_linkedin_public_job_title(
        "Fall 2026: Analytics & BI Intern, D2C (September to at SharkNinja | LinkedIn"
    )

    assert parsed == {
        "company": "SharkNinja",
        "title": "Fall 2026: Analytics & BI Intern, D2C",
    }


def test_parse_linkedin_public_job_title_uses_last_at_for_role_at_company_pattern() -> None:
    parsed = parse_linkedin_public_job_title("Data Analyst (Remote at times) at SharkNinja")

    assert parsed == {
        "company": "SharkNinja",
        "title": "Data Analyst (Remote at times)",
    }


def test_parse_linkedin_public_job_title_falls_back_to_url_slug_company() -> None:
    parsed = parse_linkedin_public_job_title(
        "Business Intelligence Intern - Fall 2026",
        "https://www.linkedin.com/jobs/view/business-intelligence-intern-fall-2026-at-prizepicks-4405378180",
    )

    assert parsed == {
        "company": "PrizePicks",
        "title": "Business Intelligence Intern - Fall 2026",
    }


def test_parse_linkedin_public_job_title_falls_back_to_multiword_url_slug_company() -> None:
    parsed = parse_linkedin_public_job_title(
        "Intern Analyst/Co-Op - Fall 2026",
        "https://www.linkedin.com/jobs/view/intern-analyst-co-op-fall-2026-at-connors-group-4365296346",
    )

    assert parsed == {
        "company": "Connors Group",
        "title": "Intern Analyst/Co-Op - Fall 2026",
    }


def test_parse_linkedin_public_job_title_falls_back_to_known_sharkninja_capitalization() -> None:
    parsed = parse_linkedin_public_job_title(
        "Fall 2026: Analytics & BI Intern, D2C",
        "https://www.linkedin.com/jobs/view/fall-2026-analytics-bi-intern-d2c-at-sharkninja-4398381695",
    )

    assert parsed == {
        "company": "SharkNinja",
        "title": "Fall 2026: Analytics & BI Intern, D2C",
    }


def test_parse_linkedin_public_job_title_removes_duplicate_company_dash_suffix() -> None:
    parsed = parse_linkedin_public_job_title(
        "Strategic Finance (FP&A) Intern - Blue Nile",
        "https://www.linkedin.com/jobs/view/strategic-finance-fp-a-intern-at-blue-nile-1",
    )

    assert parsed == {
        "company": "Blue Nile",
        "title": "Strategic Finance (FP&A) Intern",
    }


def test_parse_linkedin_public_job_title_removes_duplicate_company_pipe_suffix() -> None:
    parsed = parse_linkedin_public_job_title(
        "Temporary Analyst | Northeastern University",
        "https://www.linkedin.com/jobs/view/temporary-analyst-at-northeastern-university-1",
    )

    assert parsed == {
        "company": "Northeastern University",
        "title": "Temporary Analyst",
    }


def test_parses_organic_results_and_keeps_only_linkedin_job_view_urls() -> None:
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
                {
                    "title": "Data Analytics Intern Jobs Ohio",
                    "link": "https://www.linkedin.com/jobs/data-analytics-intern-jobs-ohio",
                    "snippet": "Generic LinkedIn search page.",
                },
            ]
        }
    )

    collector = SerpAPIWebSearchCollector(
        "key",
        ["site:linkedin.com/jobs/view"],
        client=client,
    )
    jobs = collector.collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Data Analyst Intern - LinkedIn"
    assert jobs[0]["company"] == "LinkedIn"
    assert jobs[0]["location"] is None
    assert jobs[0]["url"] == "https://www.linkedin.com/jobs/view/123"
    assert jobs[0]["description"] == "Fall 2026 internship."
    assert jobs[0]["source"] == "serpapi_linkedin_public_search"
    assert jobs[0]["source_query"] == "site:linkedin.com/jobs/view"
    assert jobs[0]["date_posted"] is None
    assert collector.quality_stats == {
        "total_results_seen": 3,
        "total_linkedin_results_seen": 2,
        "total_linkedin_job_view_kept": 1,
        "total_linkedin_non_job_pages_rejected": 1,
        "total_ats_or_company_url": 0,
    }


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


def test_collect_can_stop_after_max_results() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {"title": "One", "link": "https://www.linkedin.com/jobs/view/1"},
                {"title": "Two", "link": "https://www.linkedin.com/jobs/view/2"},
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector(
        "key",
        ["query one", "query two"],
        client=client,
    ).collect(max_results=1)

    assert len(jobs) == 1
    assert len(client.requests) == 1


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


def test_collector_uses_parsed_company_and_clean_title() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {
                    "title": (
                        "PrizePicks hiring Business Intelligence Intern - Fall 2026 "
                        "in Atlanta, GA | LinkedIn"
                    ),
                    "link": (
                        "https://www.linkedin.com/jobs/view/"
                        "business-intelligence-intern-fall-2026-at-prizepicks-4405378180"
                    ),
                    "snippet": "Fall 2026 business intelligence internship.",
                }
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector(
        "key",
        ["site:linkedin.com/jobs/view"],
        client=client,
    ).collect()

    assert jobs[0]["company"] == "PrizePicks"
    assert jobs[0]["title"] == "Business Intelligence Intern - Fall 2026"
    assert jobs[0]["description"] == "Fall 2026 business intelligence internship."


def test_parses_public_ats_results_from_google_search() -> None:
    client = FakeClient(
        {
            "organic_results": [
                {
                    "title": "Data Analyst Intern - Careers",
                    "link": "https://boards.greenhouse.io/acme/jobs/123",
                    "snippet": "Fall 2026 internship with SQL dashboards.",
                },
                {
                    "title": "Generic Blog",
                    "link": "https://example.com/blog",
                    "snippet": "Not a job.",
                },
            ]
        }
    )

    jobs = SerpAPIWebSearchCollector(
        "key",
        ['site:boards.greenhouse.io "Data Analyst Intern" "Fall 2026"'],
        client=client,
    ).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Data Analyst Intern"
    assert jobs[0]["company"] == "Acme"
    assert jobs[0]["source"] == "serpapi_web_search"
    assert jobs[0]["url"] == "https://boards.greenhouse.io/acme/jobs/123"
    assert jobs[0]["description"] == "Fall 2026 internship with SQL dashboards."
