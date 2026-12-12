"""Flask application entry point for BriefWise AI."""

from __future__ import annotations

from datetime import timedelta
import hashlib
import importlib
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PYLIBS_DIR = os.environ.get("BRIEFWISE_PYLIBS_DIR") or os.path.join(
    tempfile.gettempdir(), "briefwise_pylibs"
)
REQUIREMENTS_PATH = os.path.join(BASE_DIR, "requirements.txt")
MARKER_FILE = os.path.join(PYLIBS_DIR, ".deps_sha256")
LOCK_DIR = os.path.join(tempfile.gettempdir(), "briefwise_pylibs.lockdir")


def _requirements_hash() -> str:
    try:
        with open(REQUIREMENTS_PATH, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ""


def _all_imports_work(include_gunicorn: bool = False) -> bool:
    required_modules = [
        "dotenv",
        "flask",
        "werkzeug",
        "jinja2",
        "google.genai",
        "reportlab",
        "jsonschema",
        "psycopg",
        "psycopg_pool",
    ]
    if include_gunicorn:
        required_modules.append("gunicorn")

    for mod_name in required_modules:
        try:
            importlib.import_module(mod_name)
        except Exception:  # noqa: BLE001
            return False
    return True


def _acquire_dir_lock(lock_dir: str, timeout_sec: float = 90.0) -> bool:
    """Cross-platform atomic directory lock compatible with Windows and Linux."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            os.mkdir(lock_dir)
            return True
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(lock_dir)
                if age > 120:
                    shutil.rmtree(lock_dir, ignore_errors=True)
                    continue
            except OSError:
                pass
            time.sleep(0.2)
    return False


def _ensure_runtime_dependencies() -> None:
    """Ensure Python dependencies are importable; skip runtime installs on Render builds."""
    if BASE_DIR not in sys.path:
        sys.path.insert(0, BASE_DIR)

    need_gunicorn = "--gunicorn" in sys.argv

    # Standard Python / virtualenv / Render production build path
    if _all_imports_work(include_gunicorn=need_gunicorn):
        return

    # In production builds (Render), requirements.txt is pre-installed during buildCommand
    if os.environ.get("RENDER") == "true" or os.environ.get("SKIP_RUNTIME_PIP") == "1":
        raise RuntimeError(
            "Required Python packages are missing. Run: pip install -r requirements.txt"
        )

    if PYLIBS_DIR not in sys.path:
        sys.path.insert(0, PYLIBS_DIR)

    req_hash = _requirements_hash()

    def _marker_valid() -> bool:
        if not os.path.isfile(MARKER_FILE):
            return False
        try:
            with open(MARKER_FILE, "r", encoding="utf-8") as fh:
                return fh.read().strip() == req_hash
        except OSError:
            return False

    if _marker_valid() and _all_imports_work(include_gunicorn=need_gunicorn):
        return

    if os.environ.get("_BRIEFWISE_BOOTSTRAPPED") == "1":
        raise RuntimeError(
            "Failed to import Python dependencies. Install them with: pip install -r requirements.txt"
        )

    acquired = _acquire_dir_lock(LOCK_DIR)
    try:
        if _marker_valid() and _all_imports_work(include_gunicorn=need_gunicorn):
            return

        staging_dir = f"{PYLIBS_DIR}.staging"
        shutil.rmtree(staging_dir, ignore_errors=True)
        os.makedirs(staging_dir, exist_ok=True)

        pip_check = subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        if pip_check.returncode == 0:
            pip_runner = [sys.executable, "-m", "pip"]
        else:
            pip_pyz = os.path.join(tempfile.gettempdir(), "briefwise_pip.pyz")
            if not os.path.exists(pip_pyz):
                tmp_pyz = f"{pip_pyz}.tmp.{os.getpid()}"
                urllib.request.urlretrieve("https://bootstrap.pypa.io/pip/pip.pyz", tmp_pyz)
                os.replace(tmp_pyz, pip_pyz)
            pip_runner = [sys.executable, pip_pyz]

        cmd = pip_runner + [
            "install",
            "--no-cache-dir",
            "--disable-pip-version-check",
            "--root-user-action=ignore",
            "--target",
            staging_dir,
            "-r",
            REQUIREMENTS_PATH,
        ]
        subprocess.run(cmd, check=True)

        with open(os.path.join(staging_dir, ".deps_sha256"), "w", encoding="utf-8") as fh:
            fh.write(req_hash)

        shutil.rmtree(PYLIBS_DIR, ignore_errors=True)
        os.replace(staging_dir, PYLIBS_DIR)
    finally:
        if acquired:
            shutil.rmtree(LOCK_DIR, ignore_errors=True)

    os.environ["_BRIEFWISE_BOOTSTRAPPED"] = "1"
    if __name__ == "__main__":
        os.execv(sys.executable, [sys.executable] + sys.argv)
    importlib.invalidate_caches()


_ensure_runtime_dependencies()

if __name__ == "__main__" and "--setup-only" in sys.argv:
    sys.exit(0)

if __name__ == "__main__" and "--gunicorn" in sys.argv:
    if os.name == "nt":
        raise RuntimeError("Gunicorn is not supported on Windows. Run `python app.py` instead.")
    existing_pythonpath = os.environ.get("PYTHONPATH", "")
    path_parts = [PYLIBS_DIR, BASE_DIR] + ([existing_pythonpath] if existing_pythonpath else [])
    os.environ["PYTHONPATH"] = os.pathsep.join(path_parts)
    bind_port = os.environ.get("PORT") or os.environ.get("FLASK_RUN_PORT") or "3000"
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "gunicorn",
            "--chdir",
            BASE_DIR,
            "--workers",
            "1",
            "--threads",
            "4",
            "--timeout",
            "120",
            "--bind",
            f"0.0.0.0:{bind_port}",
            "app:app",
        ],
    )

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, session
from flask.sessions import SecureCookieSessionInterface
import jsonschema
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from ai_service import (
    AIServiceError,
    ValidationError,
    analyze_client_request,
    refine_brief_with_answers,
)
from database import (
    DatabaseError,
    DuplicateEmailError,
    check_db_health,
    claim_workspace_projects,
    create_project,
    create_user,
    delete_project,
    get_project,
    get_project_owner,
    get_storage_status,
    get_user_by_email,
    get_user_by_id,
    init_db,
    list_projects,
    update_project,
)
from pdf_generator import generate_brief_pdf
from schema import VALID_ROLES, validate_analysis_payload
from security import (
    apply_security_headers,
    ensure_workspace_session,
    get_client_ip,
    get_csrf_token,
    get_current_owner_id,
    get_rate_limit_config,
    rate_limiter,
    rotate_session_security,
    validate_login_input,
    validate_registration_input,
    verify_origin_and_csrf,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("briefwise")


class AdaptiveCookieSessionInterface(SecureCookieSessionInterface):
    """Issue HttpOnly cookies with Secure + SameSite=None on HTTPS and Lax on local HTTP."""

    def get_cookie_secure(self, flask_app: Flask) -> bool:
        override = os.environ.get("SESSION_COOKIE_SECURE", "").strip()
        if override == "1":
            return True
        if override == "0":
            return False
        if os.environ.get("RENDER") == "true":
            return True
        return bool(request.is_secure)

    def get_cookie_samesite(self, flask_app: Flask) -> str | None:
        return "None" if self.get_cookie_secure(flask_app) else "Lax"


app = Flask(__name__)
secret_env = os.environ.get("FLASK_SECRET_KEY", "").strip()
if not secret_env:
    logger.warning("FLASK_SECRET_KEY is not set; using an ephemeral per-process secret key.")
app.secret_key = secret_env or secrets.token_bytes(32)
app.session_interface = AdaptiveCookieSessionInterface()
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB request size limit
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_NAME"] = "briefwise_session"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

# Initialize and safely migrate PostgreSQL schema on startup when DATABASE_URL is set
try:
    if not init_db():
        logger.warning("DATABASE_URL is not set; PostgreSQL persistence routes will return 503 until configured.")
except DatabaseError as exc:
    logger.warning("Database initialization deferred: %s", exc)


@app.context_processor
def inject_template_security():
    """Provide active CSRF token and database status cleanly to HTML templates."""
    if request.endpoint == "static" or request.path == "/health":
        return {
            "csrf_token": "",
            "storage_status": {
                "mode": "postgresql",
                "is_ephemeral": False,
                "is_configured": True,
                "footer_label": "Neon PostgreSQL Storage",
            },
        }
    return {"csrf_token": get_csrf_token(), "storage_status": get_storage_status()}


@app.before_request
def enforce_session_and_csrf():
    if request.path == "/health" or request.path.startswith("/static/"):
        return None

    ensure_workspace_session()

    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
        ok, err_msg = verify_origin_and_csrf(request)
        if not ok:
            return jsonify({"error": err_msg}), 403
    return None


@app.after_request
def attach_security_headers(response: Response):
    return apply_security_headers(response, request.is_secure)


def _check_rate_limits(rules: list[tuple[str, int, int]]):
    allowed, retry_after = rate_limiter.check_all(rules)
    if not allowed:
        resp = jsonify(
            {
                "error": (
                    f"Rate limit exceeded for this action. "
                    f"Please wait {retry_after} second(s) before trying again."
                )
            }
        )
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    return None


def _check_auth_ip_limit():
    cfg = get_rate_limit_config()
    ip = get_client_ip(request)
    return _check_rate_limits([(f"auth_ip:{ip}", *cfg["auth_ip"])])


def _check_ai_limits():
    cfg = get_rate_limit_config()
    ip = get_client_ip(request)
    owner = get_current_owner_id()
    return _check_rate_limits(
        [
            (f"ai_ip_min:{ip}", *cfg["ai_ip_minute"]),
            (f"ai_ip_hr:{ip}", *cfg["ai_ip_hour"]),
            (f"ai_owner_min:{owner}", *cfg["ai_owner_minute"]),
            ("ai_global_hr", *cfg["ai_global_hour"]),
        ]
    )


def _check_crud_limits():
    cfg = get_rate_limit_config()
    ip = get_client_ip(request)
    owner = get_current_owner_id()
    return _check_rate_limits(
        [
            (f"crud_ip:{ip}", *cfg["crud_ip"]),
            (f"crud_owner:{owner}", *cfg["crud_owner"]),
        ]
    )


# ---------------------------------------------------------------------------
# Safe Global Error Handlers (never leak stack traces or secrets)
# ---------------------------------------------------------------------------


@app.errorhandler(400)
def handle_bad_request(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Malformed or invalid request."}), 400
    return "Bad Request", 400


@app.errorhandler(403)
def handle_forbidden(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Access denied."}), 403
    return "Forbidden", 403


@app.errorhandler(404)
def handle_not_found(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Requested resource not found."}), 404
    return render_template("index.html", active_nav="intake"), 404


@app.errorhandler(405)
def handle_method_not_allowed(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "HTTP method not allowed for this endpoint."}), 405
    return "Method Not Allowed", 405


@app.errorhandler(413)
def handle_request_too_large(_err):
    return jsonify({"error": "Request payload exceeds the 2 MB limit."}), 413


@app.errorhandler(DatabaseError)
def handle_database_error(err: DatabaseError):
    status = getattr(err, "status_code", 503)
    if request.path.startswith("/api/"):
        return jsonify({"error": str(err)}), status
    return str(err), status


@app.errorhandler(500)
def handle_internal_error(err):
    logger.exception("Unhandled server error on %s", request.path, exc_info=err)
    if request.path.startswith("/api/"):
        return jsonify({"error": "An unexpected server error occurred. Please try again."}), 500
    return "Internal Server Error", 500


def _safe_filename(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "project-brief").lower()).strip("-")
    return f"{slug or 'project-brief'}-briefwise.pdf"


def _auth_state_payload() -> dict:
    user_id = session.get("user_id")
    user = get_user_by_id(user_id) if isinstance(user_id, int) else None
    if user is None and "user_id" in session:
        session.pop("user_id", None)
    return {
        "authenticated": user is not None,
        "user": user,
        "workspaceMode": "account" if user is not None else "demo",
        "csrfToken": get_csrf_token(),
    }


# ---------------------------------------------------------------------------
# HTML Page Routes
# ---------------------------------------------------------------------------


@app.get("/")
def index_page():
    return render_template("index.html", active_nav="intake")


@app.get("/results")
def results_page():
    return render_template("results.html", active_nav="results", project_id=None, not_found=False, access_denied=False)


@app.get("/results/<int:project_id>")
def saved_results_page(project_id: int):
    owner_id = get_current_owner_id()
    try:
        actual_owner = get_project_owner(project_id)
    except DatabaseError:
        return (
            render_template(
                "results.html",
                active_nav="results",
                project_id=project_id,
                not_found=True,
                access_denied=False,
            ),
            503,
        )
    if actual_owner is None:
        return (
            render_template(
                "results.html",
                active_nav="results",
                project_id=project_id,
                not_found=True,
                access_denied=False,
            ),
            404,
        )
    if actual_owner != owner_id:
        return (
            render_template(
                "results.html",
                active_nav="results",
                project_id=project_id,
                not_found=False,
                access_denied=True,
            ),
            403,
        )
    return render_template(
        "results.html",
        active_nav="results",
        project_id=project_id,
        not_found=False,
        access_denied=False,
    )


@app.get("/history")
def history_page():
    return render_template("history.html", active_nav="history")


# ---------------------------------------------------------------------------
# Authentication & Session Routes
# ---------------------------------------------------------------------------


@app.get("/api/auth/session")
def api_auth_session():
    return jsonify(_auth_state_payload())


@app.post("/api/auth/register")
def api_auth_register():
    cfg = get_rate_limit_config()
    ip = get_client_ip(request)
    limited = _check_rate_limits(
        [
            (f"auth_ip:{ip}", *cfg["auth_ip"]),
            (f"auth_reg_ip:{ip}", *cfg["auth_register_ip"]),
        ]
    )
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON registration payload."}), 400

    try:
        email, display_name, password = validate_registration_input(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    password_hash = generate_password_hash(password)
    try:
        user = create_user(email, display_name, password_hash)
    except DuplicateEmailError:
        return jsonify({"error": "An account with this email already exists."}), 409

    anon_owner = session.get("anon_owner_id", "")
    new_owner = f"user:{user['id']}"
    migrated = claim_workspace_projects(anon_owner, new_owner)
    session["user_id"] = user["id"]
    rotate_session_security()

    resp = _auth_state_payload()
    resp["migratedProjectsCount"] = migrated
    return jsonify(resp), 201


@app.post("/api/auth/login")
def api_auth_login():
    cfg = get_rate_limit_config()
    ip = get_client_ip(request)
    limited = _check_rate_limits([(f"auth_ip:{ip}", *cfg["auth_ip"])])
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON login payload."}), 400

    try:
        email, password = validate_login_input(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    acct_limited = _check_rate_limits([(f"auth_acct:{email}", *cfg["auth_account"])])
    if acct_limited is not None:
        return acct_limited

    user_row = get_user_by_email(email)
    if user_row is None or not check_password_hash(user_row["passwordHash"], password):
        return jsonify({"error": "Invalid email or password."}), 401

    anon_owner = session.get("anon_owner_id", "")
    new_owner = f"user:{user_row['id']}"
    migrated = claim_workspace_projects(anon_owner, new_owner)
    session["user_id"] = user_row["id"]
    rotate_session_security()

    resp = _auth_state_payload()
    resp["migratedProjectsCount"] = migrated
    return jsonify(resp)


@app.post("/api/auth/logout")
def api_auth_logout():
    limited = _check_crud_limits()
    if limited is not None:
        return limited
    session.pop("user_id", None)
    session["anon_owner_id"] = f"ws_{secrets.token_hex(16)}"
    rotate_session_security()
    return jsonify(_auth_state_payload())


# ---------------------------------------------------------------------------
# Health & AI Analysis API Routes
# ---------------------------------------------------------------------------



@app.get("/health")
def health_check():
    """Lightweight application health check for Render."""
    return jsonify({
        "status": "ok",
        "application": "BriefWise AI"
    }), 200


@app.get("/ready")
def readiness_check():
    """Check whether PostgreSQL is available."""
    try:
        healthy, db_state = check_db_health()
        if healthy:
            return jsonify({
                "status": "ready",
                "database": "ok"
            }), 200

        return jsonify({
            "status": "not_ready",
            "database": db_state
        }), 503

    except Exception:
        logger.exception("Database readiness check failed")
        return jsonify({
            "status": "not_ready",
            "database": "unavailable"
        }), 503



@app.post("/api/analyze")
def api_analyze():
    limited = _check_ai_limits()
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    request_text = payload.get("requestText")
    role = payload.get("role", "Freelance Developer")

    if not isinstance(request_text, str):
        return jsonify({"error": "requestText must be a text string."}), 400
    if not isinstance(role, str) or (role not in VALID_ROLES):
        return jsonify({"error": "Invalid perspective role selected."}), 400

    try:
        result = analyze_client_request(request_text, role)
        return jsonify(result)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except AIServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@app.post("/api/refine-brief")
def api_refine_brief():
    limited = _check_ai_limits()
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON request payload for brief refinement."}), 400

    original_request = payload.get("originalRequest")
    resolved_questions = payload.get("resolvedQuestions")
    current_brief = payload.get("currentBrief", {})

    if not isinstance(original_request, str) or not isinstance(resolved_questions, list):
        return jsonify({"error": "Invalid request payload for brief refinement."}), 400
    if not isinstance(current_brief, dict):
        return jsonify({"error": "currentBrief must be a JSON object."}), 400

    try:
        updated_brief = refine_brief_with_answers(
            original_request, resolved_questions, current_brief
        )
        return jsonify({"brief": updated_brief})
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except AIServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


# ---------------------------------------------------------------------------
# Owner-Scoped PostgreSQL CRUD Routes
# ---------------------------------------------------------------------------


@app.get("/api/projects")
def api_list_projects():
    query = request.args.get("q", "")
    if len(query) > 200:
        return jsonify({"error": "Search query exceeds 200 characters."}), 400
    owner_id = get_current_owner_id()
    projects = list_projects(query, owner_id=owner_id)
    return jsonify({"projects": projects})


@app.post("/api/projects")
def api_create_project():
    limited = _check_crud_limits()
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON project payload."}), 400
    owner_id = get_current_owner_id()
    try:
        saved = create_project(payload, owner_id=owner_id)
        return jsonify(saved), 201
    except jsonschema.ValidationError as exc:
        return jsonify({"error": f"Project validation failed: {exc.message}"}), 400


@app.get("/api/projects/<int:project_id>")
def api_get_project(project_id: int):
    owner_id = get_current_owner_id()
    actual_owner = get_project_owner(project_id)
    if actual_owner is None:
        return jsonify({"error": "Saved project not found."}), 404
    if actual_owner != owner_id:
        return jsonify({"error": "Access denied: this project belongs to another workspace or user."}), 403
    project = get_project(project_id, owner_id=owner_id)
    if project is None:
        return jsonify({"error": "Saved project not found."}), 404
    return jsonify(project)


@app.put("/api/projects/<int:project_id>")
def api_update_project(project_id: int):
    limited = _check_crud_limits()
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON project payload."}), 400

    owner_id = get_current_owner_id()
    actual_owner = get_project_owner(project_id)
    if actual_owner is None:
        return jsonify({"error": "Saved project not found."}), 404
    if actual_owner != owner_id:
        return jsonify({"error": "Access denied: you do not have permission to edit this project."}), 403

    try:
        updated = update_project(project_id, payload, owner_id=owner_id)
        if updated is None:
            return jsonify({"error": "Saved project not found."}), 404
        return jsonify(updated)
    except jsonschema.ValidationError as exc:
        return jsonify({"error": f"Project validation failed: {exc.message}"}), 400


@app.delete("/api/projects/<int:project_id>")
def api_delete_project(project_id: int):
    limited = _check_crud_limits()
    if limited is not None:
        return limited

    owner_id = get_current_owner_id()
    actual_owner = get_project_owner(project_id)
    if actual_owner is None:
        return jsonify({"error": "Saved project not found."}), 404
    if actual_owner != owner_id:
        return jsonify({"error": "Access denied: you do not have permission to delete this project."}), 403

    deleted = delete_project(project_id, owner_id=owner_id)
    if not deleted:
        return jsonify({"error": "Saved project not found."}), 404
    return jsonify({"deleted": True, "id": project_id})


# ---------------------------------------------------------------------------
# ReportLab PDF Export Routes
# ---------------------------------------------------------------------------


@app.post("/api/export-pdf")
def api_export_pdf():
    limited = _check_crud_limits()
    if limited is not None:
        return limited

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON payload for PDF export."}), 400
    try:
        validated = validate_analysis_payload(payload)
    except jsonschema.ValidationError as exc:
        return jsonify({"error": f"Invalid brief data: {exc.message}"}), 400

    pdf_bytes = generate_brief_pdf(validated)
    filename = _safe_filename(validated.get("projectTitle", "project-brief"))
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/projects/<int:project_id>/pdf")
def api_export_saved_project_pdf(project_id: int):
    owner_id = get_current_owner_id()
    actual_owner = get_project_owner(project_id)
    if actual_owner is None:
        return jsonify({"error": "Saved project not found."}), 404
    if actual_owner != owner_id:
        return jsonify({"error": "Access denied: you do not have permission to export this project."}), 403

    project = get_project(project_id, owner_id=owner_id)
    if project is None:
        return jsonify({"error": "Saved project not found."}), 404

    pdf_bytes = generate_brief_pdf(project)
    filename = _safe_filename(project.get("projectTitle", "project-brief"))
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


if __name__ == "__main__":
    dev_port = int(os.environ.get("PORT") or os.environ.get("FLASK_RUN_PORT") or 3000)
    app.run(host="0.0.0.0", port=dev_port, debug=False, use_reloader=False, threaded=True)
