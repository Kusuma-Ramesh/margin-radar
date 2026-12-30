from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.connectors.github_connector import (
    filter_new_commits_since,
    parse_github_push_payload_sync,
    persist_real_github_commits,
    verify_github_signature,
)
from app.connectors.postgres_collector import (
    evaluate_pg_stat_rows,
    mask_postgres_url,
)
from app.database import init_db
from app.detector import detect_and_correlate
from app.github_scanner import normalize_github_repo
from app.main import (
    _execute_real_db_probe,
    analyze_payload,
    app,
    benchmark_endpoint,
    get_dashboard,
    get_overview,
    get_stream_events,
    health_check,
    ingest_batch_telemetry,
    ingest_csv_logs,
    ingest_telemetry,
    reset_environment,
    simulate_incident,
    switch_data_mode,
    toggle_stream,
    update_incident_action,
)
from app.schemas import (
    ActionUpdateRequest,
    AnalyzeRequest,
    ApiRequestLogItem,
    BatchIngestRequest,
    CsvIngestRequest,
    DataModeRequest,
    GitHubCommitFinding,
    InfraMetricItem,
    IngestPayload,
    SimulateRequest,
    StreamToggleRequest,
)
from app.simulator import emit_live_tick, inject_live_scenario, seed_telemetry
from app.sql_analyzer import analyze_sql_and_diff
from app.synthesizer import clear_synthesis_cache, synthesize_remediation


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_file = str(tmp_path / "test_margin_radar.db")
    monkeypatch.setenv("MARGIN_RADAR_DB_PATH", db_file)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    clear_synthesis_cache()
    init_db(db_file)
    return db_file


def test_clean_baseline_produces_zero_false_positives(temp_db: str) -> None:
    anchor = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    seed_telemetry(
        db_path=temp_db,
        end_time=anchor,
        hours=336,
        include_default_incidents=False,
        seed=42,
    )
    incidents, _, _, _ = detect_and_correlate(temp_db)
    assert incidents == []


def test_default_seeded_incidents_detect_all_three_categories(temp_db: str) -> None:
    anchor = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    seed_telemetry(
        db_path=temp_db,
        end_time=anchor,
        hours=336,
        include_default_incidents=True,
        seed=42,
    )
    incidents, _, _, _ = detect_and_correlate(temp_db)
    categories = {inc.category for inc in incidents}
    assert {"dual_impact", "cloud_leak", "churn_risk"}.issubset(categories)

    dual = next(inc for inc in incidents if inc.category == "dual_impact")
    assert dual.service_name == "aws-rds-prod"
    assert dual.evidence.correlated_deployment is not None
    assert dual.evidence.correlated_deployment.commit_sha == "c94a18e"
    assert len(dual.evidence.sql_api_logs) >= 1
    assert dual.total_exposure_usd == pytest.approx(dual.projected_30d_burn + dual.arr_at_risk, abs=0.01)


def test_unindexed_sql_injection_math_and_root_cause_correlation(temp_db: str) -> None:
    anchor = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    seed_telemetry(
        db_path=temp_db,
        end_time=anchor,
        hours=336,
        include_default_incidents=False,
        seed=42,
    )
    inject_live_scenario(
        scenario="unindexed_sql_deploy",
        db_path=temp_db,
        target_tenant_id="ten_stark",
        severity_multiplier=1.0,
    )

    incidents, _, _, _ = detect_and_correlate(temp_db)
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc.category == "dual_impact"
    assert inc.service_name == "aws-rds-prod"
    assert inc.cloud_signals[0].z_score >= 2.8
    # Verify exact deterministic 30-day burn formula
    cs = inc.cloud_signals[0]
    assert cs.projected_30d_burn == pytest.approx(cs.excess_hourly_cost * 24.0 * 30.0, abs=10.0)
    assert inc.projected_30d_burn > 70000.0
    assert inc.tenant_signals[0].tenant_id == "ten_stark"
    assert inc.arr_at_risk > 100000.0
    assert inc.evidence.correlated_deployment is not None
    assert inc.evidence.correlated_deployment.commit_sha.startswith("sql")
    assert 0.0 <= inc.evidence.correlated_deployment.temporal_delta_minutes <= 180.0
    assert any("audit_events" in lg.query_fingerprint for lg in inc.evidence.sql_api_logs)

    remediation = synthesize_remediation(inc)
    assert remediation.synthesis_mode == "deterministic_fallback"
    assert "audit_events" in remediation.fix_diff
    assert remediation.csm_outreach is not None
    assert remediation.csm_outreach.recipient_tenant == "Stark Logistics"


def test_rogue_autoscaler_and_webhook_stall_isolated_detection(temp_db: str) -> None:
    anchor = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    seed_telemetry(
        db_path=temp_db,
        end_time=anchor,
        hours=336,
        include_default_incidents=False,
        seed=7,
    )
    inject_live_scenario(scenario="s3_egress_leak", db_path=temp_db)
    inject_live_scenario(
        scenario="enterprise_webhook_stall",
        db_path=temp_db,
        target_tenant_id="ten_acme",
    )

    incidents, _, _, _ = detect_and_correlate(temp_db)
    by_cat = {inc.category: inc for inc in incidents}
    assert "cloud_leak" in by_cat
    assert "churn_risk" in by_cat

    s3_inc = by_cat["cloud_leak"]
    assert s3_inc.service_name == "aws-s3-egress"
    assert s3_inc.evidence.correlated_deployment is not None
    assert s3_inc.evidence.correlated_deployment.commit_sha.startswith("s3e")

    churn_inc = by_cat["churn_risk"]
    assert churn_inc.tenant_signals[0].tenant_name == "Acme Corp"
    assert churn_inc.evidence.correlated_deployment is not None
    assert churn_inc.evidence.correlated_deployment.commit_sha.startswith("whk")

    rem_s3 = synthesize_remediation(s3_inc)
    assert "use_vpc_gateway_endpoint" in rem_s3.fix_diff

    rem_churn = synthesize_remediation(churn_inc)
    assert "accepted_algos" in rem_churn.fix_diff
    assert rem_churn.csm_outreach is not None
    assert "Acme Corp" in rem_churn.csm_outreach.body


