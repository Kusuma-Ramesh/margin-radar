from __future__ import annotations

import asyncio
import hmac
import json
import os
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from .connectors.endpoint_monitor import (
    list_endpoints,
    probe_all_monitored_endpoints,
    probe_single_endpoint,
    register_endpoint,
    remove_endpoint,
)
from .connectors.github_connector import (
    connect_github_poller,
    disconnect_github_poller,
    get_github_status,
    process_github_push_webhook,
    sync_github_repo_commits,
    verify_github_signature,
)
from .connectors.postgres_collector import (
    connect_postgres,
    disconnect_postgres,
    get_postgres_status,
)
from .connectors.telemetry_sdk import process_batch_ingest
from .database import clear_all_data, get_connection, get_default_data_mode, init_db, is_vercel_runtime
from .detector import (
    analyze_sql_and_diff,
    build_dashboard_payload,
    get_data_mode,
    load_org_config,
    load_stream_events,
    run_benchmark_suite,
    set_data_mode,
)
from .github_scanner import normalize_github_repo, scan_public_github_repo
from .schemas import (
    ActionUpdateRequest,
    ActionUpdateResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    AuthLoginRequest,
    AuthLoginResponse,
    AuthStatusResponse,
    BatchIngestRequest,
    BatchIngestResponse,
    BenchmarkResponse,
    CsvIngestRequest,
    CsvIngestResponse,
    DashboardResponse,
    DataModeRequest,
    DataModeResponse,
    EndpointProbeBatchResponse,
    GitHubConnectRequest,
    GitHubScanRequest,
    GitHubScanResponse,
    GitHubStatusResponse,
    GitHubSyncRequest,
    GitHubSyncResponse,
    GitHubWebhookResponse,
    IngestPayload,
    IngestResponse,
    LiveProbeResponse,
    MonitoredEndpointCreate,
    MonitoredEndpointInfo,
    OrgConfigResponse,
    OrgConfigRevealResponse,
    OrgConfigUpdateRequest,
    PostgresConnectRequest,
    PostgresStatusResponse,
    SimulateRequest,
    SimulateResponse,
    StreamEvent,
    StreamStatus,
    StreamToggleRequest,
    StreamToggleResponse,
)
from .simulator import (
    emit_live_tick,
    ingest_csv_telemetry,
    ingest_external_telemetry,
    inject_live_scenario,
    is_db_seeded,
    seed_telemetry,
)
from .synthesizer import clear_synthesis_cache, synthesize_remediation
from .security import (
    AUTH_RATE_LIMITER,
    INGEST_RATE_LIMITER,
    extract_bearer_or_header,
    get_admin_passcode_hash,
    hash_secret,
    is_admin_auth_required,
    issue_admin_session_token,
    mask_api_key,
    verify_admin_request,
    verify_admin_session_token,
    verify_ingest_api_key,
)

STREAM_INTERVAL_SECONDS = 3
_STREAM_STATE = {
    "active": True,
    "tick_count": 0,
    "last_tick_at": None,
}
_STREAM_TASK: Optional[asyncio.Task] = None
_STARTUP_GH_TASK: Optional[asyncio.Task] = None
_VERCEL_COLD_GH_SYNCED = False

_SELF_TELEMETRY_SKIP_PATHS = {
    "/api/health",
    "/api/overview",
    "/api/dashboard",
    "/api/stream/events",
    "/api/connectors/github/status",
    "/api/connectors/postgres/status",
    "/docs",
    "/openapi.json",
}


def _current_stream_status() -> StreamStatus:
    return StreamStatus(
        active=bool(_STREAM_STATE["active"]),
        interval_seconds=STREAM_INTERVAL_SECONDS,
        tick_count=int(_STREAM_STATE["tick_count"]),
        last_tick_at=_STREAM_STATE["last_tick_at"],
    )


async def _stream_worker_loop() -> None:
    tick_counter = 0
    while True:
        await asyncio.sleep(STREAM_INTERVAL_SECONDS)
        tick_counter += 1
        # Probe real monitored endpoints every 30s (every 10th 3s cycle) in persistent deployments
        if tick_counter % 10 == 0:
            try:
                await probe_all_monitored_endpoints()
            except Exception:
                pass
        if not _STREAM_STATE["active"]:
            continue
        try:
            if get_data_mode() == "LIVE_REAL_SOURCES":
                continue
            tick_idx = int(_STREAM_STATE["tick_count"])
            meta = await asyncio.to_thread(emit_live_tick, None, tick_idx)
            _STREAM_STATE["tick_count"] = tick_idx + 1
            _STREAM_STATE["last_tick_at"] = meta["timestamp"]
            clear_synthesis_cache()
        except Exception:
            pass


