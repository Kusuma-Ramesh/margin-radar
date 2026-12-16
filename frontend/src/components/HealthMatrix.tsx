"use client";

import React, { useState } from "react";
import { ServiceSummary, TenantSummary, formatCurrency } from "@/lib/api";

interface HealthMatrixProps {
  services: ServiceSummary[];
  tenants: TenantSummary[];
}

export function HealthMatrix({ services, tenants }: HealthMatrixProps) {
  const [tab, setTab] = useState<"services" | "accounts">("services");

  return (
    <div className="flex h-full flex-col rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <span className="text-[13px] font-semibold text-zinc-100">
          Health &amp; Burn Matrix
        </span>

        <div className="flex items-center rounded-md border border-white/[0.08] bg-[#09090B] p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setTab("services")}
            className={`rounded px-2 py-1 font-medium transition ${
              tab === "services"
                ? "bg-[#141418] text-zinc-100"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            Cloud Services
          </button>
          <button
            type="button"
            onClick={() => setTab("accounts")}
            className={`rounded px-2 py-1 font-medium transition ${
              tab === "accounts"
                ? "bg-[#141418] text-zinc-100"
                : "text-zinc-500 hover:text-zinc-300"
            }`}
          >
            Enterprise Accounts
          </button>
        </div>
      </div>

      <div className="flex-1 divide-y divide-white/[0.06]">
        {tab === "services" && services.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center px-3 text-center text-xs text-zinc-500">
            <span>No live services ingested yet.</span>
            <span className="mt-1 text-[11px] text-zinc-600">
              Monitor a URL, connect Postgres, or stream SDK infra metrics.
            </span>
          </div>
        ) : tab === "accounts" && tenants.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center px-3 text-center text-xs text-zinc-500">
            <span>No enterprise tenant traffic ingested yet.</span>
            <span className="mt-1 text-[11px] text-zinc-600">
              Send tenant API logs via POST /api/v1/ingest/batch or attach an SLA endpoint.
            </span>
          </div>
        ) : tab === "services"
          ? services.map((svc) => {
              const barPct = Math.min(100, Math.max(8, svc.cpu_pct));
              const barColor =
                svc.status === "leaking"
                  ? "bg-rose-500"
                  : svc.status === "elevated"
                  ? "bg-zinc-300"
                  : "bg-emerald-500";
              return (
                <div key={svc.service_name} className="py-2.5 first:pt-1 last:pb-0">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          svc.status === "leaking"
                            ? "bg-rose-500"
                            : svc.status === "elevated"
                            ? "bg-zinc-400"
                            : "bg-emerald-500"
                        }`}
                      />
                      <span className="truncate font-mono text-xs font-medium text-zinc-100">
                        {svc.service_name}
                      </span>
                    </div>
                    <div className="shrink-0 font-mono text-xs font-semibold text-zinc-100">
                      ${svc.current_hourly_cost_usd.toFixed(2)}/hr
                    </div>
                  </div>
                  <div className="mt-1.5 flex items-center justify-between gap-3">
                    <div className="h-1 flex-1 overflow-hidden rounded-full bg-zinc-800">
                      <div
                        className={`h-full rounded-full ${barColor}`}
                        style={{ width: `${barPct}%` }}
                      />
                    </div>
                    <span className="w-28 text-right font-mono text-[10px] text-zinc-400">
                      CPU {svc.cpu_pct}% •{" "}
                      <span
                        className={
                          svc.delta_pct > 25 ? "text-rose-400" : "text-zinc-400"
                        }
                      >
                        {svc.delta_pct >= 0 ? "+" : ""}
                        {svc.delta_pct.toFixed(0)}%
                      </span>
                    </span>
                  </div>
                </div>
              );
            })
          : tenants.map((ten) => {
              const barColor =
                ten.status === "at_risk"
                  ? "bg-rose-500"
                  : ten.status === "degraded"
                  ? "bg-zinc-400"
                  : "bg-emerald-500";
              return (
                <div key={ten.tenant_id} className="py-2.5 first:pt-1 last:pb-0">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          ten.status === "at_risk"
                            ? "bg-rose-500"
                            : ten.status === "degraded"
                            ? "bg-zinc-400"
                            : "bg-emerald-500"
                        }`}
                      />
                      <span className="truncate font-medium text-zinc-100">
                        {ten.tenant_name}
                      </span>
                      <span className="font-mono text-[10px] text-zinc-500">
                        {ten.tier}
                      </span>
                    </div>
                    <span className="shrink-0 font-mono text-xs font-semibold text-zinc-100">
                      {formatCurrency(ten.arr_usd, true)}
                    </span>
                  </div>
                  <div className="mt-1.5 flex items-center justify-between gap-3">
                    <div className="h-1 flex-1 overflow-hidden rounded-full bg-zinc-800">
                      <div
                        className={`h-full rounded-full ${barColor}`}
                        style={{ width: `${Math.max(8, ten.health_score)}%` }}
                      />
                    </div>
                    <span className="w-36 text-right font-mono text-[10px] text-zinc-400">
                      H:{ten.health_score.toFixed(0)}% • Err:{ten.current_error_rate_pct}%
                    </span>
                  </div>
                </div>
              );
            })}
      </div>
    </div>
  );
}
