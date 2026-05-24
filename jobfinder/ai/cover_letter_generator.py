from __future__ import annotations

import inspect
from typing import Any

from pydantic import ValidationError

from jobfinder.ai.cover_prompts import build_cover_letter_prompt
from jobfinder.ai.openai_client import model_supports_reasoning_effort, validate_reasoning_effort
from jobfinder.ai.schemas import CoverLetterResult
from jobfinder.db import Job, JobProfileMatch


class CoverLetterError(RuntimeError):
    pass


def generate_cover_letter_for_match(
    job: Job,
    profile: dict[str, Any],
    ranking: JobProfileMatch,
    client: Any,
    model: str,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    if (ranking.apply_recommendation or "").casefold() == "skip":
        raise CoverLetterError("Cover letters are not generated for skip recommendations.")

    prompt = build_cover_letter_prompt(profile, job, ranking)
    request_args: dict[str, Any] = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You generate concise cover letter content as structured data only.",
            },
            {"role": "user", "content": prompt},
        ],
        "response_format": CoverLetterResult,
    }
    sent_reasoning_effort = False
    if _should_send_reasoning_effort(client, model, reasoning_effort):
        request_args["reasoning_effort"] = validate_reasoning_effort(str(reasoning_effort))
        sent_reasoning_effort = True

    try:
        completion = client.beta.chat.completions.parse(**request_args)
    except Exception as error:
        if sent_reasoning_effort and _looks_like_reasoning_effort_rejection(error):
            raise CoverLetterError(
                "OpenAI rejected OPENAI_REASONING_EFFORT="
                f"{reasoning_effort!r} for cover model {model!r}. Choose a reasoning-capable "
                "cover model, change OPENAI_REASONING_EFFORT, or leave the effort setting "
                f"for a model that supports it. Original error: {error}"
            ) from error
        raise CoverLetterError(f"OpenAI cover letter request failed: {error}") from error

    try:
        return _extract_cover_letter_dict(completion)
    except (AttributeError, TypeError, ValueError, ValidationError) as error:
        raise CoverLetterError(
            f"OpenAI cover letter response could not be parsed: {error}"
        ) from error


def _extract_cover_letter_dict(completion: Any) -> dict[str, Any]:
    message = completion.choices[0].message
    parsed = getattr(message, "parsed", None)

    if isinstance(parsed, CoverLetterResult):
        return parsed.model_dump()

    if isinstance(parsed, dict):
        return CoverLetterResult.model_validate(parsed).model_dump()

    content = getattr(message, "content", None)
    if isinstance(content, str) and content.strip():
        return CoverLetterResult.model_validate_json(content).model_dump()

    raise ValueError("No parsed structured output was present.")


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
