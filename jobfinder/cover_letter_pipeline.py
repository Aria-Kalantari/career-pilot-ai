from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobfinder.ai.cover_letter_generator import (
    CoverLetterError,
    generate_cover_letter_for_match,
)
from jobfinder.cover_letters import write_cover_letter_tex
from jobfinder.db import (
    JobProfileMatch,
    get_ranked_jobs_for_cover_letters,
    update_cover_letter_pdf_path,
    update_cover_letter_tex_path,
)
from jobfinder.pdf_compiler import (
    LatexCompilationError,
    LatexCompilerNotFoundError,
    compile_tex_to_pdf,
    find_latex_compiler,
)
from jobfinder.profiles import list_profile_ids, load_profile


def generate_cover_letters_for_profile(
    profile_id: str,
    session: Session,
    client: Any,
    model: str,
    limit: int = 5,
    min_score: float | None = None,
    include_maybe: bool = True,
    include_apply: bool = True,
    include_skips: bool = False,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile = load_profile(profile_id)
    candidates = get_ranked_jobs_for_cover_letters(
        profile_id=profile_id,
        session=session,
        limit=limit,
        min_score=min_score,
        include_maybe=include_maybe,
        include_apply=include_apply,
        include_skips=include_skips,
    )
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "total_candidates": len(candidates),
        "total_generated": 0,
        "total_errors": 0,
        "outputs": [],
        "errors": [],
    }

    for job, match in candidates:
        try:
            if (match.apply_recommendation or "").casefold() == "skip":
                raise CoverLetterError("Skipped recommendation was not generated.")
            with session.begin_nested():
                cover = generate_cover_letter_for_match(
                    job,
                    profile,
                    match,
                    client,
                    model,
                    reasoning_effort=reasoning_effort,
                )
                tex_path = write_cover_letter_tex(
                    profile_id=profile_id,
                    job_id=job.id,
                    profile=profile,
                    job=job,
                    cover=cover,
                )
                update_cover_letter_tex_path(match.id, str(tex_path), session)
            summary["total_generated"] += 1
            summary["outputs"].append(str(tex_path))
        except (CoverLetterError, Exception) as error:
            summary["total_errors"] += 1
            summary["errors"].append(f"Job {job.id}: {error}")

    return summary


def generate_cover_letters_for_all_profiles(
    session: Session,
    client: Any,
    model: str,
    limit_per_profile: int = 5,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: generate_cover_letters_for_profile(
            profile_id=profile_id,
            session=session,
            client=client,
            model=model,
            limit=limit_per_profile,
            reasoning_effort=reasoning_effort,
        )
        for profile_id in list_profile_ids()
    }

    return {
        "model": model,
        "reasoning_effort": reasoning_effort,
        "limit_per_profile": limit_per_profile,
        "profiles": profile_summaries,
        "total_candidates": sum(
            summary["total_candidates"] for summary in profile_summaries.values()
        ),
        "total_generated": sum(
            summary["total_generated"] for summary in profile_summaries.values()
        ),
        "total_errors": sum(summary["total_errors"] for summary in profile_summaries.values()),
        "outputs": [
            output
            for summary in profile_summaries.values()
            for output in summary.get("outputs", [])
        ],
    }


def compile_cover_letter_pdfs_for_profile(
    profile_id: str,
    session: Session,
    compiler: str = "pdflatex",
    limit: int | None = None,
) -> dict[str, Any]:
    candidates = _get_cover_letter_matches_for_pdf_compile(profile_id, session, limit)
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "compiler": compiler,
        "total_candidates": len(candidates),
        "total_compiled": 0,
        "total_errors": 0,
        "outputs": [],
        "errors": [],
    }

    if not candidates:
        return summary
    if find_latex_compiler(compiler) is None:
        raise LatexCompilerNotFoundError(
            "No LaTeX compiler found. Install MiKTeX or TeX Live, or pass --compiler."
        )

    for match in candidates:
        tex_path = Path(match.cover_letter_tex_path or "")
        try:
            if not tex_path.is_file():
                raise LatexCompilationError(f"LaTeX source file does not exist: {tex_path}")

            pdf_path = compile_tex_to_pdf(tex_path, compiler=compiler)
            update_cover_letter_pdf_path(match.id, str(pdf_path), session)
            summary["total_compiled"] += 1
            summary["outputs"].append(str(pdf_path))
        except (LatexCompilationError, OSError, ValueError) as error:
            summary["total_errors"] += 1
            summary["errors"].append(f"Match {match.id}: {error}")

    return summary


def compile_cover_letter_pdfs_for_all_profiles(
    session: Session,
    compiler: str = "pdflatex",
    limit_per_profile: int | None = None,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: compile_cover_letter_pdfs_for_profile(
            profile_id=profile_id,
            session=session,
            compiler=compiler,
            limit=limit_per_profile,
        )
        for profile_id in list_profile_ids()
    }

    return {
        "compiler": compiler,
        "limit_per_profile": limit_per_profile,
        "profiles": profile_summaries,
        "total_candidates": sum(
            summary["total_candidates"] for summary in profile_summaries.values()
        ),
        "total_compiled": sum(
            summary["total_compiled"] for summary in profile_summaries.values()
        ),
        "total_errors": sum(summary["total_errors"] for summary in profile_summaries.values()),
        "outputs": [
            output
            for summary in profile_summaries.values()
            for output in summary.get("outputs", [])
        ],
        "errors": [
            error
            for summary in profile_summaries.values()
            for error in summary.get("errors", [])
        ],
    }


def _get_cover_letter_matches_for_pdf_compile(
    profile_id: str,
    session: Session,
    limit: int | None,
) -> list[JobProfileMatch]:
    statement = (
        select(JobProfileMatch)
        .where(JobProfileMatch.profile_id == profile_id)
        .where(JobProfileMatch.cover_letter_tex_path.is_not(None))
    )
    matches = [
        match
        for match in session.scalars(statement)
        if (match.apply_recommendation or "").casefold() != "skip"
    ]
    matches.sort(key=_pdf_compile_sort_key)
    if limit is not None:
        return matches[:limit]
    return matches


def _pdf_compile_sort_key(match: JobProfileMatch) -> tuple[float, int, int]:
    priority = {"high": 3, "medium": 2, "low": 1}
    return (
        -float(match.final_fit_score if match.final_fit_score is not None else -1),
        -priority.get(match.priority or "", 0),
        match.id,
    )
