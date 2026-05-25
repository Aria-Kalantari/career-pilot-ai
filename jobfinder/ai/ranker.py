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
from jobfinder.location import classify_job_location_fit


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
        return normalize_ranking_consistency(
            _extract_ranking_dict(completion),
            job=job,
            profile_location_policy=_profile_location_policy(profile),
        )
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


def normalize_ranking_consistency(
    ranking: dict[str, Any],
    job: object | dict[str, Any] | None = None,
    profile_location_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized = dict(ranking)
    base_score = _optional_float(normalized.get("fit_score"))
    final_score = base_score
    recommendation = str(normalized.get("apply_recommendation") or "").casefold()
    priority = str(normalized.get("priority") or "").casefold()
    changed = False
    normalized["warnings"] = _warnings_list(normalized.get("warnings"))

    if _has_non_us_work_authorization_mismatch(job, normalized["warnings"]):
        warning = (
            "Canada-based or non-U.S. role needs location/work-authorization review; "
            "candidate has U.S. work authorization, not Canadian work authorization."
        )
        if warning not in normalized["warnings"]:
            normalized["warnings"].append(warning)
        if recommendation == "apply":
            normalized["apply_recommendation"] = "maybe"
            recommendation = "maybe"
            changed = True
        if priority != "low":
            normalized["priority"] = "low"
            priority = "low"
            changed = True
        if final_score is not None and final_score > 6.0:
            final_score = 6.0
            changed = True

    location_fit = None
    if job is not None and profile_location_policy is not None:
        location_fit = classify_job_location_fit(
            title=_job_text(job, "title"),
            location=_job_text(job, "location"),
            description=_job_text(job, "description"),
            url=_job_text(job, "url"),
            profile_location_policy=profile_location_policy,
        )
        normalized["location_fit"] = location_fit
        if location_fit["location_fit"] == "strong" and location_fit["location_scope"] == "dfw_local":
            if not normalized.get("location_advantage"):
                normalized["location_advantage"] = True
            if not normalized.get("location_reason"):
                normalized["location_reason"] = location_fit["reason"]
        elif location_fit["location_fit"] == "mismatch":
            warning = f"Location mismatch: {location_fit['reason']}"
            if warning not in normalized["warnings"]:
                normalized["warnings"].append(warning)
            if recommendation == "apply":
                normalized["apply_recommendation"] = "maybe"
                recommendation = "maybe"
                changed = True
            if priority != "low":
                normalized["priority"] = "low"
                priority = "low"
                changed = True
            if final_score is not None and final_score > 5.0:
                final_score = 5.0
                changed = True
        elif location_fit["location_fit"] in {"weak", "unknown"}:
            warning = f"Location confidence reduced: {location_fit['reason']}"
            if warning not in normalized["warnings"]:
                normalized["warnings"].append(warning)
            if recommendation == "apply":
                normalized["apply_recommendation"] = "maybe"
                recommendation = "maybe"
                changed = True
            if priority == "high":
                normalized["priority"] = "medium"
                priority = "medium"
                changed = True
            if final_score is not None and final_score > 7.0:
                final_score = 7.0
                changed = True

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


def _profile_location_policy(profile: dict[str, Any]) -> dict[str, Any] | None:
    search_queries = profile.get("search_queries") or {}
    if not isinstance(search_queries, dict):
        return None
    search_intent = search_queries.get("search_intent") or {}
    if not isinstance(search_intent, dict):
        return None
    location_policy = search_intent.get("location_policy")
    return location_policy if isinstance(location_policy, dict) else None


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _warnings_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _has_non_us_work_authorization_mismatch(
    job: object | dict[str, Any] | None,
    warnings: list[str],
) -> bool:
    warning_text = _search_text(" ".join(warnings))
    if "canada" in warning_text and "work authorization" in warning_text:
        return True
    if "non u s" in warning_text and "work authorization" in warning_text:
        return True
    if job is None:
        return False

    context = _search_text(
        " ".join(
            [
                _job_text(job, "title"),
                _job_text(job, "company"),
                _job_text(job, "location"),
                _job_text(job, "url"),
                _job_text(job, "canonical_url"),
                _job_text(job, "description"),
            ]
        )
    )
    canada_indicators = [
        "canada",
        "toronto",
        "vancouver",
        "ontario",
        "british columbia",
        "montreal",
        "ca linkedin com",
    ]
    us_remote_compatible = [
        "remote us",
        "remote u s",
        "remote united states",
        "remote within united states",
        "remote within the united states",
        "open to us based candidates",
        "open to u s based candidates",
        "u s based applicants",
        "us based applicants",
        "work from anywhere in the us",
        "work from anywhere in the u s",
        "work from anywhere in united states",
    ]
    return any(indicator in context for indicator in canada_indicators) and not any(
        phrase in context for phrase in us_remote_compatible
    )


def _job_text(job: object | dict[str, Any], field_name: str) -> str:
    value = job.get(field_name) if isinstance(job, dict) else getattr(job, field_name, None)
    return "" if value is None else str(value)


def _search_text(value: str) -> str:
    normalized = value.casefold()
    return " ".join("".join(character if character.isalnum() else " " for character in normalized).split())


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
