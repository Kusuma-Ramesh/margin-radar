from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "margin_radar.db"
VERCEL_TMP_DB_PATH = Path("/tmp/margin_radar.db")
DEFAULT_ORG_ID = "org_default"

_CURRENT_ORG_ID: ContextVar[str] = ContextVar("current_org_id", default=DEFAULT_ORG_ID)


def get_current_org_id() -> str:
    return _CURRENT_ORG_ID.get() or DEFAULT_ORG_ID


def set_current_org_id(org_id: str) -> Token[str]:
    return _CURRENT_ORG_ID.set((org_id or DEFAULT_ORG_ID).strip() or DEFAULT_ORG_ID)


def reset_current_org_id(token: Token[str]) -> None:
    _CURRENT_ORG_ID.reset(token)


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


def _table_has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    return column in cols


def ensure_org_connectors(conn: sqlite3.Connection, org_id: str) -> None:
    conn.executemany(
        """
        INSERT OR IGNORE INTO connector_status (
            org_id, connector_id, label, data_source, connected, last_event_at, events_count, details
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (org_id, "github", "GitHub Live Poller", "REAL_GITHUB", 0, None, 0, "Awaiting repo connect or push webhook"),
            (org_id, "api_stream", "Application Telemetry SDK", "REAL_API_STREAM", 0, None, 0, "POST /api/v1/ingest/batch"),
            (org_id, "postgres", "PostgreSQL pg_stat_statements", "REAL_POSTGRES", 0, None, 0, "Awaiting PostgreSQL connection"),
            (org_id, "endpoint_monitor", "Live Endpoint & SLA Probe", "REAL_API_STREAM", 0, None, 0, "Awaiting monitored URLs"),
        ],
    )


def init_db(db_path: str | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS organizations (
                org_id TEXT PRIMARY KEY,
                org_name TEXT NOT NULL,
                environment TEXT NOT NULL DEFAULT 'production',
                data_mode TEXT NOT NULL DEFAULT 'LIVE_REAL_SOURCES',
                ingest_api_key_hash TEXT NOT NULL DEFAULT '',
                ingest_api_key_preview TEXT NOT NULL DEFAULT '',
                enforce_ingest_key INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                org_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'owner',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_users_org
                ON users(org_id);

            CREATE TABLE IF NOT EXISTS cloud_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                org_id TEXT NOT NULL DEFAULT 'org_default',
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
                org_id TEXT NOT NULL DEFAULT 'org_default',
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
                org_id TEXT NOT NULL DEFAULT 'org_default',
                commit_sha TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                author TEXT NOT NULL,
                repo TEXT NOT NULL,
                service_name TEXT NOT NULL,
                pr_title TEXT NOT NULL,
                diff_summary TEXT NOT NULL,
                changed_files TEXT NOT NULL,
                code_snippet TEXT NOT NULL,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM',
                PRIMARY KEY (org_id, commit_sha)
            );
            CREATE INDEX IF NOT EXISTS idx_deploy_ts_svc
                ON deployments(service_name, timestamp);

            CREATE TABLE IF NOT EXISTS deploy_commits (
                org_id TEXT NOT NULL DEFAULT 'org_default',
                commit_sha TEXT NOT NULL,
                repo TEXT NOT NULL,
                author TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                message TEXT NOT NULL,
                files_changed TEXT NOT NULL,
                diff_text TEXT NOT NULL,
                risk_score INTEGER NOT NULL DEFAULT 0,
                findings_json TEXT NOT NULL DEFAULT '[]',
                html_url TEXT NOT NULL DEFAULT '',
                data_source TEXT NOT NULL DEFAULT 'REAL_GITHUB',
                PRIMARY KEY (org_id, commit_sha)
            );

            CREATE TABLE IF NOT EXISTS sql_api_logs (
                log_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL DEFAULT 'org_default',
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
                org_id TEXT NOT NULL DEFAULT 'org_default',
                incident_id TEXT NOT NULL,
                status TEXT NOT NULL,
                remediated_usd REAL NOT NULL DEFAULT 0.0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (org_id, incident_id)
            );

            CREATE TABLE IF NOT EXISTS stream_events (
                event_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL DEFAULT 'org_default',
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
                org_id TEXT NOT NULL DEFAULT 'org_default',
                connector_id TEXT NOT NULL,
                label TEXT NOT NULL,
                data_source TEXT NOT NULL,
                connected INTEGER NOT NULL DEFAULT 0,
                last_event_at TEXT,
                events_count INTEGER NOT NULL DEFAULT 0,
                details TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (org_id, connector_id)
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS monitored_endpoints (
                endpoint_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL DEFAULT 'org_default',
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

        # Safe migrations for pre-existing single-org SQLite files
        for tbl in ("cloud_telemetry", "tenant_telemetry", "sql_api_logs", "stream_events", "monitored_endpoints"):
            _ensure_column(conn, tbl, "org_id", "TEXT NOT NULL DEFAULT 'org_default'")

        if not _table_has_column(conn, "deployments", "org_id"):
            conn.executescript(
                """
                ALTER TABLE deployments RENAME TO _deployments_legacy;
                CREATE TABLE deployments (
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    commit_sha TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    author TEXT NOT NULL,
                    repo TEXT NOT NULL,
                    service_name TEXT NOT NULL,
                    pr_title TEXT NOT NULL,
                    diff_summary TEXT NOT NULL,
                    changed_files TEXT NOT NULL,
                    code_snippet TEXT NOT NULL,
                    data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM',
                    PRIMARY KEY (org_id, commit_sha)
                );
                INSERT INTO deployments (org_id, commit_sha, timestamp, author, repo, service_name, pr_title, diff_summary, changed_files, code_snippet, data_source)
                SELECT 'org_default', commit_sha, timestamp, author, repo, service_name, pr_title, diff_summary, changed_files, code_snippet, COALESCE(data_source, 'SANDBOX_SIM') FROM _deployments_legacy;
                DROP TABLE _deployments_legacy;
                CREATE INDEX IF NOT EXISTS idx_deploy_ts_svc ON deployments(service_name, timestamp);
                """
            )

        if not _table_has_column(conn, "deploy_commits", "org_id"):
            conn.executescript(
                """
                ALTER TABLE deploy_commits RENAME TO _deploy_commits_legacy;
                CREATE TABLE deploy_commits (
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    commit_sha TEXT NOT NULL,
                    repo TEXT NOT NULL,
                    author TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    message TEXT NOT NULL,
                    files_changed TEXT NOT NULL,
                    diff_text TEXT NOT NULL,
                    risk_score INTEGER NOT NULL DEFAULT 0,
                    findings_json TEXT NOT NULL DEFAULT '[]',
                    html_url TEXT NOT NULL DEFAULT '',
                    data_source TEXT NOT NULL DEFAULT 'REAL_GITHUB',
                    PRIMARY KEY (org_id, commit_sha)
                );
                INSERT INTO deploy_commits (org_id, commit_sha, repo, author, timestamp, message, files_changed, diff_text, risk_score, findings_json, html_url, data_source)
                SELECT 'org_default', commit_sha, repo, author, timestamp, message, files_changed, diff_text, risk_score, findings_json, html_url, COALESCE(data_source, 'REAL_GITHUB') FROM _deploy_commits_legacy;
                DROP TABLE _deploy_commits_legacy;
                """
            )

        if not _table_has_column(conn, "incident_actions", "org_id"):
            conn.executescript(
                """
                ALTER TABLE incident_actions RENAME TO _incident_actions_legacy;
                CREATE TABLE incident_actions (
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    incident_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    remediated_usd REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (org_id, incident_id)
                );
                INSERT INTO incident_actions (org_id, incident_id, status, remediated_usd, updated_at)
                SELECT 'org_default', incident_id, status, remediated_usd, updated_at FROM _incident_actions_legacy;
                DROP TABLE _incident_actions_legacy;
                """
            )

        if not _table_has_column(conn, "connector_status", "org_id"):
            conn.executescript(
                """
                ALTER TABLE connector_status RENAME TO _connector_status_legacy;
                CREATE TABLE connector_status (
                    org_id TEXT NOT NULL DEFAULT 'org_default',
                    connector_id TEXT NOT NULL,
                    label TEXT NOT NULL,
                    data_source TEXT NOT NULL,
                    connected INTEGER NOT NULL DEFAULT 0,
                    last_event_at TEXT,
                    events_count INTEGER NOT NULL DEFAULT 0,
                    details TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (org_id, connector_id)
                );
                INSERT INTO connector_status (org_id, connector_id, label, data_source, connected, last_event_at, events_count, details)
                SELECT 'org_default', connector_id, label, data_source, connected, last_event_at, events_count, details FROM _connector_status_legacy;
                DROP TABLE _connector_status_legacy;
                """
            )

        for tbl in ("cloud_telemetry", "tenant_telemetry", "deployments", "sql_api_logs", "stream_events"):
            _ensure_column(conn, tbl, "data_source", "TEXT NOT NULL DEFAULT 'SANDBOX_SIM'")

        for tbl in ("cloud_telemetry", "tenant_telemetry", "deployments", "deploy_commits", "sql_api_logs", "stream_events", "connector_status"):
            conn.execute(f"UPDATE {tbl} SET data_source = REPLACE(data_source, ' ', '_') WHERE data_source LIKE '% %'")

        default_org = os.environ.get("DEFAULT_ORG_NAME", "Your Organization").strip() or "Your Organization"
        default_env = os.environ.get("DEFAULT_ENVIRONMENT", "production").strip() or "production"
        default_api_key = os.environ.get("MARGIN_RADAR_API_KEY", "").strip()
        default_key_hash = hashlib.sha256(default_api_key.encode("utf-8")).hexdigest() if default_api_key else ""
        default_key_preview = (
            f"{default_api_key[:10]}...{default_api_key[-4:]}"
            if len(default_api_key) > 12
            else ("***" if default_api_key else "")
        )
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            """
            INSERT OR IGNORE INTO organizations (
                org_id, org_name, environment, data_mode,
                ingest_api_key_hash, ingest_api_key_preview, enforce_ingest_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                DEFAULT_ORG_ID,
                default_org,
                default_env,
                get_default_data_mode(),
                default_key_hash,
                default_key_preview,
                1 if default_api_key else 0,
                now_iso,
            ),
        )
        ensure_org_connectors(conn, DEFAULT_ORG_ID)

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


def clear_all_data(
    db_path: str | None = None,
    include_endpoints: bool = False,
    org_id: str | None = None,
) -> None:
    target_org = org_id or get_current_org_id()
    with get_connection(db_path) as conn:
        for tbl in (
            "cloud_telemetry",
            "tenant_telemetry",
            "deployments",
            "deploy_commits",
            "sql_api_logs",
            "incident_actions",
            "stream_events",
        ):
            conn.execute(f"DELETE FROM {tbl} WHERE org_id = ?", (target_org,))
        conn.execute(
            "UPDATE connector_status SET connected = 0, last_event_at = NULL, events_count = 0 WHERE org_id = ?",
            (target_org,),
        )
        if include_endpoints:
            conn.execute("DELETE FROM monitored_endpoints WHERE org_id = ?", (target_org,))