def _rate_limit_ingest(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    INGEST_RATE_LIMITER.check(f"ingest:{client_ip}")


async def _startup_connect_github(repo: str) -> None:
    try:
        await connect_github_poller(
            repo_input=repo,
            poll_interval_sec=30,
            target_service="aws-rds-prod",
        )
        clear_synthesis_cache()
    except Exception:
        # Resilient when offline or rate-limited at startup
        pass


def _ensure_runtime_ready() -> None:
    init_db()
    if not is_db_seeded():
        # Clean baseline with zero fake SANDBOX_SIM incidents on startup
        seed_telemetry(include_default_incidents=False)


async def _sync_default_github_once() -> None:
    global _VERCEL_COLD_GH_SYNCED
    if _VERCEL_COLD_GH_SYNCED:
        return
    _VERCEL_COLD_GH_SYNCED = True
    default_repo = os.environ.get("DEFAULT_GITHUB_REPO", "").strip()
    if not default_repo:
        return
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM deploy_commits WHERE data_source = 'REAL_GITHUB'"
            ).fetchone()
            if row and int(row["cnt"] or 0) > 0:
                return
        await asyncio.wait_for(
            sync_github_repo_commits(
                default_repo,
                max_commits=5,
                target_service="aws-rds-prod",
            ),
            timeout=4.5,
        )
        clear_synthesis_cache()
    except Exception:
        # Resilient when offline or GitHub API throttled on cold start
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _STREAM_TASK, _STARTUP_GH_TASK
    _ensure_runtime_ready()

    default_repo = os.environ.get("DEFAULT_GITHUB_REPO", "").strip()
    if is_vercel_runtime():
        # Serverless functions suspend background loops between HTTP calls;
        # seed initial real GitHub commits synchronously within a strict timeout.
        await _sync_default_github_once()
    else:
        _STREAM_TASK = asyncio.create_task(_stream_worker_loop())
        if default_repo:
            _STARTUP_GH_TASK = asyncio.create_task(_startup_connect_github(default_repo))

    try:
        yield
    finally:
        await disconnect_postgres()
        await disconnect_github_poller()
        for t in (_STARTUP_GH_TASK, _STREAM_TASK):
            if t is not None:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass


app = FastAPI(
    title="MarginRadar API",
    description="Unified Cloud FinOps (CloudLeak) & Customer Retention Telemetry (ChurnRadar) Command Center",
    version="3.1.0",
    lifespan=lifespan,
)

def _resolve_allowed_origins() -> tuple[list[str], bool]:
    raw = os.environ.get("ALLOWED_ORIGINS", "").strip()
    if raw == "*":
        return ["*"], False
    origins = [
        o.strip().rstrip("/")
        for o in raw.split(",")
        if o.strip()
    ]
    for env_host in (
        os.environ.get("VERCEL_URL", "").strip(),
        os.environ.get("VERCEL_BRANCH_URL", "").strip(),
        os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip(),
    ):
        if env_host:
            origins.append(env_host if env_host.startswith("http") else f"https://{env_host}")
    origins.extend(["http://localhost:3000", "http://127.0.0.1:3000"])
    # Deduplicate preserving order
    deduped = list(dict.fromkeys(origins))
    return deduped, True


_CORS_ORIGINS, _CORS_CREDENTIALS = _resolve_allowed_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=_CORS_CREDENTIALS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key", "X-Admin-Token"],
)