def test_fastapi_routes_simulate_and_action_lifecycle(temp_db: str) -> None:
    seed_telemetry(db_path=temp_db, include_default_incidents=True)
    switch_data_mode(DataModeRequest(data_mode="DEMO_SANDBOX"))

    # Verify OpenAPI schema & expected routes exist
    openapi = app.openapi()
    assert "/api/health" in openapi["paths"]
    assert "/api/overview" in openapi["paths"]
    assert "/api/dashboard" in openapi["paths"]
    assert "/api/stream/toggle" in openapi["paths"]
    assert "/api/stream/events" in openapi["paths"]
    assert "/api/v1/ingest" in openapi["paths"]
    assert "/api/v1/analyze" in openapi["paths"]
    assert "/api/benchmark/run" in openapi["paths"]
    assert "/api/simulate" in openapi["paths"]
    assert "/api/incidents/{incident_id}/action" in openapi["paths"]
    assert "/api/reset" in openapi["paths"]
    assert "/api/connectors/live-probe" in openapi["paths"]

    health = health_check()
    assert health["status"] == "ok"

    payload = get_overview()
    assert len(payload.timeseries) == 336
    assert payload.kpis.active_incidents_count >= 3
    assert payload.stream_status.interval_seconds == 3
    first_inc = payload.incidents[0]
    assert first_inc.remediation is not None

    # Mark top incident as resolved and confirm Margin Protected increases
    act = update_incident_action(
        first_inc.id,
        ActionUpdateRequest(status="resolved"),
    )
    assert act.margin_protected_usd == pytest.approx(first_inc.total_exposure_usd, abs=0.01)

    # Inject a live scenario via endpoint handler
    sim = simulate_incident(
        SimulateRequest(scenario="rogue_autoscaler_loop", severity_multiplier=1.5)
    )
    assert sim.status == "injected"
    svcs = {inc.service_name for inc in sim.dashboard.incidents}
    assert "aws-eks-workers" in svcs

    # Reset restores seeded state
    rst = reset_environment()
    assert rst.kpis.margin_protected_usd == 0.0


def test_stream_toggle_live_tick_and_webhook_ingest(temp_db: str) -> None:
    anchor = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    seed_telemetry(
        db_path=temp_db,
        end_time=anchor,
        hours=336,
        include_default_incidents=False,
        seed=42,
    )

    t1 = toggle_stream(StreamToggleRequest(enabled=False))
    assert t1.stream_active is False
    t2 = toggle_stream(StreamToggleRequest(enabled=True))
    assert t2.stream_active is True

    # Live simulated ticks are visible when in DEMO_SANDBOX mode
    switch_data_mode(DataModeRequest(data_mode="DEMO_SANDBOX"))
    tick_meta = emit_live_tick(db_path=temp_db, tick_index=0)
    assert tick_meta["event_id"].startswith("evt_")
    events = get_stream_events(limit=10)
    assert len(events) >= 1

    # Static analyzer catches SQL & diff anti-patterns
    analyzed = analyze_payload(
        AnalyzeRequest(
            sql_query="SELECT * FROM ledger_entries WHERE tenant_id = 'ten_acme' AND metadata::text ILIKE '%us%'",
            code_diff="- WHERE created_at >= :since\n+ WHERE DATE_TRUNC('month', created_at) = :m",
        )
    )
    rule_ids = {f.rule_id for f in analyzed.static_findings}
    assert "SELECT_STAR_UNBOUNDED" in rule_ids
    assert "NON_SARGABLE_WILDCARD" in rule_ids
    assert "MISSING_PARTITION_FILTER" in rule_ids
    assert analyzed.risk_score >= 70

    # External webhook ingest immediately triggers incident detection
    ingested = ingest_telemetry(
        IngestPayload(
            service="aws-rds-prod",
            hourly_cost_usd=210.0,
            sql_query="SELECT * FROM ledger_entries WHERE tenant_id = 'ten_stark' AND payload::text ILIKE '%err%'",
            latency_ms=4200.0,
            status_code=504,
            tenant_id="ten_stark",
            commit_sha="wh99a12",
            code_diff="+ WHERE payload::text ILIKE '%err%'",
        )
    )
    assert ingested.status == "ingested"
    assert ingested.z_score_cloud >= 2.8
    assert ingested.z_score_tenant >= 2.8
    assert len(ingested.triggered_incidents) >= 1
    assert ingested.triggered_incidents[0].evidence.correlated_deployment is not None
    assert ingested.triggered_incidents[0].evidence.correlated_deployment.commit_sha == "wh99a12"


def test_benchmark_suite_20_scenarios(temp_db: str) -> None:
    bench = benchmark_endpoint()
    assert bench.total_scenarios == 20
    assert bench.tp == 12
    assert bench.fp == 0
    assert bench.tn == 8
    assert bench.fn == 0
    assert bench.precision == 1.0
    assert bench.recall == 1.0
    assert bench.f1_score == 1.0
    assert bench.attribution_accuracy == 1.0


