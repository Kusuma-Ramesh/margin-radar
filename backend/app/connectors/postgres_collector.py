from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import asyncpg

from ..database import ensure_org_connectors, get_connection, get_current_org_id, init_db
from ..schemas import PostgresStatusResponse
from ..simulator import SERVICES, is_db_seeded, seed_telemetry
from ..sql_analyzer import analyze_sql_and_diff

_PG_STATE: dict[str, Any] = {
    "connected": False,
    "polling_active": False,
    "connection_url": None,
    "masked_url": None,
    "poll_interval_sec": 10,
    "target_service": "aws-rds-prod",
    "pg_stat_statements_enabled": False,
    "queries_tracked": 0,
    "last_poll_at": None,
    "next_poll_at": None,
    "last_error": None,
    "baselines": {},  # queryid -> {"mean_ms": float, "last_blks": int, "avg_delta_blks": float, "samples": int}
}
_PG_TASK: Optional[asyncio.Task] = None


def mask_postgres_url(url: str) -> str:
    return re.sub(r"://([^:@/]+):([^@/]+)@", r"://\1:***@", url.strip())


def get_postgres_status() -> PostgresStatusResponse:
    return PostgresStatusResponse(
        connected=bool(_PG_STATE["connected"]),
        polling_active=bool(_PG_STATE["polling_active"]),
        masked_url=_PG_STATE["masked_url"],
        poll_interval_sec=int(_PG_STATE["poll_interval_sec"]),
        pg_stat_statements_enabled=bool(_PG_STATE["pg_stat_statements_enabled"]),
        queries_tracked=int(_PG_STATE["queries_tracked"]),
        last_poll_at=_PG_STATE["last_poll_at"],
        next_poll_at=_PG_STATE["next_poll_at"],
        last_error=_PG_STATE["last_error"],
    )


