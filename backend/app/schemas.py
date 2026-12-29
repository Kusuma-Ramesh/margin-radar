from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


IncidentCategory = Literal["dual_impact", "cloud_leak", "churn_risk"]
SeverityLevel = Literal["critical", "high", "medium", "low"]
IncidentStatus = Literal["active", "acknowledged", "mitigated", "resolved"]
DataSourceBadge = Literal["REAL_GITHUB", "REAL_API_STREAM", "REAL_POSTGRES", "SANDBOX_SIM"]
DataMode = Literal["LIVE_REAL_SOURCES", "DEMO_SANDBOX"]
ScenarioType = Literal[
    "unindexed_sql_deploy",
    "rogue_autoscaler_loop",
    "s3_egress_leak",
    "enterprise_webhook_stall",
]


class EvidenceDeployment(BaseModel):
    commit_sha: str
    timestamp: str
    author: str
    repo: str
    service_name: str
    pr_title: str
    diff_summary: str
    changed_files: list[str]
    code_snippet: str
    temporal_delta_minutes: float


class DeploymentMarker(BaseModel):
    commit_sha: str
    timestamp: str
    service_name: str
    pr_title: str
    author: str
    data_source: DataSourceBadge = "SANDBOX_SIM"


class EvidenceLog(BaseModel):
    log_id: str
    timestamp: str
    service_name: str
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    query_fingerprint: str
    execution_time_ms: float
    rows_scanned: int
    error_code: Optional[str] = None
    endpoint: str
    stack_hint: str


class CloudSignal(BaseModel):
    service_name: str
    resource_id: str
    baseline_hourly_cost: float
    current_hourly_cost: float
    excess_hourly_cost: float
    z_score: float
    projected_30d_burn: float
    peak_timestamp: str
    cpu_pct: float


class TenantSignal(BaseModel):
    tenant_id: str
    tenant_name: str
    tier: str
    arr_usd: float
    baseline_error_rate: float
    current_error_rate: float
    baseline_p95_ms: float
    current_p95_ms: float
    baseline_requests: float
    current_requests: float
    z_score: float
    anomaly_type: Literal["error_spike", "latency_spike", "usage_drop"]
    arr_at_risk: float
    peak_timestamp: str


class EvidenceLineage(BaseModel):
    detection_method: str
    confidence_score: float
    anomaly_window_start: str
    anomaly_window_end: str
    correlated_deployment: Optional[EvidenceDeployment] = None
    sql_api_logs: list[EvidenceLog] = Field(default_factory=list)
    math_breakdown: dict[str, Any] = Field(default_factory=dict)


class CsmOutreachDraft(BaseModel):
    recipient_tenant: str
    recipient_tier: str
    arr_usd: float
    subject: str
    body: str
    urgency: Literal["immediate", "high", "standard"]


class RemediationAction(BaseModel):
    synthesis_mode: Literal["llm", "deterministic_fallback"]
    summary: str
    fix_type: Literal["sql", "terraform", "code", "mixed"]
    fix_title: str
    fix_language: str
    fix_diff: str
    csm_outreach: Optional[CsmOutreachDraft] = None
    estimated_recovery_usd: float


class Incident(BaseModel):
    id: str
    title: str
    category: IncidentCategory
    severity: SeverityLevel
    status: IncidentStatus
    data_source: DataSourceBadge = "SANDBOX_SIM"
    detected_at: str
    service_name: str
    projected_30d_burn: float
    arr_at_risk: float
    total_exposure_usd: float
    cloud_signals: list[CloudSignal] = Field(default_factory=list)
    tenant_signals: list[TenantSignal] = Field(default_factory=list)
    evidence: EvidenceLineage
    remediation: Optional[RemediationAction] = None


class KpiSummary(BaseModel):
    daily_cloud_burn_usd: float
    baseline_daily_burn_usd: float
    burn_delta_pct: float
    arr_at_risk_usd: float
    at_risk_accounts_count: int = 0
    active_incidents_count: int
    critical_incidents_count: int
    margin_protected_usd: float
    net_margin_health_pct: float


class TelemetryPoint(BaseModel):
    timestamp: str
    total_cloud_cost_usd: float
    baseline_cloud_cost_usd: float
    avg_tenant_health_score: float
    avg_error_rate_pct: float
    avg_p95_latency_ms: float
    is_anomaly: bool
    anomaly_services: list[str] = Field(default_factory=list)


