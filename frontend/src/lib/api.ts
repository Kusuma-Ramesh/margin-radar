export type IncidentCategory = "dual_impact" | "cloud_leak" | "churn_risk";
export type SeverityLevel = "critical" | "high" | "medium" | "low";
export type IncidentStatus = "active" | "acknowledged" | "mitigated" | "resolved";
export type DataSourceBadge =
  | "REAL_GITHUB"
  | "REAL_API_STREAM"
  | "REAL_POSTGRES"
  | "SANDBOX_SIM";
export type DataMode = "LIVE_REAL_SOURCES" | "DEMO_SANDBOX";
export type ScenarioType =
  | "unindexed_sql_deploy"
  | "rogue_autoscaler_loop"
  | "s3_egress_leak"
  | "enterprise_webhook_stall";

export interface EvidenceDeployment {
  commit_sha: string;
  timestamp: string;
  author: string;
  repo: string;
  service_name: string;
  pr_title: string;
  diff_summary: string;
  changed_files: string[];
  code_snippet: string;
  temporal_delta_minutes: number;
}

export interface DeploymentMarker {
  commit_sha: string;
  timestamp: string;
  service_name: string;
  pr_title: string;
  author: string;
  data_source: DataSourceBadge;
}

export interface EvidenceLog {
  log_id: string;
  timestamp: string;
  service_name: string;
  tenant_id: string | null;
  tenant_name: string | null;
  query_fingerprint: string;
  execution_time_ms: number;
  rows_scanned: number;
  error_code: string | null;
  endpoint: string;
  stack_hint: string;
}

export interface CloudSignal {
  service_name: string;
  resource_id: string;
  baseline_hourly_cost: number;
  current_hourly_cost: number;
  excess_hourly_cost: number;
  z_score: number;
  projected_30d_burn: number;
  peak_timestamp: string;
  cpu_pct: number;
}

export interface TenantSignal {
  tenant_id: string;
  tenant_name: string;
  tier: string;
  arr_usd: number;
  baseline_error_rate: number;
  current_error_rate: number;
  baseline_p95_ms: number;
  current_p95_ms: number;
  baseline_requests: number;
  current_requests: number;
  z_score: number;
  anomaly_type: "error_spike" | "latency_spike" | "usage_drop";
  arr_at_risk: number;
  peak_timestamp: string;
}

export interface EvidenceLineage {
  detection_method: string;
  confidence_score: number;
  anomaly_window_start: string;
  anomaly_window_end: string;
  correlated_deployment: EvidenceDeployment | null;
  sql_api_logs: EvidenceLog[];
  math_breakdown: Record<string, unknown>;
}

export interface CsmOutreachDraft {
  recipient_tenant: string;
  recipient_tier: string;
  arr_usd: number;
  subject: string;
  body: string;
  urgency: "immediate" | "high" | "standard";
}

export interface RemediationAction {
  synthesis_mode: "llm" | "deterministic_fallback";
  summary: string;
  fix_type: "sql" | "terraform" | "code" | "mixed";
  fix_title: string;
  fix_language: string;
  fix_diff: string;
  csm_outreach: CsmOutreachDraft | null;
  estimated_recovery_usd: number;
}

export interface Incident {
  id: string;
  title: string;
  category: IncidentCategory;
  severity: SeverityLevel;
  status: IncidentStatus;
  data_source: DataSourceBadge;
  detected_at: string;
  service_name: string;
  projected_30d_burn: number;
  arr_at_risk: number;
  total_exposure_usd: number;
  cloud_signals: CloudSignal[];
  tenant_signals: TenantSignal[];
  evidence: EvidenceLineage;
  remediation: RemediationAction | null;
}

export interface KpiSummary {
  daily_cloud_burn_usd: number;
  baseline_daily_burn_usd: number;
  burn_delta_pct: number;
  arr_at_risk_usd: number;
  at_risk_accounts_count: number;
  active_incidents_count: number;
  critical_incidents_count: number;
  margin_protected_usd: number;
  net_margin_health_pct: number;
}

