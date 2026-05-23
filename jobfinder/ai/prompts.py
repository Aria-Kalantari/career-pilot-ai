from __future__ import annotations

import json
from typing import Any


def build_ranking_prompt(profile: dict[str, Any], job: object | dict[str, Any]) -> str:
    job_data = _job_to_dict(job)
    profile_json = json.dumps(profile, indent=2, ensure_ascii=False, default=str)
    job_json = json.dumps(job_data, indent=2, ensure_ascii=False, default=str)

    return f"""Rank this internship or co-op for the provided candidate profile.

Use only the profile and job data provided. Do not invent experience, work authorization,
certifications, employment history, location facts, projects, skills, or availability.

Prefer Fall 2026 / September-December internships and co-ops. Prefer roles aligned with
the profile's target roles, skills, projects, and profile text. Penalize senior roles,
full-time-only roles, unrelated roles, and hard requirement mismatches. Be honest about
missing requirements.

If work authorization or availability fields are blank, do not mention or infer them.
If the profile has work_authorization and the job description mentions sponsorship,
visa restrictions, citizenship, or work authorization, consider that fact carefully.
Permanent residency is not U.S. citizenship. Do not treat permanent residency as
satisfying U.S. citizenship, security-clearance, ITAR, or export-control requirements.

If the job is hybrid/on-site in the DFW area and the profile has DFW location preferences
or reliable transportation, mark location_advantage true and explain why. If this fact is
not present in the profile data, do not infer it.

If the job involves AI evaluation, coding benchmarks, reasoning, logic validation,
algorithms, matrix operations, numerical methods, optimization, model evaluation, or
model-output quality, compare it to the profile's deep technical context if present.

Return only structured output according to the RankingResult schema.

Candidate profile:
{profile_json}

Job:
{job_json}
"""


def _job_to_dict(job: object | dict[str, Any]) -> dict[str, Any]:
    if isinstance(job, dict):
        return job

    fields = [
        "id",
        "title",
        "company",
        "location",
        "url",
        "canonical_url",
        "description",
        "date_posted",
        "date_found",
        "eligibility_status",
        "eligibility_reason",
        "degree_filter_status",
        "degree_filter_reason",
        "citizenship_clearance_warning",
        "citizenship_clearance_reason",
        "low_quality_warning",
        "low_quality_reason",
    ]
    return {field: getattr(job, field, None) for field in fields}
