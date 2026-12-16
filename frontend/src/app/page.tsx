"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  GitBranch,
  Globe,
  Loader2,
  PlugZap,
  Radio,
  RefreshCw,
} from "lucide-react";
import { KpiHeader } from "@/components/KpiHeader";
import { TelemetryChart } from "@/components/TelemetryChart";
import { HealthMatrix } from "@/components/HealthMatrix";
import { IncidentTable } from "@/components/IncidentTable";
import { IncidentDrawer } from "@/components/IncidentDrawer";
import { useTelemetry } from "@/components/TelemetryProvider";
import { addMonitoredEndpoint, connectGitHubPoller } from "@/lib/api";

export default function CommandCenterPage() {
  const {
    data,
    loading,
    selectedIncident,
    setSelectedIncidentId,
    updateIncident,
    busyIncidentId,
    runLiveProbe,
    isProbing,
    pollNow,
    isPolling,
    applyDashboard,
    setDataMode,
    showToast,
  } = useTelemetry();

  const [quickUrl, setQuickUrl] = useState("");
  const [quickSvc, setQuickSvc] = useState("production-api");
  const [quickAddingUrl, setQuickAddingUrl] = useState(false);

  const [quickRepo, setQuickRepo] = useState("");
  const [quickSyncingRepo, setQuickSyncingRepo] = useState(false);

  const handleQuickMonitorUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickUrl.trim()) return;
    setQuickAddingUrl(true);
    try {
      const res = await addMonitoredEndpoint({
        name: quickSvc.trim() || "Production API",
        url: quickUrl.trim(),
        service_name: quickSvc.trim() || "production-api",
        sla_ms: 800,
      });
      applyDashboard(res.dashboard);
      setQuickUrl("");
      showToast(`Live probe recorded for ${quickSvc || "endpoint"}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to probe endpoint URL");
    } finally {
      setQuickAddingUrl(false);
    }
  };

  const handleQuickScanRepo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickRepo.trim()) return;
    setQuickSyncingRepo(true);
    try {
      const res = await connectGitHubPoller(quickRepo.trim(), undefined, 30, quickSvc.trim() || "production-api");
      applyDashboard(res.dashboard);
      setQuickRepo("");
      showToast(`Synced ${res.synced_commits_count} commit(s) from ${res.repo}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to sync GitHub repo");
    } finally {
      setQuickSyncingRepo(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[...Array(4)].map((_, i) => (
            <div
              key={i}
              className="h-[92px] animate-pulse rounded-lg border border-white/[0.08] bg-[#0E0E11]"
            />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="h-80 animate-pulse rounded-lg border border-white/[0.08] bg-[#0E0E11] lg:col-span-8" />
          <div className="h-80 animate-pulse rounded-lg border border-white/[0.08] bg-[#0E0E11] lg:col-span-4" />
        </div>
        <div className="h-64 animate-pulse rounded-lg border border-white/[0.08] bg-[#0E0E11]" />
      </div>
    );
  }

  if (!data) return null;

  const isLiveReal = data.data_mode === "LIVE_REAL_SOURCES";
  const hasRealEvents = data.recent_stream_events.length > 0;
  const hasRealSurface = data.services.length > 0 || data.tenants.length > 0;
  const showEmptyLiveBanner =
    isLiveReal && data.incidents.length === 0 && !hasRealEvents && !hasRealSurface;

  return (
    <div className="space-y-4">
      {/* Organization Onboarding Card when LIVE_REAL has no real data yet */}
      {showEmptyLiveBanner && (
        <div className="space-y-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                  LIVE_REAL WORKSPACE READY
                </span>
                <span className="text-xs text-zinc-400">
                  • Zero synthetic demo data — connect your organization&apos;s live sources
                </span>
              </div>
              <p className="text-xs text-zinc-300">
                Monitor any live URL/API endpoint, scan any GitHub repository for FinOps/SQL risks, or stream production traffic via API key.
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={isProbing}
                onClick={runLiveProbe}
                className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
              >
                {isProbing ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Probing...
                  </>
                ) : (
                  <>
                    <Radio className="h-3.5 w-3.5" />
                    Send Live Probe
                  </>
                )}
              </button>
              <Link
                href="/integrations"
                className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-white/[0.2]"
              >
                <PlugZap className="h-3.5 w-3.5" />
                <span>Full Org Setup &amp; SDK</span>
                <ArrowRight className="h-3 w-3" />
              </Link>
              <button
                type="button"
                onClick={() => setDataMode("DEMO_SANDBOX")}
                className="inline-flex items-center rounded-md border border-white/[0.08] bg-transparent px-2.5 py-1.5 font-mono text-[11px] text-zinc-400 transition hover:bg-[#141418] hover:text-zinc-200"
              >
                Preview Demo
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 border-t border-white/[0.06] pt-3 lg:grid-cols-2">
            <form onSubmit={handleQuickMonitorUrl} className="flex flex-wrap items-center gap-2">
              <div className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5">
                <Globe className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
                <input
                  type="text"
                  value={quickUrl}
                  onChange={(e) => setQuickUrl(e.target.value)}
                  placeholder="https://your-app.com/api/health"
                  className="w-full bg-transparent font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
              </div>
              <input
                type="text"
                value={quickSvc}
                onChange={(e) => setQuickSvc(e.target.value)}
                placeholder="service-name"
                className="w-28 rounded-md border border-white/[0.08] bg-[#09090B] px-2 py-1.5 font-mono text-xs text-zinc-200 placeholder:text-zinc-600 focus:outline-none"
              />
              <button
                type="submit"
                disabled={quickAddingUrl || !quickUrl.trim()}
                className="shrink-0 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 font-mono text-[11px] font-medium text-emerald-400 transition hover:bg-emerald-500/20 disabled:opacity-50"
              >
                {quickAddingUrl ? "Probing..." : "Monitor URL"}
              </button>
            </form>

            <form onSubmit={handleQuickScanRepo} className="flex flex-wrap items-center gap-2">
              <div className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5">
                <GitBranch className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
                <input
                  type="text"
                  value={quickRepo}
                  onChange={(e) => setQuickRepo(e.target.value)}
                  placeholder="owner/repo (e.g. tiangolo/fastapi)"
                  className="w-full bg-transparent font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={quickSyncingRepo || !quickRepo.trim()}
                className="shrink-0 rounded-md border border-white/[0.12] bg-[#141418] px-3 py-1.5 font-mono text-[11px] font-medium text-zinc-200 transition hover:border-white/[0.25] disabled:opacity-50"
              >
                {quickSyncingRepo ? "Scanning..." : "Scan GitHub Repo"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Subtle Real Telemetry Activity Bar when LIVE_REAL events exist without active incidents */}
      {isLiveReal && data.incidents.length === 0 && (hasRealEvents || hasRealSurface) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-500/20 bg-[#0E0E11] px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-emerald-400" />
            <span className="font-medium text-zinc-200">
              {data.recent_stream_events.length} authentic real-time telemetry event(s) captured
              {(data.monitored_endpoints?.length ?? 0) > 0
                ? ` • Monitoring ${data.monitored_endpoints?.length} endpoint(s)`
                : " — all monitored surfaces within baseline thresholds."}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {(data.monitored_endpoints?.length ?? 0) > 0 && (
              <button
                type="button"
                disabled={isPolling}
                onClick={pollNow}
                className="inline-flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-[11px] text-emerald-400 hover:bg-emerald-500/20"
              >
                <RefreshCw className={`h-3 w-3 ${isPolling ? "animate-spin" : ""}`} />
                {isPolling ? "Polling..." : "Poll Live Sources"}
              </button>
            )}
            <button
              type="button"
              disabled={isProbing}
              onClick={runLiveProbe}
              className="inline-flex items-center gap-1.5 rounded border border-white/[0.08] bg-[#141418] px-2.5 py-1 font-mono text-[11px] text-zinc-200 hover:border-white/[0.2]"
            >
              <Radio className="h-3 w-3 text-emerald-400" />
              {isProbing ? "Probing..." : "Send Live Probe"}
            </button>
            <Link
              href="/stream"
              className="font-mono text-[11px] text-emerald-400 hover:underline"
            >
              View Stream →
            </Link>
          </div>
        </div>
      )}

      {/* Row 1: 4 Compact Executive KPI Cards */}
      <KpiHeader kpis={data.kpis} timeseries={data.timeseries} />

      {/* Row 2: Asymmetric 12-Column Analytics Split (8 cols + 4 cols) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <TelemetryChart
            timeseries={data.timeseries}
            deployments={data.deployments}
          />
        </div>
        <div className="lg:col-span-4">
          <HealthMatrix services={data.services} tenants={data.tenants} />
        </div>
      </div>

      {/* Row 3: Ranked Incident Triage Table + Slide-Over Forensic Drawer */}
      <IncidentTable
        incidents={data.incidents}
        selectedIncidentId={selectedIncident?.id ?? null}
        onSelectIncident={(id) => setSelectedIncidentId(id)}
      />

      <IncidentDrawer
        incident={selectedIncident}
        onClose={() => setSelectedIncidentId(null)}
        onAction={updateIncident}
        busyIncidentId={busyIncidentId}
      />
    </div>
  );
}
