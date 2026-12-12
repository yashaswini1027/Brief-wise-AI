# BriefWise AI — Intelligent Project Requirement Analyzer

BriefWise AI is a Python/Flask web application that converts informal, incomplete, or ambiguous client project descriptions into structured, evidence-backed project briefs before development begins.

It is built for **100% free hosting** on **Render Free** + **Neon Free PostgreSQL** (`DATABASE_URL`).

---

## Problem Statement

Early software and freelance projects frequently start from brief, vague stakeholder messages (for example: *"Build a modern website quickly for my bakery"*). Important criteria—budget, deadlines, integrations, security expectations, user roles, or conflicting constraints—remain unstated or ambiguous. Teams end up making unverified assumptions, misquoting scope, and encountering costly rework.

## Proposed Solution

BriefWise AI preserves the original client wording and combines Google Gemini structured-output analysis with programmatic verbatim quote verification:

- Every **Confirmed** requirement must match an exact verbatim substring inside the preserved client request (unsupported guesses are downgraded to **Unclear**).
- **Missing** items never display fabricated source quotes.
- Genuine **Conflicting Requirements** are isolated with exact supporting quotes, severity levels, clarification questions, and suggested resolutions.
- Users can track **Demo Workspace** briefs privately per browser session or create an account to manage briefs across devices, refine briefs from client answers, edit every section, persist to **Neon PostgreSQL**, and export clean multi-page PDF reports with ReportLab.

---

## Key Features

1. **Client Request Intake & Sensitive-Data Warning:** Warns users against pasting API keys, passwords, or payment numbers before submission, with 5 built-in discovery scenarios.
2. **AI Requirement Extractor & Classifier:** Groups extracted details into **Confirmed**, **Unclear**, and **Missing** with model confidence estimates.
3. **Evidence Traceability & Ambiguity Panel:** Highlights matching verbatim quotes and subjective phrases (*"fast"*, *"modern"*, *"user-friendly"*, *"secure"*) inside the original client request.
4. **AI Conflict Detector:** Identifies real contradictions across user access, features, deadlines, budget, scope, platform, and expectations—allowing reviewers to edit, resolve, or dismiss conflicts.
5. **Clarification Question Generator & Brief Refinement:** Generates project-specific questions and dynamically refines the brief when client answers are recorded (`POST /api/refine-brief`).
6. **AI Risk Detector, Deliverables & Tentative Planner:** Surfaces risks for human review, tracks deliverables checklists, and labels phase estimates as tentative until approved.
7. **Account Authentication & Workspace Isolation:** Optional email/password accounts (`scrypt` password hashing via Werkzeug) alongside an isolated per-session **Demo Workspace**, enforcing strict server-side ownership checks on every saved project.
8. **Neon PostgreSQL Persistence & Search:** Serverless `psycopg` + `psycopg_pool` pooling (`min_size=0`, SSL `sslmode=require`), advisory-locked idempotent migrations, live keyword search (`ILIKE`), and inline two-step delete confirmation.
9. **Multi-Page ReportLab PDF Export:** Generates formatted, wrapped A4 PDFs reflecting edited fields, approval gates, conflicts, deliverables, and page numbering (`Page X of Y`).

---

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, Vanilla JavaScript (`templates/`, `static/`) |
| Backend | Python 3.11 + Flask 3.1 + Werkzeug (`ProxyFix`, password hashing) |
| AI Integration | Google Gemini API (`google-genai`) — Primary `gemini-4-hydrogen`, Fallback `gemini-3.5-flash-lite` |
| Structured Output | Gemini `responseSchema` + Draft-7 `jsonschema` validation + programmatic quote matching |
| Database | **Neon Free PostgreSQL** (`psycopg[binary]` + `psycopg_pool`, parameterized queries, `JSONB`) |
| PDF Generation | Python ReportLab (`reportlab.platypus`) |
| Production Serving | Gunicorn (`--workers 1 --threads 4 --timeout 120`) on **Render Free** |

---

## System Architecture

