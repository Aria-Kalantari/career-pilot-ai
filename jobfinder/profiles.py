from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILES_ROOT = PROJECT_ROOT / "profile"
REQUIRED_PROFILE_FILES = ("candidate_profile.md", "resume_data.json", "search_queries.yaml")


def get_profiles_root() -> Path:
    return PROFILES_ROOT


def list_profile_ids() -> list[str]:
    root = get_profiles_root()
    if not root.exists():
        return []

    profile_ids: list[str] = []
    for path in sorted(root.iterdir()):
        if path.is_dir() and all((path / filename).exists() for filename in REQUIRED_PROFILE_FILES):
            profile_ids.append(path.name)
    return profile_ids


def load_all_profiles() -> list[dict[str, Any]]:
    return [load_profile(profile_id) for profile_id in list_profile_ids()]


def load_profile(profile_id: str) -> dict[str, Any]:
    profile_dir = _profile_dir(profile_id)
    _ensure_profile_files(profile_dir)

    resume_data_path = profile_dir / "resume_data.json"
    try:
        resume_data = json.loads(resume_data_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Profile resume_data.json is malformed: {resume_data_path}") from error

    if not isinstance(resume_data, dict):
        raise ValueError(f"Profile resume_data.json must contain an object: {resume_data_path}")

    return {
        "profile_id": profile_id,
        "profile_dir": profile_dir,
        "candidate_profile": (profile_dir / "candidate_profile.md").read_text(encoding="utf-8"),
        "resume_data": resume_data,
        "search_queries": load_profile_search_queries(profile_id),
    }


def load_profile_search_queries(profile_id: str) -> dict[str, Any]:
    profile_dir = _profile_dir(profile_id)
    _ensure_profile_files(profile_dir)
    queries_path = profile_dir / "search_queries.yaml"

    try:
        loaded = yaml.safe_load(queries_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"Profile search_queries.yaml is malformed: {queries_path}") from error

    if not isinstance(loaded, dict):
        raise ValueError(f"Profile search_queries.yaml must contain a mapping: {queries_path}")

    loaded.setdefault("queries", {})
    loaded.setdefault("search_intent", {})
    if not isinstance(loaded["queries"], dict):
        raise ValueError(f"Profile search_queries.yaml queries must contain a mapping: {queries_path}")
    if not isinstance(loaded["search_intent"], dict):
        raise ValueError(
            f"Profile search_queries.yaml search_intent must contain a mapping: {queries_path}"
        )

    return loaded


def get_profile_search_intent(profile_id: str) -> dict[str, Any]:
    return load_profile_search_queries(profile_id).get("search_intent", {})


def _profile_dir(profile_id: str) -> Path:
    if not profile_id or any(part in profile_id for part in ("/", "\\", "..")):
        raise ValueError(f"Invalid profile_id: {profile_id!r}")
    return get_profiles_root() / profile_id


def _ensure_profile_files(profile_dir: Path) -> None:
    if not profile_dir.exists() or not profile_dir.is_dir():
        raise FileNotFoundError(f"Profile not found: {profile_dir.name}")

    missing_files = [
        filename for filename in REQUIRED_PROFILE_FILES if not (profile_dir / filename).exists()
    ]
    if missing_files:
        missing = ", ".join(missing_files)
        raise FileNotFoundError(f"Profile {profile_dir.name} is missing required files: {missing}")
