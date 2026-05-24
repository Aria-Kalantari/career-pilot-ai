from __future__ import annotations

import json
import hashlib
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from jobfinder.filtering import EligibilityResult
from jobfinder.models import JobNormalized


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
HANDSHAKE_EXPORTS_DIR = DATA_DIR / "handshake_exports"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DEFAULT_DB_PATH = DATA_DIR / "jobs.db"
DEFAULT_RANK_ELIGIBLE_STATUSES = [
    "eligible",
    "maybe",
    "maybe_degree_warning",
    "maybe_citizenship_warning",
]


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[str] = mapped_column(Text, nullable=False)
    finished_at: Mapped[str | None] = mapped_column(Text)
    total_raw_found: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    total_new_inserted: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    total_eligible: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    total_ranked: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    total_cover_letters: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)


class RawJob(Base):
    __tablename__ = "raw_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"))
    profile_id: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_query: Mapped[str | None] = mapped_column(Text)
    raw_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    date_collected: Mapped[str] = mapped_column(Text, nullable=False)
    normalization_status: Mapped[str | None] = mapped_column(
        Text,
        default="pending",
        server_default=text("'pending'"),
    )
    normalization_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("idx_jobs_dedupe_hash", "dedupe_hash"),
        Index("idx_jobs_status", "status"),
        Index("idx_jobs_fit_score", "fit_score"),
        Index("idx_jobs_eligibility_status", "eligibility_status"),
        Index("idx_jobs_degree_filter_status", "degree_filter_status"),
        Index("idx_jobs_location_advantage", "location_advantage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    title: Mapped[str] = mapped_column(Text, nullable=False)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)

    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_query: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    date_posted: Mapped[str | None] = mapped_column(Text)
    date_found: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen_at: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_at: Mapped[str] = mapped_column(Text, nullable=False)

    title_norm: Mapped[str] = mapped_column(Text, nullable=False)
    company_norm: Mapped[str | None] = mapped_column(Text)
    location_norm: Mapped[str | None] = mapped_column(Text)
    dedupe_hash: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str | None] = mapped_column(
        Text,
        default="new",
        server_default=text("'new'"),
    )

    eligibility_status: Mapped[str | None] = mapped_column(Text)
    eligibility_reason: Mapped[str | None] = mapped_column(Text)

    degree_filter_status: Mapped[str | None] = mapped_column(Text)
    degree_filter_reason: Mapped[str | None] = mapped_column(Text)

    work_authorization_match: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    work_authorization_reason: Mapped[str | None] = mapped_column(Text)
    availability_match: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    availability_reason: Mapped[str | None] = mapped_column(Text)
    citizenship_clearance_warning: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    citizenship_clearance_reason: Mapped[str | None] = mapped_column(Text)
    low_quality_warning: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    low_quality_reason: Mapped[str | None] = mapped_column(Text)

    base_fit_score: Mapped[float | None] = mapped_column(Float)
    fit_score: Mapped[float | None] = mapped_column(Float)
    apply_recommendation: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(Text)
    fit_reason: Mapped[str | None] = mapped_column(Text)
    matched_skills: Mapped[str | None] = mapped_column(Text)
    missing_requirements: Mapped[str | None] = mapped_column(Text)
    resume_keywords_to_emphasize: Mapped[str | None] = mapped_column(Text)

    location_advantage: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    location_reason: Mapped[str | None] = mapped_column(Text)

    deep_technical_match: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    deep_technical_match_reason: Mapped[str | None] = mapped_column(Text)

    cover_letter_angle: Mapped[str | None] = mapped_column(Text)
    cover_letter_tex_path: Mapped[str | None] = mapped_column(Text)
    cover_letter_pdf_path: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False)