```text
Browser (HTML / CSS / Vanilla JS + CSRF header + Same-Origin Cookie)
   │
   ▼
Flask Application (app.py + security.py) on Render Free
   ├── Rate Limiter (sliding window per IP/account/session) & Origin/CSRF Check
   ├── Adaptive Session & Auth (/api/auth/* -> scrypt hashes in PostgreSQL `users`)
   ├── AI Orchestration (ai_service.py -> Gemini API + exponential backoff + fallback)
   ├── Schema & Evidence Verifier (schema.py -> Draft-7 + verbatim quote matching)
   ├── Owner-Scoped Storage (database.py -> psycopg_pool -> Neon PostgreSQL `projects`)
   └── PDF Generator (pdf_generator.py -> ReportLab A4 document builder)
```

---

## Project Folder Structure

```text
briefwise-ai/
├── app.py                # Flask routes, auth, CSRF, rate limiting, error handlers, startup
├── security.py           # Rate limiter, CSRF verification, session ownership, security headers
├── ai_service.py         # Google Gemini SDK client, retries/backoff, fallback, completeness checks
├── schema.py             # Gemini schemas, Draft-7 schema, verbatim evidence verifier
├── database.py           # psycopg_pool serverless pooling, advisory-locked migrations, user & project CRUD
├── pdf_generator.py      # Multi-page ReportLab PDF generator with safe XML/token wrapping
├── requirements.txt      # Pinned Python dependencies (Flask, psycopg, psycopg_pool, reportlab, etc.)
├── Procfile              # Production Gunicorn entrypoint
├── .env.example          # Environment variable template (no secrets)
├── .gitignore
├── README.md
├── static/
│   ├── css/style.css     # Responsive SaaS workspace & modal styling
│   └── js/script.js      # Intake, workspace tabs, inline editors, history, auth, CSRF fetch
└── templates/
    ├── _auth_modal.html  # Reusable Sign-In / Create Account modal
    ├── index.html        # Client project intake & methodology page
    ├── results.html      # Interactive workspace (evidence, conflicts, questions, brief/plan)
    └── history.html      # Owner-scoped saved briefs search & management
```

---

## Step-by-Step: Connect Your Neon Database (`DATABASE_URL`)

Target Neon PostgreSQL details:
- **Organization ID:** `org-round-dream-67569357`
- **Project ID / Name:** `solitary-term-64176356`
- **Branch ID:** `br-frosty-glade-biqs4jos`
- **Region:** `AWS Asia Pacific 1 (Singapore)` (`ap-southeast-1`)

