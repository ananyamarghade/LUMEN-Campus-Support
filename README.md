<div align="center">

<p>
  <img src="docs/assets/lumen-logo.jpg" alt="LUMEN Logo" width="84" />
</p>

<h1>LUMEN</h1>

<p><strong>Notice early. Explain calmly. Keep the student in control.</strong></p>

<p>
  <img src="https://img.shields.io/badge/Python-3.11-0B2A3A?style=flat-square" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/FastAPI-REST_%2B_SSE-032D42?style=flat-square" alt="FastAPI REST + SSE" />
  <img src="https://img.shields.io/badge/React_18-TypeScript_Strict-0B2A3A?style=flat-square" alt="React 18 TypeScript Strict" />
  <img src="https://img.shields.io/badge/Engine-Median%2FMAD_%2B_CUSUM-5ED34A?style=flat-square&labelColor=0B2A3A" alt="Median/MAD + CUSUM" />
  <img src="https://img.shields.io/badge/ML_%26_LLMs-Zero-2B6CB0?style=flat-square" alt="Zero ML Zero LLMs" />
  <img src="https://img.shields.io/badge/Deploy-Vercel_Ready-0B2A3A?style=flat-square" alt="Vercel Ready" />
</p>

<p>
  <a href="#1-problem-statement">Problem</a> &middot;
  <a href="#2-solution-overview">Solution</a> &middot;
  <a href="#3-key-features">Features</a> &middot;
  <a href="#4-system-architecture">Architecture</a> &middot;
  <a href="#5-tech-stack">Tech Stack</a> &middot;
  <a href="#6-installation-and-setup">Setup</a> &middot;
  <a href="#7-usage-instructions">Usage</a> &middot;
  <a href="#8-results-and-evaluation">Evaluation</a> &middot;
  <a href="#9-project-directory-structure">Directory</a> &middot;
  <a href="#10-limitations-and-future-work">Limitations</a> &middot;
  <a href="#11-references-and-acknowledgements">References</a> &middot;
  <a href="#12-license-and-contribution-guidelines">License &amp; Contributing</a>
</p>

</div>

---

## Hero & Demo Preview

<p align="center">
  <img src="docs/assets/lumen-hero.svg" alt="LUMEN Hero Banner — Personal Baseline Band and Calm Explanation" width="100%" />
</p>

> [!NOTE]
> **Live Student Interface Showcase (`1280px` desktop renders captured from the running Vite + FastAPI app):**  
> Left: **Home** (`This week at a glance` with personal ranges, direction badges, missing-week gaps, and table toggles) · Center: **Academic Health** (evidence ledger comparing `Supports this` vs `Argues against this` and `Why not` rivals) · Right: **Action Plan** (weight-ordered 14-day tasks with `Why am I seeing this?` transparency).

| Home Dashboard | Academic Health & Evidence Ledger | Action Plan & Next Steps |
| :---: | :---: | :---: |
| ![LUMEN Student Home](docs/assets/preview-home.png) | ![LUMEN Academic Health](docs/assets/preview-academic-health.png) | ![LUMEN Action Plan](docs/assets/preview-action-plan.png) |

---

<h2 id="1-problem-statement">1. Problem Statement</h2>

Campus academic and wellbeing support systems commonly run into three structural gaps:

1. **Fixed cutoffs fire too late.** Conventional alerts (`marks < 40%` or `attendance < 75%`) miss a student whose marks drop quietly from `84%` to `66%` or whose weekly submissions slip from 20 hours early to 20 hours late while overall grades still look acceptable.
2. **Opaque prediction erodes trust.** Black-box models and peer/cohort comparisons assign opaque scores or demographic comparisons without explaining *why* an adjustment happened, which evidence argues against it, or what concrete action helps next.
3. **Students must repeat their story across fragmented desks.** When a student seeks help across Academic Flexibility, Financial Aid, Hostel Welfare, or Counselling, staff work in silos with little visibility into what changed, while sensitive self-reported wellbeing check-ins risk leaking into staff workflows.

