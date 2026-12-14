"""Serverless PostgreSQL persistence layer (Neon-compatible) for BriefWise AI."""

from __future__ import annotations

import atexit
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import logging
import os
import re
import threading
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import psycopg
from psycopg import errors as pg_errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout

from schema import validate_analysis_payload

LEGACY_UNASSIGNED_OWNER = "legacy-unassigned"
_ADVISORY_MIGRATION_LOCK_ID = 74829104

logger = logging.getLogger(__name__)

_pool_lock = threading.Lock()
_schema_lock = threading.Lock()
_pool: ConnectionPool | None = None
_pool_dsn: str = ""
_schema_initialized: bool = False


class DatabaseError(RuntimeError):
    """Base exception for safe PostgreSQL operational and configuration errors."""

    status_code = 503


class DatabaseNotConfiguredError(DatabaseError):
    """Raised when DATABASE_URL is missing or invalid."""

    status_code = 503


class DatabaseUnavailableError(DatabaseError):
    """Raised when the PostgreSQL server cannot be reached."""

    status_code = 503


class DuplicateEmailError(DatabaseError):
    """Raised when registering an email address that already exists."""

    status_code = 409


def has_database_url() -> bool:
    """Return True if DATABASE_URL is non-empty in environment variables."""
    return bool(os.environ.get("DATABASE_URL", "").strip())


