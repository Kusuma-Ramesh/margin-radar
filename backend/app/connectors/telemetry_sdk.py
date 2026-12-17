from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

from ..database import ensure_org_connectors, get_connection, get_current_org_id, init_db
from ..schemas import BatchIngestRequest, DataSourceBadge, StaticFinding
from ..simulator import SERVICES, TENANTS
from ..sql_analyzer import analyze_sql_and_diff


def process_batch_ingest(
    req: BatchIngestRequest,
    db_path: str | None = None,
) -> tuple[int, int, DataSourceBadge, list[StaticFinding]]:
    """
    Aggregates and persists real application request logs (latency, status codes,
    SQL queries, rows_scanned) and infrastructure metrics into SQLite with
    explicit data_source provenance ('REAL_API_STREAM' or 'REAL_POSTGRES').
    """
    init_db(db_path)
    org_id = get_current_org_id()

    has_sql = any(bool(item.sql_query and item.sql_query.strip()) for item in req.api_logs)
    source_badge: DataSourceBadge = req.source_label or (
        "REAL_POSTGRES" if has_sql else "REAL_API_STREAM"
    )
    wall_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    all_findings: list[StaticFinding] = []
    seen_rules: set[str] = set()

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

        # 1. Process real infrastructure metrics
        if req.infra_metrics:
            svc_groups: dict[str, list] = defaultdict(list)
            for m in req.infra_metrics:
                svc_groups[m.service].append(m)

            for svc_name, items in svc_groups.items():
                avg_cost = float(np.mean([i.hourly_cost_usd for i in items]))
                avg_cpu = float(np.mean([i.cpu_pct for i in items]))
                svc_def = next((s for s in SERVICES if s["service_name"] == svc_name), None)
                base_cost = svc_def["base_cost"] if svc_def else 40.0
                res_id = svc_def["resource_id"] if svc_def else f"{svc_name}-prod"
                is_spike = 1 if (avg_cost > base_cost * 1.75 or avg_cpu > 86.0) else 0

                for ts_str in window_ts:
                    existing = conn.execute(
                        "SELECT id FROM cloud_telemetry WHERE org_id = ? AND timestamp = ? AND service_name = ?",
                        (org_id, ts_str, svc_name),
                    ).fetchone()
                    if existing:
                        conn.execute(
                            """
                            UPDATE cloud_telemetry
                            SET cost_usd = ?, cpu_pct = ?, is_injected = ?, data_source = ?
                            WHERE id = ?
                            """,
                            (round(avg_cost, 2), round(avg_cpu, 1), is_spike, source_badge, existing["id"]),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO cloud_telemetry (
                                org_id, timestamp, service_name, resource_id, cost_usd, cpu_pct,
                                query_count, avg_latency_ms, is_injected, data_source
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (org_id, ts_str, svc_name, res_id, round(avg_cost, 2), round(avg_cpu, 1), 120000, 55.0, is_spike, source_badge),
                        )

                conn.execute(
                    """
                    INSERT INTO stream_events (
                        event_id, org_id, timestamp, source, data_source, service,
                        tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                        status_code, sql_query, z_score, triggered_incident_id
                    ) VALUES (?, ?, ?, 'batch_sdk', ?, ?, NULL, NULL, ?, 0.0, 200, ?, 0.0, NULL)
                    """,
                    (
                        f"evt_sdk_{uuid.uuid4().hex[:8]}",
                        org_id,
                        wall_now,
                        source_badge,
                        svc_name,
                        round(avg_cost, 2),
                        f"INFRA cpu={avg_cpu:.1f}% cost=${avg_cost:.2f}/hr",
                    ),
                )

        # 2. Process real API & SQL request logs
        if req.api_logs:
            tenant_groups: dict[str, list] = defaultdict(list)
            for lg in req.api_logs:
                tenant_groups[lg.tenant_id].append(lg)

            for tid, items in tenant_groups.items():
                ten_def = next((t for t in TENANTS if t["tenant_id"] == tid), None)
                t_name = items[0].tenant_name or (ten_def["tenant_name"] if ten_def else tid)
                arr_usd = float(items[0].arr_usd or (ten_def["arr_usd"] if ten_def else 250000.0))
                tier = items[0].tier or (ten_def["tier"] if ten_def else "Enterprise")
                licensed = ten_def["licensed_seats"] if ten_def else 200

                latencies = [float(i.latency_ms) for i in items]
                p95_ms = float(np.percentile(latencies, 95))
                err_cnt = sum(1 for i in items if i.status_code >= 400)
                err_rate_pct = round((err_cnt / max(1, len(items))) * 100.0, 2)
                req_volume = max(len(items) * 250, ten_def["base_requests"] if ten_def else 18000)
                is_anom = 1 if (err_rate_pct >= 2.5 or p95_ms >= 650.0) else 0

                for ts_str in window_ts:
                    existing_ten = conn.execute(
                        "SELECT id FROM tenant_telemetry WHERE org_id = ? AND timestamp = ? AND tenant_id = ?",
                        (org_id, ts_str, tid),
                    ).fetchone()
                    if existing_ten:
                        conn.execute(
                            """
                            UPDATE tenant_telemetry
                            SET tenant_name = ?, arr_usd = ?, tier = ?, error_rate_pct = ?,
                                p95_latency_ms = ?, api_requests = ?, is_injected = ?, data_source = ?
                            WHERE id = ?
                            """,
                            (t_name, arr_usd, tier, err_rate_pct, round(p95_ms, 1), req_volume, is_anom, source_badge, existing_ten["id"]),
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
                                org_id,
                                ts_str,
                                tid,
                                t_name,
                                arr_usd,
                                tier,
                                req_volume,
                                err_rate_pct,
                                round(p95_ms, 1),
                                int(licensed * (0.58 if is_anom else 0.90)),
                                licensed,
                                is_anom,
                                source_badge,
                            ),
                        )

                # Analyze SQL queries & record logs/stream events
                for item in items:
                    item_source: DataSourceBadge = (
                        req.source_label
                        or ("REAL_POSTGRES" if item.sql_query else "REAL_API_STREAM")
                    )
                    if item.sql_query:
                        analyzed = analyze_sql_and_diff(sql_query=item.sql_query, include_code_heuristics=False)
                        for f in analyzed.static_findings:
                            if f.rule_id not in seen_rules:
                                seen_rules.add(f.rule_id)
                                all_findings.append(f)

                    if item.sql_query or item.status_code >= 400 or item.latency_ms >= 600:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO sql_api_logs (
                                log_id, org_id, timestamp, service_name, tenant_id, tenant_name,
                                query_fingerprint, execution_time_ms, rows_scanned,
                                error_code, endpoint, stack_hint, data_source
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                f"log_sdk_{uuid.uuid4().hex[:8]}",
                                org_id,
                                (latest_ts - timedelta(minutes=8)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                item.service,
                                tid,
                                t_name,
                                item.sql_query or f"{item.endpoint} status={item.status_code}",
                                float(item.latency_ms),
                                int(item.rows_scanned),
                                f"HTTP_{item.status_code}" if item.status_code >= 400 else "SLOW_SQL_EXEC",
                                item.endpoint,
                                f"Captured via {item_source} telemetry connector",
                                item_source,
                            ),
                        )

                    conn.execute(
                        """
                        INSERT INTO stream_events (
                            event_id, org_id, timestamp, source, data_source, service,
                            tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                            status_code, sql_query, z_score, triggered_incident_id
                        ) VALUES (?, ?, ?, 'batch_sdk', ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                        """,
                        (
                            f"evt_sdk_{uuid.uuid4().hex[:8]}",
                            org_id,
                            item.timestamp or wall_now,
                            item_source,
                            item.service,
                            tid,
                            t_name,
                            0.0,
                            round(float(item.latency_ms), 1),
                            int(item.status_code),
                            item.sql_query or item.endpoint,
                            round(max(err_rate_pct, p95_ms / 400.0), 2) if is_anom else 0.4,
                        ),
                    )

        # Update connector status rows for this org
        if req.api_logs or req.infra_metrics:
            conn.execute(
                """
                UPDATE connector_status
                SET connected = 1,
                    last_event_at = ?,
                    events_count = events_count + ?,
                    details = ?
                WHERE org_id = ? AND connector_id = 'api_stream'
                """,
                (
                    wall_now,
                    len(req.api_logs) + len(req.infra_metrics),
                    f"Active batch ingest ({len(req.api_logs)} logs, {len(req.infra_metrics)} infra)",
                    org_id,
                ),
            )
        if has_sql:
            conn.execute(
                """
                UPDATE connector_status
                SET connected = 1,
                    last_event_at = ?,
                    events_count = events_count + ?,
                    details = 'PostgreSQL query fingerprints & row scans streaming'
                WHERE org_id = ? AND connector_id = 'postgres'
                """,
                (wall_now, sum(1 for i in req.api_logs if i.sql_query), org_id),
            )

    return len(req.api_logs), len(req.infra_metrics), source_badge, all_findings
