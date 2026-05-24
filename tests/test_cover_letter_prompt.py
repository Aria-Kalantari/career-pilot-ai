from __future__ import annotations

from jobfinder.ai.cover_prompts import build_cover_letter_prompt


def test_cover_letter_prompt_includes_fact_guardrails_and_green_card_warning() -> None:
    prompt = build_cover_letter_prompt(
        {
            "profile_id": "data_analyst",
            "resume_data": {
                "work_authorization": (
                    "Permanent Resident (Green Card) - No U.S. sponsorship required"
                )
            },
        },
        {"title": "AI Evaluation Intern", "description": "Security clearance required."},
        {"apply_recommendation": "maybe", "warnings_json": '["clearance warning"]'},
    )

    assert "Do not invent experience" in prompt
    assert "Permanent Resident / Green Card is not U.S. citizenship" in prompt
    assert "do not require U.S. visa sponsorship" in prompt
    assert "add a caution" in prompt


def test_cover_letter_prompt_uses_matched_skills_and_angle() -> None:
    prompt = build_cover_letter_prompt(
        {"profile_id": "data_analyst"},
        {"title": "Data Analyst Intern", "company": "Acme"},
        {
            "apply_recommendation": "apply",
            "matched_skills_json": '["SQL", "Python"]',
            "cover_letter_angle": "Emphasize dashboard analytics.",
        },
    )

    assert "SQL" in prompt
    assert "Python" in prompt
    assert "Emphasize dashboard analytics" in prompt
    assert "If apply_recommendation is \"skip\", do not generate a cover letter" in prompt


def test_cover_letter_prompt_includes_length_and_cliche_constraints() -> None:
    prompt = build_cover_letter_prompt({}, {}, {})

    assert "Opening should be 1 sentence only" in prompt
    assert "Each body paragraph should be no more than 2 to 3 sentences" in prompt
    assert "Closing should be 1 to 2 sentences" in prompt
    assert "5 to 7 sentences" in prompt
    assert "choose only the strongest 1 to 2 projects" in prompt
    assert "Avoid long sentences with many commas" in prompt
    assert "Avoid repeating the same availability/work authorization sentence" in prompt
    assert "I am a U.S. Permanent Resident and do not require visa sponsorship" in prompt
    assert "In today's fast-paced digital landscape" in prompt
    assert "I am writing to apply" in prompt
    assert "I am thrilled to apply" in prompt
    assert "I am uniquely positioned" in prompt
    assert "ever-evolving" in prompt
    assert "passion for leveraging data" in prompt
    assert "Do not output LaTeX" in prompt


def test_cover_letter_prompt_forbids_salutations_in_structured_fields() -> None:
    prompt = build_cover_letter_prompt({}, {}, {})

    assert "Do not include salutation/greeting text in any structured field" in prompt
    assert "The LaTeX template" in prompt
    assert "will add the greeting" in prompt
    assert 'will add the greeting as "Dear Hiring Team,"' in prompt
    assert "Dear Hiring Team" in prompt
    assert "Dear Recruiter" in prompt
    assert "To Whom It May Concern" in prompt
    assert "Hello" in prompt
    assert "Hi" in prompt


def test_cover_letter_prompt_warns_about_non_us_roles() -> None:
    prompt = build_cover_letter_prompt({}, {}, {})

    assert "Do not generate a confident cover letter for non-U.S. roles" in prompt
    assert "Canada-based or non-U.S." in prompt
    assert "U.S.-based remote work" in prompt
    assert "Do not imply the candidate has Canadian work authorization" in prompt
    assert "can legally work in Canada" in prompt
