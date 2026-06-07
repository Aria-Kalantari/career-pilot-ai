# Career Pilot AI

**An end-to-end Python pipeline that discovers, deduplicates, filters, ranks, and writes application materials for job and internship postings — with LLM-assisted ranking guarded by structured outputs and deterministic consistency checks.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-d71f00)
![SQLite](https://img.shields.io/badge/SQLite-local%20store-003B57?logo=sqlite&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-e92063?logo=pydantic&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-structured%20outputs-412991?logo=openai&logoColor=white)
![Typer](https://img.shields.io/badge/CLI-Typer-009688)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)

> Career Pilot AI is the tool I actually use to run my own job search. It turns a noisy, multi-source flood of postings into a short, ranked, action-ready shortlist — and drafts a tailored cover letter for each strong match.

---

## Why this project

Job hunting at scale is a data problem: the same role appears on several sites, most postings are irrelevant or location-mismatched, and manually judging fit for dozens of listings a day is slow and inconsistent. Career Pilot AI treats the search as a reproducible **collect → normalize → deduplicate → filter → rank → report → draft** pipeline, so every run is auditable and the output is a small set of *reviewable* recommendations rather than a raw dump.

It is built to be honest and safe by design: it never auto-applies, never logs into or scrapes gated sites, and never fabricates qualifications.

---

## What it does

- **Collects** postings from three independent sources behind a common collector interface: manually exported **Handshake CSVs**, **SerpAPI Google Jobs**, and **public LinkedIn `/jobs/view/` URLs** discovered via SerpAPI Google Search (public snippets only — no scraping or login).
- **Normalizes** every record into a single immutable schema with a **canonical URL** and a deterministic **dedupe hash**, so the same job from different sources collapses to one row.
- **Deduplicates** both by canonical URL and by a company / title / location hash.
- **Filters** for eligibility and a configurable **location policy** (U.S.-remote accepted broadly; hybrid/on-site restricted to the DFW/Texas metro via city + metro keyword matching).
- **Ranks** eligible jobs per candidate profile with the OpenAI API using **structured outputs**, then applies a **consistency check** that stores the model's raw score (`base_fit_score`) alongside a validated `final_fit_score`, capping "skip" recommendations so they can't surface as top jobs.
- **Reports** to dated, reproducible artifacts: `jobs.csv`, a strict action-oriented `top_jobs.md`, a `near_misses.md` review queue, and a `run_summary.json`.
- **Drafts cover letters** for ranked jobs: the model returns *structured* cover-letter content (never raw LaTeX), Python wraps it in a safe LaTeX template with escaped special characters, and a local `pdflatex` step compiles it to PDF.

---

## Architecture

```text
                 ┌─────────────────────────── collectors/ ───────────────────────────┐
  Handshake CSV ─┤ handshake_csv.py   serpapi_google_jobs.py   serpapi_web_search.py  │
                 └───────────────────────────────┬───────────────────────────────────┘
                                                 ▼
                       normalize.py  ──►  JobNormalized (frozen dataclass)
                       (canonical_url + dedupe_hash, *_norm fields)
                                                 ▼
                            db.py  ──►  SQLite via SQLAlchemy 2.0 ORM
                        (raw storage + dedup by canonical URL / company·title·location)
                                                 ▼
                        filtering.py + location.py  ──►  eligibility + location policy
                                                 ▼
                 ai/ranker.py + ai/schemas.py (Pydantic v2, extra="forbid")
                 OpenAI structured output ──► RankingResult ──► base vs final fit score
                                                 ▼
              exporters/  ──►  jobs.csv · top_jobs.md · near_misses.md · run_summary.json
                                                 ▼
        ai/cover_letter_generator.py ─► structured content ─► LaTeX template ─► pdf_compiler.py
```

The whole flow is wired into a single orchestrator and exposed as a one-command daily run.

---

## Tech stack

| Layer | Tools |
|---|---|
| Language | Python 3.11+ |
| CLI | Typer + Rich |
| Storage / ORM | SQLite + SQLAlchemy 2.0 |
| Validation / schemas | Pydantic v2 (structured LLM output, `extra="forbid"`) |
| LLM | OpenAI API (structured outputs; default `gpt-4o-mini`; configurable reasoning effort) |
| Discovery | SerpAPI (Google Jobs + Google Search), `httpx`, `tenacity` retries |
| Config | YAML (`config/sources.yaml`, per-profile `search_queries.yaml`), `.env` via `python-dotenv` |
| Docs / output | Markdown + CSV + JSON; LaTeX → PDF cover letters (`pdflatex`) |
| Testing | pytest (30+ test modules) |

---

## Key engineering details

- **Multi-profile by design.** Each profile lives in `profile/<id>/` with `candidate_profile.md`, `resume_data.json`, and `search_queries.yaml`, so one engine can run independent searches (e.g. `data_analyst`, `data_science`, `ml_ai_eval`) reproducibly. Queries are capped at **25 unique queries per profile/source**.
- **Immutable, hashable records.** `JobNormalized` is a `frozen`, `slots` dataclass carrying both display and normalized fields plus the dedupe hash — duplicates are impossible to insert by construction.
- **Guarded LLM ranking.** Ranking output is constrained to a Pydantic schema (`fit_score` 1–10, `apply_recommendation`, `priority`, `matched_skills`, `missing_requirements`, `resume_keywords_to_emphasize`, `cover_letter_angle`, location flags, `degree_warning`, `warnings`). A second pass reconciles `base_fit_score` vs `final_fit_score` so a single noisy model call can't promote a weak job.
- **Source-quality controls.** Only individual `linkedin.com/jobs/view/` URLs survive; generic search/category pages are rejected before normalization, and snippet-only results are treated as lower confidence than full ATS/company postings.
- **Resilient I/O.** External calls use `httpx` with `tenacity` retry/backoff and validate required API keys and the LaTeX toolchain *before* expensive collection or ranking begins.
- **Reproducible outputs.** Every run writes to both a dated folder (`outputs/YYYY-MM-DD/`) and `outputs/latest/`.

---

## Project structure

```text
career-pilot-ai/
├── jobfinder/
│   ├── collectors/      # handshake_csv, serpapi_google_jobs, serpapi_web_search
│   ├── ai/              # openai_client, ranker, schemas (Pydantic), prompts, cover_letter_generator
│   ├── exporters/       # csv_exporter, markdown_exporter
│   ├── normalize.py     # canonical URL + dedupe hashing
│   ├── db.py            # SQLAlchemy models + dedup logic
│   ├── filtering.py     # eligibility + keyword rules
│   ├── location.py      # U.S.-remote vs DFW/Texas policy
│   ├── orchestrator.py  # full collect→rank→export→cover pipeline
│   ├── pdf_compiler.py  # pdflatex compilation
│   └── cli.py           # Typer entry point
├── tests/               # 30+ pytest modules
├── config/sources.yaml
├── examples/            # sample Handshake export
└── pyproject.toml
```

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate     # (PowerShell: .\.venv\Scripts\Activate.ps1)
python -m pip install -e ".[dev]"
python -m jobfinder db init                           # create local SQLite store
```

Local smoke test (no API key required):

```bash
cp examples/handshake_saved_jobs_sample.csv data/handshake_exports/
python -m jobfinder collect handshake-csv
python -m jobfinder export top-jobs
```

Full daily run (requires `SERPAPI_API_KEY`, `OPENAI_API_KEY`, and a LaTeX toolchain in `.env`):

```bash
python -m jobfinder run daily --all-profiles --rank --cover-letters --compile-pdfs --clean-output
```

Run the test suite:

```bash
python -m pytest
```

---

## Safety boundaries

Career Pilot AI **does not** auto-apply to jobs, log into or scrape Handshake or LinkedIn, bypass SSO / CAPTCHA / login walls, or fabricate qualifications or work-authorization details. Discovery uses public search APIs only; gated sources are read solely from CSV files the user exports themselves.

---

## Skills demonstrated

Python package & CLI design (Typer) · relational modeling with SQLAlchemy 2.0 / SQLite · LLM integration with **structured outputs and deterministic guardrails** · data normalization & deduplication · config-driven, multi-profile architecture · resilient API I/O (httpx + tenacity) · LaTeX automation · test-driven development (30+ pytest modules).

---

*Author: Arya Kalantari · [github.com/Aria-Kalantari](https://github.com/Aria-Kalantari)*
