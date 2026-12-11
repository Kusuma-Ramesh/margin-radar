"use client";

import React from "react";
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

  return (
    <div className="space-y-4">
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