class JobSource(Base):
    __tablename__ = "job_sources"
    __table_args__ = (
        Index("idx_job_sources_job_id", "job_id"),
        Index("idx_job_sources_canonical_url", "canonical_url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_query: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_at: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False)


class JobProfileSource(Base):
    __tablename__ = "job_profile_sources"
    __table_args__ = (
        Index("idx_job_profile_sources_job_id", "job_id"),
        Index("idx_job_profile_sources_profile_id", "profile_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    profile_id: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_query: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_at: Mapped[str] = mapped_column(Text, nullable=False)


class JobProfileMatch(Base):
    __tablename__ = "job_profile_matches"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "profile_id",
            "description_hash",
            "model",
            name="uq_job_profile_match_current",
        ),
        Index("idx_job_profile_matches_job_id", "job_id"),
        Index("idx_job_profile_matches_profile_id", "profile_id"),
        Index("idx_job_profile_matches_score", "final_fit_score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    profile_id: Mapped[str] = mapped_column(Text, nullable=False)
    description_hash: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)

    base_fit_score: Mapped[float | None] = mapped_column(Float)
    final_fit_score: Mapped[float | None] = mapped_column(Float)
    apply_recommendation: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(Text)
    fit_reason: Mapped[str | None] = mapped_column(Text)
    matched_skills_json: Mapped[str | None] = mapped_column(Text)
    missing_requirements_json: Mapped[str | None] = mapped_column(Text)
    resume_keywords_to_emphasize_json: Mapped[str | None] = mapped_column(Text)
    cover_letter_angle: Mapped[str | None] = mapped_column(Text)
    cover_letter_tex_path: Mapped[str | None] = mapped_column(Text)
    cover_letter_pdf_path: Mapped[str | None] = mapped_column(Text)
    location_advantage: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    location_reason: Mapped[str | None] = mapped_column(Text)
    deep_technical_match: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
    )
    deep_technical_match_reason: Mapped[str | None] = mapped_column(Text)
    degree_warning: Mapped[str | None] = mapped_column(Text)
    warnings_json: Mapped[str | None] = mapped_column(Text)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False)


class AIRanking(Base):
    __tablename__ = "ai_rankings"
    __table_args__ = (
        Index(
            "idx_ai_rankings_job_desc_model",
            "job_id",
            "description_hash",
            "model",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    description_hash: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    base_fit_score: Mapped[float | None] = mapped_column(Float)
    final_fit_score: Mapped[float | None] = mapped_column(Float)
    apply_recommendation: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"))
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    event_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)


def ensure_runtime_directories(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create local runtime directories required by the Phase 1 foundation."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    HANDSHAKE_EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def make_engine(db_path: Path | None = None) -> Engine:
    path = (db_path or DEFAULT_DB_PATH).resolve()
    ensure_runtime_directories(path)
    engine = create_engine(f"sqlite:///{path.as_posix()}", future=True)

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def get_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_database(db_path: Path | None = None) -> Path:
    """Initialize the SQLite schema without deleting existing data."""
    path = (db_path or DEFAULT_DB_PATH).resolve()
    database_engine = make_engine(path)
    Base.metadata.create_all(database_engine)
    database_engine.dispose()
    return path


def insert_job_if_new(job: JobNormalized, session: Session) -> tuple[int, bool]:
    existing_job = session.scalar(select(Job).where(Job.canonical_url == job.canonical_url))

    if existing_job is None:
        existing_job = session.scalar(select(Job).where(Job.dedupe_hash == job.dedupe_hash))

    if existing_job is not None:
        now = _utc_now()
        existing_job.last_seen_at = _format_datetime(job.date_found)
        existing_job.updated_at = now
        _upsert_job_source(existing_job.id, job, session, now)
        session.flush()
        return existing_job.id, False

    now = _utc_now()
    seen_at = _format_datetime(job.date_found)
    new_job = Job(
        title=job.title,
        company=job.company,
        location=job.location,
        url=job.url,
        canonical_url=job.canonical_url,
        source=job.source,
        source_query=job.source_query,
        description=job.description,
        date_posted=job.date_posted,
        date_found=seen_at,
        first_seen_at=seen_at,
        last_seen_at=seen_at,
        title_norm=job.title_norm,
        company_norm=job.company_norm,
        location_norm=job.location_norm,
        dedupe_hash=job.dedupe_hash,
        status="new",
        created_at=now,
        updated_at=now,
    )
    session.add(new_job)
    session.flush()

    _upsert_job_source(new_job.id, job, session, now)
    session.flush()
    return new_job.id, True


def insert_raw_job(
    raw_payload: dict[str, Any],
    source: str,
    source_query: str | None,
    url: str | None,
    session: Session,
    run_id: int | None = None,
    profile_id: str | None = None,
) -> int:
    now = _utc_now()
    raw_job = RawJob(
        run_id=run_id,
        profile_id=profile_id,
        source=source,
        source_query=source_query,
        raw_payload_json=json.dumps(raw_payload, ensure_ascii=False, sort_keys=True, default=str),
        url=url,
        date_collected=now,
        normalization_status="pending",
        created_at=now,
    )
    session.add(raw_job)
    session.flush()
    return raw_job.id


def upsert_job_profile_source(
    job_id: int,
    profile_id: str,
    source: str,
    source_query: str | None,
    session: Session,
) -> None:
    now = _utc_now()
    existing_source = session.scalar(
        select(JobProfileSource).where(
            JobProfileSource.job_id == job_id,
            JobProfileSource.profile_id == profile_id,
            JobProfileSource.source == source,
            JobProfileSource.source_query == source_query,
        )
    )

    if existing_source is not None:
        existing_source.last_seen_at = now
        session.flush()
        return

    session.add(
        JobProfileSource(
            job_id=job_id,
            profile_id=profile_id,
            source=source,
            source_query=source_query,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    session.flush()


def update_job_eligibility(
    job_id: int,
    result: EligibilityResult,
    session: Session,
) -> None:
    job = session.get(Job, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")

    updates = {
        "eligibility_status": result.eligibility_status,
        "eligibility_reason": result.eligibility_reason,
        "degree_filter_status": result.degree_filter_status,
        "degree_filter_reason": result.degree_filter_reason,
        "citizenship_clearance_warning": int(result.citizenship_clearance_warning),
        "citizenship_clearance_reason": result.citizenship_clearance_reason,
        "low_quality_warning": int(result.low_quality_warning),
        "low_quality_reason": result.low_quality_reason,
        "updated_at": _utc_now(),
    }

    for field_name, value in updates.items():
        if hasattr(Job, field_name):
            setattr(job, field_name, value)

    session.flush()


def get_unranked_jobs_for_profile(
    profile_id: str,
    session: Session,
    limit: int | None = None,
    eligible_statuses: list[str] | None = None,
    model: str | None = None,
) -> list[Job]:
    statuses = eligible_statuses or DEFAULT_RANK_ELIGIBLE_STATUSES
    statement = (
        select(Job)
        .where(Job.eligibility_status.in_(statuses))
        .order_by(Job.date_found.desc(), Job.id.desc())
    )

    unranked_jobs: list[Job] = []
    for job in session.scalars(statement):
        description_hash = _description_hash_for_job(job)
        existing_statement = select(JobProfileMatch).where(
            JobProfileMatch.job_id == job.id,
            JobProfileMatch.profile_id == profile_id,
            JobProfileMatch.description_hash == description_hash,
        )
        if model is not None:
            existing_statement = existing_statement.where(JobProfileMatch.model == model)

        if session.scalar(existing_statement) is not None:
            continue

        unranked_jobs.append(job)
        if limit is not None and len(unranked_jobs) >= limit:
            break

    return unranked_jobs


def upsert_job_profile_match(
    job_id: int,
    profile_id: str,
    model: str,
    description_hash: str,
    ranking: dict[str, Any],
    session: Session,
) -> int:
    now = _utc_now()
    existing_match = session.scalar(
        select(JobProfileMatch).where(
            JobProfileMatch.job_id == job_id,
            JobProfileMatch.profile_id == profile_id,
            JobProfileMatch.description_hash == description_hash,
            JobProfileMatch.model == model,
        )
    )

    response_json = json.dumps(ranking, ensure_ascii=False, sort_keys=True, default=str)
    base_fit_score = ranking.get("base_fit_score", ranking.get("fit_score"))
    final_fit_score = ranking.get("final_fit_score", ranking.get("fit_score"))
    updates = {
        "base_fit_score": _optional_float(base_fit_score),
        "final_fit_score": _optional_float(final_fit_score),
        "apply_recommendation": _optional_string(ranking.get("apply_recommendation")),
        "priority": _optional_string(ranking.get("priority")),
        "fit_reason": _optional_string(ranking.get("fit_reason")),
        "matched_skills_json": _json_list(ranking.get("matched_skills")),
        "missing_requirements_json": _json_list(ranking.get("missing_requirements")),
        "resume_keywords_to_emphasize_json": _json_list(
            ranking.get("resume_keywords_to_emphasize")
        ),
        "cover_letter_angle": _optional_string(ranking.get("cover_letter_angle")),
        "location_advantage": int(bool(ranking.get("location_advantage"))),
        "location_reason": _optional_string(ranking.get("location_reason")),
        "deep_technical_match": int(bool(ranking.get("deep_technical_match"))),
        "deep_technical_match_reason": _optional_string(
            ranking.get("deep_technical_match_reason")
        ),
        "degree_warning": _optional_string(ranking.get("degree_warning")),
        "warnings_json": _json_list(ranking.get("warnings")),
        "response_json": response_json,
        "updated_at": now,
    }

    if existing_match is not None:
        for field_name, value in updates.items():
            setattr(existing_match, field_name, value)
        session.flush()
        return existing_match.id

    new_match = JobProfileMatch(
        job_id=job_id,
        profile_id=profile_id,
        description_hash=description_hash,
        model=model,
        created_at=now,
        **updates,
    )
    session.add(new_match)
    session.flush()
    return new_match.id


def get_ranked_jobs_for_cover_letters(
    profile_id: str,
    session: Session,
    limit: int = 5,
    min_score: float | None = 6.0,
    include_maybe: bool = True,
    include_apply: bool = True,
    include_skips: bool = False,
    include_low_priority: bool = False,
) -> list[tuple[Job, JobProfileMatch]]:
    statement = (
        select(Job, JobProfileMatch)
        .join(JobProfileMatch, JobProfileMatch.job_id == Job.id)
        .where(JobProfileMatch.profile_id == profile_id)
    )
    rows = [(job, match) for job, match in session.execute(statement).all()]

    allowed_recommendations: set[str] = set()
    if include_apply:
        allowed_recommendations.add("apply")
    if include_maybe:
        allowed_recommendations.add("maybe")
    if include_skips:
        allowed_recommendations.add("skip")

    filtered_rows: list[tuple[Job, JobProfileMatch]] = []
    for job, match in rows:
        recommendation = (match.apply_recommendation or "").casefold()
        priority = (match.priority or "").casefold()
        if recommendation not in allowed_recommendations:
            continue
        if recommendation == "skip" and not include_skips:
            continue
        if min_score is not None and (
            match.final_fit_score is None or match.final_fit_score < min_score
        ):
            continue
        warnings = _json_list_values(match.warnings_json)
        if recommendation == "maybe":
            if priority == "low" and not include_low_priority:
                continue
            if _has_hard_cover_letter_warning(warnings):
                continue
            if _has_weak_maybe_cover_letter_warning(warnings) and not include_low_priority:
                continue
        filtered_rows.append((job, match))

    filtered_rows.sort(key=_cover_letter_sort_key)
    return filtered_rows[:limit]


def update_cover_letter_tex_path(
    match_id: int,
    tex_path: str,
    session: Session,
) -> None:
    match = session.get(JobProfileMatch, match_id)
    if match is None:
        raise ValueError(f"JobProfileMatch not found: {match_id}")
    match.cover_letter_tex_path = tex_path
    match.updated_at = _utc_now()
    session.flush()


def update_cover_letter_pdf_path(
    match_id: int,
    pdf_path: str | None,
    session: Session,
) -> None:
    match = session.get(JobProfileMatch, match_id)
    if match is None:
        raise ValueError(f"JobProfileMatch not found: {match_id}")
    match.cover_letter_pdf_path = pdf_path
    match.updated_at = _utc_now()
    session.flush()


def clear_cover_letter_pdf_path(match_id: int, session: Session) -> None:
    update_cover_letter_pdf_path(match_id, None, session)


def _upsert_job_source(
    job_id: int,
    job: JobNormalized,
    session: Session,
    now: str,
) -> None:
    seen_at = _format_datetime(job.date_found)
    existing_source = session.scalar(
        select(JobSource).where(
            JobSource.job_id == job_id,
            JobSource.source == job.source,
            JobSource.canonical_url == job.canonical_url,
        )
    )

    if existing_source is not None:
        existing_source.source_query = job.source_query
        existing_source.url = job.url
        existing_source.last_seen_at = seen_at
        existing_source.updated_at = now
        return

    session.add(
        JobSource(
            job_id=job_id,
            source=job.source,
            source_query=job.source_query,
            url=job.url,
            canonical_url=job.canonical_url,
            first_seen_at=seen_at,
            last_seen_at=seen_at,
            created_at=now,
            updated_at=now,
        )
    )


def _cover_letter_sort_key(row: tuple[Job, JobProfileMatch]) -> tuple[float, int, float, int]:
    job, match = row
    priority_sort = {"high": 3, "medium": 2, "low": 1}
    return (
        -float(match.final_fit_score if match.final_fit_score is not None else -1),
        -priority_sort.get(match.priority or "", 0),
        -_timestamp(job.date_found or job.first_seen_at),
        -job.id,
    )


def _timestamp(value: str | None) -> float:
    if not value:
        return 0
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _format_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _description_hash_for_job(job: Job) -> str:
    payload = {
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "description": job.description,
        "canonical_url": job.canonical_url,
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _json_list(value: object) -> str:
    if not isinstance(value, list):
        value = []
    return json.dumps([str(item) for item in value], ensure_ascii=False, sort_keys=True)


def _json_list_values(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError:
        return [value]
    if not isinstance(loaded, list):
        return []
    return [str(item) for item in loaded]


def _has_hard_cover_letter_warning(warnings: list[str]) -> bool:
    warning_text = " ".join(warnings).casefold()
    hard_patterns = [
        "canada",
        "canadian work authorization",
        "not canadian work authorization",
        "non-u.s.",
        "non-us",
        "non u.s.",
        "non us",
        "location/work-authorization",
        "location work authorization",
        "work authorization mismatch",
    ]
    return any(pattern in warning_text for pattern in hard_patterns)


def _has_weak_maybe_cover_letter_warning(warnings: list[str]) -> bool:
    warning_text = " ".join(warnings).casefold()
    weak_patterns = [
        "no confirmed fall",
        "no confirmed fall 2026",
        "no fall timing",
        "no timing",
        "timing unclear",
        "location/work arrangement unknown",
        "location unknown",
        "work arrangement unknown",
        "unclear location",
        "unclear work arrangement",
    ]
    return any(pattern in warning_text for pattern in weak_patterns)


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    return text_value or None