def _record_self_telemetry_event(path: str, method: str, status_code: int, latency_ms: float) -> None:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO stream_events (
                    event_id, timestamp, source, data_source, service,
                    tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                    status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, 'webhook_ingest', 'REAL_API_STREAM', 'aws-eks-workers', NULL, NULL, 58.0, ?, ?, ?, 0.25, NULL)
                """,
                (
                    f"evt_self_{uuid.uuid4().hex[:8]}",
                    now_iso,
                    round(latency_ms, 2),
                    int(status_code),
                    f"{method} {path}",
                ),
            )
            conn.execute(
                """
                UPDATE connector_status
                SET connected = 1,
                    last_event_at = ?,
                    events_count = events_count + 1,
                    details = 'Self-instrumented FastAPI production traffic'
                WHERE connector_id = 'api_stream'
                """,
                (now_iso,),
            )
    except Exception:
        pass


@app.middleware("http")
async def self_telemetry_middleware(request: Request, call_next):
    path = request.url.path
    t0 = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response
    finally:
        if path not in _SELF_TELEMETRY_SKIP_PATHS and not path.startswith("/_next") and not path.startswith("/api/auth"):
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            await asyncio.to_thread(
                _record_self_telemetry_event,
                path,
                request.method,
                status_code,
                elapsed_ms,
            )


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "margin-radar-backend"}


@app.get("/api/auth/status", response_model=AuthStatusResponse)
def auth_status_endpoint(request: Request) -> AuthStatusResponse:
    _ensure_runtime_ready()
    required = is_admin_auth_required()
    if not required:
        return AuthStatusResponse(auth_required=False, authenticated=True)
    token = extract_bearer_or_header(request, "x-admin-token")
    return AuthStatusResponse(
        auth_required=True,
        authenticated=verify_admin_session_token(token),
    )


@app.post("/api/auth/login", response_model=AuthLoginResponse)
def auth_login_endpoint(request: Request, req: AuthLoginRequest) -> AuthLoginResponse:
    _ensure_runtime_ready()
    client_ip = request.client.host if request.client else "unknown"
    AUTH_RATE_LIMITER.check(f"auth:{client_ip}")
    expected_hash = get_admin_passcode_hash()
    if not expected_hash:
        token, exp = issue_admin_session_token()
        return AuthLoginResponse(authenticated=True, token=token, expires_at=exp)
    provided_hash = hash_secret(req.passcode.strip())
    if not hmac.compare_digest(provided_hash, expected_hash):
        raise HTTPException(status_code=401, detail="Invalid workspace admin passcode.")
    token, exp = issue_admin_session_token()
    return AuthLoginResponse(authenticated=True, token=token, expires_at=exp)


@app.get("/api/overview", response_model=DashboardResponse, dependencies=[Depends(verify_admin_request)])
def get_overview() -> DashboardResponse:
    _ensure_runtime_ready()
    return build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )


@app.get("/api/dashboard", response_model=DashboardResponse, dependencies=[Depends(verify_admin_request)])
def get_dashboard() -> DashboardResponse:
    return get_overview()


@app.post("/api/mode", response_model=DataModeResponse, dependencies=[Depends(verify_admin_request)])
@app.post("/api/data-mode", response_model=DataModeResponse, dependencies=[Depends(verify_admin_request)])
def switch_data_mode(req: DataModeRequest) -> DataModeResponse:
    mode = set_data_mode(req.data_mode)
    return DataModeResponse(
        data_mode=mode,
        message=f"Switched data mode to {mode}",
    )


@app.post("/api/stream/toggle", response_model=StreamToggleResponse, dependencies=[Depends(verify_admin_request)])
def toggle_stream(req: Optional[StreamToggleRequest] = Body(default=None)) -> StreamToggleResponse:
    if req is not None and req.enabled is not None:
        _STREAM_STATE["active"] = bool(req.enabled)
    else:
        _STREAM_STATE["active"] = not bool(_STREAM_STATE["active"])
    active = bool(_STREAM_STATE["active"])
    return StreamToggleResponse(
        stream_active=active,
        interval_seconds=STREAM_INTERVAL_SECONDS,
        tick_count=int(_STREAM_STATE["tick_count"]),
        message=f"Live telemetry stream {'ACTIVE (3s ticks)' if active else 'PAUSED'}",
    )


@app.get("/api/stream/events", response_model=list[StreamEvent], dependencies=[Depends(verify_admin_request)])
def get_stream_events(limit: int = 50) -> list[StreamEvent]:
    if not is_db_seeded():
        seed_telemetry(include_default_incidents=False)
    events = load_stream_events(limit=min(200, max(1, limit)))
    if get_data_mode() == "LIVE_REAL_SOURCES":
        return [ev for ev in events if ev.data_source != "SANDBOX_SIM"]
    return events


@app.post("/api/v1/analyze", response_model=AnalyzeResponse, dependencies=[Depends(verify_admin_request)])
def analyze_payload(req: AnalyzeRequest) -> AnalyzeResponse:
    return analyze_sql_and_diff(sql_query=req.sql_query, code_diff=req.code_diff)


@app.post("/api/v1/ingest", response_model=IngestResponse, dependencies=[Depends(_rate_limit_ingest), Depends(verify_ingest_api_key)])
def ingest_telemetry(payload: IngestPayload) -> IngestResponse:
    analysis = analyze_sql_and_diff(sql_query=payload.sql_query, code_diff=payload.code_diff)
    event_id, wall_ts, _ = ingest_external_telemetry(payload)
    clear_synthesis_cache()

    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )

    z_cloud = 0.0
    z_tenant = 0.0
    triggered = []
    for inc in dashboard.incidents:
        matches_svc = inc.service_name == payload.service or any(
            cs.service_name == payload.service for cs in inc.cloud_signals
        )
        matches_ten = bool(
            payload.tenant_id
            and any(ts.tenant_id == payload.tenant_id for ts in inc.tenant_signals)
        )
        if matches_svc or matches_ten:
            triggered.append(inc)
        for cs in inc.cloud_signals:
            if cs.service_name == payload.service:
                z_cloud = max(z_cloud, cs.z_score)
        for ts in inc.tenant_signals:
            if not payload.tenant_id or ts.tenant_id == payload.tenant_id:
                z_tenant = max(z_tenant, ts.z_score)

    top_z = round(max(z_cloud, z_tenant), 2)
    top_inc_id = triggered[0].id if triggered else None
    with get_connection() as conn:
        conn.execute(
            "UPDATE stream_events SET z_score = ?, triggered_incident_id = ? WHERE event_id = ?",
            (top_z, top_inc_id, event_id),
        )

    events = load_stream_events(limit=40)
    if get_data_mode() == "LIVE_REAL_SOURCES":
        events = [ev for ev in events if ev.data_source != "SANDBOX_SIM"]
    dashboard.recent_stream_events = events

    return IngestResponse(
        status="ingested",
        event_id=event_id,
        timestamp=wall_ts,
        static_findings=analysis.static_findings,
        risk_score=analysis.risk_score,
        z_score_cloud=round(z_cloud, 2),
        z_score_tenant=round(z_tenant, 2),
        triggered_incidents=triggered,
        detector_latency_ms=dashboard.stream_status.detector_latency_ms,
        dashboard=dashboard,
    )


@app.post("/api/v1/ingest/batch", response_model=BatchIngestResponse, dependencies=[Depends(_rate_limit_ingest), Depends(verify_ingest_api_key)])
def ingest_batch_telemetry(req: BatchIngestRequest) -> BatchIngestResponse:
    api_cnt, infra_cnt, source_badge, findings = process_batch_ingest(req)
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    triggered = [
        inc
        for inc in dashboard.incidents
        if inc.data_source in ("REAL_API_STREAM", "REAL_POSTGRES") and inc.status != "resolved"
    ]
    return BatchIngestResponse(
        status="ingested",
        api_logs_processed=api_cnt,
        infra_metrics_processed=infra_cnt,
        data_source=source_badge,
        static_findings=findings,
        triggered_incidents=triggered,
        detector_latency_ms=dashboard.stream_status.detector_latency_ms,
        dashboard=dashboard,
    )


def _execute_real_db_probe() -> tuple[float, int, float]:
    """Runs real SQL queries against SQLite and returns (db_query_ms, row_count, avg_hourly_cost)."""
    if not is_db_seeded():
        seed_telemetry(include_default_incidents=False)
    t0 = time.perf_counter()
    with get_connection() as conn:
        cloud_agg = conn.execute(
            "SELECT COUNT(*) AS cnt, AVG(cost_usd) AS avg_cost FROM cloud_telemetry"
        ).fetchone()
        ten_agg = conn.execute(
            "SELECT COUNT(*) AS cnt, AVG(p95_latency_ms) AS avg_lat FROM tenant_telemetry"
        ).fetchone()
        total_rows = int(cloud_agg["cnt"] or 0) + int(ten_agg["cnt"] or 0)
        avg_cost = float(cloud_agg["avg_cost"] or 45.0)
    db_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return db_ms, total_rows, round(avg_cost, 2)


@app.post("/api/connectors/live-probe", response_model=LiveProbeResponse, dependencies=[Depends(verify_admin_request)])
async def run_live_probe() -> LiveProbeResponse:
    """
    Executes real SQL queries against the live database, probes all monitored org
    endpoints, and checks GitHub API latency (plus connected repo commits if set),
    recording genuine measured latencies into REAL_API_STREAM / REAL_GITHUB telemetry.
    """
    db_ms, rows_scanned, avg_cost = await asyncio.to_thread(_execute_real_db_probe)
    monitored_res = await probe_all_monitored_endpoints()
    gh_status_state = get_github_status()
    raw_repo = (gh_status_state.repo or os.environ.get("DEFAULT_GITHUB_REPO", "")).strip()
    repo = ""
    if raw_repo:
        try:
            repo = normalize_github_repo(raw_repo)
        except ValueError:
            repo = ""

    gh_t0 = time.perf_counter()
    gh_status = 0
    gh_commits_synced = 0
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MarginRadar-LiveProbe/3.2",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    gh_url = f"https://api.github.com/repos/{repo}" if repo else "https://api.github.com/rate_limit"
    try:
        async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
            resp = await client.get(gh_url)
            gh_status = resp.status_code
        if gh_status == 200 and repo:
            scan_res = await sync_github_repo_commits(repo, max_commits=5, target_service="aws-rds-prod")
            gh_commits_synced = scan_res.scanned_commits_count
    except Exception:
        gh_status = 503

    gh_ms = round((time.perf_counter() - gh_t0) * 1000.0, 2)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _persist_probe() -> int:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO stream_events (
                    event_id, timestamp, source, data_source, service,
                    tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                    status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, 'batch_sdk', 'REAL_API_STREAM', 'margin-radar-db', NULL, NULL, 0.0, ?, 200, ?, 0.25, NULL)
                """,
                (
                    f"evt_probe_db_{uuid.uuid4().hex[:6]}",
                    now_iso,
                    db_ms,
                    f"LIVE_PROBE SQL COUNT/AVG ({rows_scanned} rows in {db_ms}ms)",
                ),
            )
            conn.execute(
                """
                INSERT INTO stream_events (
                    event_id, timestamp, source, data_source, service,
                    tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                    status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, 'github_webhook', 'REAL_GITHUB', 'github-api', NULL, NULL, 0.0, ?, ?, ?, 0.25, NULL)
                """,
                (
                    f"evt_probe_gh_{uuid.uuid4().hex[:6]}",
                    now_iso,
                    gh_ms,
                    gh_status if gh_status > 0 else 503,
                    f"GET {gh_url} (commits_synced={gh_commits_synced})",
                ),
            )
            conn.execute(
                """
                UPDATE connector_status
                SET connected = 1, last_event_at = ?, events_count = events_count + 1,
                    details = ?
                WHERE connector_id = 'api_stream'
                """,
                (now_iso, f"Live DB probe ({db_ms}ms, {rows_scanned} rows)"),
            )
        return 2 + len(monitored_res)

    events_recorded = await asyncio.to_thread(_persist_probe)
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    return LiveProbeResponse(
        status="probed",
        db_query_ms=db_ms,
        github_api_ms=gh_ms,
        github_status_code=gh_status,
        repo=repo or "github-api",
        events_recorded=events_recorded,
        message=f"Live probe complete: DB {db_ms}ms, GitHub API {gh_status} ({gh_ms}ms), {len(monitored_res)} endpoint(s) checked",
        dashboard=dashboard,
    )


