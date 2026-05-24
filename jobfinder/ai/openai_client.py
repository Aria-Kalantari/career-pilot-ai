from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv


DEFAULT_RANK_MODEL = "gpt-4o-mini"
DEFAULT_REASONING_EFFORT = "medium"
ALLOWED_REASONING_EFFORTS = {"minimal", "low", "medium", "high"}


def get_openai_client() -> Any:
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set in your environment or .env file.")

    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError("The OpenAI Python SDK is not installed. Run pip install -e .") from error

    return OpenAI(api_key=api_key)


def get_rank_model() -> str:
    load_dotenv()
    return os.getenv("OPENAI_RANK_MODEL", "").strip() or DEFAULT_RANK_MODEL


def get_cover_model() -> str:
    load_dotenv()
    cover_model = os.getenv("OPENAI_COVER_MODEL", "").strip()
    if cover_model:
        return cover_model
    rank_model = os.getenv("OPENAI_RANK_MODEL", "").strip()
    return rank_model or DEFAULT_RANK_MODEL


def get_reasoning_effort() -> str:
    load_dotenv()
    value = os.getenv("OPENAI_REASONING_EFFORT", "").strip().lower()
    return validate_reasoning_effort(value or DEFAULT_REASONING_EFFORT)


def validate_reasoning_effort(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in ALLOWED_REASONING_EFFORTS:
        allowed = ", ".join(sorted(ALLOWED_REASONING_EFFORTS))
        raise RuntimeError(
            f"OPENAI_REASONING_EFFORT must be one of: {allowed}. "
            f"Received: {value!r}"
        )
    return normalized


def model_supports_reasoning_effort(model: str) -> bool:
    normalized = model.strip().lower()
    return (
        normalized.startswith("o1")
        or normalized.startswith("o3")
        or normalized.startswith("o4")
        or normalized.startswith("gpt-5")
        or "reasoning" in normalized
    )
