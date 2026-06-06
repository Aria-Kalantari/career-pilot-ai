# Career Pilot AI

A Python command-line pipeline that discovers, normalizes, deduplicates, filters, and LLM-ranks job/internship postings, then generates CSV/Markdown reports and LaTeX/PDF cover letters.

**Stack:** Python, SQLite, SQLAlchemy, SerpAPI, OpenAI structured-output ranking, pytest, LaTeX.

## Purpose

Fall Internship Finder is a Python-based job-finding system for Fall 2026 / September-December internships and co-ops. The long-term goal is to discover relevant roles, store them locally, avoid duplicates, classify eligibility, and eventually support ranking and application-prep workflows.

Phase 1 supports local Handshake CSV ingestion. Phase 2 begins public SerpAPI-based discovery through Google Jobs and Google Search results.

## Current Phase 1 Features

- SQLite database
- SQLAlchemy ORM
- Raw job storage
- URL canonicalization
- Deduplication by canonical URL and company/title/location hash
- Eligibility filtering
- Handshake CSV ingestion from manually exported CSVs
- CSV export
- Markdown top-jobs export
- pytest test suite

## Safety Boundaries

- Does not auto-apply to jobs.
- Does not log into LinkedIn.
- Does not scrape Handshake.
- Does not bypass SSO, CAPTCHA, login walls, or anti-bot protections.
- Does not fabricate qualifications, work authorization, or application details.
- Phase 1 only reads user-provided CSV files.

## Project Structure

```text
fall-internship-finder/
  data/
    handshake_exports/
  examples/
  outputs/
    latest/
  jobfinder/
    collectors/
    exporters/
  tests/
```

Generated files such as local databases, virtual environments, pytest caches, and export outputs are intentionally ignored by Git.

## Setup on Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If PowerShell blocks activation for this terminal session, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Initialize Database

```powershell
python -m jobfinder db init
```

This creates:

```text
data/jobs.db
```

`data/jobs.db` is ignored by Git because it is local runtime data.

## Handshake CSV Workflow

1. Log into Handshake manually in your browser.
2. Search, filter, save, or favorite jobs manually.
3. Export or copy the visible jobs into a CSV file.
4. Save the CSV into:

```text
data/handshake_exports/
```

5. Run:

```powershell
python -m jobfinder collect handshake-csv
```

You can also ingest from another folder:

```powershell
python -m jobfinder collect handshake-csv --directory path\to\csvs
```

## Phase 2: SerpAPI Public Discovery

SerpAPI collectors require a local `.env` file with:

```text
SERPAPI_API_KEY=your_key_here
```

The collectors use public search APIs only. The LinkedIn public-search collector does not log into LinkedIn, does not scrape LinkedIn pages, does not automate Easy Apply, and only stores public URLs and snippets returned by Google Search results.

Default queries live in:

```text
config/sources.yaml
```

Run:

```powershell
python -m jobfinder collect serpapi-google-jobs
python -m jobfinder collect serpapi-linkedin-public
```

## LinkedIn Public Search Quality Control

The app does not scrape LinkedIn. It uses SerpAPI Google Search to discover public LinkedIn URLs, then keeps only individual job posting URLs that match `linkedin.com/jobs/view/`.

Generic LinkedIn job-search pages such as `linkedin.com/jobs/search`, `linkedin.com/jobs/data-intern-jobs`, and location/category result pages are rejected before normalization. If a remaining LinkedIn result is still vague or incomplete, OpenAI ranking should score it low, maybe, or skip instead of treating it as a top job.

LinkedIn public-search queries should use:

```text
site:linkedin.com/jobs/view
```

instead of the broader `site:linkedin.com/jobs`.

## Phase 5B: Search Quality and Location Targeting

Profile search intent now includes an explicit location policy. Remote jobs are acceptable across the U.S. when they are U.S.-remote or open to U.S.-based candidates. Hybrid and on-site jobs should be DFW/Texas/local only, using city and metro keyword matching rather than a street address. Non-U.S. jobs are not useful unless they are explicitly U.S.-remote-compatible.

