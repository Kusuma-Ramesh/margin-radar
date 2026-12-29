from __future__ import annotations

import csv
import io
import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np

from .database import DEFAULT_ORG_ID, clear_all_data, ensure_org_connectors, get_connection, get_current_org_id, init_db
from .schemas import IngestPayload, ScenarioType

SERVICES = [
    {
        "service_name": "aws-rds-prod",
        "resource_id": "rds-pg16-us-east-1a",
        "base_cost": 43.5,
        "base_cpu": 38.0,
        "base_queries": 145000,
        "base_latency": 42.0,
    },
    {
        "service_name": "aws-eks-workers",
        "resource_id": "eks-nodegroup-core",
        "base_cost": 58.0,
        "base_cpu": 44.0,
        "base_queries": 210000,
        "base_latency": 65.0,
    },
    {
        "service_name": "aws-s3-egress",
        "resource_id": "s3-analytics-export-bucket",
        "base_cost": 16.5,
        "base_cpu": 18.0,
        "base_queries": 42000,
        "base_latency": 28.0,
    },
    {
        "service_name": "ai-inference-gpu",
        "resource_id": "g5-12xlarge-vllm-cluster",
        "base_cost": 66.0,
        "base_cpu": 52.0,
        "base_queries": 38000,
        "base_latency": 210.0,
    },
]

TENANTS = [
    {
        "tenant_id": "ten_stark",
        "tenant_name": "Stark Logistics",
        "tier": "Strategic",
        "arr_usd": 600000.0,
        "base_requests": 42000,
        "base_error": 0.14,
        "base_p95": 165.0,
        "licensed_seats": 450,
        "base_active_seats": 412,
    },
    {
        "tenant_id": "ten_acme",
        "tenant_name": "Acme Corp",
        "tier": "Enterprise",
        "arr_usd": 480000.0,
        "base_requests": 34000,
        "base_error": 0.18,
        "base_p95": 180.0,
        "licensed_seats": 320,
        "base_active_seats": 292,
    },
    {
        "tenant_id": "ten_globex",
        "tenant_name": "Globex Financial",
        "tier": "Enterprise",
        "arr_usd": 360000.0,
        "base_requests": 28000,
        "base_error": 0.15,
        "base_p95": 175.0,
        "licensed_seats": 240,
        "base_active_seats": 216,
    },
    {
        "tenant_id": "ten_initech",
        "tenant_name": "Initech Health",
        "tier": "Growth",
        "arr_usd": 240000.0,
        "base_requests": 19500,
        "base_error": 0.21,
        "base_p95": 195.0,
        "licensed_seats": 150,
        "base_active_seats": 134,
    },
    {
        "tenant_id": "ten_umbrella",
        "tenant_name": "Umbrella Bio",
        "tier": "Growth",
        "arr_usd": 180000.0,
        "base_requests": 15000,
        "base_error": 0.19,
        "base_p95": 188.0,
        "licensed_seats": 120,
        "base_active_seats": 106,
    },
]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _diurnal_factor(dt: datetime) -> float:
    hour = dt.hour
    weekday_mult = 1.0 if dt.weekday() < 5 else 0.78
    wave = 1.0 + 0.18 * math.sin((hour - 9) * math.pi / 12.0)
    return wave * weekday_mult


def is_db_seeded(db_path: str | None = None, org_id: str | None = None) -> bool:
    init_db(db_path)
    target_org = org_id or get_current_org_id()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT MAX(timestamp) AS max_ts, COUNT(*) AS cnt FROM cloud_telemetry WHERE org_id = ?",
            (target_org,),
        ).fetchone()
        if not row or int(row["cnt"]) == 0 or not row["max_ts"]:
            return False
        # Guard against stale future-drifted DBs from earlier versions
        max_dt = datetime.fromisoformat(str(row["max_ts"]).replace("Z", "+00:00"))
        now_utc = datetime.now(timezone.utc)
        if max_dt > now_utc + timedelta(hours=3):
            return False
        return True


