from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "margin_radar.db"
VERCEL_TMP_DB_PATH = Path("/tmp/margin_radar.db")


def is_vercel_runtime() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


def get_db_path() -> str:
    explicit = os.environ.get("MARGIN_RADAR_DB_PATH")
    if explicit:
        return explicit
    if is_vercel_runtime() or not os.access(DEFAULT_DB_PATH.parent, os.W_OK):
        return str(VERCEL_TMP_DB_PATH)
    return str(DEFAULT_DB_PATH)


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or get_db_path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_default_data_mode() -> str:
    raw = os.environ.get("DEFAULT_MODE", "LIVE_REAL").strip().upper()
    if raw == "DEMO_SANDBOX":
        return "DEMO_SANDBOX"
    return "LIVE_REAL_SOURCES"


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(db_path: str | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cloud_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                service_name TEXT NOT NULL,
                resource_id TEXT NOT NULL,
                cost_usd REAL NOT NULL,
                cpu_pct REAL NOT NULL,
                query_count INTEGER NOT NULL,
                avg_latency_ms REAL NOT NULL,
                is_injected INTEGER NOT NULL DEFAULT 0,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_cloud_ts_svc
                ON cloud_telemetry(service_name, timestamp);

            CREATE TABLE IF NOT EXISTS tenant_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                tenant_name TEXT NOT NULL,
                arr_usd REAL NOT NULL,
                tier TEXT NOT NULL,
                api_requests INTEGER NOT NULL,
                error_rate_pct REAL NOT NULL,
                p95_latency_ms REAL NOT NULL,
                active_seats INTEGER NOT NULL,
                licensed_seats INTEGER NOT NULL,
                is_injected INTEGER NOT NULL DEFAULT 0,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_tenant_ts_id
                ON tenant_telemetry(tenant_id, timestamp);

            CREATE TABLE IF NOT EXISTS deployments (
                commit_sha TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                author TEXT NOT NULL,
                repo TEXT NOT NULL,
                service_name TEXT NOT NULL,
                pr_title TEXT NOT NULL,
                diff_summary TEXT NOT NULL,
                changed_files TEXT NOT NULL,
                code_snippet TEXT NOT NULL,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_deploy_ts_svc
                ON deployments(service_name, timestamp);

            CREATE TABLE IF NOT EXISTS deploy_commits (
                commit_sha TEXT PRIMARY KEY,
                repo TEXT NOT NULL,
                author TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                message TEXT NOT NULL,
                files_changed TEXT NOT NULL,
                diff_text TEXT NOT NULL,
                risk_score INTEGER NOT NULL DEFAULT 0,
                findings_json TEXT NOT NULL DEFAULT '[]',
                html_url TEXT NOT NULL DEFAULT '',
                data_source TEXT NOT NULL DEFAULT 'REAL_GITHUB'
            );

            CREATE TABLE IF NOT EXISTS sql_api_logs (
                log_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                service_name TEXT NOT NULL,
                tenant_id TEXT,
                tenant_name TEXT,
                query_fingerprint TEXT NOT NULL,
                execution_time_ms REAL NOT NULL,
                rows_scanned INTEGER NOT NULL,
                error_code TEXT,
                endpoint TEXT NOT NULL,
                stack_hint TEXT NOT NULL,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_logs_ts_svc
                ON sql_api_logs(service_name, timestamp);

            CREATE TABLE IF NOT EXISTS incident_actions (
                incident_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                remediated_usd REAL NOT NULL DEFAULT 0.0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stream_events (
                event_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                source TEXT NOT NULL,
                service TEXT NOT NULL,
                tenant_id TEXT,
                tenant_name TEXT,
                hourly_cost_usd REAL NOT NULL,
                latency_ms REAL NOT NULL,
                status_code INTEGER NOT NULL,
                sql_query TEXT,
                z_score REAL NOT NULL DEFAULT 0.0,
                triggered_incident_id TEXT,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_stream_events_ts
                ON stream_events(timestamp DESC);

            CREATE TABLE IF NOT EXISTS connector_status (
                connector_id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                data_source TEXT NOT NULL,
                connected INTEGER NOT NULL DEFAULT 0,
                last_event_at TEXT,
                events_count INTEGER NOT NULL DEFAULT 0,
                details TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS monitored_endpoints (
                endpoint_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                service_name TEXT NOT NULL,
                tenant_id TEXT,
                tenant_name TEXT,
                arr_usd REAL NOT NULL DEFAULT 120000.0,
                sla_ms REAL NOT NULL DEFAULT 800.0,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_status_code INTEGER,
                last_latency_ms REAL,
                last_checked_at TEXT,
                last_error TEXT
            );
            """
        )

        # Safe column migrations for existing SQLite files
        for tbl in ("cloud_telemetry", "tenant_telemetry", "deployments", "sql_api_logs", "stream_events"):
            _ensure_column(conn, tbl, "data_source", "TEXT NOT NULL DEFAULT 'SANDBOX_SIM'")

        # Normalize any legacy space-separated source labels in SQLite
        for tbl in ("cloud_telemetry", "tenant_telemetry", "deployments", "deploy_commits", "sql_api_logs", "stream_events", "connector_status"):
            conn.execute(f"UPDATE {tbl} SET data_source = REPLACE(data_source, ' ', '_') WHERE data_source LIKE '% %'")

        # Ensure default connector rows exist
        conn.executemany(
            """
            INSERT OR IGNORE INTO connector_status (
                connector_id, label, data_source, connected, last_event_at, events_count, details
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("github", "GitHub Live Poller", "REAL_GITHUB", 0, None, 0, "Awaiting repo connect or push webhook"),
                ("api_stream", "Application Telemetry SDK", "REAL_API_STREAM", 0, None, 0, "POST /api/v1/ingest/batch"),
                ("postgres", "PostgreSQL pg_stat_statements", "REAL_POSTGRES", 0, None, 0, "Awaiting PostgreSQL connection"),
                ("endpoint_monitor", "Live Endpoint & SLA Probe", "REAL_API_STREAM", 0, None, 0, "Awaiting monitored URLs"),
            ],
        )
        default_org = os.environ.get("DEFAULT_ORG_NAME", "Your Organization").strip() or "Your Organization"
        default_env = os.environ.get("DEFAULT_ENVIRONMENT", "production").strip() or "production"
        default_api_key = os.environ.get("MARGIN_RADAR_API_KEY", "").strip()
        default_key_hash = hashlib.sha256(default_api_key.encode("utf-8")).hexdigest() if default_api_key else ""
        default_key_preview = (
            f"{default_api_key[:10]}...{default_api_key[-4:]}"
            if len(default_api_key) > 12
            else ("***" if default_api_key else "")
        )
        conn.executemany(
            "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
            [
                ("data_mode", get_default_data_mode()),
                ("org_name", default_org),
                ("environment", default_env),
                ("ingest_api_key_hash", default_key_hash),
                ("ingest_api_key_preview", default_key_preview),
                ("enforce_ingest_key", "1" if default_api_key else "0"),
                ("admin_passcode_hash", ""),
            ],
        )
        # Migrate any legacy plaintext ingest_api_key to SHA-256 hash and clear plaintext
        legacy_row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'ingest_api_key'"
        ).fetchone()
        if legacy_row and str(legacy_row["value"]).strip():
            raw_legacy = str(legacy_row["value"]).strip()
            legacy_hash = hashlib.sha256(raw_legacy.encode("utf-8")).hexdigest()
            legacy_prev = f"{raw_legacy[:10]}...{raw_legacy[-4:]}" if len(raw_legacy) > 12 else "***"
            conn.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('ingest_api_key_hash', ?)",
                (legacy_hash,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('ingest_api_key_preview', ?)",
                (legacy_prev,),
            )
            conn.execute("DELETE FROM app_settings WHERE key = 'ingest_api_key'")


def clear_all_data(db_path: str | None = None, include_endpoints: bool = False) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            DELETE FROM cloud_telemetry;
            DELETE FROM tenant_telemetry;
            DELETE FROM deployments;
            DELETE FROM deploy_commits;
            DELETE FROM sql_api_logs;
            DELETE FROM incident_actions;
            DELETE FROM stream_events;
            UPDATE connector_status SET connected = 0, last_event_at = NULL, events_count = 0;
            """
        )
        if include_endpoints:
            conn.execute("DELETE FROM monitored_endpoints")
