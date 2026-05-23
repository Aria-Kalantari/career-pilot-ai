from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import quote

from jobfinder.collectors.base import BaseCollector


TITLE_COLUMNS = ["title", "job title", "role", "position", "job"]
COMPANY_COLUMNS = ["company", "employer", "organization", "employer name"]
LOCATION_COLUMNS = ["location", "job location", "locations", "city", "office location"]
URL_COLUMNS = ["url", "link", "job url", "posting url", "application url", "apply url"]
DESCRIPTION_COLUMNS = ["description", "summary", "snippet", "job description"]
DATE_POSTED_COLUMNS = ["date posted", "posted", "posted date"]
DEADLINE_COLUMNS = ["deadline", "apply by", "application deadline"]


class HandshakeCSVCollector(BaseCollector):
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def collect(self) -> list[dict]:
        if not self.directory.exists():
            return []

        raw_jobs: list[dict] = []
        for csv_path in sorted(self.directory.glob("*.csv")):
            raw_jobs.extend(_collect_file(csv_path))
        return raw_jobs


def collect_handshake_csv_jobs(directory: Path) -> list[dict]:
    return HandshakeCSVCollector(directory).collect()


def _collect_file(csv_path: Path) -> list[dict]:
    raw_jobs: list[dict] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        for row_number, row in enumerate(reader, start=2):
            normalized_row = {
                _normalize_header(header): _clean_value(value)
                for header, value in row.items()
                if header is not None
            }

            title = _first_value(normalized_row, TITLE_COLUMNS)
            company = _first_value(normalized_row, COMPANY_COLUMNS)
            location = _first_value(normalized_row, LOCATION_COLUMNS)
            url = _first_value(normalized_row, URL_COLUMNS)
            description = _first_value(normalized_row, DESCRIPTION_COLUMNS)
            date_posted = _first_value(normalized_row, DATE_POSTED_COLUMNS)
            deadline = _first_value(normalized_row, DEADLINE_COLUMNS)

            if title is None and url is None:
                continue

            raw_jobs.append(
                {
                    "title": title or "Unknown Title",
                    "company": company,
                    "location": location,
                    "url": url or _build_pseudo_url(csv_path.name, row_number),
                    "source": "handshake_csv",
                    "source_query": csv_path.name,
                    "description": _description_with_deadline(description, deadline),
                    "date_posted": date_posted,
                }
            )

    return raw_jobs


def _normalize_header(value: str) -> str:
    return " ".join(value.replace("\ufeff", "").strip().casefold().split())


def _clean_value(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _first_value(row: dict[str, str | None], aliases: list[str]) -> str | None:
    for alias in aliases:
        value = row.get(_normalize_header(alias))
        if value:
            return value
    return None


def _description_with_deadline(description: str | None, deadline: str | None) -> str | None:
    if deadline is None:
        return description
    deadline_line = f"Application deadline: {deadline}"
    if description:
        return f"{description}\n\n{deadline_line}"
    return deadline_line


def _build_pseudo_url(filename: str, row_number: int) -> str:
    return f"handshake_csv://{quote(filename, safe='')}/row/{row_number}"