Generated searches are capped at 25 unique queries per profile/source and prioritize remote U.S. roles, Dallas/Plano/Frisco/Richardson/Texas local roles, LinkedIn `/jobs/view/` URLs, and public ATS/company postings such as Greenhouse, Lever, and Workday. LinkedIn snippets are treated as lower confidence than full ATS/company postings.

Ranked `top_jobs.md` is action-oriented: it dedupes the same job across profiles, selects the best profile match, lists other matched profiles, and de-emphasizes low-priority maybe jobs, location mismatches, non-U.S. roles, and weak unknown-location snippets. Old cover-letter paths are hidden in daily Top Jobs unless cover letters/PDFs are requested or `--show-existing-cover-paths` is passed.

## Near Misses Review Queue

`top_jobs.md` is intentionally strict and may be empty after a real run. `near_misses.md` shows the best ranked `maybe` jobs that did not pass the Top Jobs filter but may still be worth manual verification.

This is useful when public search results are sparse, location/work arrangement is unknown, or LinkedIn only provides snippets. A near miss does not mean "apply"; it means "review manually."

```powershell
python -m jobfinder run daily --profile data_science --rank
```

Outputs:

```text
outputs/latest/top_jobs.md
outputs/latest/near_misses.md
```

Manual export:

```powershell
python -m jobfinder export near-misses --profile data_science --ranked-only --limit 10
```

## Multi-Profile Searches

Profiles live in:

```text
profile/<profile_id>/
```

Each profile has:

```text
candidate_profile.md
resume_data.json
search_queries.yaml
```

The current system does not automatically generate search queries from resumes yet. Profile-specific queries are manually saved in `search_queries.yaml` so daily runs can stay reproducible. A future phase may use AI to suggest or update queries occasionally, but saved query files should remain the stable source for routine collection.

Future phases will add OpenAI query planning and profile-specific job ranking. For now, the system can collect SerpAPI results using the saved queries for a single profile or every profile.

```powershell
python -m jobfinder profiles list
python -m jobfinder collect serpapi-google-jobs --profile data_analyst
python -m jobfinder collect serpapi-linkedin-public --profile ml_ai_eval
python -m jobfinder collect serpapi-google-jobs --all-profiles
```

## Editing Job Type, Remote Preference, and Start Date

Each profile has an editable search file:

```text
profile/<profile_id>/search_queries.yaml
```

You can modify these blocks without changing code:

- `employment_types`
- `work_arrangements`
- `availability.hybrid_onsite_start_date_from`
- `availability.remote_before_start_date_ok`
- `availability.acceptable_start_terms`
- `locations`
- `role_groups`
- `required_or_preferred_keywords`
- `excluded_keywords`

To search remote jobs, add `remote` under `work_arrangements` and `Remote` under `locations`. To include remote jobs before the hybrid/on-site start date, set `remote_before_start_date_ok: true`. To search part-time jobs, add `part-time` under `employment_types`.

The current default hybrid/on-site start date is August 20, 2026. Change `availability.hybrid_onsite_start_date_from` and `availability.acceptable_start_terms` if that date changes.

Current profiles mark work authorization as Permanent Resident / Green Card / no U.S. sponsorship required. Green Card status should not be treated as U.S. citizenship for clearance-only or U.S.-citizenship-only roles.

Preview manual, generated, and final merged profile queries with:

```powershell
python -m jobfinder profiles preview-queries --profile data_analyst
```

## Daily-Style Run Command

This is not scheduled automation yet. It is the local command that a future scheduler such as n8n or GitHub Actions can call.

```powershell
python -m jobfinder run daily --all-profiles
```

Handshake-only local test without a SerpAPI key:

```powershell
python -m jobfinder run daily --include-handshake --no-serpapi-google-jobs --no-serpapi-linkedin-public
```

Outputs are written to both a dated folder and the latest folder:

