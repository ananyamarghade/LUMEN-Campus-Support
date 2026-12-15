<div align="center">

<p>
  <img src="docs/assets/lumen-hero.svg" alt="LUMEN — Notice early. Explain calmly. Keep the student in control." width="100%" />
</p>

<p>
  <img src="https://img.shields.io/badge/Python-3.11-0B2A3A?style=flat-square" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/FastAPI-REST_%2B_SSE-032D42?style=flat-square" alt="FastAPI REST + SSE" />
  <img src="https://img.shields.io/badge/React_18-TypeScript_Strict-0B2A3A?style=flat-square" alt="React 18 TypeScript Strict" />
  <img src="https://img.shields.io/badge/Engine-Median%2FMAD_%2B_CUSUM-5ED34A?style=flat-square&labelColor=0B2A3A" alt="Median/MAD + CUSUM" />
  <img src="https://img.shields.io/badge/ML_%26_LLMs-Zero-2B6CB0?style=flat-square" alt="Zero ML Zero LLMs" />
  <img src="https://img.shields.io/badge/Deploy-Vercel_Ready-0B2A3A?style=flat-square" alt="Vercel Ready" />
</p>

<p>
  <a href="#1-why-lumen">Why LUMEN</a> &middot;
  <a href="#2-system-architecture">Architecture</a> &middot;
  <a href="#3-statistical-detection-engine">Statistical Engine</a> &middot;
  <a href="#4-privacy-and-one-story-every-desk">Privacy &amp; Capsule</a> &middot;
  <a href="#5-roles-and-campus-desks">Roles &amp; Desks</a> &middot;
  <a href="#6-quick-start-and-live-demo">Quick Start</a> &middot;
  <a href="#7-deploying-to-vercel">Vercel</a> &middot;
  <a href="#8-evaluation-and-limitations">Evaluation</a>
</p>

</div>

---

> [!NOTE]
> **What LUMEN does in one sentence:** Instead of waiting for rigid cutoff marks or predicting student outcomes with opaque models, LUMEN measures changes strictly against **each student's own personal range**, shows what supports or argues against every explanation, and lets the student decide what happens next.

<details>
<summary><strong>Table of Contents</strong></summary>

