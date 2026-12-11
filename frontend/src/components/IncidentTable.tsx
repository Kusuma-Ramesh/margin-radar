"use client";

import React, { useMemo, useState } from "react";
import { ArrowRight, GitCommitHorizontal, Search } from "lucide-react";
import { Incident, IncidentCategory, formatCurrency } from "@/lib/api";

interface IncidentTableProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  onSelectIncident: (id: string) => void;
}

type CategoryFilter = "all" | IncidentCategory;

export function IncidentTable({
  incidents,
  selectedIncidentId,
  onSelectIncident,
}: IncidentTableProps) {
  const [filter, setFilter] = useState<CategoryFilter>("all");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    return incidents.filter((inc) => {
      if (filter !== "all" && inc.category !== filter) return false;
      if (!query.trim()) return true;
      const q = query.toLowerCase();
      return (
        inc.title.toLowerCase().includes(q) ||
        inc.service_name.toLowerCase().includes(q) ||
        (inc.evidence.correlated_deployment?.commit_sha ?? "").toLowerCase().includes(q)
      );
    });
  }, [incidents, filter, query]);

  return (
    <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11]">
      {/* Table Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] px-4 py-2.5">
        <div className="flex items-center gap-3">
          <h2 className="text-[13px] font-semibold text-zinc-100">
            Ranked Incident Triage ({filtered.length})
          </h2>
          <div className="hidden items-center gap-0.5 rounded-md border border-white/[0.08] bg-[#09090B] p-0.5 sm:flex">
            {(
              [
                { key: "all", label: "All" },
                { key: "dual_impact", label: "Dual Impact" },
                { key: "cloud_leak", label: "CloudLeak" },
                { key: "churn_risk", label: "ChurnRadar" },
              ] as { key: CategoryFilter; label: string }[]
            ).map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setFilter(item.key)}
                className={`rounded px-2.5 py-1 text-[11px] font-medium transition ${
                  filter === item.key
                    ? "bg-[#141418] text-zinc-100"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className="relative w-full sm:w-60">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-zinc-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter surface or SHA..."
            className="w-full rounded-md border border-white/[0.08] bg-[#09090B] py-1 pl-8 pr-3 font-mono text-xs text-zinc-200 placeholder:text-zinc-500 focus:border-zinc-600 focus:outline-none"
          />
        </div>
      </div>

      {/* Single-Line Dense Triage Table */}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-white/[0.08] bg-[#0B0B0E] font-mono text-[10px] uppercase tracking-wider text-zinc-500">
              <th className="px-4 py-2">Severity</th>
              <th className="px-4 py-2">Incident &amp; Commit</th>
              <th className="px-4 py-2">Affected Surface</th>
              <th className="px-4 py-2 text-right">30d Burn</th>
              <th className="px-4 py-2 text-right">ARR at Risk</th>
              <th className="px-4 py-2 text-right">Confidence</th>
              <th className="px-4 py-2 text-right">Inspect</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.06]">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-xs text-zinc-500">
                  No matching incidents.
                </td>
              </tr>
            ) : (
              filtered.map((inc) => {
                const dep = inc.evidence.correlated_deployment;
                const isSelected = inc.id === selectedIncidentId;
                const tenantLabel = inc.tenant_signals.map((t) => t.tenant_name).join(", ");
                const affectedSurface = tenantLabel
                  ? `${inc.service_name} → ${tenantLabel}`
                  : inc.service_name;

                const dotColor =
                  inc.status === "resolved"
                    ? "bg-emerald-500"
                    : inc.severity === "critical"
                    ? "bg-rose-500"
                    : inc.severity === "high"
                    ? "bg-rose-400/80"
                    : "bg-zinc-400";

                return (
                  <tr
                    key={inc.id}
                    onClick={() => onSelectIncident(inc.id)}
                    className={`cursor-pointer transition hover:bg-[#141418] ${
                      isSelected ? "bg-[#141418]" : ""
                    } ${inc.status === "resolved" ? "opacity-55" : ""}`}
                  >
                    <td className="whitespace-nowrap px-4 py-2.5">
                      <div className="flex items-center gap-2 font-mono text-[11px]">
                        <span className={`h-2 w-2 rounded-full ${dotColor}`} />
                        <span
                          className={
                            inc.status === "resolved"
                              ? "uppercase text-emerald-400"
                              : inc.severity === "critical"
                              ? "uppercase text-rose-400"
                              : "uppercase text-zinc-300"
                          }
                        >
                          {inc.status === "resolved" ? "resolved" : inc.severity}
                        </span>
                      </div>
                    </td>

                    <td className="max-w-md px-4 py-2.5">
                      <div className="flex items-center gap-2 truncate">
                        <span className="truncate font-medium text-zinc-100">
                          {inc.title}
                        </span>
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9px] font-medium ${
                            inc.data_source === "SANDBOX SIM"
                              ? "border-white/[0.08] bg-[#09090B] text-zinc-500"
                              : "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                          }`}
                        >
                          {inc.data_source}
                        </span>
                        {dep && (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                            <GitCommitHorizontal className="h-2.5 w-2.5 text-zinc-400" />
                            {dep.commit_sha}
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] text-zinc-400">
                      {affectedSurface}
                    </td>

                    <td className="whitespace-nowrap px-4 py-2.5 text-right font-mono font-medium text-zinc-200">
                      {formatCurrency(inc.projected_30d_burn)}
                    </td>

                    <td
                      className={`whitespace-nowrap px-4 py-2.5 text-right font-mono font-medium ${
                        inc.arr_at_risk > 0 && inc.status !== "resolved"
                          ? "text-rose-400"
                          : "text-zinc-500"
                      }`}
                    >
                      {formatCurrency(inc.arr_at_risk)}
                    </td>

                    <td className="whitespace-nowrap px-4 py-2.5 text-right font-mono text-zinc-400">
                      {(inc.evidence.confidence_score * 100).toFixed(0)}%
                    </td>

                    <td className="whitespace-nowrap px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectIncident(inc.id);
                        }}
                        className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 font-mono text-[10px] text-zinc-300 transition hover:border-white/[0.2] hover:text-zinc-100"
                      >
                        <span>Inspect</span>
                        <ArrowRight className="h-2.5 w-2.5" />
                      </button>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
