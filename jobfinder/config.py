from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCES_CONFIG_PATH = PROJECT_ROOT / "config" / "sources.yaml"


def load_sources_config(path: Path | None = None) -> dict[str, Any]:
    config_path = path or DEFAULT_SOURCES_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"Sources config file not found: {config_path}")

    try:
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"Sources config file is malformed: {config_path}") from error

    if not isinstance(loaded, dict):
        raise ValueError(f"Sources config must contain a YAML mapping: {config_path}")

    return loaded
