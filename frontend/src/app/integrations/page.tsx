"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Copy,
  Database,
  ExternalLink,
  GitBranch,
  GitCommitHorizontal,
  Loader2,
  PlugZap,
  Terminal,
  Webhook,
} from "lucide-react";
import {
  API_BASE,
  GitHubSyncResponse,
  syncGitHubConnector,
} from "@/lib/api";
import { useTelemetry } from "@/components/TelemetryProvider";

const SDK_SNIPPET = `from sdk.margin_radar_client import MarginRadarClient, fastapi_margin_middleware

mr = MarginRadarClient(
    base_url="${API_BASE}",
    service="aws-rds-prod",
    flush_interval_sec=2.0,
)

# 1. Drop-in FastAPI/Starlette HTTP middleware
app.middleware("http")(fastapi_margin_middleware(mr))

# 2. Or track individual SQL queries & tenant metrics
mr.track_request(
    tenant_id="ten_stark",
    tenant_name="Stark Logistics",
    arr_usd=600000,
    endpoint="/api/v2/ledger/export",
    status_code=200,
    latency_ms=42.5,
    sql_query="SELECT id, amount_cents FROM ledger_entries WHERE tenant_id = ? LIMIT 50",
    rows_scanned=50,
)`;

const CLI_SNIPPET = `python scripts/live_traffic_generator.py --url ${API_BASE} --rounds 8 --inject-slow-sql`;

