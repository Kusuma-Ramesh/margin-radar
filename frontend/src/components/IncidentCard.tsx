"use client";

import React, { useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  Copy,
  Database,
  Flame,
  GitCommitHorizontal,
  Mail,
  ShieldAlert,
  Sparkles,
  Terminal,
  Wrench,
} from "lucide-react";
import { Incident, IncidentStatus, formatCurrency } from "@/lib/api";

interface IncidentCardProps {
  incident: Incident;
  defaultExpanded?: boolean;
  onAction: (incidentId: string, status: IncidentStatus) => Promise<void>;
  busyIncidentId: string | null;
}

type DetailTab = "evidence" | "fix" | "csm";

export function IncidentCard({
  incident,
  defaultExpanded = false,
  onAction,
  busyIncidentId,
}: IncidentCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [activeTab, setActiveTab] = useState<DetailTab>("evidence");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const isBusy = busyIncidentId === incident.id;
  const rem = incident.remediation;
  const dep = incident.evidence.correlated_deployment;

  const categoryBadge =
    incident.category === "dual_impact"
      ? {
          label: "DUAL IMPACT • CLOUD + CHURN",
          cls: "border-red-500/40 bg-red-500/15 text-red-300",
        }
      : incident.category === "cloud_leak"
      ? {
          label: "CLOUDLEAK • FINOPS",
          cls: "border-amber-500/40 bg-amber-500/15 text-amber-300",
        }
      : {
          label: "CHURNRADAR • RETENTION",
          cls: "border-purple-500/40 bg-purple-500/15 text-purple-300",
        };

  const severityBadge =
    incident.severity === "critical"
      ? "border-rose-500/40 bg-rose-500/20 text-rose-300"
      : incident.severity === "high"
      ? "border-orange-500/40 bg-orange-500/20 text-orange-300"
      : "border-sky-500/40 bg-sky-500/20 text-sky-300";

  const statusBadge =
    incident.status === "resolved"
      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
      : incident.status === "mitigated"
      ? "border-teal-500/40 bg-teal-500/15 text-teal-300"
      : "border-slate-700 bg-slate-800/80 text-slate-300";

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <div
      className={`rounded-xl border transition ${
        incident.status === "resolved"
          ? "border-emerald-500/25 bg-[#0A1116]/80 opacity-85"
          : incident.severity === "critical"
          ? "border-rose-500/35 bg-[#0D131F] shadow-lg shadow-rose-950/10"
          : "border-slate-800/90 bg-[#0D131F] shadow-lg"
      }`}
    >
      {/* Card Header */}
      <div className="p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wide ${categoryBadge.cls}`}
              >
                {categoryBadge.label}
              </span>
              <span
                className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${severityBadge}`}
              >
                {incident.severity}
              </span>
              <span
                className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${statusBadge}`}
              >
                {incident.status}
              </span>
              <span className="font-mono text-[11px] text-slate-400">
                Confidence: {(incident.evidence.confidence_score * 100).toFixed(0)}%
              </span>
            </div>

            <h3 className="text-base font-semibold text-slate-100">
              {incident.title}
            </h3>

            {rem && (
              <p className="max-w-3xl text-xs leading-relaxed text-slate-300">
                {rem.summary}
              </p>
            )}
          </div>

          {/* Exposure Metrics */}
          <div className="flex shrink-0 flex-wrap items-center gap-3">
            <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-right">
              <div className="text-[10px] font-medium uppercase tracking-wider text-amber-300/80">
                Projected 30d Burn
              </div>
              <div className="font-mono text-base font-bold text-amber-300 tabular-nums">
                {formatCurrency(incident.projected_30d_burn)}
              </div>
            </div>

            <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 px-3 py-2 text-right">
              <div className="text-[10px] font-medium uppercase tracking-wider text-rose-300/80">
                ARR at Risk
              </div>
              <div className="font-mono text-base font-bold text-rose-300 tabular-nums">
                {formatCurrency(incident.arr_at_risk)}
              </div>
            </div>

            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-2.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
            >
              {expanded ? (
                <>
                  <span>Hide Lineage</span>
                  <ChevronUp className="h-3.5 w-3.5" />
                </>
              ) : (
                <>
                  <span>Inspect Fix</span>
                  <ChevronDown className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Expandable Evidence + Grounded Remediation */}
      {expanded && (
        <div className="border-t border-slate-800/80 bg-[#080D16] p-5">
          {/* Tabs + Synthesis Mode Badge */}
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1 rounded-lg border border-slate-800 bg-[#06090F] p-1">
              <button
                type="button"
                onClick={() => setActiveTab("evidence")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === "evidence"
                    ? "bg-slate-800 text-sky-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Database className="h-3.5 w-3.5" />
                Evidence &amp; Math
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("fix")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === "fix"
                    ? "bg-slate-800 text-emerald-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Code2 className="h-3.5 w-3.5" />
                SQL / Infra Fix Diff
              </button>
              {rem?.csm_outreach && (
                <button
                  type="button"
                  onClick={() => setActiveTab("csm")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    activeTab === "csm"
                      ? "bg-slate-800 text-purple-300"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Mail className="h-3.5 w-3.5" />
                  CSM Outreach Draft
                </button>
              )}
            </div>

            {rem && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 font-mono text-[11px] text-slate-300">
                <Sparkles className="h-3 w-3 text-sky-400" />
                {rem.synthesis_mode === "llm"
                  ? "Grounded LLM Synthesis"
                  : "Grounded Deterministic Synthesizer"}
              </span>
            )}
          </div>

          {/* Tab 1: Evidence Lineage & Deterministic Math */}
          {activeTab === "evidence" && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {/* Left: Correlated Git Deployment */}
              <div className="rounded-lg border border-slate-800 bg-[#0B111C] p-4">
                <div className="mb-2 flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                    <GitCommitHorizontal className="h-4 w-4 text-sky-400" />
                    Temporal Git Root Cause
                  </div>
                  {dep && (
                    <span className="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] text-sky-300">
                      {dep.temporal_delta_minutes >= 0
                        ? `${dep.temporal_delta_minutes.toFixed(0)}m before spike`
                        : `${Math.abs(dep.temporal_delta_minutes).toFixed(0)}m delta`}
                    </span>
                  )}
                </div>

                {dep ? (
                  <div className="space-y-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-amber-300">
                        {dep.commit_sha}
                      </span>
                      <span className="text-slate-400">by @{dep.author}</span>
                      <span className="text-slate-500">in {dep.repo}</span>
                    </div>
                    <p className="font-medium text-slate-100">{dep.pr_title}</p>
                    <p className="text-slate-400">{dep.diff_summary}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {dep.changed_files.map((f) => (
                        <span
                          key={f}
                          className="rounded border border-slate-700/80 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300"
                        >
                          {f}
                        </span>
                      ))}
                    </div>
                    <pre className="overflow-x-auto rounded border border-slate-800 bg-[#06090F] p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">
                      {dep.code_snippet}
                    </pre>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">
                    No recent Git deployment matched within the 4-hour temporal correlation window. Anomaly triggered by runtime traffic/session shift.
                  </p>
                )}
              </div>

              {/* Right: Deterministic Math & SQL/API Logs */}
              <div className="space-y-4">
                <div className="rounded-lg border border-slate-800 bg-[#0B111C] p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-slate-200">
                    <Flame className="h-4 w-4 text-amber-400" />
                    Deterministic Baseline &amp; Exposure Math
                  </div>
                  <div className="space-y-1.5 font-mono text-[11px] text-slate-300">
                    {incident.cloud_signals.map((cs) => (
                      <div
                        key={cs.service_name}
                        className="rounded border border-slate-800/80 bg-[#06090F] p-2.5"
                      >
                        <div className="flex justify-between text-amber-300">
                          <span>{cs.service_name}</span>
                          <span>z-score: {cs.z_score.toFixed(2)}σ</span>
                        </div>
                        <div className="mt-1 text-slate-400">
                          ${cs.baseline_hourly_cost.toFixed(2)}/hr base → $
                          {cs.current_hourly_cost.toFixed(2)}/hr (+$
                          {cs.excess_hourly_cost.toFixed(2)}/hr)
                        </div>
                        <div className="mt-0.5 text-slate-200">
                          30d Burn = ${cs.excess_hourly_cost.toFixed(2)} × 24 × 30 ={" "}
                          <span className="font-semibold text-amber-300">
                            {formatCurrency(cs.projected_30d_burn)}
                          </span>
                        </div>
                      </div>
                    ))}

                    {incident.tenant_signals.map((ts) => (
                      <div
                        key={ts.tenant_id}
                        className="rounded border border-slate-800/80 bg-[#06090F] p-2.5"
                      >
                        <div className="flex justify-between text-rose-300">
                          <span>
                            {ts.tenant_name} ({ts.tier})
                          </span>
                          <span>z-score: {ts.z_score.toFixed(2)}σ</span>
                        </div>
                        <div className="mt-1 text-slate-400">
                          Err: {ts.baseline_error_rate}% → {ts.current_error_rate}% | p95:{" "}
                          {ts.baseline_p95_ms}ms → {ts.current_p95_ms}ms
                        </div>
                        <div className="mt-0.5 text-slate-200">
                          ARR ({formatCurrency(ts.arr_usd)}) weighted risk ={" "}
                          <span className="font-semibold text-rose-300">
                            {formatCurrency(ts.arr_at_risk)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Correlated SQL/API Logs */}
                <div className="rounded-lg border border-slate-800 bg-[#0B111C] p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-slate-200">
                    <Terminal className="h-4 w-4 text-cyan-400" />
                    Corroborating SQL &amp; API Logs ({incident.evidence.sql_api_logs.length})
                  </div>
                  {incident.evidence.sql_api_logs.length > 0 ? (
                    <div className="max-h-40 space-y-2 overflow-y-auto pr-1">
                      {incident.evidence.sql_api_logs.map((lg) => (
                        <div
                          key={lg.log_id}
                          className="rounded border border-slate-800/80 bg-[#06090F] p-2.5 font-mono text-[11px]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-rose-300">
                              {lg.error_code || "SLOW_QUERY"} • {lg.endpoint}
                            </span>
                            <span className="text-slate-400">
                              {lg.execution_time_ms.toFixed(0)}ms •{" "}
                              {lg.rows_scanned.toLocaleString()} rows
                            </span>
                          </div>
                          <div className="mt-1 truncate text-sky-300/90">
                            {lg.query_fingerprint}
                          </div>
                          <div className="mt-1 text-slate-400">{lg.stack_hint}</div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">
                      No slow SQL/API log entries matched in window.
                    </p>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Tab 2: Grounded SQL / Infra Fix Diff */}
          {activeTab === "fix" && rem && (
            <div className="rounded-lg border border-slate-800 bg-[#0B111C] p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Wrench className="h-4 w-4 text-emerald-400" />
                  <span className="text-xs font-semibold text-slate-100">
                    {rem.fix_title}
                  </span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] uppercase text-slate-300">
                    {rem.fix_language}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => handleCopy(rem.fix_diff, "diff")}
                  className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                >
                  {copiedKey === "diff" ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-400" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Patch
                    </>
                  )}
                </button>
              </div>
              <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-[#06090F] p-3.5 font-mono text-xs leading-relaxed">
                {rem.fix_diff.split("\n").map((line, i) => {
                  const color = line.startsWith("+")
                    ? "text-emerald-300"
                    : line.startsWith("-")
                    ? "text-rose-300"
                    : line.startsWith("--") || line.startsWith("#")
                    ? "text-slate-400"
                    : "text-slate-200";
                  return (
                    <div key={i} className={color}>
                      {line}
                    </div>
                  );
                })}
              </pre>
            </div>
          )}

          {/* Tab 3: Grounded CSM Outreach Draft */}
          {activeTab === "csm" && rem?.csm_outreach && (
            <div className="rounded-lg border border-slate-800 bg-[#0B111C] p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-100">
                    <ShieldAlert className="h-4 w-4 text-purple-400" />
                    Executive CSM Draft for {rem.csm_outreach.recipient_tenant}
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                    Tier: {rem.csm_outreach.recipient_tier} • ARR:{" "}
                    {formatCurrency(rem.csm_outreach.arr_usd)} • Urgency:{" "}
                    {rem.csm_outreach.urgency.toUpperCase()}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    handleCopy(
                      `Subject: ${rem.csm_outreach?.subject}\n\n${rem.csm_outreach?.body}`,
                      "csm"
                    )
                  }
                  className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                >
                  {copiedKey === "csm" ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-400" />
                      Copied Email
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Draft
                    </>
                  )}
                </button>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#06090F] p-4 text-xs">
                <div className="mb-2 border-b border-slate-800 pb-2 font-medium text-slate-200">
                  Subject: {rem.csm_outreach.subject}
                </div>
                <pre className="whitespace-pre-wrap font-sans leading-relaxed text-slate-300">
                  {rem.csm_outreach.body}
                </pre>
              </div>
            </div>
          )}

          {/* Remediation Action Controls */}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-4">
            <div className="text-xs text-slate-400">
              Estimated recoverable exposure:{" "}
              <span className="font-mono font-semibold text-emerald-300">
                {formatCurrency(rem?.estimated_recovery_usd ?? incident.total_exposure_usd)}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {incident.status !== "mitigated" && incident.status !== "resolved" && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => onAction(incident.id, "mitigated")}
                  className="rounded-lg border border-teal-500/40 bg-teal-500/15 px-3 py-1.5 text-xs font-semibold text-teal-300 transition hover:bg-teal-500/25 disabled:opacity-50"
                >
                  {isBusy ? "Updating..." : "Deploy Guardrail (Mitigate)"}
                </button>
              )}
              {incident.status !== "resolved" ? (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => onAction(incident.id, "resolved")}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/20 px-3.5 py-1.5 text-xs font-semibold text-emerald-300 transition hover:bg-emerald-500/30 disabled:opacity-50"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {isBusy ? "Applying..." : "Mark Resolved & Protect Margin"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => onAction(incident.id, "active")}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-700 disabled:opacity-50"
                >
                  Re-open Incident
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
