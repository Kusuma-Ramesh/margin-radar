"use client";

import React, { useState } from "react";
import {
  Check,
  CheckCircle2,
  Code2,
  Copy,
  Download,
  GitCommitHorizontal,
  GitPullRequest,
  Mail,
  MessageSquare,
  ShieldCheck,
  Terminal,
  X,
} from "lucide-react";
import { Incident, IncidentStatus, formatCurrency } from "@/lib/api";

interface IncidentDrawerProps {
  incident: Incident | null;
  onClose: () => void;
  onAction: (incidentId: string, status: IncidentStatus) => Promise<void>;
  busyIncidentId: string | null;
}

type DrawerTab = "lineage" | "remediation" | "recovery";

export function IncidentDrawer({
  incident,
  onClose,
  onAction,
  busyIncidentId,
}: IncidentDrawerProps) {
  const [tab, setTab] = useState<DrawerTab>("lineage");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  if (!incident) return null;

  const rem = incident.remediation;
  const dep = incident.evidence.correlated_deployment;
  const isBusy = busyIncidentId === incident.id;

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // ignore clipboard failures
    }
  };

  const handleExportPostMortem = () => {
    const lines = [
      `# MarginRadar Incident Post-Mortem: ${incident.title}`,
      ``,
      `- **Incident ID:** \`${incident.id}\``,
      `- **Severity:** \`${incident.severity.toUpperCase()}\``,
      `- **Category:** \`${incident.category}\``,
      `- **Service:** \`${incident.service_name}\``,
      `- **Projected 30-Day Burn:** ${formatCurrency(incident.projected_30d_burn)}`,
      `- **ARR at Risk:** ${formatCurrency(incident.arr_at_risk)}`,
      `- **Confidence:** ${(incident.evidence.confidence_score * 100).toFixed(0)}%`,
      ``,
      `## Executive Summary`,
      rem?.summary ?? "N/A",
      ``,
      `## Correlated Git Deployment`,
      dep
        ? `- Commit \`${dep.commit_sha}\` by @${dep.author} (${dep.temporal_delta_minutes.toFixed(0)}m prior): ${dep.pr_title}`
        : `- No correlated commit in 4h window`,
      ``,
      `## Recommended Engineering Patch`,
      "```" + (rem?.fix_language ?? "sql"),
      rem?.fix_diff ?? "",
      "```",
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${incident.id}-post-mortem.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm"
      onClick={onClose}
    >
      <aside
        className="flex h-full w-full sm:w-[580px] flex-col border-l border-white/[0.08] bg-[#0E0E11] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Drawer Header */}
        <div className="border-b border-white/[0.08] px-5 py-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[10px]">
                <span
                  className={`rounded border px-1.5 py-0.5 font-semibold uppercase ${
                    incident.severity === "critical"
                      ? "border-rose-500/40 bg-rose-500/15 text-rose-400"
                      : "border-white/[0.1] bg-[#141418] text-zinc-300"
                  }`}
                >
                  {incident.severity}
                </span>
                <span
                  className={`rounded border px-1.5 py-0.5 font-medium ${
                    incident.data_source === "SANDBOX SIM"
                      ? "border-white/[0.08] bg-[#09090B] text-zinc-500"
                      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                  }`}
                >
                  {incident.data_source}
                </span>
                <span className="rounded border border-white/[0.08] bg-[#09090B] px-1.5 py-0.5 text-zinc-400">
                  {incident.id}
                </span>
                <span className="text-zinc-400">
                  Confidence {(incident.evidence.confidence_score * 100).toFixed(0)}%
                </span>
              </div>
              <h2 className="mt-1.5 text-sm font-semibold text-zinc-100">
                {incident.title}
              </h2>
            </div>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close forensic drawer"
              className="rounded-md p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Exposure Strip */}
          <div className="mt-3 grid grid-cols-3 gap-2 font-mono">
            <div className="rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5">
              <div className="text-[9px] uppercase text-zinc-500">30d Burn</div>
              <div className="text-xs font-semibold text-zinc-100">
                {formatCurrency(incident.projected_30d_burn)}
              </div>
            </div>
            <div className="rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5">
              <div className="text-[9px] uppercase text-zinc-500">ARR at Risk</div>
              <div className="text-xs font-semibold text-rose-400">
                {formatCurrency(incident.arr_at_risk)}
              </div>
            </div>
            <div className="rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5">
              <div className="text-[9px] uppercase text-zinc-500">Status</div>
              <div className="text-xs font-semibold uppercase text-emerald-400">
                {incident.status}
              </div>
            </div>
          </div>

          {/* 3 Clean Tabs */}
          <div className="mt-3 flex items-center gap-1 rounded-md border border-white/[0.08] bg-[#09090B] p-0.5">
            <button
              type="button"
              onClick={() => setTab("lineage")}
              className={`flex-1 rounded px-2.5 py-1.5 text-[11px] font-medium transition ${
                tab === "lineage"
                  ? "bg-[#141418] text-zinc-100"
                  : "text-zinc-500 hover:text-zinc-300"
              }`}
            >
              Root Cause &amp; Git Diff
            </button>
            <button
              type="button"
              onClick={() => setTab("remediation")}
              className={`flex-1 rounded px-2.5 py-1.5 text-[11px] font-medium transition ${
                tab === "remediation"
                  ? "bg-[#141418] text-zinc-100"
                  : "text-zinc-500 hover:text-zinc-300"
              }`}
            >
              SQL / Infra Patch
            </button>
            <button
              type="button"
              onClick={() => setTab("recovery")}
              className={`flex-1 rounded px-2.5 py-1.5 text-[11px] font-medium transition ${
                tab === "recovery"
                  ? "bg-[#141418] text-zinc-100"
                  : "text-zinc-500 hover:text-zinc-300"
              }`}
            >
              Customer Outreach
            </button>
          </div>
        </div>

        {/* Scrollable Drawer Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
          {tab === "lineage" && (
            <>
              {rem && (
                <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5 leading-relaxed text-zinc-300">
                  {rem.summary}
                </div>
              )}

              {/* Temporal Git Commit Card */}
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2 flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-200">
                    <GitCommitHorizontal className="h-4 w-4 text-zinc-400" />
                    Temporal Git Commit
                  </span>
                  {dep && (
                    <span className="rounded border border-white/[0.08] bg-[#141418] px-2 py-0.5 font-mono text-[10px] text-zinc-300">
                      {dep.temporal_delta_minutes.toFixed(0)}m before onset
                    </span>
                  )}
                </div>
                {dep ? (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                      <span className="rounded bg-[#141418] px-1.5 py-0.5 text-zinc-100">
                        {dep.commit_sha}
                      </span>
                      <span className="text-zinc-400">@{dep.author}</span>
                      <span className="text-zinc-500">{dep.repo}</span>
                    </div>
                    <div className="font-medium text-zinc-100">{dep.pr_title}</div>
                    <p className="text-zinc-400">{dep.diff_summary}</p>
                    <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-2.5 font-mono text-[11px] leading-relaxed">
                      {dep.code_snippet.split("\n").map((line, i) => (
                        <div
                          key={i}
                          className={
                            line.startsWith("+")
                              ? "text-emerald-400"
                              : line.startsWith("-")
                              ? "text-rose-400"
                              : "text-zinc-300"
                          }
                        >
                          {line}
                        </div>
                      ))}
                    </pre>
                  </div>
                ) : (
                  <p className="text-zinc-500">
                    No Git commit matched inside 4h lookback window.
                  </p>
                )}
              </div>

              {/* Z-Score Math Breakdown */}
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2 font-semibold text-zinc-200">
                  Deterministic Z-Score &amp; Exposure Math
                </div>
                <div className="space-y-2 font-mono text-[11px]">
                  {incident.cloud_signals.map((cs) => (
                    <div
                      key={cs.service_name}
                      className="rounded border border-white/[0.06] bg-[#141418] p-2.5"
                    >
                      <div className="flex justify-between text-zinc-100">
                        <span>{cs.service_name}</span>
                        <span>z = {cs.z_score.toFixed(2)}σ</span>
                      </div>
                      <div className="mt-1 text-zinc-400">
                        ${cs.baseline_hourly_cost.toFixed(2)}/hr → $
                        {cs.current_hourly_cost.toFixed(2)}/hr (+$
                        {cs.excess_hourly_cost.toFixed(2)}/hr)
                      </div>
                      <div className="mt-0.5 text-zinc-200">
                        30d Burn: ${cs.excess_hourly_cost.toFixed(2)} × 720h ={" "}
                        {formatCurrency(cs.projected_30d_burn)}
                      </div>
                    </div>
                  ))}
                  {incident.tenant_signals.map((ts) => (
                    <div
                      key={ts.tenant_id}
                      className="rounded border border-white/[0.06] bg-[#141418] p-2.5"
                    >
                      <div className="flex justify-between text-rose-400">
                        <span>{ts.tenant_name}</span>
                        <span>z = {ts.z_score.toFixed(2)}σ</span>
                      </div>
                      <div className="mt-1 text-zinc-400">
                        Err {ts.baseline_error_rate}% → {ts.current_error_rate}% • p95{" "}
                        {ts.baseline_p95_ms}ms → {ts.current_p95_ms}ms
                      </div>
                      <div className="mt-0.5 text-zinc-200">
                        ARR ({formatCurrency(ts.arr_usd)}) Risk ={" "}
                        {formatCurrency(ts.arr_at_risk)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Corroborating SQL EXPLAIN Logs */}
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2 flex items-center gap-1.5 font-semibold text-zinc-200">
                  <Terminal className="h-3.5 w-3.5 text-zinc-400" />
                  Corroborating SQL EXPLAIN &amp; API Logs ({incident.evidence.sql_api_logs.length})
                </div>
                <div className="space-y-2">
                  {incident.evidence.sql_api_logs.map((lg) => (
                    <div
                      key={lg.log_id}
                      className="rounded border border-white/[0.06] bg-[#070709] p-2.5 font-mono text-[11px]"
                    >
                      <div className="flex justify-between text-rose-400">
                        <span>{lg.error_code || "SLOW_QUERY"}</span>
                        <span className="text-zinc-400">
                          {lg.execution_time_ms.toFixed(0)}ms •{" "}
                          {lg.rows_scanned.toLocaleString()} rows
                        </span>
                      </div>
                      <div className="mt-1 break-all text-zinc-200">
                        {lg.query_fingerprint}
                      </div>
                      <div className="mt-1 text-zinc-500">{lg.stack_hint}</div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}

          {tab === "remediation" && rem && (
            <>
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2.5 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Code2 className="h-4 w-4 text-emerald-400" />
                    <span className="font-semibold text-zinc-100">
                      {rem.fix_title}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleCopy(rem.fix_diff, "patch")}
                    className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#141418] px-2 py-1 text-[11px] text-zinc-200 hover:border-white/[0.2]"
                  >
                    {copiedKey === "patch" ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-400" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3" />
                        Copy Patch
                      </>
                    )}
                  </button>
                </div>
                <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-3 font-mono text-[11px] leading-relaxed">
                  {rem.fix_diff.split("\n").map((line, i) => (
                    <div
                      key={i}
                      className={
                        line.startsWith("+")
                          ? "text-emerald-400"
                          : line.startsWith("-")
                          ? "text-rose-400"
                          : line.startsWith("--") || line.startsWith("#")
                          ? "text-zinc-500"
                          : "text-zinc-200"
                      }
                    >
                      {line}
                    </div>
                  ))}
                </pre>
              </div>

              {/* Automated GitHub PR Check */}
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2 flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-200">
                    <GitPullRequest className="h-4 w-4 text-emerald-400" />
                    Automated GitHub PR Check Preview
                  </span>
                  <span className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] text-emerald-400">
                    ALL CHECKS PASSED
                  </span>
                </div>
                <div className="space-y-1.5 font-mono text-[11px] text-zinc-300">
                  <div className="flex items-center justify-between">
                    <span>✓ margin-radar/sargability-lint</span>
                    <span className="text-emerald-400">0 issues</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span>✓ margin-radar/finops-burn-guardrail</span>
                    <span className="text-emerald-400">
                      -{formatCurrency(incident.projected_30d_burn)}/30d
                    </span>
                  </div>
                </div>
              </div>

              {/* Slack Alert Preview */}
              <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-3.5">
                <div className="mb-2 flex items-center gap-1.5 font-semibold text-zinc-200">
                  <MessageSquare className="h-4 w-4 text-zinc-400" />
                  Slack <span className="font-mono text-zinc-300">#finops-alerts</span> Preview
                </div>
                <div className="rounded border-l-2 border-rose-500 bg-[#141418] p-2.5 font-mono text-[11px] text-zinc-300">
                  <div className="font-semibold text-zinc-100">
                    [{incident.severity.toUpperCase()}] {incident.title}
                  </div>
                  <div className="mt-1 text-zinc-400">
                    30d Burn: {formatCurrency(incident.projected_30d_burn)} | ARR Risk:{" "}
                    {formatCurrency(incident.arr_at_risk)} | Commit:{" "}
                    {dep?.commit_sha ?? "runtime"}
                  </div>
                </div>
              </div>
            </>
          )}

          {tab === "recovery" && (
            <div className="rounded-md border border-white/[0.08] bg-[#09090B] p-4">
              {rem?.csm_outreach ? (
                <>
                  <div className="mb-3 flex items-center justify-between">
                    <div>
                      <div className="flex items-center gap-1.5 font-semibold text-zinc-100">
                        <Mail className="h-4 w-4 text-zinc-400" />
                        CSM Outreach for {rem.csm_outreach.recipient_tenant}
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] text-zinc-400">
                        {rem.csm_outreach.recipient_tier} •{" "}
                        {formatCurrency(rem.csm_outreach.arr_usd)} ARR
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
                      className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#141418] px-2.5 py-1 text-[11px] text-zinc-200 hover:border-white/[0.2]"
                    >
                      {copiedKey === "csm" ? (
                        <>
                          <Check className="h-3 w-3 text-emerald-400" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" />
                          Copy Email
                        </>
                      )}
                    </button>
                  </div>
                  <div className="rounded border border-white/[0.06] bg-[#070709] p-3.5">
                    <div className="mb-2 border-b border-white/[0.08] pb-2 font-medium text-zinc-200">
                      Subject: {rem.csm_outreach.subject}
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-zinc-300">
                      {rem.csm_outreach.body}
                    </pre>
                  </div>
                </>
              ) : (
                <div className="py-8 text-center text-zinc-400">
                  <ShieldCheck className="mx-auto mb-2 h-6 w-6 text-emerald-400" />
                  No enterprise customer SLA degradation detected on this CloudLeak incident. Customer outreach is not required.
                </div>
              )}
            </div>
          )}
        </div>

        {/* Sticky Drawer Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.08] bg-[#0B0B0E] px-5 py-3">
          <button
            type="button"
            onClick={handleExportPostMortem}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-white/[0.2]"
          >
            <Download className="h-3.5 w-3.5" />
            Export Post-Mortem (.md)
          </button>

          {incident.status !== "resolved" ? (
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onAction(incident.id, "resolved")}
              className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {isBusy ? "Deploying..." : "Deploy Guardrail & Resolve"}
            </button>
          ) : (
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onAction(incident.id, "active")}
              className="rounded-md border border-white/[0.1] bg-[#141418] px-3.5 py-1.5 text-xs font-medium text-zinc-200 hover:border-white/[0.2] disabled:opacity-50"
            >
              Re-open Incident
            </button>
          )}
        </div>
      </aside>
    </div>
  );
}