export interface TelemetryPoint {
  timestamp: string;
  total_cloud_cost_usd: number;
  baseline_cloud_cost_usd: number;
  avg_tenant_health_score: number;
  avg_error_rate_pct: number;
  avg_p95_latency_ms: number;
  is_anomaly: boolean;
  anomaly_services: string[];
}

export interface TenantSummary {
  tenant_id: string;
  tenant_name: string;
  tier: string;
  arr_usd: number;
  health_score: number;
  current_error_rate_pct: number;
  current_p95_ms: number;
  seat_utilization_pct: number;
  status: "healthy" | "degraded" | "at_risk";
}

export interface ServiceSummary {
  service_name: string;
  resource_id: string;
  current_hourly_cost_usd: number;
  baseline_hourly_cost_usd: number;
  delta_pct: number;
  cpu_pct: number;
  status: "nominal" | "elevated" | "leaking";
}

export interface StreamStatus {
  active: boolean;
  interval_seconds: number;
  tick_count: number;
  detector_latency_ms: number;
  last_tick_at: string | null;
}

export interface StreamEvent {
  event_id: string;
  timestamp: string;
  source:
    | "stream_worker"
    | "webhook_ingest"
    | "simulator"
    | "github_webhook"
    | "batch_sdk";
  data_source: DataSourceBadge;
  service: string;
  tenant_id: string | null;
  tenant_name: string | null;
  hourly_cost_usd: number;
  latency_ms: number;
  status_code: number;
  sql_query: string | null;
  z_score: number;
  triggered_incident_id: string | null;
}

export interface ConnectorInfo {
  connector_id: string;
  label: string;
  data_source: DataSourceBadge;
  connected: boolean;
  last_event_at: string | null;
  events_count: number;
  details: string;
}

export interface OrgConfig {
  org_id?: string;
  org_name: string;
  environment: string;
  ingest_api_key_configured: boolean;
  masked_ingest_api_key: string | null;
  enforce_ingest_key: boolean;
  admin_auth_required: boolean;
  storage_backend: string;
  is_ephemeral_storage: boolean;
}

export interface OrgConfigReveal extends OrgConfig {
  plaintext_api_key: string | null;
  admin_session_token: string | null;
}

export interface OrgConfigUpdateRequest {
  org_name?: string;
  environment?: string;
  generate_api_key?: boolean;
  clear_api_key?: boolean;
  ingest_api_key?: string;
  enforce_ingest_key?: boolean;
  admin_passcode?: string;
  disable_admin_auth?: boolean;
}

export interface UserSummary {
  user_id: string;
  email: string;
  full_name: string;
  org_id: string;
  role: string;
}

export interface AuthRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  org_name: string;
  environment?: string;
}

export interface AuthStatusResponse {
  auth_required: boolean;
  authenticated: boolean;
  public_signup_enabled?: boolean;
  user?: UserSummary | null;
  org_name?: string | null;
}

export interface AuthLoginResponse {
  authenticated: boolean;
  token: string;
  expires_at: number;
  user?: UserSummary | null;
  org_id?: string | null;
  org_name?: string | null;
  plaintext_api_key?: string | null;
}

export interface MonitoredEndpoint {
  endpoint_id: string;
  name: string;
  url: string;
  service_name: string;
  tenant_id: string | null;
  tenant_name: string | null;
  arr_usd: number;
  sla_ms: number;
  enabled: boolean;
  last_status_code: number | null;
  last_latency_ms: number | null;
  last_checked_at: string | null;
  last_error: string | null;
}

export interface MonitoredEndpointCreate {
  name: string;
  url: string;
  service_name: string;
  tenant_id?: string | null;
  tenant_name?: string | null;
  arr_usd?: number;
  sla_ms?: number;
}

export interface EndpointProbeBatchResponse {
  status: string;
  probed_count: number;
  unhealthy_count: number;
  endpoints: MonitoredEndpoint[];
  dashboard: DashboardResponse;
}

export interface DashboardResponse {
  data_mode: DataMode;
  org_config?: OrgConfig;
  kpis: KpiSummary;
  timeseries: TelemetryPoint[];
  incidents: Incident[];
  tenants: TenantSummary[];
  services: ServiceSummary[];
  deployments: DeploymentMarker[];
  recent_stream_events: StreamEvent[];
  connectors: ConnectorInfo[];
  monitored_endpoints?: MonitoredEndpoint[];
  stream_status: StreamStatus;
  generated_at: string;
}

