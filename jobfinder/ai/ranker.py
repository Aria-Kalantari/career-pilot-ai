from __future__ import annotations

import json
import hashlib
import inspect
from typing import Any

from pydantic import ValidationError

from jobfinder.ai.openai_client import model_supports_reasoning_effort, validate_reasoning_effort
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
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    prompt = build_ranking_prompt(profile, job)
    request_args: dict[str, Any] = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You rank internship fit and return only structured data.",
            },
            {"role": "user", "content": prompt},
        ],
        "response_format": RankingResult,
    }
    sent_reasoning_effort = False
    if _should_send_reasoning_effort(client, model, reasoning_effort):
        request_args["reasoning_effort"] = validate_reasoning_effort(str(reasoning_effort))
        sent_reasoning_effort = True

    try:
        completion = client.beta.chat.completions.parse(**request_args)
    except Exception as error:
        if sent_reasoning_effort and _looks_like_reasoning_effort_rejection(error):
            raise RankingError(
                "OpenAI rejected OPENAI_REASONING_EFFORT="
                f"{reasoning_effort!r} for model {model!r}. Choose a reasoning-capable "
                "ranking model, change OPENAI_REASONING_EFFORT, or leave the effort setting "
                f"for a model that supports it. Original error: {error}"
            ) from error
        raise RankingError(f"OpenAI ranking request failed: {error}") from error

    try:
        return normalize_ranking_consistency(_extract_ranking_dict(completion))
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


def normalize_ranking_consistency(ranking: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(ranking)
    base_score = _optional_float(normalized.get("fit_score"))
    final_score = base_score
    recommendation = str(normalized.get("apply_recommendation") or "").casefold()
    priority = str(normalized.get("priority") or "").casefold()
    changed = False

    if recommendation == "skip":
        if final_score is not None and final_score > 3.0:
            final_score = 3.0
            changed = True
        if priority != "low":
            normalized["priority"] = "low"
            changed = True
    elif recommendation == "maybe":
        if final_score is not None and final_score > 7.0:
            final_score = 7.0
            changed = True
        if priority == "high":
            normalized["priority"] = "medium"
            changed = True

    normalized["base_fit_score"] = base_score
    normalized["final_fit_score"] = final_score
    normalized["warnings"] = _warnings_list(normalized.get("warnings"))
    if changed:
        warning = "Score normalized for consistency with recommendation."
        if warning not in normalized["warnings"]:
            normalized["warnings"].append(warning)

    return normalized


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


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _warnings_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _should_send_reasoning_effort(
    client: Any,
    model: str,
    reasoning_effort: str | None,
) -> bool:
    if not reasoning_effort:
        return False
    if not model_supports_reasoning_effort(model):
        return False

    parse_method = client.beta.chat.completions.parse
    try:
        signature = inspect.signature(parse_method)
    except (TypeError, ValueError):
        return True

    if "reasoning_effort" in signature.parameters:
        return True
    return any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


def _looks_like_reasoning_effort_rejection(error: Exception) -> bool:
    message = str(error).lower()
    return "reasoning_effort" in message or "reasoning effort" in message
