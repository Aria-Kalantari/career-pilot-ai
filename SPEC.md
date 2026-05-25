# Fall Internship Finder — Full Workflow Architecture & Build Specification

## 0. Purpose

Build a Python-based job-finding system for Arya Kalantari that finds Fall 2026 / September–December internship and co-op roles, stores every discovered job, avoids showing duplicates, ranks jobs using the OpenAI API against Arya's candidate profile, generates LaTeX cover-letter drafts only for strong matches, and exports clean results for review.

The system must **not auto-apply**. It should only find jobs, rank them, generate drafts, and notify Arya.

Primary target roles:

- Data Analyst Intern
- Data Analytics Intern
- Business Intelligence Intern
- Data Science Intern
- Machine Learning Intern
- AI Evaluation / Coding Benchmark Intern
- Model Evaluation Intern
- LLM Evaluation Intern
- FP&A / Analytics Intern
- Analytics Co-op / Data Co-op

Primary timing:

- Fall 2026
- September–December
- Fall co-op / off-cycle internship

Primary local advantage:

- Dallas-Fort Worth metroplex
- Especially Dallas, Richardson, Plano, Frisco, Irving, Addison, Carrollton, Allen, McKinney, Lewisville, Fort Worth, and Arlington
- Hybrid/on-site roles in this region should receive a deterministic location-priority bump because Arya has reliable transportation.

---

## 1. Core Architecture

Use this architecture:

```text
Python collectors
    ↓
Store raw collector outputs
    ↓
Normalize job records
    ↓
SQLite database
    ↓
Deduplication layer
    ↓
Eligibility/filter layer
    ↓
OpenAI ranking layer
    ↓
Deterministic score adjustments
    ↓
LaTeX cover-letter generation layer
    ↓
Exports: CSV / JSON / Markdown / Google Sheets
    ↓
n8n scheduler + email/Telegram notification
```

### Main recommendation

```text
Python = main brain
SQLite = memory and deduplication
OpenAI API = ranking + cover-letter body generation
Python LaTeX wrapper = safe .tex generation
Google Sheets/CSV = clean output
n8n = scheduler + notifications
```

n8n should **not** contain the main job-search logic. It should run the Python script every day and send the result.

### Critical implementation principle

Do **not** build everything at once.

Recommended sequence:

```text
Phase 1:
Local CSV ingestion/export + SQLite + deduplication + filtering

Phase 2A:
SerpAPI public search collectors

Phase 2B:
Multi-profile search infrastructure

Phase 2C:
Daily-style orchestration command

Phase 3A:
OpenAI ranking per profile with Structured Outputs

Phase 3B:
Real profile content, editable search intent, ranking validation, and LinkedIn quality cleanup

Phase 4A:
LaTeX cover letter .tex generation

Phase 4B:
PDF compilation

Phase 5A:
One-command daily run polish

Phase 5B:
Search quality and location targeting

Phase 5C:
Near misses review queue

Phase 5D:
Notifications

Phase 5E:
Google Sheets/reporting

Phase 6:
Scheduling/automation
```

---

## Multi-Profile / Multi-Resume Architecture

The system should support multiple candidate profiles/resumes, such as:

- `data_analyst`
- `data_science`
- `ml_ai_eval`

Each profile may have its own folder:

```text
profile/<profile_id>/
  candidate_profile.md
  resume_data.json
  search_queries.yaml
```

Intended future flow:

```text
resume/profile
  ↓
profile-specific search queries
  ↓
collect jobs
  ↓
dedupe jobs globally
  ↓
rank each job against each profile
  ↓
send top X jobs per profile every morning
```

Important design rule:

Jobs should be stored globally only once, but profile-specific discovery and ranking metadata should be tracked separately.

Future profile/job matching table idea:

```text
job_profile_matches:
  id
  job_id
  profile_id
  discovered_by_profile
  fit_score
  recommendation
  rank_reason
  created_at
  updated_at
```

OpenAI query planning will be added later. OpenAI ranking will be added later. Daily automation will be added later. In this phase, profile search queries are manually written in YAML.

## Phase 2C Orchestration

`python -m jobfinder run daily` orchestrates the existing collectors and exporters into one daily-style local run.

It can run in three modes:

- Global mode, using `config/sources.yaml`.
- Single or selected profile mode, using `--profile <profile_id>`.
- All-profile mode, using `--all-profiles`.

The command writes dated outputs and latest outputs:

```text
outputs/YYYY-MM-DD/jobs.csv
outputs/YYYY-MM-DD/top_jobs.md
outputs/YYYY-MM-DD/run_summary.json
outputs/latest/jobs.csv
outputs/latest/top_jobs.md
outputs/latest/run_summary.json
```

`run_summary.json` records the run date, timestamps, profiles run, collectors run, aggregate totals, per-profile collector summaries, global collector summaries, and output paths.

This command is intended to be the future scheduling entrypoint for n8n, GitHub Actions, or another scheduler. It does not perform OpenAI ranking yet. It only collects, stores raw jobs, normalizes, deduplicates, filters, tracks profile-specific discovery, and exports local files.

## Phase 3A - OpenAI Ranking Per Profile

Phase 3A adds profile-specific OpenAI ranking without cover-letter generation.

Ranking behavior:

- Load one profile from `profile/<profile_id>/`.
- Select eligible/maybe jobs that do not already have a current ranking for the same profile, model, and job description hash.
- Use OpenAI Structured Outputs with a strict Pydantic schema for predictable ranking data.
- Store results in `job_profile_matches`, not directly on the globally deduped `jobs` row.
- Preserve global job deduplication while allowing different profiles to score the same job differently.
- Export ranked CSV and Markdown views with `--profile` and `--ranked-only`.
- Preserve the model's original score as `base_fit_score`, store any consistency-adjusted score as `final_fit_score`, and prevent skipped recommendations from appearing as high-scoring top jobs.
- By default, ranked Top Jobs exports should exclude `apply_recommendation = "skip"` unless the user explicitly asks to include skipped results.

The ranking schema should include:

- fit score
- apply/maybe/skip recommendation
- priority
- fit reason
- matched skills
- missing requirements
- resume keywords to emphasize
- location advantage
- deep technical match
- degree and warning fields

Commands:

```text
python -m jobfinder rank profile --profile data_analyst --limit 20
python -m jobfinder rank all --limit-per-profile 20
python -m jobfinder export top-jobs --profile data_analyst --ranked-only
python -m jobfinder run daily --all-profiles --rank
```

Do not generate cover letters in Phase 3A. LaTeX cover letters are a later phase.

## Search Intent Layer

Each profile has an editable search intent block in:

```text
profile/<profile_id>/search_queries.yaml
```

`search_intent` controls:

- employment type
- work arrangement
- availability and start date
- locations
- role groups
- required or preferred keywords
- excluded keywords

Users can change these fields without code changes. The system keeps manually written queries and also builds deterministic extra queries from `search_intent`, then merges and deduplicates them.

Remote jobs are supported. Remote jobs can be included even before the hybrid/on-site availability date. The current default hybrid/on-site start date is August 20, 2026.

Work authorization is represented in `resume_data.json`. Green Card / Permanent Resident status means no U.S. sponsorship is required. Green Card status must not be treated as U.S. citizenship, and roles requiring U.S. citizenship, active security clearance, Secret or Top Secret clearance, ITAR, export-control-only eligibility, or strict clearance eligibility should still be flagged.

Phase 5B adds an explicit profile-level `location_policy` to search intent. Remote jobs are acceptable across the U.S. when they are U.S.-remote or clearly open to U.S.-based candidates. Hybrid/on-site jobs should be DFW/Texas/local only, using city and metro keyword matching rather than a stored street address. Non-U.S. jobs should be skipped or strongly penalized unless they are explicitly U.S.-remote-compatible. Green Card / Permanent Resident status must not be treated as Canadian or non-U.S. work authorization.

Generated profile queries should be focused and capped at 25 unique queries per profile/source. They should prioritize remote U.S. roles, Dallas/Plano/Frisco/Richardson/Texas local roles, LinkedIn `/jobs/view/` URLs, and public ATS/company postings such as Greenhouse, Lever, and Workday. LinkedIn snippets are lower confidence than full ATS/company postings.

## Phase 4A Cover Letter Generation

Phase 4A generates LaTeX `.tex` cover letter files for ranked jobs only. It uses OpenAI Structured Outputs for cover letter content, then Python wraps the structured content in a safe LaTeX template and escapes LaTeX special characters. The model must not output raw LaTeX.

Generated `.tex` paths are stored in SQLite on the profile-specific ranking row and can appear in CSV/Markdown exports. Phase 4A does not compile PDFs.

## Phase 4B Cover Letter PDF Compilation

Phase 4B compiles existing cover letter `.tex` files into PDFs using a local LaTeX compiler such as `pdflatex`. It does not call OpenAI and does not generate new cover letter text.

Compilation stores the generated PDF path on the profile-specific ranking row. CSV and Markdown exports should show both `.tex` and `.pdf` paths when available. Missing compilers and individual LaTeX failures should produce clean errors without deleting source `.tex` files.

## Phase 5A One-Command Daily Run Polish

Phase 5A makes `python -m jobfinder run daily` the single local command for the full workflow. The command can collect jobs, rank profile-specific matches, generate cover letter `.tex` files, compile PDFs, export CSV/Markdown, and write `run_summary.json`.

Order of operations:

```text
validate configuration
collect jobs
dedupe/filter
rank selected profiles
generate cover letters
compile PDFs
export final CSV/Markdown
write run_summary.json
```

The command must fail fast for missing required API keys or a missing LaTeX compiler before expensive collection begins. Ranking, cover-letter generation, and PDF compilation should be failure-tolerant per profile/job, record errors in the run summary, and continue where possible. Final exports should still run with whatever data was collected successfully.

Phase 5A does not add scheduling, notifications, Google Sheets delivery, n8n automation, or automatic applications.

## Phase 5B - Search Quality and Location Targeting

Phase 5B improves discovery quality before notifications or reporting. It does not add scheduling, notifications, Google Sheets, auto-apply, LinkedIn scraping, Handshake scraping, or login automation.

