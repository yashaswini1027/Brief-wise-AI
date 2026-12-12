# BriefWise AI — Intelligent Project Requirement Analyzer

BriefWise AI is a Python/Flask web application that converts informal, incomplete, or ambiguous client project descriptions into structured, evidence-backed project briefs before development begins.

It is configured for **100% free cloud deployment** using **Render Free** (Flask + Gunicorn) and **Neon Free** (serverless PostgreSQL via `DATABASE_URL`).

> **Repository Structure:** The Flask application lives inside [`briefwise-ai/`](briefwise-ai/) and `/render.yaml` deploys directly with `rootDir: briefwise-ai`.

---

## Key Features

1. **Client Request Intake & Sensitive-Data Warning:** Warns users against pasting passwords, API keys, or payment details, and includes 5 realistic sample scenarios.
2. **AI Requirement Extractor & Classifier:** Extracts goals, user types, features, non-functional needs, deadlines, budget, platform, and integrations—grouping them into **Confirmed**, **Unclear**, and **Missing** with model confidence estimates.
3. **Evidence Traceability & Ambiguity Panel:** Programmatically checks every **Confirmed** requirement against an exact verbatim quote in the preserved request (downgrading unsupported guesses to **Unclear**), and flags vague phrasing (*"fast"*, *"modern"*, *"user-friendly"*, *"secure"*). **Missing** items never show fabricated quotes.
4. **AI Conflict Detector:** Detects genuine contradictions across user access, features, deadlines, budget, scope, platform, and expectations with supporting verbatim statements, severity ratings, clarification questions, and reviewable suggestions.
5. **Client Question Generator & Brief Refinement:** Generates project-specific questions and dynamically updates the brief from recorded client answers (`POST /api/refine-brief`).
6. **AI Risk Detector, Deliverables & Tentative Planner:** Surfaces project risks for human review, tracks deliverables checklists, and marks phase timelines as tentative until approved.
7. **Account Authentication & Demo Workspace Isolation:** Zero-friction isolated per-session **Demo Workspace** for immediate testing, plus optional email/password accounts (`scrypt` hashing via Werkzeug) with automatic migration of current demo session briefs and strict server-side ownership enforcement (`403` / `404`).
8. **Neon PostgreSQL Persistence, Pooling & Search:** Serverless-ready `psycopg` + `psycopg_pool` connection management (`min_size=0`, `sslmode=require`, health check on borrow), advisory-locked idempotent migrations (`schema_migrations`), live search, and two-step delete confirmation.
9. **Multi-Page ReportLab PDF Export:** Generates formatted A4 PDFs reflecting edited fields, approval gates, conflicts, deliverables, wrapped long tokens, and `Page X of Y` footers.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, Vanilla JavaScript (`briefwise-ai/templates/`, `briefwise-ai/static/`) |
| Backend | Python 3.11 + Flask 3.1 + Werkzeug (`ProxyFix`, `scrypt` password hashing) |
| AI Integration | Google Gemini API (`google-genai`) — Primary `gemini-4-hydrogen`, Fallback `gemini-3.5-flash-lite` |
| Structured Output | Gemini `responseSchema` + Draft-7 `jsonschema` + verbatim quote matching |
| Database | **Neon Free PostgreSQL** (`psycopg[binary]` + `psycopg_pool`, parameterized queries, `JSONB`) |
| PDF Generation | Python ReportLab (`reportlab.platypus`) |
| Production Serving | Gunicorn (`--workers 1 --threads 4 --timeout 120`) on **Render Free** |

---

## Free Cloud Architecture (Render Free + Neon Free)

- **Zero local user-data files:** Render Free uses an ephemeral container filesystem. BriefWise AI stores **no** user accounts or project briefs in local files or SQLite—every persistent record lives in Neon PostgreSQL via `DATABASE_URL`.
- **Serverless connection pooling:** `briefwise-ai/database.py` uses `psycopg_pool.ConnectionPool` with `min_size=0`, `max_size=5`, `max_idle=60s`, `max_lifetime=300s`, automatic `sslmode=require` enforcement for non-local hosts, and `ConnectionPool.check_connection` so idle connections dropped when Neon scales to zero recover transparently.
- **Safe startup & migrations:** Schema creation and migrations (`schema_migrations`, `users`, `projects` with `JSONB` payloads) run under a PostgreSQL advisory lock (`pg_advisory_lock`). If `DATABASE_URL` is not yet configured, the web app still boots safely and reports `503` with clear setup errors on persistence routes.

---

## Step 1: Get Your Neon PostgreSQL `DATABASE_URL`

Target Neon database configuration:
- **Organization ID:** `org-round-dream-67569357`
- **Project ID / Name:** `solitary-term-64176356`
- **Branch ID:** `br-frosty-glade-biqs4jos`
- **Region:** `AWS Asia Pacific 1 (Singapore)`

