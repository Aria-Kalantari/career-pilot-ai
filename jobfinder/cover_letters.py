from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from jobfinder.db import OUTPUTS_DIR


LATEX_ESCAPE_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

SALUTATION_PATTERN = re.compile(
    r"^\s*(?:(?:Dear\s+Hiring\s+Team|Dear\s+Recruiter|To\s+Whom\s+It\s+May\s+Concern)"
    r"\s*[,:\-]?|(?:Hello|Hi)\s*[,:\-])\s*",
    re.IGNORECASE,
)


def escape_latex(text: str) -> str:
    return "".join(LATEX_ESCAPE_MAP.get(character, character) for character in str(text))


def slugify_filename(value: str, max_length: int = 60) -> str:
    slug = str(value).casefold().strip()
    slug = re.sub(r"\s+", "-", slug)
    slug = re.sub(r"[^a-z0-9._-]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-._")
    return (slug or "item")[:max_length].rstrip("-._") or "item"


def strip_salutation(text: str) -> str:
    """Remove accidental leading greetings; the LaTeX template owns the salutation."""
    return SALUTATION_PATTERN.sub("", str(text), count=1).strip()


def render_cover_letter_tex(
    profile: dict[str, Any],
    job: object | dict[str, Any],
    cover: dict[str, Any],
) -> str:
    company = _job_field(job, "company") or "Hiring Team"
    title = _job_field(job, "title") or "Role"
    candidate_name = _candidate_name(profile)
    generated_date = date.today().strftime("%B %d, %Y")
    paragraphs = [
        cover.get("opening"),
        cover.get("body_paragraph_1"),
        cover.get("body_paragraph_2"),
        cover.get("body_paragraph_3"),
        cover.get("closing"),
    ]
    cleaned_paragraphs = []
    for paragraph in paragraphs:
        if not paragraph:
            continue
        cleaned = strip_salutation(str(paragraph))
        if cleaned:
            cleaned_paragraphs.append(escape_latex(cleaned))
    body = "\n\n".join(cleaned_paragraphs)
    escaped_candidate_name = escape_latex(candidate_name)
    escaped_company = escape_latex(str(company))
    escaped_title = escape_latex(str(title))
    escaped_date = escape_latex(generated_date)

    return "\n".join(
        [
            r"\documentclass[10.5pt]{article}",
            r"\usepackage[T1]{fontenc}",
            r"\usepackage{lmodern}",
            r"\usepackage[margin=0.78in]{geometry}",
            r"\usepackage[hidelinks]{hyperref}",
            r"\usepackage{xcolor}",
            r"\usepackage{parskip}",
            r"\usepackage{microtype}",
            r"\definecolor{accent}{HTML}{1F4E79}",
            r"\pagestyle{empty}",
            r"\setlength{\parindent}{0pt}",
            r"\setlength{\parskip}{0.65em}",
            r"\begin{document}",
            r"\raggedright",
            "",
            rf"{{\fontsize{{18}}{{21}}\selectfont\bfseries {escaped_candidate_name}}}\par",
            r"\vspace{0.25em}",
            r"{\color{accent}\rule{\textwidth}{0.6pt}}",
            "",
            r"\vspace{0.65em}",
            "",
            rf"\textbf{{Target Role:}} {escaped_title}\hfill \textbf{{Date:}} {escaped_date}\\",
            rf"\textbf{{Company:}} {escaped_company}",
            "",
            r"\vspace{1.1em}",
            "",
            "Dear Hiring Team,",
            "",
            body,
            "",
            r"\vspace{1em}",
            "",
            r"Sincerely,\\",
            escaped_candidate_name,
            "",
            r"\end{document}",
            "",
        ]
    )


def write_cover_letter_tex(
    profile_id: str,
    job_id: int,
    profile: dict[str, Any],
    job: object | dict[str, Any],
    cover: dict[str, Any],
    output_dir: Path | None = None,
) -> Path:
    dated_dir = output_dir or OUTPUTS_DIR / date.today().strftime("%Y-%m-%d") / "cover_letters"
    profile_dir = dated_dir / profile_id
    profile_dir.mkdir(parents=True, exist_ok=True)

    company_slug = slugify_filename(_job_field(job, "company") or "company", max_length=20)
    title_slug = slugify_filename(_job_field(job, "title") or "role", max_length=30)
    profile_slug = slugify_filename(profile_id, max_length=30)
    filename = f"{profile_slug}_{job_id}_{company_slug}_{title_slug}.tex"
    output_path = profile_dir / filename
    output_path.write_text(render_cover_letter_tex(profile, job, cover), encoding="utf-8")
    return output_path


def _candidate_name(profile: dict[str, Any]) -> str:
    resume_data = profile.get("resume_data") if isinstance(profile, dict) else {}
    if isinstance(resume_data, dict):
        for key in ("candidate_name", "name"):
            value = resume_data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    value = profile.get("candidate_name") if isinstance(profile, dict) else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    candidate_profile = profile.get("candidate_profile", "") if isinstance(profile, dict) else ""
    if "Arya Kalantari" in str(candidate_profile):
        return "Arya Kalantari"
    return "Candidate"


def _job_field(job: object | dict[str, Any], field_name: str) -> str | None:
    value = job.get(field_name) if isinstance(job, dict) else getattr(job, field_name, None)
    if value is None:
        return None
    text = str(value).strip()
    return text or None