---

<h2 id="2-solution-overview">2. Solution Overview</h2>

**LUMEN** is a student-facing, deterministic academic and wellbeing early-support system built around transparent personal baselines, explicit rival hypotheses, and strict privacy boundaries:

| Comparison Axis | Static Cutoff Rules | Black-Box Predictive Tools | LUMEN |
| --- | --- | --- | --- |
| **Comparison Standard** | Fixed global thresholds | Cohort averages & demographics | **Student's own personal range** (`median / 1.4826 * MAD + EWMA + CUSUM`) |
| **Inference Engine** | Simple threshold checks | ML classifiers or LLMs | **Zero ML, zero LLMs** — replayable YAML rules over canonical event logs |
| **Explanation Clarity** | Generic alert banner | Unexplained numeric score | **Evidence Ledger** (`Supports`, `Argues against`, `Why not rival`) + label-only strength (`weak` / `moderate` / `strong`) |
| **Wellbeing & Privacy** | Usually coupled to LMS | Free-text scanning or broad staff visibility | **Isolated `wellbeing.db`**, Fernet notes (never scanned), delete-on-revoke consent, zero staff check-in access |
| **Support Handoff** | Separate intake at every office | Staff-driven escalation | **One Story, Every Desk:** student-curated Context Capsule that follows redirects and logs every desk read |

---

<h2 id="3-key-features">3. Key Features</h2>

### Track 01 — Personal Academic Intelligence

<p align="center">
  <img src="docs/assets/signal-cusum-explainer.svg" alt="How LUMEN reasons from personal baseline and CUSUM to evidence ledger and Recovery Runway" width="100%" />
</p>

- **Zero Manual Data Entry:** Course enrollments, assessments, submissions, marks, attendance, and weekly activity arrive exclusively via OAuth-consented REST sync, CSV mapping previews, or HMAC-SHA256 webhooks.
- **Five Course Signals:** `score_ratio`, `lateness_h`, `activity_log`, `attendance_rate`, and `load_index` calibrated strictly against each student's own initial median and MAD (`engine.yaml`).
- **Competing Pattern Explanations (`P1–P3`):** Weighs required, supporting, and counter-evidence rules for **P1 Subject difficulty**, **P2 Workload collision**, and **P3 Disengagement drift**, ordering multi-pattern cases cleanly (`COMPOUND`) without implying causation.
- **One Clarifying Question (`AMBIGUOUS`):** When top patterns sit within `0.15`, LUMEN asks the single question with maximum expected margin gain (capped `+/- 0.20`, tagged `You told us`, never overriding strong data).
- **Recovery Runway:** Plain weighted arithmetic over course assessments (`Back inside your usual range at 77% or above`), labelled explicitly as a planning calculation.

### Track 02 — Confidential Wellbeing, Privacy & Campus Support

<p align="center">
  <img src="docs/assets/privacy-capsule-flow.svg" alt="Isolated wellbeing database, Context Capsule controls, and redirect access log" width="100%" />
</p>

- **Adaptive Check-In Under 60 Seconds:** Shows two weekly core ratings (`stress` and `connection`) plus `"What would help most this week?"`; reveals `overwhelm` and `routine` only when a core item moves `>= 1` point, a finding is active, or every fourth check-in. Every item is skippable (`Prefer not to say`), and missed weeks stay blank gaps with zero streak penalties.
- **Wellbeing Patterns (`W1–W4`) & Service Friction:** Detects **W1 Strain building**, **W2 Pulling away**, **W3 Support friction** (desk unacknowledged `> 7` days or redirected `2+` times), and **W4 Multiple persistent**, plus *"These happened in the same weeks"* when `W1` coincides with a `P2` deadline surge.
- **Context Capsule ("One Story, Every Desk"):** Students toggle exactly which sections to share (wellbeing trends off by default), generate expiring revocable links (`/capsule/:token`), print/save as PDF, and attach one capsule across multiple support requests — automatically following desk redirects and recording every desk view.
- **Closed-Loop Request Tracker & Urgent Safeguarding:** Five-stage stepper (`Sent`, `Seen`, `With a person`, `Follow-up`, `Closed`), typical desk response wait markers, rate-limited 48-hour follow-up, closure verification (`"Partly"` or `"No"` reopens and notifies the desk), persistent *"Need to talk to someone now?"* safety banner (`helplines.yaml` + external Grievance Cell contact), and a priority `"I need urgent help now"` route to On-Call Responders.