# --- Organization Configuration, API Key Security & Workspace Controls ---


@app.get("/api/org", response_model=OrgConfigResponse, dependencies=[Depends(verify_admin_request)])
def get_org_config_endpoint() -> OrgConfigResponse:
    _ensure_runtime_ready()
    return load_org_config()


@app.post("/api/org", response_model=OrgConfigRevealResponse, dependencies=[Depends(verify_admin_request)])
def update_org_config_endpoint(req: OrgConfigUpdateRequest) -> OrgConfigRevealResponse:
    _ensure_runtime_ready()
    plaintext_generated: Optional[str] = None
    issued_session_token: Optional[str] = None
    with get_connection() as conn:
        if req.org_name is not None:
            clean_name = req.org_name.strip()[:80] or "Your Organization"
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('org_name', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (clean_name,),
            )
        if req.environment is not None:
            clean_env = req.environment.strip()[:40] or "production"
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('environment', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (clean_env,),
            )
        if req.clear_api_key:
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_hash', '') ON CONFLICT(key) DO UPDATE SET value = ''"
            )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_preview', '') ON CONFLICT(key) DO UPDATE SET value = ''"
            )
            conn.execute("DELETE FROM app_settings WHERE key = 'ingest_api_key'")
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('enforce_ingest_key', '0') ON CONFLICT(key) DO UPDATE SET value = '0'"
            )
        elif req.generate_api_key:
            plaintext_generated = f"mr_live_{secrets.token_urlsafe(24)}"
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_hash', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (hash_secret(plaintext_generated),),
            )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_preview', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (mask_api_key(plaintext_generated),),
            )
            conn.execute("DELETE FROM app_settings WHERE key = 'ingest_api_key'")
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('enforce_ingest_key', '1') ON CONFLICT(key) DO UPDATE SET value = '1'"
            )
        elif req.ingest_api_key is not None:
            trimmed = req.ingest_api_key.strip()
            plaintext_generated = trimmed or None
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_hash', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (hash_secret(trimmed) if trimmed else "",),
            )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('ingest_api_key_preview', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (mask_api_key(trimmed) if trimmed else "",),
            )
            conn.execute("DELETE FROM app_settings WHERE key = 'ingest_api_key'")
        if req.enforce_ingest_key is not None and not req.clear_api_key:
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('enforce_ingest_key', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("1" if req.enforce_ingest_key else "0",),
            )
        if req.disable_admin_auth:
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('admin_passcode_hash', '') ON CONFLICT(key) DO UPDATE SET value = ''"
            )
        elif req.admin_passcode is not None:
            clean_pass = req.admin_passcode.strip()
            if len(clean_pass) < 8:
                raise HTTPException(
                    status_code=400,
                    detail="Admin passcode must be at least 8 characters.",
                )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('admin_passcode_hash', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (hash_secret(clean_pass),),
            )
    if req.admin_passcode is not None and not req.disable_admin_auth:
        issued_session_token, _ = issue_admin_session_token()
    cfg = load_org_config()
    return OrgConfigRevealResponse(
        **cfg.model_dump(),
        plaintext_api_key=plaintext_generated,
        admin_session_token=issued_session_token,
    )