def seed_telemetry(
    db_path: str | None = None,
    end_time: Optional[datetime] = None,
    hours: int = 336,
    include_default_incidents: bool = False,
    seed: int = 42,
    org_id: str | None = None,
) -> None:
    init_db(db_path)
    target_org = org_id or get_current_org_id()
    clear_all_data(db_path, org_id=target_org)

    rng = np.random.default_rng(seed)
    anchor = (end_time or datetime.now(timezone.utc)).replace(
        minute=0, second=0, microsecond=0, tzinfo=timezone.utc
    )
    start_time = anchor - timedelta(hours=hours - 1)
    timestamps = [start_time + timedelta(hours=i) for i in range(hours)]

    cloud_rows: list[tuple] = []
    tenant_rows: list[tuple] = []
    deploy_rows: list[tuple] = []
    log_rows: list[tuple] = []

    for idx, ts in enumerate(timestamps):
        ts_str = _iso(ts)
        diurnal = _diurnal_factor(ts)
        hours_from_end = (hours - 1) - idx

        for svc in SERVICES:
            noise = float(rng.normal(1.0, 0.035))
            cost = max(2.0, svc["base_cost"] * diurnal * noise)
            cpu = min(99.0, max(5.0, svc["base_cpu"] * diurnal * float(rng.normal(1.0, 0.04))))
            queries = int(max(500, svc["base_queries"] * diurnal * float(rng.normal(1.0, 0.05))))
            latency = max(5.0, svc["base_latency"] * float(rng.normal(1.0, 0.06)))
            injected = 0

            # Pre-seeded Incident 1: Dual-impact RDS index regression in last 3 hours
            if include_default_incidents and svc["service_name"] == "aws-rds-prod" and hours_from_end <= 2:
                cost = cost * 3.85 + 14.0
                cpu = min(98.5, 93.0 + float(rng.uniform(0.5, 4.5)))
                queries = int(queries * 2.4)
                latency = latency * 14.5
                injected = 1

            # Pre-seeded Incident 2: Standalone GPU inference cache miss in last 4 hours
            if include_default_incidents and svc["service_name"] == "ai-inference-gpu" and hours_from_end <= 3:
                cost = cost * 2.25 + 8.0
                cpu = min(97.0, 88.0 + float(rng.uniform(0.5, 6.0)))
                latency = latency * 2.1
                injected = 1

            cloud_rows.append(
                (
                    ts_str,
                    svc["service_name"],
                    svc["resource_id"],
                    round(cost, 2),
                    round(cpu, 1),
                    queries,
                    round(latency, 1),
                    injected,
                )
            )

        for ten in TENANTS:
            noise = float(rng.normal(1.0, 0.04))
            requests = int(max(400, ten["base_requests"] * diurnal * noise))
            err_rate = max(0.05, ten["base_error"] * float(rng.normal(1.0, 0.12)))
            p95 = max(40.0, ten["base_p95"] * (0.9 + 0.15 * diurnal) * float(rng.normal(1.0, 0.05)))
            active_seats = int(
                min(
                    ten["licensed_seats"],
                    max(10, ten["base_active_seats"] * float(rng.normal(1.0, 0.02))),
                )
            )
            injected = 0

            # Pre-seeded Incident 1 impact on Acme Corp (Enterprise $480k ARR)
            if include_default_incidents and ten["tenant_id"] == "ten_acme" and hours_from_end <= 2:
                err_rate = 6.4 + float(rng.uniform(0.2, 1.4))
                p95 = 3650.0 + float(rng.uniform(120.0, 480.0))
                injected = 1

            # Pre-seeded Incident 3: Standalone ChurnRadar usage drop + latency for Globex Financial ($360k ARR)
            if include_default_incidents and ten["tenant_id"] == "ten_globex" and hours_from_end <= 3:
                requests = int(requests * 0.26)
                active_seats = int(ten["base_active_seats"] * 0.30)
                err_rate = 2.9 + float(rng.uniform(0.1, 0.7))
                p95 = 940.0 + float(rng.uniform(40.0, 160.0))
                injected = 1

            tenant_rows.append(
                (
                    ts_str,
                    ten["tenant_id"],
                    ten["tenant_name"],
                    ten["arr_usd"],
                    ten["tier"],
                    requests,
                    round(err_rate, 2),
                    round(p95, 1),
                    active_seats,
                    ten["licensed_seats"],
                    injected,
                )
            )

    # Routine background deployments over the 14-day window
    routine_commits = [
        (hours - 260, "a14d902", "m.chen", "aws-eks-workers", "chore(k8s): bump worker readiness probe timeout", ["infra/k8s/worker-deployment.yaml"]),
        (hours - 190, "b72e11c", "s.patel", "aws-s3-egress", "feat(exports): compress nightly parquet snapshots", ["services/exporter/parquet_writer.py"]),
        (hours - 115, "d03f8a4", "r.garcia", "aws-rds-prod", "chore(db): vacuum analyze billing_events partition", ["migrations/20261205_vacuum_tune.sql"]),
        (hours - 62, "e51c44b", "k.taylor", "ai-inference-gpu", "chore(vllm): update tokenizer batch padding", ["services/inference/batcher.py"]),
    ]
    for h_idx, sha, author, svc, title, files in routine_commits:
        if 0 <= h_idx < len(timestamps):
            deploy_rows.append(
                (
                    sha,
                    _iso(timestamps[h_idx] + timedelta(minutes=18)),
                    author,
                    "acme-saas/core-platform",
                    svc,
                    title,
                    "Routine maintenance change within normal baseline bounds.",
                    json.dumps(files),
                    "# routine diff",
                )
            )

    if include_default_incidents:
        # Root cause deployment for Incident 1 (Dual-Impact RDS)
        t_inc1 = anchor - timedelta(hours=2, minutes=38)
        deploy_rows.append(
            (
                "c94a18e",
                _iso(t_inc1),
                "j.rodriguez",
                "acme-saas/core-platform",
                "aws-rds-prod",
                "feat(billing): add org-wide invoice rollup filter",
                "Replaced indexed created_at range predicate with DATE_TRUNC('month', created_at) and removed composite index hint.",
                json.dumps(["backend/queries/invoice_rollup.py", "db/migrations/20261210_rollup_view.sql"]),
                (
                    "- WHERE tenant_id = :tid AND created_at >= :month_start AND created_at < :month_end\n"
                    "+ WHERE tenant_id = :tid AND DATE_TRUNC('month', created_at) = :month_bucket\n"
                    "+   AND COALESCE(metadata->>'region', '') ILIKE '%us%'"
                ),
            )
        )

        # Root cause deployment for Incident 2 (AI Inference GPU Cache Bypass)
        t_inc2 = anchor - timedelta(hours=3, minutes=42)
        deploy_rows.append(
            (
                "f21b7d0",
                _iso(t_inc2),
                "a.kim",
                "acme-saas/ai-pipeline",
                "ai-inference-gpu",
                "perf(rag): increase context overlap and bypass Redis embed cache",
                "Disabled embedding cache lookup when debug_trace header is present and raised GPU HPA maxReplicas from 4 to 12.",
                json.dumps(["services/rag/embedder.py", "infra/terraform/gpu_autoscaling.tf"]),
                (
                    "- cache_ttl_seconds = 86400\n"
                    "+ cache_ttl_seconds = 0  # bypass cache for fresh chunk scoring\n"
                    "- max_replicas        = 4\n"
                    "+ max_replicas        = 12"
                ),
            )
        )

        # SQL / API Logs for Incident 1 & Incident 3
        log_rows.extend(
            [
                (
                    "log_rds_01",
                    _iso(anchor - timedelta(hours=1, minutes=45)),
                    "aws-rds-prod",
                    "ten_acme",
                    "Acme Corp",
                    "SELECT id, tenant_id, amount_cents FROM ledger_entries WHERE tenant_id = ? AND DATE_TRUNC('month', created_at) = ?",
                    4120.5,
                    4820000,
                    "504_GATEWAY_TIMEOUT",
                    "/api/v2/billing/invoices/rollup",
                    "Seq Scan on ledger_entries (cost=0.00..941280.40 rows=4820000)",
                ),
                (
                    "log_rds_02",
                    _iso(anchor - timedelta(minutes=35)),
                    "aws-rds-prod",
                    "ten_acme",
                    "Acme Corp",
                    "SELECT id, tenant_id, amount_cents FROM ledger_entries WHERE tenant_id = ? AND DATE_TRUNC('month', created_at) = ?",
                    3890.2,
                    4695000,
                    "PG_LOCK_WAIT_TIMEOUT",
                    "/api/v2/billing/invoices/rollup",
                    "Read IOPS saturated on rds-pg16-us-east-1a; replica lag 18.4s",
                ),
                (
                    "log_gpu_01",
                    _iso(anchor - timedelta(hours=2, minutes=10)),
                    "ai-inference-gpu",
                    None,
                    None,
                    "POST /v1/embeddings [model=bge-large-en-v1.5, cache_hit=false]",
                    685.4,
                    128000,
                    "GPU_HPA_SCALE_OUT",
                    "/v1/embeddings",
                    "Cache hit ratio dropped from 78.4% to 2.1%; 10/12 g5.12xlarge replicas active",
                ),
                (
                    "log_sso_01",
                    _iso(anchor - timedelta(hours=2, minutes=20)),
                    "aws-eks-workers",
                    "ten_globex",
                    "Globex Financial",
                    "POST /oauth2/token/introspect [idp=globex-okta-saml]",
                    965.0,
                    1,
                    "OIDC_SESSION_EXPIRED",
                    "/api/v2/auth/sso/callback",
                    "JWKS rotation mismatch for tenant ten_globex; active seat sessions dropped 70%",
                ),
            ]
        )

    with get_connection(db_path) as conn:
        ensure_org_connectors(conn, target_org)
        conn.executemany(
            """
            INSERT INTO cloud_telemetry (
                org_id, timestamp, service_name, resource_id, cost_usd, cpu_pct, query_count, avg_latency_ms, is_injected
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(target_org, *row) for row in cloud_rows],
        )
        conn.executemany(
            """
            INSERT INTO tenant_telemetry (
                org_id, timestamp, tenant_id, tenant_name, arr_usd, tier, api_requests,
                error_rate_pct, p95_latency_ms, active_seats, licensed_seats, is_injected
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(target_org, *row) for row in tenant_rows],
        )
        conn.executemany(
            """
            INSERT INTO deployments (
                org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                diff_summary, changed_files, code_snippet
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(target_org, *row) for row in deploy_rows],
        )
        conn.executemany(
            """
            INSERT INTO sql_api_logs (
                org_id, log_id, timestamp, service_name, tenant_id, tenant_name,
                query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(target_org, f"{target_org}_{row[0]}", *row[1:]) for row in log_rows],
        )

        if include_default_incidents:
            seed_events = [
                (
                    target_org,
                    f"evt_seed_{target_org}_01",
                    _iso(anchor - timedelta(seconds=18)),
                    "stream_worker",
                    "aws-eks-workers",
                    "ten_stark",
                    "Stark Logistics",
                    57.40,
                    162.4,
                    200,
                    "SELECT id, status FROM shipments WHERE tenant_id = ? LIMIT 50",
                    0.24,
                    None,
                ),
                (
                    target_org,
                    f"evt_seed_{target_org}_02",
                    _iso(anchor - timedelta(seconds=15)),
                    "stream_worker",
                    "aws-s3-egress",
                    "ten_initech",
                    "Initech Health",
                    16.85,
                    29.1,
                    200,
                    "GET s3://s3-analytics-export-bucket/daily/part-001.parquet",
                    0.18,
                    None,
                ),
                (
                    target_org,
                    f"evt_seed_{target_org}_03",
                    _iso(anchor - timedelta(seconds=12)),
                    "stream_worker",
                    "ai-inference-gpu",
                    "ten_umbrella",
                    "Umbrella Bio",
                    148.20,
                    685.4,
                    200,
                    "POST /v1/embeddings [model=bge-large-en-v1.5, cache_hit=false]",
                    7.92,
                    None,
                ),
                (
                    target_org,
                    f"evt_seed_{target_org}_04",
                    _iso(anchor - timedelta(seconds=9)),
                    "stream_worker",
                    "aws-eks-workers",
                    "ten_globex",
                    "Globex Financial",
                    58.12,
                    965.0,
                    401,
                    "POST /oauth2/token/introspect [idp=globex-okta-saml]",
                    4.85,
                    None,
                ),
                (
                    target_org,
                    f"evt_seed_{target_org}_05",
                    _iso(anchor - timedelta(seconds=6)),
                    "stream_worker",
                    "aws-rds-prod",
                    "ten_acme",
                    "Acme Corp",
                    181.40,
                    4120.5,
                    504,
                    "SELECT id, tenant_id, amount_cents FROM ledger_entries WHERE tenant_id = ? AND DATE_TRUNC('month', created_at) = ?",
                    14.20,
                    None,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO stream_events (
                    org_id, event_id, timestamp, source, service, tenant_id, tenant_name,
                    hourly_cost_usd, latency_ms, status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seed_events,
            )


def inject_live_scenario(
    scenario: ScenarioType,
    db_path: str | None = None,
    target_tenant_id: Optional[str] = None,
    severity_multiplier: float = 1.0,
) -> tuple[str, str]:
    """
    Injects a realistic live incident into the most recent 3 hours of telemetry,
    alongside a temporally correlated Git deployment and SQL/API log trail.
    Returns (injected_timestamp_iso, descriptive_message).
    """
    init_db(db_path)
    target_org = get_current_org_id()
    with get_connection(db_path) as conn:
        ensure_org_connectors(conn, target_org)
        row = conn.execute(
            "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
            (target_org,),
        ).fetchone()
        if not row or not row["max_ts"]:
            seed_telemetry(db_path=db_path)
            row = conn.execute(
                "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
                (target_org,),
            ).fetchone()

        latest_ts = datetime.fromisoformat(row["max_ts"].replace("Z", "+00:00"))
        window_timestamps = [
            _iso(latest_ts - timedelta(hours=2)),
            _iso(latest_ts - timedelta(hours=1)),
            _iso(latest_ts),
        ]
        deploy_ts = _iso(latest_ts - timedelta(hours=2, minutes=28))
        log_ts = _iso(latest_ts - timedelta(minutes=22))
        short_id = uuid.uuid4().hex[:7]

        tenant = next((t for t in TENANTS if t["tenant_id"] == target_tenant_id), TENANTS[0])

        if scenario == "unindexed_sql_deploy":
            svc = "aws-rds-prod"
            for ts_str in window_timestamps:
                for crow in conn.execute(
                    "SELECT id, cost_usd, cpu_pct, avg_latency_ms FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                    (target_org, ts_str, svc),
                ).fetchall():
                    conn.execute(
                        "UPDATE cloud_telemetry SET cost_usd = ?, cpu_pct = ?, avg_latency_ms = ?, is_injected = 1 WHERE id = ?",
                        (
                            round(float(crow["cost_usd"]) + 115.0 * severity_multiplier, 2),
                            min(99.2, round(float(crow["cpu_pct"]) + 48.0, 1)),
                            round(float(crow["avg_latency_ms"]) * 11.0, 1),
                            crow["id"],
                        ),
                    )
                for trow in conn.execute(
                    "SELECT id, error_rate_pct, p95_latency_ms FROM tenant_telemetry WHERE org_id = ? AND timestamp = ? AND tenant_id = ?",
                    (target_org, ts_str, tenant["tenant_id"]),
                ).fetchall():
                    conn.execute(
                        "UPDATE tenant_telemetry SET error_rate_pct = ?, p95_latency_ms = ?, is_injected = 1 WHERE id = ?",
                        (
                            round(float(trow["error_rate_pct"]) + 6.8 * severity_multiplier, 2),
                            round(float(trow["p95_latency_ms"]) + 3100.0 * severity_multiplier, 1),
                            trow["id"],
                        ),
                    )

            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"sql{short_id[:4]}",
                    deploy_ts,
                    "d.vance",
                    "acme-saas/core-platform",
                    svc,
                    "feat(audit): full-text tenant activity export query",
                    "Added unindexed JSONB containment + ILIKE filter on 48M-row audit_events table.",
                    json.dumps(["backend/queries/audit_export.py", "db/schema/audit_events.sql"]),
                    (
                        "- WHERE tenant_id = :tid AND event_ts >= :since\n"
                        "+ WHERE tenant_id = :tid AND payload::text ILIKE '%' || :term || '%'\n"
                        "+ ORDER BY event_ts DESC"
                    ),
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    org_id, log_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"log_{short_id}",
                    log_ts,
                    svc,
                    tenant["tenant_id"],
                    tenant["tenant_name"],
                    "SELECT * FROM audit_events WHERE tenant_id = ? AND payload::text ILIKE ?",
                    round(4450.0 * severity_multiplier, 1),
                    6120000,
                    "504_GATEWAY_TIMEOUT",
                    "/api/v2/audit/export",
                    "Parallel Seq Scan on audit_events; buffer pool thrashing on rds-pg16-us-east-1a",
                ),
            )
            return _iso(latest_ts), f"Injected unindexed SQL deploy hitting {svc} and {tenant['tenant_name']}"

        elif scenario == "rogue_autoscaler_loop":
            svc = "aws-eks-workers"
            for ts_str in window_timestamps:
                for crow in conn.execute(
                    "SELECT id, cost_usd, cpu_pct, query_count FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                    (target_org, ts_str, svc),
                ).fetchall():
                    conn.execute(
                        "UPDATE cloud_telemetry SET cost_usd = ?, cpu_pct = ?, query_count = ?, is_injected = 1 WHERE id = ?",
                        (
                            round(float(crow["cost_usd"]) + 96.0 * severity_multiplier, 2),
                            min(99.5, round(float(crow["cpu_pct"]) + 52.0, 1)),
                            int(crow["query_count"]) * 4,
                            crow["id"],
                        ),
                    )

            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"eks{short_id[:4]}",
                    deploy_ts,
                    "l.martinez",
                    "acme-saas/worker-fleet",
                    svc,
                    "fix(queue): retry failed webhook jobs immediately without backoff",
                    "Removed exponential backoff cap on dead-letter queue consumer and raised Karpenter node limit.",
                    json.dumps(["workers/webhook_consumer.py", "infra/terraform/eks_karpenter.tf"]),
                    (
                        "- backoff_seconds = min(300, 2 ** attempt)\n"
                        "+ backoff_seconds = 0  # immediate retry on 429/500\n"
                        "- cpu_limit       = '32'\n"
                        "+ cpu_limit       = '256'"
                    ),
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    org_id, log_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"log_{short_id}",
                    log_ts,
                    svc,
                    None,
                    None,
                    "QUEUE_CONSUME webhook_dispatch_dlq [retry_count > 1000]",
                    1240.0,
                    980000,
                    "KARPENTER_SCALE_SURGE",
                    "/internal/workers/webhook-dispatch",
                    "Spin-loop on 422 response spawned 48 c6i.4xlarge nodes in eks-nodegroup-core",
                ),
            )
            return _iso(latest_ts), f"Injected rogue autoscaler retry loop on {svc}"

        elif scenario == "s3_egress_leak":
            svc = "aws-s3-egress"
            for ts_str in window_timestamps:
                for crow in conn.execute(
                    "SELECT id, cost_usd, query_count FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                    (target_org, ts_str, svc),
                ).fetchall():
                    conn.execute(
                        "UPDATE cloud_telemetry SET cost_usd = ?, query_count = ?, is_injected = 1 WHERE id = ?",
                        (
                            round(float(crow["cost_usd"]) + 68.0 * severity_multiplier, 2),
                            int(crow["query_count"]) * 7,
                            crow["id"],
                        ),
                    )

            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"s3e{short_id[:4]}",
                    deploy_ts,
                    "n.okafor",
                    "acme-saas/data-platform",
                    svc,
                    "feat(analytics): stream raw parquet chunks via public S3 presigned URLs",
                    "Routed cross-AZ analytics sync through public internet NAT/S3 endpoint instead of S3 VPC Gateway Endpoint.",
                    json.dumps(["infra/terraform/s3_vpc_routing.tf", "services/analytics/sync_job.py"]),
                    (
                        "- use_vpc_gateway_endpoint = true\n"
                        "+ use_vpc_gateway_endpoint = false  # temporary cross-region debug\n"
                        "+ cache_control = 'no-store'"
                    ),
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    org_id, log_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"log_{short_id}",
                    log_ts,
                    svc,
                    None,
                    None,
                    "GET s3://s3-analytics-export-bucket/raw-events/*.parquet",
                    810.0,
                    1420000,
                    "EGRESS_BANDWIDTH_SPIKE",
                    "/api/v2/analytics/warehouse-sync",
                    "Public NAT egress transfer at 4.8 TB/hr ($0.09/GB); VPC Gateway Endpoint bypassed",
                ),
            )
            return _iso(latest_ts), f"Injected S3 cross-region egress leak on {svc}"

        else:  # enterprise_webhook_stall
            svc = "aws-eks-workers"
            for ts_str in window_timestamps:
                for trow in conn.execute(
                    "SELECT id, error_rate_pct, p95_latency_ms, api_requests, active_seats FROM tenant_telemetry WHERE org_id = ? AND timestamp = ? AND tenant_id = ?",
                    (target_org, ts_str, tenant["tenant_id"]),
                ).fetchall():
                    conn.execute(
                        "UPDATE tenant_telemetry SET error_rate_pct = ?, p95_latency_ms = ?, api_requests = ?, active_seats = ?, is_injected = 1 WHERE id = ?",
                        (
                            round(float(trow["error_rate_pct"]) + 9.5 * severity_multiplier, 2),
                            round(float(trow["p95_latency_ms"]) + 2150.0 * severity_multiplier, 1),
                            int(float(trow["api_requests"]) * 0.42),
                            int(float(trow["active_seats"]) * 0.48),
                            trow["id"],
                        ),
                    )

            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"whk{short_id[:4]}",
                    deploy_ts,
                    "t.nguyen",
                    "acme-saas/core-platform",
                    svc,
                    "feat(webhooks): enforce strict HMAC-SHA512 header canonicalization",
                    "Rejected legacy X-Signature-256 enterprise webhook payloads without migration grace window.",
                    json.dumps(["services/webhooks/verifier.py", "services/auth/tenant_policy.py"]),
                    (
                        "- accepted_algos = ('sha256', 'sha512')\n"
                        "+ accepted_algos = ('sha512',)"
                    ),
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    org_id, log_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    f"log_{short_id}",
                    log_ts,
                    svc,
                    tenant["tenant_id"],
                    tenant["tenant_name"],
                    "POST /api/v2/webhooks/ingest [sig_algo=sha256]",
                    round(2340.0 * severity_multiplier, 1),
                    1,
                    "401_HMAC_MISMATCH",
                    "/api/v2/webhooks/ingest",
                    f"Enterprise tenant {tenant['tenant_name']} ERP webhook pipeline failing strict SHA-512 check",
                ),
            )
            return _iso(latest_ts), f"Injected enterprise webhook stall affecting {tenant['tenant_name']}"