### Campus Portals & Accessibility

- **Seven-Role Portal Suite (`apps/campus_lms`):** Dedicated workflows for **Instructors**, **8 Config-Driven Desk Staff**, **Support Officers**, **On-Call Responders**, **Services Managers** (privacy threshold hiding counts `< 5`), and **Campus Admins**.
- **Accessible Charts & Offline Design System:** Responsive `390px / 768px / 1280px` UI using bundled `@fontsource/sora` & `@fontsource/inter` fonts, skeleton loaders matching chart shapes, high-contrast WCAG AA tokens, and a `"Show as table"` toggle on every chart.

---

<h2 id="4-system-architecture">4. System Architecture</h2>

### Platform Data & Privacy Flow

```mermaid
flowchart LR
    LMS["Campus LMS & Student Services (:8002)"]
    ING["Integration Layer (OAuth, Cursors, JSON Mappings, Dead Letters, HMAC Webhooks)"]
    ACAD["Track 01: Academic Engine (lumen.db)"]
    WELL["Track 02: Wellbeing Engine (wellbeing.db isolated)"]
    CAP["Context Capsule Service (Expiring Token + Per-Desk Audit)"]
    API["FastAPI + RBAC Policy Matrix (/v1 REST & SSE :8000)"]
    UI["Student Web App (React 18 + TS + Recharts :5173)"]

    LMS -->|"Signed Webhooks & Paginated REST"| ING
    ING -->|"Canonical Events"| ACAD
    UI -->|"Adaptive Weekly Check-In"| WELL
    ACAD -->|"Steady Context & Same-Week Link"| WELL
    ACAD --> CAP
    WELL -->|"Trend Statements Only (Off by Default)"| CAP
    ACAD --> API
    WELL --> API
    CAP -->|"Follows Desk Redirects"| LMS
    API -->|"Live SSE Updates"| UI
```

### Finding State Lifecycle & Cross-Desk Support Sequence

```mermaid
stateDiagram-v2
    [*] --> INSUFFICIENT_EVIDENCE: "< 3 baseline observations"
    INSUFFICIENT_EVIDENCE --> HEALTHY: "Personal band ready"
    HEALTHY --> INCIDENT: "Single brief shift"
    HEALTHY --> AMBIGUOUS: "Top rival margin < 0.15"
    HEALTHY --> CLEAR: "Top pattern margin >= 0.15"
    AMBIGUOUS --> CLEAR: "1 clarifying answer (+/- 0.20 cap)"
    CLEAR --> COMPOUND: "2nd pattern >= 0.45 (ordered by onset)"
    INCIDENT --> HEALTHY: "2 consecutive calm readings"
    CLEAR --> HEALTHY: "Post-action recovery confirmed"
```

```mermaid
sequenceDiagram
    participant S as Student
    participant C as Context Capsule
    participant D1 as Desk 1 (e.g. Academic Flexibility)
    participant D2 as Desk 2 (Student Affairs)
    participant M as Services Manager

    S->>C: Selects sections (wellbeing trend OFF by default)
    S->>D1: Submits request with Capsule attached
    D1-->>S: Views ticked sections (Access Log records Desk 1)
    D1->>D2: Redirects request to Student Affairs
    Note over C,D2: Same Capsule follows automatically
    D2-->>S: Views ticked sections (Access Log records Desk 2)
    D2->>S: Closes request -> Sends closure check
    S-->>D2: "Partly" or "No" reopens & alerts desk
    M-->>D1: Reads aggregate wait/closure metrics (counts < 5 hidden)
```

