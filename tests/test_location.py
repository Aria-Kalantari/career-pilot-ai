from __future__ import annotations

from jobfinder.location import classify_job_location_fit


POLICY = {
    "country": "US",
    "remote_ok": True,
    "remote_scope": "US",
    "hybrid_onsite_allowed_only_in": [
        "Dallas",
        "Dallas-Fort Worth",
        "DFW",
        "Richardson",
        "Plano",
        "Frisco",
        "Fort Worth",
    ],
    "reject_non_remote_outside_local_area": True,
    "reject_non_us_unless_us_remote": True,
}


def test_remote_us_job_is_acceptable() -> None:
    result = classify_job_location_fit(
        title="Data Analyst Intern",
        location="Remote, United States",
        description="Fall 2026 remote role within the United States.",
        url="https://example.com/jobs/1",
        profile_location_policy=POLICY,
    )

    assert result["work_arrangement"] == "remote"
    assert result["location_scope"] == "us_remote"
    assert result["location_fit"] in {"acceptable", "strong"}


def test_dallas_hybrid_job_is_strong() -> None:
    result = classify_job_location_fit(
        title="Data Analyst Intern",
        location="Dallas, TX",
        description="Fall 2026 hybrid internship.",
        url=None,
        profile_location_policy=POLICY,
    )

    assert result["work_arrangement"] == "hybrid"
    assert result["location_scope"] == "dfw_local"
    assert result["location_fit"] == "strong"


def test_plano_onsite_job_is_strong() -> None:
    result = classify_job_location_fit(
        title="Business Intelligence Intern",
        location="Plano, TX",
        description="On-site Fall 2026 internship.",
        url=None,
        profile_location_policy=POLICY,
    )

    assert result["work_arrangement"] == "onsite"
    assert result["location_scope"] == "dfw_local"
    assert result["location_fit"] == "strong"


def test_new_york_onsite_job_is_mismatch() -> None:
    result = classify_job_location_fit(
        title="Data Analyst Intern",
        location="New York, NY",
        description="On-site Fall 2026 internship.",
        url=None,
        profile_location_policy=POLICY,
    )

    assert result["location_scope"] == "us_out_of_area"
    assert result["location_fit"] == "mismatch"


def test_canada_job_is_mismatch() -> None:
    result = classify_job_location_fit(
        title="Data Engineering Intern in Canada",
        location="Toronto, Ontario, Canada",
        description="Fall 2026 internship.",
        url="https://ca.linkedin.com/jobs/view/123",
        profile_location_policy=POLICY,
    )

    assert result["location_scope"] == "non_us"
    assert result["location_fit"] == "mismatch"


def test_unknown_location_and_work_arrangement_is_unknown() -> None:
    result = classify_job_location_fit(
        title="Data Analyst Intern",
        location=None,
        description="Fall 2026 internship using SQL.",
        url="https://www.linkedin.com/jobs/view/123",
        profile_location_policy=POLICY,
    )

    assert result["work_arrangement"] == "unknown"
    assert result["location_scope"] == "unknown"
    assert result["location_fit"] == "unknown"


def test_remote_canada_requires_explicit_us_remote_compatibility() -> None:
    canada_remote = classify_job_location_fit(
        title="Remote Data Analyst Intern",
        location="Remote - Canada",
        description="Remote internship for Canada.",
        url="https://ca.linkedin.com/jobs/view/123",
        profile_location_policy=POLICY,
    )
    us_compatible = classify_job_location_fit(
        title="Remote Data Analyst Intern",
        location="Remote - Canada",
        description="Remote role open to U.S.-based candidates within the United States.",
        url="https://ca.linkedin.com/jobs/view/123",
        profile_location_policy=POLICY,
    )

    assert canada_remote["location_fit"] == "mismatch"
    assert us_compatible["location_scope"] == "us_remote"
    assert us_compatible["location_fit"] in {"acceptable", "strong"}
