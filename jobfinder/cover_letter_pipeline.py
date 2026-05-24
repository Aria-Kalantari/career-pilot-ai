from __future__ import annotations

from datetime import date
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
    OUTPUTS_DIR,
    clear_cover_letter_pdf_path,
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
    min_score: float | None = 6.0,
    include_maybe: bool = True,
    include_apply: bool = True,
    include_skips: bool = False,
    include_low_priority: bool = False,
    reasoning_effort: str | None = None,
    force: bool = False,
    clean_output: bool = False,
) -> dict[str, Any]:
    profile = load_profile(profile_id)
    cleanup_summary = None
    if clean_output:
        cleanup_summary = clean_cover_letter_output_dir(profile_id)

    candidates = get_ranked_jobs_for_cover_letters(
        profile_id=profile_id,
        session=session,
        limit=limit,
        min_score=min_score,
        include_maybe=include_maybe,
        include_apply=include_apply,
        include_skips=include_skips,
        include_low_priority=include_low_priority,
    )
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "total_candidates": len(candidates),
        "total_generated": 0,
        "total_regenerated": 0,
        "total_skipped_existing": 0,
        "total_errors": 0,
        "outputs": [],
        "errors": [],
    }
    if cleanup_summary is not None:
        summary["cleanup"] = cleanup_summary

    for job, match in candidates:
        try:
            if (match.apply_recommendation or "").casefold() == "skip":
                raise CoverLetterError("Skipped recommendation was not generated.")
            existing_tex_path = _existing_path(match.cover_letter_tex_path)
            if existing_tex_path is not None and not force:
                summary["total_skipped_existing"] += 1
                continue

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
                if force and match.cover_letter_pdf_path:
                    clear_cover_letter_pdf_path(match.id, session)
            summary["total_generated"] += 1
            if force and existing_tex_path is not None:
                summary["total_regenerated"] += 1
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
    min_score: float | None = 6.0,
    include_maybe: bool = True,
    include_apply: bool = True,
    include_skips: bool = False,
    include_low_priority: bool = False,
    reasoning_effort: str | None = None,
    force: bool = False,
    clean_output: bool = False,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: generate_cover_letters_for_profile(
            profile_id=profile_id,
            session=session,
            client=client,
            model=model,
            limit=limit_per_profile,
            min_score=min_score,
            include_maybe=include_maybe,
            include_apply=include_apply,
            include_skips=include_skips,
            include_low_priority=include_low_priority,
            reasoning_effort=reasoning_effort,
            force=force,
            clean_output=clean_output,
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
        "total_regenerated": sum(
            summary.get("total_regenerated", 0) for summary in profile_summaries.values()
        ),
        "total_skipped_existing": sum(
            summary.get("total_skipped_existing", 0) for summary in profile_summaries.values()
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
    force: bool = False,
    clean_output: bool = False,
) -> dict[str, Any]:
    cleanup_summary = None
    if clean_output:
        cleanup_summary = clean_cover_letter_output_dir(
            profile_id,
            remove_tex=False,
            remove_pdf=True,
            remove_aux=True,
        )
    candidates = _get_cover_letter_matches_for_pdf_compile(profile_id, session, limit)
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "compiler": compiler,
        "total_candidates": len(candidates),
        "total_compiled": 0,
        "total_recompiled": 0,
        "total_skipped_existing": 0,
        "total_errors": 0,
        "outputs": [],
        "errors": [],
    }
    if cleanup_summary is not None:
        summary["cleanup"] = cleanup_summary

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
            existing_pdf_path = _existing_path(match.cover_letter_pdf_path)
            if existing_pdf_path is not None and not force:
                summary["total_skipped_existing"] += 1
                continue

            pdf_path = compile_tex_to_pdf(tex_path, compiler=compiler, force=force)
            update_cover_letter_pdf_path(match.id, str(pdf_path), session)
            summary["total_compiled"] += 1
            if force and existing_pdf_path is not None:
                summary["total_recompiled"] += 1
            summary["outputs"].append(str(pdf_path))
        except (LatexCompilationError, OSError, ValueError) as error:
            summary["total_errors"] += 1
            summary["errors"].append(f"Match {match.id}: {error}")

    return summary


def compile_cover_letter_pdfs_for_all_profiles(
    session: Session,
    compiler: str = "pdflatex",
    limit_per_profile: int | None = None,
    force: bool = False,
    clean_output: bool = False,
) -> dict[str, Any]:
    profile_summaries = {
        profile_id: compile_cover_letter_pdfs_for_profile(
            profile_id=profile_id,
            session=session,
            compiler=compiler,
            limit=limit_per_profile,
            force=force,
            clean_output=clean_output,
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
        "total_recompiled": sum(
            summary.get("total_recompiled", 0) for summary in profile_summaries.values()
        ),
        "total_skipped_existing": sum(
            summary.get("total_skipped_existing", 0) for summary in profile_summaries.values()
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


def clean_cover_letter_output_dir(
    profile_id: str,
    remove_tex: bool = True,
    remove_pdf: bool = True,
    remove_aux: bool = True,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    allowed_extensions: set[str] = set()
    if remove_tex:
        allowed_extensions.add(".tex")
    if remove_pdf:
        allowed_extensions.add(".pdf")
    if remove_aux:
        allowed_extensions.update({".aux", ".log", ".out"})

    targets = _cover_letter_cleanup_targets(profile_id, output_dir)
    summary: dict[str, Any] = {
        "profile_id": profile_id,
        "cleaned_dir": str(targets[0]) if targets else "",
        "cleaned_dirs": [str(target) for target in targets],
        "files_removed": [],
        "errors": [],
    }

    for target in targets:
        try:
            if not _is_safe_cover_letter_profile_dir(target, profile_id):
                raise ValueError(f"Refusing to clean unexpected cover-letter path: {target}")
            target.mkdir(parents=True, exist_ok=True)
            for path in target.iterdir():
                if not path.is_file():
                    continue
                if path.suffix.casefold() not in allowed_extensions:
                    continue
                path.unlink()
                summary["files_removed"].append(str(path))
        except (OSError, ValueError) as error:
            summary["errors"].append(f"{target}: {error}")

    return summary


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


def _existing_path(value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    return path if path.is_file() else None


def _cover_letter_cleanup_targets(profile_id: str, output_dir: Path | None) -> list[Path]:
    if output_dir is None:
        today_dir = OUTPUTS_DIR / date.today().strftime("%Y-%m-%d") / "cover_letters"
        latest_dir = OUTPUTS_DIR / "latest" / "cover_letters"
        return [today_dir / profile_id, latest_dir / profile_id]

    root = Path(output_dir)
    if root.name == profile_id and root.parent.name == "cover_letters":
        return [root]
    if root.name == "cover_letters":
        return [root / profile_id]
    return [root / "cover_letters" / profile_id]


def _is_safe_cover_letter_profile_dir(path: Path, profile_id: str) -> bool:
    return path.name == profile_id and path.parent.name == "cover_letters"