class TenantSummary(BaseModel):
    tenant_id: str
    tenant_name: str
    tier: str
    arr_usd: float
    health_score: float
    current_error_rate_pct: float
    current_p95_ms: float
    seat_utilization_pct: float
    status: Literal["healthy", "degraded", "at_risk"]


class ServiceSummary(BaseModel):
    service_name: str
    resource_id: str
    current_hourly_cost_usd: float
    baseline_hourly_cost_usd: float
    delta_pct: float
    cpu_pct: float
    status: Literal["nominal", "elevated", "leaking"]


class StreamStatus(BaseModel):
    active: bool = False
    interval_seconds: int = 3
    tick_count: int = 0
    detector_latency_ms: float = 0.0
    last_tick_at: Optional[str] = None


class StreamEvent(BaseModel):
    event_id: str
    timestamp: str
    source: Literal["stream_worker", "webhook_ingest", "simulator", "github_webhook", "batch_sdk"]
    data_source: DataSourceBadge = "SANDBOX_SIM"
    service: str
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    hourly_cost_usd: float
    latency_ms: float
    status_code: int
    sql_query: Optional[str] = None
    z_score: float = 0.0
    triggered_incident_id: Optional[str] = None


class ConnectorInfo(BaseModel):
    connector_id: str
    label: str
    data_source: DataSourceBadge
    connected: bool
    last_event_at: Optional[str] = None
    events_count: int = 0
    details: str = ""


class OrgConfigResponse(BaseModel):
    org_id: str = "org_default"
    org_name: str = "Your Organization"
    environment: str = "production"
    ingest_api_key_configured: bool = False
    masked_ingest_api_key: Optional[str] = None
    enforce_ingest_key: bool = False
    admin_auth_required: bool = False
    storage_backend: str = "sqlite_local"
    is_ephemeral_storage: bool = False


class OrgConfigUpdateRequest(BaseModel):
    org_name: Optional[str] = None
    environment: Optional[str] = None
    generate_api_key: bool = False
    clear_api_key: bool = False
    ingest_api_key: Optional[str] = None
    enforce_ingest_key: Optional[bool] = None
    admin_passcode: Optional[str] = None
    disable_admin_auth: bool = False


class OrgConfigRevealResponse(OrgConfigResponse):
    plaintext_api_key: Optional[str] = None
    admin_session_token: Optional[str] = None


class UserSummary(BaseModel):
    user_id: str
    email: str
    full_name: str
    org_id: str
    role: str = "owner"


class AuthRegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str
    org_name: str
    environment: str = "production"


class AuthStatusResponse(BaseModel):
    auth_required: bool
    authenticated: bool
    public_signup_enabled: bool = True
    user: Optional[UserSummary] = None
    org_name: Optional[str] = None