export default function IntegrationsPage() {
  const { data, setDataMode, applyDashboard, showToast } = useTelemetry();
  const [repo, setRepo] = useState("tiangolo/fastapi");
  const [targetService, setTargetService] = useState("aws-rds-prod");
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState<GitHubSyncResponse | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const dataMode = data?.data_mode ?? "DEMO_SANDBOX";
  const connectors = data?.connectors ?? [];
  const webhookUrl = `${API_BASE}/api/webhooks/github`;

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // ignore
    }
  };

  const handleSyncGitHub = async (e: React.FormEvent) => {
    e.preventDefault();
    setSyncing(true);
    setSyncError(null);
    try {
      const res = await syncGitHubConnector(repo, 10, targetService);
      setSyncResult(res);
      applyDashboard(res.dashboard);
      showToast(
        `Synced ${res.synced_commits_count} real commits from ${res.repo} (${res.flagged_commits_count} flagged)`
      );
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Failed to sync GitHub repo");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Data Mode Switcher Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
        <div>
          <div className="flex items-center gap-2">
            <PlugZap className="h-4 w-4 text-emerald-400" />
            <h1 className="text-sm font-semibold text-zinc-100">
              Real Data Sources &amp; Live Integrations
            </h1>
          </div>
          <p className="mt-1 text-xs text-zinc-400">
            Connect live GitHub commit diff pipelines, drop-in application telemetry SDKs, and PostgreSQL query collectors.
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
            LIVE_REAL_SOURCES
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

      {/* Live Connector Status Cards */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        {connectors.map((c) => (
          <div
            key={c.connector_id}
            className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[10px] font-semibold text-zinc-400">
                {c.data_source}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] ${
                  c.connected
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-white/[0.08] bg-[#09090B] text-zinc-500"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    c.connected ? "bg-emerald-400" : "bg-zinc-600"
                  }`}
                />
                {c.connected ? "Connected" : "Standby"}
              </span>
            </div>
            <div className="mt-2 text-xs font-semibold text-zinc-100">{c.label}</div>
            <div className="mt-1 text-[11px] text-zinc-400">{c.details}</div>
            <div className="mt-3 flex items-center justify-between border-t border-white/[0.06] pt-2 font-mono text-[10px] text-zinc-500">
              <span>Events: {c.events_count}</span>
              <span>
                Last:{" "}
                {c.last_event_at
                  ? c.last_event_at.replace("T", " ").replace("Z", " UTC")
                  : "Never"}
              </span>
            </div>
          </div>
        ))}
      </div>

      {/* Split Grid: Connect Real GitHub Repo + Copy SDK & Webhook */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: Real GitHub Repo Poller */}
        <div className="space-y-4 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-6">
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-zinc-300" />
              <h2 className="text-xs font-semibold text-zinc-100">
                Connect Real GitHub Repository
              </h2>
            </div>
            <p className="mt-1 text-xs text-zinc-400">
              Fetches the latest 10 commits and diffs via GitHub REST API, scans patches with{" "}
              <code className="font-mono text-zinc-300">sql_analyzer.py</code>, and surfaces real findings in the Command Center.
            </p>
          </div>

          <form onSubmit={handleSyncGitHub} className="space-y-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <input
                value={repo}
                onChange={(e) => setRepo(e.target.value)}
                placeholder="owner/repo (e.g. tiangolo/fastapi)"
                className="sm:col-span-2 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-500 focus:outline-none"
              />
              <select
                value={targetService}
                onChange={(e) => setTargetService(e.target.value)}
                className="rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-2 font-mono text-xs text-zinc-200"
              >
                <option value="aws-rds-prod">aws-rds-prod</option>
                <option value="aws-eks-workers">aws-eks-workers</option>
                <option value="aws-s3-egress">aws-s3-egress</option>
                <option value="ai-inference-gpu">ai-inference-gpu</option>
              </select>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
                <span>Presets:</span>
                {["tiangolo/fastapi", "pallets/flask", "encode/httpx"].map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    onClick={() => setRepo(sample)}
                    className="rounded border border-white/[0.08] bg-[#09090B] px-2 py-0.5 font-mono text-[10px] text-zinc-300 hover:border-white/[0.2]"
                  >
                    {sample}
                  </button>
                ))}
              </div>

              <button
                type="submit"
                disabled={syncing || !repo.trim()}
                className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
              >
                {syncing ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Syncing Commits...
                  </>
                ) : (
                  <>
                    <GitCommitHorizontal className="h-3.5 w-3.5" />
                    Sync Real Commits
                  </>
                )}
              </button>
            </div>
          </form>

          {syncError && (
            <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
              {syncError}
            </div>
          )}

          {syncResult && (
            <div className="space-y-2.5 border-t border-white/[0.08] pt-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono text-zinc-200">
                  Synced {syncResult.synced_commits_count} commits ({syncResult.flagged_commits_count} flagged)
                </span>
                <Link
                  href="/"
                  className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-400 hover:underline"
                >
                  View in Command Center
                  <ArrowRight className="h-3 w-3" />
                </Link>
              </div>

              <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {syncResult.commits.map((c) => (
                  <div
                    key={c.sha}
                    className="rounded border border-white/[0.08] bg-[#09090B] p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="rounded bg-[#141418] px-1.5 py-0.5 text-zinc-200">
                          {c.short_sha}
                        </span>
                        <span className="truncate text-zinc-400">{c.author}</span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {c.risk_score > 0 ? (
                          <span className="rounded border border-rose-500/30 bg-rose-500/10 px-1.5 py-0.5 text-[10px] text-rose-400">
                            RISK {c.risk_score}
                          </span>
                        ) : (
                          <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-400">
                            CLEAN
                          </span>
                        )}
                        <a
                          href={c.html_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-zinc-400 hover:text-zinc-100"
                        >
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    </div>
                    <div className="mt-1 truncate text-zinc-200">{c.message}</div>
                    {c.findings.length > 0 && (
                      <div className="mt-1.5 flex items-center gap-1.5 font-mono text-[10px] text-rose-400">
                        <AlertTriangle className="h-3 w-3" />
                        <span>{c.findings.map((f) => f.rule_id).join(", ")}</span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right: Webhook URL + Drop-In SDK + Live Traffic Generator */}
        <div className="space-y-4 lg:col-span-6">
          {/* GitHub Push Webhook Endpoint */}
          <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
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
            <p className="mt-2 text-[11px] text-zinc-400">
              Configure <code className="font-mono text-zinc-300">Content-Type: application/json</code> and optional{" "}
              <code className="font-mono text-zinc-300">GITHUB_WEBHOOK_SECRET</code> for{" "}
              <code className="font-mono text-zinc-300">X-Hub-Signature-256</code> verification.
            </p>
          </div>

          {/* Drop-In Python SDK */}
          <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-100">
                <Database className="h-3.5 w-3.5 text-zinc-400" />
                Drop-In Telemetry SDK (<code className="font-mono text-zinc-300">sdk/margin_radar_client.py</code>)
              </span>
              <button
                type="button"
                onClick={() => handleCopy(SDK_SNIPPET, "sdk")}
                className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 text-[11px] text-zinc-300 hover:border-white/[0.2]"
              >
                {copiedKey === "sdk" ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-400" /> Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" /> Copy Snippet
                  </>
                )}
              </button>
            </div>
            <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-3 font-mono text-[11px] leading-relaxed text-zinc-300">
              {SDK_SNIPPET}
            </pre>
          </div>

          {/* Live Traffic Generator CLI */}
          <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-100">
                <Terminal className="h-3.5 w-3.5 text-zinc-400" />
                Real SQL Traffic Generator CLI
              </span>
              <button
                type="button"
                onClick={() => handleCopy(CLI_SNIPPET, "cli")}
                className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 text-[11px] text-zinc-300 hover:border-white/[0.2]"
              >
                {copiedKey === "cli" ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-400" /> Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" /> Copy CLI
                  </>
                )}
              </button>
            </div>
            <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] px-3 py-2 font-mono text-[11px] text-zinc-300">
              {CLI_SNIPPET}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
}
