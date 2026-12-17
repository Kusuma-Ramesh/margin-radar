from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from typing import Any, Iterator, Optional

from fastapi import HTTPException, Request

from .database import (
    DEFAULT_ORG_ID,
    get_connection,
    init_db,
    reset_current_org_id,
    set_current_org_id,
)

SESSION_TTL_SECONDS = 60 * 60 * 12  # 12 hours
PBKDF2_ITERATIONS = 310_000
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def hash_secret(raw_value: str) -> str:
    """Returns deterministic SHA-256 hex digest for API keys and passcodes."""
    return hashlib.sha256(raw_value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    """Hashes a user password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        scheme, iter_str, salt_hex, hash_hex = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        computed = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations
        ).hex()
        return hmac.compare_digest(computed, hash_hex)
    except Exception:
        return False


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


def is_public_auth_required(db_path: str | None = None) -> bool:
    """
    Public multi-tenant SaaS login is enabled by default so every customer or
    organization must sign up / log in to their own isolated workspace.
    Set PUBLIC_AUTH_REQUIRED=0 only for private unauthenticated local demos.
    """
    raw = os.environ.get("PUBLIC_AUTH_REQUIRED", "1").strip().lower()
    if raw in ("0", "false", "no"):
        return is_admin_auth_required(db_path)
    return True


def _user_signing_key(db_path: str | None = None) -> bytes:
    env_secret = os.environ.get("MARGIN_RADAR_SESSION_SECRET", "").strip()
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()
    salt = _get_setting("session_salt", db_path)
    if not salt:
        salt = secrets.token_hex(24)
        _set_setting("session_salt", salt, db_path)
    return hashlib.sha256(f"mr-user-signing:{salt}".encode("utf-8")).digest()


def _admin_signing_key(db_path: str | None = None) -> bytes:
    admin_hash = get_admin_passcode_hash(db_path)
    salt = _get_setting("session_salt", db_path)
    if not salt:
        salt = secrets.token_hex(24)
        _set_setting("session_salt", salt, db_path)
    return hashlib.sha256(f"{admin_hash}:{salt}".encode("utf-8")).digest()


def issue_admin_session_token(db_path: str | None = None) -> tuple[str, int]:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    nonce = secrets.token_hex(8)
    payload_b64 = base64.urlsafe_b64encode(f"{exp}:{nonce}".encode("utf-8")).decode("ascii")
    sig = hmac.new(
        _admin_signing_key(db_path),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"mrs1.{payload_b64}.{sig}", exp


def issue_user_session_token(
    user_id: str,
    org_id: str,
    email: str,
    full_name: str,
    role: str = "owner",
    db_path: str | None = None,
) -> tuple[str, int]:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    payload = {
        "uid": user_id,
        "oid": org_id,
        "email": email,
        "name": full_name,
        "role": role,
        "exp": exp,
    }
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    sig = hmac.new(
        _user_signing_key(db_path),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"mrs2.{payload_b64}.{sig}", exp


def decode_session_token(token: str, db_path: str | None = None) -> Optional[dict[str, Any]]:
    if not token:
        return None

    # 1. Multi-tenant customer/org JWT-like HMAC token (`mrs2`)
    if token.startswith("mrs2."):
        parts = token.split(".")
        if len(parts) != 3:
            return None
        _, payload_b64, sig = parts
        expected_sig = hmac.new(
            _user_signing_key(db_path),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        try:
            data = json.loads(
                base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8")
            )
            if int(data.get("exp", 0)) <= int(time.time()):
                return None
            return {
                "user_id": str(data["uid"]),
                "org_id": str(data["oid"]),
                "email": str(data["email"]),
                "full_name": str(data["name"]),
                "role": str(data.get("role", "owner")),
            }
        except Exception:
            return None

    # 2. Legacy single-workspace admin token (`mrs1`) or direct MARGIN_RADAR_ADMIN_TOKEN
    admin_hash = get_admin_passcode_hash(db_path)
    if admin_hash and hmac.compare_digest(hash_secret(token), admin_hash):
        return {
            "user_id": "admin",
            "org_id": DEFAULT_ORG_ID,
            "email": "admin@workspace.local",
            "full_name": "Workspace Admin",
            "role": "owner",
        }

    if token.startswith("mrs1."):
        if not admin_hash:
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        _, payload_b64, sig = parts
        expected_sig = hmac.new(
            _admin_signing_key(db_path),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        try:
            decoded = base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8")
            exp_str, _ = decoded.split(":", 1)
            if int(exp_str) > int(time.time()):
                return {
                    "user_id": "admin",
                    "org_id": DEFAULT_ORG_ID,
                    "email": "admin@workspace.local",
                    "full_name": "Workspace Admin",
                    "role": "owner",
                }
        except Exception:
            return None

    return None


def verify_admin_session_token(token: str, db_path: str | None = None) -> bool:
    if not token:
        return not is_public_auth_required(db_path)
    return decode_session_token(token, db_path) is not None


def extract_bearer_or_header(request: Request, header_name: str = "x-admin-token") -> str:
    explicit = request.headers.get(header_name, "").strip()
    if explicit:
        return explicit
    auth_header = request.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def verify_admin_request(request: Request) -> Iterator[None]:
    """
    FastAPI dependency enforcing authenticated user/admin access and binding
    the request's isolated org_id into ContextVar storage.
    """
    token = extract_bearer_or_header(request, "x-admin-token")
    session = decode_session_token(token) if token else None
    if session is None:
        if is_public_auth_required():
            raise HTTPException(
                status_code=401,
                detail="Authentication required. Sign in or create an organization account.",
            )
        ctx_tok = set_current_org_id(DEFAULT_ORG_ID)
    else:
        ctx_tok = set_current_org_id(session["org_id"])
    try:
        yield
    finally:
        reset_current_org_id(ctx_tok)


def verify_ingest_api_key(request: Request) -> Iterator[None]:
    """
    FastAPI dependency enforcing SHA-256 hashed per-org ingestion API key and
    routing ingested telemetry strictly into the owning organization's org_id.
    """
    init_db()
    provided = extract_bearer_or_header(request, "x-api-key")
    session = decode_session_token(extract_bearer_or_header(request, "x-admin-token"))

    target_org_id = session["org_id"] if session else DEFAULT_ORG_ID
    matched_org: Optional[str] = None

    if provided:
        provided_hash = hash_secret(provided)
        env_key = os.environ.get("MARGIN_RADAR_API_KEY", "").strip()
        if env_key and hmac.compare_digest(provided_hash, hash_secret(env_key)):
            matched_org = DEFAULT_ORG_ID
        else:
            with get_connection() as conn:
                org_row = conn.execute(
                    "SELECT org_id, ingest_api_key_hash FROM organizations WHERE ingest_api_key_hash != ''"
                ).fetchall()
                for row in org_row:
                    if hmac.compare_digest(provided_hash, str(row["ingest_api_key_hash"])):
                        matched_org = str(row["org_id"])
                        break
                if matched_org is None:
                    legacy_hash = _get_setting("ingest_api_key_hash")
                    if legacy_hash and hmac.compare_digest(provided_hash, legacy_hash):
                        matched_org = DEFAULT_ORG_ID
        if matched_org is None:
            raise HTTPException(status_code=401, detail="Invalid ingestion API key.")
        target_org_id = matched_org
    else:
        # Check if the resolved target org (or global env) enforces an API key
        env_key = os.environ.get("MARGIN_RADAR_API_KEY", "").strip()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT enforce_ingest_key, ingest_api_key_hash FROM organizations WHERE org_id = ?",
                (target_org_id,),
            ).fetchone()
        org_enforced = bool(row and int(row["enforce_ingest_key"]) == 1 and str(row["ingest_api_key_hash"]))
        legacy_enforced = _get_setting("enforce_ingest_key") == "1" and bool(_get_setting("ingest_api_key_hash"))
        if env_key or org_enforced or (target_org_id == DEFAULT_ORG_ID and legacy_enforced):
            raise HTTPException(
                status_code=401,
                detail="Missing ingestion API key (pass X-API-Key or Authorization: Bearer <key>).",
            )

    ctx_tok = set_current_org_id(target_org_id)
    try:
        yield
    finally:
        reset_current_org_id(ctx_tok)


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
