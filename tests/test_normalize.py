from __future__ import annotations

from datetime import datetime, timezone

from jobfinder.models import JobNormalized
from jobfinder.normalize import (
    build_dedupe_hash,
    canonicalize_url,
    clean_duplicate_company_suffix,
    normalize_job,
    normalize_text,
)


def test_url_canonicalization_removes_tracking_parameters() -> None:
    url = (
        "https://Example.com/jobs/123/?foo=bar&utm_source=newsletter"
        "&trackingId=abc&source=linkedin&gclid=123"
    )

    assert canonicalize_url(url) == "https://example.com/jobs/123?foo=bar"


def test_url_canonicalization_removes_fragments() -> None:
    url = "https://example.com/jobs/123?foo=bar#application"

    assert canonicalize_url(url) == "https://example.com/jobs/123?foo=bar"


def test_text_normalization_handles_punctuation_casing_and_spacing() -> None:
    assert normalize_text("  Data,   ANALYTICS!!! Intern  ") == "data analyst intern"


def test_coop_variants_normalize_consistently() -> None:
    assert normalize_text("Analytics Co-op") == normalize_text("Analytics coop")
    assert normalize_text("Analytics Co Op") == normalize_text("Analytics coop")


def test_business_intelligence_normalizes_consistently_with_bi() -> None:
    assert normalize_text("Business Intelligence Intern") == normalize_text("BI Intern")


def test_dedupe_hash_is_stable() -> None:
    first = build_dedupe_hash("acme", "data analyst intern", "dallas tx")
    second = build_dedupe_hash("acme", "data analyst intern", "dallas tx")

    assert first == second


def test_normalize_job_creates_valid_normalized_job() -> None:
    raw_job = {
        "title": "Data Analytics Intern",
        "company": "Acme, Inc.",
        "location": "Dallas, TX",
        "url": "https://example.com/jobs/123/?utm_medium=email",
        "source": "manual",
        "source_query": "fall data analyst",
        "description": "Analyze product data.",
        "date_posted": "2026-05-01",
        "date_found": datetime(2026, 5, 23, tzinfo=timezone.utc),
    }

    job = normalize_job(raw_job)

    assert isinstance(job, JobNormalized)
    assert job.title == "Data Analytics Intern"
    assert job.canonical_url == "https://example.com/jobs/123"
    assert job.title_norm == "data analyst intern"
    assert job.company_norm == "acme inc"
    assert job.location_norm == "dallas tx"
    assert job.source == "manual"
    assert job.dedupe_hash == build_dedupe_hash(
        job.company_norm,
        job.title_norm,
        job.location_norm,
    )


def test_clean_duplicate_company_suffix_removes_dash_suffix() -> None:
    assert (
        clean_duplicate_company_suffix("Strategic Finance (FP&A) Intern - Blue Nile", "Blue Nile")
        == "Strategic Finance (FP&A) Intern"
    )


def test_clean_duplicate_company_suffix_removes_long_company_dash_suffix() -> None:
    assert (
        clean_duplicate_company_suffix(
            "Temporary Analyst - Northeastern University",
            "Northeastern University",
        )
        == "Temporary Analyst"
    )


def test_clean_duplicate_company_suffix_removes_short_company_dash_suffix() -> None:
    assert (
        clean_duplicate_company_suffix("Financial Planning & Analysis Intern - Guild", "Guild")
        == "Financial Planning & Analysis Intern"
    )


def test_clean_duplicate_company_suffix_removes_at_suffix() -> None:
    assert (
        clean_duplicate_company_suffix("Strategic Finance (FP&A) Intern at Blue Nile", "Blue Nile")
        == "Strategic Finance (FP&A) Intern"
    )


def test_clean_duplicate_company_suffix_does_not_remove_unrelated_role_text() -> None:
    assert (
        clean_duplicate_company_suffix("Blue Nile Analytics Data Analyst", "Blue Nile")
        == "Blue Nile Analytics Data Analyst"
    )


def test_normalize_job_removes_duplicate_company_suffix_from_title() -> None:
    job = normalize_job(
        {
            "title": "Strategic Finance (FP&A) Intern - Blue Nile",
            "company": "Blue Nile",
            "location": "Remote",
            "url": "https://example.com/jobs/blue-nile",
            "source": "test",
        }
    )

    assert job.title == "Strategic Finance (FP&A) Intern"
