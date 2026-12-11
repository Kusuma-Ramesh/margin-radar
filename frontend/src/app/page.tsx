"use client";

import React from "react";
import Link from "next/link";
import { Activity, ArrowRight, Loader2, PlugZap, Radio } from "lucide-react";
import { KpiHeader } from "@/components/KpiHeader";
import { TelemetryChart } from "@/components/TelemetryChart";
import { HealthMatrix } from "@/components/HealthMatrix";
import { IncidentTable } from "@/components/IncidentTable";
import { IncidentDrawer } from "@/components/IncidentDrawer";
import { useTelemetry } from "@/components/TelemetryProvider";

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
  } = useTelemetry();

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
  const showEmptyLiveBanner =
    isLiveReal && data.incidents.length === 0 && !hasRealEvents;

  return (
    <div className="space-y-4">
      {/* Empty-State Banner when LIVE_REAL has no incoming real traffic yet */}
      {showEmptyLiveBanner && (
        <div className="flex flex-col justify-between gap-4 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 sm:flex-row sm:items-center">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="inline-flex h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                LIVE_REAL MODE ACTIVE
              </span>
              <span className="text-xs text-zinc-400">
                • Zero synthetic demo incidents shown
              </span>
            </div>
            <p className="text-xs text-zinc-300">
              Awaiting real incoming telemetry from your GitHub poller, PostgreSQL{" "}
              <code className="font-mono text-zinc-200">pg_stat_statements</code>, or microservice SDK. Trigger an immediate real DB + GitHub API probe or configure connectors.
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={isProbing}
              onClick={runLiveProbe}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
            >
              {isProbing ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Probing Live Sources...
                </>
              ) : (
                <>
                  <Radio className="h-3.5 w-3.5" />
                  Send Live Probe Request
                </>
              )}
            </button>
            <Link
              href="/integrations"
              className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-white/[0.2]"
            >
              <PlugZap className="h-3.5 w-3.5" />
              <span>Data Sources</span>
              <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
        </div>
      )}

      {/* Subtle Real Telemetry Activity Bar when LIVE_REAL events exist without active incidents */}
      {isLiveReal && data.incidents.length === 0 && hasRealEvents && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-500/20 bg-[#0E0E11] px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-emerald-400" />
            <span className="font-medium text-zinc-200">
              {data.recent_stream_events.length} authentic real-time telemetry event(s) captured — all monitored surfaces within baseline thresholds.
            </span>
          </div>
          <div className="flex items-center gap-2">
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