def test_live_ticks_preserve_incidents_and_kpi_consistency(temp_db: str) -> None:
    seed_telemetry(db_path=temp_db, include_default_incidents=True)
    switch_data_mode(DataModeRequest(data_mode="DEMO_SANDBOX"))
    initial = get_overview()
    assert initial.kpis.active_incidents_count == 3
    assert initial.kpis.at_risk_accounts_count == sum(
        1 for t in initial.tenants if t.status != "healthy"
    )
    assert initial.kpis.arr_at_risk_usd > 0

    # Simulate 25 live ticks: active incidents must NOT decay or drift into future dates
    for i in range(25):
        emit_live_tick(db_path=temp_db, tick_index=i)

    after_ticks = get_overview()
    assert after_ticks.kpis.active_incidents_count == 3
    assert after_ticks.kpis.at_risk_accounts_count == sum(
        1 for t in after_ticks.tenants if t.status != "healthy"
    )
    assert after_ticks.kpis.arr_at_risk_usd == pytest.approx(initial.kpis.arr_at_risk_usd, rel=0.15)

    # Resolve 1 incident and confirm KPI & Health Matrix stay 100% consistent
    top_inc = after_ticks.incidents[0]
    update_incident_action(top_inc.id, ActionUpdateRequest(status="resolved"))
    after_resolve = get_overview()
    assert after_resolve.kpis.active_incidents_count == 2
    assert after_resolve.kpis.at_risk_accounts_count == sum(
        1 for t in after_resolve.tenants if t.status != "healthy"
    )


def test_github_scanner_normalization_heuristics_and_csv_ingest(temp_db: str) -> None:
    seed_telemetry(db_path=temp_db, include_default_incidents=False)

    assert normalize_github_repo("https://github.com/tiangolo/fastapi") == "tiangolo/fastapi"
    assert normalize_github_repo("vercel/next.js") == "vercel/next.js"

    openapi = app.openapi()
    assert "/api/v1/scan-github" in openapi["paths"]
    assert "/api/v1/ingest-csv" in openapi["paths"]

    diff_res = analyze_sql_and_diff(
        code_diff="+ resp = requests.get('https://api.example.com/data')\n+ SELECT * FROM audit_events",
        include_code_heuristics=True,
    )
    rule_ids = {f.rule_id for f in diff_res.static_findings}
    assert "MISSING_HTTP_TIMEOUT" in rule_ids
    assert "SELECT_STAR_UNBOUNDED" in rule_ids

    csv_body = (
        "service,hourly_cost_usd,latency_ms,status_code,tenant_id,sql_query,commit_sha\n"
        "aws-rds-prod,198.5,3900,504,ten_acme,SELECT * FROM ledger_entries WHERE metadata::text ILIKE '%us%',csv881a\n"
    )
    csv_res = ingest_csv_logs(CsvIngestRequest(csv_content=csv_body, filename="prod_logs.csv"))
    assert csv_res.status == "ingested"
    assert csv_res.rows_parsed == 1
    assert len(csv_res.static_findings) >= 2
    assert len(csv_res.triggered_incidents) >= 1


def test_real_github_connector_batch_ingest_and_data_mode_switcher(temp_db: str) -> None:
    seed_telemetry(db_path=temp_db, include_default_incidents=True)

    # 1. Verify OpenAPI routes for new connectors
    openapi = app.openapi()
    assert "/api/webhooks/github" in openapi["paths"]
    assert "/api/connectors/github/sync" in openapi["paths"]
    assert "/api/v1/ingest/batch" in openapi["paths"]
    assert "/api/mode" in openapi["paths"]

    # 2. Verify HMAC-SHA256 webhook signature check
    secret = "super-secret-webhook-key"
    body = b'{"ref":"refs/heads/main"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_github_signature(body, sig, secret) is True
    assert verify_github_signature(body, "sha256=deadbeef", secret) is False

    # 3. Verify GitHub commit diff parser + push webhook handler
    push_payload = {
        "repository": {"full_name": "acme-org/billing-api"},
        "commits": [
            {
                "id": "ab12cd34ef56",
                "author": {"name": "Elena Vance"},
                "timestamp": "2026-12-11T04:00:00Z",
                "message": "feat: export raw ledger rows",
                "added": ["queries/export.py"],
                "modified": [],
                "removed": [],
                "patch": "+ SELECT * FROM ledger_entries WHERE metadata::text ILIKE '%us%'",
            }
        ],
    }
    repo, gh_commits = parse_github_push_payload_sync(push_payload, db_path=temp_db)
    assert repo == "acme-org/billing-api"
    assert len(gh_commits) == 1
    assert gh_commits[0].risk_score >= 60
    assert any(f.rule_id == "NON_SARGABLE_WILDCARD" for f in gh_commits[0].findings)

    # 4. Verify /api/v1/ingest/batch with real API logs + SQL + infra metrics
    batch_res = ingest_batch_telemetry(
        BatchIngestRequest(
            api_logs=[
                ApiRequestLogItem(
                    tenant_id="ten_real_stripe",
                    tenant_name="Stripe Enterprise Demo",
                    arr_usd=720000.0,
                    endpoint="/api/v2/ledger/export",
                    status_code=504,
                    latency_ms=3450.0,
                    sql_query="SELECT * FROM ledger_entries WHERE tenant_id = 'ten_real_stripe' AND payload::text ILIKE '%err%'",
                    rows_scanned=5200000,
                    service="aws-eks-workers",
                )
            ],
            infra_metrics=[
                InfraMetricItem(
                    service="aws-eks-workers",
                    hourly_cost_usd=185.0,
                    cpu_pct=94.0,
                    memory_pct=81.0,
                )
            ],
        )
    )
    assert batch_res.status == "ingested"
    assert batch_res.api_logs_processed == 1
    assert batch_res.infra_metrics_processed == 1
    assert batch_res.data_source == "REAL_POSTGRES"
    assert len(batch_res.static_findings) >= 2
    assert len(batch_res.triggered_incidents) >= 1

    # 5. Verify LIVE_REAL_SOURCES hides SANDBOX_SIM items while preserving REAL_GITHUB & REAL_POSTGRES
    mode_res = switch_data_mode(DataModeRequest(data_mode="LIVE_REAL_SOURCES"))
    assert mode_res.data_mode == "LIVE_REAL_SOURCES"
    live_ov = get_overview()
    assert live_ov.data_mode == "LIVE_REAL_SOURCES"
    assert all(inc.data_source != "SANDBOX_SIM" for inc in live_ov.incidents)
    sources = {inc.data_source for inc in live_ov.incidents}
    assert "REAL_GITHUB" in sources
    assert "REAL_POSTGRES" in sources

    # Switch back to DEMO_SANDBOX
    switch_data_mode(DataModeRequest(data_mode="DEMO_SANDBOX"))
    demo_ov = get_overview()
    assert demo_ov.data_mode == "DEMO_SANDBOX"
    assert any(inc.data_source == "SANDBOX_SIM" for inc in demo_ov.incidents)


