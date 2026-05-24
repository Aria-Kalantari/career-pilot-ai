from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from jobfinder.ai.schemas import CoverLetterResult, RankingResult


def test_ranking_schema_has_required_fields_and_forbids_extra() -> None:
    schema = RankingResult.model_json_schema()

    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "fit_score",
        "apply_recommendation",
        "priority",
        "fit_reason",
        "matched_skills",
        "missing_requirements",
        "resume_keywords_to_emphasize",
        "cover_letter_angle",
        "location_advantage",
        "location_reason",
        "deep_technical_match",
        "deep_technical_match_reason",
        "degree_warning",
        "warnings",
    }

    with pytest.raises(ValidationError):
        RankingResult(**_valid_payload(), unexpected="nope")


def test_ranking_schema_uses_literal_enums_and_validates_score_range() -> None:
    assert set(get_args(RankingResult.model_fields["apply_recommendation"].annotation)) == {
        "apply",
        "maybe",
        "skip",
    }
    assert set(get_args(RankingResult.model_fields["priority"].annotation)) == {
        "high",
        "medium",
        "low",
    }

    with pytest.raises(ValidationError):
        RankingResult(**{**_valid_payload(), "fit_score": 11})


def test_cover_letter_schema_has_required_fields_and_forbids_extra() -> None:
    schema = CoverLetterResult.model_json_schema()

    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "opening",
        "body_paragraph_1",
        "body_paragraph_2",
        "body_paragraph_3",
        "closing",
        "key_skills_to_highlight",
        "cautions",
    }

    with pytest.raises(ValidationError):
        CoverLetterResult(
            opening="Opening.",
            body_paragraph_1="One.",
            body_paragraph_2="Two.",
            body_paragraph_3="Three.",
            closing="Closing.",
            key_skills_to_highlight=["SQL"],
            cautions=[],
            unexpected="nope",
        )


def _valid_payload() -> dict:
    return {
        "fit_score": 8.0,
        "apply_recommendation": "apply",
        "priority": "high",
        "fit_reason": "Strong role fit.",
        "matched_skills": ["SQL"],
        "missing_requirements": [],
        "resume_keywords_to_emphasize": ["analytics"],
        "cover_letter_angle": "Connect analytics projects to the role.",
        "location_advantage": False,
        "location_reason": "",
        "deep_technical_match": False,
        "deep_technical_match_reason": "",
        "degree_warning": "",
        "warnings": [],
    }
