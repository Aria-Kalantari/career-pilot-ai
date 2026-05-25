from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from jobfinder.run_summary import create_run_output_dirs, write_run_summary


def test_create_run_output_dirs_creates_dated_and_latest_dirs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("jobfinder.run_summary.OUTPUTS_DIR", tmp_path / "outputs")

    paths = create_run_output_dirs(date(2026, 5, 2))

    assert paths["dated_dir"].name == "2026-05-02"
    assert paths["dated_dir"].exists()
    assert paths["latest_dir"].exists()
    assert paths["run_summary_json"] == paths["dated_dir"] / "run_summary.json"
    assert paths["latest_run_summary_json"] == paths["latest_dir"] / "run_summary.json"
    assert paths["jobs_csv"] == paths["dated_dir"] / "jobs.csv"
    assert paths["latest_jobs_csv"] == paths["latest_dir"] / "jobs.csv"
    assert paths["near_misses_md"] == paths["dated_dir"] / "near_misses.md"
    assert paths["latest_near_misses_md"] == paths["latest_dir"] / "near_misses.md"


def test_write_run_summary_writes_json(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "outputs" / "run_summary.json"
    summary = {
        "run_date": "2026-05-02",
        "totals": {"total_raw_found": 3},
    }

    write_run_summary(summary, output_path)

    assert output_path.exists()
    loaded = json.loads(output_path.read_text(encoding="utf-8"))
    assert loaded == summary


def test_write_run_summary_preserves_daily_stage_sections(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "outputs" / "run_summary.json"
    summary = {
        "run_date": "2026-05-02",
        "ranking": {"enabled": True, "total_ranked": 2, "errors": []},
        "cover_letters": {"enabled": True, "total_generated": 1, "errors": []},
        "pdfs": {"enabled": False},
        "near_misses": {"enabled": True, "total_exported": 1, "errors": []},
        "exports": {
            "jobs_csv_path": "outputs/2026-05-02/jobs.csv",
            "top_jobs_md_path": "outputs/2026-05-02/top_jobs.md",
            "near_misses_md_path": "outputs/2026-05-02/near_misses.md",
            "run_summary_path": "outputs/2026-05-02/run_summary.json",
        },
    }

    write_run_summary(summary, output_path)

    loaded = json.loads(output_path.read_text(encoding="utf-8"))
    assert loaded["ranking"]["enabled"] is True
    assert loaded["cover_letters"]["total_generated"] == 1
    assert loaded["pdfs"] == {"enabled": False}
    assert loaded["near_misses"]["total_exported"] == 1
    assert loaded["exports"]["jobs_csv_path"] == "outputs/2026-05-02/jobs.csv"
    assert loaded["exports"]["near_misses_md_path"] == "outputs/2026-05-02/near_misses.md"


def test_write_run_summary_preserves_disabled_near_misses(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "outputs" / "run_summary.json"
    summary = {
        "run_date": "2026-05-02",
        "near_misses": {"enabled": False},
    }

    write_run_summary(summary, output_path)

    loaded = json.loads(output_path.read_text(encoding="utf-8"))
    assert loaded["near_misses"] == {"enabled": False}


def test_write_run_summary_preserves_quality_counters(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "outputs" / "run_summary.json"
    summary = {
        "run_date": "2026-05-02",
        "totals": {
            "total_remote_us": 2,
            "total_dfw_local": 1,
            "total_linkedin_snippet_only": 3,
            "total_ats_or_company_url": 4,
            "total_location_mismatch_filtered_or_deprioritized": 1,
        },
    }

    write_run_summary(summary, output_path)

    loaded = json.loads(output_path.read_text(encoding="utf-8"))
    assert loaded["totals"]["total_remote_us"] == 2
    assert loaded["totals"]["total_ats_or_company_url"] == 4
