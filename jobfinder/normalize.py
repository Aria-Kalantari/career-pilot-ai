from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jobfinder.models import JobNormalized


TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "msclkid",
    "ref",
    "referral",
    "source",
    "trackingid",
    "utm_campaign",
    "utm_content",
    "utm_medium",
    "utm_source",
    "utm_term",
}


def normalize_text(value: str | None) -> str | None:
    if value is None:
        return None

    text = value.casefold().strip()
    if not text:
        return None

    text = re.sub(r"\bco\s*-\s*op\b", "coop", text)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\bco\s+op\b", "coop", text)
    text = re.sub(r"\bbusiness intelligence\b", "bi", text)
    text = re.sub(r"\bb\s+i\b", "bi", text)
    text = re.sub(r"\bdata analytics intern(?:ship)?\b", "data analyst intern", text)
    text = re.sub(r"\s+", " ", text).strip()

    return text or None


def canonicalize_url(url: str) -> str:
    raw_url = url.strip()
    if not raw_url:
        raise ValueError("Job URL is required.")

    parts = urlsplit(raw_url)
    if not parts.scheme or not parts.netloc:
        raise ValueError(f"Job URL must include a scheme and host: {url!r}")

    filtered_query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_parameter(key)
    ]

    path = parts.path.rstrip("/")
    canonical_parts = (
        parts.scheme.lower(),
        parts.netloc.lower(),
        path,
        urlencode(filtered_query, doseq=True),
        "",
    )
    return urlunsplit(canonical_parts)


def build_dedupe_hash(
    company_norm: str | None,
    title_norm: str,
    location_norm: str | None,
) -> str:
    key = f"{company_norm or ''}|{title_norm}|{location_norm or ''}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def clean_duplicate_company_suffix(title: str, company: str | None) -> str:
    """Remove a trailing duplicate company name from a parsed job title."""
    cleaned_title = re.sub(r"\s+", " ", str(title)).strip()
    cleaned_company = re.sub(r"\s+", " ", str(company or "")).strip()
    if not cleaned_title or not cleaned_company:
        return cleaned_title

    company_pattern = r"\s+".join(re.escape(part) for part in cleaned_company.split())
    patterns = [
        rf"\s*[-|:]\s*{company_pattern}\s*$",
        rf"\s+\bat\s+{company_pattern}\s*$",
    ]
    for pattern in patterns:
        updated = re.sub(pattern, "", cleaned_title, flags=re.IGNORECASE).strip()
        if updated != cleaned_title:
            return re.sub(r"\s*[-|:]\s*$", "", updated).strip()
    return cleaned_title


def normalize_job(raw_job: dict[str, Any]) -> JobNormalized:
    title = _required_string(raw_job, "title")
    url = _required_string(raw_job, "url")
    source = _required_string(raw_job, "source")

    company = _optional_string(raw_job.get("company"))
    title = clean_duplicate_company_suffix(title, company)
    location = _optional_string(raw_job.get("location"))
    source_query = _optional_string(raw_job.get("source_query"))
    description = _optional_string(raw_job.get("description"))
    date_posted = _optional_string(raw_job.get("date_posted"))

    title_norm = normalize_text(title)
    if title_norm is None:
        raise ValueError("Job title cannot be empty after normalization.")

    company_norm = normalize_text(company)
    location_norm = normalize_text(location)
    canonical_url = canonicalize_url(url)
    date_found = _coerce_datetime(raw_job.get("date_found"))

    return JobNormalized(
        title=title,
        company=company,
        location=location,
        url=url.strip(),
        canonical_url=canonical_url,
        source=source,
        source_query=source_query,
        description=description,
        date_posted=date_posted,
        date_found=date_found,
        title_norm=title_norm,
        company_norm=company_norm,
        location_norm=location_norm,
        dedupe_hash=build_dedupe_hash(company_norm, title_norm, location_norm),
    )


def _is_tracking_parameter(key: str) -> bool:
    normalized_key = key.casefold()
    return normalized_key.startswith("utm_") or normalized_key in TRACKING_PARAMETERS


def _required_string(raw_job: dict[str, Any], key: str) -> str:
    value = _optional_string(raw_job.get(key))
    if value is None:
        raise ValueError(f"Missing required job field: {key}")
    return value


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_datetime(value: Any) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(f"Invalid date_found value: {value!r}") from error
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    raise ValueError("date_found must be a datetime, ISO datetime string, or omitted.")
