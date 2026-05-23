from __future__ import annotations

from pathlib import Path

import pytest

from jobfinder.config import DEFAULT_SOURCES_CONFIG_PATH, load_sources_config


def test_loads_sources_config() -> None:
    config = load_sources_config()

    assert "search" in config
    assert "linkedin_public_search" in config
    assert config["search"]["country"] == "US"
    assert config["linkedin_public_search"]["limit_per_query"] == 10


def test_raises_clear_error_for_missing_config_file(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing.yaml"

    with pytest.raises(FileNotFoundError, match="Sources config file not found"):
        load_sources_config(missing_path)


def test_raises_clear_error_for_malformed_config_file(tmp_path: Path) -> None:
    malformed_path = tmp_path / "bad.yaml"
    malformed_path.write_text("[not valid", encoding="utf-8")

    with pytest.raises(ValueError, match="Sources config file is malformed"):
        load_sources_config(malformed_path)


def test_default_config_path_is_project_relative(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    config = load_sources_config()

    assert DEFAULT_SOURCES_CONFIG_PATH.exists()
    assert config["manual"]["handshake_exports_dir"] == "data/handshake_exports"