def test_postgres_collector_pg_stat_statements_and_github_incremental_filter(temp_db: str) -> None:
    seed_telemetry(db_path=temp_db, include_default_incidents=False)

    # Verify new connector routes are registered
    openapi = app.openapi()
    assert "/api/connectors/postgres/connect" in openapi["paths"]
    assert "/api/connectors/postgres/status" in openapi["paths"]
    assert "/api/connectors/github/connect" in openapi["paths"]
    assert "/api/connectors/github/status" in openapi["paths"]

    # Verify credential masking
    assert mask_postgres_url("postgresql://admin:s3cr3tPass@db.neon.tech:5432/prod") == "postgresql://admin:***@db.neon.tech:5432/prod"

    # Verify GitHub incremental SHA filter
    commits = [{"sha": "ccc3333"}, {"sha": "bbb2222"}, {"sha": "aaa1111"}]
    fresh = filter_new_commits_since(commits, last_seen_sha="bbb2222")
    assert [c["sha"] for c in fresh] == ["ccc3333"]

    # Verify pg_stat_statements baseline -> spike detection feeds REAL_POSTGRES into detector
    baselines: dict = {}
    nominal_rows = [
        {
            "queryid": "991234",
            "query": "SELECT id, amount_cents FROM ledger_entries WHERE tenant_id = $1 AND created_at >= $2 LIMIT 50",
            "calls": 100,
            "mean_exec_time": 12.5,
            "total_exec_time": 1250.0,
            "shared_blks_read": 400,
        }
    ]
    eval1, spikes1 = evaluate_pg_stat_rows(nominal_rows, baselines, target_service="aws-rds-prod", db_path=temp_db)
    assert eval1 == 1
    assert spikes1 == 0

    spike_rows = [
        {
            "queryid": "991234",
            "query": "SELECT * FROM ledger_entries WHERE tenant_id = $1 AND metadata::text ILIKE '%us%'",
            "calls": 260,
            "mean_exec_time": 3420.0,
            "total_exec_time": 889200.0,
            "shared_blks_read": 95400,
        }
    ]
    eval2, spikes2 = evaluate_pg_stat_rows(spike_rows, baselines, target_service="aws-rds-prod", db_path=temp_db)
    assert eval2 == 1
    assert spikes2 == 1

    switch_data_mode(DataModeRequest(data_mode="LIVE_REAL_SOURCES"))
    ov = get_overview()
    pg_incidents = [inc for inc in ov.incidents if inc.data_source == "REAL_POSTGRES"]
    assert len(pg_incidents) >= 1
    assert pg_incidents[0].projected_30d_burn > 0


def test_live_real_default_mode_and_live_probe(temp_db: str) -> None:
    # Default startup mode must be LIVE_REAL_SOURCES with zero fake SANDBOX_SIM incidents
    ov = get_overview()
    assert ov.data_mode == "LIVE_REAL_SOURCES"
    assert ov.incidents == []
    assert ov.recent_stream_events == []

    # Real DB probe measures genuine query execution latency & row counts
    db_ms, rows_scanned, avg_cost = _execute_real_db_probe()
    assert db_ms >= 0.0
    assert rows_scanned > 0
    assert avg_cost > 0.0

    # Manual simulate switches to DEMO_SANDBOX, and reset returns cleanly to LIVE_REAL_SOURCES
    simulate_incident(SimulateRequest(scenario="rogue_autoscaler_loop"))
    demo_ov = get_overview()
    assert demo_ov.data_mode == "DEMO_SANDBOX"
    assert len(demo_ov.incidents) >= 1

    rst_ov = reset_environment()
    assert rst_ov.data_mode == "LIVE_REAL_SOURCES"
    assert rst_ov.incidents == []


