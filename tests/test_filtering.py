from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from jobfinder.db import (
    Base,
    Job,
    insert_job_if_new,
    make_engine,
    update_job_eligibility,
)
from jobfinder.filtering import evaluate_job_eligibility
from jobfinder.normalize import normalize_job


LOCATION_POLICY = {
    "country": "US",
    "remote_ok": True,
    "remote_scope": "US",
    "hybrid_onsite_allowed_only_in": ["Dallas", "Plano", "Frisco", "Richardson", "DFW"],
    "reject_non_remote_outside_local_area": True,
    "reject_non_us_unless_us_remote": True,
}


def test_data_analyst_fall_internship_is_eligible() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 internship working with SQL dashboards.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "eligible"
    assert "data analyst" in result.matched_role_keywords
    assert "fall 2026" in result.matched_timing_keywords


def test_data_science_intern_with_no_fall_timing_is_maybe() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Science Intern",
            "description": "Build Python models and analyze customer data.",
            "company": "Acme",
            "location": "Remote",
        }
    )

    assert result.eligibility_status == "maybe"
    assert "data science intern" in result.matched_role_keywords


def test_generic_ai_evaluation_role_can_be_maybe_from_semantic_keywords() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Research Assistant",
            "description": (
                "Review model response quality, reasoning failures, rubrics, "
                "hallucination patterns, and test case behavior."
            ),
            "company": "Acme AI",
            "location": "Remote",
        }
    )

    assert result.eligibility_status == "maybe"
    assert {"model response", "reasoning", "rubric", "test case"}.issubset(
        set(result.matched_semantic_keywords)
    )


def test_senior_role_title_is_skip_senior() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Senior Data Analyst",
            "description": "Fall analytics role.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "skip_senior"
    assert "senior" in result.excluded_keywords


def test_senior_manager_only_in_description_does_not_skip_senior() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": (
                "Fall 2026 internship. You will report to the Senior Data "
                "Science Manager."
            ),
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "eligible"
    assert "senior" not in result.excluded_keywords
    assert "manager" not in result.excluded_keywords


def test_full_time_only_role_is_skip_full_time_only() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "This internship is full-time only during the semester.",
            "company": "Acme",
            "location": "Plano, TX",
        }
    )

    assert result.eligibility_status == "skip_full_time_only"


def test_phd_required_role_is_skip_degree_mismatch() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Machine Learning Intern",
            "description": "Applicants must be currently enrolled in a PhD program.",
            "company": "Acme",
            "location": "Remote",
        }
    )

    assert result.eligibility_status == "skip_degree_mismatch"
    assert result.degree_filter_status == "skip_degree_mismatch"


def test_phd_preferred_role_is_degree_warning_not_hard_skip() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 internship. PhD preferred, but not required.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "maybe_degree_warning"
    assert result.degree_filter_status == "maybe_degree_warning"


def test_us_citizenship_required_gets_warning() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 internship. U.S. citizenship required.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "maybe_citizenship_warning"
    assert result.citizenship_clearance_warning is True
    assert result.citizenship_clearance_reason is not None


def test_itar_export_control_role_gets_warning() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall internship supporting export-controlled programs.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.citizenship_clearance_warning is True
    assert result.citizenship_clearance_reason is not None


def test_low_quality_sales_role_is_warned_or_skipped() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Brand Ambassador Sales Internship",
            "description": "Commission only door-to-door cold calling role.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.low_quality_warning is True
    assert result.eligibility_status == "skip_low_quality"


def test_unrelated_role_is_skip_unrelated() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Graphic Design Assistant",
            "description": "Create social media graphics for a local studio.",
            "company": "Acme",
            "location": "Dallas, TX",
        }
    )

    assert result.eligibility_status == "skip_unrelated"


def test_canada_job_gets_location_work_authorization_warning() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Engineering Intern in Canada",
            "description": "Fall 2026 internship working with data pipelines.",
            "company": "Super.com",
            "location": "Canada",
            "url": "https://ca.linkedin.com/jobs/view/data-engineering-intern-at-super-com-4413079131",
        }
    )

    assert result.eligibility_status == "maybe_citizenship_warning"
    assert result.citizenship_clearance_warning is True
    assert result.citizenship_clearance_reason is not None
    assert "Canada-based role" in result.citizenship_clearance_reason
    assert "not Canadian work authorization" in result.citizenship_clearance_reason


