from __future__ import annotations

from types import SimpleNamespace

import pytest

from jobfinder.ai.ranker import RankingError, description_hash_for_job, rank_job_for_profile
from jobfinder.ai.schemas import RankingResult


def test_ranker_parses_mocked_structured_output() -> None:
    job = _job()
    client = _fake_client(_ranking_result())

    ranking = rank_job_for_profile(job, {"profile_id": "data_analyst"}, client, "test-model")

    assert ranking["fit_score"] == 8.5
    assert ranking["apply_recommendation"] == "apply"
    assert ranking["priority"] == "high"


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


def _fake_client(parsed: object):
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, content=None))]
    )
    parse = lambda **_kwargs: completion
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


def _job(description: str = "Fall 2026 SQL analytics internship."):
    return SimpleNamespace(
        id=1,
        title="Data Analyst Intern",
        company="Acme Analytics",
        location="Dallas, TX",
        url="https://example.com/jobs/1",
        canonical_url="https://example.com/jobs/1",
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
