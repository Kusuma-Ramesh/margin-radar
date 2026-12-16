"use client";

import React, { useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DeploymentMarker, TelemetryPoint } from "@/lib/api";

interface TelemetryChartProps {
  timeseries: TelemetryPoint[];
  deployments: DeploymentMarker[];
}

type RangeKey = "48H" | "7D" | "14D";

function formatRelativeHour(hoursAgo: number): string {
  if (hoursAgo === 0) return "Now";
  if (hoursAgo % 24 === 0) return `-${hoursAgo / 24}d`;
  if (hoursAgo >= 24) {
    const d = Math.floor(hoursAgo / 24);
    const h = hoursAgo % 24;
    return `-${d}d ${h}h`;
  }
  return `-${hoursAgo}h`;
}

export function TelemetryChart({ timeseries, deployments }: TelemetryChartProps) {
  const [range, setRange] = useState<RangeKey>("7D");

  const filteredData = useMemo(() => {
    const sliceCount = range === "48H" ? 48 : range === "7D" ? 168 : timeseries.length;
    const sliced = timeseries.slice(-sliceCount);
    const total = sliced.length;
    return sliced.map((pt, idx) => {
      const hoursAgo = total - 1 - idx;
      return {
        ...pt,
        relLabel: formatRelativeHour(hoursAgo),
        hoursAgo,
      };
    });
  }, [timeseries, range]);

  const visibleDeployMarkers = useMemo(() => {
    const labelByTs = new Map(filteredData.map((d) => [d.timestamp, d.relLabel]));
    const seen = new Set<string>();
    const markers: { relLabel: string; sha: string; service: string }[] = [];
    for (const dep of deployments) {
      const relLabel = labelByTs.get(dep.timestamp);
      if (relLabel && !seen.has(relLabel)) {
        seen.add(relLabel);
        markers.push({
          relLabel,
          sha: dep.commit_sha,
          service: dep.service_name,
        });
      }
    }
    return markers;
  }, [filteredData, deployments]);

  return (
    <div className="flex flex-col rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:h-full">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-[13px] font-semibold text-zinc-100">
              Hourly Cloud Spend vs. Tenant Health
            </h2>
            <span className="rounded border border-white/[0.08] bg-[#141418] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
              72h Lagged Baseline
            </span>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-4 text-[11px] text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-rose-400" />
              Cloud Spend ($/hr)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-3 border-t border-dashed border-zinc-500" />
              Baseline ($/hr)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Tenant Health (%)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-0 border-l border-dashed border-zinc-400" />
              Git Deploy
            </span>
          </div>
        </div>

        <div className="flex items-center gap-0.5 rounded-md border border-white/[0.08] bg-[#09090B] p-0.5">
          {(["48H", "7D", "14D"] as RangeKey[]).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setRange(key)}
              className={`rounded px-2.5 py-1 font-mono text-[11px] font-medium transition ${
                range === key
                  ? "bg-[#141418] text-zinc-100"
                  : "text-zinc-500 hover:text-zinc-300"
              }`}
            >
              {key}
            </button>
          ))}
        </div>
      </div>

      <div className="h-[264px] min-h-[264px] w-full shrink-0 lg:flex-1">
        {filteredData.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center rounded border border-dashed border-white/[0.08] bg-[#09090B]/60 px-4 text-center">
            <span className="font-mono text-xs text-zinc-400">
              Awaiting live service or tenant telemetry points
            </span>
            <span className="mt-1 text-[11px] text-zinc-600">
              Probe a URL, ingest API/cloud metrics, or toggle Preview Demo to inspect baseline curves.
            </span>
          </div>
        ) : (
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={filteredData}
            margin={{ top: 14, right: 8, left: -8, bottom: 0 }}
          >
            <defs>
              <linearGradient id="cloudSpendNeutralGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#F43F5E" stopOpacity={0.22} />
                <stop offset="95%" stopColor="#F43F5E" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" vertical={false} />
            <XAxis
              dataKey="relLabel"
              stroke="#52525B"
              tick={{ fill: "#71717A", fontSize: 10 }}
              interval={range === "48H" ? 7 : range === "7D" ? 23 : 47}
            />
            <YAxis
              yAxisId="left"
              stroke="#71717A"
              tick={{ fill: "#71717A", fontSize: 10 }}
              tickFormatter={(v) => `$${v}`}
              width={48}
            />
            <YAxis
              yAxisId="right"
              orientation="right"
              domain={[0, 100]}
              stroke="#71717A"
              tick={{ fill: "#71717A", fontSize: 10 }}
              tickFormatter={(v) => `${v}%`}
              width={40}
            />
            <Tooltip
              cursor={{ stroke: "rgba(255,255,255,0.2)", strokeWidth: 1, strokeDasharray: "3 3" }}
              content={({ active, payload }) => {
                if (!active || !payload || payload.length === 0) return null;
                const d = payload[0].payload as TelemetryPoint & { relLabel: string };
                return (
                  <div className="rounded-md border border-white/[0.1] bg-[#09090B]/95 p-2.5 text-[11px] shadow-2xl backdrop-blur">
                    <div className="mb-1.5 flex items-center justify-between gap-4 border-b border-white/[0.08] pb-1">
                      <span className="font-mono font-semibold text-zinc-100">
                        {d.relLabel}
                      </span>
                      {d.is_anomaly && (
                        <span className="rounded bg-rose-500/20 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-rose-400">
                          ANOMALY
                        </span>
                      )}
                    </div>
                    <div className="space-y-1 font-mono">
                      <div className="flex justify-between gap-5">
                        <span className="text-zinc-400">Spend:</span>
                        <span className="font-semibold text-zinc-100">
                          ${d.total_cloud_cost_usd.toFixed(2)}/hr
                        </span>
                      </div>
                      <div className="flex justify-between gap-5">
                        <span className="text-zinc-500">Baseline:</span>
                        <span className="text-zinc-300">
                          ${d.baseline_cloud_cost_usd.toFixed(2)}/hr
                        </span>
                      </div>
                      <div className="flex justify-between gap-5">
                        <span className="text-emerald-400">Tenant Health:</span>
                        <span className="font-semibold text-zinc-100">
                          {d.avg_tenant_health_score.toFixed(1)}%
                        </span>
                      </div>
                      <div className="flex justify-between gap-5">
                        <span className="text-zinc-500">Error / p95:</span>
                        <span className="text-zinc-300">
                          {d.avg_error_rate_pct.toFixed(2)}% • {d.avg_p95_latency_ms.toFixed(0)}ms
                        </span>
                      </div>
                    </div>
                  </div>
                );
              }}
            />

            {visibleDeployMarkers.map((m) => (
              <ReferenceLine
                key={`${m.relLabel}_${m.sha}`}
                yAxisId="left"
                x={m.relLabel}
                stroke="rgba(255,255,255,0.28)"
                strokeDasharray="3 3"
                label={{
                  value: m.sha,
                  position: "top",
                  fill: "#A1A1AA",
                  fontSize: 9,
                }}
              />
            ))}

            <Area
              yAxisId="left"
              type="monotone"
              dataKey="total_cloud_cost_usd"
              stroke="#F43F5E"
              strokeWidth={1.5}
              fill="url(#cloudSpendNeutralGrad)"
              isAnimationActive={false}
            />
            <Line
              yAxisId="left"
              type="monotone"
              dataKey="baseline_cloud_cost_usd"
              stroke="#52525B"
              strokeWidth={1.25}
              strokeDasharray="4 4"
              dot={false}
              isAnimationActive={false}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="avg_tenant_health_score"
              stroke="#10B981"
              strokeWidth={1.5}
              dot={false}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