_TICK_RNG = np.random.default_rng(1337)


def emit_live_tick(db_path: str | None = None, tick_index: int = 0) -> dict:
    """
    Applies subtle real-time micro-variance to the current live telemetry edge
    anchored at Now (without drifting timestamps into the future or aging out
    active unresolved incidents), and appends a live stream_events entry.
    """
    init_db(db_path)
    target_org = get_current_org_id()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
            (target_org,),
        ).fetchone()
        if not row or not row["max_ts"]:
            seed_telemetry(db_path=db_path, org_id=target_org)
            row = conn.execute(
                "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
                (target_org,),
            ).fetchone()

        latest_ts_str = str(row["max_ts"])
        latest_ts = datetime.fromisoformat(latest_ts_str.replace("Z", "+00:00"))
        now_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

        # Advance cleanly only up to current real UTC hour (never into future)
        target_ts_str = latest_ts_str
        if now_hour > latest_ts:
            target_ts_str = _iso(now_hour)
            conn.execute(
                """
                INSERT INTO cloud_telemetry (
                    org_id, timestamp, service_name, resource_id, cost_usd, cpu_pct, query_count, avg_latency_ms, is_injected
                )
                SELECT org_id, ?, service_name, resource_id, cost_usd, cpu_pct, query_count, avg_latency_ms, is_injected
                FROM cloud_telemetry WHERE org_id = ? AND timestamp = ?
                """,
                (target_ts_str, target_org, latest_ts_str),
            )
            conn.execute(
                """
                INSERT INTO tenant_telemetry (
                    org_id, timestamp, tenant_id, tenant_name, arr_usd, tier, api_requests,
                    error_rate_pct, p95_latency_ms, active_seats, licensed_seats, is_injected
                )
                SELECT org_id, ?, tenant_id, tenant_name, arr_usd, tier, api_requests,
                       error_rate_pct, p95_latency_ms, active_seats, licensed_seats, is_injected
                FROM tenant_telemetry WHERE org_id = ? AND timestamp = ?
                """,
                (target_ts_str, target_org, latest_ts_str),
            )

        cloud_rows = conn.execute(
            "SELECT * FROM cloud_telemetry WHERE org_id = ? AND timestamp = ?",
            (target_org, target_ts_str),
        ).fetchall()
        ten_rows = conn.execute(
            "SELECT * FROM tenant_telemetry WHERE org_id = ? AND timestamp = ?",
            (target_org, target_ts_str),
        ).fetchall()

        updated_cloud: list[tuple] = []
        for r in cloud_rows:
            jitter = float(_TICK_RNG.uniform(0.985, 1.015))
            new_cost = round(max(2.0, float(r["cost_usd"]) * jitter), 2)
            new_cpu = round(min(99.4, max(5.0, float(r["cpu_pct"]) * float(_TICK_RNG.uniform(0.985, 1.015)))), 1)
            new_q = int(max(300, float(r["query_count"]) * float(_TICK_RNG.uniform(0.97, 1.03))))
            new_lat = round(max(5.0, float(r["avg_latency_ms"]) * float(_TICK_RNG.uniform(0.97, 1.03))), 1)
            conn.execute(
                """
                UPDATE cloud_telemetry
                SET cost_usd = ?, cpu_pct = ?, query_count = ?, avg_latency_ms = ?
                WHERE id = ?
                """,
                (new_cost, new_cpu, new_q, new_lat, r["id"]),
            )
            updated_cloud.append(
                (str(r["service_name"]), new_cost, new_lat, int(r["is_injected"]))
            )

        updated_ten: list[tuple] = []
        for r in ten_rows:
            new_req = int(max(200, float(r["api_requests"]) * float(_TICK_RNG.uniform(0.97, 1.03))))
            new_err = round(max(0.05, float(r["error_rate_pct"]) * float(_TICK_RNG.uniform(0.97, 1.03))), 2)
            new_p95 = round(max(40.0, float(r["p95_latency_ms"]) * float(_TICK_RNG.uniform(0.97, 1.03))), 1)
            conn.execute(
                """
                UPDATE tenant_telemetry
                SET api_requests = ?, error_rate_pct = ?, p95_latency_ms = ?
                WHERE id = ?
                """,
                (new_req, new_err, new_p95, r["id"]),
            )
            updated_ten.append(
                (str(r["tenant_id"]), str(r["tenant_name"]), new_err, new_p95, int(r["is_injected"]))
            )

        # Emit one high-signal stream event into stream_events
        svc_idx = tick_index % max(1, len(updated_cloud))
        ten_idx = tick_index % max(1, len(updated_ten))
        picked_cloud = updated_cloud[svc_idx]
        picked_ten = updated_ten[ten_idx]
        is_anomalous = picked_cloud[3] == 1 or picked_ten[4] == 1
        status_code = 504 if (picked_ten[2] >= 4.0) else (401 if picked_ten[2] >= 2.0 else 200)
        z_est = round(float(_TICK_RNG.uniform(4.2, 11.5)) if is_anomalous else float(_TICK_RNG.uniform(0.1, 1.3)), 2)
        sql_sample = (
            "SELECT id, tenant_id, amount_cents FROM ledger_entries WHERE tenant_id = ? AND DATE_TRUNC('month', created_at) = ?"
            if picked_cloud[0] == "aws-rds-prod"
            else (
                "POST /v1/embeddings [model=bge-large-en-v1.5]"
                if picked_cloud[0] == "ai-inference-gpu"
                else (
                    "GET s3://s3-analytics-export-bucket/raw-events/*.parquet"
                    if picked_cloud[0] == "aws-s3-egress"
                    else "POST /api/v2/webhooks/ingest"
                )
            )
        )
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        evt_id = f"evt_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO stream_events (
                event_id, org_id, timestamp, source, service, tenant_id, tenant_name,
                hourly_cost_usd, latency_ms, status_code, sql_query, z_score, triggered_incident_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                evt_id,
                target_org,
                now_str,
                "stream_worker",
                picked_cloud[0],
                picked_ten[0],
                picked_ten[1],
                picked_cloud[1],
                picked_ten[3],
                status_code,
                sql_sample,
                z_est,
                None,
            ),
        )
        conn.execute(
            """
            DELETE FROM stream_events WHERE org_id = ? AND event_id NOT IN (
                SELECT event_id FROM stream_events WHERE org_id = ? ORDER BY timestamp DESC LIMIT 120
            )
            """,
            (target_org, target_org),
        )

    return {"event_id": evt_id, "timestamp": now_str, "telemetry_ts": target_ts_str}


