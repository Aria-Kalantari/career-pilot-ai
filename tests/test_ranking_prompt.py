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


def test_ranking_prompt_handles_green_card_remote_and_august_availability() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "resume_data": {
                "work_authorization": (
                    "Permanent Resident (Green Card) - No U.S. sponsorship required"
                ),
                "availability_date": (
                    "Available to start hybrid or on-site work on or after August 20, 2026."
                ),
                "remote_availability": {
                    "remote_before_august_20_2026_ok": True,
                    "hybrid_onsite_start_date_from": "2026-08-20",
                },
            },
        },
        {
            "title": "Remote Data Analyst Intern",
            "description": "Remote role with immediate start. No sponsorship available.",
        },
    )

    assert "Green Card" in prompt
    assert "no U.S. sponsorship" in prompt
    assert "Remote jobs are acceptable even if they start before August 20, 2026" in prompt
    assert "Hybrid/on-site jobs are preferred when they start on or after August 20, 2026" in prompt
    assert "U.S.-only remote rules" in prompt


def test_ranking_prompt_includes_score_consistency_and_generic_page_guardrails() -> None:
    prompt = build_ranking_prompt(
        {"profile_id": "data_analyst", "candidate_profile": "SQL analyst profile."},
        {
            "title": "LinkedIn Data Intern Jobs",
            "url": "https://www.linkedin.com/jobs/data-intern-jobs",
            "description": "Generic search-result page.",
        },
    )

    assert 'If apply_recommendation is "skip", fit_score must be 1-3' in prompt
    assert 'If apply_recommendation is "maybe", fit_score should usually be 4-7' in prompt
    assert 'If apply_recommendation is "apply", fit_score should usually be 8-10' in prompt
    assert "generic search-result pages" in prompt
    assert "information-session pages" in prompt
    assert "event pages" in prompt
    assert "Generic LinkedIn search/results pages should normally be skip" in prompt
