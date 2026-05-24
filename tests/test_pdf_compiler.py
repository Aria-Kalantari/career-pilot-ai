from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from jobfinder.pdf_compiler import (
    LOCKED_PDF_MESSAGE,
    LatexCompilationError,
    LatexCompilerNotFoundError,
    compile_tex_to_pdf,
    find_latex_compiler,
)


def test_find_latex_compiler_returns_path_when_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda preferred: f"C:/tex/{preferred}.exe")

    assert find_latex_compiler("pdflatex") == "C:/tex/pdflatex.exe"


def test_find_latex_compiler_returns_none_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _preferred: None)

    assert find_latex_compiler("pdflatex") is None


def test_compile_tex_to_pdf_calls_subprocess_with_argument_list(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover letter.tex"
    tex_path.write_text(r"\documentclass{article}\begin{document}Hi\end{document}")
    captured: dict = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        (tmp_path / "cover letter.pdf").write_text("pdf")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("shutil.which", lambda _preferred: "C:/MiKTeX/pdflatex.exe")
    monkeypatch.setattr("subprocess.run", fake_run)

    pdf_path = compile_tex_to_pdf(tex_path)

    assert pdf_path == tmp_path / "cover letter.pdf"
    assert captured["args"][0] == "C:/MiKTeX/pdflatex.exe"
    assert "-interaction=nonstopmode" in captured["args"]
    assert "-halt-on-error" in captured["args"]
    assert "-output-directory" in captured["args"]
    assert str(tex_path.resolve()) in captured["args"]
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["cwd"] == tex_path.resolve().parent


def test_compile_tex_to_pdf_supports_spaces_in_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    cover_dir = tmp_path / "cover letters"
    cover_dir.mkdir()
    tex_path = cover_dir / "data analyst cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        (cover_dir / "data analyst cover.pdf").write_text("pdf")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    assert compile_tex_to_pdf(tex_path) == cover_dir / "data analyst cover.pdf"


def test_compile_tex_to_pdf_succeeds_with_miktex_update_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        (tmp_path / "cover.pdf").write_text("pdf")
        return SimpleNamespace(
            returncode=0,
            stdout="major issue: So far, you have not checked for MiKTeX updates.",
            stderr="",
        )

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    assert compile_tex_to_pdf(tex_path) == tmp_path / "cover.pdf"


def test_compile_tex_to_pdf_raises_when_compiler_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")
    monkeypatch.setattr("shutil.which", lambda _preferred: None)

    with pytest.raises(LatexCompilerNotFoundError, match="No LaTeX compiler found"):
        compile_tex_to_pdf(tex_path)


def test_compile_tex_to_pdf_raises_on_nonzero_return_code(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        return SimpleNamespace(returncode=1, stdout="bad latex", stderr="fatal")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    with pytest.raises(LatexCompilationError, match="Return code: 1") as error:
        compile_tex_to_pdf(tex_path)

    assert str(tex_path.resolve()) in str(error.value)
    assert "bad latex" in str(error.value)
    assert "fatal" in str(error.value)


def test_compile_tex_to_pdf_raises_clear_error_for_locked_pdf(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        for suffix in (".aux", ".log", ".out"):
            (tmp_path / f"cover{suffix}").write_text("aux")
        return SimpleNamespace(
            returncode=1,
            stdout="! I can't write on file `cover.pdf'.\nPlease type another file name for output.\nEmergency stop.",
            stderr="",
        )

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    with pytest.raises(LatexCompilationError, match="Could not overwrite PDF") as error:
        compile_tex_to_pdf(tex_path)

    assert LOCKED_PDF_MESSAGE in str(error.value)
    assert not (tmp_path / "cover.aux").exists()
    assert not (tmp_path / "cover.log").exists()
    assert not (tmp_path / "cover.out").exists()


def test_compile_tex_to_pdf_force_removes_existing_pdf_before_pdflatex(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    pdf_path = tmp_path / "cover.pdf"
    tex_path.write_text("content")
    pdf_path.write_text("old pdf")

    def fake_run(_args, **_kwargs):
        assert not pdf_path.exists()
        pdf_path.write_text("new pdf")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    assert compile_tex_to_pdf(tex_path, force=True) == pdf_path
    assert pdf_path.read_text(encoding="utf-8") == "new pdf"


def test_compile_tex_to_pdf_force_permission_error_becomes_clean_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    pdf_path = tmp_path / "cover.pdf"
    tex_path.write_text("content")
    pdf_path.write_text("old pdf")
    original_unlink = Path.unlink

    def fake_unlink(self: Path, *args, **kwargs):
        if self == pdf_path.resolve():
            raise PermissionError("locked")
        return original_unlink(self, *args, **kwargs)

    def fake_run(_args, **_kwargs):
        pytest.fail("pdflatex should not run when existing PDF cannot be removed")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("pathlib.Path.unlink", fake_unlink)
    monkeypatch.setattr("subprocess.run", fake_run)

    with pytest.raises(LatexCompilationError, match="Could not overwrite PDF") as error:
        compile_tex_to_pdf(tex_path, force=True)

    assert LOCKED_PDF_MESSAGE in str(error.value)
    assert pdf_path.exists()


def test_compile_tex_to_pdf_cleans_auxiliary_files_after_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        for suffix in (".aux", ".log", ".out"):
            (tmp_path / f"cover{suffix}").write_text("aux")
        return SimpleNamespace(returncode=1, stdout="bad latex", stderr="")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    with pytest.raises(LatexCompilationError):
        compile_tex_to_pdf(tex_path)

    assert not (tmp_path / "cover.aux").exists()
    assert not (tmp_path / "cover.log").exists()
    assert not (tmp_path / "cover.out").exists()


def test_compile_tex_to_pdf_raises_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="pdflatex", timeout=1)

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    with pytest.raises(LatexCompilationError, match="timed out"):
        compile_tex_to_pdf(tex_path, timeout_seconds=1)


def test_compile_tex_to_pdf_cleans_auxiliary_files_after_success(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tex_path = tmp_path / "cover.tex"
    tex_path.write_text("content")

    def fake_run(_args, **_kwargs):
        (tmp_path / "cover.pdf").write_text("pdf")
        for suffix in (".aux", ".log", ".out"):
            (tmp_path / f"cover{suffix}").write_text("aux")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("shutil.which", lambda _preferred: "pdflatex")
    monkeypatch.setattr("subprocess.run", fake_run)

    compile_tex_to_pdf(tex_path)

    assert (tmp_path / "cover.pdf").exists()
    assert not (tmp_path / "cover.aux").exists()
    assert not (tmp_path / "cover.log").exists()
    assert not (tmp_path / "cover.out").exists()
