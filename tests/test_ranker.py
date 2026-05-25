from __future__ import annotations

from types import SimpleNamespace

import pytest

from jobfinder.ai.ranker import (
    RankingError,
    description_hash_for_job,
    normalize_ranking_consistency,
    rank_job_for_profile,
)
from jobfinder.ai.schemas import RankingResult


def test_ranker_parses_mocked_structured_output() -> None:
    job = _job()
    client = _fake_client(_ranking_result())

    ranking = rank_job_for_profile(job, {"profile_id": "data_analyst"}, client, "test-model")

    assert ranking["fit_score"] == 8.5
    assert ranking["apply_recommendation"] == "apply"
    assert ranking["priority"] == "high"


def test_ranker_omits_reasoning_effort_for_default_non_reasoning_model() -> None:
    job = _job()
    captured: dict = {}
    client = _capturing_fake_client(_ranking_result(), captured)

    rank_job_for_profile(
        job,
        {"profile_id": "data_analyst"},
        client,
        "gpt-4o-mini",
        reasoning_effort="medium",
    )

    assert "reasoning_effort" not in captured


def test_ranker_sends_reasoning_effort_for_reasoning_model() -> None:
    job = _job()
    captured: dict = {}
    client = _capturing_fake_client(_ranking_result(), captured)

    rank_job_for_profile(
        job,
        {"profile_id": "data_analyst"},
        client,
        "o3-mini",
        reasoning_effort="high",
    )

    assert captured["reasoning_effort"] == "high"


def test_ranker_reasoning_effort_rejection_is_helpful() -> None:
    job = _job()
    client = _rejecting_reasoning_client()

    with pytest.raises(RankingError, match="OpenAI rejected OPENAI_REASONING_EFFORT"):
        rank_job_for_profile(
            job,
            {"profile_id": "data_analyst"},
            client,
            "o3-mini",
            reasoning_effort="medium",
        )


def test_ranker_raises_clean_error_on_bad_output() -> None:
    job = _job()
    client = _fake_client({"fit_score": 99})

    with pytest.raises(RankingError, match="could not be parsed"):
        rank_job_for_profile(job, {"profile_id": "data_analyst"}, client, "test-model")


def test_description_hash_for_job_is_stable_and_uses_job_fields() -> None:
    first = description_hash_for_job(_job())
    second = description_hash_for_job(_job())
    changed = description_hash_for_job(_job(description="Different description"))

    assert first == second
    assert first != changed


def test_skip_recommendation_with_high_score_is_normalized() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 10.0,
            "apply_recommendation": "skip",
            "priority": "high",
            "warnings": [],
        }
    )

    assert ranking["base_fit_score"] == 10.0
    assert ranking["final_fit_score"] <= 3.0
    assert ranking["priority"] == "low"
    assert "Score normalized for consistency with recommendation." in ranking["warnings"]


def test_maybe_recommendation_with_high_score_is_normalized() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 9.0,
            "apply_recommendation": "maybe",
            "priority": "high",
            "warnings": [],
        }
    )

    assert ranking["base_fit_score"] == 9.0
    assert ranking["final_fit_score"] <= 7.0
    assert ranking["priority"] == "medium"
    assert "Score normalized for consistency with recommendation." in ranking["warnings"]


def test_apply_recommendation_remains_unchanged_when_consistent() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 8.5,
            "apply_recommendation": "apply",
            "priority": "high",
            "warnings": [],
        }
    )

    assert ranking["base_fit_score"] == 8.5
    assert ranking["final_fit_score"] == 8.5
    assert ranking["priority"] == "high"
    assert ranking["warnings"] == []


def test_canada_job_apply_high_is_downgraded_for_work_authorization_mismatch() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 9.0,
            "apply_recommendation": "apply",
            "priority": "high",
            "warnings": [],
        },
        job=_job(
            title="Data Engineering Intern in Canada",
            location="Canada",
            url="https://ca.linkedin.com/jobs/view/data-engineering-intern-at-super-com-4413079131",
            description="Canada-based internship.",
        ),
    )

    assert ranking["base_fit_score"] == 9.0
    assert ranking["final_fit_score"] <= 6.0
    assert ranking["apply_recommendation"] == "maybe"
    assert ranking["priority"] == "low"
    assert any("Canadian work authorization" in warning for warning in ranking["warnings"])


def test_canada_job_maybe_low_remains_maybe_low() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 6.0,
            "apply_recommendation": "maybe",
            "priority": "low",
            "warnings": [
                "Canada-based role; candidate has U.S. work authorization, not Canadian work authorization."
            ],
        }
    )

    assert ranking["final_fit_score"] == 6.0
    assert ranking["apply_recommendation"] == "maybe"
    assert ranking["priority"] == "low"


