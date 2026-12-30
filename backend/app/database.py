from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "margin_radar.db"
VERCEL_TMP_DB_PATH = Path("/tmp/margin_radar.db")
DEFAULT_ORG_ID = "org_default"

_CURRENT_ORG_ID: ContextVar[str] = ContextVar("current_org_id", default=DEFAULT_ORG_ID)
_PG_INITIALIZED_URLS: set[str] = set()

_UPSERT_PK_MAP: dict[str, tuple[str, ...]] = {
    "deployments": ("org_id", "commit_sha"),
    "deploy_commits": ("org_id", "commit_sha"),
    "sql_api_logs": ("log_id",),
    "stream_events": ("event_id",),
    "app_settings": ("key",),
    "organizations": ("org_id",),
    "users": ("user_id",),
    "incident_actions": ("org_id", "incident_id"),
    "connector_status": ("org_id", "connector_id"),
    "monitored_endpoints": ("endpoint_id",),
    "org_github_connectors": ("org_id",),
}


def get_current_org_id() -> str:
    return _CURRENT_ORG_ID.get() or DEFAULT_ORG_ID


def set_current_org_id(org_id: str) -> Token[str]:
    return _CURRENT_ORG_ID.set((org_id or DEFAULT_ORG_ID).strip() or DEFAULT_ORG_ID)


def reset_current_org_id(token: Token[str]) -> None:
    _CURRENT_ORG_ID.reset(token)


def is_vercel_runtime() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


def get_database_url(db_path: str | None = None) -> Optional[str]:
    """
    Returns PostgreSQL DSN when configured (Neon / Supabase / Vercel Postgres),
    or None when running on SQLite. Explicit `db_path` (used by tests) forces SQLite.
    """
    if db_path is not None:
        return None
    for env_name in ("MARGIN_RADAR_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL"):
        raw = os.environ.get(env_name, "").strip()
        if raw.startswith("postgres://"):
            return "postgresql://" + raw[len("postgres://"):]
        if raw.startswith("postgresql://"):
            return raw
    return None


def is_postgres_active(db_path: str | None = None) -> bool:
    return get_database_url(db_path) is not None


def get_db_path() -> str:
    explicit = os.environ.get("MARGIN_RADAR_DB_PATH")
    if explicit:
        return explicit
    if is_vercel_runtime() or not os.access(DEFAULT_DB_PATH.parent, os.W_OK):
        return str(VERCEL_TMP_DB_PATH)
    return str(DEFAULT_DB_PATH)


def _rewrite_qmarks_and_percents(sql: str, has_params: bool) -> str:
    """Rewrites SQLite `?` placeholders to `%s` outside quotes and escapes literal `%`."""
    out: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'" and not in_double:
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("''")
                i += 2
                continue
            in_single = not in_single
            out.append(ch)
        elif ch == '"' and not in_single:
            if in_double and i + 1 < n and sql[i + 1] == '"':
                out.append('""')
                i += 2
                continue
            in_double = not in_double
            out.append(ch)
        elif ch == "?" and not in_single and not in_double:
            out.append("%s")
        elif ch == "%" and has_params:
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def translate_sql_for_postgres(sql: str, has_params: bool = False) -> str:
    """
    Translates portable MarginRadar SQLite queries (`?`, `INSERT OR IGNORE`,
    `INSERT OR REPLACE`) into valid PostgreSQL syntax for psycopg3.
    """
    stmt = sql.strip().rstrip(";").strip()
    if not stmt:
        return stmt

    upper = stmt.upper()
    if upper.startswith("INSERT OR IGNORE INTO"):
        stmt = "INSERT INTO" + stmt[len("INSERT OR IGNORE INTO"):] + " ON CONFLICT DO NOTHING"
    elif upper.startswith("INSERT OR REPLACE INTO"):
        m = re.match(
            r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+([a-zA-Z0-9_]+)\s*\(([^)]+)\)\s*VALUES\s*(.+)$",
            stmt,
            re.DOTALL | re.IGNORECASE,
        )
        if m:
            table = m.group(1).strip()
            cols_raw = m.group(2)
            values_part = m.group(3).strip()
            col_names = [c.strip() for c in cols_raw.split(",") if c.strip()]
            pk_cols = _UPSERT_PK_MAP.get(table.lower(), ())
            non_pk = [c for c in col_names if c not in pk_cols]
            if pk_cols and non_pk:
                updates = ", ".join(f"{c} = excluded.{c}" for c in non_pk)
                conflict_clause = f"ON CONFLICT ({', '.join(pk_cols)}) DO UPDATE SET {updates}"
            elif pk_cols:
                conflict_clause = f"ON CONFLICT ({', '.join(pk_cols)}) DO NOTHING"
            else:
                conflict_clause = "ON CONFLICT DO NOTHING"
            stmt = f"INSERT INTO {table} ({cols_raw}) VALUES {values_part} {conflict_clause}"

    return _rewrite_qmarks_and_percents(stmt, has_params=has_params)


