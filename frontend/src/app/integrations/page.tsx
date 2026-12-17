"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Building2,
  Check,
  Copy,
  Database,
  ExternalLink,
  GitBranch,
  GitCommitHorizontal,
  Globe,
  KeyRound,
  Loader2,
  PlugZap,
  Power,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Trash2,
  Webhook,
} from "lucide-react";
import {
  GitHubStatusResponse,
  GitHubSyncResponse,
  MonitoredEndpoint,
  OrgConfig,
  PostgresStatusResponse,
  addMonitoredEndpoint,
  connectGitHubPoller,
  connectPostgres,
  deleteMonitoredEndpoint,
  disconnectGitHubPoller,
  disconnectPostgres,
  fetchGitHubStatus,
  fetchMonitoredEndpoints,
  fetchOrgConfig,
  fetchPostgresStatus,
  getPublicOrigin,
  getStoredIngestKey,
  probeAllEndpoints,
  resetOrgWorkspace,
  setStoredAdminToken,
  setStoredIngestKey,
  updateOrgConfig,
} from "@/lib/api";
import { useTelemetry } from "@/components/TelemetryProvider";

type SdkTab = "python" | "node" | "curl";

function buildSdkSnippet(origin: string, tab: SdkTab, apiKey: string): string {
  const keyHint = apiKey || "<YOUR_MR_API_KEY>";
  if (tab === "node") {
    return `// Next.js / Node.js / Express middleware telemetry push
await fetch("${origin}/api/v1/ingest/batch", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-API-Key": process.env.MARGIN_RADAR_API_KEY || "${keyHint}",
  },
  body: JSON.stringify({
    api_logs: [{
      tenant_id: "cust_ent_01",
      tenant_name: "Enterprise Customer",
      arr_usd: 240000,
      endpoint: "/api/v1/checkout",
      status_code: 200,
      latency_ms: 145.2,
      service: "web-api",
    }],
    infra_metrics: [{ service: "web-api", hourly_cost_usd: 28.5, cpu_pct: 42 }],
  }),
});`;
  }
  if (tab === "curl") {
    return `curl -X POST ${origin}/api/v1/ingest/batch \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: ${keyHint}" \\
  -d '{
    "api_logs": [{
      "tenant_id": "cust_ent_01",
      "tenant_name": "Enterprise Customer",
      "arr_usd": 240000,
      "endpoint": "/api/v1/checkout",
      "status_code": 200,
      "latency_ms": 145.2,
      "service": "web-api"
    }],
    "infra_metrics": [{ "service": "web-api", "hourly_cost_usd": 28.5, "cpu_pct": 42 }]
  }'`;
  }
  return `from sdk.margin_radar_client import MarginRadarClient, fastapi_margin_middleware

mr = MarginRadarClient(
    base_url="${origin}",
    service="web-api",
    api_key="${keyHint}",
    flush_interval_sec=2.0,
    source_label="REAL_API_STREAM",
)

app.middleware("http")(fastapi_margin_middleware(mr))`;
}

const TARGET_SERVICE_CMD = `backend\\.venv\\Scripts\\uvicorn scripts.real_target_service:app --port 8001`;
const LOAD_RUNNER_CMD = `backend\\.venv\\Scripts\\python scripts\\run_real_traffic.py --mode degrade --rounds 6`;

function secondsUntil(isoTs: string | null): number | null {
  if (!isoTs) return null;
  const diff = Math.round((new Date(isoTs).getTime() - Date.now()) / 1000);
  return Math.max(0, diff);
}