1. Sign in to the [Neon Console](https://console.neon.tech) (`org-round-dream-67569357`) and open project **`solitary-term-64176356`**.
2. Click **Connect** and confirm branch **`br-frosty-glade-biqs4jos`** and database `neondb` are selected.
3. Copy the `postgresql://` connection string (either `-pooler` pooled or direct endpoint). Example format:
   ```text
   postgresql://ROLE:PASSWORD@ep-xxxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```
4. Never hardcode passwords in code or commit them to GitHub. `database.py` reads `DATABASE_URL` exclusively from backend environment variables, normalizes `postgres://` → `postgresql://`, and automatically appends `sslmode=require` for remote hosts.

---

## Local Installation & Running

1. Navigate into `briefwise-ai/` and create a virtual environment:
   ```bash
   cd briefwise-ai
   python -m venv .venv
   # Linux / macOS:
   source .venv/bin/activate
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Configure environment variables:
   ```bash
   cp .env.example .env
   ```
   Set the required variables in `.env`:
   - `GEMINI_API_KEY`: Your Google Gemini API key (server-side only).
   - `DATABASE_URL`: Your Neon PostgreSQL (or local PostgreSQL) connection string.
   - `FLASK_SECRET_KEY`: Random hex string for signed session cookies (`python -c "import secrets; print(secrets.token_hex(32))"`).
   - `FLASK_RUN_PORT` *(optional)*: Local port (defaults to `3000`).
4. Run the application locally:
   ```bash
   python app.py
   ```
   Open `http://localhost:3000`.

---

## Database Schema, Pooling & Safe Migrations

- **Serverless Connection Pooling (`psycopg_pool.ConnectionPool`):** Configured with `min_size=0`, `max_size=5`, `max_idle=60s`, `max_lifetime=300s`, `connect_timeout=10s`, and `ConnectionPool.check_connection` so Neon free-tier idle auto-suspend recovers smoothly without stale sockets.
- **Advisory-Locked Migrations:** On startup (or first DB call), `init_db()` acquires a PostgreSQL transaction/session advisory lock (`pg_advisory_lock`) and records applied versions in `schema_migrations`:
  - `001_initial_postgresql_schema`: Creates `users` and `projects` (`analysis_json` stored as `JSONB`, `TIMESTAMPTZ` timestamps, `BOOLEAN` review flags), ensures `owner_id` exists, and creates indexes `idx_projects_owner_updated` and `idx_users_email_lower`.
- **Render Free Filesystem Compatibility:** No SQLite files or local storage directories are created or used for persistent user data.

---

## Deploying to Render Free

The repository includes `/render.yaml` configured with `plan: free` and `rootDir: briefwise-ai`.

1. Push the repository to GitHub (ensure `.env`, `.venv/`, `__pycache__/`, and `.pylibs/` are excluded).
2. In the Render dashboard, select **New + → Blueprint** (or **New + → Web Service** with **Root Directory:** `briefwise-ai` and **Instance Type:** `Free`).
3. Verify build & start commands:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 app:app`
   - **Health Check Path:** `/health`
4. Set these **Environment Variables** in Render:
   - `DATABASE_URL` *(secret)* — Your Neon Free connection string
   - `GEMINI_API_KEY` *(secret)* — Your Google Gemini API key
   - `FLASK_SECRET_KEY` *(auto-generated by Blueprint or manually set)*
   - `SKIP_RUNTIME_PIP=1`
   - `SESSION_COOKIE_SECURE=1`
   - `PYTHON_VERSION=3.11.2`

---

## API Endpoint Documentation

All `POST`/`PUT`/`DELETE` routes require a valid session cookie and matching `X-CSRF-Token` header.

| Method & Path | Description |
|---|---|
| `GET /` | Client request intake page |
| `GET /results` & `GET /results/<id>` | Active brief workspace (owner-checked for saved IDs) |
| `GET /history` | Saved briefs dashboard |
| `GET /health` | Service & PostgreSQL readiness probe (`200 {"status":"ok","database":"ok","engine":"postgresql"}` or `503` if unconfigured/unreachable) |
| `GET /api/auth/session` | Current workspace/account state & CSRF token |
| `POST /api/auth/register` | Register account, migrate session demo briefs (`409` on duplicate email) |
| `POST /api/auth/login` | Authenticate user, migrate session demo briefs (`401` on invalid credentials) |
| `POST /api/auth/logout` | Clear account session and issue a fresh isolated demo workspace |
| `POST /api/analyze` | Rate-limited Gemini requirement & conflict analysis |
| `POST /api/refine-brief` | Rate-limited Gemini brief update using recorded client answers |
| `GET /api/projects?q=` | List/search saved briefs owned by current session/user |
| `POST /api/projects` | Validate against JSON Schema and save brief to PostgreSQL |
| `GET /api/projects/<id>` | Fetch saved brief (`403` if owned by another user/workspace, `404` if missing) |
| `PUT /api/projects/<id>` | Update saved brief (`403`/`404` protected) |
| `DELETE /api/projects/<id>` | Delete saved brief (`403`/`404` protected) |
| `POST /api/export-pdf` | Generate & download multi-page ReportLab PDF from validated workspace payload |
| `GET /api/projects/<id>/pdf` | Generate & download ReportLab PDF for an owned saved project |

---

## Testing Instructions

Run Python compilation & JS syntax checks:
```bash
python -m py_compile briefwise-ai/app.py briefwise-ai/security.py briefwise-ai/database.py briefwise-ai/ai_service.py briefwise-ai/schema.py briefwise-ai/pdf_generator.py
node --check briefwise-ai/static/js/script.js
```

Run database unit tests (no live Neon credentials required) or test against a running server on port 3000 with `DATABASE_URL` and `GEMINI_API_KEY` set.