Behavior:

- Use public APIs/search only.
- Remote jobs are acceptable across the U.S. when they are U.S.-remote or open to U.S.-based candidates.
- Hybrid/on-site jobs should be strong only when they are in DFW/Texas/local target areas.
- Non-U.S. jobs are not useful unless U.S.-remote-compatible.
- Non-remote jobs outside DFW/Texas should be deprioritized or skipped.
- Unknown-location snippets should have lower confidence.
- LinkedIn snippets are lower confidence than full ATS/company postings.
- `top_jobs.md` is action-oriented and deduped across profiles.
- Old cover-letter paths are hidden unless cover letters/PDFs are requested or explicitly shown.
- `run_summary.json` includes source and location quality counters.

## Phase 5C - Near Misses Review Queue

Phase 5C keeps `top_jobs.md` strict and action-oriented while adding `near_misses.md` for manually reviewable maybe jobs. This phase does not add notifications, Google Sheets, scheduling, auto-apply, LinkedIn scraping, Handshake scraping, or additional OpenAI calls.

Behavior:

- `top_jobs.md` remains strict and may be empty.
- `near_misses.md` lists ranked `maybe` jobs above a configurable score threshold for manual review.
- Near misses are not apply recommendations; they are triage candidates.
- Explanations are generated deterministically from stored ranking fields, eligibility reasons, warnings, location fit, source, and missing requirements.
- Duplicate jobs across profiles are shown once with best profile and also-matched profiles.
- Clear skip, unrelated, hard degree/seniority/full-time-only, and hard location mismatch jobs are excluded by default.
- `near_misses.md` is especially useful when `top_jobs.md` is empty, public search snippets are sparse, location is unknown, or LinkedIn only provides snippets.

## 2. Safety / Compliance Boundaries

Do **not** build:

- A bot that logs into Arya's LinkedIn account.
- A bot that logs into Handshake or bypasses university SSO.
- A bot that clicks Apply or Easy Apply.
- A scraper that bypasses CAPTCHA, paywalls, login restrictions, or anti-bot protections.
- A system that fabricates qualifications, work authorization details, certifications, degrees, or employment history.
- A system that auto-submits applications.

Allowed / preferred:

- Public search APIs.
- Public ATS APIs such as Greenhouse and Lever.
- Google Jobs / search APIs such as SerpAPI.
- Company career pages when publicly accessible.
- Manually provided LinkedIn/Handshake/company URLs.
- LinkedIn public job URLs discovered through search results, without logging into an account.
- Handshake CSV exports created manually by Arya after logging in herself.

The workflow is for **discovery and preparation**, not automatic application submission.

---

## 3. Data Inputs

### 3.1 Candidate profile files

The system should read these files from a `profile/` folder:

```text
profile/candidate_profile.md
profile/resume_data.json
```

Use `candidate_profile.md` as the main natural-language profile for OpenAI ranking and cover letters.

Use `resume_data.json` for structured fields such as:

- target roles
- skills
- projects
- excluded role types
- location preferences
- verified work authorization
- availability/start-date constraints
- deep technical context
- degree/program information
- citizenship/security-clearance warnings

Do not send the raw resume PDF to OpenAI on every run. The cleaned profile is cheaper, safer, and more consistent.

---

### 3.2 Suggested `resume_data.json` structure

Create or update `profile/resume_data.json` with fields like:

```json
{
  "name": "Arya Kalantari",
  "target_roles": [
    "Data Analyst Intern",
    "Data Analytics Intern",
    "Business Intelligence Intern",
    "Data Science Intern",
    "Machine Learning Intern",
    "AI Evaluation Intern",
    "Coding Benchmark Intern",
    "FP&A Analytics Intern",
    "Analytics Co-op"
  ],
  "target_timing": [
    "Fall 2026",
    "September 2026",
    "October 2026",
    "November 2026",
    "December 2026",
    "Fall co-op",
    "Off-cycle internship"
  ],
  "availability": {
    "preferred_start_date": "2026-08-15",
    "availability_statement": "Available to begin full-time or part-time work immediately starting August 15, 2026.",
    "fall_2026_ready": true
  },
  "work_authorization": {
    "status": "Permanent Resident (Green Card) - No Sponsorship Required",
    "requires_sponsorship": false,
    "can_work_in_us_without_sponsorship": true,
    "is_us_citizen": false,
    "verified": true,
    "note": "Use only if factually true and verified. Permanent residency is not the same as U.S. citizenship."
  },
  "skills": [
    "Python",
    "SQL",
    "Pandas",
    "NumPy",
    "scikit-learn",
    "PyTorch",
    "statistics",
    "machine learning",
    "data analysis",
    "data visualization",
    "numerical linear algebra"
  ],
  "excluded_role_types": [
    "senior",
    "staff",
    "principal",
    "manager",
    "director",
    "full-time only",
    "PhD required"
  ],
  "location_preferences": {
    "primary_metro": "Dallas-Fort Worth",
    "preferred_local_areas": [
      "Dallas",
      "Richardson",
      "Plano",
      "Frisco",
      "Irving",
      "Addison",
      "Carrollton",
      "Allen",
      "McKinney",
      "Lewisville",
      "Fort Worth",
      "Arlington"
    ],
    "has_reliable_transportation": true,
    "local_hybrid_onsite_advantage": true
  },
  "deep_technical_context": [
    {
      "name": "Singular Value Thresholding and low-rank matrix completion",
      "keywords": [
        "singular value thresholding",
        "SVT",
        "low-rank matrix completion",
        "matrix operations",
        "optimization",
        "numerical linear algebra"
      ],
      "relevance": "Useful for roles involving algorithmic reasoning, matrix operations, optimization, recommender systems, numerical methods, or model evaluation."
    },
    {
      "name": "Hilbert-style axiomatic proofs and formal logic",
      "keywords": [
        "Hilbert-style axiomatic proofs",
        "formal logic",
        "proof construction",
        "logic validation",
        "reasoning evaluation",
        "mathematical rigor"
      ],
      "relevance": "Useful for AI evaluation, coding benchmarks, reasoning benchmarks, logic validation, and technical model assessment roles."
    },
    {
      "name": "SVD-based constrained solution construction",
      "keywords": [
        "SVD",
        "Moore-Penrose pseudoinverse",
        "null space",
        "constrained linear systems",
        "numerical stability",
        "conditioning"
      ],
      "relevance": "Useful for technical ML, numerical methods, scientific computing, optimization, and rigorous model evaluation roles."
    }
  ]
}
```

---

### 3.3 Verified profile facts policy

Some profile fields are strategically important but sensitive and must be treated as verified facts, not AI assumptions.

Rules:

- `work_authorization` may be used only if `verified = true`.
- If `work_authorization.verified` is false or missing, do not mention green card, permanent residency, sponsorship, OPT, CPT, citizenship, or work authorization in rankings or cover letters.
- Permanent residency / green card status should **not** be treated as U.S. citizenship.
- If a job requires U.S. citizenship, security clearance, export-control eligibility, or “U.S. person” status, flag it separately instead of assuming eligibility.
- `availability.availability_statement` may be used only if present.
- Do not invent start dates, work authorization, relocation status, or commute ability.

These fields should be checked into `profile/resume_data.json` only after Arya confirms they are accurate.

---

### 3.4 Environment variables

Create `.env.example`:

```bash
OPENAI_API_KEY=
OPENAI_RANK_MODEL=
OPENAI_COVER_MODEL=

SERPAPI_API_KEY=

GOOGLE_SHEETS_CREDENTIALS_JSON=

TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

EMAIL_SMTP_HOST=
EMAIL_SMTP_PORT=
EMAIL_SMTP_USER=
EMAIL_SMTP_PASSWORD=
EMAIL_FROM=
EMAIL_TO=
```

Default model names should be read from environment variables, not hardcoded.

---

### 3.5 Source configuration

Create `config/sources.yaml`:

```yaml
search:
  country: "US"
  limit_per_query: 20
  queries:
    - '"Fall 2026" "Data Analyst Intern"'
    - '"Fall 2026" "Data Analytics Intern"'
    - '"Data Analytics Co-op" "Fall 2026"'
    - '"September" "December" "Data Analyst Intern"'
    - '"Business Intelligence Intern" "Fall 2026"'
    - '"FP&A Intern" "Fall 2026"'
    - '"Machine Learning Intern" "Fall 2026"'
    - '"AI Evaluation" "Intern" "Fall 2026"'
    - '"Coding Benchmark" "Intern"'
    - '"Model Evaluation" "Intern"'
    - '"LLM Evaluation" "Intern"'
    - 'site:linkedin.com/jobs/view "Fall 2026" "Data Analyst Intern"'
    - 'site:linkedin.com/jobs/view "Data Analytics Intern" "September" "December"'
    - 'site:linkedin.com/jobs/view "Analytics Co-op" "Fall 2026"'
    - 'site:linkedin.com/jobs/view "AI Evaluation" "Intern"'
    - 'site:linkedin.com/jobs/view "Coding Benchmark" "Intern"'

greenhouse_boards:
  # Add company board tokens here later.
  # Examples are placeholders only.
  - company_token_here

lever_companies:
  # Add Lever company slugs here later.
  - company_slug_here

manual_urls_file: "data/manual_job_urls.txt"

handshake_exports_dir: "data/handshake_exports"

location:
  dfw_priority_enabled: true
  dfw_keywords:
    - Dallas
    - DFW
    - Dallas-Fort Worth
    - Richardson
    - Plano
    - Frisco
    - Irving
    - Addison
    - Carrollton
    - Allen
    - McKinney
    - Lewisville
    - Fort Worth
    - Arlington
```

---

## 4. Data Sources / Collectors

Implement collectors as independent modules. Each collector returns a list of raw job dictionaries with as many fields as available.

All collectors should:

- return raw dictionaries
- store raw payloads in `raw_jobs`
- never crash the whole run if one source fails
- record collector errors in the run summary
- use retries for network requests
- respect robots/login/CAPTCHA boundaries

---