export interface SimulateRequest {
  scenario: ScenarioType;
  target_tenant_id?: string | null;
  severity_multiplier?: number;
}

export interface SimulateResponse {
  status: string;
  scenario: ScenarioType;
  injected_at: string;
  message: string;
  dashboard: DashboardResponse;
}

export interface ActionUpdateResponse {
  incident_id: string;
  status: IncidentStatus;
  margin_protected_usd: number;
  message: string;
}

export interface StreamToggleResponse {
  stream_active: boolean;
  interval_seconds: number;
  tick_count: number;
  message: string;
}

export interface StaticFinding {
  rule_id: string;
  severity: SeverityLevel;
  title: string;
  explanation: string;
  matched_pattern: string;
  remediation_hint: string;
}

export interface AnalyzeResponse {
  risk_score: number;
  static_findings: StaticFinding[];
  analyzer_latency_ms: number;
}

export interface IngestPayload {
  service: string;
  hourly_cost_usd?: number | null;
  sql_query?: string | null;
  latency_ms: number;
  status_code: number;
  tenant_id?: string | null;
  commit_sha?: string | null;
  code_diff?: string | null;
}

export interface IngestResponse {
  status: string;
  event_id: string;
  timestamp: string;
  static_findings: StaticFinding[];
  risk_score: number;
  z_score_cloud: number;
  z_score_tenant: number;
  triggered_incidents: Incident[];
  detector_latency_ms: number;
  dashboard: DashboardResponse;
}

export interface BenchmarkScenarioResult {
  scenario_id: string;
  name: string;
  expected_positive: boolean;
  expected_category: string;
  predicted_positive: boolean;
  predicted_category: string;
  expected_commit: string | null;
  attributed_commit: string | null;
  attribution_correct: boolean;
  outcome: "TP" | "FP" | "TN" | "FN";
  latency_ms: number;
}

export interface BenchmarkResponse {
  total_scenarios: number;
  tp: number;
  fp: number;
  tn: number;
  fn: number;
  precision: number;
  recall: number;
  f1_score: number;
  attribution_accuracy: number;
  avg_latency_ms: number;
  results: BenchmarkScenarioResult[];
  ran_at: string;
}

export interface GitHubCommitFinding {
  sha: string;
  short_sha: string;
  author: string;
  timestamp: string;
  message: string;
  html_url: string;
  files_changed: string[];
  patch_preview: string;
  risk_score: number;
  findings: StaticFinding[];
}

export interface GitHubScanResponse {
  repo: string;
  scanned_commits_count: number;
  flagged_commits_count: number;
  commits: GitHubCommitFinding[];
  scan_latency_ms: number;
  source: string;
}

export interface CsvIngestResponse {
  status: string;
  filename: string;
  rows_parsed: number;
  static_findings: StaticFinding[];
  triggered_incidents: Incident[];
  dashboard: DashboardResponse;
}

export interface DataModeResponse {
  data_mode: DataMode;
  message: string;
}

export interface GitHubSyncResponse {
  status: string;
  repo: string;
  synced_commits_count: number;
  flagged_commits_count: number;
  commits: GitHubCommitFinding[];
  triggered_incidents: Incident[];
  scan_latency_ms: number;
  dashboard: DashboardResponse;
}

export interface PostgresStatusResponse {
  connected: boolean;
  polling_active: boolean;
  masked_url: string | null;
  poll_interval_sec: number;
  pg_stat_statements_enabled: boolean;
  queries_tracked: number;
  last_poll_at: string | null;
  next_poll_at: string | null;
  last_error: string | null;
}

export interface GitHubStatusResponse {
  connected: boolean;
  polling_active: boolean;
  repo: string | null;
  token_configured: boolean;
  poll_interval_sec: number;
  last_seen_sha: string | null;
  commits_synced_total: number;
  last_poll_at: string | null;
  next_poll_at: string | null;
  last_error: string | null;
}

export interface LiveProbeResponse {
  status: string;
  db_query_ms: number;
  github_api_ms: number;
  github_status_code: number;
  repo: string;
  events_recorded: number;
  message: string;
  dashboard: DashboardResponse;
}

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "";

