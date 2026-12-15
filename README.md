# LUMEN

LUMEN is a student-facing academic support system that detects emerging academic difficulty against a student's own baseline, explains the evidence behind each finding, and guides the student to a concrete next step.

## Architecture

- **Campus LMS Demo Server (`apps/campus_lms`, port `8002`)**: Separate FastAPI application seeded with 4 courses (`Database Systems`, `Probability and Statistics`, `Operating Systems`, `Computer Networks`), assessments, submissions, attendance, weekly activity, OAuth consent/token endpoints, paginated REST endpoints, simulated week clock (`/console/clock`), and an instructor console (`/console`) that emits HMAC-SHA256 signed webhooks.
- **LUMEN Backend (`backend`, port `8000`)**: Python 3.11 + FastAPI + SQLAlchemy 2 (SQLite default, Postgres-ready via `LUMEN_DATABASE_URL`). Includes data-driven JSON field mapping, incremental sync cursors, exponential backoff and `Retry-After` handling, dead-letter capture and replay, HMAC-SHA256 webhook verification with replay protection, deterministic median/MAD + EWMA + CUSUM signal processing, transparent rule-based pattern detection (`P1`, `P2`, `P3`), Context Capsules, Recovery Runway arithmetic, and Server-Sent Events (`/v1/stream`).
- **LUMEN Frontend (`frontend`, port `5173`)**: React 18 + TypeScript strict + Vite + Tailwind + Recharts + `lucide-react` with bundled `@fontsource/sora` and `@fontsource/inter` fonts. Includes Home, Academic Health, Action Plan, My Progress, Integrations, public `/capsule/:token` viewer, and a `Ctrl+Shift+D` Presenter Console.
- **Integration & Privacy**: `DemoCampusLmsAdapter` (`campus_lms`), `CanvasFormatRestAdapter` (`canvas_rest`), `MoodleWebServiceAdapter` (`moodle_ws`), and `CsvAdapter` (`csv_upload`) with JSON mapping specs in `backend/config/mappings/`.
- **Track 02 Wellbeing Early Warning (`backend/app/wellbeing/`)**: Separate SQLite database (`data/wellbeing.db`), adaptive check-ins (`stress`, `connection`, plus adaptive `overwhelm`, `routine`, optional `financial_strain`), Fernet-encrypted notes (`LUMEN_WELLBEING_FERNET_KEY`), argon2-hashed passwords, RBAC policy module (`backend/app/wellbeing/policy.py`), Campus Services request tracking, Campus Directory (`backend/config/campus_directory.yaml`), and non-real-time safety links (`backend/config/helplines.yaml`).

## Consent and Data Minimisation (Not Legal Advice)

The following design choices support student consent and data minimisation in plain operational terms (this description is engineering documentation, **not legal advice**):

1. **Separate database (`wellbeing.db`)**: Self-reported check-in ratings and encrypted notes live in `data/wellbeing.db`, isolated from academic LMS records in `lumen.db`, so staff workflows cannot query check-in answers.
2. **Adaptive check-in and skippable items**: Only `stress` and `connection` are shown weekly; `overwhelm` and `routine` appear only when a core rating shifts by at least 1 point, a finding is open, or every fourth check-in. Every item can be skipped with `Prefer not to say`, and unasked or skipped items are stored as `NULL` and never treated as a signal.
3. **Field-level encryption and no text analysis**: Optional check-in notes are encrypted with Fernet (`cryptography`) using `LUMEN_WELLBEING_FERNET_KEY` before writing to `wellbeing.db` and are never scanned or analysed.
4. **Explicit per-scope consent with deletion on revoke**: Students control four scopes (`checkins`, `support_request_sharing`, `capsule_sharing`, and `staff_contact_suggestion`, which starts off by default). Revoking any scope deletes that scope's stored records.
5. **Trend-only Context Capsule sharing**: Staff roles (`services_staff`, `services_manager`, `admin`) have no endpoint that returns individual check-in ratings or notes. Sharing happens only when a student explicitly attaches a Context Capsule to a support request, with `wellbeing_trend` off by default and carrying trend statements only.
6. **Configurable retention (`WELLBEING_RETENTION_DAYS`, default `180`)**: Old check-ins, resolved requests, and resolved findings are removed by the retention job (`backend/app/wellbeing/retention.py`), and sensitive actions are written to `wellbeing_audit_log`.

## Wellbeing Engine Constants

- `backend/config/wellbeing_engine.yaml`: `MIN_OBS: 3`, `sigma_floor: 0.5`, `K: 0.5`, and final tuned `H: 3.5` (raised from `3.0` so a single-week 2-point jump stays at `3.5` without firing a CUSUM alarm while sustained 2+ check-in shifts trigger `W1`/`W2`). Single-signal shifts never exceed a `watching` note.
- Before deploying, populate real phone numbers in `backend/config/helplines.yaml` (left blank intentionally so no numbers are guessed).