export default function IntegrationsPage() {
  const { data, setDataMode, applyDashboard, refresh, showToast } = useTelemetry();

  // Organization & API Key state
  const [orgConfig, setOrgConfig] = useState<OrgConfig | null>(null);
  const [orgNameInput, setOrgNameInput] = useState("");
  const [orgEnvInput, setOrgEnvInput] = useState("production");
  const [adminPasscodeInput, setAdminPasscodeInput] = useState("");
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [savingOrg, setSavingOrg] = useState(false);

  // Monitored Live Endpoints state
  const [endpoints, setEndpoints] = useState<MonitoredEndpoint[]>([]);
  const [epName, setEpName] = useState("");
  const [epUrl, setEpUrl] = useState("");
  const [epService, setEpService] = useState("web-api");
  const [epTenant, setEpTenant] = useState("");
  const [epArr, setEpArr] = useState("120000");
  const [epSla, setEpSla] = useState("800");
  const [addingEp, setAddingEp] = useState(false);
  const [probingEps, setProbingEps] = useState(false);

  // GitHub 30s Poller state
  const [repo, setRepo] = useState("");
  const [ghToken, setGhToken] = useState("");
  const [ghStatus, setGhStatus] = useState<GitHubStatusResponse | null>(null);
  const [ghResult, setGhResult] = useState<GitHubSyncResponse | null>(null);
  const [ghConnecting, setGhConnecting] = useState(false);
  const [ghError, setGhError] = useState<string | null>(null);

  // PostgreSQL pg_stat_statements state
  const [pgUrl, setPgUrl] = useState("");
  const [pgInterval, setPgInterval] = useState(10);
  const [pgStatus, setPgStatus] = useState<PostgresStatusResponse | null>(null);
  const [pgConnecting, setPgConnecting] = useState(false);
  const [pgError, setPgError] = useState<string | null>(null);

  const [sdkTab, setSdkTab] = useState<SdkTab>("python");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [, setClockTick] = useState(0);
  const [origin, setOrigin] = useState("http://localhost:3000");

  useEffect(() => {
    setOrigin(getPublicOrigin());
    const saved = getStoredIngestKey();
    if (saved) setRevealedKey(saved);
  }, []);

  const loadStatuses = useCallback(async () => {
    try {
      const [g, p, o, eps] = await Promise.all([
        fetchGitHubStatus(),
        fetchPostgresStatus(),
        fetchOrgConfig(),
        fetchMonitoredEndpoints(),
      ]);
      setGhStatus(g);
      setPgStatus(p);
      setOrgConfig(o);
      setOrgNameInput((prev) => prev || o.org_name);
      setOrgEnvInput((prev) => prev || o.environment);
      setEndpoints(eps);
    } catch {
      // ignore transient status poll failures
    }
  }, []);

  useEffect(() => {
    loadStatuses();
    const timer = setInterval(() => {
      setClockTick((t) => t + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [loadStatuses, data?.stream_status?.tick_count]);

  const dataMode = data?.data_mode ?? "LIVE_REAL_SOURCES";
  const connectors = data?.connectors ?? [];
  const apiConnector = connectors.find((c) => c.connector_id === "api_stream");
  const orgQuerySuffix =
    orgConfig?.org_id && orgConfig.org_id !== "org_default"
      ? `?org_id=${encodeURIComponent(orgConfig.org_id)}`
      : "";
  const webhookUrl = `${origin}/api/webhooks/github${orgQuerySuffix}`;
  const sdkSnippet = buildSdkSnippet(origin, sdkTab, revealedKey || "");

  const ghCountdown = secondsUntil(ghStatus?.next_poll_at ?? null);
  const pgCountdown = secondsUntil(pgStatus?.next_poll_at ?? null);

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // ignore
    }
  };

  const handleConnectGitHub = async (e: React.FormEvent) => {
    e.preventDefault();
    setGhConnecting(true);
    setGhError(null);
    try {
      const res = await connectGitHubPoller(repo, ghToken || undefined, 30, "aws-rds-prod");
      setGhResult(res);
      applyDashboard(res.dashboard);
      await loadStatuses();
      showToast(
        `GitHub poller connected to ${res.repo} (every 30s) • ${res.synced_commits_count} commits synced`
      );
    } catch (err) {
      setGhError(err instanceof Error ? err.message : "Failed to connect GitHub poller");
    } finally {
      setGhConnecting(false);
    }
  };

  const handleDisconnectGitHub = async () => {
    const st = await disconnectGitHubPoller();
    setGhStatus(st);
    showToast("GitHub background poller stopped");
  };

  const handleConnectPostgres = async (e: React.FormEvent) => {
    e.preventDefault();
    setPgConnecting(true);
    setPgError(null);
    try {
      const st = await connectPostgres(pgUrl, pgInterval, "aws-rds-prod");
      setPgStatus(st);
      await refresh();
      showToast(
        `PostgreSQL connected (${st.queries_tracked} queries tracked via ${
          st.pg_stat_statements_enabled ? "pg_stat_statements" : "pg_stat_activity"
        })`
      );
    } catch (err) {
      setPgError(err instanceof Error ? err.message : "Failed to connect PostgreSQL");
    } finally {
      setPgConnecting(false);
    }
  };

  const handleDisconnectPostgres = async () => {
    const st = await disconnectPostgres();
    setPgStatus(st);
    showToast("PostgreSQL collector disconnected");
  };

  const handleSaveOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingOrg(true);
    try {
      const res = await updateOrgConfig({
        org_name: orgNameInput,
        environment: orgEnvInput,
      });
      setOrgConfig(res);
      await refresh();
      showToast(`Saved organization workspace: ${res.org_name} (${res.environment})`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to save organization");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleGenerateApiKey = async () => {
    setSavingOrg(true);
    try {
      const res = await updateOrgConfig({ generate_api_key: true });
      setOrgConfig(res);
      if (res.plaintext_api_key) {
        setRevealedKey(res.plaintext_api_key);
        setStoredIngestKey(res.plaintext_api_key);
      }
      await refresh();
      showToast("Generated ingestion API key and enabled X-API-Key protection");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to generate API key");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleToggleKeyEnforcement = async () => {
    if (!orgConfig) return;
    setSavingOrg(true);
    try {
      const res = await updateOrgConfig({ enforce_ingest_key: !orgConfig.enforce_ingest_key });
      setOrgConfig(res);
      await refresh();
      showToast(
        res.enforce_ingest_key
          ? "API key enforcement ENABLED on /api/v1/ingest*"
          : "API key enforcement DISABLED"
      );
    } finally {
      setSavingOrg(false);
    }
  };

  const handleResetCleanOrg = async () => {
    const res = await resetOrgWorkspace();
    applyDashboard(res);
    setRevealedKey(null);
    setStoredIngestKey("");
    await loadStatuses();
    showToast("Workspace reset to a clean LIVE_REAL organization slate");
  };

  const handleSetAdminPasscode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (adminPasscodeInput.trim().length < 8) {
      showToast("Admin passcode must be at least 8 characters");
      return;
    }
    setSavingOrg(true);
    try {
      const res = await updateOrgConfig({ admin_passcode: adminPasscodeInput.trim() });
      setOrgConfig(res);
      if (res.admin_session_token) {
        setStoredAdminToken(res.admin_session_token);
      }
      setAdminPasscodeInput("");
      await refresh();
      showToast("Workspace admin passcode enabled (dashboard locked to signed-in sessions)");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to enable workspace lock");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleDisableAdminPasscode = async () => {
    setSavingOrg(true);
    try {
      const res = await updateOrgConfig({ disable_admin_auth: true });
      setOrgConfig(res);
      setStoredAdminToken("");
      await refresh();
      showToast("Workspace admin passcode lock disabled");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleAddEndpoint = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!epUrl.trim()) return;
    setAddingEp(true);
    try {
      const res = await addMonitoredEndpoint({
        name: epName.trim() || epService.trim() || "Production Endpoint",
        url: epUrl.trim(),
        service_name: epService.trim() || "web-api",
        tenant_name: epTenant.trim() || null,
        arr_usd: Number(epArr) || 120000,
        sla_ms: Number(epSla) || 800,
      });
      setEndpoints(res.endpoints);
      applyDashboard(res.dashboard);
      setEpName("");
      setEpUrl("");
      showToast(`Probed endpoint (${res.unhealthy_count > 0 ? "SLA alert triggered" : "healthy"})`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to add endpoint");
    } finally {
      setAddingEp(false);
    }
  };

  const handleProbeAll = async () => {
    setProbingEps(true);
    try {
      const res = await probeAllEndpoints();
      setEndpoints(res.endpoints);
      applyDashboard(res.dashboard);
      showToast(`Probed ${res.probed_count} endpoint(s) (${res.unhealthy_count} SLA alert)`);
    } finally {
      setProbingEps(false);
    }
  };

  const handleDeleteEndpoint = async (id: string) => {
    await deleteMonitoredEndpoint(id);
    setEndpoints((prev) => prev.filter((e) => e.endpoint_id !== id));
    await refresh();
    showToast("Removed monitored endpoint");
  };

  return (
    <div className="space-y-4">
      {/* Data Mode Switcher Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
        <div>
          <div className="flex items-center gap-2">
            <PlugZap className="h-4 w-4 text-emerald-400" />
            <h1 className="text-sm font-semibold text-zinc-100">
              Real-Time External Data Sources &amp; Live Collectors
            </h1>
          </div>
          <p className="mt-1 text-xs text-zinc-400">
            Configure genuine external streams for <code className="font-mono text-zinc-200">LIVE_REAL</code> mode: 30s GitHub commit poller, 10s PostgreSQL{" "}
            <code className="font-mono text-zinc-200">pg_stat_statements</code> monitor, and instrumented microservice telemetry.
          </p>
        </div>

        <div className="flex items-center gap-1 rounded-md border border-white/[0.08] bg-[#09090B] p-1 font-mono text-[11px]">
          <button
            type="button"
            onClick={() => setDataMode("LIVE_REAL_SOURCES")}
            className={`rounded px-3 py-1.5 font-medium transition ${
              dataMode === "LIVE_REAL_SOURCES"
                ? "bg-emerald-500/15 text-emerald-400"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            LIVE_REAL
          </button>
          <button
            type="button"
            onClick={() => setDataMode("DEMO_SANDBOX")}
            className={`rounded px-3 py-1.5 font-medium transition ${
              dataMode === "DEMO_SANDBOX"
                ? "bg-[#141418] text-zinc-100"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            DEMO_SANDBOX
          </button>
        </div>
      </div>

      {/* Organization Workspace, Storage & Ingestion Security + Live Endpoint Monitor */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-zinc-300" />
              <span className="text-xs font-semibold text-zinc-100">
                Organization Profile &amp; API Key Auth
              </span>
            </div>
            <span className="rounded border border-white/[0.08] bg-[#09090B] px-2 py-0.5 font-mono text-[10px] text-zinc-400">
              {orgConfig?.storage_backend ?? "sqlite"}
            </span>
          </div>

          <form onSubmit={handleSaveOrg} className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              type="text"
              value={orgNameInput}
              onChange={(e) => setOrgNameInput(e.target.value)}
              placeholder="Organization Name"
              className="sm:col-span-2 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-white/[0.25] focus:outline-none"
            />
            <div className="flex gap-1.5">
              <input
                type="text"
                value={orgEnvInput}
                onChange={(e) => setOrgEnvInput(e.target.value)}
                placeholder="production"
                className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-white/[0.25] focus:outline-none"
              />
              <button
                type="submit"
                disabled={savingOrg}
                className="shrink-0 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-60"
              >
                Save
              </button>
            </div>
          </form>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-white/[0.06] bg-[#09090B] p-2.5 text-xs">
            <div className="flex items-center gap-2">
              <KeyRound className="h-3.5 w-3.5 text-zinc-400" />
              <div>
                <div className="font-mono text-[11px] text-zinc-200">
                  {orgConfig?.ingest_api_key_configured
                    ? `Key: ${orgConfig.masked_ingest_api_key}`
                    : "No Ingestion API Key configured"}
                </div>
                <div className="text-[10px] text-zinc-500">
                  {orgConfig?.enforce_ingest_key
                    ? "Enforced on /api/v1/ingest*"
                    : "Open ingestion (enable key for public prod)"}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={savingOrg}
                onClick={handleGenerateApiKey}
                className="rounded border border-white/[0.12] bg-[#141418] px-2 py-1 font-mono text-[10px] text-zinc-200 hover:border-white/[0.25]"
              >
                {orgConfig?.ingest_api_key_configured ? "Rotate Key" : "Generate Key"}
              </button>
              {orgConfig?.ingest_api_key_configured && (
                <button
                  type="button"
                  disabled={savingOrg}
                  onClick={handleToggleKeyEnforcement}
                  className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] ${
                    orgConfig.enforce_ingest_key
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                      : "border-white/[0.08] bg-[#09090B] text-zinc-400"
                  }`}
                >
                  <ShieldCheck className="h-3 w-3" />
                  {orgConfig.enforce_ingest_key ? "Enforced" : "Optional"}
                </button>
              )}
            </div>
          </div>

          {revealedKey && (
            <div className="flex items-center justify-between gap-2 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 font-mono text-[11px] text-emerald-300">
              <span className="truncate">{revealedKey}</span>
              <button
                type="button"
                onClick={() => handleCopy(revealedKey, "apikey")}
                className="shrink-0 rounded bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-200"
              >
                {copiedKey === "apikey" ? "Copied" : "Copy Key"}
              </button>
            </div>
          )}

          {/* Workspace Admin Passcode Lock */}
          <form
            onSubmit={handleSetAdminPasscode}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-white/[0.06] bg-[#09090B] p-2.5 text-xs"
          >
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5 font-mono text-[11px] text-zinc-200">
                <ShieldCheck className="h-3.5 w-3.5 text-zinc-400" />
                <span>
                  {orgConfig?.admin_auth_required
                    ? "Dashboard Locked (Passcode Required)"
                    : "Dashboard Public (Set Admin Passcode)"}
                </span>
              </div>
              <input
                type="password"
                value={adminPasscodeInput}
                onChange={(e) => setAdminPasscodeInput(e.target.value)}
                placeholder="Min 8-char admin passcode"
                className="mt-1.5 w-full rounded border border-white/[0.08] bg-[#0E0E11] px-2 py-1 font-mono text-[11px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
              />
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="submit"
                disabled={savingOrg || adminPasscodeInput.trim().length < 8}
                className="rounded border border-white/[0.12] bg-[#141418] px-2.5 py-1 font-mono text-[10px] text-zinc-200 hover:border-white/[0.25] disabled:opacity-50"
              >
                {orgConfig?.admin_auth_required ? "Update Lock" : "Lock UI"}
              </button>
              {orgConfig?.admin_auth_required && (
                <button
                  type="button"
                  disabled={savingOrg}
                  onClick={handleDisableAdminPasscode}
                  className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-1 font-mono text-[10px] text-rose-300"
                >
                  Unlock
                </button>
              )}
            </div>
          </form>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-2 text-[11px] text-zinc-500">
            <span>
              {orgConfig?.is_ephemeral_storage
                ? "Vercel serverless uses ephemeral /tmp SQLite; connect Render or external DB for 24/7 storage."
                : "Persistent local SQLite storage active."}
            </span>
            <button
              type="button"
              onClick={handleResetCleanOrg}
              className="font-mono text-[10px] text-rose-400 hover:underline"
            >
              Clear Workspace Data
            </button>
          </div>
        </div>

        {/* Live HTTP / API Endpoint Monitor */}
        <div className="space-y-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-emerald-400" />
              <span className="text-xs font-semibold text-zinc-100">
                Live URL &amp; API Endpoint SLA Monitor ({endpoints.length})
              </span>
            </div>
            {endpoints.length > 0 && (
              <button
                type="button"
                disabled={probingEps}
                onClick={handleProbeAll}
                className="inline-flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-[10px] text-emerald-400 hover:bg-emerald-500/20"
              >
                <RefreshCw className={`h-3 w-3 ${probingEps ? "animate-spin" : ""}`} />
                {probingEps ? "Probing..." : "Probe All Now"}
              </button>
            )}
          </div>

          <form onSubmit={handleAddEndpoint} className="grid grid-cols-1 gap-2 sm:grid-cols-12">
            <input
              type="text"
              value={epUrl}
              onChange={(e) => setEpUrl(e.target.value)}
              placeholder="https://your-app.com/api/health"
              className="sm:col-span-5 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-white/[0.25] focus:outline-none"
            />
            <input
              type="text"
              value={epService}
              onChange={(e) => setEpService(e.target.value)}
              placeholder="service (web-api)"
              className="sm:col-span-3 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-white/[0.25] focus:outline-none"
            />
            <input
              type="text"
              value={epTenant}
              onChange={(e) => setEpTenant(e.target.value)}
              placeholder="Tenant (optional)"
              className="sm:col-span-2 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-white/[0.25] focus:outline-none"
            />
            <button
              type="submit"
              disabled={addingEp || !epUrl.trim()}
              className="sm:col-span-2 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-60"
            >
              {addingEp ? "Probing..." : "Add & Probe"}
            </button>
          </form>

          {endpoints.length === 0 ? (
            <div className="rounded border border-dashed border-white/[0.08] bg-[#09090B]/60 px-3 py-4 text-center text-xs text-zinc-500">
              Add any production website or API URL above to measure real HTTP latency, status codes, and SLA breaches into Command Center.
            </div>
          ) : (
            <div className="max-h-44 space-y-1.5 overflow-y-auto pr-1">
              {endpoints.map((ep) => {
                const healthy = (ep.last_status_code ?? 200) < 400 && (ep.last_latency_ms ?? 0) <= ep.sla_ms;
                return (
                  <div
                    key={ep.endpoint_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-white/[0.08] bg-[#09090B] px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`h-1.5 w-1.5 rounded-full ${healthy ? "bg-emerald-400" : "bg-rose-500"}`} />
                        <span className="truncate font-mono font-medium text-zinc-100">{ep.service_name}</span>
                        <span className="truncate font-mono text-[11px] text-zinc-400">{ep.url}</span>
                      </div>
                      {ep.tenant_name && (
                        <div className="mt-0.5 pl-3.5 text-[10px] text-zinc-500">
                          Tenant: {ep.tenant_name} • SLA &lt; {ep.sla_ms}ms
                        </div>
                      )}
                    </div>
                    <div className="flex items-center gap-2 font-mono text-[11px]">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          healthy ? "bg-emerald-500/10 text-emerald-400" : "bg-rose-500/15 text-rose-400"
                        }`}
                      >
                        HTTP {ep.last_status_code ?? "—"}
                      </span>
                      <span className="text-zinc-300">
                        {ep.last_latency_ms !== null ? `${ep.last_latency_ms.toFixed(0)}ms` : "—"}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleDeleteEndpoint(ep.endpoint_id)}
                        className="text-zinc-500 hover:text-rose-400"
                        title="Remove endpoint"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* 3 Live Data Source Panels */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* 1. Live GitHub Repo Poller (30s) */}
        <div className="flex flex-col justify-between space-y-4 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-zinc-300" />
                <span className="text-xs font-semibold text-zinc-100">
                  Live GitHub Repo Poller (30s)
                </span>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] ${
                  ghStatus?.polling_active
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-white/[0.08] bg-[#09090B] text-zinc-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    ghStatus?.polling_active ? "bg-emerald-400 animate-pulse" : "bg-zinc-600"
                  }`}
                />
                {ghStatus?.polling_active ? "POLLING 30S" : "STANDBY"}
              </span>
            </div>

            <form onSubmit={handleConnectGitHub} className="space-y-2.5">
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                  Repository (owner/repo)
                </label>
                <input
                  value={repo}
                  onChange={(e) => setRepo(e.target.value)}
                  placeholder="Kusuma-Ramesh/margin-radar"
                  className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                  Optional GitHub Token (higher rate limit)
                </label>
                <input
                  type="password"
                  value={ghToken}
                  onChange={(e) => setGhToken(e.target.value)}
                  placeholder="ghp_... (optional for public repos)"
                  className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div className="flex items-center gap-2 pt-1">
                <button
                  type="submit"
                  disabled={ghConnecting || !repo.trim()}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
                >
                  {ghConnecting ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Connecting...
                    </>
                  ) : (
                    <>
                      <GitCommitHorizontal className="h-3.5 w-3.5" />
                      Start 30s Poller
                    </>
                  )}
                </button>
                {ghStatus?.polling_active && (
                  <button
                    type="button"
                    onClick={handleDisconnectGitHub}
                    title="Stop GitHub poller"
                    className="rounded-md border border-white/[0.08] bg-[#09090B] p-1.5 text-zinc-400 hover:text-rose-400"
                  >
                    <Power className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </form>

            {ghError && (
              <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2 text-[11px] text-rose-300">
                {ghError}
              </div>
            )}
          </div>

          <div className="space-y-1 border-t border-white/[0.06] pt-3 font-mono text-[11px] text-zinc-400">
            <div className="flex justify-between">
              <span>Last Synced SHA:</span>
              <span className="text-zinc-200">
                {ghStatus?.last_seen_sha ? ghStatus.last_seen_sha.slice(0, 7) : "—"}
              </span>
            </div>
            <div className="flex justify-between">
              <span>Commits Tracked:</span>
              <span className="text-zinc-200">{ghStatus?.commits_synced_total ?? 0}</span>
            </div>
            <div className="flex justify-between">
              <span>Next Poll:</span>
              <span className="text-emerald-400">
                {ghStatus?.polling_active && ghCountdown !== null
                  ? `in ${ghCountdown}s`
                  : "Paused"}
              </span>
            </div>
          </div>
        </div>

        {/* 2. Live PostgreSQL pg_stat_statements Monitor (10s) */}
        <div className="flex flex-col justify-between space-y-4 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-zinc-300" />
                <span className="text-xs font-semibold text-zinc-100">
                  PostgreSQL pg_stat_statements
                </span>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] ${
                  pgStatus?.polling_active
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-white/[0.08] bg-[#09090B] text-zinc-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    pgStatus?.polling_active ? "bg-emerald-400 animate-pulse" : "bg-zinc-600"
                  }`}
                />
                {pgStatus?.polling_active ? "LIVE 10S" : "STANDBY"}
              </span>
            </div>

            <form onSubmit={handleConnectPostgres} className="space-y-2.5">
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                  PostgreSQL / Neon / Supabase DSN
                </label>
                <input
                  type="password"
                  value={pgUrl}
                  onChange={(e) => setPgUrl(e.target.value)}
                  placeholder="postgresql://user:pass@host:5432/dbname"
                  className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                  Poll Interval (seconds)
                </label>
                <input
                  type="number"
                  min={3}
                  max={300}
                  value={pgInterval}
                  onChange={(e) => setPgInterval(Number(e.target.value))}
                  className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-100 focus:border-zinc-500 focus:outline-none"
                />
              </div>

              <div className="flex items-center gap-2 pt-1">
                <button
                  type="submit"
                  disabled={pgConnecting || !pgUrl.trim()}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
                >
                  {pgConnecting ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Testing...
                    </>
                  ) : (
                    <>
                      <Database className="h-3.5 w-3.5" />
                      Connect &amp; Test
                    </>
                  )}
                </button>
                {pgStatus?.polling_active && (
                  <button
                    type="button"
                    onClick={handleDisconnectPostgres}
                    title="Disconnect PostgreSQL"
                    className="rounded-md border border-white/[0.08] bg-[#09090B] p-1.5 text-zinc-400 hover:text-rose-400"
                  >
                    <Power className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </form>

            {pgError && (
              <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2 text-[11px] text-rose-300">
                {pgError}
              </div>
            )}
            {pgStatus?.last_error && !pgError && (
              <div className="rounded border border-white/[0.08] bg-[#09090B] p-2 text-[11px] text-zinc-400">
                {pgStatus.last_error}
              </div>
            )}
          </div>

          <div className="space-y-1 border-t border-white/[0.06] pt-3 font-mono text-[11px] text-zinc-400">
            <div className="flex justify-between">
              <span>pg_stat_statements:</span>
              <span className="text-zinc-200">
                {pgStatus?.connected
                  ? pgStatus.pg_stat_statements_enabled
                    ? "Enabled"
                    : "Activity Fallback"
                  : "Not Connected"}
              </span>
            </div>
            <div className="flex justify-between">
              <span>Queries Tracked:</span>
              <span className="text-zinc-200">{pgStatus?.queries_tracked ?? 0}</span>
            </div>
            <div className="flex justify-between">
              <span>Next Poll:</span>
              <span className="text-emerald-400">
                {pgStatus?.polling_active && pgCountdown !== null
                  ? `in ${pgCountdown}s`
                  : "Paused"}
              </span>
            </div>
          </div>
        </div>

        {/* 3. Live Microservice SDK Stream (Port 8001) */}
        <div className="flex flex-col justify-between space-y-4 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-zinc-300" />
                <span className="text-xs font-semibold text-zinc-100">
                  Live Microservice SDK (:8001)
                </span>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] ${
                  apiConnector?.connected
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-white/[0.08] bg-[#09090B] text-zinc-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    apiConnector?.connected ? "bg-emerald-400 animate-pulse" : "bg-zinc-600"
                  }`}
                />
                {apiConnector?.connected ? "RECEIVING" : "STANDBY"}
              </span>
            </div>

            <p className="text-xs text-zinc-400">
              Start the instrumented FastAPI SaaS microservice on port{" "}
              <code className="font-mono text-zinc-200">8001</code> and fire concurrent traffic to stream authentic HTTP &amp; SQL telemetry into{" "}
              <code className="font-mono text-zinc-200">POST /api/v1/ingest/batch</code>.
            </p>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-[11px] text-zinc-400">
                <span className="font-mono">1. Start Target Service (:8001)</span>
                <button
                  type="button"
                  onClick={() => handleCopy(TARGET_SERVICE_CMD, "svc_cmd")}
                  className="inline-flex items-center gap-1 text-[10px] text-zinc-300 hover:text-white"
                >
                  {copiedKey === "svc_cmd" ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                  Copy
                </button>
              </div>
              <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-2 font-mono text-[10px] text-zinc-300">
                {TARGET_SERVICE_CMD}
              </pre>

              <div className="flex items-center justify-between text-[11px] text-zinc-400">
                <span className="font-mono">2. Run Concurrent Traffic</span>
                <button
                  type="button"
                  onClick={() => handleCopy(LOAD_RUNNER_CMD, "load_cmd")}
                  className="inline-flex items-center gap-1 text-[10px] text-zinc-300 hover:text-white"
                >
                  {copiedKey === "load_cmd" ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                  Copy
                </button>
              </div>
              <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-2 font-mono text-[10px] text-zinc-300">
                {LOAD_RUNNER_CMD}
              </pre>
            </div>
          </div>

          <div className="space-y-1 border-t border-white/[0.06] pt-3 font-mono text-[11px] text-zinc-400">
            <div className="flex justify-between">
              <span>Events Received:</span>
              <span className="text-zinc-200">{apiConnector?.events_count ?? 0}</span>
            </div>
            <div className="flex justify-between">
              <span>Last Event:</span>
              <span className="text-zinc-200">
                {apiConnector?.last_event_at
                  ? apiConnector.last_event_at.replace("T", " ").replace("Z", " UTC")
                  : "Never"}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Synced GitHub Commits Result + Drop-in SDK & Webhook Reference */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-6">
          <div className="mb-2 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-100">
              <Webhook className="h-3.5 w-3.5 text-zinc-400" />
              GitHub Push Webhook Endpoint
            </span>
            <button
              type="button"
              onClick={() => handleCopy(webhookUrl, "wh")}
              className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 text-[11px] text-zinc-300 hover:border-white/[0.2]"
            >
              {copiedKey === "wh" ? (
                <>
                  <Check className="h-3 w-3 text-emerald-400" /> Copied
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" /> Copy URL
                </>
              )}
            </button>
          </div>
          <div className="rounded border border-white/[0.06] bg-[#070709] px-3 py-2 font-mono text-xs text-zinc-200">
            {webhookUrl}
          </div>

          {ghResult && (
            <div className="mt-4 space-y-2 border-t border-white/[0.08] pt-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono text-zinc-200">
                  {ghResult.repo}: {ghResult.synced_commits_count} commits ({ghResult.flagged_commits_count} flagged)
                </span>
                <Link
                  href="/"
                  className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-400 hover:underline"
                >
                  Open Command Center
                  <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
              <div className="max-h-52 space-y-1.5 overflow-y-auto pr-1">
                {ghResult.commits.map((c) => (
                  <div
                    key={c.sha}
                    className="rounded border border-white/[0.08] bg-[#09090B] p-2 text-xs"
                  >
                    <div className="flex items-center justify-between font-mono text-[11px]">
                      <span className="text-zinc-200">
                        {c.short_sha} • {c.author}
                      </span>
                      <div className="flex items-center gap-2">
                        {c.risk_score > 0 ? (
                          <span className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] text-rose-400">
                            RISK {c.risk_score}
                          </span>
                        ) : (
                          <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-400">
                            CLEAN
                          </span>
                        )}
                        <a href={c.html_url} target="_blank" rel="noreferrer" className="text-zinc-400 hover:text-white">
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    </div>
                    <div className="mt-0.5 truncate text-zinc-300">{c.message}</div>
                    {c.findings.length > 0 && (
                      <div className="mt-1 flex items-center gap-1 font-mono text-[10px] text-rose-400">
                        <AlertTriangle className="h-3 w-3" />
                        {c.findings.map((f) => f.rule_id).join(", ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-6">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-100">
              <Terminal className="h-3.5 w-3.5 text-zinc-400" />
              Drop-In Multi-Stack Telemetry SDK
            </span>
            <div className="flex items-center gap-1.5">
              <div className="flex items-center rounded border border-white/[0.08] bg-[#09090B] p-0.5 font-mono text-[10px]">
                {(
                  [
                    { id: "python", label: "Python" },
                    { id: "node", label: "Node / Next.js" },
                    { id: "curl", label: "cURL" },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSdkTab(t.id)}
                    className={`rounded px-2 py-0.5 transition ${
                      sdkTab === t.id
                        ? "bg-[#141418] text-zinc-100"
                        : "text-zinc-500 hover:text-zinc-300"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => handleCopy(sdkSnippet, "sdk")}
                className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 text-[11px] text-zinc-300 hover:border-white/[0.2]"
              >
                {copiedKey === "sdk" ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-400" /> Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" /> Copy
                  </>
                )}
              </button>
            </div>
          </div>
          <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-3 font-mono text-[11px] leading-relaxed text-zinc-300">
            {sdkSnippet}
          </pre>
        </div>
      </div>
    </div>
  );
}
