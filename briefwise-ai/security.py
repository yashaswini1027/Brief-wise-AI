"""Security utilities for BriefWise AI: CSRF, session ownership, rate limiting, and validation."""

from __future__ import annotations

import hmac
import math
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Any
from urllib.parse import urlparse

from flask import Request, Response, session

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class RateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with atomic multi-bucket checks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._ops = 0

    def _prune_stale_buckets(self, now: float) -> None:
        stale_cutoff = now - 3600
        stale_keys = [
            k for k, dq in self._hits.items()
            if not dq or dq[-1] < stale_cutoff
        ]
        for k in stale_keys:
            del self._hits[k]

    def check_all(self, rules: list[tuple[str, int, int]]) -> tuple[bool, int]:
        """Atomically verify all (key, limit, window_seconds) rules before recording a hit."""
        active_rules = [(k, lim, win) for (k, lim, win) in rules if lim > 0 and win > 0]
        if not active_rules:
            return True, 0

        now = time.monotonic()
        with self._lock:
            self._ops += 1
            if self._ops % 250 == 0 or len(self._hits) > 2500:
                self._prune_stale_buckets(now)

            for key, limit, window_seconds in active_rules:
                cutoff = now - window_seconds
                bucket = self._hits[key]
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) >= limit:
                    retry_after = max(1, int(math.ceil(bucket[0] + window_seconds - now)))
                    return False, retry_after

            for key, _limit, _window_seconds in active_rules:
                self._hits[key].append(now)
            return True, 0

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record a request if under limit; return (allowed, retry_after_seconds)."""
        return self.check_all([(key, limit, window_seconds)])

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (used in test harnesses)."""
        with self._lock:
            self._hits.clear()
            self._ops = 0


rate_limiter = RateLimiter()


def get_rate_limit_config() -> dict[str, tuple[int, int]]:
    """Read rate limits from environment variables with production-safe defaults."""
    def _int_env(name: str, default: int) -> int:
        raw = os.environ.get(name, "").strip()
        if not raw:
            return default
        try:
            return max(1, int(raw))
        except ValueError:
            return default

    return {
        "ai_ip_minute": (_int_env("AI_IP_RATE_LIMIT_PER_MINUTE", 12), 60),
        "ai_ip_hour": (_int_env("AI_IP_RATE_LIMIT_PER_HOUR", 60), 3600),
        "ai_owner_minute": (_int_env("AI_RATE_LIMIT_PER_MINUTE", 10), 60),
        "ai_global_hour": (_int_env("AI_GLOBAL_RATE_LIMIT_PER_HOUR", 300), 3600),
        "auth_ip": (_int_env("AUTH_RATE_LIMIT_PER_5MIN", 12), 300),
        "auth_register_ip": (_int_env("REGISTER_RATE_LIMIT_PER_HOUR", 15), 3600),
        "auth_account": (_int_env("AUTH_ACCOUNT_RATE_LIMIT_PER_5MIN", 8), 300),
        "crud_ip": (_int_env("CRUD_IP_RATE_LIMIT_PER_MINUTE", 120), 60),
        "crud_owner": (_int_env("CRUD_RATE_LIMIT_PER_MINUTE", 90), 60),
    }


def get_client_ip(req: Request) -> str:
    """Return best-effort client IP after ProxyFix."""
    return (req.remote_addr or "127.0.0.1").strip()


def ensure_workspace_session() -> str:
    """Ensure signed Flask session carries an isolated owner identifier and CSRF token."""
    if not session.get("anon_owner_id"):
        session["anon_owner_id"] = f"ws_{secrets.token_hex(16)}"
    if not session.get("csrf_token"):
        session["csrf_token"] = secrets.token_urlsafe(32)
    session.permanent = True
    return get_current_owner_id()


def get_current_owner_id() -> str:
    """Return the active owner ID for saved briefs (authenticated user or isolated demo workspace)."""
    user_id = session.get("user_id")
    if isinstance(user_id, int) and user_id > 0:
        return f"user:{user_id}"
    anon_id = session.get("anon_owner_id")
    if isinstance(anon_id, str) and anon_id.startswith("ws_"):
        return anon_id
    new_anon = f"ws_{secrets.token_hex(16)}"
    session["anon_owner_id"] = new_anon
    return new_anon


def get_csrf_token() -> str:
    """Return the active session's CSRF token, creating it if absent."""
    token = session.get("csrf_token")
    if not isinstance(token, str) or len(token) < 16:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def rotate_session_security() -> None:
    """Rotate CSRF token upon authentication state transitions."""
    session["csrf_token"] = secrets.token_urlsafe(32)
    session.modified = True


def verify_origin_and_csrf(req: Request) -> tuple[bool, str]:
    """Validate Origin (when sent) and CSRF token on state-changing requests."""
    origin = req.headers.get("Origin", "").strip()
    if origin and origin.lower() != "null":
        parsed_origin = urlparse(origin)
        expected_host = (req.headers.get("X-Forwarded-Host") or req.host or "").split(",")[0].strip().lower()
        origin_host = (parsed_origin.netloc or "").strip().lower()
        if expected_host and origin_host and origin_host != expected_host:
            return False, "Cross-origin request blocked."

    expected_token = session.get("csrf_token")
    if not isinstance(expected_token, str) or not expected_token:
        return False, "Session expired or CSRF token missing. Refresh the page and try again."

    provided_token = req.headers.get("X-CSRF-Token")
    if not provided_token and req.is_json:
        json_body = req.get_json(silent=True)
        if isinstance(json_body, dict):
            provided_token = json_body.get("_csrf_token")
    if not isinstance(provided_token, str) or not provided_token:
        return False, "Missing CSRF token. Refresh the page and try again."

    if not hmac.compare_digest(expected_token, provided_token.strip()):
        return False, "Invalid CSRF token. Refresh the page and try again."

    return True, ""


def apply_security_headers(response: Response, is_secure_request: bool) -> Response:
    """Attach defensive HTTP response headers compatible with iframe previews and Render HTTPS."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self';",
    )
    if is_secure_request:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


def validate_registration_input(payload: dict[str, Any]) -> tuple[str, str, str]:
    """Validate and normalize sign-up fields: returns (email, display_name, password)."""
    raw_email = payload.get("email")
    raw_name = payload.get("displayName", "")
    raw_password = payload.get("password")

    if not isinstance(raw_email, str) or not isinstance(raw_password, str):
        raise ValueError("Email and password must be text values.")
    if not isinstance(raw_name, str):
        raise ValueError("Display name must be a text value.")

    email = raw_email.strip().lower()
    if len(email) > 160 or not EMAIL_REGEX.match(email):
        raise ValueError("Please enter a valid email address.")

    display_name = re.sub(r"\s+", " ", raw_name).strip() or email.split("@", 1)[0]
    if len(display_name) < 2 or len(display_name) > 80:
        raise ValueError("Display name must be between 2 and 80 characters.")

    if len(raw_password) < 8 or len(raw_password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")

    return email, display_name, raw_password


def validate_login_input(payload: dict[str, Any]) -> tuple[str, str]:
    """Validate and normalize sign-in fields: returns (email, password)."""
    raw_email = payload.get("email")
    raw_password = payload.get("password")
    if not isinstance(raw_email, str) or not isinstance(raw_password, str):
        raise ValueError("Email and password are required.")

    email = raw_email.strip().lower()
    if not email or len(email) > 160 or not EMAIL_REGEX.match(email):
        raise ValueError("Please enter a valid email address.")
    if not raw_password or len(raw_password) > 128:
        raise ValueError("Please enter your password.")

    return email, raw_password