def test_vercel_runtime_tmp_db_path_and_entrypoint(monkeypatch) -> None:
    import main as root_main
    from app.database import get_db_path, is_vercel_runtime

    assert root_main.app is app

    monkeypatch.delenv("MARGIN_RADAR_DB_PATH", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert is_vercel_runtime() is True
    assert get_db_path().replace("\\", "/").endswith("/tmp/margin_radar.db")


def test_multi_org_onboarding_isolation_cold_start_and_api_key_auth(temp_db: str) -> None:
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.connectors.endpoint_monitor import register_endpoint, validate_endpoint_url
    from app.database import get_connection
    from app.main import (
        ingest_batch_telemetry,
        reset_org_workspace_sync,
        update_org_config_endpoint,
    )
    from app.schemas import ApiRequestLogItem, BatchIngestRequest, InfraMetricItem, OrgConfigUpdateRequest
    from app.security import verify_ingest_api_key

    # 1. LIVE_REAL_SOURCES must expose zero synthetic Acme/Stark baseline services or tenants
    ov = get_overview()
    assert ov.data_mode == "LIVE_REAL_SOURCES"
    assert ov.services == []
    assert ov.tenants == []
    assert ov.kpis.daily_cloud_burn_usd == 0.0
    assert ov.kpis.net_margin_health_pct == 100.0
    assert ov.org_config.org_name == "Your Organization"

    # 2. Configure custom org profile + API key enforcement (stored hashed in SQLite)
    org_data = update_org_config_endpoint(
        OrgConfigUpdateRequest(
            org_name="Kshani Systems",
            environment="prod-ap-south-1",
            generate_api_key=True,
        )
    )
    assert org_data.org_name == "Kshani Systems"
    assert org_data.environment == "prod-ap-south-1"
    assert org_data.enforce_ingest_key is True
    api_key = org_data.plaintext_api_key
    assert api_key and api_key.startswith("mr_live_")

    with get_connection(temp_db) as conn:
        hash_row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'ingest_api_key_hash'"
        ).fetchone()
        raw_row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'ingest_api_key'"
        ).fetchone()
        assert hash_row is not None and len(str(hash_row["value"])) == 64
        assert str(hash_row["value"]) != api_key
        assert raw_row is None

    # 3. Unauthenticated batch ingest request must raise 401 once API key is enforced
    unauth_req = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as exc_info:
        next(verify_ingest_api_key(unauth_req))
    assert exc_info.value.status_code == 401

    auth_req = Request({"type": "http", "headers": [(b"x-api-key", api_key.encode("utf-8"))]})
    gen = verify_ingest_api_key(auth_req)
    next(gen)
    gen.close()

    # 4. Batch ingest immediately triggers cold-start incident detection for custom org/service/tenant
    auth_body = ingest_batch_telemetry(
        BatchIngestRequest(
            api_logs=[
                ApiRequestLogItem(
                    tenant_id="cust_kshani_ent",
                    tenant_name="Kshani Enterprise",
                    arr_usd=300000.0,
                    endpoint="/api/v1/checkout",
                    status_code=504,
                    latency_ms=2400.0,
                    sql_query="SELECT * FROM orders WHERE tenant_id = 'cust_kshani_ent' AND meta::text ILIKE '%sku%'",
                    rows_scanned=2500000,
                    service="kshani-checkout-api",
                )
            ],
            infra_metrics=[
                InfraMetricItem(
                    service="kshani-checkout-api",
                    hourly_cost_usd=140.0,
                    cpu_pct=93.0,
                    memory_pct=78.0,
                )
            ],
        )
    )
    assert len(auth_body.triggered_incidents) >= 1
    dash = auth_body.dashboard
    assert dash.org_config.org_name == "Kshani Systems"
    assert any(s.service_name == "kshani-checkout-api" for s in dash.services)
    assert any(t.tenant_name == "Kshani Enterprise" for t in dash.tenants)
    assert dash.kpis.daily_cloud_burn_usd > 0
    assert dash.kpis.arr_at_risk_usd > 0

    # 5. Endpoint URL validation blocks metadata SSRF and accepts real HTTPS URLs
    assert validate_endpoint_url("example.com/health") == "https://example.com/health"
    with pytest.raises(ValueError):
        validate_endpoint_url("http://169.254.169.254/latest/meta-data")
    ep = register_endpoint("Kshani Health", "https://example.com/health", "kshani-web", tenant_name="Kshani Web", db_path=temp_db)
    assert ep.service_name == "kshani-web"

    # 6. Workspace reset wipes org telemetry back to a clean LIVE_REAL slate
    rst_dash = reset_org_workspace_sync()
    assert rst_dash.services == []
    assert rst_dash.tenants == []
    assert rst_dash.incidents == []