### Seven-Role Policy Matrix (`backend/config/policy_matrix.yaml`)

| Role | Portal | Allowed Capabilities | Strict Isolation & Redlines |
| --- | --- | --- | --- |
| `student` | Student App (`5173`) | Weekly check-in, Academic Health, Action Plan (`Your options`), My Progress, Privacy Centre, Context Capsules, Urgent help, Integrations | Blocked from Campus Portal (`403`); sees only personal trends & records |
| `instructor` | Campus (`/console`) | Courses, Gradebook, Assignments, Attendance, Activity, simulated clock, signed webhook dispatch | Zero access to support requests, check-ins, officer reviews, or on-call queues |
| `desk_staff` / `services_staff` | Campus (`/desk`) | Triage own desk queue, read ticked Context Capsule sections, encrypted desk-only notes, follow-up dates, redirect across desks, close | Cross-desk access returns `403`; zero access to check-in answers or other desks' notes |
| `support_officer` | Campus (`/officer`) | Review student-requested contact or `officer_review`-consented academic changes with evidence & rivals; Approve (`CAS-`), Redirect, or Dismiss with reason | Never views check-in answers, encrypted notes, or substance explanations |
| `on_call_responder` | Campus (`/oncall`) | Triage urgent help queue (`Acknowledge` with name & timestamp, `Escalate`, `Close`) | Sees contact reference, request timestamp, and status only |
| `services_manager` | Campus (`/desk/insights`) | Aggregate desk response/close medians, open `> 7d`, closure answer breakdown, CSV export, audit log | Breakdowns `< 5` hidden (`Not enough requests to show`); zero identities |
| `campus_admin` / `admin` | Campus (`/admin`) | OAuth grant revocation, webhook pause/resume/retry, user/role management, audit log, retention job status/run | Blocked (`403`) from reading individual request contents, notes, or check-in answers |

---

<h2 id="5-tech-stack">5. Tech Stack</h2>

| Layer | Technologies |
| --- | --- |
| **Backend API & Engines** | Python `3.11`, FastAPI (`0.115+`), SQLAlchemy `2.0+`, Pydantic v2 (`2.9+`), PyYAML, NumPy, HTTPX, Server-Sent Events (`/v1/stream`) |
| **Campus LMS & Desk Portal** | Separate FastAPI application (`apps/campus_lms`), Jinja2 templates, OAuth consent/token endpoints, signed HMAC-SHA256 webhooks |
| **Frontend Web App** | React `18`, TypeScript (strict), Vite `5`, Tailwind CSS, Recharts, `lucide-react`, bundled `@fontsource/sora` & `@fontsource/inter` |
| **Storage, Auth & Crypto** | Isolated SQLite (`data/lumen.db`, `data/wellbeing.db`, `data/campus_lms.db`, Postgres-ready via `LUMEN_DATABASE_URL`), Fernet field encryption (`cryptography`), Argon2id passwords (`argon2-cffi`), `httpOnly` `SameSite` CSRF sessions |
| **Verification & E2E** | `pytest`, Playwright (`390px / 768px / 1280px`), Deque `axe-core` WCAG AA audits, custom AST/tokenize/readability/hardcoding scripts |
| **Serverless Deployment** | `vercel.json`, Python serverless entrypoints (`api/index.py`, `api/campus.py`), static Vite build (`frontend/dist`) |

---

<h2 id="6-installation-and-setup">6. Installation and Setup</h2>

### Prerequisites

- **Python `3.11+`**
- **Node.js `18+`** and **`npm`**
- Optional: **`make`** (all lifecycle scripts also run directly via **`npm run ...`**)

