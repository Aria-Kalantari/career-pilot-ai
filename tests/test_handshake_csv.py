from __future__ import annotations

from pathlib import Path

from jobfinder.collectors.handshake_csv import HandshakeCSVCollector


def test_reads_csv_with_standard_columns(tmp_path: Path) -> None:
    csv_path = tmp_path / "saved_jobs.csv"
    csv_path.write_text(
        "\n".join(
            [
                "title,company,location,url,description,date posted,deadline",
                (
                    "Data Analyst Intern,Acme,Dallas TX,https://example.com/jobs/1,"
                    "Analyze data,2026-05-01,2026-06-01"
                ),
            ]
        ),
        encoding="utf-8",
    )

    jobs = HandshakeCSVCollector(tmp_path).collect()

    assert jobs == [
        {
            "title": "Data Analyst Intern",
            "company": "Acme",
            "location": "Dallas TX",
            "url": "https://example.com/jobs/1",
            "source": "handshake_csv",
            "source_query": "saved_jobs.csv",
            "description": "Analyze data\n\nApplication deadline: 2026-06-01",
            "date_posted": "2026-05-01",
        }
    ]


def test_handles_alternate_column_names(tmp_path: Path) -> None:
    csv_path = tmp_path / "alternate.csv"
    csv_path.write_text(
        "\n".join(
            [
                "Job Title,Employer,Office Location,Posting URL,Job Description,Posted Date",
                (
                    "Business Intelligence Intern,Acme Analytics,Plano TX,"
                    "https://example.com/jobs/2,Build dashboards,2026-05-02"
                ),
            ]
        ),
        encoding="utf-8",
    )

    jobs = HandshakeCSVCollector(tmp_path).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Business Intelligence Intern"
    assert jobs[0]["company"] == "Acme Analytics"
    assert jobs[0]["location"] == "Plano TX"
    assert jobs[0]["url"] == "https://example.com/jobs/2"
    assert jobs[0]["description"] == "Build dashboards"
    assert jobs[0]["date_posted"] == "2026-05-02"


def test_skips_row_when_title_and_url_are_missing(tmp_path: Path) -> None:
    csv_path = tmp_path / "missing.csv"
    csv_path.write_text(
        "\n".join(
            [
                "title,company,url",
                ",Acme,",
            ]
        ),
        encoding="utf-8",
    )

    assert HandshakeCSVCollector(tmp_path).collect() == []


def test_keeps_row_when_title_missing_but_url_exists(tmp_path: Path) -> None:
    csv_path = tmp_path / "unknown_title.csv"
    csv_path.write_text(
        "\n".join(
            [
                "title,company,url",
                ",Acme,https://example.com/jobs/3",
            ]
        ),
        encoding="utf-8",
    )

    jobs = HandshakeCSVCollector(tmp_path).collect()

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Unknown Title"
    assert jobs[0]["url"] == "https://example.com/jobs/3"


def test_trims_headers_and_values_and_sets_source_fields(tmp_path: Path) -> None:
    csv_path = tmp_path / "trimmed.csv"
    csv_path.write_text(
        "\n".join(
            [
                " Job Title , Employer , Link ",
                "  Data Science Intern  ,  Acme Labs  ,  https://example.com/jobs/4  ",
            ]
        ),
        encoding="utf-8",
    )

    jobs = HandshakeCSVCollector(tmp_path).collect()

    assert jobs[0]["title"] == "Data Science Intern"
    assert jobs[0]["company"] == "Acme Labs"
    assert jobs[0]["url"] == "https://example.com/jobs/4"
    assert jobs[0]["source"] == "handshake_csv"
    assert jobs[0]["source_query"] == "trimmed.csv"