class AuthLoginRequest(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None
    passcode: Optional[str] = None


class AuthLoginResponse(BaseModel):
    authenticated: bool
    token: str
    expires_at: int
    user: Optional[UserSummary] = None
    org_id: Optional[str] = None
    org_name: Optional[str] = None
    plaintext_api_key: Optional[str] = None


class SuperAdminOrgEntry(BaseModel):
    org_id: str
    org_name: str
    environment: str
    data_mode: str
    ingest_api_key_configured: bool
    masked_ingest_api_key: Optional[str] = None
    enforce_ingest_key: bool
    users_count: int = 0
    events_count: int = 0
    monitored_endpoints_count: int = 0
    created_at: str


class SuperAdminUserEntry(BaseModel):
    user_id: str
    email: str
    full_name: str
    org_id: str
    org_name: Optional[str] = None
    role: str = "owner"
    created_at: str


class SuperAdminDirectoryResponse(BaseModel):
    storage_backend: str
    is_ephemeral_storage: bool
    total_organizations: int
    total_users: int
    organizations: list[SuperAdminOrgEntry] = Field(default_factory=list)
    users: list[SuperAdminUserEntry] = Field(default_factory=list)


class MonitoredEndpointCreate(BaseModel):
    name: str
    url: str
    service_name: str = "web-api"
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    arr_usd: float = Field(default=120000.0, ge=0.0)
    sla_ms: float = Field(default=800.0, ge=50.0, le=30000.0)


class MonitoredEndpointInfo(BaseModel):
    endpoint_id: str
    name: str
    url: str
    service_name: str
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    arr_usd: float = 120000.0
    sla_ms: float = 800.0
    enabled: bool = True
    last_status_code: Optional[int] = None
    last_latency_ms: Optional[float] = None
    last_checked_at: Optional[str] = None
    last_error: Optional[str] = None


class EndpointProbeBatchResponse(BaseModel):
    status: str
    probed_count: int
    unhealthy_count: int
    endpoints: list[MonitoredEndpointInfo]
    dashboard: "DashboardResponse"


class DashboardResponse(BaseModel):
    data_mode: DataMode = "DEMO_SANDBOX"
    org_config: OrgConfigResponse = Field(default_factory=OrgConfigResponse)
    kpis: KpiSummary
    timeseries: list[TelemetryPoint]
    incidents: list[Incident]
    tenants: list[TenantSummary]
    services: list[ServiceSummary]
    deployments: list[DeploymentMarker] = Field(default_factory=list)
    recent_stream_events: list[StreamEvent] = Field(default_factory=list)
    connectors: list[ConnectorInfo] = Field(default_factory=list)
    monitored_endpoints: list[MonitoredEndpointInfo] = Field(default_factory=list)
    stream_status: StreamStatus = Field(default_factory=StreamStatus)
    generated_at: str


class SimulateRequest(BaseModel):
    scenario: ScenarioType
    target_tenant_id: Optional[str] = None
    severity_multiplier: float = Field(default=1.0, ge=0.5, le=3.0)


class SimulateResponse(BaseModel):
    status: str
    scenario: ScenarioType
    injected_at: str
    message: str
    dashboard: DashboardResponse


class ActionUpdateRequest(BaseModel):
    status: IncidentStatus


class ActionUpdateResponse(BaseModel):
    incident_id: str
    status: IncidentStatus
    margin_protected_usd: float
    message: str


class StreamToggleRequest(BaseModel):
    enabled: Optional[bool] = None


class StreamToggleResponse(BaseModel):
    stream_active: bool
    interval_seconds: int
    tick_count: int
    message: str


class StaticFinding(BaseModel):
    rule_id: str
    severity: SeverityLevel
    title: str
    explanation: str
    matched_pattern: str
    remediation_hint: str


class AnalyzeRequest(BaseModel):
    sql_query: Optional[str] = None
    code_diff: Optional[str] = None


class AnalyzeResponse(BaseModel):
    risk_score: int
    static_findings: list[StaticFinding]
    analyzer_latency_ms: float


class IngestPayload(BaseModel):
    service: str = "aws-rds-prod"
    hourly_cost_usd: Optional[float] = None
    sql_query: Optional[str] = None
    latency_ms: float = 180.0
    status_code: int = 200
    tenant_id: Optional[str] = None
    tenant_name: Optional[str] = None
    arr_usd: Optional[float] = None
    commit_sha: Optional[str] = None
    code_diff: Optional[str] = None


class IngestResponse(BaseModel):
    status: str
    event_id: str
    timestamp: str
    static_findings: list[StaticFinding]
    risk_score: int
    z_score_cloud: float
    z_score_tenant: float
    triggered_incidents: list[Incident]
    detector_latency_ms: float
    dashboard: DashboardResponse


class BenchmarkScenarioResult(BaseModel):
    scenario_id: str
    name: str
    expected_positive: bool
    expected_category: str
    predicted_positive: bool
    predicted_category: str
    expected_commit: Optional[str] = None
    attributed_commit: Optional[str] = None
    attribution_correct: bool
    outcome: Literal["TP", "FP", "TN", "FN"]
    latency_ms: float


class BenchmarkResponse(BaseModel):
    total_scenarios: int
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1_score: float
    attribution_accuracy: float
    avg_latency_ms: float
    results: list[BenchmarkScenarioResult]
    ran_at: str


class GitHubScanRequest(BaseModel):
    repo: str
    max_commits: int = Field(default=10, ge=1, le=20)


class GitHubCommitFinding(BaseModel):
    sha: str
    short_sha: str
    author: str
    timestamp: str
    message: str
    html_url: str
    files_changed: list[str]
    patch_preview: str
    risk_score: int
    findings: list[StaticFinding] = Field(default_factory=list)


class GitHubScanResponse(BaseModel):
    repo: str
    scanned_commits_count: int
    flagged_commits_count: int
    commits: list[GitHubCommitFinding]
    scan_latency_ms: float
    source: str = "GitHub Public REST API"


class CsvIngestRequest(BaseModel):
    csv_content: str
    filename: Optional[str] = "telemetry_upload.csv"


class CsvIngestResponse(BaseModel):
    status: str
    filename: str
    rows_parsed: int
    static_findings: list[StaticFinding]
    triggered_incidents: list[Incident]
    dashboard: DashboardResponse


class DataModeRequest(BaseModel):
    data_mode: Literal["LIVE_REAL_SOURCES", "LIVE_REAL", "DEMO_SANDBOX"]


class DataModeResponse(BaseModel):
    data_mode: DataMode
    message: str


class LiveProbeResponse(BaseModel):
    status: str
    db_query_ms: float
    github_api_ms: float
    github_status_code: int
    repo: str
    events_recorded: int
    message: str
    dashboard: DashboardResponse


class GitHubSyncRequest(BaseModel):
    repo: str
    max_commits: int = Field(default=10, ge=1, le=20)
    target_service: str = "aws-rds-prod"


class GitHubSyncResponse(BaseModel):
    status: str
    repo: str
    synced_commits_count: int
    flagged_commits_count: int
    commits: list[GitHubCommitFinding]
    triggered_incidents: list[Incident]
    scan_latency_ms: float
    dashboard: DashboardResponse


class GitHubWebhookResponse(BaseModel):
    status: str
    repo: str
    commits_processed: int
    flagged_commits_count: int
    triggered_incidents: list[Incident]


class ApiRequestLogItem(BaseModel):
    timestamp: Optional[str] = None
    tenant_id: str
    tenant_name: Optional[str] = None
    arr_usd: Optional[float] = None
    tier: Optional[str] = "Enterprise"
    endpoint: str = "/api/v1/query"
    status_code: int = 200
    latency_ms: float = 180.0
    sql_query: Optional[str] = None
    rows_scanned: int = 100
    service: str = "aws-rds-prod"


class InfraMetricItem(BaseModel):
    timestamp: Optional[str] = None
    service: str = "aws-rds-prod"
    hourly_cost_usd: float
    cpu_pct: float = 45.0
    memory_pct: float = 52.0


class BatchIngestRequest(BaseModel):
    api_logs: list[ApiRequestLogItem] = Field(default_factory=list)
    infra_metrics: list[InfraMetricItem] = Field(default_factory=list)
    source_label: Optional[DataSourceBadge] = None


class BatchIngestResponse(BaseModel):
    status: str
    api_logs_processed: int
    infra_metrics_processed: int
    data_source: DataSourceBadge
    static_findings: list[StaticFinding]
    triggered_incidents: list[Incident]
    detector_latency_ms: float
    dashboard: DashboardResponse


class PostgresConnectRequest(BaseModel):
    connection_url: str
    poll_interval_sec: int = Field(default=10, ge=3, le=300)
    target_service: str = "aws-rds-prod"


class PostgresStatusResponse(BaseModel):
    connected: bool
    polling_active: bool
    masked_url: Optional[str] = None
    poll_interval_sec: int = 10
    pg_stat_statements_enabled: bool = False
    queries_tracked: int = 0
    last_poll_at: Optional[str] = None
    next_poll_at: Optional[str] = None
    last_error: Optional[str] = None


class GitHubConnectRequest(BaseModel):
    repo: str
    github_token: Optional[str] = None
    poll_interval_sec: int = Field(default=30, ge=10, le=600)
    target_service: str = "aws-rds-prod"


class GitHubStatusResponse(BaseModel):
    connected: bool
    polling_active: bool
    repo: Optional[str] = None
    token_configured: bool = False
    poll_interval_sec: int = 30
    last_seen_sha: Optional[str] = None
    commits_synced_total: int = 0
    last_poll_at: Optional[str] = None
    next_poll_at: Optional[str] = None
    last_error: Optional[str] = None
