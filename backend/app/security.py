from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import HTTPException, Request

from .database import get_connection, init_db

SESSION_TTL_SECONDS = 60 * 60 * 12  # 12 hours


def hash_secret(raw_value: str) -> str:
    """Returns deterministic SHA-256 hex digest for API keys and admin passcodes."""
    return hashlib.sha256(raw_value.encode("utf-8")).hexdigest()


def mask_api_key(raw_key: str) -> str:
    if len(raw_key) > 12:
        return f"{raw_key[:10]}...{raw_key[-4:]}"
    return "***"


def _get_setting(key: str, db_path: str | None = None) -> str:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
    return str(row["value"]).strip() if row else ""


def _set_setting(key: str, value: str, db_path: str | None = None) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def get_admin_passcode_hash(db_path: str | None = None) -> str:
    env_secret = os.environ.get("MARGIN_RADAR_ADMIN_TOKEN", "").strip()
    if env_secret:
        return hash_secret(env_secret)
    return _get_setting("admin_passcode_hash", db_path)


def is_admin_auth_required(db_path: str | None = None) -> bool:
    return bool(get_admin_passcode_hash(db_path))


def _session_signing_key(db_path: str | None = None) -> bytes:
    admin_hash = get_admin_passcode_hash(db_path)
    salt = _get_setting("session_salt", db_path)
    if not salt:
        salt = secrets.token_hex(16)
        _set_setting("session_salt", salt, db_path)
    return hashlib.sha256(f"{admin_hash}:{salt}".encode("utf-8")).digest()


def issue_admin_session_token(db_path: str | None = None) -> tuple[str, int]:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    nonce = secrets.token_hex(8)
    payload_b64 = base64.urlsafe_b64encode(f"{exp}:{nonce}".encode("utf-8")).decode("ascii")
    sig = hmac.new(
        _session_signing_key(db_path),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"mrs1.{payload_b64}.{sig}", exp


def verify_admin_session_token(token: str, db_path: str | None = None) -> bool:
    if not token:
        return False
    admin_hash = get_admin_passcode_hash(db_path)
    if not admin_hash:
        return True

    # Also allow direct raw MARGIN_RADAR_ADMIN_TOKEN for CLI / automation callers
    if hmac.compare_digest(hash_secret(token), admin_hash):
        return True

    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "mrs1":
        return False
    _, payload_b64, sig = parts
    expected_sig = hmac.new(
        _session_signing_key(db_path),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return False
    try:
        decoded = base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8")
        exp_str, _ = decoded.split(":", 1)
        return int(exp_str) > int(time.time())
    except Exception:
        return False


def extract_bearer_or_header(request: Request, header_name: str = "x-admin-token") -> str:
    explicit = request.headers.get(header_name, "").strip()
    if explicit:
        return explicit
    auth_header = request.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def verify_admin_request(request: Request) -> None:
    """FastAPI dependency enforcing admin auth whenever a passcode/token is configured."""
    if not is_admin_auth_required():
        return
    token = extract_bearer_or_header(request, "x-admin-token")
    if not verify_admin_session_token(token):
        raise HTTPException(
            status_code=401,
            detail="Workspace locked. Authenticate via POST /api/auth/login with your admin passcode.",
        )


def verify_ingest_api_key(request: Request) -> None:
    """FastAPI dependency enforcing SHA-256 hashed per-org ingestion API key when enabled."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT key, value FROM app_settings WHERE key IN ('ingest_api_key_hash', 'ingest_api_key', 'enforce_ingest_key')"
        ).fetchall()
    kv = {str(r["key"]): str(r["value"]).strip() for r in rows}
    env_key = os.environ.get("MARGIN_RADAR_API_KEY", "").strip()
    expected_hash = hash_secret(env_key) if env_key else kv.get("ingest_api_key_hash", "")
    if not expected_hash and kv.get("ingest_api_key"):
        expected_hash = hash_secret(kv["ingest_api_key"])

    enforce = kv.get("enforce_ingest_key", "0") == "1" or bool(env_key)
    if not enforce or not expected_hash:
        return

    provided = extract_bearer_or_header(request, "x-api-key")
    if not provided or not hmac.compare_digest(hash_secret(provided), expected_hash):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid ingestion API key (pass X-API-Key or Authorization: Bearer <key>).",
        )


def is_disallowed_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def check_public_host_ssrf(host: str, *, resolve_dns: bool = False) -> None:
    allow_private = os.environ.get("ALLOW_PRIVATE_ENDPOINT_PROBES", "0").strip() == "1"
    if allow_private:
        return

    clean_host = host.strip().lower().rstrip(".")
    blocked_names = {
        "localhost",
        "ip6-localhost",
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
    }
    if (
        clean_host in blocked_names
        or clean_host.endswith(".local")
        or clean_host.endswith(".internal")
        or clean_host.endswith(".localhost")
    ):
        raise ValueError(f"Internal or metadata host '{host}' cannot be probed.")

    if is_disallowed_ip(clean_host):
        raise ValueError(f"Private or loopback IP '{host}' cannot be probed.")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(clean_host, None)
        except socket.gaierror as exc:
            raise ValueError(f"Unable to resolve host '{host}': {exc}") from exc
        for info in infos:
            addr = info[4][0]
            if is_disallowed_ip(addr):
                raise ValueError(
                    f"Host '{host}' resolved to restricted internal IP '{addr}'."
                )


class SlidingWindowLimiter:
    """Simple per-IP sliding-window rate limiter for auth and public ingest endpoints."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please wait before retrying.",
            )
        bucket.append(now)


AUTH_RATE_LIMITER = SlidingWindowLimiter(max_requests=12, window_seconds=60)
INGEST_RATE_LIMITER = SlidingWindowLimiter(max_requests=120, window_seconds=60)