def reset_org_workspace_sync() -> DashboardResponse:
    clear_synthesis_cache()
    clear_all_data(include_endpoints=True)
    set_data_mode("LIVE_REAL_SOURCES")
    return build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )


@app.post("/api/org/reset-workspace", response_model=DashboardResponse, dependencies=[Depends(verify_admin_request)])
async def reset_org_workspace() -> DashboardResponse:
    await disconnect_postgres()
    await disconnect_github_poller()
    return reset_org_workspace_sync()


# --- Live Endpoint / URL Latency & SLA Monitor ---


@app.get("/api/connectors/endpoints", response_model=list[MonitoredEndpointInfo], dependencies=[Depends(verify_admin_request)])
def list_monitored_endpoints_endpoint() -> list[MonitoredEndpointInfo]:
    _ensure_runtime_ready()
    return list_endpoints()


@app.post("/api/connectors/endpoints", response_model=EndpointProbeBatchResponse, dependencies=[Depends(verify_admin_request)])
async def add_monitored_endpoint(req: MonitoredEndpointCreate) -> EndpointProbeBatchResponse:
    _ensure_runtime_ready()
    try:
        ep = register_endpoint(
            name=req.name,
            url=req.url,
            service_name=req.service_name,
            tenant_id=req.tenant_id,
            tenant_name=req.tenant_name,
            arr_usd=req.arr_usd,
            sla_ms=req.sla_ms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    probed = await probe_single_endpoint(ep)
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    unhealthy = 1 if ((probed.last_status_code or 500) >= 400 or (probed.last_latency_ms or 0.0) > probed.sla_ms) else 0
    return EndpointProbeBatchResponse(
        status="probed",
        probed_count=1,
        unhealthy_count=unhealthy,
        endpoints=list_endpoints(),
        dashboard=dashboard,
    )


@app.post("/api/connectors/endpoints/probe-all", response_model=EndpointProbeBatchResponse, dependencies=[Depends(verify_admin_request)])
async def probe_all_endpoints_endpoint() -> EndpointProbeBatchResponse:
    _ensure_runtime_ready()
    probed_list = await probe_all_monitored_endpoints()
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    unhealthy = sum(
        1 for ep in probed_list
        if (ep.last_status_code or 500) >= 400 or (ep.last_latency_ms or 0.0) > ep.sla_ms
    )
    return EndpointProbeBatchResponse(
        status="probed",
        probed_count=len(probed_list),
        unhealthy_count=unhealthy,
        endpoints=list_endpoints(),
        dashboard=dashboard,
    )


@app.delete("/api/connectors/endpoints/{endpoint_id}", dependencies=[Depends(verify_admin_request)])
def delete_monitored_endpoint(endpoint_id: str) -> dict[str, str]:
    _ensure_runtime_ready()
    if not remove_endpoint(endpoint_id):
        raise HTTPException(status_code=404, detail=f"Endpoint {endpoint_id} not found")
    return {"status": "deleted", "endpoint_id": endpoint_id}


async def _run_poll_cycle() -> EndpointProbeBatchResponse:
    _ensure_runtime_ready()
    probed_list = await probe_all_monitored_endpoints()
    gh_state = get_github_status()
    if gh_state.connected and gh_state.repo:
        try:
            await sync_github_repo_commits(gh_state.repo, max_commits=5, target_service="aws-rds-prod")
        except Exception:
            pass
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    unhealthy = sum(
        1 for ep in probed_list
        if (ep.last_status_code or 500) >= 400 or (ep.last_latency_ms or 0.0) > ep.sla_ms
    )
    return EndpointProbeBatchResponse(
        status="polled",
        probed_count=len(probed_list),
        unhealthy_count=unhealthy,
        endpoints=list_endpoints(),
        dashboard=dashboard,
    )


@app.get("/api/cron/poll", response_model=EndpointProbeBatchResponse)
async def cron_poll_endpoint(request: Request) -> EndpointProbeBatchResponse:
    cron_secret = os.environ.get("CRON_SECRET", "").strip()
    if cron_secret:
        auth = request.headers.get("authorization", "").strip()
        if not hmac.compare_digest(auth, f"Bearer {cron_secret}"):
            raise HTTPException(status_code=401, detail="Invalid CRON_SECRET")
    elif is_admin_auth_required():
        verify_admin_request(request)
    return await _run_poll_cycle()


@app.post("/api/connectors/poll-now", response_model=EndpointProbeBatchResponse, dependencies=[Depends(verify_admin_request)])
async def poll_all_connectors_endpoint() -> EndpointProbeBatchResponse:
    return await _run_poll_cycle()


# --- PostgreSQL pg_stat_statements Live Collector ---


@app.post("/api/connectors/postgres/connect", response_model=PostgresStatusResponse, dependencies=[Depends(verify_admin_request)])
async def postgres_connect_endpoint(req: PostgresConnectRequest) -> PostgresStatusResponse:
    try:
        status = await connect_postgres(
            connection_url=req.connection_url,
            poll_interval_sec=req.poll_interval_sec,
            target_service=req.target_service,
        )
        clear_synthesis_cache()
        return status
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/connectors/postgres/disconnect", response_model=PostgresStatusResponse, dependencies=[Depends(verify_admin_request)])
async def postgres_disconnect_endpoint() -> PostgresStatusResponse:
    return await disconnect_postgres()


@app.get("/api/connectors/postgres/status", response_model=PostgresStatusResponse, dependencies=[Depends(verify_admin_request)])
def postgres_status_endpoint() -> PostgresStatusResponse:
    return get_postgres_status()


# --- GitHub Live Poller & Webhook ---


@app.post("/api/connectors/github/connect", response_model=GitHubSyncResponse, dependencies=[Depends(verify_admin_request)])
async def github_connect_poller_endpoint(req: GitHubConnectRequest) -> GitHubSyncResponse:
    try:
        _, scan_res = await connect_github_poller(
            repo_input=req.repo,
            github_token=req.github_token,
            poll_interval_sec=req.poll_interval_sec,
            target_service=req.target_service,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"GitHub poller failed to connect '{req.repo}': {exc}",
        ) from exc

    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    gh_incidents = [inc for inc in dashboard.incidents if inc.data_source == "REAL_GITHUB"]
    return GitHubSyncResponse(
        status="connected",
        repo=scan_res.repo,
        synced_commits_count=scan_res.scanned_commits_count,
        flagged_commits_count=scan_res.flagged_commits_count,
        commits=scan_res.commits,
        triggered_incidents=gh_incidents,
        scan_latency_ms=scan_res.scan_latency_ms,
        dashboard=dashboard,
    )


@app.post("/api/connectors/github/disconnect", response_model=GitHubStatusResponse, dependencies=[Depends(verify_admin_request)])
async def github_disconnect_poller_endpoint() -> GitHubStatusResponse:
    return await disconnect_github_poller()


@app.get("/api/connectors/github/status", response_model=GitHubStatusResponse, dependencies=[Depends(verify_admin_request)])
def github_status_endpoint() -> GitHubStatusResponse:
    return get_github_status()


@app.post("/api/webhooks/github", response_model=GitHubWebhookResponse)
async def github_push_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None),
    x_github_event: Optional[str] = Header(default="push"),
) -> GitHubWebhookResponse:
    raw_body = await request.body()
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET", "").strip()
    if secret and not verify_github_signature(raw_body, x_hub_signature_256, secret):
        raise HTTPException(status_code=401, detail="Invalid X-Hub-Signature-256 signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc

    if x_github_event == "ping":
        repo_name = str((payload.get("repository") or {}).get("full_name") or "ping")
        return GitHubWebhookResponse(
            status="pong",
            repo=repo_name,
            commits_processed=0,
            flagged_commits_count=0,
            triggered_incidents=[],
        )

    repo, commits = await process_github_push_webhook(payload)
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    gh_incidents = [inc for inc in dashboard.incidents if inc.data_source == "REAL_GITHUB"]
    return GitHubWebhookResponse(
        status="processed",
        repo=repo,
        commits_processed=len(commits),
        flagged_commits_count=sum(1 for c in commits if c.findings),
        triggered_incidents=gh_incidents,
    )


@app.post("/api/connectors/github/sync", response_model=GitHubSyncResponse, dependencies=[Depends(verify_admin_request)])
async def sync_github_connector(req: GitHubSyncRequest) -> GitHubSyncResponse:
    try:
        scan_res = await sync_github_repo_commits(
            req.repo,
            max_commits=req.max_commits,
            target_service=req.target_service,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"GitHub sync failed for '{req.repo}': {exc}",
        ) from exc

    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    gh_incidents = [inc for inc in dashboard.incidents if inc.data_source == "REAL_GITHUB"]
    return GitHubSyncResponse(
        status="synced",
        repo=scan_res.repo,
        synced_commits_count=scan_res.scanned_commits_count,
        flagged_commits_count=scan_res.flagged_commits_count,
        commits=scan_res.commits,
        triggered_incidents=gh_incidents,
        scan_latency_ms=scan_res.scan_latency_ms,
        dashboard=dashboard,
    )


@app.post("/api/simulate", response_model=SimulateResponse, dependencies=[Depends(verify_admin_request)])
def simulate_incident(req: SimulateRequest) -> SimulateResponse:
    set_data_mode("DEMO_SANDBOX")
    injected_at, message = inject_live_scenario(
        scenario=req.scenario,
        target_tenant_id=req.target_tenant_id,
        severity_multiplier=req.severity_multiplier,
    )
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    return SimulateResponse(
        status="injected",
        scenario=req.scenario,
        injected_at=injected_at,
        message=message,
        dashboard=dashboard,
    )


@app.post("/api/incidents/{incident_id}/action", response_model=ActionUpdateResponse, dependencies=[Depends(verify_admin_request)])
def update_incident_action(incident_id: str, req: ActionUpdateRequest) -> ActionUpdateResponse:
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    target = next((inc for inc in dashboard.incidents if inc.id == incident_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    remediated_usd = (
        target.total_exposure_usd
        if req.status == "resolved"
        else (target.total_exposure_usd * 0.75 if req.status == "mitigated" else 0.0)
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO incident_actions (incident_id, status, remediated_usd, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(incident_id) DO UPDATE SET
                status = excluded.status,
                remediated_usd = excluded.remediated_usd,
                updated_at = excluded.updated_at
            """,
            (incident_id, req.status, round(remediated_usd, 2), now_iso),
        )

    updated_dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    return ActionUpdateResponse(
        incident_id=incident_id,
        status=req.status,
        margin_protected_usd=updated_dashboard.kpis.margin_protected_usd,
        message=f"Incident {incident_id} marked as {req.status}",
    )


@app.post("/api/reset", response_model=DashboardResponse, dependencies=[Depends(verify_admin_request)])
def reset_environment() -> DashboardResponse:
    clear_synthesis_cache()
    seed_telemetry(include_default_incidents=False)
    set_data_mode(get_default_data_mode())
    return build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )


@app.post("/api/benchmark/run", response_model=BenchmarkResponse, dependencies=[Depends(verify_admin_request)])
@app.get("/api/benchmark", response_model=BenchmarkResponse, dependencies=[Depends(verify_admin_request)])
def benchmark_endpoint() -> BenchmarkResponse:
    return run_benchmark_suite()


@app.post("/api/v1/scan-github", response_model=GitHubScanResponse, dependencies=[Depends(verify_admin_request)])
async def scan_github_repository(req: GitHubScanRequest) -> GitHubScanResponse:
    try:
        return await scan_public_github_repo(req.repo, max_commits=req.max_commits)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Unable to fetch repository '{req.repo}' from GitHub API: {exc}",
        ) from exc


@app.post("/api/v1/ingest-csv", response_model=CsvIngestResponse, dependencies=[Depends(_rate_limit_ingest), Depends(verify_ingest_api_key)])
def ingest_csv_logs(req: CsvIngestRequest) -> CsvIngestResponse:
    if not req.csv_content.strip():
        raise HTTPException(status_code=400, detail="CSV content cannot be empty")
    rows_parsed, sql_snippets = ingest_csv_telemetry(
        csv_content=req.csv_content,
        filename=req.filename or "telemetry_upload.csv",
    )
    if rows_parsed == 0:
        raise HTTPException(
            status_code=400,
            detail="No valid CSV telemetry rows found. Expected header row (service,hourly_cost_usd,latency_ms,status_code,tenant_id,sql_query).",
        )
    combined_sql = "\n".join(sql_snippets)
    analysis = analyze_sql_and_diff(sql_query=combined_sql, code_diff=None)
    clear_synthesis_cache()
    dashboard = build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )
    triggered = [inc for inc in dashboard.incidents if inc.status != "resolved"]
    return CsvIngestResponse(
        status="ingested",
        filename=req.filename or "telemetry_upload.csv",
        rows_parsed=rows_parsed,
        static_findings=analysis.static_findings,
        triggered_incidents=triggered,
        dashboard=dashboard,
    )