def _split_sql_statements(script: str) -> list[str]:
    stmts: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if ch == "'" and not in_double:
            if in_single and i + 1 < n and script[i + 1] == "'":
                buf.append("''")
                i += 2
                continue
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            if in_double and i + 1 < n and script[i + 1] == '"':
                buf.append('""')
                i += 2
                continue
            in_double = not in_double
            buf.append(ch)
        elif ch == ";" and not in_single and not in_double:
            part = "".join(buf).strip()
            if part:
                stmts.append(part)
            buf.clear()
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class _TuplePostgresCursorWrapper:
    """DB-API 2.0 tuple-returning cursor wrapper for pandas.read_sql_query."""

    def __init__(self, raw_conn: Any) -> None:
        self._cur = raw_conn.cursor(row_factory=None)

    @property
    def description(self) -> Any:
        return self._cur.description

    def execute(self, sql: str, params: Any = None) -> "_TuplePostgresCursorWrapper":
        has_p = params is not None and (not isinstance(params, (list, tuple)) or len(params) > 0)
        translated = translate_sql_for_postgres(sql, has_params=has_p)
        if has_p:
            self._cur.execute(translated, params)
        else:
            self._cur.execute(translated)
        return self

    def fetchone(self) -> Any:
        return self._cur.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cur.fetchall()

    def fetchmany(self, size: int | None = None) -> list[Any]:
        return self._cur.fetchmany(size) if size is not None else self._cur.fetchmany()

    def close(self) -> None:
        self._cur.close()


class PostgresConnectionWrapper:
    """Wraps psycopg connection to match sqlite3 Connection/Row API cleanly."""

    is_postgres = True

    def __init__(self, raw_conn: Any) -> None:
        self._raw = raw_conn

    def execute(self, sql: str, params: Any = None) -> Any:
        has_p = params is not None and (not isinstance(params, (list, tuple)) or len(params) > 0)
        translated = translate_sql_for_postgres(sql, has_params=has_p)
        if has_p:
            return self._raw.execute(translated, params)
        return self._raw.execute(translated)

    def executemany(self, sql: str, seq_of_params: Any) -> None:
        translated = translate_sql_for_postgres(sql, has_params=True)
        with self._raw.cursor() as cur:
            cur.executemany(translated, seq_of_params)

    def executescript(self, script: str) -> None:
        for stmt in _split_sql_statements(script):
            self.execute(stmt)

    def cursor(self) -> _TuplePostgresCursorWrapper:
        return _TuplePostgresCursorWrapper(self._raw)

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        self._raw.close()


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[Any]:
    pg_url = get_database_url(db_path)
    if pg_url:
        import psycopg
        from psycopg.rows import dict_row

        raw_conn = psycopg.connect(pg_url, connect_timeout=10, row_factory=dict_row)
        conn = PostgresConnectionWrapper(raw_conn)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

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