```text
outputs/YYYY-MM-DD/jobs.csv
outputs/YYYY-MM-DD/top_jobs.md
outputs/YYYY-MM-DD/run_summary.json
outputs/latest/jobs.csv
outputs/latest/top_jobs.md
outputs/latest/run_summary.json
```

By default this command only collects, dedupes, filters, and exports. Add `--rank` with `--profile` or `--all-profiles` to run OpenAI ranking before writing exports.

## One-command daily run

The polished daily command is still local and unscheduled, but it now wires the full workflow together.

Handshake-only smoke test:

```powershell
python -m jobfinder run daily --include-handshake --no-serpapi-google-jobs --no-serpapi-linkedin-public
```

Search and rank one profile:

```powershell
python -m jobfinder run daily --profile data_analyst --rank
```

Full daily run for one profile:

```powershell
python -m jobfinder run daily --profile data_analyst --rank --cover-letters --compile-pdfs --clean-output
```

Full daily run for all profiles:

```powershell
python -m jobfinder run daily --all-profiles --rank --cover-letters --compile-pdfs --clean-output
```

Safe testing with collection and cover-letter caps:

```powershell
python -m jobfinder run daily --all-profiles --rank --cover-letters --compile-pdfs --clean-output --max-raw-per-collector 25 --cover-letter-limit-per-profile 2
```

`--cover-letters` calls OpenAI. `--compile-pdfs` only uses the local LaTeX compiler and does not call OpenAI. `--clean-output` removes stale generated cover-letter artifacts for the selected profiles. `--force-cover-letters` regenerates existing letters, and `--force-pdfs` recompiles existing PDFs.

Daily Top Jobs hides existing cover-letter paths unless `--cover-letters`, `--compile-pdfs`, or `--show-existing-cover-paths` is used. Debug flags `--include-low-priority` and `--include-location-mismatch` can widen `top_jobs.md`, but the default export is meant for action, not for dumping every maybe.

The command validates required API keys and the LaTeX compiler before expensive collection or ranking begins.

## OpenAI Ranking Per Profile

Ranking compares eligible/maybe jobs against a specific saved profile/resume. It requires a local `.env` file with:

```text
OPENAI_API_KEY=your_key_here
OPENAI_RANK_MODEL=
OPENAI_REASONING_EFFORT=medium
```

If `OPENAI_RANK_MODEL` is blank, the code uses the single default ranking model constant, `gpt-4o-mini`. If `OPENAI_REASONING_EFFORT` is blank, it defaults to `medium`; allowed values are `minimal`, `low`, `medium`, and `high`.

Reasoning effort is sent only when the selected ranking model and SDK call support it. The default `gpt-4o-mini` ranking model does not receive this parameter. If OpenAI rejects reasoning effort for a selected model, the app fails cleanly with a message telling you to choose a reasoning-capable model or change the setting.

Ranking uses structured output, stores results in `job_profile_matches`, and does not generate cover letters yet.

The app stores the model's original score as `base_fit_score` and the consistency-checked score as `final_fit_score`. Skipped recommendations are capped to a low final score and are excluded from Top Jobs exports by default.

```powershell
python -m jobfinder rank profile --profile data_analyst --limit 20
python -m jobfinder rank all --limit-per-profile 20
python -m jobfinder export top-jobs --profile data_analyst --ranked-only
python -m jobfinder export csv --profile data_analyst --ranked-only
python -m jobfinder run daily --all-profiles --rank
```

## LaTeX Cover Letter Generation

Cover letters are generated only for ranked jobs. The app asks OpenAI for structured cover letter content, then Python wraps that content in a safe LaTeX template and escapes LaTeX special characters. The model does not write raw LaTeX.

Generated `.tex` files are written under:

```text
outputs/YYYY-MM-DD/cover_letters/<profile_id>/
```

```powershell
python -m jobfinder cover profile --profile data_analyst --limit 3
python -m jobfinder cover all --limit-per-profile 3
```

## Cover Letter PDF Compilation

