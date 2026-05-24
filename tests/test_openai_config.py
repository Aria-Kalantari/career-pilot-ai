from __future__ import annotations

import pytest

from jobfinder.ai.openai_client import (
    DEFAULT_RANK_MODEL,
    DEFAULT_REASONING_EFFORT,
    get_cover_model,
    get_rank_model,
    get_reasoning_effort,
    model_supports_reasoning_effort,
)


def test_rank_model_defaults_to_gpt_4o_mini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_RANK_MODEL", raising=False)

    assert get_rank_model() == DEFAULT_RANK_MODEL
    assert DEFAULT_RANK_MODEL == "gpt-4o-mini"


def test_rank_model_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.setenv("OPENAI_RANK_MODEL", "o3-mini")

    assert get_rank_model() == "o3-mini"


def test_cover_model_prefers_cover_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.setenv("OPENAI_COVER_MODEL", "gpt-cover")
    monkeypatch.setenv("OPENAI_RANK_MODEL", "gpt-rank")

    assert get_cover_model() == "gpt-cover"


def test_cover_model_falls_back_to_rank_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_COVER_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_RANK_MODEL", "gpt-rank")

    assert get_cover_model() == "gpt-rank"


def test_cover_model_falls_back_to_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_COVER_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_RANK_MODEL", raising=False)

    assert get_cover_model() == DEFAULT_RANK_MODEL


def test_reasoning_effort_defaults_to_medium(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_REASONING_EFFORT", raising=False)

    assert get_reasoning_effort() == DEFAULT_REASONING_EFFORT
    assert DEFAULT_REASONING_EFFORT == "medium"


@pytest.mark.parametrize("value", ["minimal", "low", "medium", "high"])
def test_reasoning_effort_allows_expected_values(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", value)

    assert get_reasoning_effort() == value


def test_reasoning_effort_rejects_unknown_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jobfinder.ai.openai_client.load_dotenv", lambda: None)
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "maximum")

    with pytest.raises(RuntimeError, match="OPENAI_REASONING_EFFORT must be one of"):
        get_reasoning_effort()


def test_model_supports_reasoning_effort_is_conservative() -> None:
    assert model_supports_reasoning_effort("o3-mini") is True
    assert model_supports_reasoning_effort("gpt-5-mini") is True
    assert model_supports_reasoning_effort("gpt-4o-mini") is False