### 4.1 SerpAPI Google Jobs Collector

Purpose: Use Google Jobs search results to find internship postings.

Expected fields:

```python
{
    "title": str,
    "company": str | None,
    "location": str | None,
    "description": str | None,
    "url": str | None,
    "source": "serpapi_google_jobs",
    "source_query": str,
    "date_posted": str | None,
}
```

---

### 4.2 SerpAPI Google Search Collector for LinkedIn URLs

Purpose: Search public web results for LinkedIn job pages without logging into LinkedIn.

Queries:

```text
site:linkedin.com/jobs/view "Fall 2026" "Data Analyst Intern"
site:linkedin.com/jobs/view "Data Analytics Intern" "September" "December"
site:linkedin.com/jobs/view "Business Intelligence Intern" "Fall 2026"
site:linkedin.com/jobs/view "Analytics Co-op" "Fall 2026"
site:linkedin.com/jobs/view "AI Evaluation" "Intern"
site:linkedin.com/jobs/view "Coding Benchmark" "Intern"
site:linkedin.com/jobs/view "Model Evaluation" "Intern"
```

This collector should save LinkedIn URLs and metadata from search results. If the full description is not available, store the title/snippet and use the URL for manual review or follow the company ATS link if available.

Quality-control rule:

- Do not log into LinkedIn.
- Do not fetch or scrape LinkedIn pages.
- Only accept individual public job posting URLs under `linkedin.com/jobs/view/`.
- Reject generic LinkedIn job-search, category, collection, and listing pages such as `linkedin.com/jobs/search`, `linkedin.com/jobs/data-intern-jobs`, and `linkedin.com/jobs/data-analytics-intern-jobs-ohio`.
- Run summaries may include source-quality counters for how many LinkedIn search results were seen, kept as job-view URLs, or rejected as non-job pages.
- Ranking should not give high scores to vague generic result pages, information-session pages, event pages, or postings without concrete job details.

Do not log into LinkedIn.

---

### 4.3 Greenhouse Collector

Purpose: Use Greenhouse public Job Board API when a company uses Greenhouse.

Input:

```text
company board token / slug
```

Output:

```python
{
    "title": str,
    "company": str,
    "location": str | None,
    "description": str | None,
    "url": str,
    "source": "greenhouse",
    "source_query": company_token,
}
```

---

### 4.4 Lever Collector

Purpose: Use Lever public postings API when a company uses Lever.

Input:

```text
company slug
```

Output should match the normalized raw job fields.

---

### 4.5 Generic Company Career Page / ATS Collector

Purpose: For companies not on Greenhouse/Lever, search company + title + careers.

Use carefully.

Do not bypass:

- login
- CAPTCHA
- paywalls
- anti-bot restrictions

This should be a later-phase collector. Do not block the MVP on this.

---

### 4.6 Manual URL Collector

Purpose: Allow Arya to paste LinkedIn, Handshake, company career, or other URLs manually into:

```text
data/manual_job_urls.txt
```

The script should read these URLs, try to extract title/company/description if publicly accessible, and store them in the database.

This is useful when a job is found manually but should still be deduplicated, ranked, and included in outputs.

---

### 4.7 Handshake CSV Collector

Do not scrape Handshake behind university login or SSO.

Instead, add a manual CSV ingestion workflow.

Arya can:

1. Log into Handshake manually.
2. Filter for Fall 2026 internships/co-ops.
3. Save/favorite relevant jobs.
4. Export or copy the visible job table into CSV using a browser table-export extension or a native export method if available.
5. Save the CSV into:

```text
data/handshake_exports/
```

Example:

```text
data/handshake_exports/saved_jobs.csv
```

Create:

```text
jobfinder/collectors/handshake_csv.py
```

It should read all CSV files in:

```text
data/handshake_exports/*.csv
```

Expected flexible columns:

- title
- job title
- role
- position
- company
- employer
- organization
- location
- job location
- url
- link
- job url
- posting url
- description
- summary
- snippet
- deadline
- date posted
- apply by

Because CSV exports may have inconsistent column names, implement column alias mapping.

Example mapping:

```python
TITLE_COLUMNS = ["title", "job title", "role", "position"]
COMPANY_COLUMNS = ["company", "employer", "organization"]
LOCATION_COLUMNS = ["location", "job location"]
URL_COLUMNS = ["url", "link", "job url", "posting url"]
DESCRIPTION_COLUMNS = ["description", "summary", "snippet"]
DATE_POSTED_COLUMNS = ["date posted", "posted", "posting date"]
DEADLINE_COLUMNS = ["deadline", "apply by", "application deadline"]
```

Output source should be:

```python
source = "handshake_csv"
```

Do not require all fields. At minimum require title OR url. If URL is missing, create a pseudo-source identifier but still allow deduplication by title/company/location.

Add CLI support:

```bash
python -m jobfinder collect --source handshake-csv
python -m jobfinder run --include-handshake-csv
```

---

## 5. Normalization

Create:

```text
jobfinder/normalize.py
```

Normalize every raw job into this model:

```python
class JobNormalized(BaseModel):
    title: str
    company: str | None
    location: str | None
    url: str
    canonical_url: str
    source: str
    source_query: str | None
    description: str | None
    date_posted: str | None
    date_found: datetime
    title_norm: str
    company_norm: str | None
    location_norm: str | None
    dedupe_hash: str
```

---

### 5.1 URL canonicalization

Remove:

- UTM parameters
- tracking parameters
- trailing slashes
- irrelevant query strings when safe

Examples of removable parameters:

```text
utm_source
utm_medium
utm_campaign
utm_term
utm_content
gh_src
lever-source
source
ref
trk
```

Keep enough URL information to preserve actual job identity.

If URL is missing, generate a pseudo URL:

```text
manual://SOURCE/company/title/location/hash
```

or:

```text
handshake_csv://filename/row_number/hash
```

---

### 5.2 Text normalization

Normalize title/company/location:

- lowercase
- remove punctuation
- collapse whitespace
- replace synonyms:
  - `data analytics intern` ≈ `data analyst intern`
  - `business intelligence` ≈ `bi`
  - `co op` ≈ `coop` / `co-op`
  - `machine learning` ≈ `ml`
  - `artificial intelligence` ≈ `ai`

---

### 5.3 Dedupe hash

Create:

```text
sha256(company_norm + "|" + title_norm + "|" + location_norm)
```

Also enforce exact `canonical_url` uniqueness.

---

## 6. SQLite Database Schema

Use SQLite for v1. Use SQLAlchemy or direct SQLite. PostgreSQL can be added later if needed.

Create:

```text
data/jobs.db
```

---

### 6.1 `raw_jobs` table

Store raw collector outputs before normalization.

```sql
CREATE TABLE IF NOT EXISTS raw_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    source TEXT NOT NULL,
    source_query TEXT,
    raw_payload_json TEXT NOT NULL,
    url TEXT,
    date_collected TEXT NOT NULL,
    normalization_status TEXT DEFAULT 'pending',
    normalization_error TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(id)
);
```

Collector flow:

```text
collect raw jobs
    ↓
store raw_jobs
    ↓
normalize raw_jobs
    ↓
insert/update jobs table
```

Do not discard raw collector responses.

---

### 6.2 `jobs` table

```sql
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,

    source TEXT NOT NULL,
    source_query TEXT,
    description TEXT,
    date_posted TEXT,
    date_found TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,

    title_norm TEXT NOT NULL,
    company_norm TEXT,
    location_norm TEXT,
    dedupe_hash TEXT NOT NULL,

    status TEXT DEFAULT 'new',

    eligibility_status TEXT,
    eligibility_reason TEXT,

    degree_filter_status TEXT,
    degree_filter_reason TEXT,

    work_authorization_match INTEGER DEFAULT 0,
    work_authorization_reason TEXT,
    availability_match INTEGER DEFAULT 0,
    availability_reason TEXT,
    citizenship_clearance_warning TEXT,

    base_fit_score REAL,
    fit_score REAL,
    apply_recommendation TEXT,
    priority TEXT,
    fit_reason TEXT,
    matched_skills TEXT,
    missing_requirements TEXT,
    resume_keywords_to_emphasize TEXT,

    location_advantage INTEGER DEFAULT 0,
    location_reason TEXT,

    deep_technical_match INTEGER DEFAULT 0,
    deep_technical_match_reason TEXT,

    cover_letter_angle TEXT,
    cover_letter_tex_path TEXT,
    cover_letter_pdf_path TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_dedupe_hash ON jobs(dedupe_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_fit_score ON jobs(fit_score);
CREATE INDEX IF NOT EXISTS idx_jobs_eligibility_status ON jobs(eligibility_status);
CREATE INDEX IF NOT EXISTS idx_jobs_degree_filter_status ON jobs(degree_filter_status);
CREATE INDEX IF NOT EXISTS idx_jobs_location_advantage ON jobs(location_advantage);
```

---

### 6.3 `job_sources` table

The same job may appear on Google Jobs, LinkedIn, Greenhouse, Lever, Handshake CSV, and the company website. Store alternate sources.

```sql
CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    source_query TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id)
);

CREATE INDEX IF NOT EXISTS idx_job_sources_job_id ON job_sources(job_id);
CREATE INDEX IF NOT EXISTS idx_job_sources_canonical_url ON job_sources(canonical_url);
```

When a duplicate job is found by `dedupe_hash` or `canonical_url`, update `jobs.last_seen_at` and insert/update `job_sources` instead of treating it as a new job.

---

### 6.4 `ai_rankings` table

Cache ranking responses to avoid paying twice for the same job.

```sql
CREATE TABLE IF NOT EXISTS ai_rankings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    description_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    response_json TEXT NOT NULL,
    base_fit_score REAL,
    final_fit_score REAL,
    apply_recommendation TEXT,
    priority TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id)
);

CREATE INDEX IF NOT EXISTS idx_ai_rankings_job_desc_model
ON ai_rankings(job_id, description_hash, model);
```

Before calling OpenAI:

1. Compute `description_hash`.
2. Check whether the same `job_id + description_hash + model` already exists.
3. If yes, reuse cached ranking.
4. If no, call OpenAI and store the response.