Phase 4A generates `.tex` files. Phase 4B compiles existing `.tex` files into `.pdf` files using a local LaTeX compiler such as MiKTeX or TeX Live. No OpenAI call is required for compilation.

Check that `pdflatex` is available:

```powershell
pdflatex --version
```

Compile one profile:

```powershell
python -m jobfinder cover compile-profile --profile data_analyst
```

Compile all profiles:

```powershell
python -m jobfinder cover compile-all
```

If MiKTeX prints an update warning but still produces a PDF, that is okay. PDF paths are stored in the database and shown in ranked CSV/Markdown exports.

## Export Results

```powershell
python -m jobfinder export csv
python -m jobfinder export top-jobs
```

Outputs:

```text
outputs/latest/jobs.csv
outputs/latest/top_jobs.md
outputs/latest/near_misses.md
```

For ranked profile exports, skipped recommendations are hidden from top jobs by default:

```powershell
python -m jobfinder export top-jobs --profile data_analyst --ranked-only
```

To inspect skipped ranked jobs too:

```powershell
python -m jobfinder export top-jobs --profile data_analyst --ranked-only --include-skips
```

To review the best ranked maybe jobs that did not qualify for Top Jobs:

```powershell
python -m jobfinder export near-misses --profile data_science --ranked-only --limit 10
```

If PowerShell cannot open the CSV with `start outputs\latest\jobs.csv`, use:

```powershell
notepad outputs\latest\jobs.csv
```

or open the file manually in Excel.

## Run Tests

```powershell
python -m pytest
```

Windows temp/cache fallback:

```powershell
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:TMP = "$PWD\.tmp"
$env:TEMP = "$PWD\.tmp"
python -m pytest --basetemp=".tmp/pytest" -o cache_dir=".tmp/pytest-cache"
```

## Local Smoke Test

```powershell
# 1. Initialize DB
python -m jobfinder db init

# 2. Copy the sample data into the ingestion folder
Copy-Item examples\handshake_saved_jobs_sample.csv data\handshake_exports\

# 3. Run the collector
python -m jobfinder collect handshake-csv

# 4. Export the results
python -m jobfinder export csv
python -m jobfinder export top-jobs

# 5. Run the test suite
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:TMP = "$PWD\.tmp"
$env:TEMP = "$PWD\.tmp"
python -m pytest --basetemp=".tmp/pytest" -o cache_dir=".tmp/pytest-cache"
```

This should produce non-empty exports because the sample CSV is copied into the ingestion folder before collection.

## Recreating Local Database During Phase 1

Phase 1 may still change the database schema. During local development, you can recreate the database:

```powershell
Remove-Item data/jobs.db -ErrorAction SilentlyContinue
python -m jobfinder db init
```

Do not do this after real production data matters unless you have a backup or exported copy.

## Git Hygiene

Do not commit:

- `.venv/`
- `data/jobs.db`
- `.tmp/`
- `.pytest_cache/`
- `outputs/latest/*.csv`
- `outputs/latest/*.md`
- `.env`

Sample files in `examples/` are meant to be committed.

## Roadmap

1. Phase 1: local CSV ingestion, SQLite database, normalization, filtering, and exports - complete
2. Phase 2A: SerpAPI Google Jobs and public LinkedIn discovery - complete
3. Phase 2B: multi-profile search infrastructure - complete
4. Phase 2C: daily-style orchestration and run summaries - complete
5. Phase 3A: OpenAI ranking per profile with structured outputs - complete
6. Phase 3B: real-world ranking validation, search-intent profiles, LinkedIn quality controls, and title/company cleanup - complete
7. Phase 4A: LaTeX cover letter `.tex` generation - complete
8. Phase 4B: PDF compilation - complete
9. Phase 5A: one-command daily run polish - complete
10. Phase 5B: search quality and location targeting - complete
11. Phase 5C: near misses review queue - current/active
12. Phase 5D: notifications - planned
13. Phase 5E: Google Sheets/reporting - planned
14. Phase 6: scheduling/automation - planned