## Commands

Run all three servers (Campus LMS `8002`, LUMEN API `8000`, Vite `5173`):

```bash
make dev
# or
npm run dev
```

Seed all 12 demo students into LUMEN through Campus LMS OAuth and paginated REST sync, plus wellbeing histories into `data/wellbeing.db`:

```bash
make seed
# or
npm run seed
```

Wipe all demo academic and wellbeing databases (`data/campus_lms.db`, `data/lumen.db`, `data/wellbeing.db`) and re-seed cleanly in under 10 seconds:

```bash
make reset
# or
npm run reset
```

Run tests, independent evaluation (`eval/run_eval.py` -> `eval/report.md`), and verification gates:

```bash
make test
# or
npm test
```

- `make verify` / `npm run verify`: Runs `check_no_comments.py`, `check_ui_strings.py`, `check_helplines.py`, `check_readability.py`, `check_hardcoding.py`, `pytest`, `eval/run_eval.py` (including the 80-student academic comparison vs static cutoffs, no-action control arm, 400-student wellbeing benchmark, and `eval/report.md` generation), and frontend `tsc --noEmit && vite build`.
- `python scripts/verify_playwright.py`: Runs full Playwright multi-width (`390px`, `768px`, `1280px`) screenshot + Deque `axe` WCAG 2A/AA + chart table toggle + multi-role student-first flows (Sneha, Aanya, Rahul, Priya).
- `python scripts/generate_api_client.py`: Regenerates `frontend/src/api.generated.ts` from FastAPI's OpenAPI specification.
- **Offline-safe startup**: UI fonts (`@fontsource/sora` and `@fontsource/inter`), YAML/JSON config files, and SQLite databases live locally with no CDN or runtime LLM calls required; `make dev` automatically runs initial seeding if `data/lumen.db` or `data/wellbeing.db` is missing.

## Deploying to Vercel

This repository includes `vercel.json`, `api/index.py` (LUMEN Student API), and `api/campus.py` (optional standalone Campus Portal entrypoint):

1. Import `https://github.com/ananyamarghade/LUMEN-Campus-Support` into Vercel as a Vite/Python project (root directory `.`). Vercel reads `vercel.json`, builds `frontend/dist`, and deploys `/v1/*` and `/health` via `api/index.py`.
2. **Demo mode on Vercel**: When `VERCEL=1` is present and no external DB URL is supplied, SQLite files and keys use `/tmp/lumen_data` and auto-seed the demo student/wellbeing data on cold start (ephemeral per serverless instance).
3. **Persistent deployment env vars (recommended)**: Configure `LUMEN_DATABASE_URL`, `LUMEN_WELLBEING_DB_URL` (Postgres), `LUMEN_WELLBEING_FERNET_KEY`, `LUMEN_SESSION_SECRET`, `LUMEN_WEBHOOK_SECRET`, and `COOKIE_SECURE=true` in Vercel Project Settings.
4. **Campus Portal**: Deploy `apps/campus_lms` either locally via `make dev` or as a second Vercel Python project pointing to `api/campus.py`, then set `CAMPUS_LMS_URL` and `LUMEN_API_URL` between the two projects.

## Role Matrix (`backend/config/policy_matrix.yaml`)

| Role | Portal | Allowed Capabilities | Strict Isolation & Redlines |
| --- | --- | --- | --- |
| `student` | Student App (`5173`) | Home check-in, Academic Health, Action Plan, My Progress, Privacy Centre (consent/export/delete), Context Capsules, urgent request button, Integrations | Cannot sign in to Campus Portal (`403`); sees only personal baseline & records |
| `instructor` | Campus (`/console`) | Courses, Gradebook, Assignments, Attendance, Activity, simulated week clock, webhook delivery trigger | Zero access to support requests, check-ins, officer reviews, or on-call queues |
| `desk_staff` / `services_staff` | Campus (`/desk`) | Filter & triage own desk queue, view attached Context Capsule sections, encrypted desk-only internal notes, follow-up due dates, redirect across desks, close with outcome | Cross-desk requests return `403`; zero access to check-in answers or other desks' notes |
| `support_officer` | Campus (`/officer`) | Review explicitly requested contact or `officer_review`-consented sharp academic changes with evidence & rivals; Approve (creates `CAS-` desk case), Redirect, or Dismiss with reason | Never sees individual check-in answers, encrypted notes, or substance-use explanations |
| `on_call_responder` | Campus (`/oncall`) | Triage urgent help requests (`Acknowledge`, `Escalate`, `Close`, action note) | Sees contact reference, request timestamp, and status only; zero academic/check-in data |
| `services_manager` | Campus (`/desk/insights`, `/desk`) | Aggregate per-desk counts, open >7d, median first-response/close days, closure answer breakdown, CSV export, audit log | Breakdowns under `5` suppressed (`Not enough requests to show`); zero student identities |
| `campus_admin` / `admin` | Campus (`/admin`) | OAuth grant revocation, webhook pause/resume/retry, user/role upsert, audit log, retention job status/run | Blocked (`403`) from reading individual request contents, notes, or check-in answers |