export function getPublicOrigin(): string {
  if (API_BASE) return API_BASE;
  if (typeof window !== "undefined") return window.location.origin;
  return "http://localhost:3000";
}

const INGEST_KEY_STORAGE = "margin_radar_ingest_key";
const ADMIN_TOKEN_STORAGE = "margin_radar_admin_token";

export function getStoredIngestKey(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(INGEST_KEY_STORAGE) || "";
}

export function setStoredIngestKey(key: string): void {
  if (typeof window === "undefined") return;
  if (key) {
    window.localStorage.setItem(INGEST_KEY_STORAGE, key);
  } else {
    window.localStorage.removeItem(INGEST_KEY_STORAGE);
  }
}

export function getStoredAdminToken(): string {
  if (typeof window === "undefined") return "";
  return window.sessionStorage.getItem(ADMIN_TOKEN_STORAGE) || "";
}

export function setStoredAdminToken(token: string): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.sessionStorage.setItem(ADMIN_TOKEN_STORAGE, token);
  } else {
    window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE);
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const storedKey = path.startsWith("/api/v1/ingest") ? getStoredIngestKey() : "";
  const adminToken = getStoredAdminToken();
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(storedKey ? { "X-API-Key": storedKey } : {}),
      ...(adminToken ? { "X-Admin-Token": adminToken } : {}),
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`API ${res.status}: ${detail || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function fetchAuthStatus(): Promise<AuthStatusResponse> {
  return requestJson<AuthStatusResponse>("/api/auth/status");
}

export function registerUser(
  payload: AuthRegisterRequest
): Promise<AuthLoginResponse> {
  return requestJson<AuthLoginResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginUser(
  email: string,
  password: string
): Promise<AuthLoginResponse> {
  return requestJson<AuthLoginResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function loginAdmin(passcode: string): Promise<AuthLoginResponse> {
  return requestJson<AuthLoginResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ passcode }),
  });
}

export function fetchDemoPreview(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>("/api/demo/preview");
}

export function fetchOverview(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>("/api/overview");
}

export function toggleLiveStream(enabled?: boolean): Promise<StreamToggleResponse> {
  return requestJson<StreamToggleResponse>("/api/stream/toggle", {
    method: "POST",
    body: JSON.stringify(enabled === undefined ? {} : { enabled }),
  });
}

export function fetchStreamEvents(limit = 60): Promise<StreamEvent[]> {
  return requestJson<StreamEvent[]>(`/api/stream/events?limit=${limit}`);
}

export function analyzeSqlAndDiff(
  sql_query?: string,
  code_diff?: string
): Promise<AnalyzeResponse> {
  return requestJson<AnalyzeResponse>("/api/v1/analyze", {
    method: "POST",
    body: JSON.stringify({ sql_query, code_diff }),
  });
}

export function ingestTelemetry(payload: IngestPayload): Promise<IngestResponse> {
  return requestJson<IngestResponse>("/api/v1/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function simulateScenario(req: SimulateRequest): Promise<SimulateResponse> {
  return requestJson<SimulateResponse>("/api/simulate", {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function updateIncidentStatus(
  incidentId: string,
  status: IncidentStatus
): Promise<ActionUpdateResponse> {
  return requestJson<ActionUpdateResponse>(`/api/incidents/${incidentId}/action`, {
    method: "POST",
    body: JSON.stringify({ status }),
  });
}

export function resetEnvironment(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>("/api/reset", {
    method: "POST",
  });
}

export function runBenchmarkSuite(): Promise<BenchmarkResponse> {
  return requestJson<BenchmarkResponse>("/api/benchmark/run", {
    method: "POST",
  });
}

export function scanGitHubRepo(
  repo: string,
  max_commits = 10
): Promise<GitHubScanResponse> {
  return requestJson<GitHubScanResponse>("/api/v1/scan-github", {
    method: "POST",
    body: JSON.stringify({ repo, max_commits }),
  });
}

export function ingestCsvLogs(
  csv_content: string,
  filename = "telemetry_upload.csv"
): Promise<CsvIngestResponse> {
  return requestJson<CsvIngestResponse>("/api/v1/ingest-csv", {
    method: "POST",
    body: JSON.stringify({ csv_content, filename }),
  });
}

export function switchDataMode(data_mode: DataMode): Promise<DataModeResponse> {
  return requestJson<DataModeResponse>("/api/mode", {
    method: "POST",
    body: JSON.stringify({ data_mode }),
  });
}

export function syncGitHubConnector(
  repo: string,
  max_commits = 10,
  target_service = "aws-rds-prod"
): Promise<GitHubSyncResponse> {
  return requestJson<GitHubSyncResponse>("/api/connectors/github/sync", {
    method: "POST",
    body: JSON.stringify({ repo, max_commits, target_service }),
  });
}

export function connectGitHubPoller(
  repo: string,
  github_token?: string,
  poll_interval_sec = 30,
  target_service = "aws-rds-prod"
): Promise<GitHubSyncResponse> {
  return requestJson<GitHubSyncResponse>("/api/connectors/github/connect", {
    method: "POST",
    body: JSON.stringify({
      repo,
      github_token: github_token || null,
      poll_interval_sec,
      target_service,
    }),
  });
}

export function disconnectGitHubPoller(): Promise<GitHubStatusResponse> {
  return requestJson<GitHubStatusResponse>("/api/connectors/github/disconnect", {
    method: "POST",
  });
}

export function fetchGitHubStatus(): Promise<GitHubStatusResponse> {
  return requestJson<GitHubStatusResponse>("/api/connectors/github/status");
}

export function connectPostgres(
  connection_url: string,
  poll_interval_sec = 10,
  target_service = "aws-rds-prod"
): Promise<PostgresStatusResponse> {
  return requestJson<PostgresStatusResponse>("/api/connectors/postgres/connect", {
    method: "POST",
    body: JSON.stringify({ connection_url, poll_interval_sec, target_service }),
  });
}

export function disconnectPostgres(): Promise<PostgresStatusResponse> {
  return requestJson<PostgresStatusResponse>("/api/connectors/postgres/disconnect", {
    method: "POST",
  });
}

export function fetchPostgresStatus(): Promise<PostgresStatusResponse> {
  return requestJson<PostgresStatusResponse>("/api/connectors/postgres/status");
}

export function triggerLiveProbe(): Promise<LiveProbeResponse> {
  return requestJson<LiveProbeResponse>("/api/connectors/live-probe", {
    method: "POST",
  });
}

export function fetchOrgConfig(): Promise<OrgConfig> {
  return requestJson<OrgConfig>("/api/org");
}

export function updateOrgConfig(payload: OrgConfigUpdateRequest): Promise<OrgConfigReveal> {
  return requestJson<OrgConfigReveal>("/api/org", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function resetOrgWorkspace(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>("/api/org/reset-workspace", {
    method: "POST",
  });
}

export function fetchMonitoredEndpoints(): Promise<MonitoredEndpoint[]> {
  return requestJson<MonitoredEndpoint[]>("/api/connectors/endpoints");
}

export function addMonitoredEndpoint(
  payload: MonitoredEndpointCreate
): Promise<EndpointProbeBatchResponse> {
  return requestJson<EndpointProbeBatchResponse>("/api/connectors/endpoints", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function probeAllEndpoints(): Promise<EndpointProbeBatchResponse> {
  return requestJson<EndpointProbeBatchResponse>("/api/connectors/endpoints/probe-all", {
    method: "POST",
  });
}

export function deleteMonitoredEndpoint(endpointId: string): Promise<{ status: string }> {
  return requestJson<{ status: string }>(`/api/connectors/endpoints/${endpointId}`, {
    method: "DELETE",
  });
}

export function pollAllConnectors(): Promise<EndpointProbeBatchResponse> {
  return requestJson<EndpointProbeBatchResponse>("/api/connectors/poll-now", {
    method: "POST",
  });
}

export function formatCurrency(value: number, compact = false): string {
  if (compact) {
    if (value >= 1_000_000) return `$${(value / 1_000_000).toFixed(2)}M`;
    if (value >= 1_000) return `$${(value / 1_000).toFixed(1)}k`;
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}
