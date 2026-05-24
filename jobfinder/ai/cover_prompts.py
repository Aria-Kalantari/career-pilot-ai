from __future__ import annotations

import json
from typing import Any


def build_cover_letter_prompt(
    profile: dict[str, Any],
    job: object | dict[str, Any],
    ranking: object | dict[str, Any],
) -> str:
    profile_json = json.dumps(profile, indent=2, ensure_ascii=False, default=str)
    job_json = json.dumps(_object_to_dict(job, _JOB_FIELDS), indent=2, ensure_ascii=False)
    ranking_json = json.dumps(
        _object_to_dict(ranking, _RANKING_FIELDS),
        indent=2,
        ensure_ascii=False,
        default=str,
    )

    return f"""Generate structured content for a concise, professional internship/job cover letter.

Use only the profile, job, and ranking data provided. Do not invent experience,
employment history, certifications, contact details, graduation dates, GPA, phone number,
address, citizenship, or location facts. Do not claim U.S. citizenship.

It is okay to mention "I am a U.S. Permanent Resident and do not require U.S. visa sponsorship" only if the profile contains that work_authorization field. Permanent Resident / Green Card is not U.S. citizenship. If the job requires U.S. citizenship,
security clearance, Secret clearance, Top Secret clearance, ITAR, or export-control-only
eligibility and the profile only says Green Card, do not write a confident cover letter;
add a caution.

Do not generate a confident cover letter for non-U.S. roles if the profile only shows
U.S. work authorization. If the job appears Canada-based or non-U.S. and does not
explicitly allow U.S.-based remote work, add a caution. Do not imply the candidate has Canadian work authorization or can legally work in Canada. If location/work-authorization
mismatch warnings are present, keep the letter cautious.

Mention availability only as hybrid/on-site on or after August 20, 2026 and remote roles
before or after that date if the profile contains that availability data.
Use this concise wording only if profile data supports it: "I am a U.S. Permanent Resident and do not require visa sponsorship; I am available for hybrid or on-site work on or after August 20, 2026 and open to remote roles earlier." Do not repeat this
sentence in multiple paragraphs.

Tailor the letter to the job title and company. Use the ranking's cover_letter_angle when
available. Emphasize matched skills and concrete project outcomes. Do not over-emphasize
missing requirements. If apply_recommendation is "skip", do not generate a cover letter;
the caller should refuse. If apply_recommendation is "maybe", write cautiously and
professionally.

Keep the tone recruiter-friendly, direct, and not overly dramatic. Avoid fake enthusiasm
and generic fluff. Do not use markdown. Do not output LaTeX. Return only structured
output according to the CoverLetterResult schema.

Do not include salutation/greeting text in any structured field. The LaTeX template
will add the greeting as "Dear Hiring Team,". The opening field should begin
directly with the first sentence, such as: "I am interested in the Business
Intelligence Intern - Fall 2026 role at PrizePicks." Do not begin any field with
"Dear Hiring Team,", "Dear Recruiter,", "To Whom It May Concern,", "Hello,", or "Hi,".

Strict length and style constraints:
- Opening should be 1 sentence only.
- Each body paragraph should be no more than 2 to 3 sentences.
- Closing should be 1 to 2 sentences.
- The total letter after the greeting should ideally be 5 to 7 sentences.
- Avoid repeating the same availability/work authorization sentence in multiple paragraphs.
- Do not mention every project; choose only the strongest 1 to 2 projects for this job.
- Avoid long sentences with many commas.
- Use no generic filler.
- Do not use these cliché phrases: "In today's fast-paced digital landscape",
  "I am writing to apply", "I am thrilled to apply", "I am uniquely positioned",
  "ever-evolving", "passion for leveraging data".
- Keep the prose direct and focused on concrete project outcomes, skills, and role fit.
- The final letter should be short enough to fit on one page after LaTeX rendering.

Preferred structure:
- 4 to 5 short paragraphs total.
- Clear opening naming the role and company.
- Preferred opening style: "I am interested in the <Role> role at <Company> because it
  aligns with my SQL/Python analytics background and Fall 2026 internship search."
- One paragraph connecting strongest project/skills to the role.
- One paragraph connecting technical or domain strengths.
- Closing paragraph with availability/work authorization if appropriate.

Candidate profile:
{profile_json}

Job:
{job_json}

Ranking:
{ranking_json}
"""


_JOB_FIELDS = [
    "id",
    "title",
    "company",
    "location",
    "url",
    "canonical_url",
    "description",
    "eligibility_status",
    "eligibility_reason",
    "citizenship_clearance_warning",
    "citizenship_clearance_reason",
    "low_quality_warning",
    "low_quality_reason",
]

_RANKING_FIELDS = [
    "profile_id",
    "base_fit_score",
    "final_fit_score",
    "apply_recommendation",
    "priority",
    "fit_reason",
    "matched_skills_json",
    "missing_requirements_json",
    "resume_keywords_to_emphasize_json",
    "cover_letter_angle",
    "location_advantage",
    "location_reason",
    "deep_technical_match",
    "deep_technical_match_reason",
    "degree_warning",
    "warnings_json",
]


def _object_to_dict(value: object | dict[str, Any], fields: list[str]) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {field: getattr(value, field, None) for field in fields}