---

### 6.5 `runs` table

```sql
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_raw_found INTEGER DEFAULT 0,
    total_new_inserted INTEGER DEFAULT 0,
    total_eligible INTEGER DEFAULT 0,
    total_ranked INTEGER DEFAULT 0,
    total_cover_letters INTEGER DEFAULT 0,
    status TEXT,
    error_message TEXT
);
```

---

### 6.6 `job_events` table

Optional but useful for debugging:

```sql
CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER,
    run_id INTEGER,
    event_type TEXT NOT NULL,
    event_message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id),
    FOREIGN KEY(run_id) REFERENCES runs(id)
);
```

---

## 7. Deduplication Requirements

When a new job is found:

1. Store raw payload in `raw_jobs`.
2. Canonicalize URL.
3. If `canonical_url` already exists:
   - update `last_seen_at`
   - update or insert `job_sources`
   - do not output as new
4. Else calculate `dedupe_hash`.
5. If a job with same `dedupe_hash` exists:
   - mark as likely duplicate
   - store alternate URL/source in `job_sources`
   - do not output as new unless the old job is closed/archived and the new one seems substantially different
6. Otherwise insert as new.

Immediate re-run requirement:

```text
If the script is run twice in a row with the same search results,
the second run should return 0 new jobs.
```

---

## 8. Filtering / Eligibility Layer

Create:

```text
jobfinder/filtering.py
```

Do not discard too early. Use explainable statuses.

Allowed statuses:

```text
eligible
maybe
skip
skip_degree_mismatch
skip_senior
skip_full_time_only
skip_unrelated
```

Add to jobs table:

```text
eligibility_status
eligibility_reason
degree_filter_status
degree_filter_reason
```

A job with weak timing but strong role match should be `maybe`.

A job with strong timing but broad analytics wording should be `maybe`.

A job with niche AI/model evaluation terms should be `maybe`.

Only clear mismatches should be `skip`.

---

### 8.1 Include role keywords

```python
INCLUDE_ROLE_KEYWORDS = [
    "data analyst",
    "data analytics",
    "business intelligence",
    "bi intern",
    "analytics intern",
    "analytics co-op",
    "analytics coop",
    "data co-op",
    "data coop",
    "data science intern",
    "machine learning intern",
    "ml intern",
    "fp&a intern",
    "financial analyst intern",
    "ai evaluation",
    "ai evaluator",
    "coding benchmark",
    "model evaluation",
    "llm evaluation",
    "reasoning evaluation",
    "data quality"
]
```

---

### 8.2 Include timing keywords

```python
INCLUDE_TIMING_KEYWORDS = [
    "fall 2026",
    "fall",
    "september",
    "sep",
    "december",
    "dec",
    "co-op",
    "coop",
    "off-cycle",
    "4-month",
    "four-month",
    "semester internship"
]
```

---

### 8.3 Exclude senior/full-time keywords

```python
EXCLUDE_KEYWORDS = [
    "senior",
    "staff",
    "principal",
    "manager",
    "director",
    "full-time only",
    "requires 3+ years",
    "requires 5+ years",
    "minimum 3 years",
    "minimum 5 years"
]
```

Behavior:

- Clear senior/staff/principal/director roles: `skip_senior`
- Clear full-time-only roles: `skip_full_time_only`
- Unrelated roles: `skip_unrelated`

---

### 8.4 Exclusionary degree filter

Job boards often mislabel PhD-only research internships as normal Data Science internships. Add a pre-filter to save OpenAI tokens.

```python
HARD_DEGREE_EXCLUSION_KEYWORDS = [
    "phd required",
    "ph.d. required",
    "doctorate required",
    "doctoral degree required",
    "must be enrolled in a phd program",
    "must be currently enrolled in a phd program",
    "currently pursuing a phd",
    "currently pursuing a ph.d.",
    "phd student required",
    "doctoral student required"
]
```

```python
SOFT_DEGREE_WARNING_KEYWORDS = [
    "phd preferred",
    "ph.d. preferred",
    "doctoral degree preferred",
    "doctoral degree strongly preferred",
    "phd strongly preferred",
    "graduate phd-level research",
    "preference for phd candidates"
]
```

Behavior:

- If hard exclusion appears, set:
  - `eligibility_status = "skip_degree_mismatch"`
  - `degree_filter_status = "hard_phd_required"`
  - do not send to OpenAI by default
- If soft warning appears, set:
  - `degree_filter_status = "phd_preferred_warning"`
  - `eligibility_status = "maybe_degree_warning"` or `maybe`
  - allow ranking only if the role is otherwise highly relevant

Add CLI flag:

```bash
--include-phd-preferred
```

Default:

- Do not rank hard PhD-required roles.
- Maybe rank PhD-preferred roles only if they pass strong role/timing or semantic filters.

---

### 8.5 Work authorization, citizenship, and clearance filter

Work authorization is a competitive advantage only when it is factually verified. The system should use it carefully and should never invent or infer it.

Add keyword detection for job descriptions that mention sponsorship or authorization:

```python
WORK_AUTH_KEYWORDS = [
    "work authorization",
    "authorized to work",
    "visa sponsorship",
    "sponsorship is not available",
    "no sponsorship",
    "without sponsorship",
    "OPT",
    "CPT",
    "H-1B",
    "green card",
    "permanent resident"
]
```

Add separate citizenship / clearance warning keywords:

```python
CITIZENSHIP_CLEARANCE_WARNING_KEYWORDS = [
    "u.s. citizen",
    "us citizen",
    "u.s. citizenship required",
    "must be a u.s. citizen",
    "security clearance",
    "active clearance",
    "secret clearance",
    "top secret",
    "ts/sci",
    "dod clearance",
    "export control",
    "itar",
    "u.s. person"
]
```

Behavior:

- If the job mentions sponsorship limits and `resume_data.json` confirms `can_work_in_us_without_sponsorship = true`, mark `work_authorization_match = true`.
- If the job requires U.S. citizenship or security clearance, do **not** assume a green card is sufficient. Add a `citizenship_clearance_warning`.
- Do not hard-skip all clearance roles automatically, because some may accept permanent residents or have nuanced wording. Prefer `maybe` with a warning unless the description clearly says U.S. citizen required.
- If the description clearly says `must be a U.S. citizen`, set `eligibility_status = "maybe_citizenship_warning"` or `skip_citizenship_required` depending on strictness.
- Add CLI flag `--include-citizenship-warning-roles` to allow these roles to reach ranking even when strict.

Store:

```text
work_authorization_match
work_authorization_reason
citizenship_clearance_warning
```

---

### 8.6 Semantic maybe-pass layer for niche technical roles

Keyword filtering can miss niche AI evaluation / coding benchmark roles.

If a job description contains any of these terms, mark it as `maybe` even if the title is generic:

```python
SEMANTIC_TECHNICAL_MAYBE_KEYWORDS = [
    "benchmark",
    "evaluation",
    "evaluator",
    "coding task",
    "code quality",
    "model response",
    "reasoning",
    "logic",
    "mathematical reasoning",
    "algorithm",
    "numerical",
    "matrix",
    "optimization",
    "data quality",
    "annotation quality",
    "llm",
    "ai model",
    "model behavior",
    "hallucination",
    "rubric",
    "test case",
    "unit test",
    "proof",
    "formal logic"
]
```

Do not automatically mark these as `apply`. Just allow them to reach the AI ranking layer.

---

## 9. Location-Based Priority Layer

Create:

```text
jobfinder/location.py
```

Because Arya has reliable personal transportation and can realistically commute around the Dallas-Fort Worth metroplex, local hybrid/on-site roles should get a deterministic scoring advantage.

Create:

```python
detect_location_advantage(job_location: str | None, description: str | None) -> tuple[bool, str]
```

Return `True` if:

- the job is hybrid or on-site, and
- the location is in the DFW metroplex or strongly suggests DFW

DFW keywords:

```python
DFW_LOCATION_KEYWORDS = [
    "Dallas",
    "DFW",
    "Dallas-Fort Worth",
    "Richardson",
    "Plano",
    "Frisco",
    "Irving",
    "Addison",
    "Carrollton",
    "Allen",
    "McKinney",
    "Lewisville",
    "Fort Worth",
    "Arlington"
]
```

Hybrid/on-site keywords:

```python
ONSITE_HYBRID_KEYWORDS = [
    "hybrid",
    "on-site",
    "onsite",
    "in office",
    "in-office",
    "located in",
    "based in"
]
```

Do not apply the bump to fully remote roles unless the company specifically prefers DFW candidates.

Implementation:

```python
base_fit_score = ai_response["fit_score"]

if location_advantage:
    final_fit_score = min(10, base_fit_score + 1)
else:
    final_fit_score = base_fit_score
```

Store both:

```text
base_fit_score
fit_score
location_advantage
location_reason
```

Important:

The +1 boost should be applied in Python after receiving the base AI score, not inside the model prompt. This makes the score deterministic.

---

## 10. OpenAI Ranking Layer

Create:

```text
jobfinder/ai/ranker.py
```

Input:

- `profile/candidate_profile.md`
- `profile/resume_data.json`
- job title
- company
- location
- description
- source URL
- eligibility status
- location advantage result

Output must be strict JSON.

Use OpenAI structured outputs / JSON schema.

Do not send every raw job to OpenAI.

Cost-saving sequence:

```text
1. Collect
2. Store raw jobs
3. Normalize
4. Deduplicate
5. Degree filter
6. Keyword/semantic filter
7. Rank only new eligible/maybe jobs
8. Generate cover letters only for strong matches
```

---

### 10.1 Ranking JSON schema

Use this expanded schema:

