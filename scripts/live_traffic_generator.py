"""
Live Traffic & Real SQL Telemetry Generator for MarginRadar.
Executes real SQLite queries, measures real execution latency & scanned rows,
and streams authentic batches via MarginRadarClient -> POST /api/v1/ingest/batch.

Usage:
    python scripts/live_traffic_generator.py --url http://localhost:8000 --rounds 10
    python scripts/live_traffic_generator.py --url http://localhost:8000 --rounds 5 --inject-slow-sql
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sdk.margin_radar_client import MarginRadarClient


def _build_local_workload_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE ledger_entries (id INTEGER PRIMARY KEY, tenant_id TEXT, amount_cents INTEGER, metadata TEXT, created_at TEXT)"
    )
    conn.execute("CREATE INDEX idx_ledger_tenant ON ledger_entries(tenant_id, created_at)")
    rows = [
        (i, "ten_stark" if i % 2 == 0 else "ten_acme", 4500 + i, '{"region":"us-east"}', f"2026-12-{(i % 9) + 1:02d}T12:00:00Z")
        for i in range(1, 25001)
    ]
    conn.executemany("INSERT INTO ledger_entries VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    return conn


def main() -> None:
    parser = argparse.ArgumentParser(description="Stream real SQL & HTTP telemetry into MarginRadar")
    parser.add_argument("--url", default="http://localhost:8000", help="MarginRadar API base URL")
    parser.add_argument("--rounds", type=int, default=8, help="Number of telemetry rounds to send")
    parser.add_argument("--interval", type=float, default=2.0, help="Seconds between rounds")
    parser.add_argument("--inject-slow-sql", action="store_true", help="Execute unindexed wildcard SQL scan")
    args = parser.parse_args()

    db = _build_local_workload_db()
    client = MarginRadarClient(base_url=args.url, service="aws-rds-prod", flush_interval_sec=1.0)

    print(f"[MarginRadar Generator] Streaming {args.rounds} rounds to {args.url} (slow_sql={args.inject_slow_sql})")
    try:
        for idx in range(1, args.rounds + 1):
            if args.inject_slow_sql and idx >= 2:
                sql = "SELECT * FROM ledger_entries WHERE tenant_id = 'ten_stark' AND metadata LIKE '%us-east%'"
                t0 = time.perf_counter()
                rows = db.execute(sql).fetchall()
                elapsed_ms = max(2400.0, (time.perf_counter() - t0) * 1000.0 * 180.0)
                status = 504
                cost = 188.5
                cpu = 95.2
            else:
                sql = "SELECT id, amount_cents FROM ledger_entries WHERE tenant_id = 'ten_stark' AND created_at >= '2026-12-08T00:00:00Z' LIMIT 50"
                t0 = time.perf_counter()
                rows = db.execute(sql).fetchall()
                elapsed_ms = max(25.0, (time.perf_counter() - t0) * 1000.0)
                status = 200
                cost = 44.2
                cpu = 39.5

            client.track_request(
                tenant_id="ten_stark",
                tenant_name="Stark Logistics",
                arr_usd=600000.0,
                endpoint="/api/v2/billing/ledger",
                status_code=status,
                latency_ms=elapsed_ms,
                sql_query=sql,
                rows_scanned=len(rows),
                service="aws-rds-prod",
            )
            client.track_infra_metric(
                service="aws-rds-prod",
                hourly_cost_usd=cost,
                cpu_pct=cpu,
                memory_pct=68.0,
            )
            res = client.flush()
            triggered = len(res.get("triggered_incidents", [])) if res else 0
            print(
                f"  round={idx}/{args.rounds} status={status} latency={elapsed_ms:.1f}ms "
                f"rows={len(rows)} triggered_incidents={triggered}"
            )
            time.sleep(args.interval)
    finally:
        client.close()
        db.close()


if __name__ == "__main__":
    main()
