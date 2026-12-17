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
  Lock,
  LogOut,
  Pause,
  Play,
  PlugZap,
  Radio,
  RotateCcw,
  Search,
  ShieldAlert,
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
    authRequired,
    authenticated,
    currentUser,
    isPreviewMode,
    authError,
    clearAuthError,
    unlockWorkspace,
    loginAccount,
    registerAccount,
    enterPreviewDemo,
    exitPreviewDemo,
    lockSignOut,
  } = useTelemetry();

  const [collapsed, setCollapsed] = useState(false);
  const [demoMenuOpen, setDemoMenuOpen] = useState(false);
  const [customModalOpen, setCustomModalOpen] = useState(false);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [authTab, setAuthTab] = useState<"signin" | "signup" | "passcode">("signin");
  const [emailInput, setEmailInput] = useState("");
  const [passwordInput, setPasswordInput] = useState("");
  const [fullNameInput, setFullNameInput] = useState("");
  const [orgNameInput, setOrgNameInput] = useState("");
  const [envInput, setEnvInput] = useState("production");
  const [passcodeInput, setPasscodeInput] = useState("");
  const [unlocking, setUnlocking] = useState(false);

  const streamActive = data?.stream_status?.active ?? true;
  const dataMode = data?.data_mode ?? "LIVE_REAL_SOURCES";
  const latencyMs = data?.stream_status?.detector_latency_ms ?? 0;
  const pageTitle = PAGE_TITLES[pathname] ?? "Command Center";

  if (authRequired && !authenticated && !isPreviewMode) {
    const handleSignIn = async (e: React.FormEvent) => {
      e.preventDefault();
      if (!emailInput.trim() || !passwordInput) return;
      setUnlocking(true);
      try {
        await loginAccount(emailInput.trim(), passwordInput);
      } finally {
        setUnlocking(false);
      }
    };

    const handleSignUp = async (e: React.FormEvent) => {
      e.preventDefault();
      if (!emailInput.trim() || !passwordInput || !fullNameInput.trim() || !orgNameInput.trim()) return;
      setUnlocking(true);
      try {
        await registerAccount({
          email: emailInput.trim(),
          password: passwordInput,
          full_name: fullNameInput.trim(),
          org_name: orgNameInput.trim(),
          environment: envInput.trim() || "production",
        });
      } finally {
        setUnlocking(false);
      }
    };

    const handleUnlockPasscode = async (e: React.FormEvent) => {
      e.preventDefault();
      if (!passcodeInput.trim()) return;
      setUnlocking(true);
      try {
        await unlockWorkspace(passcodeInput.trim());
        setPasscodeInput("");
      } finally {
        setUnlocking(false);
      }
    };

    return (
      <div className="flex min-h-screen items-center justify-center bg-[#09090B] px-4 py-10 text-zinc-100">
        <div className="w-full max-w-md rounded-xl border border-white/[0.08] bg-[#0E0E11] p-6 shadow-2xl">
          <div className="flex items-center gap-3">
            <img
              src="/logo.png"
              alt="MarginRadar"
              width={40}
              height={40}
              className="h-10 w-10 shrink-0 rounded-lg object-cover ring-1 ring-white/[0.12]"
            />
            <div>
              <h1 className="text-base font-semibold tracking-tight text-zinc-100">
                MarginRadar
              </h1>
              <p className="text-xs text-zinc-400">
                Create an isolated workspace for your organization or sign in.
              </p>
            </div>
          </div>

          {/* Auth Mode Tabs */}
          <div className="mt-5 grid grid-cols-2 rounded-lg border border-white/[0.08] bg-[#09090B] p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => {
                clearAuthError();
                setAuthTab("signin");
              }}
              className={`rounded-md py-1.5 transition ${
                authTab === "signin"
                  ? "bg-[#141418] text-zinc-100 shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                clearAuthError();
                setAuthTab("signup");
              }}
              className={`rounded-md py-1.5 transition ${
                authTab === "signup"
                  ? "bg-[#141418] text-zinc-100 shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Create Organization
            </button>
          </div>

          {authTab === "signin" && (
            <form onSubmit={handleSignIn} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Work Email
                </label>
                <input
                  type="email"
                  required
                  autoFocus
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                  placeholder="you@company.com"
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Password
                </label>
                <input
                  type="password"
                  required
                  value={passwordInput}
                  onChange={(e) => setPasswordInput(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                />
              </div>

              {authError && (
                <div className="flex items-center gap-1.5 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-300">
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                  <span>{authError}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={unlocking || !emailInput.trim() || !passwordInput}
                className="w-full rounded-md bg-zinc-100 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
              >
                {unlocking ? "Signing In..." : "Sign In to Workspace"}
              </button>
            </form>
          )}

          {authTab === "signup" && (
            <form onSubmit={handleSignUp} className="mt-4 space-y-3">
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                    Full Name
                  </label>
                  <input
                    type="text"
                    required
                    autoFocus
                    value={fullNameInput}
                    onChange={(e) => setFullNameInput(e.target.value)}
                    placeholder="Alex Rivera"
                    className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                    Environment
                  </label>
                  <select
                    value={envInput}
                    onChange={(e) => setEnvInput(e.target.value)}
                    className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-2.5 py-2 text-xs text-zinc-100 focus:border-white/[0.3] focus:outline-none"
                  >
                    <option value="production">production</option>
                    <option value="staging">staging</option>
                    <option value="dev">dev</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Organization Name
                </label>
                <input
                  type="text"
                  required
                  value={orgNameInput}
                  onChange={(e) => setOrgNameInput(e.target.value)}
                  placeholder="Acme Cloud Inc."
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Work Email
                </label>
                <input
                  type="email"
                  required
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                  placeholder="alex@acmecloud.io"
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Password (min 8 chars)
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={passwordInput}
                  onChange={(e) => setPasswordInput(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-white/[0.3] focus:outline-none"
                />
              </div>

              {authError && (
                <div className="flex items-center gap-1.5 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-300">
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                  <span>{authError}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={
                  unlocking ||
                  !fullNameInput.trim() ||
                  !orgNameInput.trim() ||
                  !emailInput.trim() ||
                  passwordInput.length < 8
                }
                className="w-full rounded-md bg-emerald-500 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-emerald-400 disabled:opacity-60"
              >
                {unlocking
                  ? "Provisioning Org Workspace..."
                  : "Create Workspace & API Key"}
              </button>
            </form>
          )}

          {authTab === "passcode" && (
            <form onSubmit={handleUnlockPasscode} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-400">
                  Self-Hosted Admin Passcode
                </label>
                <input
                  type="password"
                  autoFocus
                  value={passcodeInput}
                  onChange={(e) => setPasscodeInput(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-md border border-white/[0.1] bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-white/[0.3] focus:outline-none"
                />
              </div>

              {authError && (
                <div className="flex items-center gap-1.5 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-300">
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                  <span>{authError}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={unlocking || !passcodeInput.trim()}
                className="w-full rounded-md bg-zinc-100 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
              >
                {unlocking ? "Verifying..." : "Unlock Default Workspace"}
              </button>
            </form>
          )}

          <div className="mt-5 space-y-2 border-t border-white/[0.08] pt-4">
            <button
              type="button"
              onClick={enterPreviewDemo}
              className="flex w-full items-center justify-center gap-1.5 rounded-md border border-white/[0.1] bg-[#09090B] py-2 text-xs font-medium text-zinc-200 transition hover:border-white/[0.2] hover:bg-[#141418]"
            >
              <Play className="h-3 w-3 text-emerald-400" />
              <span>Preview Read-Only Demo Sandbox</span>
            </button>

            <div className="flex items-center justify-between pt-1 text-[11px] text-zinc-500">
              <span>PBKDF2-SHA256 + row-level org isolation</span>
              <button
                type="button"
                onClick={() => {
                  clearAuthError();
                  setAuthTab(authTab === "passcode" ? "signin" : "passcode");
                }}
                className="inline-flex items-center gap-1 text-zinc-400 hover:text-zinc-200"
              >
                <Lock className="h-3 w-3" />
                <span>{authTab === "passcode" ? "Back to Email" : "Admin Passcode"}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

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
            <img
              src="/logo.png"
              alt="MarginRadar"
              width={24}
              height={24}
              className="h-6 w-6 shrink-0 rounded-md object-cover ring-1 ring-white/[0.12]"
            />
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
        <header className="sticky top-0 z-30 flex h-[48px] items-center justify-between gap-2 border-b border-white/[0.08] bg-[#09090B]/90 px-3 backdrop-blur-md lg:px-6">
          <div className="flex min-w-0 items-center gap-2 text-xs">
            <span className="hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded border border-white/[0.08] bg-[#0E0E11] px-2 py-0.5 font-mono text-[11px] text-zinc-300 xl:inline-flex">
              {data?.org_config?.org_name ?? "Your Organization"} · {data?.org_config?.environment ?? "production"}
            </span>
            <span className="hidden shrink-0 text-zinc-600 xl:inline">/</span>
            <span className="truncate whitespace-nowrap font-medium text-zinc-100">{pageTitle}</span>
          </div>

          <div className="flex shrink-0 items-center gap-1.5 lg:gap-2">
            {/* Compact Cmd+K Search */}
            <button
              type="button"
              onClick={() => setCommandPaletteOpen(true)}
              aria-label="Open command search"
              className="hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-white/[0.08] bg-[#0E0E11] px-2 py-1 text-xs text-zinc-400 transition hover:border-white/[0.16] hover:text-zinc-200 md:inline-flex"
            >
              <Search className="h-3 w-3 shrink-0" />
              <span className="hidden xl:inline">Search</span>
              <kbd className="rounded border border-white/[0.08] bg-[#09090B] px-1 py-0.5 font-mono text-[9px] text-zinc-400">
                ⌘K
              </kbd>
            </button>

            {/* Data Mode Switcher (LIVE_REAL_SOURCES vs DEMO_SANDBOX) */}
            <div className="hidden shrink-0 items-center whitespace-nowrap rounded-md border border-white/[0.08] bg-[#0E0E11] p-0.5 font-mono text-[10px] lg:flex">
              <button
                type="button"
                onClick={() => setDataMode("LIVE_REAL_SOURCES")}
                className={`whitespace-nowrap rounded px-2 py-0.5 transition ${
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
                className={`whitespace-nowrap rounded px-2 py-0.5 transition ${
                  dataMode === "DEMO_SANDBOX"
                    ? "bg-[#141418] text-zinc-200"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                DEMO
              </button>
            </div>

            {/* Subtle Live Stream Pill */}
            <button
              type="button"
              onClick={toggleStream}
              className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-1 font-mono text-[11px] transition ${
                streamActive
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/15"
                  : "border-white/[0.08] bg-[#0E0E11] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {streamActive ? (
                <>
                  <Pause className="h-3 w-3 shrink-0" />
                  <span className="hidden sm:inline">Live</span>
                  <span className="hidden xl:inline">Stream</span>
                </>
              ) : (
                <>
                  <Play className="h-3 w-3 shrink-0" />
                  <span className="hidden sm:inline">Paused</span>
                </>
              )}
            </button>

            {/* Primary CTA: Connect Real Repo / Data */}
            <button
              type="button"
              onClick={() => setConnectModalOpen(true)}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md bg-zinc-100 px-2.5 py-1 text-xs font-medium text-zinc-950 transition hover:bg-white"
            >
              <GitBranch className="h-3.5 w-3.5 shrink-0" />
              <span className="hidden xl:inline">Connect Real Repo / Data</span>
              <span className="hidden sm:inline xl:hidden">Connect Repo</span>
              <span className="sm:hidden">Connect</span>
            </button>

            {/* Discreet Demo Scenarios Ghost Dropdown */}
            <div className="relative shrink-0">
              <button
                type="button"
                disabled={isInjecting}
                onClick={() => setDemoMenuOpen((o) => !o)}
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-white/[0.08] bg-transparent px-2 py-1 text-xs font-medium text-zinc-300 transition hover:bg-[#141418] hover:text-zinc-100 disabled:opacity-50"
              >
                <span className="hidden sm:inline">
                  {isInjecting ? "Injecting..." : "Demo"}
                </span>
                <span className="hidden xl:inline">
                  {isInjecting ? "" : "Scenarios"}
                </span>
                <span className="sm:hidden">Demo</span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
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
              className="inline-flex shrink-0 items-center gap-1 rounded-md border border-white/[0.08] bg-transparent px-2 py-1 text-xs text-zinc-400 transition hover:bg-[#141418] hover:text-zinc-200 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>

            {(authRequired || currentUser) && !isPreviewMode && (
              <div className="flex shrink-0 items-center gap-1.5">
                {currentUser && (
                  <span
                    title={`${currentUser.full_name} (${currentUser.email})`}
                    className="hidden max-w-[140px] truncate rounded border border-white/[0.08] bg-[#0E0E11] px-2 py-0.5 font-mono text-[10px] text-zinc-400 xl:inline-block"
                  >
                    {currentUser.email}
                  </span>
                )}
                <button
                  type="button"
                  onClick={lockSignOut}
                  title="Sign out of workspace"
                  className="inline-flex shrink-0 items-center gap-1 rounded-md border border-white/[0.08] bg-transparent px-2 py-1 text-xs text-zinc-400 transition hover:bg-[#141418] hover:text-rose-300"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
            {isPreviewMode && (
              <button
                type="button"
                onClick={exitPreviewDemo}
                className="inline-flex shrink-0 items-center gap-1 rounded-md bg-emerald-500 px-2.5 py-1 text-xs font-semibold text-zinc-950 transition hover:bg-emerald-400"
              >
                <span>Sign In / Sign Up</span>
              </button>
            )}
          </div>
        </header>

        {/* Page Body */}
        <div className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-4 lg:px-6">
          {isPreviewMode && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2 text-xs text-emerald-100">
              <span>
                <strong className="font-semibold">Read-Only Demo Sandbox:</strong> Viewing isolated sample incidents. Create an organization account to connect real GitHub repos, PostgreSQL, or API streams.
              </span>
              <button
                type="button"
                onClick={exitPreviewDemo}
                className="rounded bg-emerald-500 px-2.5 py-1 font-semibold text-zinc-950 hover:bg-emerald-400"
              >
                Create Organization / Sign In
              </button>
            </div>
          )}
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