def get_normalized_database_url() -> str:
    """Read and normalize DATABASE_URL without ever logging or exposing credentials."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        raise DatabaseNotConfiguredError(
            "PostgreSQL database is not configured. Set DATABASE_URL to your Neon connection string."
        )

    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://") :]

    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is malformed. Verify your Neon PostgreSQL connection string."
        ) from exc

    if parsed.scheme not in ("postgresql", "postgres") or not parsed.hostname:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL must be a valid PostgreSQL URI (postgresql://...)."
        )

    hostname = (parsed.hostname or "").lower()
    is_local = hostname in ("localhost", "127.0.0.1", "::1")
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    query_keys = {k.lower() for k, _ in query_pairs}

    if not is_local and "sslmode" not in query_keys:
        query_pairs.append(("sslmode", "require"))

    normalized = urlunsplit(
        (
            "postgresql",
            parsed.netloc,
            parsed.path,
            urlencode(query_pairs),
            "",
        )
    )
    return normalized


def get_storage_status() -> dict[str, Any]:
    """Report current PostgreSQL configuration status cleanly to UI and /health."""
    if has_database_url():
        return {
            "mode": "postgresql",
            "is_ephemeral": False,
            "is_configured": True,
            "footer_label": "Neon PostgreSQL Storage",
        }
    return {
        "mode": "unconfigured",
        "is_ephemeral": False,
        "is_configured": False,
        "footer_label": "PostgreSQL (Set DATABASE_URL)",
    }


def _get_pool() -> ConnectionPool:
    """Return a lazily created serverless-friendly ConnectionPool (min_size=0)."""
    global _pool, _pool_dsn, _schema_initialized
    dsn = get_normalized_database_url()

    with _pool_lock:
        if _pool is not None and _pool_dsn == dsn:
            return _pool

        if _pool is not None:
            try:
                _pool.close()
            except Exception:  # noqa: BLE001
                pass
            _pool = None
            _schema_initialized = False

        _pool = ConnectionPool(
            conninfo=dsn,
            min_size=0,
            max_size=5,
            max_lifetime=300.0,
            max_idle=60.0,
            timeout=15.0,
            open=True,
            check=ConnectionPool.check_connection,
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": 10,
            },
        )
        _pool_dsn = dsn
        return _pool


def close_pool() -> None:
    """Close active connection pool cleanly on process shutdown."""
    global _pool, _pool_dsn, _schema_initialized
    with _pool_lock:
        if _pool is not None:
            try:
                _pool.close()
            except Exception:  # noqa: BLE001
                pass
            _pool = None
            _pool_dsn = ""
            _schema_initialized = False


atexit.register(close_pool)


def _safe_db_error_summary(exc: BaseException) -> str:
    """Return useful PostgreSQL diagnostics without exposing connection credentials."""
    message = str(exc).strip()
    message = re.sub(
        r"(?i)(postgres(?:ql)?://)[^@\\s]+@",
        r"\\1[REDACTED]@",
        message,
    )
    message = re.sub(r"(?i)(password\\s*[=:]\\s*)[^\\s,;]+", r"\\1[REDACTED]", message)
    sqlstate = getattr(exc, "sqlstate", None)
    details = f"type={type(exc).__name__}"
    if sqlstate:
        details += f" sqlstate={sqlstate}"
    if message:
        details += f" message={message[:500]}"
    return details


@contextmanager
def _get_connection() -> Iterator[psycopg.Connection]:
    """Acquire a verified pooled PostgreSQL connection and log safe diagnostics."""
    try:
        # Pool creation belongs inside this try so configuration and startup failures
        # are reported through the same safe diagnostic path as connection failures.
        pool = _get_pool()
        with pool.connection() as conn:
            yield conn
    except DatabaseError:
        raise
    except (PoolTimeout, psycopg.OperationalError) as exc:
        logger.error("PostgreSQL connection unavailable: %s", _safe_db_error_summary(exc))
        raise DatabaseUnavailableError(
            "Unable to reach PostgreSQL database. Check DATABASE_URL and Neon connectivity."
        ) from exc
    except psycopg.Error as exc:
        logger.error("PostgreSQL operation failed: %s", _safe_db_error_summary(exc))
        raise DatabaseUnavailableError(
            "A PostgreSQL database error occurred while processing the request."
        ) from exc


def _run_migrations(conn: psycopg.Connection) -> None:
    """Apply safe, idempotent, versioned PostgreSQL schema migrations under advisory lock."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_ADVISORY_MIGRATION_LOCK_ID,))

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            owner_id TEXT NOT NULL DEFAULT 'legacy-unassigned',
            title TEXT NOT NULL,
            role TEXT NOT NULL,
            original_request TEXT NOT NULL,
            summary TEXT NOT NULL,
            human_reviewed BOOLEAN NOT NULL DEFAULT FALSE,
            estimates_approved BOOLEAN NOT NULL DEFAULT FALSE,
            confirmed_count INTEGER NOT NULL DEFAULT 0,
            unclear_count INTEGER NOT NULL DEFAULT 0,
            missing_count INTEGER NOT NULL DEFAULT 0,
            analysis_json JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )

    # Non-destructive column check in case a pre-existing projects table lacked owner_id
    col_row = conn.execute(
        """
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'projects'
          AND column_name = 'owner_id'
        """
    ).fetchone()
    if col_row is None:
        conn.execute(
            "ALTER TABLE projects ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'legacy-unassigned'"
        )

    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_projects_owner_updated
        ON projects (owner_id, updated_at DESC, id DESC)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_users_email_lower
        ON users (LOWER(email))
        """
    )

    conn.execute(
        """
        INSERT INTO schema_migrations (version, name)
        VALUES (1, '001_initial_postgresql_schema')
        ON CONFLICT (version) DO NOTHING
        """
    )
    conn.commit()


def init_db() -> bool:
    """Initialize PostgreSQL tables and run idempotent migrations."""
    global _schema_initialized
    if not has_database_url():
        return False

    with _schema_lock:
        with _get_connection() as conn:
            _run_migrations(conn)
        _schema_initialized = True
    return True


def _ensure_ready() -> None:
    """Ensure schema is initialized once per process before executing database queries."""
    global _schema_initialized
    if _schema_initialized:
        return
    with _schema_lock:
        if _schema_initialized:
            return
        with _get_connection() as conn:
            _run_migrations(conn)
        _schema_initialized = True


def check_db_health() -> tuple[bool, str]:
    """Verify PostgreSQL connectivity via SELECT 1 without leaking credentials."""
    if not has_database_url():
        return False, "unconfigured"
    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            if row and row.get("ok") == 1:
                return True, "ok"
        return False, "unavailable"
    except DatabaseError as exc:
        cause = exc.__cause__ or exc
        logger.error(
            "PostgreSQL readiness check failed: %s",
            _safe_db_error_summary(cause),
        )
        return False, "unavailable"


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value or "")


def _parse_json_col(raw_val: Any) -> dict[str, Any]:
    if isinstance(raw_val, dict):
        return dict(raw_val)
    if isinstance(raw_val, str):
        return json.loads(raw_val)
    return {}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------------------
# User Accounts
# ---------------------------------------------------------------------------


def create_user(email: str, display_name: str, password_hash: str) -> dict[str, Any]:
    """Insert a new user record. Raises DuplicateEmailError if email already exists."""
    _ensure_ready()
    clean_email = email.strip().lower()
    now = datetime.now(timezone.utc)
    try:
        with _get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO users (email, display_name, password_hash, created_at)
                VALUES (%s, %s, %s, %s)
                RETURNING id, email, display_name, created_at
                """,
                (clean_email, display_name, password_hash, now),
            ).fetchone()
            conn.commit()
    except pg_errors.UniqueViolation as exc:
        raise DuplicateEmailError("An account with this email already exists.") from exc
    except psycopg.IntegrityError as exc:
        raise DuplicateEmailError("An account with this email already exists.") from exc

    return {
        "id": int(row["id"]),
        "email": row["email"],
        "displayName": row["display_name"],
        "createdAt": _iso(row["created_at"]),
    }


