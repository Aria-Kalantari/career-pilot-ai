from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
HANDSHAKE_EXPORTS_DIR = DATA_DIR / "handshake_exports"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DEFAULT_DB_PATH = DATA_DIR / "jobs.db"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_raw_found INTEGER DEFAULT 0,
    total_new_inserted INTEGER DEFAULT 0,
    total_eligible INTEGER DEFAULT 0,
    total_ranked INTEGER DEFAULT 0,
    total_cover_letters INTEGER DEFAULT 0,
    status TEXT,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS raw_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    source TEXT NOT NULL,
    source_query TEXT,
    raw_payload_json TEXT NOT NULL,
    url TEXT,
    date_collected TEXT NOT NULL,
    normalization_status TEXT DEFAULT 'pending',
    normalization_error TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,

    source TEXT NOT NULL,
    source_query TEXT,
    description TEXT,
    date_posted TEXT,
    date_found TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,

    title_norm TEXT NOT NULL,
    company_norm TEXT,
    location_norm TEXT,
    dedupe_hash TEXT NOT NULL,

    status TEXT DEFAULT 'new',

    eligibility_status TEXT,
    eligibility_reason TEXT,

    degree_filter_status TEXT,
    degree_filter_reason TEXT,

    work_authorization_match INTEGER DEFAULT 0,
    work_authorization_reason TEXT,
    availability_match INTEGER DEFAULT 0,
    availability_reason TEXT,
    citizenship_clearance_warning TEXT,

    base_fit_score REAL,
    fit_score REAL,
    apply_recommendation TEXT,
    priority TEXT,
    fit_reason TEXT,
    matched_skills TEXT,
    missing_requirements TEXT,
    resume_keywords_to_emphasize TEXT,

    location_advantage INTEGER DEFAULT 0,
    location_reason TEXT,

    deep_technical_match INTEGER DEFAULT 0,
    deep_technical_match_reason TEXT,

    cover_letter_angle TEXT,
    cover_letter_tex_path TEXT,
    cover_letter_pdf_path TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_dedupe_hash ON jobs(dedupe_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_fit_score ON jobs(fit_score);
CREATE INDEX IF NOT EXISTS idx_jobs_eligibility_status ON jobs(eligibility_status);
CREATE INDEX IF NOT EXISTS idx_jobs_degree_filter_status ON jobs(degree_filter_status);
CREATE INDEX IF NOT EXISTS idx_jobs_location_advantage ON jobs(location_advantage);

CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    source_query TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id)
);

CREATE INDEX IF NOT EXISTS idx_job_sources_job_id ON job_sources(job_id);
CREATE INDEX IF NOT EXISTS idx_job_sources_canonical_url ON job_sources(canonical_url);

CREATE TABLE IF NOT EXISTS ai_rankings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    description_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    response_json TEXT NOT NULL,
    base_fit_score REAL,
    final_fit_score REAL,
    apply_recommendation TEXT,
    priority TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id)
);

CREATE INDEX IF NOT EXISTS idx_ai_rankings_job_desc_model
ON ai_rankings(job_id, description_hash, model);

CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER,
    run_id INTEGER,
    event_type TEXT NOT NULL,
    event_message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id),
    FOREIGN KEY(run_id) REFERENCES runs(id)
);
"""


def ensure_runtime_directories(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create local runtime directories required by the Phase 1 foundation."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    HANDSHAKE_EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Return a SQLite connection with foreign-key enforcement enabled."""
    path = db_path or DEFAULT_DB_PATH
    ensure_runtime_directories(path)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON;")
    return connection


def init_database(db_path: Path | None = None) -> Path:
    """Initialize the SQLite schema without deleting existing data."""
    path = (db_path or DEFAULT_DB_PATH).resolve()
    ensure_runtime_directories(path)

    with closing(get_connection(path)) as connection:
        connection.executescript(SCHEMA_SQL)
        connection.commit()

    return path
