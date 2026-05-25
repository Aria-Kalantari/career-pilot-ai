from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from jobfinder.db import OUTPUTS_DIR


def create_run_output_dirs(run_date: date | None = None) -> dict[str, Path]:
    actual_date = run_date or date.today()
    dated_dir = OUTPUTS_DIR / actual_date.strftime("%Y-%m-%d")
    latest_dir = OUTPUTS_DIR / "latest"

    dated_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)

    return {
        "dated_dir": dated_dir,
        "latest_dir": latest_dir,
        "run_summary_json": dated_dir / "run_summary.json",
        "latest_run_summary_json": latest_dir / "run_summary.json",
        "jobs_csv": dated_dir / "jobs.csv",
        "latest_jobs_csv": latest_dir / "jobs.csv",
        "top_jobs_md": dated_dir / "top_jobs.md",
        "latest_top_jobs_md": latest_dir / "top_jobs.md",
        "near_misses_md": dated_dir / "near_misses.md",
        "latest_near_misses_md": latest_dir / "near_misses.md",
    }


def write_run_summary(summary: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )


def copy_or_write_latest_outputs(path_pairs: dict[Path, Path]) -> None:
    for source_path, latest_path in path_pairs.items():
        if not source_path.exists():
            continue
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, latest_path)
