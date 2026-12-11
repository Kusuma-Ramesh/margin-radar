from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Body, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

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
from .database import get_connection, init_db
from .detector import (
    analyze_sql_and_diff,
    build_dashboard_payload,
    get_data_mode,
    load_stream_events,
    run_benchmark_suite,
    set_data_mode,
)
from .github_scanner import scan_public_github_repo
from .schemas import (
    ActionUpdateRequest,
    ActionUpdateResponse,
    AnalyzeRequest,
    AnalyzeResponse,
    BatchIngestRequest,
    BatchIngestResponse,
    BenchmarkResponse,
    CsvIngestRequest,
    CsvIngestResponse,
    DashboardResponse,
    DataModeRequest,
    DataModeResponse,
    GitHubConnectRequest,
    GitHubScanRequest,
    GitHubScanResponse,
    GitHubStatusResponse,
    GitHubSyncRequest,
    GitHubSyncResponse,
    GitHubWebhookResponse,
    IngestPayload,
    IngestResponse,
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

STREAM_INTERVAL_SECONDS = 3
_STREAM_STATE = {
    "active": True,
    "tick_count": 0,
    "last_tick_at": None,
}
_STREAM_TASK: Optional[asyncio.Task] = None


def _current_stream_status() -> StreamStatus:
    return StreamStatus(
        active=bool(_STREAM_STATE["active"]),
        interval_seconds=STREAM_INTERVAL_SECONDS,
        tick_count=int(_STREAM_STATE["tick_count"]),
        last_tick_at=_STREAM_STATE["last_tick_at"],
    )


async def _stream_worker_loop() -> None:
    while True:
        await asyncio.sleep(STREAM_INTERVAL_SECONDS)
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _STREAM_TASK
    init_db()
    if not is_db_seeded():
        seed_telemetry()
    _STREAM_TASK = asyncio.create_task(_stream_worker_loop())
    try:
        yield
    finally:
        await disconnect_postgres()
        await disconnect_github_poller()
        if _STREAM_TASK is not None:
            _STREAM_TASK.cancel()
            try:
                await _STREAM_TASK
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="MarginRadar API",
    description="Unified Cloud FinOps (CloudLeak) & Customer Retention Telemetry (ChurnRadar) Command Center",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "margin-radar-backend"}


@app.get("/api/overview", response_model=DashboardResponse)
def get_overview() -> DashboardResponse:
    if not is_db_seeded():
        seed_telemetry()
    return build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )


@app.get("/api/dashboard", response_model=DashboardResponse)
def get_dashboard() -> DashboardResponse:
    return get_overview()


@app.post("/api/mode", response_model=DataModeResponse)
@app.post("/api/data-mode", response_model=DataModeResponse)
def switch_data_mode(req: DataModeRequest) -> DataModeResponse:
    mode = set_data_mode(req.data_mode)
    return DataModeResponse(
        data_mode=mode,
        message=f"Switched data mode to {mode}",
    )


@app.post("/api/stream/toggle", response_model=StreamToggleResponse)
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


@app.get("/api/stream/events", response_model=list[StreamEvent])
def get_stream_events(limit: int = 50) -> list[StreamEvent]:
    if not is_db_seeded():
        seed_telemetry()
    events = load_stream_events(limit=min(200, max(1, limit)))
    if get_data_mode() == "LIVE_REAL_SOURCES":
        return [ev for ev in events if ev.data_source != "SANDBOX_SIM"]
    return events


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
def analyze_payload(req: AnalyzeRequest) -> AnalyzeResponse:
    return analyze_sql_and_diff(sql_query=req.sql_query, code_diff=req.code_diff)


@app.post("/api/v1/ingest", response_model=IngestResponse)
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

    dashboard.recent_stream_events = load_stream_events(limit=40)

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


@app.post("/api/v1/ingest/batch", response_model=BatchIngestResponse)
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


# --- PostgreSQL pg_stat_statements Live Collector ---


@app.post("/api/connectors/postgres/connect", response_model=PostgresStatusResponse)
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


@app.post("/api/connectors/postgres/disconnect", response_model=PostgresStatusResponse)
async def postgres_disconnect_endpoint() -> PostgresStatusResponse:
    return await disconnect_postgres()


@app.get("/api/connectors/postgres/status", response_model=PostgresStatusResponse)
def postgres_status_endpoint() -> PostgresStatusResponse:
    return get_postgres_status()


# --- GitHub Live Poller & Webhook ---


@app.post("/api/connectors/github/connect", response_model=GitHubSyncResponse)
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


@app.post("/api/connectors/github/disconnect", response_model=GitHubStatusResponse)
async def github_disconnect_poller_endpoint() -> GitHubStatusResponse:
    return await disconnect_github_poller()


@app.get("/api/connectors/github/status", response_model=GitHubStatusResponse)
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


@app.post("/api/connectors/github/sync", response_model=GitHubSyncResponse)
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


@app.post("/api/simulate", response_model=SimulateResponse)
def simulate_incident(req: SimulateRequest) -> SimulateResponse:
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


@app.post("/api/incidents/{incident_id}/action", response_model=ActionUpdateResponse)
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


@app.post("/api/reset", response_model=DashboardResponse)
def reset_environment() -> DashboardResponse:
    clear_synthesis_cache()
    seed_telemetry()
    return build_dashboard_payload(
        synthesizer_fn=synthesize_remediation,
        stream_status=_current_stream_status(),
    )


@app.post("/api/benchmark/run", response_model=BenchmarkResponse)
@app.get("/api/benchmark", response_model=BenchmarkResponse)
def benchmark_endpoint() -> BenchmarkResponse:
    return run_benchmark_suite()


@app.post("/api/v1/scan-github", response_model=GitHubScanResponse)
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


@app.post("/api/v1/ingest-csv", response_model=CsvIngestResponse)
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