```json
{
  "type": "object",
  "properties": {
    "fit_score": {
      "type": "number",
      "minimum": 1,
      "maximum": 10
    },
    "apply_recommendation": {
      "type": "string",
      "enum": ["apply", "maybe", "skip"]
    },
    "priority": {
      "type": "string",
      "enum": ["high", "medium", "low"]
    },
    "fit_reason": {
      "type": "string"
    },
    "matched_skills": {
      "type": "array",
      "items": {"type": "string"}
    },
    "missing_requirements": {
      "type": "array",
      "items": {"type": "string"}
    },
    "resume_keywords_to_emphasize": {
      "type": "array",
      "items": {"type": "string"}
    },
    "cover_letter_angle": {
      "type": "string"
    },
    "location_advantage": {
      "type": "boolean"
    },
    "location_reason": {
      "type": "string"
    },
    "deep_technical_match": {
      "type": "boolean"
    },
    "deep_technical_match_reason": {
      "type": "string"
    },
    "degree_warning": {
      "type": "string"
    },
    "work_authorization_match": {
      "type": "boolean"
    },
    "work_authorization_reason": {
      "type": "string"
    },
    "availability_match": {
      "type": "boolean"
    },
    "availability_reason": {
      "type": "string"
    },
    "citizenship_clearance_warning": {
      "type": "string"
    },
    "warnings": {
      "type": "array",
      "items": {"type": "string"}
    }
  },
  "required": [
    "fit_score",
    "apply_recommendation",
    "priority",
    "fit_reason",
    "matched_skills",
    "missing_requirements",
    "resume_keywords_to_emphasize",
    "cover_letter_angle",
    "location_advantage",
    "location_reason",
    "deep_technical_match",
    "deep_technical_match_reason",
    "degree_warning",
    "work_authorization_match",
    "work_authorization_reason",
    "availability_match",
    "availability_reason",
    "citizenship_clearance_warning",
    "warnings"
  ],
  "additionalProperties": false
}
```

The model should return the base `fit_score`. Python may adjust it with deterministic rules such as the DFW location bump.

---

### 10.2 Ranking prompt

```text
You are ranking internships for a data science and ML graduate student.

Rules:
- Use only the candidate profile, structured resume data, and job description.
- Do not invent experience, work authorization, certifications, degrees, or employment history.
- Prefer Fall 2026 / September–December internships and co-ops.
- Prefer Data Analyst, Data Analytics, BI, Data Science, ML, FP&A Analytics, AI Evaluation, Coding Benchmark, Model Evaluation, and LLM Evaluation roles.
- Penalize senior/full-time-only roles and roles requiring several years of professional industry experience.
- Be honest about missing requirements.
- Return JSON only according to the schema.
- The fit_score you return should be the base score before deterministic Python adjustments.

Location preference:
The candidate has reliable personal transportation and can commute to hybrid or on-site roles in the Dallas-Fort Worth metroplex, especially Dallas, Richardson, Plano, Frisco, Irving, Addison, Carrollton, Allen, McKinney, Lewisville, Fort Worth, and Arlington.
If the role is hybrid or on-site in the DFW metroplex, set location_advantage to true and explain why in location_reason. Do not apply this advantage to unrelated locations.

Work authorization and availability:
Use only verified facts from resume_data.json. If work_authorization.verified is true and the job mentions visa sponsorship, OPT, CPT, work authorization, permanent residency, or sponsorship restrictions, evaluate whether the candidate's verified work authorization is an advantage and explain it in work_authorization_reason.
If the job requires U.S. citizenship, security clearance, ITAR/export-control eligibility, or a U.S. person status, do not assume a green card is sufficient. Add a clear citizenship_clearance_warning.
If the job timing aligns with the availability statement in resume_data.json, set availability_match to true and explain it. Do not invent start dates or availability.

Deep technical context:
The candidate has a deep technical context section in resume_data.json. If the job description mentions advanced algorithm evaluation, model benchmarking, coding benchmarks, mathematical reasoning, matrix operations, optimization, logic validation, proof checking, numerical methods, test cases, unit tests, or model-output evaluation, cross-reference the role with the candidate's deep technical context.

For niche AI Evaluation / Coding Benchmark roles, do not rely only on the job title. A generic title may still be a strong match if the description involves evaluating code, reasoning, algorithms, logic, mathematical correctness, or model outputs.

Do not invent experience. Only use the deep technical context if it is present in resume_data.json.

Candidate profile:
{{candidate_profile_md}}

Structured resume data:
{{resume_data_json}}

Job:
Title: {{title}}
Company: {{company}}
Location: {{location}}
Source: {{source}}
URL: {{url}}
Eligibility status: {{eligibility_status}}
Eligibility reason: {{eligibility_reason}}
Degree filter status: {{degree_filter_status}}
Degree filter reason: {{degree_filter_reason}}
Work authorization match: {{work_authorization_match}}
Work authorization reason: {{work_authorization_reason}}
Availability statement: {{availability_statement}}
Citizenship / clearance warning: {{citizenship_clearance_warning}}

Description:
{{description}}
```

---

## 11. Cover Letter Generation Layer

Create:

```text
jobfinder/ai/cover_letters.py
jobfinder/exporters/latex.py
```

Only generate cover letters if:

```python
fit_score >= cover_threshold
apply_recommendation == "apply"
```

Default threshold:

```bash
--cover-threshold 7
```

---

### 11.1 LaTeX cover letter design

Replace plain `.txt` cover letters with LaTeX cover letters.

Important design decision:

Do **not** rely only on the model to produce perfectly valid LaTeX.

Safer design:

```text
OpenAI generates the cover letter body content
    ↓
Python escapes LaTeX special characters
    ↓
Python wraps the content in a stable .tex template
    ↓
save .tex file
    ↓
optionally compile to PDF only if a LaTeX compiler is available
```

Default behavior:

- Generate `.tex` files.
- Do not require LaTeX installation.
- PDF compilation is optional.

Cover letter output paths:

```text
outputs/YYYY-MM-DD/cover_letters/company_role.tex
outputs/YYYY-MM-DD/cover_letters/company_role.pdf
```

The `.pdf` file is only created if compilation is enabled and available.

---

### 11.2 CLI flags for cover letters

Add:

```bash
--cover-format tex
--compile-cover-pdf
--latex-template default
```

Examples:

```bash
python -m jobfinder cover --format tex
python -m jobfinder cover --format tex --compile-pdf
```

Do not fail if LaTeX is not installed. Instead:

```text
PDF compilation skipped because latexmk/pdflatex was not found.
```

---

### 11.3 Default LaTeX template

Use a simple default template:

```tex
\documentclass[11pt]{letter}
\usepackage[margin=1in]{geometry}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{lmodern}

\signature{Arya Kalantari}
\address{Arya Kalantari}

\begin{document}

\begin{letter}{Hiring Team \\ COMPANY_NAME}

\opening{Dear Hiring Team,}

COVER_LETTER_BODY

\closing{Sincerely,}

\end{letter}

\end{document}
```

Replace:

- `COMPANY_NAME`
- `COVER_LETTER_BODY`

with escaped content.

---

### 11.4 LaTeX escaping

Add helper function:

```python
escape_latex(text: str) -> str
```

It should escape:

```text
&, %, $, #, _, {, }, ~, ^, \
```

---

### 11.5 Cover letter prompt

The OpenAI prompt should ask for clean paragraph text, not markdown and not raw LaTeX.

```text
Write a concise internship cover letter body only.

Rules:
- Use only the candidate profile and the job description.
- Do not invent experience, metrics, work authorization, certifications, or employment history.
- Keep it natural, direct, and professional.
- Length: 180–260 words.
- Mention the company and role.
- Make the first paragraph role-specific.
- Use 2–3 strongest matching experiences/projects.
- Mention specific projects only if relevant.
- If the job description mentions visa restrictions, sponsorship limits, OPT/CPT, or work authorization, and resume_data.json contains verified work authorization, explicitly mention the verified work authorization in a natural way.
- If location_advantage is true, explicitly state that the candidate is locally established in the DFW metroplex, has reliable transportation, and is ready for hybrid/on-site integration.
- If the role timing aligns with the availability statement, mention the exact availability date naturally.
- End with a polite closing sentence.
- Do not include placeholders.
- Do not include markdown.
- Do not include LaTeX commands.
- Do not include \documentclass, \begin{document}, or any preamble.
- The Python script will escape and wrap the text in LaTeX.

Candidate profile:
{{candidate_profile_md}}

Structured resume data:
{{resume_data_json}}

Job:
Title: {{title}}
Company: {{company}}
Location: {{location}}

Job description:
{{description}}

Ranking notes:
Fit reason: {{fit_reason}}
Matched skills: {{matched_skills}}
Cover letter angle: {{cover_letter_angle}}
Deep technical match: {{deep_technical_match_reason}}
Location reason: {{location_reason}}
Location advantage: {{location_advantage}}
Work authorization reason: {{work_authorization_reason}}
Availability reason: {{availability_reason}}
Availability statement: {{availability_statement}}
Citizenship / clearance warning: {{citizenship_clearance_warning}}
```

---

### 11.6 Cover letter use of strategic verified advantages

The cover letter generator may use strategic advantages only when the corresponding structured fields are present and verified.

Use these rules:

- Mention `Permanent Resident (Green Card) - No Sponsorship Required` only if `work_authorization.verified = true`.
- Mention work authorization mostly when the job description raises sponsorship, visa, OPT/CPT, eligibility, or authorization constraints.
- Mention the exact availability date when the role has Fall 2026, September kickoff, co-op timing, or start-date language.
- Mention DFW local readiness only if `location_advantage = true`.
- Do not mention citizenship unless the candidate is explicitly marked as a U.S. citizen in `resume_data.json`.
- Do not claim security clearance.

This keeps cover letters competitive without fabricating sensitive facts.

---

## 12. Output Files

Each run should create:

```text
outputs/YYYY-MM-DD/run_summary.json
outputs/YYYY-MM-DD/new_jobs.csv
outputs/YYYY-MM-DD/new_jobs_ranked.csv
outputs/YYYY-MM-DD/top_jobs.md
outputs/YYYY-MM-DD/cover_letters/
outputs/latest/
```

Also update `outputs/latest/` with the newest run files.

---

### 12.1 `run_summary.json`

