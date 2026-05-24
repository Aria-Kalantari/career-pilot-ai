from __future__ import annotations

from types import SimpleNamespace

import pytest

from jobfinder.ai.cover_letter_generator import (
    CoverLetterError,
    generate_cover_letter_for_match,
)
from jobfinder.ai.schemas import CoverLetterResult


def test_cover_letter_generator_parses_mocked_structured_output() -> None:
    client = _fake_client(_cover_result())

    cover = generate_cover_letter_for_match(
        _job(),
        {"profile_id": "data_analyst"},
        _ranking(),
        client,
        "test-model",
    )

    assert cover["opening"] == "I am applying for the Data Analyst Intern role."
    assert cover["key_skills_to_highlight"] == ["SQL", "Python"]


def test_cover_letter_generator_sends_reasoning_effort_for_reasoning_model() -> None:
    captured: dict = {}
    client = _capturing_fake_client(_cover_result(), captured)

    generate_cover_letter_for_match(
        _job(),
        {"profile_id": "data_analyst"},
        _ranking(),
        client,
        "o3-mini",
        reasoning_effort="low",
    )

    assert captured["reasoning_effort"] == "low"


def test_cover_letter_generator_refuses_skip_recommendations() -> None:
    client = _fake_client(_cover_result())

    with pytest.raises(CoverLetterError, match="skip recommendations"):
        generate_cover_letter_for_match(
            _job(),
            {"profile_id": "data_analyst"},
            _ranking(recommendation="skip"),
            client,
            "test-model",
        )


def test_cover_letter_generator_raises_clean_error_on_bad_output() -> None:
    client = _fake_client({"opening": "Only one field"})

    with pytest.raises(CoverLetterError, match="could not be parsed"):
        generate_cover_letter_for_match(
            _job(),
            {"profile_id": "data_analyst"},
            _ranking(),
            client,
            "test-model",
        )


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


def _cover_result() -> CoverLetterResult:
    return CoverLetterResult(
        opening="I am applying for the Data Analyst Intern role.",
        body_paragraph_1="I have used SQL and Python in analytics projects.",
        body_paragraph_2="My projects connect to dashboarding and data quality.",
        body_paragraph_3="I can support a concise internship scope.",
        closing="Thank you for your consideration.",
        key_skills_to_highlight=["SQL", "Python"],
        cautions=[],
    )


def _job():
    return SimpleNamespace(id=1, title="Data Analyst Intern", company="Acme")


def _ranking(recommendation: str = "apply"):
    return SimpleNamespace(
        id=1,
        apply_recommendation=recommendation,
        matched_skills_json='["SQL", "Python"]',
        missing_requirements_json="[]",
        cover_letter_angle="Emphasize analytics.",
    )