### Local Setup

```bash
git clone https://github.com/ananyamarghade/LUMEN-Campus-Support.git
cd LUMEN-Campus-Support

python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -r requirements.txt
npm --prefix frontend install

# Windows PowerShell: Copy-Item .env.example .env
# macOS / Linux:      cp .env.example .env
```

Before deploying outside a local demo, populate real helpline numbers in `backend/config/helplines.yaml` (left blank intentionally so no numbers are guessed) and replace `LUMEN_SESSION_SECRET`, `LUMEN_WEBHOOK_SECRET`, and `LUMEN_WELLBEING_FERNET_KEY` in `.env`.

### Direct Vercel Deployment (Vercel Services)

`vercel.json` configures three Vercel Services inside one project (`app`, `campus`, and `frontend`):

1. Import **`https://github.com/ananyamarghade/LUMEN-Campus-Support`** into Vercel with Root Directory `.`.
2. Vercel builds all three services from `vercel.json`:
   - **`frontend`** (`frontend/`, Vite): serves the Student Web App (`/(.*)`).
   - **`app`** (`.`, FastAPI `api.index:app`): serves `/v1/*`, `/health`, and JSON `/capsule/*`, wired via service bindings to `campus` (`CAMPUS_LMS_URL`) and `frontend` (`FRONTEND_URL`).
   - **`campus`** (`.`, FastAPI `api.campus:app`): serves `/oauth/*`, `/api/v1/*`, `/console`, `/desk`, `/officer`, `/oncall`, `/admin`, `/login`, and `/logout`, wired via service bindings to `app` (`LUMEN_API_URL`) and `frontend` (`FRONTEND_URL`).
3. **Zero-Config Cold-Start Demo:** When `VERCEL=1` is present without external DB URLs, SQLite databases and secrets initialize in `/tmp/lumen_data` and auto-seed on cold start *(ephemeral per serverless container)*.
4. **Persistent Production Config (Recommended):** Set `LUMEN_DATABASE_URL`, `LUMEN_WELLBEING_DB_URL`, `LUMEN_WELLBEING_FERNET_KEY`, `LUMEN_SESSION_SECRET`, `LUMEN_WEBHOOK_SECRET`, and `COOKIE_SECURE=true` in Vercel Environment Variables.

---

<h2 id="7-usage-instructions">7. Usage Instructions</h2>

### Commands

| Command | Description |
| --- | --- |
| `make dev` / `npm run dev` | Starts Campus LMS (`8002`), LUMEN API (`8000`), and Student App (`5173`) — auto-seeds if DBs are missing |
| `make seed` / `npm run seed` | Seeds 15 academic students and 8 wellbeing profiles via Campus LMS OAuth/REST and writes demo logins to `DEMO_ACCOUNTS.md` (gitignored) |
| `make reset` / `npm run reset` | Wipes `campus_lms.db`, `lumen.db`, and `wellbeing.db` and re-seeds cleanly in `< 10` seconds (`5.44s` measured) |
| `make test` / `npm test` | Runs `pytest -v` and independent evaluation (`eval/run_eval.py` &rarr; `eval/report.md`) |
| `make verify` / `npm run verify` | Runs comment, UI-string, helpline, readability, and hardcoding gates + `pytest` + `eval` + `tsc --noEmit && vite build` |
| `python scripts/verify_playwright.py` | Captures `390px / 768px / 1280px` screenshots + runs `axe-core` WCAG AA audits + multi-role E2E flows |
| `python scripts/generate_api_client.py` | Regenerates `frontend/src/api.generated.ts` from OpenAPI metadata |

### 60-Second Live Walkthrough

