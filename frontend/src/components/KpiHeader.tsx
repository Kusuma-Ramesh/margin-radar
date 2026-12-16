"use client";

import React, { useMemo } from "react";
import { KpiSummary, TelemetryPoint, formatCurrency } from "@/lib/api";

interface KpiHeaderProps {
  kpis: KpiSummary;
  timeseries: TelemetryPoint[];
}

function MiniSparkline({
  values,
  stroke,
  fill,
  id,
}: {
  values: number[];
  stroke: string;
  fill: string;
  id: string;
}) {
  const pathData = useMemo(() => {
    if (values.length < 2) return { line: "", area: "" };
    const w = 80;
    const h = 24;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const pts = values.map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const y = h - ((v - min) / span) * (h - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return {
      line: `M ${pts.join(" L ")}`,
      area: `M 0,${h} L ${pts.join(" L ")} L ${w},${h} Z`,
    };
  }, [values]);

  if (!pathData.line) return null;

  return (
    <svg width="80" height="24" viewBox="0 0 80 24" className="shrink-0 overflow-visible">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={fill} stopOpacity={0.28} />
          <stop offset="100%" stopColor={fill} stopOpacity={0.0} />
        </linearGradient>
      </defs>
      <path d={pathData.area} fill={`url(#${id})`} />
      <path d={pathData.line} fill="none" stroke={stroke} strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function KpiHeader({ kpis, timeseries }: KpiHeaderProps) {
  const recent = timeseries.slice(-24);
  const spendSeries = recent.map((p) => p.total_cloud_cost_usd);
  const riskSeries = recent.map((p) => Math.max(0, 100 - p.avg_tenant_health_score));
  const burnElevated = kpis.burn_delta_pct > 10;

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {/* 1. DAILY CLOUD BURN */}
      <div className="flex min-h-[92px] flex-col justify-between gap-2 rounded-lg border border-white/[0.08] bg-[#0E0E11] px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            DAILY CLOUD BURN
          </span>
          <span
            className={`shrink-0 whitespace-nowrap font-mono text-[10px] font-medium ${
              burnElevated ? "text-rose-400" : "text-emerald-400"
            }`}
          >
            {kpis.burn_delta_pct >= 0 ? "+" : ""}
            {kpis.burn_delta_pct.toFixed(1)}% vs base
          </span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate font-mono text-lg font-semibold tracking-tight text-zinc-100 tabular-nums xl:text-xl">
              {formatCurrency(kpis.daily_cloud_burn_usd)}
              <span className="ml-1 text-[11px] font-normal text-zinc-500">/day</span>
            </div>
            <div className="truncate font-mono text-[10px] text-zinc-500">
              Base {formatCurrency(kpis.baseline_daily_burn_usd)}/d
            </div>
          </div>
          <MiniSparkline
            id="kpi-burn-grad"
            values={spendSeries}
            stroke={burnElevated ? "#F43F5E" : "#A1A1AA"}
            fill={burnElevated ? "#F43F5E" : "#A1A1AA"}
          />
        </div>
      </div>

      {/* 2. ENTERPRISE ARR AT RISK */}
      <div className="flex min-h-[92px] flex-col justify-between gap-2 rounded-lg border border-white/[0.08] bg-[#0E0E11] px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            ENTERPRISE ARR AT RISK
          </span>
          <span
            className={`shrink-0 whitespace-nowrap font-mono text-[10px] font-medium ${
              kpis.at_risk_accounts_count > 0 ? "text-rose-400" : "text-emerald-400"
            }`}
          >
            {kpis.at_risk_accounts_count} At-Risk
          </span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate font-mono text-lg font-semibold tracking-tight text-zinc-100 tabular-nums xl:text-xl">
              {formatCurrency(kpis.arr_at_risk_usd)}
            </div>
            <div className="truncate font-mono text-[10px] text-zinc-500">
              Severity-weighted exposure
            </div>
          </div>
          <MiniSparkline
            id="kpi-arr-grad"
            values={riskSeries}
            stroke={kpis.arr_at_risk_usd > 0 ? "#F43F5E" : "#10B981"}
            fill={kpis.arr_at_risk_usd > 0 ? "#F43F5E" : "#10B981"}
          />
        </div>
      </div>

      {/* 3. ACTIVE MARGIN INCIDENTS */}
      <div className="flex min-h-[92px] flex-col justify-between gap-2 rounded-lg border border-white/[0.08] bg-[#0E0E11] px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            ACTIVE MARGIN INCIDENTS
          </span>
          <span
            className={`shrink-0 whitespace-nowrap font-mono text-[10px] font-medium ${
              kpis.critical_incidents_count > 0 ? "text-rose-400" : "text-zinc-400"
            }`}
          >
            {kpis.critical_incidents_count} Critical
          </span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate font-mono text-lg font-semibold tracking-tight text-zinc-100 tabular-nums xl:text-xl">
              {kpis.active_incidents_count}
              <span className="ml-1.5 text-[11px] font-normal text-zinc-500">open</span>
            </div>
            <div className="truncate font-mono text-[10px] text-zinc-500">
              FinOps + SLA Correlated
            </div>
          </div>
          <span className="shrink-0 whitespace-nowrap rounded border border-white/[0.08] bg-[#141418] px-2 py-0.5 font-mono text-[10px] text-zinc-400">
            Z ≥ 2.8σ
          </span>
        </div>
      </div>

      {/* 4. GROSS MARGIN PROTECTED */}
      <div className="flex min-h-[92px] flex-col justify-between gap-2 rounded-lg border border-white/[0.08] bg-[#0E0E11] px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[10px] font-medium uppercase tracking-wider text-zinc-400">
            GROSS MARGIN PROTECTED
          </span>
          <span className="shrink-0 whitespace-nowrap font-mono text-[10px] font-medium text-emerald-400">
            Health {kpis.net_margin_health_pct.toFixed(1)}%
          </span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate font-mono text-lg font-semibold tracking-tight text-emerald-400 tabular-nums xl:text-xl">
              {formatCurrency(kpis.margin_protected_usd)}
            </div>
            <div className="truncate font-mono text-[10px] text-zinc-500">
              Mitigated burn + saved ARR
            </div>
          </div>
          <span className="shrink-0 whitespace-nowrap rounded border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-400">
            GUARDRAILS
          </span>
        </div>
      </div>
    </div>
  );
}