1. [Why LUMEN](#1-why-lumen)
2. [System Architecture](#2-system-architecture)
3. [Statistical Detection Engine](#3-statistical-detection-engine)
4. [Privacy and One Story, Every Desk](#4-privacy-and-one-story-every-desk)
5. [Roles and Campus Desks](#5-roles-and-campus-desks)
6. [Quick Start and Live Demo](#6-quick-start-and-live-demo)
7. [Deploying to Vercel](#7-deploying-to-vercel)
8. [Evaluation and Limitations](#8-evaluation-and-limitations)

</details>

---

<h2 id="1-why-lumen">1. Why LUMEN</h2>

Most campus support workflows fire too late (fixed threshold cutoffs) or ask staff to trust opaque scores derived from cohort comparisons. LUMEN flips both defaults around the student:

| Dimension | Static Cutoff Alerts | Opaque Predictive Tools | LUMEN |
| --- | --- | --- | --- |
| **Baseline Reference** | Fixed cutoffs (e.g. `< 40%` marks, `< 75%` attendance) | Peer averages and demographic covariates | **Each student's own history** (`median / MAD + EWMA + CUSUM`) |
| **Early Shift Detection** | Misses a student dropping from `84%` to `66%` | Emits probability scores without clear causes | Catches sustained personal shifts in marks, load timing, attendance, and wellbeing |
| **Explanation** | Generic flag | Feature attribution weights | Two-sided **Evidence Ledger** (`supports`, `argues against`, `why not rival`) |
| **Student Control** | Staff-initiated escalation | Automated alert routing | One clarifying question (`You told us`), **Recovery Runway**, and revocable **Context Capsule** |
| **AI & Clinical Boundary** | N/A | Often infers from free text or activity logs | **Zero ML, zero LLMs, zero note scanning, zero peer comparisons** |

---

<h2 id="2-system-architecture">2. System Architecture</h2>

```mermaid
flowchart LR
    LMS["Campus LMS & Student Services (8002)"]
    ING["Integration Layer (OAuth, Cursors, Mapping JSON, Dead Letters, HMAC Webhooks)"]
    ACAD["Track 01: Academic Engine (lumen.db)"]
    WELL["Track 02: Wellbeing Engine (wellbeing.db isolated)"]
    CAP["Context Capsule Service (Expiring Token + Access Audit)"]
    API["FastAPI + RBAC Policy Matrix (/v1 REST & SSE :8000)"]
    UI["Student Web App (React 18 + TS + Recharts :5173)"]

    LMS -->|"Signed Webhooks & Paginated REST"| ING
    ING -->|"Canonical Events"| ACAD
    UI -->|"Adaptive Weekly Check-In"| WELL
    ACAD -->|"Steady Context & Load Link"| WELL
    ACAD --> CAP
    WELL -->|"Trend Statements Only (Off by Default)"| CAP
    ACAD --> API
    WELL --> API
    CAP -->|"Follows Desk Redirects"| LMS
    API -->|"Live SSE Updates"| UI
```

### Three Architectural Foundations

1. **Automated ingestion, never manual academic entry.** Students never type marks, attendance, or assignment timestamps. Canonical events arrive through OAuth-consented REST cursors, CSV imports with mapping preview, or HMAC-SHA256 verified webhooks.
2. **Strict data separation by design.** Academic data (`lumen.db`) and self-reported wellbeing check-ins (`wellbeing.db`) live in separate databases. No staff endpoint can query check-in ratings or encrypted notes.
3. **Configuration over code.** Engine parameters, patterns, actions, clarifying questions, wording templates, reading-level constraints, campus desks, helpline contacts, and role permissions live in declarative files under `backend/config/`.

---

<h2 id="3-statistical-detection-engine">3. Statistical Detection Engine</h2>

<p align="center">
  <img src="docs/assets/signal-cusum-explainer.svg" alt="How LUMEN detects personal changes, weighs rival evidence, and computes a Recovery Runway" width="100%" />
</p>

Every signal starts from a student's first 3 observations (`mu = median`, `sigma = max(1.4826 * MAD, floor)`). When outside an active alarm (`|z| < 1.0`), EWMA updates the reference smoothly (`alpha = 0.10`). Strength is always presented as a qualitative label (**weak**, **moderate**, or **strong**), never a number or percentage.

### Track 01 vs Track 02 Engine Matrix

| Track | Config Spec | Signals Monitored | CUSUM Calibration | Patterns & Output |
| --- | --- | --- | --- | --- |
| **Track 01: Academic** | `backend/config/engine.yaml`<br>`backend/config/patterns.yaml` | `score_ratio` (floor `0.05`)<br>`lateness_h` (floor `6.0`)<br>`activity_log` (floor `0.30`)<br>`attendance_rate` (floor `0.15`)<br>`load_index` (floor `5.0`) | `K = 0.5`, `H = 4.0`<br>Clears after `2` consecutive zeros | **P1 Subject difficulty** (single course)<br>**P2 Workload collision** (2+ courses + load rise)<br>**P3 Disengagement drift** (gradual drop without load spike) |
| **Track 02: Wellbeing** | `backend/config/wellbeing_engine.yaml`<br>`backend/config/wellbeing_patterns.yaml` | Core weekly: `stress`, `connection`<br>Adaptive: `overwhelm`, `routine`<br>Opt-in: `financial_strain`<br>Process: `first_response_days`, `redirect_count`, `days_open` | `MIN_OBS = 3`, `sigma_floor = 0.5`<br>`K = 0.5`, tuned **`H = 3.5`**<br>Needs `2+` signals across `2+` consecutive check-ins | **W1 Strain building** (`stress` + `overwhelm`)<br>**W2 Pulling away** (`connection` + `routine`)<br>**W3 Support friction** (`> 7d` no reply or `2+` redirects)<br>**W4 Multiple persistent** (`2+` of `W1`–`W3`) |

### Finding State Lifecycle & Clarifying Question

```mermaid
stateDiagram-v2
    [*] --> INSUFFICIENT_EVIDENCE: "< 3 baseline points"
    INSUFFICIENT_EVIDENCE --> HEALTHY: "Baseline ready, no alarm"
    HEALTHY --> INCIDENT: "Single brief shift"
    HEALTHY --> AMBIGUOUS: "Top rival margin < 0.15"
    HEALTHY --> CLEAR: "Top pattern margin >= 0.15"
    AMBIGUOUS --> CLEAR: "1 clarifying answer (+/- 0.20 cap)"
    CLEAR --> COMPOUND: "2nd pattern >= 0.45 (ordered by onset)"
    INCIDENT --> HEALTHY: "2 consecutive calm checks"
    CLEAR --> HEALTHY: "Post-action recovery verified"
```

- **Context link (`W1` + `P2`)**: When wellbeing strain begins within 1 week of an academic workload spike, LUMEN notes *"These happened in the same weeks"* without ever claiming causation.
- **Recovery Runway**: Calculates plain weighted arithmetic from the course grading scheme so a student can drag a target score and see *"Back inside your usual range at 77% or above"* (explicitly labelled a planning calculation).

---

<h2 id="4-privacy-and-one-story-every-desk">4. Privacy and One Story, Every Desk</h2>

<p align="center">
  <img src="docs/assets/privacy-capsule-flow.svg" alt="Isolated wellbeing database, student-controlled Context Capsule, and cross-desk redirect access log" width="100%" />
</p>

> [!IMPORTANT]
> **Consent, Data Minimisation & Safety (Not Legal Advice):** The safeguards below describe engineering architecture, **not legal advice**. LUMEN is **not monitored in real time** and is not a clinical assessment tool. Every page shows *"Need to talk to someone now?"* linked to `backend/config/helplines.yaml` (left unpopulated by default so institutions supply real phone numbers; ragging and harassment concerns route externally to the Campus Grievance Cell).

### How Student Support Requests Flow Without Repeating Your Story

```mermaid
sequenceDiagram
    participant S as Student
    participant C as Context Capsule
    participant D1 as Desk 1 (e.g. Academic Flexibility)
    participant D2 as Desk 2 (Student Affairs)
    participant M as Services Manager

    S->>C: Selects sections (wellbeing trend OFF by default)
    S->>D1: Submits request with Capsule attached
    D1-->>S: Opens ticked sections (Access Log records Desk 1)
    D1->>D2: Redirects case to Student Affairs
    Note over C,D2: Same Capsule follows automatically
    D2-->>S: Opens ticked sections (Access Log records Desk 2)
    D2->>S: Resolves request -> Triggers closure question
    S-->>D2: "Partly" or "No" reopens & alerts desk
    M-->>D1: Views aggregate medians (breakdowns < 5 suppressed)
```

| Privacy Mechanism | Engineering Control |
| --- | --- |
| **Isolated Storage (`wellbeing.db`)** | Academic LMS records (`lumen.db`) and self-reported check-ins live in separate databases. |
| **Adaptive Minimal Questions** | Only `stress` and `connection` appear weekly; `overwhelm` and `routine` appear only on a `>= 1` point shift, an open finding, or every 4th check-in. Every item offers `Prefer not to say`, and skipped weeks stay `NULL` with zero penalties or streaks. |
| **Fernet Notes, Zero Text Scanning** | Optional notes are encrypted with `LUMEN_WELLBEING_FERNET_KEY` before DB insert and never scanned for keywords or sentiment. |
| **Revoke = Delete** | Four consent scopes (`checkins`, `support_request_sharing`, `capsule_sharing`, `staff_contact_suggestion` default off). Revoking any scope deletes its stored data. |
| **Retention & Audit Log** | `WELLBEING_RETENTION_DAYS` (`180` default) removes aged records via `backend/app/wellbeing/retention.py`; staff reads write to `wellbeing_audit_log`. |

---

<h2 id="5-roles-and-campus-desks">5. Roles and Campus Desks</h2>

Every endpoint and role boundary is declared in [backend/config/policy_matrix.yaml](backend/config/policy_matrix.yaml) and enforced across a parametrized RBAC test suite.

| Role | Surface | Allowed Actions | Hard Isolation Boundary |
| --- | --- | --- | --- |
| `student` | Student App (`5173`) | Adaptive check-in, Academic Health, Action Plan (`Your options`), My Progress, Privacy Centre (consent/export/delete), Context Capsules, Urgent help, Integrations | Blocked from Campus Portal (`403`); sees only personal trends & records |
| `instructor` | Campus (`/console`) | Courses, Gradebook, Assignments, Attendance, Activity, simulated week clock, live webhook trigger | Zero access to support requests, check-ins, officer reviews, or on-call queues |
| `desk_staff` / `services_staff` | Campus (`/desk`) | Triage own desk queue, view ticked Context Capsule sections, desk-only encrypted internal notes, follow-up due dates, redirect across desks, close with outcome | Cross-desk requests return `403`; zero access to check-in answers or other desks' notes |
| `support_officer` | Campus (`/officer`) | Review explicitly requested contact or `officer_review`-consented sharp academic shifts with evidence & rivals; Approve (`CAS-` case), Redirect, or Dismiss with required reason | Never views check-in ratings, notes, or inferred substance explanations |
| `on_call_responder` | Campus (`/oncall`) | Triage urgent help requests (`Acknowledge` with name & timestamp, `Escalate`, `Close`) | Sees contact reference, request timestamp, and status only |
| `services_manager` | Campus (`/desk/insights`) | Aggregate wait/close medians, open `> 7d` counts, closure answer breakdown, CSV export, audit log | Breakdowns under `5` suppressed (`Not enough requests to show`); zero student identities |
| `campus_admin` / `admin` | Campus (`/admin`) | OAuth grant revocation, webhook retry/pause/resume, user/role upsert, audit log, retention job runner | Blocked (`403`) from reading request contents, notes, or check-in answers |

**Config-Driven Desks (`backend/config/desks.yaml`):** `Counselling` *(only desk accepting optional `A habit I want help with`)* · `Student Affairs` · `Financial Aid` · `Hostel Welfare` · `Career Mentor` · `Communication Lab` · `Academic Flexibility` · `Faculty Mentor`. *(The Campus Student Services desk serves locally as a stand-in for an external institutional case-management workflow.)*

---

<h2 id="6-quick-start-and-live-demo">6. Quick Start and Live Demo</h2>

### Commands

| Command | Purpose |
| --- | --- |
| `make dev` / `npm run dev` | Starts Campus LMS (`8002`), LUMEN API (`8000`), and Student App (`5173`) — auto-seeds on first launch |
| `make seed` / `npm run seed` | Seeds all demo students via Campus LMS OAuth + paginated REST sync and writes credentials to `DEMO_ACCOUNTS.md` (gitignored) |
| `make reset` / `npm run reset` | Clears `campus_lms.db`, `lumen.db`, and `wellbeing.db` and re-seeds cleanly in under 10 seconds |
| `make test` / `npm test` | Runs full pytest suite and independent evaluation (`eval/run_eval.py` &rarr; `eval/report.md`) |
| `make verify` / `npm run verify` | Runs comment, UI-string, helpline, readability, and hardcoding gates + pytest + eval + `tsc --noEmit && vite build` |
| `python scripts/verify_playwright.py` | Captures `390px`, `768px`, and `1280px` screenshots across personas + runs Deque `axe` WCAG 2A/AA + multi-role E2E flows |
| `python scripts/generate_api_client.py` | Regenerates `frontend/src/api.generated.ts` from FastAPI's OpenAPI spec |

### 60-Second Live Webhook & Persona Tour

| Step | Action | What Happens Live |
| --- | --- | --- |
| **1** | Run `npm run dev` and open `http://127.0.0.1:5173/` | Sign in from `DEMO_ACCOUNTS.md` as **Aanya Sharma** (initially inside her usual range) |
| **2** | Open Campus LMS Instructor Console (`http://127.0.0.1:8002/console`) | Post Aanya's 5th score (`66`) on `CS301-A5` (`Query Optimization Lab`) |
| **3** | Watch Student App update over SSE within seconds | `score_posted` webhook triggers `P1 Subject difficulty` (**strong**) + **Recovery Runway** (`77% or above`) |
| **4** | Press `Ctrl+Shift+D` to switch personas in the **Presenter Console** | Inspect **Rohan** (`COMPOUND` `P2` + `P1` + context link), **Meera** (`AMBIGUOUS` question), **Priya** (`W1+W2+W3` + urgent button), **Sneha** (`Family or money` options), **Arjun**, and **Rahul** (`officer_review`) |

---

<h2 id="7-deploying-to-vercel">7. Deploying to Vercel</h2>

This repository ships ready for direct import into Vercel via `vercel.json`, `api/index.py`, and `api/campus.py`:

1. Import **`https://github.com/ananyamarghade/LUMEN-Campus-Support`** into Vercel with Root Directory `.`.
2. Vercel builds `frontend/dist` and mounts LUMEN's FastAPI backend (`/v1/*`, `/capsule/*`, `/health`) on `api/index.py`.
3. **Zero-Config Cold-Start Demo**: When `VERCEL=1` is present without external DB URLs, SQLite databases and runtime secrets initialize inside `/tmp/lumen_data` and auto-seed on cold start *(ephemeral per serverless instance)*.
4. **Persistent Production Config (Recommended)**: Set `LUMEN_DATABASE_URL`, `LUMEN_WELLBEING_DB_URL`, `LUMEN_WELLBEING_FERNET_KEY`, `LUMEN_SESSION_SECRET`, `LUMEN_WEBHOOK_SECRET`, and `COOKIE_SECURE=true`. Deploy `api/campus.py` separately if you also want the standalone Campus Portal hosted alongside `CAMPUS_LMS_URL` / `LUMEN_API_URL`.

---

<h2 id="8-evaluation-and-limitations">8. Adapter Status, Evaluation &amp; Limitations</h2>

### Integration Adapter Status

| Adapter | Integration Mechanism | Verification Scope |
| --- | --- | --- |
| `DemoCampusLmsAdapter` (`campus_lms`) | OAuth consent/token, cursor pagination, HMAC-SHA256 webhooks | Live against `apps/campus_lms` |
| `CanvasFormatRestAdapter` (`canvas_rest`) | JSON field mappings (`backend/config/mappings/`) | Verified against **recorded fixture payloads only** |
| `MoodleWebServiceAdapter` (`moodle_ws`) | JSON field mappings (`backend/config/mappings/`) | Verified against **recorded fixture payloads only** |
| `CsvAdapter` (`csv_upload`) | Column mapping preview + dead-letter replay | Live CSV upload + validation suite |

### Verified Benchmark Results (`eval/run_eval.py` &rarr; `eval/report.md`)

| Benchmark | Measured Output |
| --- | --- |
| **Academic Independent Eval (80 students)** | **`100.0%`** pattern accuracy (50 pattern cases) vs **`20.0%`** static cutoff (`<40%` marks or `<75%` attendance); **`0.0%`** false positives across 20 healthy/incident cases |
| **Action vs No-Action Control Arm (20 matched P1 pairs)** | **`100.0%` RECOVERING** (Action Arm) vs **`0.0%` RECOVERING** (`20/20` flat/worsening in No-Action Control Arm) |
| **Wellbeing Benchmark (400 students, 12 weeks, `0%–40%` missing)** | **`0.0%`** steady and spike false-finding rates at `H = 3.5` |
| **Persistence Rule Ablation** | **`0.0%`** false findings with 2-check-in persistence vs **`46.15%`** without it |

### Honest Limitations

- **Evaluation Scope & Assumptions**: As stated verbatim in `eval/report.md`, evaluation cohorts share system assumptions about how academic difficulty and strain unfold; metrics confirm internal consistency and robustness, not validated real-world accuracy.
- **Persistent Low Baseline**: Because signals evaluate shifts relative to each student's *own* history, students whose marks begin low from week 1 do not produce CUSUM shifts (mitigated on academics by a low-priority pass-mark safety note).
- **Non-Clinical, Non-Real-Time Scope**: Check-in items are not a clinical instrument, notes are never scanned, and emergency numbers in `backend/config/helplines.yaml` must be supplied before real deployment.
- **Fixture-Only External LMS Connectors**: `CanvasFormatRestAdapter` and `MoodleWebServiceAdapter` are tested against recorded fixture payloads only.

<details>
<summary><strong>Repository Map &amp; Automated Verification Gates</strong></summary>

```text
lumen/
├── api/                 Vercel serverless entrypoints (index.py, campus.py)
├── apps/campus_lms/     Campus LMS, Instructor Console, Services Desks, Officer, On-Call & Admin
├── backend/
│   ├── app/             FastAPI REST/SSE, adapters, academic engine, wellbeing engine, policy RBAC
│   ├── config/          engine.yaml, patterns.yaml, wellbeing_*.yaml, desks.yaml, helplines.yaml, templates.yaml, policy_matrix.yaml
│   └── tests/           Unit, integration, RBAC matrix, second-dataset, clock-advance & empty-DB tests
├── docs/assets/         Vector diagrams rendered inside README.md
├── eval/                Independent generators, static-baseline & no-action comparisons, Playwright screenshots, report.md
├── frontend/            React 18 + TypeScript strict + Vite + Tailwind + Recharts + offline @fontsource fonts
└── scripts/             check_no_comments, check_ui_strings, check_helplines, check_readability, check_hardcoding, verify_playwright
```

- **Zero code comments**: Enforced across Python, TypeScript, CSS, YAML, and SQL (`scripts/check_no_comments.py`).
- **Zero forbidden wording or filler copy**: Enforced across frontend source & backend templates (`scripts/check_ui_strings.py`).
- **Student readability cap**: Max `18` words/sentence and Flesch-Kincaid grade `<= 8.0` (`scripts/check_readability.py`).
- **Zero hardcoding**: Persona names, literal dates, fixture imports, and non-allowlisted literals blocked (`scripts/check_hardcoding.py`).
- **Offline-first fonts & accessibility**: Bundled `@fontsource/sora` & `@fontsource/inter`, verified across `390px`, `768px`, and `1280px` with Deque `axe-core` WCAG 2A/AA.

</details>