| Step | Where to Go | What to Observe |
| --- | --- | --- |
| **1. Sign in** | `http://127.0.0.1:5173/` | Use credentials from `DEMO_ACCOUNTS.md` (default persona: **Aanya Sharma**, initially inside her usual range) |
| **2. Trigger live webhook** | `http://127.0.0.1:8002/console` | As Instructor, submit Aanya's 5th grade (`66`) on `CS301-A5` (`Query Optimization Lab`) |
| **3. Live SSE update** | Student App (`Home` & `Academic Health`) | Signed webhook updates Aanya within seconds to **Subject difficulty (`strong`)**, full Evidence Ledger, and **Recovery Runway** (`77% or above`) |
| **4. Switch personas** | Press `Ctrl+Shift+D` in Student App | Switch across **Rohan** (`COMPOUND P2 + P1`), **Meera** (`AMBIGUOUS` question), **Priya** (`W1 + W2 + W3` + urgent button), **Sneha** (`Family or money` desk options), **Arjun**, and **Rahul** (`officer_review`) |

---

<h2 id="8-results-and-evaluation">8. Results and Evaluation</h2>

### Independent Benchmark Results (`eval/run_eval.py` &rarr; `eval/report.md`)

| Benchmark Suite | Measured Result |
| --- | --- |
| **Academic Independent Eval (80 students)** | **`100.0%`** pattern accuracy across 50 pattern cases vs **`20.0%`** for static cutoffs (`< 40%` marks or `< 75%` attendance); **`0.0%`** false positives across 20 healthy/incident cases |
| **Action vs No-Action Control Arm (20 matched P1 pairs)** | **`100.0%` RECOVERING** in Action Arm vs **`0.0%` RECOVERING** (`20/20` flat/worsening in No-Action Control Arm) |
| **Wellbeing Benchmark (400 students, 12 weeks, `0%–40%` missing)** | **`0.0%`** false-finding rate on steady and one-off spike students at tuned `H = 3.5` |
| **Persistence Rule Ablation** | **`0.0%`** false findings with 2-check-in persistence vs **`46.15%`** without persistence |

### Integration Adapter Status

| Adapter | Integration Mode | Verification Scope |
| --- | --- | --- |
| `DemoCampusLmsAdapter` (`campus_lms`) | OAuth consent/token, cursor REST pagination, signed webhooks | Live end-to-end against `apps/campus_lms` |
| `CanvasFormatRestAdapter` (`canvas_rest`) | Configurable URL/token + JSON mapping (`backend/config/mappings/`) | **Tested against recorded fixture payloads only** |
| `MoodleWebServiceAdapter` (`moodle_ws`) | Configurable URL/token + JSON mapping (`backend/config/mappings/`) | **Tested against recorded fixture payloads only** |
| `CsvAdapter` (`csv_upload`) | Interactive column mapping preview + dead-letter replay | Live import + malformed row capture |

### Automated Quality & Accessibility Gates

- **Code hygiene (`npm run verify`):** Comment check passed across `126` files; forbidden UI/clinical string check passed across `73` files; helpline check (`5` entries including Campus Grievance Cell); student template readability (`<= 18` words/sentence, Flesch-Kincaid grade `<= 8.0`); hardcoding scan; **`36` passing pytest tests**; TypeScript strict & Vite build.
- **Browser verification (`scripts/verify_playwright.py`):** Verified at `390px`, `768px`, and `1280px` across all personas with `"Show as table"` toggles, Deque `axe-core` WCAG 2A/AA audits, and live multi-role E2E flows.

---

<h2 id="9-project-directory-structure">9. Project Directory Structure</h2>