```json
{
  "run_date": "2026-05-22",
  "total_raw_found": 100,
  "total_new_inserted": 20,
  "total_eligible": 14,
  "total_ranked": 14,
  "total_cover_letters": 6,
  "top_jobs": [
    {
      "title": "...",
      "company": "...",
      "base_fit_score": 8.0,
      "fit_score": 9.0,
      "location_advantage": true,
      "url": "..."
    }
  ],
  "collector_errors": []
}
```

---

### 12.2 `new_jobs_ranked.csv` columns

```text
date_found
company
title
location
source
url
base_fit_score
fit_score
apply_recommendation
priority
fit_reason
matched_skills
missing_requirements
resume_keywords_to_emphasize
location_advantage
location_reason
deep_technical_match
deep_technical_match_reason
degree_filter_status
degree_filter_reason
work_authorization_match
work_authorization_reason
availability_match
availability_reason
citizenship_clearance_warning
eligibility_status
eligibility_reason
cover_letter_tex_path
cover_letter_pdf_path
status
```

---

### 12.3 `top_jobs.md`

`top_jobs.md` should show:

```text
Company — Title
Location
Fit Score
Recommendation
Why it matches
Missing requirements
Location advantage, if any
Deep technical match, if any
URL
Cover letter path, if generated
```

---

## 13. Google Sheets Export

Create:

```text
jobfinder/exporters/google_sheets.py
```

Sheet columns:

```text
Date Found
Company
Role
Location
Source
URL
Base Fit Score
Final Fit Score
Recommendation
Priority
Reason
Matched Skills
Missing Requirements
Location Advantage
Location Reason
Deep Technical Match
Degree Filter Status
Eligibility Status
Cover Letter TeX Path
Cover Letter PDF Path
Status
Applied Date
Notes
```

Status values:

```text
new
reviewed
applied
skipped
interview
rejected
offer
```

The script should append only newly inserted jobs, not all jobs every time.

---

## 14. n8n Daily Automation

n8n should be used after the Python script works locally.

### 14.1 Basic n8n workflow

```text
Schedule Trigger: every morning
    ↓
Execute Command node:
    cd /path/to/fall-internship-finder &&
    python -m jobfinder run --limit 20 --rank --cover-letters --cover-format tex --export-csv --export-google-sheets
    ↓
Read output JSON:
    outputs/latest/run_summary.json
    ↓
IF total_new_inserted > 0:
    send Telegram/email with top jobs
ELSE:
    send short message: "No new matching jobs found today."
```

---

### 14.2 Telegram notification template

```text
{{total_new_inserted}} new Fall 2026 internships found today.

Top matches:
1. {{company}} — {{title}} — Fit {{fit_score}}/10
2. {{company}} — {{title}} — Fit {{fit_score}}/10
3. {{company}} — {{title}} — Fit {{fit_score}}/10

Google Sheet updated.
Cover letters generated: {{total_cover_letters}}
```

---

### 14.3 Email notification subject

```text
Daily Internship Finder: {{total_new_inserted}} new jobs found
```

---

### 14.4 Deployment options

Option A: Local laptop

- n8n runs locally.
- Execute Command runs Python locally.
- Laptop must be on.

Option B: VPS / cloud server

- Better long term.
- n8n and Python run on the same server.

Option C: GitHub Actions + n8n

- GitHub Actions runs Python daily.
- n8n receives webhook or reads Google Sheet and sends notifications.

---

## 15. Command-Line Interface

Use Typer or argparse.

Required commands:

```bash
python -m jobfinder run
python -m jobfinder collect
python -m jobfinder rank
python -m jobfinder cover
python -m jobfinder export
python -m jobfinder db init
```

---

### 15.1 Main run command

```bash
python -m jobfinder run \
  --limit 20 \
  --rank \
  --cover-letters \
  --cover-format tex \
  --compile-cover-pdf \
  --cover-threshold 7 \
  --include-handshake-csv \
  --max-rank 30 \
  --max-cover-letters 10 \
  --export-csv \
  --export-google-sheets
```

Expected behavior:

1. Load config.
2. Create a run record.
3. Collect raw jobs.
4. Store raw jobs.
5. Normalize jobs.
6. Insert only new jobs.
7. Add alternate URLs/sources for duplicates.
8. Filter eligibility.
9. Apply degree filter.
10. Rank eligible/maybe jobs.
11. Apply deterministic location bump.
12. Generate LaTeX cover letters for fit >= threshold.
13. Optionally compile PDFs.
14. Export results.
15. Write summary JSON.
16. Update `outputs/latest/`.
17. Finish run record.

---

### 15.2 Other commands

```bash
python -m jobfinder db init
python -m jobfinder collect --source handshake-csv
python -m jobfinder collect --source serpapi-google-jobs
python -m jobfinder collect --source serpapi-web-search
python -m jobfinder rank --max-rank 30
python -m jobfinder cover --format tex
python -m jobfinder cover --format tex --compile-pdf
python -m jobfinder export --csv
python -m jobfinder export --google-sheets
```

---

### 15.3 Cost-control flags

```bash
--max-rank 30
--max-cover-letters 10
--dry-run
--no-cover-letters
--include-phd-preferred
--include-handshake-csv
```

---

## 16. Suggested Project Structure

```text
fall-internship-finder/
  README.md
  pyproject.toml
  .env.example
  .gitignore

  config/
    sources.yaml
    settings.yaml

  profile/
    candidate_profile.md
    resume_data.json

  data/
    jobs.db
    manual_job_urls.txt
    handshake_exports/
      .gitkeep

  outputs/
    latest/
    YYYY-MM-DD/

  jobfinder/
    __init__.py
    __main__.py
    cli.py

    db.py
    models.py
    normalize.py
    filtering.py
    location.py
    logging_config.py

    collectors/
      __init__.py
      base.py
      serpapi_google_jobs.py
      serpapi_web_search.py
      greenhouse.py
      lever.py
      manual_urls.py
      generic_careers.py
      handshake_csv.py

    ai/
      __init__.py
      openai_client.py
      ranker.py
      cover_letters.py
      schemas.py
      prompts.py

    exporters/
      __init__.py
      csv_exporter.py
      google_sheets.py
      markdown_exporter.py
      latex.py

    notifications/
      __init__.py
      telegram.py
      email.py

  tests/
    test_normalize.py
    test_dedup.py
    test_filtering.py
    test_degree_filter.py
  test_work_authorization_filter.py
  test_availability_matching.py
  test_quality_filter.py
    test_location_advantage.py
    test_handshake_csv.py
    test_latex_cover_letters.py
    test_ai_ranking_cache.py
    test_ranker_schema.py
```

---

## 17. Dependencies

Use modern Python.

Recommended:

```toml
[project]
requires-python = ">=3.11"
dependencies = [
  "openai",
  "pydantic",
  "python-dotenv",
  "httpx",
  "beautifulsoup4",
  "lxml",
  "readability-lxml",
  "pandas",
  "sqlalchemy",
  "typer",
  "rich",
  "pyyaml",
  "tenacity",
  "google-api-python-client",
  "google-auth",
  "gspread"
]
```

Optional:

```toml
[project.optional-dependencies]
dev = [
  "pytest",
  "pytest-mock",
  "ruff",
  "mypy"
]
latex = [
  # no Python dependency required for basic .tex generation
]
```

PDF compilation should rely on a system LaTeX tool such as:

```text
latexmk
pdflatex
tectonic
```

But PDF compilation must be optional.

---

## 18. Logging and Error Handling

Use structured logs.

Every collector should:

- handle request errors
- retry with exponential backoff
- never crash the whole run because one source failed
- write collector errors to run summary
- continue with other collectors after failure

Use `tenacity` for retries.

Example failure behavior:

```text
Greenhouse collector failed for company X.
Continue with other collectors.
Record error in run_summary.json.
```

LaTeX failure behavior:

```text
.tex file generated successfully.
PDF compilation skipped or failed.
The run continues.
```

OpenAI failure behavior:

```text
Ranking failed for job X.
Store warning in job_events.
Continue with next job.
```

---

## 19. Cost Controls

The system must avoid sending every raw search result to OpenAI.

Cost-saving sequence:

```text
1. Keyword filter first
2. Degree filter before OpenAI
3. Deduplicate before OpenAI
4. Rank only new eligible/maybe jobs
5. Generate cover letters only for fit_score >= threshold
6. Cache rankings by job_id + description_hash + model
```

Add flags:

```bash
--max-rank 30
--max-cover-letters 10
--dry-run
--no-cover-letters
```

OpenAI calls should be cached by job ID and description hash. If the same job description has already been ranked, reuse the ranking.

---

## 20. Tests

Add tests for:

### 20.1 Normalization

```text
test_url_canonicalization_removes_tracking_params
test_title_normalization_collapses_synonyms
test_dedupe_hash_stable
```

### 20.2 Deduplication

```text
test_same_canonical_url_not_inserted_twice
test_same_company_title_location_deduped
test_alternate_source_added_to_job_sources
test_second_immediate_run_returns_zero_new_jobs
```

### 20.3 Filtering

```text
test_relevant_data_analyst_role_eligible
test_weak_timing_strong_role_maybe
test_senior_role_skipped
test_full_time_only_skipped
test_niche_ai_evaluation_role_marked_maybe
```

### 20.4 Degree filter

```text
test_hard_phd_required_skips_job
test_phd_preferred_marks_maybe
test_include_phd_preferred_flag
```

### 20.5 Location advantage

```text
test_hybrid_plano_role_gets_location_advantage
test_onsite_dallas_role_gets_location_advantage
test_remote_role_no_location_bump
test_out_of_state_role_no_location_bump
```

### 20.6 Handshake CSV

```text
test_handshake_csv_column_aliases
test_handshake_csv_missing_optional_fields
test_handshake_csv_dedupes_with_existing_job
```

### 20.7 OpenAI ranking cache

```text
test_ranking_cache_reused_for_same_description_hash
test_ranking_cache_missed_when_description_changes
```

### 20.8 LaTeX cover letters

```text
test_escape_latex_special_characters
test_cover_letter_tex_file_created
test_cover_letter_not_generated_for_low_score
test_pdf_compilation_is_optional
```

### 20.9 Ranker schema