## What Is Demo Data & Adapter Status

- **Demo Data (Seeded via Campus LMS & Services, never hardcoded in UI/engine)**: 15 demo students (`DEMO_ACCOUNTS.md`, gitignored), 4 courses, assessments, submissions, attendance, weekly activity, check-in histories, and seeded support requests are loaded dynamically by `make seed` / `make reset`. Credentials live in `DEMO_ACCOUNTS.md` and never appear on login screens.
- **Demo Case-Management Stand-In**: The Campus Student Services portal (`/desk`, `/officer`, `/oncall`, `/desk/insights`) is a local demonstration desk standing in for an external institutional case-management platform, named honestly in the Integrations view and documentation.
- **Grievance Routing**: Ragging and harassment concerns route to an external Campus Grievance Cell entry in `backend/config/helplines.yaml` rather than being modelled as a Student Services desk.
- `DemoCampusLmsAdapter` (`campus_lms`): Full OAuth consent/token exchange, paginated REST sync with `since` cursors, and live HMAC-SHA256 webhooks against `apps/campus_lms`.
- `CanvasFormatRestAdapter` (`canvas_rest`) and `MoodleWebServiceAdapter` (`moodle_ws`): Configurable base URL and token with JSON mapping specs in `backend/config/mappings/`. **Note:** Adapters for Canvas and Moodle formats are tested against recorded fixture payloads only.
- `CsvAdapter` (`csv_upload`): CSV import with mapping preview and dead-letter capture on validation errors.

## Live Demo Walkthrough

1. Start all services with `npm run dev` and seed via `npm run seed`.
2. Open `http://127.0.0.1:5173/` (default persona: Aanya Sharma, initially inside her personal baseline).
3. Open Campus LMS Instructor Console at `http://127.0.0.1:8002/console` and submit Aanya Sharma's score (`66`) on `CS301-A5` (`Query Optimization Lab`).
4. Campus LMS emits a signed `score_posted` webhook; LUMEN recomputes her `score_ratio` CUSUM and updates her screen over SSE within seconds (`P1 Subject difficulty` in `Database Systems`, `strong`).
5. Inspect **Academic Health** for her signal band chart, evidence ledger, and **Recovery Runway** (`Back inside your usual range at 77% or above`).
6. Press `Ctrl+Shift+D` to open the **Presenter Console** and switch to **Rohan Verma** (`COMPOUND`: `P2` workload collision followed by `P1` in `Probability and Statistics`), **Meera Nair** (`AMBIGUOUS`, resolved by the clarifying question), or **Priya Menon** (`MULTIPLE_PERSISTENT` wellbeing findings with steady academics and a 9-day open counselling request).

## Evaluation and Limitations

- **Independent Benchmark (`eval/independent_eval.py`, output in `eval/report.md`)**: Evaluates 80 independent academic archetype students across `HEALTHY`, `INCIDENT`, `INSUFFICIENT_EVIDENCE`, `P1`, `P2`, `P3`, `COMPOUND`, and `AMBIGUOUS`, plus 400 wellbeing students over 12 weeks across `steady`, `one_off_spike`, `W1`, `W2`, `W3`, `compound`, and `recovering` with missing check-in rates from `0%` to `40%`, confusion matrix, persistence ablation, and privacy checks.
- **Personal baseline limitation**: Because LUMEN compares every signal solely against each student's own personal baseline without peer/cohort norms or demographic variables, persistently low academic scores from week 1 do not trigger CUSUM alarms (mitigated only by the low-priority academic pass-mark note).
- **Non-clinical scope**: Self-reported check-in items are not a validated clinical or diagnostic instrument, optional encrypted notes are never scanned or analysed, and LUMEN is not monitored in real time; emergency helpline numbers in `backend/config/helplines.yaml` must be configured before deployment.
- **Adapter scope**: Live OAuth/REST/webhook sync runs against `apps/campus_lms`; `CanvasFormatRestAdapter` and `MoodleWebServiceAdapter` are tested against recorded fixture payloads only.