def get_user_by_email(email: str) -> dict[str, Any] | None:
    """Fetch a user row including password hash for authentication verification."""
    _ensure_ready()
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return None
    with _get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, email, display_name, password_hash, created_at
            FROM users
            WHERE LOWER(email) = LOWER(%s)
            """,
            (clean_email,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "email": row["email"],
        "displayName": row["display_name"],
        "passwordHash": row["password_hash"],
        "createdAt": _iso(row["created_at"]),
    }


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    """Fetch public user profile fields by ID (never returns password_hash)."""
    _ensure_ready()
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT id, email, display_name, created_at FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "email": row["email"],
        "displayName": row["display_name"],
        "createdAt": _iso(row["created_at"]),
    }


def claim_workspace_projects(from_owner_id: str, to_owner_id: str) -> int:
    """Transfer saved projects from an isolated demo session to a signed-in user account."""
    if not from_owner_id or not to_owner_id or from_owner_id == to_owner_id:
        return 0
    if not from_owner_id.startswith("ws_"):
        return 0
    _ensure_ready()
    with _get_connection() as conn:
        cursor = conn.execute(
            "UPDATE projects SET owner_id = %s WHERE owner_id = %s",
            (to_owner_id, from_owner_id),
        )
        conn.commit()
        return int(cursor.rowcount or 0)


# ---------------------------------------------------------------------------
# Saved Project Briefs (Owner-Scoped CRUD)
# ---------------------------------------------------------------------------


def _extract_counts(data: dict[str, Any]) -> tuple[int, int, int]:
    reqs = data.get("requirements") or []
    confirmed = sum(1 for r in reqs if r.get("status") == "Confirmed")
    unclear = sum(1 for r in reqs if r.get("status") == "Unclear")
    missing = sum(1 for r in reqs if r.get("status") == "Missing")
    return confirmed, unclear, missing


def get_project_owner(project_id: int) -> str | None:
    """Return owner_id for a project ID, or None if the ID does not exist."""
    _ensure_ready()
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT owner_id FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()
    return str(row["owner_id"]) if row is not None else None


def create_project(data: dict[str, Any], owner_id: str) -> dict[str, Any]:
    """Validate and save a project brief to PostgreSQL scoped to owner_id."""
    if not owner_id:
        raise ValueError("owner_id is required to save a project.")
    _ensure_ready()
    validated = validate_analysis_payload(data)
    now = datetime.now(timezone.utc)
    confirmed, unclear, missing = _extract_counts(validated)

    payload_copy = dict(validated)
    payload_copy["id"] = None

    with _get_connection() as conn:
        row = conn.execute(
            """
            INSERT INTO projects (
                owner_id, title, role, original_request, summary,
                human_reviewed, estimates_approved,
                confirmed_count, unclear_count, missing_count,
                analysis_json, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, created_at, updated_at
            """,
            (
                owner_id,
                validated["projectTitle"],
                validated["targetRole"],
                validated["originalRequest"],
                validated["summary"],
                bool(validated["humanReviewed"]),
                bool(validated["estimatesApproved"]),
                confirmed,
                unclear,
                missing,
                Jsonb(payload_copy),
                now,
                now,
            ),
        ).fetchone()

        new_id = int(row["id"])
        payload_copy["id"] = new_id
        conn.execute(
            "UPDATE projects SET analysis_json = %s WHERE id = %s AND owner_id = %s",
            (Jsonb(payload_copy), new_id, owner_id),
        )
        conn.commit()

    payload_copy["createdAt"] = _iso(row["created_at"])
    payload_copy["updatedAt"] = _iso(row["updated_at"])
    return payload_copy


def list_projects(search_query: str = "", owner_id: str = "") -> list[dict[str, Any]]:
    """List saved projects owned by owner_id ordered by most recently updated."""
    if not owner_id:
        return []
    _ensure_ready()
    clean_query = (search_query or "").strip()[:200]
    with _get_connection() as conn:
        if clean_query:
            like = f"%{_escape_like(clean_query)}%"
            rows = conn.execute(
                """
                SELECT id, title, role, summary, human_reviewed, estimates_approved,
                       confirmed_count, unclear_count, missing_count,
                       analysis_json, created_at, updated_at
                FROM projects
                WHERE owner_id = %s
                  AND (
                      title ILIKE %s ESCAPE '\\'
                      OR summary ILIKE %s ESCAPE '\\'
                      OR original_request ILIKE %s ESCAPE '\\'
                  )
                ORDER BY updated_at DESC, id DESC
                """,
                (owner_id, like, like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, role, summary, human_reviewed, estimates_approved,
                       confirmed_count, unclear_count, missing_count,
                       analysis_json, created_at, updated_at
                FROM projects
                WHERE owner_id = %s
                ORDER BY updated_at DESC, id DESC
                """,
                (owner_id,),
            ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        conflict_count = 0
        active_conflict_count = 0
        try:
            parsed_json = _parse_json_col(row["analysis_json"])
            conflicts = parsed_json.get("conflicts") or []
            conflict_count = len(conflicts)
            active_conflict_count = sum(1 for c in conflicts if c.get("status") == "Active")
        except (ValueError, TypeError, AttributeError):
            pass

        results.append(
            {
                "id": int(row["id"]),
                "projectTitle": row["title"],
                "targetRole": row["role"],
                "summary": row["summary"],
                "humanReviewed": bool(row["human_reviewed"]),
                "estimatesApproved": bool(row["estimates_approved"]),
                "confirmedCount": int(row["confirmed_count"]),
                "unclearCount": int(row["unclear_count"]),
                "missingCount": int(row["missing_count"]),
                "conflictCount": conflict_count,
                "activeConflictCount": active_conflict_count,
                "createdAt": _iso(row["created_at"]),
                "updatedAt": _iso(row["updated_at"]),
            }
        )
    return results


def get_project(project_id: int, owner_id: str) -> dict[str, Any] | None:
    """Retrieve a single saved project brief by ID if owned by owner_id."""
    if not owner_id:
        return None
    _ensure_ready()
    with _get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, analysis_json, created_at, updated_at
            FROM projects
            WHERE id = %s AND owner_id = %s
            """,
            (project_id, owner_id),
        ).fetchone()

    if row is None:
        return None

    data = _parse_json_col(row["analysis_json"])
    data.setdefault("conflicts", [])
    data["id"] = int(row["id"])
    data["createdAt"] = _iso(row["created_at"])
    data["updatedAt"] = _iso(row["updated_at"])
    return data


def update_project(project_id: int, data: dict[str, Any], owner_id: str) -> dict[str, Any] | None:
    """Validate and update an existing project brief owned by owner_id in PostgreSQL."""
    _ensure_ready()
    existing = get_project(project_id, owner_id)
    if existing is None:
        return None

    validated = validate_analysis_payload(data)
    now = datetime.now(timezone.utc)
    confirmed, unclear, missing = _extract_counts(validated)

    payload_copy = dict(validated)
    payload_copy["id"] = project_id

    with _get_connection() as conn:
        row = conn.execute(
            """
            UPDATE projects
            SET title = %s,
                role = %s,
                original_request = %s,
                summary = %s,
                human_reviewed = %s,
                estimates_approved = %s,
                confirmed_count = %s,
                unclear_count = %s,
                missing_count = %s,
                analysis_json = %s,
                updated_at = %s
            WHERE id = %s AND owner_id = %s
            RETURNING created_at, updated_at
            """,
            (
                validated["projectTitle"],
                validated["targetRole"],
                validated["originalRequest"],
                validated["summary"],
                bool(validated["humanReviewed"]),
                bool(validated["estimatesApproved"]),
                confirmed,
                unclear,
                missing,
                Jsonb(payload_copy),
                now,
                project_id,
                owner_id,
            ),
        ).fetchone()
        conn.commit()

    if row is None:
        return None

    payload_copy["createdAt"] = _iso(row["created_at"])
    payload_copy["updatedAt"] = _iso(row["updated_at"])
    return payload_copy


def delete_project(project_id: int, owner_id: str) -> bool:
    """Delete a saved project brief by ID iff owned by owner_id."""
    if not owner_id:
        return False
    _ensure_ready()
    with _get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM projects WHERE id = %s AND owner_id = %s",
            (project_id, owner_id),
        )
        conn.commit()
        return int(cursor.rowcount or 0) > 0
