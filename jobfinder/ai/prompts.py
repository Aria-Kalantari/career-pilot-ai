from __future__ import annotations

import json
from typing import Any

from jobfinder.location import classify_job_location_fit


def build_ranking_prompt(profile: dict[str, Any], job: object | dict[str, Any]) -> str:
    job_data = _job_to_dict(job)
    location_policy = _profile_location_policy(profile)
    job_data["location_fit"] = classify_job_location_fit(
        title=job_data.get("title"),
        location=job_data.get("location"),
        description=job_data.get("description"),
        url=job_data.get("url"),
        profile_location_policy=location_policy,
    )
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
The profile's Green Card / Permanent Resident status means no U.S. sponsorship is
required and should be treated as compatible with jobs requiring authorization to work
in the U.S. or stating that no sponsorship is available. Still warn about jobs requiring
U.S. citizenship, active security clearance, Secret clearance, Top Secret clearance,
strict clearance eligibility, ITAR, or export-control-only eligibility.
The candidate is U.S.-based and DFW/Texas-oriented unless the profile says otherwise.
Green Card means U.S. work authorization and no U.S. sponsorship required; it does not imply Canadian work authorization or legal ability to work in Canada. Canada-based or other non-U.S. roles should receive a location/work-authorization warning. Do not recommend non-U.S. roles as high priority unless the posting explicitly allows U.S.-based remote work. If a posting is Canada-based and not explicitly remote/open to
U.S.-based applicants, the recommendation should usually be "maybe" with low priority
or "skip", depending on role strength and ambiguity.

Location targeting rules:
- Remote jobs are acceptable when they are U.S.-remote or clearly open to U.S.-based candidates.
- Hybrid/on-site jobs should be strong only if they are in the DFW/local Texas target area.
- Non-remote jobs in New York, Atlanta, Jacksonville, California, or other non-local U.S. locations should not be high priority unless remote/relocation compatibility is explicit.
- Non-U.S. roles should be warning/skip unless they clearly allow U.S.-based remote work.
- Unknown location or unknown work arrangement should reduce confidence.
- Do not recommend outside-DFW on-site/hybrid roles as apply/high unless remote or relocation compatibility is explicit.
- Treat LinkedIn search snippets as lower confidence than full public ATS or company postings.

Remote jobs are acceptable and should not be penalized. Remote jobs are acceptable even if they start before August 20, 2026.
Do not penalize remote jobs solely because they
start before August 20, 2026. If a remote job mentions international remote restrictions,
U.S.-only remote rules, employer location rules, payroll restrictions, or legal work
location requirements, include that in warnings.

Hybrid/on-site jobs are preferred when they start on or after August 20, 2026. If a
hybrid/on-site job starts before August 20, 2026, do not automatically skip it, but add
a timing warning. If a job is hybrid/on-site in DFW and starts on or after August 20,
2026, treat location and timing as strong. If a job is remote and strong-fit, treat it
as acceptable regardless of whether the start date is before or after August 20, 2026.

If the job is hybrid/on-site in the DFW area and the profile has DFW location preferences
or reliable transportation, mark location_advantage true and explain why. If this fact is
not present in the profile data, do not infer it.
If a job location is outside DFW/Texas and the posting does not clearly say remote,
U.S.-remote, remote within the United States, or open to U.S.-based applicants, do not treat it as a strong location match. Such jobs can still be maybe, but they should
usually be low or medium priority depending on role strength. For cover-letter
generation, prefer roles with clear remote compatibility, DFW/Texas location, or a
strong enough fit to justify applying despite unclear location.

If the job involves AI evaluation, coding benchmarks, reasoning, logic validation,
algorithms, matrix operations, numerical methods, optimization, model evaluation, or
model-output quality, compare it to the profile's deep technical context if present.

If the profile is data_analyst and the title is Data Engineering Intern, treat it as
partial overlap, not a direct Data Analyst/BI match. Do not treat a Data Engineering Intern role as a direct Data Analyst/BI match unless the
responsibilities clearly align with analytics, reporting, dashboards, SQL analysis, or
business intelligence.

Score consistency rules:
- If apply_recommendation is "skip", fit_score must be 1-3.
- If apply_recommendation is "maybe", fit_score should usually be 4-7.
- If apply_recommendation is "apply", fit_score should usually be 8-10.
- Do not give a high score to unclear postings, generic search-result pages, generic
  listing pages, information-session pages, event pages, or pages without concrete job
  details.
- Generic LinkedIn search/results pages should normally be skip or low-confidence maybe.
- A job must have enough concrete role information to receive a high score.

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


def _profile_location_policy(profile: dict[str, Any]) -> dict[str, Any]:
    search_queries = profile.get("search_queries") or {}
    if not isinstance(search_queries, dict):
        return {}
    search_intent = search_queries.get("search_intent") or {}
    if not isinstance(search_intent, dict):
        return {}
    location_policy = search_intent.get("location_policy")
    return location_policy if isinstance(location_policy, dict) else {}