```text
test_ranker_response_matches_schema
test_ranker_rejects_extra_fields
test_ranker_requires_location_and_deep_technical_fields
```

---

## 21. Acceptance Tests / Definition of Done

The project is done when:

1. `python -m jobfinder db init` creates all database tables, including `raw_jobs`, `jobs`, `job_sources`, `ai_rankings`, `runs`, and `job_events`.
2. `python -m jobfinder run --limit 20 --export-csv` runs without crashing.
3. Raw collector responses are stored in `raw_jobs`.
4. First run saves normalized jobs into SQLite.
5. Second immediate run does not show the same jobs again.
6. Duplicate jobs from multiple sources are linked in `job_sources`.
7. Handshake CSV ingestion works from `data/handshake_exports/*.csv`.
8. Hard PhD-required jobs are skipped before OpenAI ranking.
9. PhD-preferred jobs are flagged, not blindly discarded.
10. DFW hybrid/on-site roles receive a deterministic `location_advantage` flag.
11. Location advantage can bump final `fit_score` by +1, capped at 10.
12. AI ranking responses are cached by `job_id + description_hash + model`.
13. Deep technical roles involving AI evaluation, coding benchmarks, matrix operations, logic validation, or reasoning evaluation can pass the filter as `maybe`.
14. `python -m jobfinder run --limit 20 --rank --export-csv` creates ranked output.
15. `new_jobs_ranked.csv` contains at most the requested number of new jobs.
16. Fit scores and recommendations are valid JSON and stored in SQLite.
17. Cover letters are generated only for jobs with `fit_score >= cover_threshold` and `apply_recommendation == "apply"`.
18. Cover letters are saved as `.tex` files.
19. PDF compilation is optional and does not break the run if LaTeX is missing.
20. Google Sheet export works.
21. n8n can run the command and send a Telegram/email notification.
22. README explains:
    - setup
    - `.env` variables
    - how to run Phase 1 locally
    - how to import Handshake CSVs
    - how ranking works
    - how LaTeX cover letters work
    - how to later connect n8n
23. Tests cover normalization, deduplication, filtering, degree filtering, location advantage, Handshake CSV ingestion, ranking cache, and LaTeX cover letter generation.

---

## 22. Phased Build Plan

### Phase 1 — Local MVP

Build:

- SQLite schema
- raw job storage
- Handshake CSV collector
- normalization
- deduplication
- eligibility filtering
- degree filtering
- CSV export

No OpenAI yet.

Goal:

```bash
python -m jobfinder db init
python -m jobfinder run daily --include-handshake --no-serpapi-google-jobs --no-serpapi-linkedin-public
```

---

### Phase 2A - SerpAPI Collectors

Build:

- SerpAPI Google Jobs collector
- SerpAPI Google Search collector for public LinkedIn job URLs
- `config/sources.yaml` query loading
- mocked HTTP tests
- no LinkedIn login or scraping

Goal:

```bash
python -m jobfinder collect serpapi-google-jobs
python -m jobfinder collect serpapi-linkedin-public
```

---

### Phase 2B - Multi-Profile Search Infrastructure

Build:

- `profile/<profile_id>/` folders
- profile-specific `search_queries.yaml`
- profile-aware SerpAPI collection
- globally deduped jobs
- profile-specific discovery tracking in `job_profile_sources`

Goal:

```bash
python -m jobfinder profiles list
python -m jobfinder collect serpapi-google-jobs --profile data_analyst
python -m jobfinder collect serpapi-google-jobs --all-profiles
```

---

### Phase 2C - Daily-Style Orchestration Command

Build:

- `python -m jobfinder run daily`
- global, selected-profile, and all-profile run modes
- dated outputs under `outputs/YYYY-MM-DD/`
- latest outputs under `outputs/latest/`
- `run_summary.json`

No OpenAI ranking yet.

Goal:

```bash
python -m jobfinder run daily --all-profiles
python -m jobfinder run daily --include-handshake --no-serpapi-google-jobs --no-serpapi-linkedin-public
```

---

### Phase 3A - OpenAI Ranking Per Profile

Build:

- candidate profile loader for ranking
- `resume_data.json` loader
- OpenAI ranking with Structured Outputs and a Pydantic schema
- profile-specific ranking cache in `job_profile_matches`
- store profile-specific fit scores
- export ranked CSV/Markdown

No cover letters yet.

Goal:

```bash
python -m jobfinder run daily --all-profiles --rank
```

---

### Phase 3B - Real-World Ranking Validation and Quality Cleanup

Build:

- real profile content for saved profiles
- editable `search_intent` blocks for job type, remote preference, start date, locations, and keywords
- remote/start-date/work-authorization rules, including Green Card/no-sponsorship handling without treating permanent residency as U.S. citizenship
- LinkedIn public `/jobs/view/` filtering
- ranking consistency normalization so skipped jobs cannot keep top final scores
- LinkedIn public title/company cleanup from SerpAPI result titles and URLs

No cover letters yet.

Goal:

```bash
python -m jobfinder profiles preview-queries --profile data_analyst
python -m jobfinder collect serpapi-linkedin-public --profile data_analyst --max-raw 25
python -m jobfinder export top-jobs --profile data_analyst --ranked-only
```

---

### Phase 4A - Cover Letter TEX Generation

Build:

- cover letter generation for ranked jobs only
- OpenAI Structured Outputs for cover letter content
- Python-side LaTeX wrapping and escaping
- `.tex` file writing under `outputs/YYYY-MM-DD/cover_letters/<profile_id>/`
- cover letter `.tex` path storage in SQLite
- CSV and Markdown export of cover letter `.tex` paths

Goal:

```bash
python -m jobfinder cover profile --profile data_analyst --limit 3
python -m jobfinder cover all --limit-per-profile 3
```

Do not compile PDFs in Phase 4A.

---

### Phase 4B - PDF Compilation

Build:

- optional PDF compilation from generated `.tex` files
- graceful behavior if LaTeX is unavailable
- PDF path storage and export
- no OpenAI calls during compilation
- compile existing `.tex` files only

---

### Phase 5A - One-Command Daily Run Polish

Build:

- `python -m jobfinder run daily --all-profiles --rank --cover-letters --compile-pdfs --clean-output`
- fail-fast validation for API keys and LaTeX compiler availability
- cover-letter and PDF stages integrated into daily orchestration
- resilient exports after collection/ranking/cover/PDF failures
- `run_summary.json` sections for ranking, cover letters, PDFs, and exports

Goal:

```bash
python -m jobfinder run daily --profile data_analyst --rank --cover-letters --compile-pdfs --clean-output
python -m jobfinder run daily --all-profiles --rank --cover-letters --compile-pdfs --clean-output --max-raw-per-collector 25 --cover-letter-limit-per-profile 2
```

Phase 5A is complete. No scheduling or notifications are included.

---

### Phase 5B - Search Quality and Location Targeting

Build:

- explicit profile `location_policy`
- focused remote U.S. and DFW/Texas query generation
- public ATS/company search queries for Greenhouse, Lever, and Workday
- deterministic location classification before ranking
- ranking prompt rules for U.S.-remote, DFW/Texas local, non-U.S., and unknown-location roles
- action-oriented `top_jobs.md` filtering
- cross-profile Top Jobs deduplication with best profile and also-matched profiles
- stale cover-letter path hiding unless cover letters/PDFs are requested or explicitly shown
- run-summary location/source quality counters

Do not add notifications, Google Sheets, scheduling, or auto-apply in this phase.

---

### Phase 5C - Near Misses Review Queue

Build:

- `near_misses.md` under dated and latest output folders
- ranked maybe-job review queue with configurable limit and minimum score
- deterministic "why not top actionable" explanations from stored fields
- cross-profile deduplication with best profile and also-matched profiles
- daily-run integration enabled by default when `--rank` is used
- run-summary paths and counters for near misses

No additional OpenAI calls are required. `top_jobs.md` remains strict.

---

### Phase 5D - Notifications

Add:

- Telegram/email notification

---

### Phase 5E - Google Sheets / Reporting

Add:

- Google Sheets export
- richer reporting views

---

### Phase 6 - Scheduling + Automation

Add:

- n8n daily run or another scheduler
- scheduled execution of the Phase 5A daily command

Goal:

```text
n8n Schedule Trigger
→ Execute Python command
→ Read outputs/latest/run_summary.json
→ Notify Arya
```

---

## 23. Prompt for Codex / Claude Code

Paste this into Codex or Claude Code:

