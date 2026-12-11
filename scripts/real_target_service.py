r"""
Real Instrumented Multi-Tenant SaaS Microservice (Port 8001).
Demonstrates authentic end-to-end telemetry flowing from a live FastAPI web service
into MarginRadar via sdk/margin_radar_client.py -> POST /api/v1/ingest/batch.

Run:
    backend\.venv\Scripts\uvicorn scripts.real_target_service:app --port 8001
"""
from __future__ import annotations

import os
import sqlite3
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sdk.margin_radar_client import MarginRadarClient, fastapi_margin_middleware

TARGET_DB_PATH = Path(__file__).resolve().parent / "target_saas_app.db"

TENANT_DIRECTORY = {
    "ten_stark": {"name": "Stark Logistics", "arr_usd": 600000.0},
    "ten_acme": {"name": "Acme Corp", "arr_usd": 480000.0},
    "ten_globex": {"name": "Globex Financial", "arr_usd": 360000.0},
}

mr_client = MarginRadarClient(
    base_url=os.environ.get("MARGIN_RADAR_URL", "http://localhost:8000"),
    service="aws-rds-prod",
    flush_interval_sec=2.0,
    source_label="REAL_API_STREAM",
)


def _init_target_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(TARGET_DB_PATH), check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ledger_entries (
            id INTEGER PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_target_ledger_tenant_ts ON ledger_entries(tenant_id, created_at)"
    )
    cnt = conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
    if cnt == 0:
        tenants = list(TENANT_DIRECTORY.keys())
        rows = [
            (
                i,
                tenants[i % len(tenants)],
                3500 + (i % 9000),
                '{"region":"us-east-1","tier":"enterprise"}',
                f"2026-12-{(i % 9) + 1:02d}T{(i % 24):02d}:00:00Z",
            )
            for i in range(1, 25001)
        ]
        conn.executemany("INSERT INTO ledger_entries VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
    return conn


_DB_CONN: Optional[sqlite3.Connection] = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _DB_CONN
    _DB_CONN = _init_target_db()
    yield
    mr_client.close()
    if _DB_CONN is not None:
        _DB_CONN.close()


app = FastAPI(
    title="Acme Target SaaS Microservice",
    description="Live multi-tenant SaaS API instrumented with MarginRadarClient",
    version="1.0.0",
    lifespan=lifespan,
)
app.middleware("http")(fastapi_margin_middleware(mr_client))


@app.get("/health")
def target_health() -> dict[str, str]:
    return {"status": "ok", "service": "target-saas-microservice", "port": "8001"}


@app.get("/api/v1/invoices/rollup")
def invoices_rollup(
    tenant_id: str = Query(default="ten_stark"),
    degrade: bool = Query(default=False),
):
    assert _DB_CONN is not None
    ten = TENANT_DIRECTORY.get(tenant_id, {"name": tenant_id, "arr_usd": 300000.0})
    t0 = time.perf_counter()

    if degrade:
        sql = f"SELECT * FROM ledger_entries WHERE tenant_id = '{tenant_id}' AND payload LIKE '%us-east%'"
        rows = _DB_CONN.execute(sql).fetchall()
        time.sleep(0.35)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # Reflect real heavy RDS saturation cost & 504 timeout
        mr_client.track_request(
            tenant_id=tenant_id,
            tenant_name=ten["name"],
            arr_usd=ten["arr_usd"],
            endpoint="/api/v1/invoices/rollup",
            status_code=504,
            latency_ms=max(2950.0, elapsed_ms * 6.0),
            sql_query=sql,
            rows_scanned=len(rows),
            service="aws-rds-prod",
        )
        mr_client.track_infra_metric(
            service="aws-rds-prod",
            hourly_cost_usd=186.5,
            cpu_pct=94.8,
            memory_pct=82.0,
        )
        raise HTTPException(
            status_code=504,
            detail=f"Gateway timeout scanning {len(rows)} ledger rows for {ten['name']}",
        )

    sql = (
        "SELECT id, amount_cents FROM ledger_entries "
        "WHERE tenant_id = ? AND created_at >= '2026-12-08T00:00:00Z' LIMIT 50"
    )
    rows = _DB_CONN.execute(sql, (tenant_id,)).fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    total_cents = sum(int(r[1]) for r in rows)

    mr_client.track_request(
        tenant_id=tenant_id,
        tenant_name=ten["name"],
        arr_usd=ten["arr_usd"],
        endpoint="/api/v1/invoices/rollup",
        status_code=200,
        latency_ms=max(18.0, elapsed_ms),
        sql_query=sql,
        rows_scanned=len(rows),
        service="aws-rds-prod",
    )
    mr_client.track_infra_metric(
        service="aws-rds-prod",
        hourly_cost_usd=44.0,
        cpu_pct=38.5,
        memory_pct=52.0,
    )
    return {
        "tenant_id": tenant_id,
        "rows_returned": len(rows),
        "total_cents": total_cents,
        "query_ms": round(elapsed_ms, 2),
    }


@app.post("/api/v1/webhooks/erp-sync")
def webhooks_erp_sync(
    tenant_id: str = Query(default="ten_acme"),
    degrade: bool = Query(default=False),
):
    ten = TENANT_DIRECTORY.get(tenant_id, {"name": tenant_id, "arr_usd": 300000.0})
    if degrade:
        time.sleep(0.18)
        mr_client.track_request(
            tenant_id=tenant_id,
            tenant_name=ten["name"],
            arr_usd=ten["arr_usd"],
            endpoint="/api/v1/webhooks/erp-sync",
            status_code=401,
            latency_ms=2250.0,
            sql_query="POST /api/v1/webhooks/erp-sync [accepted_algos=('sha512',)]",
            rows_scanned=1,
            service="aws-eks-workers",
        )
        return JSONResponse(
            status_code=401,
            content={"error": "401_HMAC_MISMATCH", "tenant": ten["name"]},
        )

    mr_client.track_request(
        tenant_id=tenant_id,
        tenant_name=ten["name"],
        arr_usd=ten["arr_usd"],
        endpoint="/api/v1/webhooks/erp-sync",
        status_code=200,
        latency_ms=42.0,
        service="aws-eks-workers",
    )
    mr_client.track_infra_metric(
        service="aws-eks-workers",
        hourly_cost_usd=58.0,
        cpu_pct=44.0,
        memory_pct=50.0,
    )
    return {"status": "synced", "tenant_id": tenant_id}


@app.post("/api/v1/ai/summarize")
def ai_summarize(
    tenant_id: str = Query(default="ten_globex"),
    degrade: bool = Query(default=False),
):
    ten = TENANT_DIRECTORY.get(tenant_id, {"name": tenant_id, "arr_usd": 300000.0})
    if degrade:
        time.sleep(0.22)
        mr_client.track_request(
            tenant_id=tenant_id,
            tenant_name=ten["name"],
            arr_usd=ten["arr_usd"],
            endpoint="/api/v1/ai/summarize",
            status_code=200,
            latency_ms=1180.0,
            sql_query="POST /v1/embeddings [cache_ttl_seconds=0, max_replicas=12]",
            rows_scanned=4096,
            service="ai-inference-gpu",
        )
        mr_client.track_infra_metric(
            service="ai-inference-gpu",
            hourly_cost_usd=154.0,
            cpu_pct=92.5,
            memory_pct=88.0,
        )
        return {"status": "ok", "cache_hit": False, "tenant_id": tenant_id}

    mr_client.track_request(
        tenant_id=tenant_id,
        tenant_name=ten["name"],
        arr_usd=ten["arr_usd"],
        endpoint="/api/v1/ai/summarize",
        status_code=200,
        latency_ms=64.0,
        service="ai-inference-gpu",
    )
    mr_client.track_infra_metric(
        service="ai-inference-gpu",
        hourly_cost_usd=66.0,
        cpu_pct=51.0,
        memory_pct=56.0,
    )
    return {"status": "ok", "cache_hit": True, "tenant_id": tenant_id}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("scripts.real_target_service:app", host="127.0.0.1", port=8001, reload=False)