def test_non_remote_out_of_state_role_is_not_clean_high_priority() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 9.0,
            "apply_recommendation": "apply",
            "priority": "high",
            "warnings": [],
        },
        job=_job(
            location="New York, NY",
            description="On-site Fall 2026 internship using SQL.",
        ),
        profile_location_policy=_location_policy(),
    )

    assert ranking["apply_recommendation"] == "maybe"
    assert ranking["priority"] == "low"
    assert ranking["final_fit_score"] <= 5.0
    assert any("Location mismatch" in warning for warning in ranking["warnings"])


def test_remote_us_role_remains_clean_high_priority() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 9.0,
            "apply_recommendation": "apply",
            "priority": "high",
            "warnings": [],
        },
        job=_job(
            location="Remote, United States",
            description="Fall 2026 remote within the United States.",
        ),
        profile_location_policy=_location_policy(),
    )

    assert ranking["apply_recommendation"] == "apply"
    assert ranking["priority"] == "high"
    assert ranking["final_fit_score"] == 9.0


def test_dfw_hybrid_role_gets_location_advantage() -> None:
    ranking = normalize_ranking_consistency(
        {
            "fit_score": 8.0,
            "apply_recommendation": "apply",
            "priority": "high",
            "location_advantage": False,
            "location_reason": "",
            "warnings": [],
        },
        job=_job(
            location="Plano, TX",
            description="Hybrid Fall 2026 internship.",
        ),
        profile_location_policy=_location_policy(),
    )

    assert ranking["location_advantage"] is True
    assert "DFW local target area" in ranking["location_reason"]
    assert ranking["final_fit_score"] == 8.0


def test_normalization_handles_missing_or_none_warnings() -> None:
    missing_warnings = normalize_ranking_consistency(
        {
            "fit_score": 10.0,
            "apply_recommendation": "skip",
            "priority": "medium",
        }
    )
    none_warnings = normalize_ranking_consistency(
        {
            "fit_score": 9.0,
            "apply_recommendation": "maybe",
            "priority": "high",
            "warnings": None,
        }
    )

    assert missing_warnings["warnings"] == [
        "Score normalized for consistency with recommendation."
    ]
    assert none_warnings["warnings"] == ["Score normalized for consistency with recommendation."]


def _fake_client(parsed: object):
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, content=None))]
    )
    parse = lambda **_kwargs: completion
    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )


def _capturing_fake_client(parsed: object, captured: dict):
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, content=None))]
    )

    def parse(**kwargs):
        captured.update(kwargs)
        return completion

    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )


def _rejecting_reasoning_client():
    def parse(**_kwargs):
        raise TypeError("unexpected keyword argument 'reasoning_effort'")

    return SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    )


def _ranking_result() -> RankingResult:
    return RankingResult(
        fit_score=8.5,
        apply_recommendation="apply",
        priority="high",
        fit_reason="Strong SQL analytics fit.",
        matched_skills=["SQL", "Python"],
        missing_requirements=[],
        resume_keywords_to_emphasize=["analytics"],
        cover_letter_angle="Emphasize dashboard analytics.",
        location_advantage=True,
        location_reason="DFW hybrid role.",
        deep_technical_match=False,
        deep_technical_match_reason="",
        degree_warning="",
        warnings=[],
    )


def _job(
    description: str = "Fall 2026 SQL analytics internship.",
    title: str = "Data Analyst Intern",
    location: str = "Dallas, TX",
    url: str = "https://example.com/jobs/1",
):
    return SimpleNamespace(
        id=1,
        title=title,
        company="Acme Analytics",
        location=location,
        url=url,
        canonical_url=url,
        description=description,
        date_posted=None,
        date_found="2026-05-23T00:00:00+00:00",
        eligibility_status="eligible",
        eligibility_reason="Strong role and timing.",
        degree_filter_status=None,
        degree_filter_reason=None,
        citizenship_clearance_warning=0,
        citizenship_clearance_reason=None,
        low_quality_warning=0,
        low_quality_reason=None,
    )


def _location_policy() -> dict:
    return {
        "country": "US",
        "remote_ok": True,
        "remote_scope": "US",
        "hybrid_onsite_allowed_only_in": ["Dallas", "Plano", "Frisco", "Richardson"],
        "reject_non_remote_outside_local_area": True,
        "reject_non_us_unless_us_remote": True,
    }