```text
Build a Python project called fall-internship-finder.

The goal is to find Fall 2026 / September–December internship and co-op roles for Arya Kalantari, store all discovered jobs in SQLite, avoid showing duplicates, rank jobs using the OpenAI API against a candidate profile, generate LaTeX cover-letter drafts for strong matches, and export clean results to CSV/Google Sheets. The system must not auto-apply to jobs.

Use this architecture:
Python collectors → raw job storage → normalization → SQLite deduplication → filtering → OpenAI ranking → deterministic score adjustments → LaTeX cover letter generation → CSV/Google Sheets export → n8n scheduler/notification later.

Important safety rules:
Do not build a bot that logs into LinkedIn or Handshake.
Do not click Apply or Easy Apply.
Do not bypass CAPTCHA, paywalls, login restrictions, SSO, or anti-bot protections.
Do not fabricate qualifications, work authorization, certifications, degrees, or employment history.
Use public search APIs, public ATS APIs, company career pages, manually provided URLs, and manually exported Handshake CSV files only.

Create this project structure:

fall-internship-finder/
  README.md
  pyproject.toml
  .env.example
  .gitignore
  config/sources.yaml
  config/settings.yaml
  profile/candidate_profile.md
  profile/resume_data.json
  data/manual_job_urls.txt
  data/handshake_exports/.gitkeep
  jobfinder/
    __main__.py
    cli.py
    db.py
    models.py
    normalize.py
    filtering.py
    location.py
    logging_config.py
    collectors/
      base.py
      serpapi_google_jobs.py
      serpapi_web_search.py
      greenhouse.py
      lever.py
      manual_urls.py
      generic_careers.py
      handshake_csv.py
    ai/
      openai_client.py
      ranker.py
      cover_letters.py
      schemas.py
      prompts.py
    exporters/
      csv_exporter.py
      google_sheets.py
      markdown_exporter.py
      latex.py
    notifications/
      telegram.py
      email.py
  tests/
    test_normalize.py
    test_dedup.py
    test_filtering.py
    test_degree_filter.py
  test_work_authorization_filter.py
  test_availability_matching.py
  test_quality_filter.py
    test_location_advantage.py
    test_handshake_csv.py
    test_latex_cover_letters.py
    test_ai_ranking_cache.py
    test_ranker_schema.py

Implement these CLI commands using Typer or argparse:
- python -m jobfinder db init
- python -m jobfinder collect
- python -m jobfinder rank
- python -m jobfinder cover
- python -m jobfinder export
- python -m jobfinder run --limit 20 --rank --cover-letters --cover-format tex --cover-threshold 7 --export-csv

Database:
Use SQLite. Create raw_jobs, jobs, job_sources, ai_rankings, runs, and job_events tables.
Deduplicate by canonical_url and by normalized company + title + location hash.
If a job was seen before, update last_seen_at and add/update job_sources but do not output it as new.

Collectors:
1. SerpAPI Google Jobs collector
2. SerpAPI web search collector for public LinkedIn job URLs, using site:linkedin.com/jobs/view queries
3. Greenhouse public job board collector
4. Lever public postings collector
5. Manual URL collector from data/manual_job_urls.txt
6. Handshake CSV collector from data/handshake_exports/*.csv
7. Generic public careers-page collector if feasible

Filtering:
Prioritize roles containing data analyst, data analytics, business intelligence, BI, analytics intern, analytics co-op, data science intern, machine learning intern, FP&A intern, AI evaluation, coding benchmark, model evaluation, LLM evaluation, and data quality.
Prioritize timing terms: Fall 2026, fall, September, December, co-op, off-cycle.
Exclude or penalize senior, staff, principal, manager, director, full-time only, 3+ years, 5+ years.
Hard-skip clear PhD-required jobs before OpenAI ranking.
Flag PhD-preferred jobs instead of blindly deleting them.
Allow niche AI/model-evaluation jobs to pass as maybe when descriptions mention benchmarks, reasoning, logic, code quality, matrix operations, numerical methods, optimization, rubrics, test cases, or model outputs.

Location advantage:
Add deterministic DFW location detection. Hybrid/on-site jobs in Dallas, Richardson, Plano, Frisco, Irving, Addison, Carrollton, Allen, McKinney, Lewisville, Fort Worth, Arlington, or DFW should get location_advantage = true.
After OpenAI returns a base score, Python should add +1 to final fit_score if location_advantage is true, capped at 10.

Work authorization and availability:
profile/resume_data.json should include verified work authorization and availability fields. If verified, use Permanent Resident (Green Card) - No Sponsorship Required as an advantage when job descriptions mention sponsorship restrictions. Do not confuse permanent residency with U.S. citizenship. If a role requires U.S. citizenship, security clearance, ITAR/export-control eligibility, or U.S. person status, flag it with a warning and do not claim eligibility unless explicitly verified. Use the availability date August 15, 2026 when role timing makes it relevant.

OpenAI ranking:
Read profile/candidate_profile.md and profile/resume_data.json.
For each eligible/maybe new job, send the candidate profile and job description to OpenAI.
Return strict JSON with:
fit_score, apply_recommendation, priority, fit_reason, matched_skills, missing_requirements, resume_keywords_to_emphasize, cover_letter_angle, location_advantage, location_reason, deep_technical_match, deep_technical_match_reason, degree_warning, work_authorization_match, work_authorization_reason, availability_match, availability_reason, citizenship_clearance_warning, warnings.
Do not invent candidate facts.
Cache rankings by job_id + description_hash + model in ai_rankings.

Deep technical context:
resume_data.json should contain a deep_technical_context array including Singular Value Thresholding / low-rank matrix completion, Hilbert-style axiomatic proofs / formal logic, and SVD-based constrained solution construction.
If a job description involves AI evaluation, coding benchmarks, reasoning validation, mathematical correctness, matrix operations, optimization, logic validation, numerical methods, test cases, or model-output evaluation, the ranking prompt should cross-reference this deep technical context.

Cover letters:
Generate only for jobs with final fit_score >= 7 and apply_recommendation == "apply".
OpenAI should generate only the cover letter body, not LaTeX.
Python should escape LaTeX special characters and wrap the body in a stable letter template.
Save .tex files to outputs/YYYY-MM-DD/cover_letters/company_role.tex.
Optionally compile PDF only if a LaTeX compiler is available.
Do not fail the run if PDF compilation is unavailable.
If the job mentions sponsorship/work authorization and verified no-sponsorship authorization is present, mention it naturally. If location_advantage is true, mention DFW local readiness and reliable transportation. If role timing aligns with availability, mention the exact availability date.

Outputs:
Each run creates:
outputs/YYYY-MM-DD/run_summary.json
outputs/YYYY-MM-DD/new_jobs.csv
outputs/YYYY-MM-DD/new_jobs_ranked.csv
outputs/YYYY-MM-DD/top_jobs.md
outputs/YYYY-MM-DD/cover_letters/
Also update outputs/latest/ with the newest run files.

Cost controls:
Do not send every raw job to OpenAI.
First store raw jobs, normalize, deduplicate, degree-filter, and keyword/semantic-filter.
Rank at most --max-rank jobs.
Generate at most --max-cover-letters cover letters.
Cache rankings by job_id and description hash.

Acceptance criteria:
1. First run stores jobs in SQLite and exports CSV.
2. Second immediate run does not show the same jobs again.
3. Duplicate jobs from multiple sources are linked in job_sources.
4. Handshake CSV ingestion works.
5. Hard PhD-required jobs are skipped before OpenAI ranking.
6. DFW hybrid/on-site roles get location_advantage.
7. Verified work authorization and availability are used only when present in resume_data.json.
8. U.S. citizenship / security-clearance requirements are flagged separately and not confused with green card status.
9. AI rankings are cached.
10. new_jobs_ranked.csv contains base_fit_score and final fit_score.
11. Cover letters are generated only for fit_score >= 7.
12. Cover letters are saved as .tex files.
13. PDF compilation is optional.
14. README explains setup, .env variables, how to run, Handshake CSV import, ranking, LaTeX cover letters, and n8n automation.
15. Tests cover normalization, deduplication, filtering, degree filter, work authorization guardrails, location advantage, Handshake CSV, ranking cache, and LaTeX cover letters.

Build incrementally. Do not implement all collectors before the MVP works. Prioritize correctness, deduplication, and reliable local outputs first.
```

---

## 24. Final Strategic Additions

Add these final strategic profile fields and filters before handing the project to Codex or Claude Code.

### 24.1 Verified work authorization advantage

Add to `profile/resume_data.json` only if factually true:

```json
"work_authorization": {
  "status": "Permanent Resident (Green Card) - No Sponsorship Required",
  "requires_sponsorship": false,
  "can_work_in_us_without_sponsorship": true,
  "is_us_citizen": false,
  "verified": true,
  "note": "Permanent residency is not the same as U.S. citizenship."
}
```

Ranking should treat verified no-sponsorship work authorization as an advantage when job descriptions mention sponsorship restrictions. Cover letters should mention it only when relevant.

### 24.2 Precise availability date

Add to `profile/resume_data.json`:

```json
"availability": {
  "preferred_start_date": "2026-08-15",
  "availability_statement": "Available to begin full-time or part-time work immediately starting August 15, 2026.",
  "fall_2026_ready": true
}
```

Use this in rankings and cover letters when a role mentions Fall 2026, September start, co-op timing, or internship availability.

### 24.3 DFW cover-letter language

If `location_advantage = true`, the cover letter prompt should explicitly use the local advantage:

```text
If location_advantage is true, explicitly state in the cover letter that the candidate is already locally established in the DFW metroplex with reliable transportation and is ready for immediate hybrid/on-site integration.
```

### 24.4 Citizenship and security-clearance guardrail

Add a guardrail because green card / permanent residency does not automatically satisfy roles requiring U.S. citizenship or security clearance.

If the job mentions U.S. citizenship, security clearance, ITAR/export control, or U.S. person requirements, store a warning and do not let the cover letter claim eligibility unless `resume_data.json` explicitly verifies it.

### 24.5 Optional unpaid / low-quality internship filter

Add a quality filter to flag internships that are unlikely to be worth applying to:

```python
LOW_QUALITY_ROLE_WARNING_KEYWORDS = [
    "unpaid",
    "academic credit only",
    "school credit only",
    "commission only",
    "1099",
    "independent contractor",
    "door-to-door",
    "sales internship",
    "brand ambassador"
]
```

Behavior:

- Do not automatically delete these unless the user chooses strict filtering.
- Set `quality_warning` and lower priority.
- Add CLI flag `--include-low-quality-roles`.

This helps avoid wasting time on roles that are technically internships but not aligned with Data Analyst / Data Science / ML goals.

---

## 25. What to Give n8n After Python Works

After the Python project works, build this n8n workflow:

```text
Schedule Trigger
→ Execute Command:
  cd /path/to/fall-internship-finder &&
  python -m jobfinder run --limit 20 --rank --cover-letters --cover-format tex --export-csv --export-google-sheets
→ Read outputs/latest/run_summary.json
→ If total_new_inserted > 0:
     Send Telegram/email summary
  Else:
     Send "No new jobs today"
```

Telegram message:

```text
{{total_new_inserted}} new Fall 2026 internships found.

Top matches:
{{top_jobs}}

Cover letters generated: {{total_cover_letters}}
Google Sheet updated.
```

---

## 26. Final Build Advice

Start with the MVP only.

Do not begin with n8n, Google Sheets, PDF compilation, or every collector.

The first successful milestone should be:

```bash
python -m jobfinder db init
python -m jobfinder run --limit 20 --export-csv --include-handshake-csv
```

Then immediately run the same command again and confirm:

```text
0 new jobs
```

If that works, the project has a real foundation.