```text
lumen/
├── api/
│   ├── index.py                # Vercel Python serverless entrypoint for LUMEN API (/v1/*, /capsule/*)
│   └── campus.py               # Optional Vercel entrypoint for standalone Campus LMS & Services Portal
├── apps/
│   └── campus_lms/             # Campus LMS demo server (:8002), Instructor Console, Services Desks,
│                               # Support Officer, On-Call Responder, Manager Insights & Admin portals
├── backend/
│   ├── app/
│   │   ├── adapters/           # DemoCampusLmsAdapter, CanvasFormatRestAdapter, MoodleWebServiceAdapter, CsvAdapter
│   │   ├── engine/             # Signal math (median/MAD, EWMA, CUSUM), pattern matcher, runway, clarifying Qs
│   │   ├── wellbeing/          # Isolated wellbeing.db models, Fernet crypto, Argon2 auth, RBAC policy, retention
│   │   ├── config_loader.py    # Central YAML/JSON loader
│   │   ├── main.py             # FastAPI endpoints, SSE (/v1/stream), webhook receiver & demo clock routes
│   │   └── serializers.py      # Dynamic template-backed API response builders
│   ├── config/
│   │   ├── engine.yaml         # Academic baseline/CUSUM/EWMA constants
│   │   ├── patterns.yaml       # P1–P3 required, support, contra weights & strength rules
│   │   ├── wellbeing_engine.yaml & wellbeing_patterns.yaml
│   │   ├── desks.yaml          # 8 support desks, hours, categories & Counselling-only habit option
│   │   ├── helplines.yaml      # Non-real-time emergency steps & external Grievance Cell routing
│   │   ├── policy_matrix.yaml  # Authoritative RBAC role-to-route matrix
│   │   ├── mappings/           # Data-driven JSON field mappings per LMS/CSV adapter
│   │   └── templates.yaml, questions.yaml, actions.yaml, campus_directory.yaml, vocabulary.yaml
│   └── tests/                  # Pytest suite (auth, RBAC matrix, personas, redirects, second-dataset, empty-DB)
├── docs/assets/                # README banners, explainer diagrams & captured desktop UI previews
├── eval/
│   ├── independent_eval.py     # Independent academic (80) & wellbeing (400) benchmark + ablation generators
│   ├── run_eval.py             # Benchmark runner writing eval/report.md
│   └── report.md               # Latest verified evaluation report
├── frontend/
│   └── src/
│       ├── components/         # SignalChart, CheckInCard, CheckInCalendar, YourOptionsCard, RequestTimeline, CapsuleBuilder...
│       ├── pages/              # Home, AcademicHealth, ActionPlan, Progress, PrivacyCentre, Integrations, SupportNow, PublicCapsule
│       ├── api.ts & api.generated.ts
│       └── App.tsx
└── scripts/                    # check_no_comments, check_ui_strings, check_helplines, check_readability, check_hardcoding,
                                # dev_all, seed_lumen, reset_demo, generate_api_client, verify_playwright
```

---

<h2 id="10-limitations-and-future-work">10. Limitations and Future Work</h2>

### Current Limitations

- **Evaluation Benchmark Scope:** As stated verbatim in `eval/report.md`, evaluation cohorts share system assumptions about how academic difficulty and strain evolve; metrics confirm internal consistency and robustness, not validated accuracy on real students. The self-reported check-in items are not a clinical instrument.
- **Persistently Low Academic Start:** Because signals compare strictly against each student's own prior baseline without peer norms, students who score consistently low from week 1 do not trigger CUSUM deviations (surfaced only by a low-priority pass-mark safety note on academics).
- **Non-Real-Time Emergency Monitoring:** Check-ins and notes are never scanned or monitored continuously; real helpline numbers must be entered into `backend/config/helplines.yaml` before deployment.
- **Local Stand-In Case Portal & Fixture LMS Adapters:** `CanvasFormatRestAdapter` and `MoodleWebServiceAdapter` are tested against recorded fixture payloads only, and the Campus Student Services desk stands in locally for an institutional case-management workflow.

### Future Work