To retrieve the connection string without storing credentials in the repository:
1. Open the [Neon Console](https://console.neon.tech) under organization `org-round-dream-67569357` and select project **`solitary-term-64176356`**.
2. Click **Connect** (top right) and select branch **`br-frosty-glade-biqs4jos`**, database `neondb`, and your database role (`neondb_owner` or created role).
3. Copy the **Connection string** (either the **Pooled** `-pooler` URI or direct URI). Example format (keep your password secret):
   ```text
   postgresql://ROLE:PASSWORD@ep-xxxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```
   > Never hardcode your Neon password or commit `.env` to GitHub. `briefwise-ai/database.py` reads `DATABASE_URL` strictly from backend environment variables, automatically enforces `sslmode=require`, and never logs or exposes credentials.

---

## Step 2: Deploy Free on Render (Singapore Region)

This repository includes `/render.yaml` configured for `plan: free`, `region: singapore`, and `rootDir: briefwise-ai` so your Flask service runs in the same region as your Neon Singapore database.

1. Push this repository to GitHub (`.gitignore` excludes `.env`, `.venv/`, `__pycache__/`, and `.pylibs/`).
2. In the [Render Dashboard](https://dashboard.render.com), click **New + → Blueprint** (or **New + → Web Service** with **Root Directory:** `briefwise-ai` and **Free** instance type).
3. Verify the Blueprint/Service settings:
   - **Root Directory:** `briefwise-ai`
   - **Plan:** `Free`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 app:app`
   - **Health Check Path:** `/health`
4. Configure these **Environment Variables** in Render:
   - `DATABASE_URL` *(secret)* — Paste your Neon PostgreSQL connection string (`postgresql://...?sslmode=require`).
   - `GEMINI_API_KEY` *(secret)* — Your Google Gemini API key.
   - `FLASK_SECRET_KEY` *(secret)* — Auto-generated by `/render.yaml` (`generateValue: true`), or set a 64-character random hex string.
   - `PYTHON_VERSION` — `3.11.2`
   - `SKIP_RUNTIME_PIP` — `1`
   - `SESSION_COOKIE_SECURE` — `1`
5. Deploy and verify `https://<your-service>.onrender.com/health` returns HTTP `200`:
   ```json
   {"status": "ok", "database": "ok", "engine": "postgresql", "storageMode": "postgresql"}
   ```

---

## Local Installation & Running

1. Navigate into `briefwise-ai/` and create a Python virtual environment:
   ```bash
   cd briefwise-ai
   python -m venv .venv
   # Linux / macOS:
   source .venv/bin/activate
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   ```
2. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Configure environment variables:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set:
   - `GEMINI_API_KEY` — Your Google Gemini API key (server-side only).
   - `DATABASE_URL` — Your Neon PostgreSQL (or local PostgreSQL) connection URI.
   - `FLASK_SECRET_KEY` — Strong random hex secret (`python -c "import secrets; print(secrets.token_hex(32))"`).
   - `FLASK_RUN_PORT` *(optional)* — Local port (defaults to `3000`).
4. Start the Flask server:
   ```bash
   python app.py
   ```
   Open `http://localhost:3000`.

---

## Security & Rate Limiting Highlights

- **Server-Side Secret Boundary:** `GEMINI_API_KEY` and `DATABASE_URL` are read strictly from server environment variables and never exposed to templates, JavaScript, logs, or error payloads.
- **Non-Bypassable IP + Account + Session Rate Limiting:** Authentication endpoints (`/api/auth/register`, `/api/auth/login`) enforce IP-based and per-email limits that cannot be reset by dropping cookies or starting fresh Demo Workspaces. Gemini endpoints (`/api/analyze`, `/api/refine-brief`) enforce IP-per-minute, IP-per-hour, session-per-minute, and global-per-hour caps.
- **CSRF & Origin Validation:** All `POST`/`PUT`/`DELETE` `/api/*` requests require a matching `X-CSRF-Token` and same-host `Origin` check.
- **Session & Cookie Hardening:** Signed `HttpOnly` cookies adapt automatically (`Secure; SameSite=None` on Render/HTTPS, `SameSite=Lax` on local HTTP) with `ProxyFix` enabled.
- **PostgreSQL Safety:** Parameterized `psycopg` queries throughout, `sslmode=require` SSL enforcement, and strict `owner_id` authorization checks (`403` cross-user, `404` missing).

---

## Verification & Checks

Run Python compilation and JavaScript syntax verification from the repository root:

```bash
python3 -m py_compile briefwise-ai/app.py briefwise-ai/security.py briefwise-ai/database.py briefwise-ai/ai_service.py briefwise-ai/schema.py briefwise-ai/pdf_generator.py
node --check briefwise-ai/static/js/script.js
```

See [`briefwise-ai/README.md`](briefwise-ai/README.md) for the complete API endpoint reference and folder layout.