def test_canada_job_is_not_clean_eligible_unless_us_remote_compatible() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern in Canada",
            "description": "Fall 2026 internship in Toronto with SQL dashboards.",
            "company": "Acme",
            "location": "Toronto, Ontario, Canada",
            "url": "https://ca.linkedin.com/jobs/view/data-analyst-intern-at-acme-123",
        }
    )

    assert result.eligibility_status == "maybe_citizenship_warning"
    assert result.eligibility_status != "eligible"


def test_canada_remote_open_to_us_based_candidates_can_remain_eligible() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": (
                "Fall 2026 remote role. Open to U.S.-based candidates and remote "
                "within the United States."
            ),
            "company": "Acme Canada",
            "location": "Remote",
            "url": "https://ca.linkedin.com/jobs/view/data-analyst-intern-at-acme-123",
        }
    )

    assert result.eligibility_status == "eligible"
    assert result.citizenship_clearance_warning is False


def test_us_remote_job_remains_acceptable() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Remote Data Analyst Intern",
            "description": "Fall 2026 remote role within the United States using SQL.",
            "company": "Acme",
            "location": "Remote, United States",
            "url": "https://example.com/jobs/remote-data-analyst-intern",
        }
    )

    assert result.eligibility_status == "eligible"
    assert result.citizenship_clearance_warning is False


def test_dfw_texas_job_remains_eligible() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 internship using SQL dashboards.",
            "company": "Acme",
            "location": "Richardson, TX",
        }
    )

    assert result.eligibility_status == "eligible"


def test_non_remote_out_of_state_role_is_deprioritized_with_location_policy() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 on-site internship using SQL dashboards.",
            "company": "Acme",
            "location": "New York, NY",
        },
        profile_location_policy=LOCATION_POLICY,
    )

    assert result.eligibility_status == "maybe"
    assert "Location mismatch" in result.eligibility_reason


def test_remote_us_role_remains_eligible_with_location_policy() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 remote within the United States using SQL dashboards.",
            "company": "Acme",
            "location": "Remote, United States",
        },
        profile_location_policy=LOCATION_POLICY,
    )

    assert result.eligibility_status == "eligible"


def test_dfw_hybrid_role_keeps_clean_eligibility_with_location_policy() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 hybrid internship using SQL dashboards.",
            "company": "Acme",
            "location": "Plano, TX",
        },
        profile_location_policy=LOCATION_POLICY,
    )

    assert result.eligibility_status == "eligible"


def test_unknown_location_snippet_gets_lower_confidence_with_location_policy() -> None:
    result = evaluate_job_eligibility(
        {
            "title": "Data Analyst Intern",
            "description": "Fall 2026 internship.",
            "company": "LinkedIn",
            "location": None,
            "url": "https://www.linkedin.com/jobs/view/123",
        },
        profile_location_policy=LOCATION_POLICY,
    )

    assert result.eligibility_status == "maybe"
    assert "Location confidence reduced" in result.eligibility_reason


@pytest.fixture()
def session(tmp_path: Path) -> Iterator[Session]:
    engine = make_engine(tmp_path / "jobs.db")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db_session:
        yield db_session

    engine.dispose()


def test_update_job_eligibility_updates_columns(session: Session) -> None:
    job = normalize_job(
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas, TX",
            "url": "https://example.com/jobs/123",
            "source": "manual",
            "description": "Fall 2026 internship. U.S. citizenship required.",
        }
    )
    job_id, _ = insert_job_if_new(job, session)
    result = evaluate_job_eligibility(job)

    update_job_eligibility(job_id, result, session)
    session.commit()

    stored_job = session.get(Job, job_id)

    assert stored_job is not None
    assert stored_job.eligibility_status == "maybe_citizenship_warning"
    assert stored_job.eligibility_reason is not None
    assert stored_job.citizenship_clearance_warning == 1
    assert stored_job.citizenship_clearance_reason is not None
    assert stored_job.low_quality_warning == 0
