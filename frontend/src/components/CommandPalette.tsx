"use client";

import React, { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  Database,
  Gauge,
  LayoutDashboard,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Search,
  TerminalSquare,
  Zap,
} from "lucide-react";
import { useTelemetry } from "./TelemetryProvider";
import { formatCurrency } from "@/lib/api";

export function CommandPalette() {
  const router = useRouter();
  const {
    data,
    commandPaletteOpen,
    setCommandPaletteOpen,
    toggleStream,
    injectPreset,
    resetDemo,
    setSelectedIncidentId,
  } = useTelemetry();
  const [query, setQuery] = useState("");

  const items = useMemo(() => {
    const base = [
      {
        id: "nav_home",
        group: "Navigation",
        label: "Command Center",
        hint: "/",
        icon: <LayoutDashboard className="h-3.5 w-3.5 text-zinc-400" />,
        action: () => router.push("/"),
      },
      {
        id: "nav_integrations",
        group: "Navigation",
        label: "Data Sources & Integrations",
        hint: "/integrations",
        icon: <Database className="h-3.5 w-3.5 text-emerald-400" />,
        action: () => router.push("/integrations"),
      },
      {
        id: "nav_stream",
        group: "Navigation",
        label: "Live Stream & Logs",
        hint: "/stream",
        icon: <Radio className="h-3.5 w-3.5 text-emerald-400" />,
        action: () => router.push("/stream"),
      },
      {
        id: "nav_ingest",
        group: "Navigation",
        label: "SQL & Diff Sandbox",
        hint: "/ingest",
        icon: <TerminalSquare className="h-3.5 w-3.5 text-zinc-300" />,
        action: () => router.push("/ingest"),
      },
      {
        id: "nav_bench",
        group: "Navigation",
        label: "Detection Benchmark (20 Scenarios)",
        hint: "/benchmark",
        icon: <Gauge className="h-3.5 w-3.5 text-zinc-300" />,
        action: () => router.push("/benchmark"),
      },
      {
        id: "act_stream",
        group: "Controls",
        label: data?.stream_status?.active
          ? "Pause Live Stream Engine"
          : "Resume Live Stream Engine",
        hint: "POST /api/stream/toggle",
        icon: data?.stream_status?.active ? (
          <Pause className="h-3.5 w-3.5 text-zinc-400" />
        ) : (
          <Play className="h-3.5 w-3.5 text-emerald-400" />
        ),
        action: () => toggleStream(),
      },
      {
        id: "act_sql",
        group: "Demo Scenarios",
        label: "Inject Unindexed SQL Deploy (Dual Impact)",
        hint: "aws-rds-prod + Stark Logistics",
        icon: <Database className="h-3.5 w-3.5 text-rose-400" />,
        action: () => injectPreset("unindexed_sql_deploy", "ten_stark", 1.0),
      },
      {
        id: "act_eks",
        group: "Demo Scenarios",
        label: "Inject Rogue EKS Autoscaler Loop",
        hint: "aws-eks-workers",
        icon: <Zap className="h-3.5 w-3.5 text-zinc-300" />,
        action: () => injectPreset("rogue_autoscaler_loop", null, 1.0),
      },
      {
        id: "act_reset",
        group: "Controls",
        label: "Reset Telemetry Baseline",
        hint: "POST /api/reset",
        icon: <RotateCcw className="h-3.5 w-3.5 text-zinc-400" />,
        action: () => resetDemo(),
      },
    ];

    const incidentItems = (data?.incidents ?? []).map((inc) => ({
      id: `inc_${inc.id}`,
      group: "Incidents",
      label: inc.title,
      hint: `${formatCurrency(inc.total_exposure_usd, true)} exposure`,
      icon: <Activity className="h-3.5 w-3.5 text-rose-400" />,
      action: () => {
        router.push("/");
        setSelectedIncidentId(inc.id);
      },
    }));

    const all = [...incidentItems, ...base];
    if (!query.trim()) return all;
    const q = query.toLowerCase();
    return all.filter(
      (it) =>
        it.label.toLowerCase().includes(q) ||
        it.hint.toLowerCase().includes(q) ||
        it.group.toLowerCase().includes(q)
    );
  }, [
    data,
    query,
    router,
    toggleStream,
    injectPreset,
    resetDemo,
    setSelectedIncidentId,
  ]);

  if (!commandPaletteOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/75 pt-20 p-4 backdrop-blur-sm"
      onClick={() => setCommandPaletteOpen(false)}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-xl border border-white/[0.08] bg-[#0E0E11] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-white/[0.08] px-4 py-3">
          <Search className="h-4 w-4 text-zinc-500" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search incidents, jump to views, or run actions..."
            className="w-full bg-transparent text-xs text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
          />
          <kbd className="rounded border border-white/[0.08] bg-[#09090B] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-1.5">
          {items.length === 0 ? (
            <div className="py-8 text-center text-xs text-zinc-500">
              No matching commands or incidents.
            </div>
          ) : (
            items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  item.action();
                  setCommandPaletteOpen(false);
                  setQuery("");
                }}
                className="flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-xs transition hover:bg-[#141418]"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  {item.icon}
                  <span className="truncate font-medium text-zinc-200">
                    {item.label}
                  </span>
                </div>
                <div className="ml-3 flex shrink-0 items-center gap-2">
                  <span className="font-mono text-[11px] text-zinc-400">
                    {item.hint}
                  </span>
                  <span className="rounded border border-white/[0.08] bg-[#09090B] px-1.5 py-0.5 text-[10px] text-zinc-500">
                    {item.group}
                  </span>
                </div>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
