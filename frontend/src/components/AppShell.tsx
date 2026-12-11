"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  Gauge,
  GitBranch,
  Globe,
  LayoutDashboard,
  Pause,
  Play,
  PlugZap,
  Radar,
  Radio,
  RotateCcw,
  Search,
  SlidersHorizontal,
  TerminalSquare,
  Webhook,
} from "lucide-react";
import { useTelemetry } from "./TelemetryProvider";
import { CommandPalette } from "./CommandPalette";
import { ConnectDataModal } from "./ConnectDataModal";
import { ScenarioModal } from "./ScenarioModal";

const NAV_ITEMS = [
  { href: "/", label: "Command Center", icon: LayoutDashboard },
  { href: "/integrations", label: "Data Sources", icon: PlugZap },
  { href: "/stream", label: "Live Stream & Logs", icon: Radio },
  { href: "/ingest", label: "SQL & Diff Sandbox", icon: TerminalSquare },
  { href: "/benchmark", label: "Detection Benchmark", icon: Gauge },
];

const PAGE_TITLES: Record<string, string> = {
  "/": "Command Center",
  "/integrations": "Data Sources & Integrations",
  "/stream": "Live Stream & Logs",
  "/ingest": "SQL & Diff Sandbox",
  "/benchmark": "Detection Benchmark",
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    data,
    error,
    toast,
    dismissToast,
    toggleStream,
    setDataMode,
    injectPreset,
    resetDemo,
    isInjecting,
    isResetting,
    setCommandPaletteOpen,
  } = useTelemetry();

  const [collapsed, setCollapsed] = useState(false);
  const [demoMenuOpen, setDemoMenuOpen] = useState(false);
  const [customModalOpen, setCustomModalOpen] = useState(false);
  const [connectModalOpen, setConnectModalOpen] = useState(false);

  const streamActive = data?.stream_status?.active ?? true;
  const dataMode = data?.data_mode ?? "LIVE_REAL_SOURCES";
  const latencyMs = data?.stream_status?.detector_latency_ms ?? 0;
  const pageTitle = PAGE_TITLES[pathname] ?? "Command Center";

  return (
    <div className="flex min-h-screen bg-[#09090B] text-zinc-100">
      {/* Left Navigation Rail */}
      <aside
        className={`sticky top-0 flex h-screen shrink-0 flex-col border-r border-white/[0.08] bg-[#0B0B0E] transition-all duration-200 ${
          collapsed ? "w-[60px]" : "w-[220px]"
        }`}
      >
        {/* Brand Header (48px) */}
        <div className="flex h-[48px] items-center justify-between border-b border-white/[0.08] px-3">
          <Link href="/" className="flex items-center gap-2 overflow-hidden">
            <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded border border-white/[0.12] bg-[#141418] text-zinc-100">
              <Radar className="h-3.5 w-3.5" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="truncate text-[13px] font-semibold tracking-tight text-zinc-100">
                  MarginRadar
                </div>
              </div>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Toggle navigation rail"
            className="rounded p-1 text-zinc-500 hover:bg-white/[0.06] hover:text-zinc-200"
          >
            {collapsed ? (
              <ChevronRight className="h-3.5 w-3.5" />
            ) : (
              <ChevronLeft className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 space-y-0.5 p-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                title={collapsed ? item.label : undefined}
                className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                  active
                    ? "border border-white/[0.08] bg-[#141418] text-zinc-100"
                    : "border border-transparent text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
        </nav>

        {/* Bottom Engine Status Widget */}
        <div className="border-t border-white/[0.08] p-2.5">
          {collapsed ? (
            <div
              title={`Stream Engine: ${streamActive ? "ACTIVE" : "PAUSED"}`}
              className="flex justify-center py-1"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  streamActive ? "bg-emerald-500 animate-pulse" : "bg-zinc-600"
                }`}
              />
            </div>
          ) : (
            <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-2.5 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="text-zinc-400">Stream Engine</span>
                <span
                  className={`inline-flex items-center gap-1.5 font-mono text-[10px] font-medium ${
                    streamActive ? "text-emerald-400" : "text-zinc-500"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      streamActive ? "bg-emerald-400 animate-pulse" : "bg-zinc-600"
                    }`}
                  />
                  {streamActive ? "ACTIVE" : "PAUSED"}
                </span>
              </div>
              <div className="mt-1.5 flex items-center justify-between font-mono text-[10px]">
                <span className="text-zinc-500">Detector Latency</span>
                <span className="text-zinc-300">
                  {latencyMs > 0 ? `${latencyMs.toFixed(1)}ms` : "<12ms"}
                </span>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Clean Production Header (48px) */}
        <header className="sticky top-0 z-30 flex h-[48px] items-center justify-between border-b border-white/[0.08] bg-[#09090B]/90 px-4 backdrop-blur-md lg:px-6">
          <div className="flex items-center gap-2 text-xs">
            <span className="hidden items-center gap-1.5 rounded border border-white/[0.08] bg-[#0E0E11] px-2 py-0.5 font-mono text-[11px] text-zinc-300 sm:inline-flex">
              Acme Cloud · prod-us-east-1
            </span>
            <span className="hidden text-zinc-600 sm:inline">/</span>
            <span className="font-medium text-zinc-100">{pageTitle}</span>
          </div>

          <div className="flex items-center gap-2">
            {/* Compact Cmd+K Search */}
            <button
              type="button"
              onClick={() => setCommandPaletteOpen(true)}
              className="hidden items-center gap-2 rounded-md border border-white/[0.08] bg-[#0E0E11] px-2.5 py-1 text-xs text-zinc-400 transition hover:border-white/[0.16] hover:text-zinc-200 md:inline-flex"
            >
              <Search className="h-3 w-3" />
              <span>Search</span>
              <kbd className="rounded border border-white/[0.08] bg-[#09090B] px-1 py-0.5 font-mono text-[9px] text-zinc-400">
                ⌘K
              </kbd>
            </button>

            {/* Data Mode Switcher (LIVE_REAL_SOURCES vs DEMO_SANDBOX) */}
            <div className="hidden items-center rounded-md border border-white/[0.08] bg-[#0E0E11] p-0.5 font-mono text-[10px] xl:flex">
              <button
                type="button"
                onClick={() => setDataMode("LIVE_REAL_SOURCES")}
                className={`rounded px-2 py-0.5 transition ${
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
                className={`rounded px-2 py-0.5 transition ${
                  dataMode === "DEMO_SANDBOX"
                    ? "bg-[#141418] text-zinc-200"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                DEMO_SANDBOX
              </button>
            </div>

            {/* Subtle Live Stream Pill */}
            <button
              type="button"
              onClick={toggleStream}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 font-mono text-[11px] transition ${
                streamActive
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/15"
                  : "border-white/[0.08] bg-[#0E0E11] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {streamActive ? (
                <>
                  <Pause className="h-3 w-3" />
                  <span>Live Stream</span>
                </>
              ) : (
                <>
                  <Play className="h-3 w-3" />
                  <span>Paused</span>
                </>
              )}
            </button>

            {/* Primary CTA: Connect Real Repo / Data */}
            <button
              type="button"
              onClick={() => setConnectModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1 text-xs font-medium text-zinc-950 transition hover:bg-white"
            >
              <GitBranch className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Connect Real Repo / Data</span>
              <span className="sm:hidden">Connect</span>
            </button>

            {/* Discreet Demo Scenarios Ghost Dropdown */}
            <div className="relative">
              <button
                type="button"
                disabled={isInjecting}
                onClick={() => setDemoMenuOpen((o) => !o)}
                className="inline-flex items-center gap-1 rounded-md border border-white/[0.08] bg-transparent px-2.5 py-1 text-xs font-medium text-zinc-300 transition hover:bg-[#141418] hover:text-zinc-100 disabled:opacity-50"
              >
                <span>{isInjecting ? "Injecting..." : "Demo Scenarios"}</span>
                <ChevronDown className="h-3.5 w-3.5 text-zinc-500" />
              </button>

              {demoMenuOpen && (
                <>
                  <div
                    className="fixed inset-0 z-30"
                    onClick={() => setDemoMenuOpen(false)}
                  />
                  <div className="absolute right-0 z-40 mt-1.5 w-72 overflow-hidden rounded-lg border border-white/[0.08] bg-[#0E0E11] p-1 shadow-2xl">
                    <button
                      type="button"
                      onClick={() => {
                        setDemoMenuOpen(false);
                        injectPreset("unindexed_sql_deploy", "ten_stark", 1.0);
                      }}
                      className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left text-xs hover:bg-[#141418]"
                    >
                      <Database className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                      <div>
                        <div className="font-medium text-zinc-100">
                          Unindexed SQL Deploy
                        </div>
                        <div className="text-[11px] text-zinc-400">
                          Dual-impact: aws-rds-prod + Stark Logistics
                        </div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setDemoMenuOpen(false);
                        injectPreset("rogue_autoscaler_loop", null, 1.0);
                      }}
                      className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left text-xs hover:bg-[#141418]"
                    >
                      <Cpu className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-300" />
                      <div>
                        <div className="font-medium text-zinc-100">
                          Rogue EKS Retry Loop
                        </div>
                        <div className="text-[11px] text-zinc-400">
                          CloudLeak: backoff=0 worker surge
                        </div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setDemoMenuOpen(false);
                        injectPreset("s3_egress_leak", null, 1.0);
                      }}
                      className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left text-xs hover:bg-[#141418]"
                    >
                      <Globe className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-300" />
                      <div>
                        <div className="font-medium text-zinc-100">
                          S3 Public NAT Egress Leak
                        </div>
                        <div className="text-[11px] text-zinc-400">
                          CloudLeak: VPC endpoint bypass
                        </div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setDemoMenuOpen(false);
                        injectPreset("enterprise_webhook_stall", "ten_acme", 1.0);
                      }}
                      className="flex w-full items-start gap-2.5 rounded-md px-2.5 py-2 text-left text-xs hover:bg-[#141418]"
                    >
                      <Webhook className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                      <div>
                        <div className="font-medium text-zinc-100">
                          Enterprise Webhook Stall
                        </div>
                        <div className="text-[11px] text-zinc-400">
                          ChurnRadar: strict SHA-512 401 failures
                        </div>
                      </div>
                    </button>

                    <div className="my-1 border-t border-white/[0.08]" />

                    <button
                      type="button"
                      onClick={() => {
                        setDemoMenuOpen(false);
                        setCustomModalOpen(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs font-medium text-zinc-200 hover:bg-[#141418]"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      <span>Custom Tenant &amp; Multiplier...</span>
                    </button>
                  </div>
                </>
              )}
            </div>

            {/* Reset Button */}
            <button
              type="button"
              onClick={resetDemo}
              disabled={isResetting}
              title="Reset baseline telemetry"
              className="inline-flex items-center gap-1 rounded-md border border-white/[0.08] bg-transparent px-2 py-1 text-xs text-zinc-400 transition hover:bg-[#141418] hover:text-zinc-200 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
          </div>
        </header>

        {/* Page Body */}
        <div className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-4 lg:px-6">
          {toast && (
            <div className="mb-3 flex items-center justify-between rounded-md border border-white/[0.08] bg-[#0E0E11] px-3 py-2 text-xs text-zinc-200">
              <div className="flex items-center gap-2">
                <Activity className="h-3.5 w-3.5 text-emerald-400" />
                <span>{toast}</span>
              </div>
              <button
                type="button"
                onClick={dismissToast}
                className="font-mono text-[10px] text-zinc-400 hover:text-zinc-100"
              >
                DISMISS
              </button>
            </div>
          )}

          {error && (
            <div className="mb-3 rounded-md border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              <span className="font-semibold text-rose-300">API Error: </span>
              {error}
            </div>
          )}

          {children}
        </div>
      </div>

      <CommandPalette />
      <ConnectDataModal
        isOpen={connectModalOpen}
        onClose={() => setConnectModalOpen(false)}
      />
      {data && (
        <ScenarioModal
          isOpen={customModalOpen}
          onClose={() => setCustomModalOpen(false)}
          tenants={data.tenants}
          onInject={injectPreset}
          isSubmitting={isInjecting}
        />
      )}
    </div>
  );
}
