from __future__ import annotations

from jobfinder.ai.prompts import build_ranking_prompt


def test_ranking_prompt_includes_profile_and_job_fields() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "candidate_profile": "SQL and dashboard analytics profile.",
            "resume_data": {"skills": ["SQL", "Python"]},
        },
        {
            "title": "Data Analyst Intern",
            "company": "Acme Analytics",
            "description": "Fall 2026 internship using SQL.",
        },
    )

    assert "data_analyst" in prompt
    assert "Data Analyst Intern" in prompt
    assert "Acme Analytics" in prompt
    assert "SQL" in prompt


def test_ranking_prompt_warns_not_to_invent_authorization_or_citizenship() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "resume_data": {
                "work_authorization": {
                    "status": "Permanent Resident",
                    "is_us_citizen": False,
                }
            },
        },
        {"title": "AI Evaluation Intern", "description": "Security clearance required."},
    )

    assert "Do not invent" in prompt
    assert "work authorization" in prompt
    assert "Permanent residency is not U.S. citizenship" in prompt
    assert "security-clearance" in prompt