def _ensure_column(conn: Any, table: str, column: str, definition: str) -> None:
    if getattr(conn, "is_postgres", False):
        rows = conn.execute(
            "SELECT column_name AS name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ?",
            (table,),
        ).fetchall()
        cols = {row["name"] for row in rows}
    else:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _table_has_column(conn: Any, table: str, column: str) -> bool:
    if getattr(conn, "is_postgres", False):
        rows = conn.execute(
            "SELECT column_name AS name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ?",
            (table,),
        ).fetchall()
        cols = {row["name"] for row in rows}
    else:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    return column in cols


def ensure_org_connectors(conn: Any, org_id: str) -> None:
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


def _build_ddl_script(is_postgres: bool) -> str:
    pk_id = "BIGSERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    fp_type = "DOUBLE PRECISION" if is_postgres else "REAL"
    return f"""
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
                id {pk_id},
                org_id TEXT NOT NULL DEFAULT 'org_default',
                timestamp TEXT NOT NULL,
                service_name TEXT NOT NULL,
                resource_id TEXT NOT NULL,
                cost_usd {fp_type} NOT NULL,
                cpu_pct {fp_type} NOT NULL,
                query_count INTEGER NOT NULL,
                avg_latency_ms {fp_type} NOT NULL,
                is_injected INTEGER NOT NULL DEFAULT 0,
                data_source TEXT NOT NULL DEFAULT 'SANDBOX_SIM'
            );
            CREATE INDEX IF NOT EXISTS idx_cloud_ts_svc
                ON cloud_telemetry(service_name, timestamp);

            CREATE TABLE IF NOT EXISTS tenant_telemetry (
                id {pk_id},
                org_id TEXT NOT NULL DEFAULT 'org_default',
                timestamp TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                tenant_name TEXT NOT NULL,
                arr_usd {fp_type} NOT NULL,
                tier TEXT NOT NULL,
                api_requests INTEGER NOT NULL,
                error_rate_pct {fp_type} NOT NULL,
                p95_latency_ms {fp_type} NOT NULL,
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
                execution_time_ms {fp_type} NOT NULL,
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
                remediated_usd {fp_type} NOT NULL DEFAULT 0.0,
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
                hourly_cost_usd {fp_type} NOT NULL,
                latency_ms {fp_type} NOT NULL,
                status_code INTEGER NOT NULL,
                sql_query TEXT,
                z_score {fp_type} NOT NULL DEFAULT 0.0,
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
                arr_usd {fp_type} NOT NULL DEFAULT 120000.0,
                sla_ms {fp_type} NOT NULL DEFAULT 800.0,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_status_code INTEGER,
                last_latency_ms {fp_type},
                last_checked_at TEXT,
                last_error TEXT
            );

            CREATE TABLE IF NOT EXISTS org_github_connectors (
                org_id TEXT PRIMARY KEY,
                repo TEXT NOT NULL,
                target_service TEXT NOT NULL DEFAULT 'aws-rds-prod',
                poll_interval_sec INTEGER NOT NULL DEFAULT 30,
                connected INTEGER NOT NULL DEFAULT 1,
                last_seen_sha TEXT,
                commits_synced_total INTEGER NOT NULL DEFAULT 0,
                last_poll_at TEXT,
                last_error TEXT,
                updated_at TEXT NOT NULL
            );
            """


def init_db(db_path: str | None = None, *, force: bool = False) -> None:
    pg_url = get_database_url(db_path)
    if pg_url and not force and pg_url in _PG_INITIALIZED_URLS:
        return

    with get_connection(db_path) as conn:
        pg_active = getattr(conn, "is_postgres", False)
        conn.executescript(_build_ddl_script(pg_active))

        # Safe migrations for pre-existing single-org SQLite files
        if not pg_active:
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

    if pg_url:
        _PG_INITIALIZED_URLS.add(pg_url)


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
            conn.execute("DELETE FROM org_github_connectors WHERE org_id = ?", (target_org,))