def test_admin_passcode_auth_ssrf_and_rate_limiter(temp_db: str) -> None:
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.connectors.endpoint_monitor import validate_endpoint_url
    from app.main import auth_login_endpoint, auth_status_endpoint, update_org_config_endpoint
    from app.schemas import AuthLoginRequest, OrgConfigUpdateRequest
    from app.security import SlidingWindowLimiter, verify_admin_request

    # 1. Enable admin passcode lock (reject <8 chars)
    with pytest.raises(HTTPException) as short_exc:
        update_org_config_endpoint(OrgConfigUpdateRequest(admin_passcode="short"))
    assert short_exc.value.status_code == 400

    cfg = update_org_config_endpoint(OrgConfigUpdateRequest(admin_passcode="KshaniProd#2026"))
    assert cfg.admin_auth_required is True
    assert cfg.admin_session_token and cfg.admin_session_token.startswith("mrs1.")

    # 2. Unauthenticated dashboard requests must fail with 401
    anon_req = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 12345)})
    status_anon = auth_status_endpoint(anon_req)
    assert status_anon.auth_required is True
    assert status_anon.authenticated is False
    with pytest.raises(HTTPException) as auth_exc:
        next(verify_admin_request(anon_req))
    assert auth_exc.value.status_code == 401

    # 3. Bad passcode fails; valid passcode issues verifiable session token
    with pytest.raises(HTTPException) as bad_login:
        auth_login_endpoint(anon_req, AuthLoginRequest(passcode="wrongpasscode"))
    assert bad_login.value.status_code == 401

    login_res = auth_login_endpoint(anon_req, AuthLoginRequest(passcode="KshaniProd#2026"))
    assert login_res.authenticated is True
    authed_req = Request(
        {"type": "http", "headers": [(b"x-admin-token", login_res.token.encode("utf-8"))]}
    )
    gen = verify_admin_request(authed_req)
    next(gen)
    gen.close()
    assert auth_status_endpoint(authed_req).authenticated is True

    # 4. SSRF blocks private RFC-1918, loopback, link-local, and .internal hosts
    for unsafe_url in (
        "http://127.0.0.1:8000/api/health",
        "http://10.0.0.5/metrics",
        "http://192.168.1.10/status",
        "http://169.254.169.254/latest/meta-data",
        "http://localhost:3000",
        "http://payments.internal/health",
    ):
        with pytest.raises(ValueError):
            validate_endpoint_url(unsafe_url)

    # 5. Sliding-window rate limiter enforces 429
    limiter = SlidingWindowLimiter(max_requests=2, window_seconds=60)
    limiter.check("ip1")
    limiter.check("ip1")
    with pytest.raises(HTTPException) as rl_exc:
        limiter.check("ip1")
    assert rl_exc.value.status_code == 429


def test_public_multi_org_signup_login_and_isolation(temp_db: str) -> None:
    from contextlib import contextmanager
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.database import get_connection, get_current_org_id
    from app.main import (
        auth_login_endpoint,
        auth_register_endpoint,
        auth_status_endpoint,
        demo_preview_endpoint,
        ingest_batch_telemetry,
    )
    from app.schemas import (
        ApiRequestLogItem,
        AuthLoginRequest,
        AuthRegisterRequest,
        BatchIngestRequest,
        InfraMetricItem,
    )
    from app.security import verify_admin_request, verify_ingest_api_key

    req_a = Request({"type": "http", "headers": [], "client": ("10.1.0.1", 5000)})
    req_b = Request({"type": "http", "headers": [], "client": ("10.1.0.2", 5001)})

    # 1. Fail closed when unauthenticated in public mode
    assert auth_status_endpoint(req_a).auth_required is True
    assert auth_status_endpoint(req_a).authenticated is False
    with pytest.raises(HTTPException) as exc_401:
        next(verify_admin_request(req_a))
    assert exc_401.value.status_code == 401

    # 2. Register two independent customer organizations
    reg_a = auth_register_endpoint(
        req_a,
        AuthRegisterRequest(
            email="alice@alphacloud.io",
            password="AlphaSecure#2026",
            full_name="Alice Chen",
            org_name="Alpha Cloud",
            environment="production",
        ),
    )
    reg_b = auth_register_endpoint(
        req_b,
        AuthRegisterRequest(
            email="bob@betafinops.io",
            password="BetaSecure#2026",
            full_name="Bob Patel",
            org_name="Beta FinOps",
            environment="staging",
        ),
    )
    assert reg_a.authenticated and reg_a.token.startswith("mrs2.")
    assert reg_a.org_id and reg_a.org_id != reg_b.org_id
    assert reg_a.plaintext_api_key and reg_a.plaintext_api_key.startswith("mr_live_")

    # Duplicate email returns 409 Conflict; wrong password returns 401
    with pytest.raises(HTTPException) as dup_exc:
        auth_register_endpoint(
            req_a,
            AuthRegisterRequest(
                email="ALICE@alphacloud.io",
                password="AnotherPassword123",
                full_name="Alice 2",
                org_name="Alpha Dup",
            ),
        )
    assert dup_exc.value.status_code == 409

    with pytest.raises(HTTPException) as bad_pw:
        auth_login_endpoint(
            req_a, AuthLoginRequest(email="alice@alphacloud.io", password="WrongPassword!")
        )
    assert bad_pw.value.status_code == 401

    login_a = auth_login_endpoint(
        req_a, AuthLoginRequest(email="alice@alphacloud.io", password="AlphaSecure#2026")
    )
    assert login_a.org_id == reg_a.org_id
    assert login_a.user is not None and login_a.user.email == "alice@alphacloud.io"

    # Verify salted PBKDF2 hash stored in SQLite (never plaintext)
    with get_connection(temp_db) as conn:
        user_row = conn.execute(
            "SELECT password_hash FROM users WHERE lower(email) = ?",
            ("alice@alphacloud.io",),
        ).fetchone()
        assert user_row is not None
        assert str(user_row["password_hash"]).startswith("pbkdf2_sha256$310000$")
        assert "AlphaSecure#2026" not in str(user_row["password_hash"])

    # 3. Verify API-key ingestion routes telemetry strictly to Org A, leaving Org B completely isolated
    ingest_req_a = Request(
        {
            "type": "http",
            "headers": [(b"x-api-key", reg_a.plaintext_api_key.encode("utf-8"))],
        }
    )
    with contextmanager(verify_ingest_api_key)(ingest_req_a):
        assert get_current_org_id() == reg_a.org_id
        ingest_batch_telemetry(
            BatchIngestRequest(
                api_logs=[
                    ApiRequestLogItem(
                        tenant_id="ten_alpha_1",
                        tenant_name="Alpha Bank",
                        arr_usd=500000.0,
                        endpoint="/api/v1/ledger",
                        status_code=504,
                        latency_ms=3200.0,
                        sql_query="SELECT * FROM ledger WHERE payload::text ILIKE '%x%'",
                        rows_scanned=3000000,
                        service="alpha-rds",
                    )
                ],
                infra_metrics=[
                    InfraMetricItem(service="alpha-rds", hourly_cost_usd=180.0, cpu_pct=94.0)
                ],
            )
        )

    authed_a = Request({"type": "http", "headers": [(b"x-admin-token", login_a.token.encode("utf-8"))]})
    authed_b = Request({"type": "http", "headers": [(b"x-admin-token", reg_b.token.encode("utf-8"))]})

    status_a = auth_status_endpoint(authed_a)
    assert status_a.authenticated is True
    assert status_a.org_name == "Alpha Cloud"
    assert status_a.user is not None and status_a.user.org_id == reg_a.org_id

    with contextmanager(verify_admin_request)(authed_a):
        dash_a = get_overview()
        assert dash_a.org_config.org_name == "Alpha Cloud"
        assert any(s.service_name == "alpha-rds" for s in dash_a.services)
        assert len(dash_a.incidents) >= 1

    with contextmanager(verify_admin_request)(authed_b):
        dash_b = get_overview()
        assert dash_b.org_config.org_name == "Beta FinOps"
        assert dash_b.services == []
        assert dash_b.tenants == []
        assert dash_b.incidents == []

    # 4. Isolated Demo Preview works without disturbing Org A or Org B
    preview_dash = demo_preview_endpoint()
    assert preview_dash.data_mode == "DEMO_SANDBOX"
    assert len(preview_dash.incidents) == 3

    with contextmanager(verify_admin_request)(authed_b):
        assert get_overview().incidents == []