- **Institutional Production Provisioning:** Point `LUMEN_DATABASE_URL` and `LUMEN_WELLBEING_DB_URL` at managed PostgreSQL instances with campus SSO/SAML mapped into `policy_matrix.yaml`.
- **Live LMS Connector Validation:** Validate `CanvasFormatRestAdapter` and `MoodleWebServiceAdapter` webhooks and REST pagination tokens against sandboxed institutional Canvas and Moodle tenants.
- **External Case-Management Bridge:** Replace the local `apps/campus_lms` Services Desk workflow with signed bi-directional webhooks to an institutional ServiceNow or CRM case desk while keeping `wellbeing.db` isolation intact.
- **Prospective Campus Study:** Run an IRB-reviewed prospective pilot comparing action completion, wait times, and recovery checks against non-simulated student cohorts.

---

<h2 id="11-references-and-acknowledgements">11. References and Acknowledgements</h2>

- **Statistical Change-Point & Robust Scale Methods:**
  - Page, E. S. (1954). *Continuous Inspection Schemes*. Biometrika — theoretical basis for one-sided CUSUM shift and onset detection.
  - Roberts, S. W. (1959). *Control Chart Tests Based on Geometric Moving Averages*. Technometrics — gated EWMA reference smoothing outside active alarms.
  - Leys, C., Ley, C., Klein, O., Bernard, P., & Licata, L. (2013). *Detecting outliers: Do not use standard deviation around the mean, use absolute deviation around the median*. Journal of Experimental Social Psychology — `1.4826 * MAD` robust personal spread estimation.
- **Privacy, Accessibility & Open-Source Ecosystem:**
  - Built with [FastAPI](https://fastapi.tiangolo.com/), [SQLAlchemy](https://www.sqlalchemy.org/), [Pydantic](https://docs.pydantic.dev/), [React](https://react.dev/), [Recharts](https://recharts.org/), [Tailwind CSS](https://tailwindcss.com/), [Lucide Icons](https://lucide.dev/), [`@fontsource`](https://fontsource.org/) (`Sora` & `Inter`), [`argon2-cffi`](https://argon2-cffi.readthedocs.io/), [`cryptography` (Fernet)](https://cryptography.io/), [Playwright](https://playwright.dev/), and [Deque `axe-core`](https://github.com/dequelabs/axe-core) for WCAG 2A/AA checks.
  - Privacy safeguards follow standard data minimisation, scope isolation, and explicit-consent principles (*documented as engineering choices, not legal advice*).

---

<h2 id="12-license-and-contribution-guidelines">12. License and Contribution Guidelines</h2>

### License

No standalone `LICENSE` file is currently included in this repository. All source code, YAML schemas, and evaluation harnesses are shared for review and demonstration within the repository scope; contact the repository maintainer (`https://github.com/ananyamarghade/LUMEN-Campus-Support`) prior to commercial use or institutional redistribution.

### Contribution Guidelines

Every change to LUMEN must preserve its student-first, explainable, zero-comment, zero-hardcoding guarantees:

1. **Fork & Branch Cleanly:** Work on feature branches off `main` and keep edits scoped to the module or YAML configuration you are updating.
2. **Configuration Before Code:** Place copy, wording templates, pattern weights, thresholds, desks, resources, and RBAC rules in `backend/config/*.yaml` rather than hardcoding literals in Python or TSX.
3. **Pass All Local Quality Gates Before Opening a PR:**
   ```bash
   npm run verify
   python scripts/verify_playwright.py
   ```
   All pull requests must pass:
   - `scripts/check_no_comments.py` (zero code comments in Python, TS/TSX, CSS, YAML, SQL)
   - `scripts/check_ui_strings.py` (zero clinical labels, banned copy, or emoji)
   - `scripts/check_readability.py` (`<= 18` words/sentence and Flesch-Kincaid grade `<= 8.0`)
   - `scripts/check_hardcoding.py` (zero persona names, dates, or fixture literals in app logic)
   - `pytest` (`36+` passing policy, integration, and engine checks) & `eval/run_eval.py`
   - TypeScript strict check + Vite production bundle + Playwright `390 / 768 / 1280px` & `axe-core` WCAG checks.
