from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv


DEFAULT_RANK_MODEL = "gpt-4o-mini"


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