def test_superadmin_directory_and_postgres_sql_translator(temp_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.database import _build_ddl_script, translate_sql_for_postgres
    from app.main import auth_register_endpoint, superadmin_directory_endpoint
    from app.schemas import AuthRegisterRequest

    # 1. Fail closed (503) when MARGIN_RADAR_SUPERADMIN_KEY is not configured
    monkeypatch.delenv("MARGIN_RADAR_SUPERADMIN_KEY", raising=False)
    unauth_req = Request({"type": "http", "headers": [], "client": ("10.2.0.1", 5000)})
    with pytest.raises(HTTPException) as exc_503:
        superadmin_directory_endpoint(unauth_req)
    assert exc_503.value.status_code == 503

    # 2. Enforce 401 on missing/wrong key once MARGIN_RADAR_SUPERADMIN_KEY is set
    monkeypatch.setenv("MARGIN_RADAR_SUPERADMIN_KEY", "sa_master_test_secret_2026")
    with pytest.raises(HTTPException) as exc_401:
        superadmin_directory_endpoint(unauth_req)
    assert exc_401.value.status_code == 401

    wrong_req = Request(
        {
            "type": "http",
            "headers": [(b"x-superadmin-key", b"wrong-key")],
            "client": ("10.2.0.2", 5000),
        }
    )
    with pytest.raises(HTTPException) as exc_bad:
        superadmin_directory_endpoint(wrong_req)
    assert exc_bad.value.status_code == 401

    # 3. Register two orgs and confirm directory lists orgs + login emails without leaking hashes
    auth_register_endpoint(
        Request({"type": "http", "headers": [], "client": ("10.2.0.3", 5000)}),
        AuthRegisterRequest(
            email="founder@orbitcloud.io",
            password="OrbitSecure#2026",
            full_name="Maya Lin",
            org_name="Orbit Cloud",
            environment="production",
        ),
    )
    auth_register_endpoint(
        Request({"type": "http", "headers": [], "client": ("10.2.0.4", 5000)}),
        AuthRegisterRequest(
            email="ops@vectorscale.ai",
            password="VectorSecure#2026",
            full_name="Rohan Kapoor",
            org_name="VectorScale",
            environment="staging",
        ),
    )

    good_req = Request(
        {
            "type": "http",
            "headers": [(b"x-superadmin-key", b"sa_master_test_secret_2026")],
            "client": ("10.2.0.5", 5000),
        }
    )
    directory = superadmin_directory_endpoint(good_req)
    org_names = {o.org_name for o in directory.organizations}
    user_emails = {u.email for u in directory.users}
    assert "Orbit Cloud" in org_names
    assert "VectorScale" in org_names
    assert {"founder@orbitcloud.io", "ops@vectorscale.ai"}.issubset(user_emails)
    assert directory.total_users >= 2
    assert "OrbitSecure#2026" not in directory.model_dump_json()
    assert "pbkdf2_sha256" not in directory.model_dump_json()

    # 4. Verify PostgreSQL DDL & SQL dialect translator
    pg_ddl = _build_ddl_script(is_postgres=True)
    assert "BIGSERIAL PRIMARY KEY" in pg_ddl
    assert "DOUBLE PRECISION" in pg_ddl
    assert "AUTOINCREMENT" not in pg_ddl

    translated_q = translate_sql_for_postgres(
        "SELECT * FROM deployments WHERE org_id = ? AND pr_title LIKE '%fix?%'",
        has_params=True,
    )
    assert translated_q == "SELECT * FROM deployments WHERE org_id = %s AND pr_title LIKE '%%fix?%%'"

    translated_ignore = translate_sql_for_postgres(
        "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
        has_params=True,
    )
    assert translated_ignore == "INSERT INTO app_settings (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING"

    translated_upsert = translate_sql_for_postgres(
        "INSERT OR REPLACE INTO deployments (org_id, commit_sha, author) VALUES (?, ?, ?)",
        has_params=True,
    )
    assert translated_upsert == (
        "INSERT INTO deployments (org_id, commit_sha, author) VALUES (%s, %s, %s) "
        "ON CONFLICT (org_id, commit_sha) DO UPDATE SET author = excluded.author"
    )


def test_persistent_org_github_connector_and_multi_org_cron_poll(
    temp_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import HTTPException
    from starlette.requests import Request
    from app.connectors import github_connector
    from app.connectors.endpoint_monitor import register_endpoint
    from app.database import reset_current_org_id, set_current_org_id
    from app.main import auth_register_endpoint, cron_poll_endpoint
    from app.schemas import AuthRegisterRequest, GitHubScanResponse, MonitoredEndpointInfo

    reg_a = auth_register_endpoint(
        Request({"type": "http", "headers": [], "client": ("10.3.0.1", 5000)}),
        AuthRegisterRequest(
            email="lead@novatech.io",
            password="NovaSecure#2026",
            full_name="Samira Rao",
            org_name="NovaTech",
        ),
    )
    reg_b = auth_register_endpoint(
        Request({"type": "http", "headers": [], "client": ("10.3.0.2", 5000)}),
        AuthRegisterRequest(
            email="cto@pulseops.dev",
            password="PulseSecure#2026",
            full_name="Devon Park",
            org_name="PulseOps",
        ),
    )
    org_a = reg_a.org_id
    org_b = reg_b.org_id
    assert org_a and org_b

    # 1. Persist GitHub connector config for Org A and verify survival across cold-start RAM clear
    github_connector._save_org_github_state(
        org_id=org_a,
        repo="novatech/core-api",
        last_seen_sha="abc1234",
        commits_synced_total=7,
        db_path=temp_db,
    )
    github_connector._GH_POLLER_STATE["org_id"] = None
    github_connector._GH_POLLER_STATE["connected"] = False
    github_connector._GH_POLLER_STATE["repo"] = None

    st_a = github_connector.get_github_status(db_path=temp_db, org_id=org_a)
    st_b = github_connector.get_github_status(db_path=temp_db, org_id=org_b)
    assert st_a.connected is True
    assert st_a.repo == "novatech/core-api"
    assert st_a.last_seen_sha == "abc1234"
    assert st_a.commits_synced_total == 7
    assert st_b.connected is False
    assert st_b.repo is None

    # Register an endpoint in Org B so both Org A & Org B are active cron targets
    tok_b = set_current_org_id(org_b)
    try:
        register_endpoint("Pulse Health", "https://example.com/health", "pulse-api", db_path=temp_db)
    finally:
        reset_current_org_id(tok_b)

    def _run_coro_sync(coro):
        try:
            while True:
                coro.send(None)
        except StopIteration as stop:
            return stop.value

    # 2. Cron auth fail-closed checks + multi-org iteration
    monkeypatch.setenv("ALLOW_PRIVATE_ENDPOINT_PROBES", "0")
    monkeypatch.setenv("CRON_SECRET", "cron_master_2026")
    bad_cron = Request({"type": "http", "headers": [(b"authorization", b"Bearer wrong")]})
    with pytest.raises(HTTPException) as bad_cron_exc:
        _run_coro_sync(cron_poll_endpoint(bad_cron))
    assert bad_cron_exc.value.status_code == 401

    monkeypatch.delenv("CRON_SECRET", raising=False)
    unauth_cron = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as unauth_cron_exc:
        _run_coro_sync(cron_poll_endpoint(unauth_cron))
    assert unauth_cron_exc.value.status_code == 401

    polled_orgs: list[str] = []
    synced_repos: list[tuple[str, str]] = []

    async def fake_probe_all(*, org_id=None, **kwargs):
        active = org_id or ""
        polled_orgs.append(active)
        return [
            MonitoredEndpointInfo(
                endpoint_id=f"ep_{active}",
                name="Health",
                url="https://example.com/health",
                service_name="web-api",
                last_status_code=200,
                last_latency_ms=85.0,
            )
        ]

    async def fake_sync_gh(repo_input, **kwargs):
        synced_repos.append((kwargs.get("org_id") or "", repo_input))
        return GitHubScanResponse(
            repo=repo_input,
            scanned_commits_count=0,
            flagged_commits_count=0,
            commits=[],
            scan_latency_ms=12.0,
        )

    monkeypatch.setattr("app.main.probe_all_monitored_endpoints", fake_probe_all)
    monkeypatch.setattr("app.main.sync_github_repo_commits", fake_sync_gh)
    monkeypatch.setenv("CRON_SECRET", "cron_master_2026")

    good_cron = Request({"type": "http", "headers": [(b"authorization", b"Bearer cron_master_2026")]})
    cron_res = _run_coro_sync(cron_poll_endpoint(good_cron))
    assert set(polled_orgs) == {org_a, org_b}
    assert synced_repos == [(org_a, "novatech/core-api")]
    assert cron_res.status == "polled_2_orgs"
    assert cron_res.probed_count == 2