def evaluate_pg_stat_rows(
    rows: list[dict[str, Any]],
    baselines: dict[str, dict[str, Any]],
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> tuple[int, int]:
    """
    Evaluates pg_stat_statements rows against per-query rolling baselines,
    converts shared_blks_read + total_exec_time into compute/IO hourly burn,
    and persists detected spikes with data_source='REAL_POSTGRES'.
    Returns (queries_evaluated, spikes_detected).
    """
    init_db(db_path)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    svc_def = next((s for s in SERVICES if s["service_name"] == target_service), SERVICES[0])
    base_cost = float(svc_def["base_cost"]) if target_service == svc_def["service_name"] else 40.0

    total_io_burn_delta = 0.0
    max_exec_ms = 0.0
    spikes: list[dict[str, Any]] = []

    for r in rows:
        qid = str(r.get("queryid") or hash(str(r.get("query", ""))))
        query_text = str(r.get("query") or "").strip()
        calls = int(r.get("calls") or 0)
        mean_ms = float(r.get("mean_exec_time") or 0.0)
        total_ms = float(r.get("total_exec_time") or 0.0)
        blks_read = int(r.get("shared_blks_read") or 0)

        max_exec_ms = max(max_exec_ms, mean_ms)
        prev = baselines.get(qid)

        if prev is None:
            baselines[qid] = {
                "mean_ms": mean_ms,
                "last_blks": blks_read,
                "avg_delta_blks": float(max(100, blks_read)),
                "samples": 1,
            }
            delta_blks = blks_read
            is_spike = mean_ms >= 500.0 or blks_read >= 50000
        else:
            delta_blks = max(0, blks_read - int(prev["last_blks"]))
            lat_spike = mean_ms >= max(250.0, float(prev["mean_ms"]) * 2.5)
            blk_spike = delta_blks >= max(5000, float(prev["avg_delta_blks"]) * 3.0)
            is_spike = lat_spike or blk_spike

            # Update rolling exponential moving baseline only on non-spike samples
            if not is_spike:
                n = min(30, int(prev["samples"]) + 1)
                prev["mean_ms"] = ((float(prev["mean_ms"]) * (n - 1)) + mean_ms) / n
                prev["avg_delta_blks"] = (
                    (float(prev["avg_delta_blks"]) * (n - 1)) + max(100.0, float(delta_blks))
                ) / n
                prev["samples"] = n
            prev["last_blks"] = blks_read

        # Convert block reads + total exec time into estimated hourly IO/compute burn
        io_burn = (delta_blks * 0.0012) + (total_ms / 1000.0) * 0.15
        if is_spike:
            total_io_burn_delta += max(25.0, io_burn)
            analysis = analyze_sql_and_diff(sql_query=query_text)
            spikes.append(
                {
                    "qid": qid,
                    "query": query_text[:280],
                    "calls": calls,
                    "mean_ms": round(mean_ms, 2),
                    "delta_blks": delta_blks,
                    "blks_read": blks_read,
                    "findings": analysis.static_findings,
                }
            )

    org_id = get_current_org_id()
    with get_connection(db_path) as conn:
        ensure_org_connectors(conn, org_id)
        row = conn.execute(
            "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
            (org_id,),
        ).fetchone()
        if row and row["max_ts"]:
            latest_ts_str = str(row["max_ts"])
            latest_ts = datetime.fromisoformat(latest_ts_str.replace("Z", "+00:00"))
        else:
            latest_ts = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            latest_ts_str = latest_ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        window_ts = [
            (latest_ts - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            latest_ts_str,
        ]

        if spikes:
            hourly_cost = round(base_cost + max(65.0, total_io_burn_delta), 2)
            cpu_pct = min(98.5, round(68.0 + len(spikes) * 8.5, 1))
            is_inj = 1
        else:
            hourly_cost = round(base_cost + min(8.0, len(rows) * 0.2), 2)
            cpu_pct = 41.0
            is_inj = 0

        for ts_str in window_ts:
            existing = conn.execute(
                "SELECT id FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                (org_id, ts_str, target_service),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE cloud_telemetry
                    SET cost_usd = ?, cpu_pct = ?, avg_latency_ms = ?, is_injected = ?, data_source = 'REAL_POSTGRES'
                    WHERE id = ?
                    """,
                    (hourly_cost, cpu_pct, round(max_exec_ms, 1), is_inj, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO cloud_telemetry (
                        org_id, timestamp, service_name, resource_id, cost_usd, cpu_pct,
                        query_count, avg_latency_ms, is_injected, data_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'REAL_POSTGRES')
                    """,
                    (org_id, ts_str, target_service, f"{target_service}-pg", hourly_cost, cpu_pct, max(100, sum(int(r.get("calls") or 0) for r in rows)), round(max_exec_ms, 1), is_inj),
                )

        for sp in spikes[:5]:
            err_code = sp["findings"][0].rule_id if sp["findings"] else "PG_IO_LATENCY_SPIKE"
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    log_id, org_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned,
                    error_code, endpoint, stack_hint, data_source
                ) VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, 'pg_stat_statements', ?, 'REAL_POSTGRES')
                """,
                (
                    f"pg_{org_id}_{sp['qid'][:10]}",
                    org_id,
                    (latest_ts - timedelta(minutes=4)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    target_service,
                    sp["query"],
                    sp["mean_ms"],
                    max(sp["blks_read"], sp["delta_blks"]),
                    err_code,
                    f"pg_stat_statements: calls={sp['calls']}, shared_blks_read={sp['blks_read']}, mean_exec={sp['mean_ms']}ms",
                ),
            )

        # Record stream event for /stream
        top_query = spikes[0]["query"] if spikes else (str(rows[0].get("query", ""))[:120] if rows else "pg_stat_statements poll")
        conn.execute(
            """
            INSERT INTO stream_events (
                event_id, org_id, timestamp, source, data_source, service,
                tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                status_code, sql_query, z_score, triggered_incident_id
            ) VALUES (?, ?, ?, 'batch_sdk', 'REAL_POSTGRES', ?, NULL, NULL, ?, ?, ?, ?, ?, NULL)
            """,
            (
                f"evt_pg_{uuid.uuid4().hex[:8]}",
                org_id,
                now_iso,
                target_service,
                hourly_cost,
                round(max_exec_ms, 1),
                504 if spikes else 200,
                top_query,
                round(4.5 + len(spikes) * 1.4, 2) if spikes else 0.4,
            ),
        )

        conn.execute(
            """
            UPDATE connector_status
            SET connected = 1,
                last_event_at = ?,
                events_count = events_count + ?,
                details = ?
            WHERE org_id = ? AND connector_id = 'postgres'
            """,
            (
                now_iso,
                max(1, len(rows)),
                f"Polling pg_stat_statements ({len(rows)} queries, {len(spikes)} spikes)",
                org_id,
            ),
        )

    return len(rows), len(spikes)


async def poll_postgres_once(db_path: str | None = None) -> tuple[int, int]:
    url = _PG_STATE.get("connection_url")
    if not url:
        return 0, 0

    conn = await asyncpg.connect(dsn=url, timeout=8.0)
    try:
        has_pgss = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements')"
        )
        _PG_STATE["pg_stat_statements_enabled"] = bool(has_pgss)

        if has_pgss:
            records = await conn.fetch(
                """
                SELECT queryid::text AS queryid,
                       query,
                       calls,
                       mean_exec_time,
                       total_exec_time,
                       shared_blks_read
                FROM pg_stat_statements
                WHERE query NOT ILIKE '%pg_stat_statements%'
                ORDER BY total_exec_time DESC
                LIMIT 25
                """
            )
            rows = [dict(r) for r in records]
        else:
            # Graceful fallback to pg_stat_activity if pg_stat_statements extension isn't enabled yet
            records = await conn.fetch(
                """
                SELECT md5(query) AS queryid,
                       query,
                       1::bigint AS calls,
                       GREATEST(0.0, EXTRACT(EPOCH FROM (clock_timestamp() - query_start)) * 1000.0) AS mean_exec_time,
                       GREATEST(0.0, EXTRACT(EPOCH FROM (clock_timestamp() - query_start)) * 1000.0) AS total_exec_time,
                       0::bigint AS shared_blks_read
                FROM pg_stat_activity
                WHERE state = 'active' AND query NOT ILIKE '%pg_stat_activity%'
                LIMIT 25
                """
            )
            rows = [dict(r) for r in records]

        evaluated, spike_cnt = await asyncio.to_thread(
            evaluate_pg_stat_rows,
            rows,
            _PG_STATE["baselines"],
            str(_PG_STATE["target_service"]),
            db_path,
        )
        now_dt = datetime.now(timezone.utc)
        _PG_STATE["queries_tracked"] = evaluated
        _PG_STATE["last_poll_at"] = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        _PG_STATE["next_poll_at"] = (
            now_dt + timedelta(seconds=int(_PG_STATE["poll_interval_sec"]))
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        _PG_STATE["last_error"] = (
            None
            if has_pgss
            else "Connected (pg_stat_statements extension not enabled; using pg_stat_activity fallback)"
        )
        return evaluated, spike_cnt
    finally:
        await conn.close()


async def _postgres_poller_loop(db_path: str | None = None) -> None:
    while _PG_STATE["polling_active"]:
        await asyncio.sleep(int(_PG_STATE["poll_interval_sec"]))
        if not _PG_STATE["polling_active"]:
            break
        try:
            await poll_postgres_once(db_path=db_path)
        except Exception as exc:
            _PG_STATE["last_error"] = str(exc)
            now_dt = datetime.now(timezone.utc)
            _PG_STATE["next_poll_at"] = (
                now_dt + timedelta(seconds=int(_PG_STATE["poll_interval_sec"]))
            ).strftime("%Y-%m-%dT%H:%M:%SZ")


async def connect_postgres(
    connection_url: str,
    poll_interval_sec: int = 10,
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> PostgresStatusResponse:
    global _PG_TASK
    cleaned = connection_url.strip()
    if not (cleaned.startswith("postgresql://") or cleaned.startswith("postgres://")):
        raise ValueError("Connection URL must start with postgresql:// or postgres://")

    await disconnect_postgres()

    _PG_STATE["connection_url"] = cleaned
    _PG_STATE["masked_url"] = mask_postgres_url(cleaned)
    _PG_STATE["poll_interval_sec"] = poll_interval_sec
    _PG_STATE["target_service"] = target_service
    _PG_STATE["baselines"] = {}
    _PG_STATE["last_error"] = None

    try:
        await poll_postgres_once(db_path=db_path)
    except Exception as exc:
        _PG_STATE["connected"] = False
        _PG_STATE["polling_active"] = False
        _PG_STATE["last_error"] = str(exc)
        raise ConnectionError(f"PostgreSQL connection failed: {exc}") from exc

    _PG_STATE["connected"] = True
    _PG_STATE["polling_active"] = True
    _PG_TASK = asyncio.create_task(_postgres_poller_loop(db_path=db_path))
    return get_postgres_status()


async def disconnect_postgres() -> PostgresStatusResponse:
    global _PG_TASK
    _PG_STATE["polling_active"] = False
    _PG_STATE["connected"] = False
    _PG_STATE["next_poll_at"] = None
    if _PG_TASK is not None:
        _PG_TASK.cancel()
        try:
            await _PG_TASK
        except asyncio.CancelledError:
            pass
        _PG_TASK = None
    return get_postgres_status()
