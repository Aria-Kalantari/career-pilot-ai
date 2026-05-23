from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True, kw_only=True, slots=True)
class JobNormalized:
    """Normalized job record ready for database insertion."""

    title: str
    company: str | None
    location: str | None
    url: str
    canonical_url: str
    source: str
    source_query: str | None = None
    description: str | None = None
    date_posted: str | None = None
    date_found: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    title_norm: str
    company_norm: str | None
    location_norm: str | None
    dedupe_hash: str