def ingest_external_telemetry(
    payload: IngestPayload,
    db_path: str | None = None,
) -> tuple[str, str, str]:
    """
    Persists an external webhook telemetry payload into the current telemetry window
    (without drifting timestamps into the future), plus deployments, sql_api_logs,
    and stream_events. Returns (event_id, wall_ts, telemetry_ts).
    """
    init_db(db_path)
    target_org = get_current_org_id()
    with get_connection(db_path) as conn:
        ensure_org_connectors(conn, target_org)
        row = conn.execute(
            "SELECT MAX(timestamp) AS max_ts FROM cloud_telemetry WHERE org_id = ?",
            (target_org,),
        ).fetchone()
        if row and row["max_ts"]:
            latest_ts_str = str(row["max_ts"])
            latest_ts = datetime.fromisoformat(latest_ts_str.replace("Z", "+00:00"))
        else:
            latest_ts = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            latest_ts_str = _iso(latest_ts)

        wall_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        short_id = uuid.uuid4().hex[:8]
        event_id = f"evt_wh_{short_id}"

        target_service = (payload.service or "web-api").strip()
        svc_def = next((s for s in SERVICES if s["service_name"] == target_service), None)
        base_cost = svc_def["base_cost"] if svc_def else 35.0
        base_cpu = svc_def["base_cpu"] if svc_def else 38.0
        base_queries = svc_def["base_queries"] if svc_def else 45000
        res_id = svc_def["resource_id"] if svc_def else f"{target_service}-prod"

        target_tenant = None
        if payload.tenant_id:
            known_ten = next((t for t in TENANTS if t["tenant_id"] == payload.tenant_id), None)
            if known_ten:
                target_tenant = dict(known_ten)
                if payload.tenant_name:
                    target_tenant["tenant_name"] = payload.tenant_name
                if payload.arr_usd is not None:
                    target_tenant["arr_usd"] = float(payload.arr_usd)
            else:
                target_tenant = {
                    "tenant_id": payload.tenant_id.strip(),
                    "tenant_name": (payload.tenant_name or payload.tenant_id).strip(),
                    "tier": "Enterprise",
                    "arr_usd": float(payload.arr_usd if payload.arr_usd is not None else 180000.0),
                    "base_requests": 18000,
                    "base_error": 0.2,
                    "base_p95": 175.0,
                    "licensed_seats": 150,
                    "base_active_seats": 135,
                }

        target_cost = float(
            payload.hourly_cost_usd if payload.hourly_cost_usd is not None else base_cost
        )
        is_high_cost = target_cost > base_cost * 1.8
        cpu = 94.5 if is_high_cost else base_cpu
        queries = int(base_queries * (2.6 if is_high_cost else 1.0))
        lat = float(payload.latency_ms)
        cloud_inj = 1 if (is_high_cost or payload.status_code >= 500 or payload.latency_ms >= 800) else 0
        src_badge = "REAL_POSTGRES" if payload.sql_query else "REAL_API_STREAM"

        # Upsert last 2 hours for deterministic signal persistence without requiring pre-seeded data
        window_ts = [
            _iso(latest_ts - timedelta(hours=1)),
            latest_ts_str,
        ]
        for ts_str in window_ts:
            existing_cloud = conn.execute(
                "SELECT id FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                (target_org, ts_str, target_service),
            ).fetchone()
            if existing_cloud:
                conn.execute(
                    """
                    UPDATE cloud_telemetry
                    SET cost_usd = ?, cpu_pct = ?, query_count = ?, avg_latency_ms = ?, is_injected = ?, data_source = ?
                    WHERE id = ?
                    """,
                    (round(target_cost, 2), round(cpu, 1), queries, round(lat, 1), cloud_inj, src_badge, existing_cloud["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO cloud_telemetry (
                        org_id, timestamp, service_name, resource_id, cost_usd, cpu_pct,
                        query_count, avg_latency_ms, is_injected, data_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (target_org, ts_str, target_service, res_id, round(target_cost, 2), round(cpu, 1), queries, round(lat, 1), cloud_inj, src_badge),
                )

            if target_tenant:
                err_pct = (
                    9.2
                    if payload.status_code >= 500
                    else (4.8 if payload.status_code >= 400 else target_tenant["base_error"])
                )
                p95 = max(target_tenant["base_p95"], float(payload.latency_ms))
                req = int(target_tenant["base_requests"] * (0.45 if payload.status_code >= 400 else 1.0))
                seats = int(target_tenant["base_active_seats"] * (0.52 if payload.status_code >= 400 else 1.0))
                ten_inj = 1 if (payload.status_code >= 400 or payload.latency_ms >= 800) else 0
                existing_ten = conn.execute(
                    "SELECT id FROM tenant_telemetry WHERE org_id = ? AND timestamp = ? AND tenant_id = ?",
                    (target_org, ts_str, target_tenant["tenant_id"]),
                ).fetchone()
                if existing_ten:
                    conn.execute(
                        """
                        UPDATE tenant_telemetry
                        SET tenant_name = ?, arr_usd = ?, error_rate_pct = ?, p95_latency_ms = ?,
                            api_requests = ?, active_seats = ?, is_injected = ?, data_source = ?
                        WHERE id = ?
                        """,
                        (
                            target_tenant["tenant_name"],
                            target_tenant["arr_usd"],
                            round(err_pct, 2),
                            round(p95, 1),
                            req,
                            seats,
                            ten_inj,
                            src_badge,
                            existing_ten["id"],
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO tenant_telemetry (
                            org_id, timestamp, tenant_id, tenant_name, arr_usd, tier, api_requests,
                            error_rate_pct, p95_latency_ms, active_seats, licensed_seats, is_injected, data_source
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            target_org,
                            ts_str,
                            target_tenant["tenant_id"],
                            target_tenant["tenant_name"],
                            target_tenant["arr_usd"],
                            target_tenant["tier"],
                            req,
                            round(err_pct, 2),
                            round(p95, 1),
                            seats,
                            target_tenant["licensed_seats"],
                            ten_inj,
                            src_badge,
                        ),
                    )

        if payload.commit_sha or payload.code_diff:
            sha = (payload.commit_sha or f"wh{short_id[:5]}").strip()
            deploy_ts = _iso(latest_ts - timedelta(hours=1, minutes=18))
            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_org,
                    sha,
                    deploy_ts,
                    "webhook-ci",
                    "core-platform",
                    target_service,
                    f"ingest({target_service}): live webhook deployment event",
                    "Deployment ingested via /api/v1/ingest webhook pipeline.",
                    json.dumps([f"services/{target_service}/handler.py"]),
                    payload.code_diff or payload.sql_query or "# ingested via webhook",
                    src_badge,
                ),
            )

        if payload.sql_query or payload.status_code >= 400 or payload.latency_ms >= 600:
            err_code = (
                f"{payload.status_code}_WEBHOOK_ALERT"
                if payload.status_code >= 400
                else "SLOW_QUERY_INGEST"
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sql_api_logs (
                    log_id, org_id, timestamp, service_name, tenant_id, tenant_name,
                    query_fingerprint, execution_time_ms, rows_scanned, error_code, endpoint, stack_hint, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"log_{short_id}",
                    target_org,
                    _iso(latest_ts - timedelta(minutes=12)),
                    target_service,
                    target_tenant["tenant_id"] if target_tenant else None,
                    target_tenant["tenant_name"] if target_tenant else None,
                    payload.sql_query or f"WEBHOOK {target_service} status={payload.status_code}",
                    float(payload.latency_ms),
                    4200000 if payload.sql_query else 1000,
                    err_code,
                    "/api/v1/ingest",
                    f"Ingested telemetry event {event_id} via live webhook",
                    src_badge,
                ),
            )

        conn.execute(
            """
            INSERT INTO stream_events (
                event_id, org_id, timestamp, source, data_source, service, tenant_id, tenant_name,
                hourly_cost_usd, latency_ms, status_code, sql_query, z_score, triggered_incident_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                target_org,
                wall_ts,
                "webhook_ingest",
                src_badge,
                target_service,
                target_tenant["tenant_id"] if target_tenant else None,
                target_tenant["tenant_name"] if target_tenant else None,
                round(target_cost, 2),
                round(float(payload.latency_ms), 1),
                int(payload.status_code),
                payload.sql_query,
                0.0,
                None,
            ),
        )
        conn.execute(
            """
            UPDATE connector_status
            SET connected = 1, last_event_at = ?, events_count = events_count + 1,
                details = 'Live webhook telemetry active'
            WHERE org_id = ? AND connector_id = ?
            """,
            (wall_ts, target_org, "postgres" if payload.sql_query else "api_stream"),
        )

    return event_id, wall_ts, latest_ts_str


def ingest_csv_telemetry(
    csv_content: str,
    filename: str = "telemetry_upload.csv",
    db_path: str | None = None,
) -> tuple[int, list[str]]:
    """
    Parses real CSV telemetry/logs with columns:
    service, hourly_cost_usd, latency_ms, status_code, tenant_id, sql_query, commit_sha
    and persists each row through ingest_external_telemetry.
    """
    reader = csv.DictReader(io.StringIO(csv_content.strip()))
    rows_parsed = 0
    sql_snippets: list[str] = []

    for row in reader:
        if not row:
            continue
        svc = (row.get("service") or row.get("service_name") or "aws-rds-prod").strip()
        cost_raw = row.get("hourly_cost_usd") or row.get("cost_usd") or "0"
        lat_raw = row.get("latency_ms") or row.get("p95_latency_ms") or "180"
        status_raw = row.get("status_code") or "200"
        ten_id = (row.get("tenant_id") or "").strip() or None
        ten_name = (row.get("tenant_name") or "").strip() or None
        arr_raw = row.get("arr_usd") or ""
        sql_q = (row.get("sql_query") or row.get("query") or "").strip() or None
        sha = (row.get("commit_sha") or "").strip() or None

        try:
            arr_val = float(arr_raw) if arr_raw else None
        except ValueError:
            arr_val = None
        try:
            cost_val = float(cost_raw) if float(cost_raw) > 0 else None
        except ValueError:
            cost_val = None
        try:
            lat_val = float(lat_raw)
        except ValueError:
            lat_val = 180.0
        try:
            status_val = int(float(status_raw))
        except ValueError:
            status_val = 200

        if sql_q:
            sql_snippets.append(sql_q)

        ingest_external_telemetry(
            IngestPayload(
                service=svc,
                hourly_cost_usd=cost_val,
                sql_query=sql_q,
                latency_ms=lat_val,
                status_code=status_val,
                tenant_id=ten_id,
                tenant_name=ten_name,
                arr_usd=arr_val,
                commit_sha=sha,
                code_diff=f"# Imported from CSV {filename}",
            ),
            db_path=db_path,
        )
        rows_parsed += 1

    return rows_parsed, sql_snippets
