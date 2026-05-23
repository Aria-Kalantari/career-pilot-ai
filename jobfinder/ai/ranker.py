from __future__ import annotations

import json
import hashlib
from typing import Any

from pydantic import ValidationError

from jobfinder.ai.prompts import build_ranking_prompt
from jobfinder.ai.schemas import RankingResult
from jobfinder.db import Job


class RankingError(RuntimeError):
    pass


def rank_job_for_profile(
    job: Job,
    profile: dict[str, Any],
    client: Any,
    model: str,
) -> dict[str, Any]:
    prompt = build_ranking_prompt(profile, job)

    try:
        completion = client.beta.chat.completions.parse(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You rank internship fit and return only structured data.",
                },
                {"role": "user", "content": prompt},
            ],
            response_format=RankingResult,
        )
    except Exception as error:
        raise RankingError(f"OpenAI ranking request failed: {error}") from error

    try:
        return _extract_ranking_dict(completion)
    except (AttributeError, TypeError, ValueError, ValidationError) as error:
        raise RankingError(f"OpenAI ranking response could not be parsed: {error}") from error


def description_hash_for_job(job: Job) -> str:
    payload = {
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "description": job.description,
        "canonical_url": job.canonical_url,
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _extract_ranking_dict(completion: Any) -> dict[str, Any]:
    message = completion.choices[0].message
    parsed = getattr(message, "parsed", None)

    if isinstance(parsed, RankingResult):
        return parsed.model_dump()

    if isinstance(parsed, dict):
        return RankingResult.model_validate(parsed).model_dump()

    content = getattr(message, "content", None)
    if isinstance(content, str) and content.strip():
        return RankingResult.model_validate_json(content).model_dump()

    raise ValueError("No parsed structured output was present.")
