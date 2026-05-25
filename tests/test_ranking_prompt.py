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


def test_ranking_prompt_warns_about_canada_and_non_us_authorization() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "resume_data": {
                "work_authorization": (
                    "Permanent Resident (Green Card) - No U.S. sponsorship required"
                )
            },
        },
        {
            "title": "Data Engineering Intern in Canada",
            "company": "Super.com",
            "location": "Canada",
            "url": "https://ca.linkedin.com/jobs/view/data-engineering-intern-at-super-com-4413079131",
            "description": "Canada-based internship.",
        },
    )

    assert "Green Card means U.S. work authorization" in prompt
    assert "does not imply Canadian work authorization" in prompt
    assert "Canada-based or other non-U.S. roles" in prompt
    assert "location/work-authorization warning" in prompt
    assert "Do not recommend non-U.S. roles as high priority" in prompt
    assert "U.S.-based remote work" in prompt


def test_ranking_prompt_treats_data_engineering_as_partial_overlap_for_data_analyst() -> None:
    prompt = build_ranking_prompt(
        {"profile_id": "data_analyst"},
        {
            "title": "Data Engineering Intern",
            "description": "Build data pipelines.",
        },
    )

    assert "Data Engineering Intern" in prompt
    assert "partial overlap" in prompt
    assert "not a direct Data Analyst/BI match" in prompt


def test_ranking_prompt_warns_unknown_non_dfw_locations_need_remote_compatibility() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "resume_data": {
                "location_preferences": {
                    "primary_metro": "Dallas-Fort Worth",
                    "remote_ok": True,
                }
            },
        },
        {
            "title": "Temporary Analyst",
            "company": "Northeastern University",
            "location": "Boston, MA",
            "description": "Temporary analyst role. Work arrangement not listed.",
        },
    )

    assert "outside DFW/Texas" in prompt
    assert "does not clearly say remote" in prompt
    assert "do not treat it as a strong location match" in prompt
    assert "clear remote compatibility" in prompt


def test_ranking_prompt_includes_phase_5b_location_rules_and_classifier_context() -> None:
    prompt = build_ranking_prompt(
        {
            "profile_id": "data_analyst",
            "search_queries": {
                "search_intent": {
                    "location_policy": {
                        "country": "US",
                        "remote_ok": True,
                        "remote_scope": "US",
                        "hybrid_onsite_allowed_only_in": ["Dallas", "Plano"],
                    }
                }
            },
        },
        {
            "title": "Data Analyst Intern",
            "location": "New York, NY",
            "description": "On-site Fall 2026 internship.",
        },
    )

    assert "Remote jobs are acceptable when they are U.S.-remote" in prompt
    assert "Hybrid/on-site jobs should be strong only if they are in the DFW" in prompt
    assert "Non-remote jobs in New York" in prompt
    assert "Unknown location or unknown work arrangement should reduce confidence" in prompt
    assert "LinkedIn search snippets as lower confidence" in prompt
    assert '"location_fit"' in prompt
    assert '"location_scope": "us_out_of_area"' in prompt
