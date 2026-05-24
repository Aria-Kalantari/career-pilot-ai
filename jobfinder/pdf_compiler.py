from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class LatexCompilerNotFoundError(RuntimeError):
    """Raised when no usable LaTeX compiler can be found."""


class LatexCompilationError(RuntimeError):
    """Raised when LaTeX compilation fails."""


def find_latex_compiler(preferred: str = "pdflatex") -> str | None:
    return shutil.which(preferred)


def compile_tex_to_pdf(
    tex_path: Path,
    compiler: str = "pdflatex",
    output_dir: Path | None = None,
    timeout_seconds: int = 60,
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
        raise LatexCompilationError(
            f"LaTeX compilation timed out for {tex_path} after {timeout_seconds} seconds."
        ) from error

    if completed.returncode != 0:
        raise LatexCompilationError(
            _format_compilation_error(tex_path, completed.returncode, completed.stdout, completed.stderr)
        )

    if not pdf_path.exists():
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


def _clean_auxiliary_files(output_dir: Path, stem: str) -> None:
    for suffix in (".aux", ".log", ".out"):
        aux_path = output_dir / f"{stem}{suffix}"
        if aux_path.exists():
            aux_path.unlink()
