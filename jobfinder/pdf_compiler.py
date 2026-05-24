from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class LatexCompilerNotFoundError(RuntimeError):
    """Raised when no usable LaTeX compiler can be found."""


class LatexCompilationError(RuntimeError):
    """Raised when LaTeX compilation fails."""


LOCKED_PDF_MESSAGE = (
    "Could not overwrite PDF. Close the PDF in Adobe Acrobat, disable Explorer preview, "
    "or rerun with the PDF closed."
)


def find_latex_compiler(preferred: str = "pdflatex") -> str | None:
    return shutil.which(preferred)


def compile_tex_to_pdf(
    tex_path: Path,
    compiler: str = "pdflatex",
    output_dir: Path | None = None,
    timeout_seconds: int = 60,
    force: bool = False,
) -> Path:
    tex_path = Path(tex_path).resolve()
    if tex_path.suffix.casefold() != ".tex":
        raise ValueError(f"Expected a .tex file, got: {tex_path}")
    if not tex_path.exists():
        raise LatexCompilationError(f"LaTeX source file does not exist: {tex_path}")

    compiler_path = find_latex_compiler(compiler)
    if compiler_path is None:
        raise LatexCompilerNotFoundError(
            "No LaTeX compiler found. Install MiKTeX or TeX Live, or pass --compiler."
        )

    output_dir = (output_dir or tex_path.parent).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / f"{tex_path.stem}.pdf"
    if force and pdf_path.exists():
        _remove_existing_pdf_for_force(pdf_path)

    command = [
        compiler_path,
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-output-directory",
        str(output_dir),
        str(tex_path),
    ]

    try:
        completed = subprocess.run(
            command,
            cwd=tex_path.parent,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
        )
    except subprocess.TimeoutExpired as error:
        _clean_auxiliary_files(output_dir, tex_path.stem)
        raise LatexCompilationError(
            f"LaTeX compilation timed out for {tex_path} after {timeout_seconds} seconds."
        ) from error

    if completed.returncode != 0:
        _clean_auxiliary_files(output_dir, tex_path.stem)
        if _looks_like_locked_pdf_output(completed.stdout, completed.stderr):
            raise LatexCompilationError(
                _format_compilation_error(
                    tex_path,
                    completed.returncode,
                    completed.stdout,
                    completed.stderr,
                    extra=f"{LOCKED_PDF_MESSAGE}\nTarget PDF: {pdf_path}",
                )
            )
        raise LatexCompilationError(
            _format_compilation_error(tex_path, completed.returncode, completed.stdout, completed.stderr)
        )

    if not pdf_path.exists():
        _clean_auxiliary_files(output_dir, tex_path.stem)
        raise LatexCompilationError(
            _format_compilation_error(
                tex_path,
                completed.returncode,
                completed.stdout,
                completed.stderr,
                extra=f"Expected PDF was not produced: {pdf_path}",
            )
        )

    _clean_auxiliary_files(output_dir, tex_path.stem)
    return pdf_path


def _format_compilation_error(
    tex_path: Path,
    returncode: int,
    stdout: str | None,
    stderr: str | None,
    extra: str | None = None,
) -> str:
    parts = [
        f"LaTeX compilation failed for {tex_path}",
        f"Return code: {returncode}",
    ]
    if extra:
        parts.append(extra)
    if stdout:
        parts.append(f"stdout: {_excerpt(stdout)}")
    if stderr:
        parts.append(f"stderr: {_excerpt(stderr)}")
    return "\n".join(parts)


def _excerpt(value: str, max_chars: int = 1200) -> str:
    text = value.strip()
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}..."


def _remove_existing_pdf_for_force(pdf_path: Path) -> None:
    try:
        pdf_path.unlink()
    except PermissionError as error:
        raise LatexCompilationError(
            f"{LOCKED_PDF_MESSAGE}\nTarget PDF: {pdf_path}"
        ) from error
    except OSError as error:
        raise LatexCompilationError(
            f"Could not remove existing PDF before recompiling: {pdf_path}\n{error}"
        ) from error


def _looks_like_locked_pdf_output(stdout: str | None, stderr: str | None) -> bool:
    output = f"{stdout or ''}\n{stderr or ''}".casefold()
    locked_patterns = [
        "i can't write on file",
        "please type another file name for output",
        "emergency stop",
    ]
    return any(pattern in output for pattern in locked_patterns)


def _clean_auxiliary_files(output_dir: Path, stem: str) -> None:
    for suffix in (".aux", ".log", ".out"):
        aux_path = output_dir / f"{stem}{suffix}"
        if aux_path.exists():
            try:
                aux_path.unlink()
            except OSError:
                pass
