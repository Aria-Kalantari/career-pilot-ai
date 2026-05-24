from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from jobfinder.cover_letters import (
    escape_latex,
    render_cover_letter_tex,
    slugify_filename,
    strip_salutation,
    write_cover_letter_tex,
)


def test_escape_latex_escapes_special_characters_without_double_escaping() -> None:
    escaped = escape_latex(r"A&B 50% $x_1$ {ok} ~ ^ C:\Users")

    assert r"A\&B" in escaped
    assert r"50\%" in escaped
    assert r"\$x\_1\$" in escaped
    assert r"\{ok\}" in escaped
    assert r"\textasciitilde{}" in escaped
    assert r"\textasciicircum{}" in escaped
    assert r"C:\textbackslash{}Users" in escaped
    assert r"\textbackslash\{\}" not in escaped


def test_slugify_filename_is_windows_safe_and_capped() -> None:
    slug = slugify_filename("Very Long Company / Role: Analytics & BI Intern!!!", max_length=20)

    assert slug == "very-long-company-ro"
    assert len(slug) <= 20
    assert "/" not in slug
    assert ":" not in slug


def test_strip_salutation_removes_known_leading_greetings() -> None:
    assert strip_salutation("Dear Hiring Team, I am writing to apply.") == (
        "I am writing to apply."
    )
    assert strip_salutation("Dear Recruiter,\n\nI am writing to apply.") == (
        "I am writing to apply."
    )
    assert strip_salutation("To Whom It May Concern, Please consider me.") == (
        "Please consider me."
    )
    assert strip_salutation("Hello, I am applying.") == "I am applying."
    assert strip_salutation("Hi, I am applying.") == "I am applying."
    assert strip_salutation("I am applying.") == "I am applying."


def test_render_cover_letter_tex_escapes_content_and_has_latex_structure() -> None:
    tex = render_cover_letter_tex(
        _profile(),
        {
            "company": "A&B Analytics",
            "title": "Data_Analyst #1",
        },
        _cover(),
    )

    assert r"\documentclass[10.5pt]{article}" in tex
    assert r"\usepackage[T1]{fontenc}" in tex
    assert r"\usepackage{lmodern}" in tex
    assert r"\usepackage[margin=0.78in]{geometry}" in tex
    assert r"\usepackage{xcolor}" in tex
    assert r"\usepackage{parskip}" in tex
    assert r"\usepackage{microtype}" in tex
    assert r"\pagestyle{empty}" in tex
    assert r"\definecolor{accent}{HTML}{1F4E79}" in tex
    assert r"\raggedright" in tex
    assert r"{\fontsize{18}{21}\selectfont\bfseries Arya Kalantari}" in tex
    assert r"\rule{\textwidth}{0.6pt}" in tex
    assert r"\textbf{Target Role:} Data\_Analyst \#1" in tex
    assert r"\textbf{Company:} A\&B Analytics" in tex
    assert r"I used Python \& SQL on analytics projects." in tex
    assert "Dear Hiring Team," in tex
    assert tex.count("Dear Hiring Team") == 1
    assert r"\opening{" not in tex
    assert "```" not in tex
    assert r"Sincerely,\\" in tex
    assert "Arya Kalantari" in tex


def test_render_cover_letter_tex_avoids_external_assets_fonts_and_icons() -> None:
    tex = render_cover_letter_tex(
        _profile(),
        {"company": "Acme", "title": "Data Analyst Intern"},
        _cover(),
    )

    forbidden_dependencies = [
        "includegraphics",
        "graphicx",
        "fontspec",
        "fontawesome",
        "tikz",
        "usetikzlibrary",
    ]
    for dependency in forbidden_dependencies:
        assert dependency not in tex


def test_render_cover_letter_tex_strips_duplicate_greeting_from_opening() -> None:
    cover = _cover()
    cover["opening"] = "Dear Hiring Team, I am writing to apply."
    cover["body_paragraph_1"] = "Hi, I used Python and SQL on analytics projects."

    tex = render_cover_letter_tex(
        _profile(),
        {
            "company": "PrizePicks",
            "title": "Business Intelligence Intern - Fall 2026",
        },
        cover,
    )

    assert tex.count("Dear Hiring Team") == 1
    assert r"\opening{Dear Hiring Team,}" not in tex
    assert "Dear Hiring Team, I am writing" not in tex
    assert "Hi, I used Python" not in tex
    assert "\\opening{Dear Hiring Team,}\n\nDear Hiring Team," not in tex
    assert "I am writing to apply." in tex
    assert "I used Python and SQL on analytics projects." in tex


def test_write_cover_letter_tex_uses_short_filename(tmp_path: Path) -> None:
    job = SimpleNamespace(
        company="Very Long Company Name With Unsafe / Characters",
        title="Business Intelligence Intern Fall Twenty Twenty Six Remote Analytics",
    )

    output_path = write_cover_letter_tex(
        profile_id="data_analyst",
        job_id=123,
        profile=_profile(),
        job=job,
        cover=_cover(),
        output_dir=tmp_path / "cover_letters",
    )

    assert output_path.exists()
    assert output_path.name.startswith("data_analyst_123_")
    assert len(output_path.name) < 100
    assert output_path.suffix == ".tex"


def _profile() -> dict:
    return {
        "candidate_profile": "Arya Kalantari is targeting data analyst roles.",
        "resume_data": {},
    }


def _cover() -> dict:
    return {
        "opening": "I am applying for the role.",
        "body_paragraph_1": "I used Python & SQL on analytics projects.",
        "body_paragraph_2": "My projects connect to reporting and data quality.",
        "body_paragraph_3": "I can start hybrid work after August 20, 2026.",
        "closing": "Thank you for your consideration.",
    }
