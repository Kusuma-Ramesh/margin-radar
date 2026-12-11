"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Play,
  ShieldAlert,
  TerminalSquare,
  Zap,
} from "lucide-react";
import {
  AnalyzeResponse,
  IngestResponse,
  analyzeSqlAndDiff,
  formatCurrency,
  ingestTelemetry,
} from "@/lib/api";
import { useTelemetry } from "@/components/TelemetryProvider";

interface SandboxPreset {
  id: string;
  label: string;
  service: string;
  hourlyCost: number;
  latencyMs: number;
  statusCode: number;
  tenantId: string;
  commitSha: string;
  sqlQuery: string;
  codeDiff: string;
}

const PRESETS: SandboxPreset[] = [
  {
    id: "missing_partition",
    label: "Missing Partition Filter",
    service: "aws-rds-prod",
    hourlyCost: 192.0,
    latencyMs: 3940,
    statusCode: 504,
    tenantId: "ten_stark",
    commitSha: "prt901a",
    sqlQuery:
      "SELECT id, tenant_id, amount_cents FROM ledger_entries WHERE tenant_id = 'ten_stark' AND DATE_TRUNC('month', created_at) = '2026-12-01'",
    codeDiff:
      "- WHERE tenant_id = :tid AND created_at >= :month_start AND created_at < :month_end\n+ WHERE tenant_id = :tid AND DATE_TRUNC('month', created_at) = :month_bucket",
  },
  {
    id: "select_star_scan",
    label: "SELECT * Warehouse Scan",
    service: "aws-rds-prod",
    hourlyCost: 168.0,
    latencyMs: 4410,
    statusCode: 504,
    tenantId: "ten_acme",
    commitSha: "sel442b",
    sqlQuery:
      "SELECT * FROM audit_events WHERE tenant_id = 'ten_acme' AND payload::text ILIKE '%invoice%'",
    codeDiff:
      "- SELECT id, event_ts FROM audit_events WHERE tenant_id = :tid AND event_ts >= :since LIMIT 200\n+ SELECT * FROM audit_events WHERE tenant_id = :tid AND payload::text ILIKE '%invoice%'",
  },
  {
    id: "breaking_webhook_schema",
    label: "Breaking Webhook Schema",
    service: "aws-eks-workers",
    hourlyCost: 61.0,
    latencyMs: 2450,
    statusCode: 401,
    tenantId: "ten_globex",
    commitSha: "whk772c",
    sqlQuery: "POST /api/v2/webhooks/ingest [sig_algo=sha256]",
    codeDiff:
      "- accepted_algos = ('sha256', 'sha512')\n+ accepted_algos = ('sha512',)",
  },
];

export default function SqlDiffSandboxPage() {
  const { data, refresh, showToast } = useTelemetry();
  const [service, setService] = useState(PRESETS[0].service);
  const [hourlyCost, setHourlyCost] = useState(PRESETS[0].hourlyCost);
  const [latencyMs, setLatencyMs] = useState(PRESETS[0].latencyMs);
  const [statusCode, setStatusCode] = useState(PRESETS[0].statusCode);
  const [tenantId, setTenantId] = useState(PRESETS[0].tenantId);
  const [commitSha, setCommitSha] = useState(PRESETS[0].commitSha);
  const [sqlQuery, setSqlQuery] = useState(PRESETS[0].sqlQuery);
  const [codeDiff, setCodeDiff] = useState(PRESETS[0].codeDiff);

  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null);
  const [ingestResult, setIngestResult] = useState<IngestResponse | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isIngesting, setIsIngesting] = useState(false);

  const runStatic = async (q = sqlQuery, d = codeDiff) => {
    setIsAnalyzing(true);
    try {
      const res = await analyzeSqlAndDiff(q, d);
      setAnalysis(res);
    } finally {
      setIsAnalyzing(false);
    }
  };

  useEffect(() => {
    runStatic(PRESETS[0].sqlQuery, PRESETS[0].codeDiff);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyPreset = (p: SandboxPreset) => {
    setService(p.service);
    setHourlyCost(p.hourlyCost);
    setLatencyMs(p.latencyMs);
    setStatusCode(p.statusCode);
    setTenantId(p.tenantId);
    setCommitSha(p.commitSha);
    setSqlQuery(p.sqlQuery);
    setCodeDiff(p.codeDiff);
    setIngestResult(null);
    runStatic(p.sqlQuery, p.codeDiff);
  };

  const handleIngest = async () => {
    setIsIngesting(true);
    try {
      const res = await ingestTelemetry({
        service,
        hourly_cost_usd: Number(hourlyCost),
        sql_query: sqlQuery,
        latency_ms: Number(latencyMs),
        status_code: Number(statusCode),
        tenant_id: tenantId || null,
        commit_sha: commitSha || null,
        code_diff: codeDiff,
      });
      setIngestResult(res);
      await refresh();
      showToast(
        `Ingested ${res.event_id} • ${res.triggered_incidents.length} correlated incident(s)`
      );
    } finally {
      setIsIngesting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
        <div>
          <div className="flex items-center gap-2">
            <TerminalSquare className="h-4 w-4 text-zinc-300" />
            <h1 className="text-sm font-semibold text-zinc-100">
              SQL &amp; Git Diff Static Sandbox + Live Ingestion
            </h1>
          </div>
          <p className="mt-1 text-xs text-zinc-400">
            Test deterministic SQL/diff anti-pattern rules or ingest payloads into{" "}
            <code className="font-mono text-zinc-200">POST /api/v1/ingest</code>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => applyPreset(p)}
              className="rounded-md border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-white/[0.2] hover:text-zinc-100"
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Service
              </label>
              <select
                value={service}
                onChange={(e) => setService(e.target.value)}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              >
                <option value="aws-rds-prod">aws-rds-prod</option>
                <option value="aws-eks-workers">aws-eks-workers</option>
                <option value="aws-s3-egress">aws-s3-egress</option>
                <option value="ai-inference-gpu">ai-inference-gpu</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Hourly Cost ($/hr)
              </label>
              <input
                type="number"
                value={hourlyCost}
                onChange={(e) => setHourlyCost(Number(e.target.value))}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              />
            </div>

            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Latency (ms)
              </label>
              <input
                type="number"
                value={latencyMs}
                onChange={(e) => setLatencyMs(Number(e.target.value))}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              />
            </div>

            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Status Code
              </label>
              <input
                type="number"
                value={statusCode}
                onChange={(e) => setStatusCode(Number(e.target.value))}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              />
            </div>

            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Tenant Account
              </label>
              <select
                value={tenantId}
                onChange={(e) => setTenantId(e.target.value)}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              >
                {(data?.tenants ?? []).map((t) => (
                  <option key={t.tenant_id} value={t.tenant_id}>
                    {t.tenant_name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
                Commit SHA
              </label>
              <input
                value={commitSha}
                onChange={(e) => setCommitSha(e.target.value)}
                className="w-full rounded border border-white/[0.08] bg-[#09090B] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
              SQL Query / Request Payload
            </label>
            <textarea
              rows={3}
              value={sqlQuery}
              onChange={(e) => setSqlQuery(e.target.value)}
              className="w-full rounded border border-white/[0.08] bg-[#070709] p-2.5 font-mono text-xs text-zinc-200 focus:border-zinc-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase text-zinc-500">
              Git Unified Diff Snippet
            </label>
            <textarea
              rows={4}
              value={codeDiff}
              onChange={(e) => setCodeDiff(e.target.value)}
              className="w-full rounded border border-white/[0.08] bg-[#070709] p-2.5 font-mono text-xs text-zinc-200 focus:border-zinc-500 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <button
              type="button"
              disabled={isAnalyzing}
              onClick={() => runStatic()}
              className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:border-white/[0.2]"
            >
              <Play className="h-3.5 w-3.5" />
              {isAnalyzing ? "Analyzing..." : "Run Static Rules"}
            </button>

            <button
              type="button"
              disabled={isIngesting}
              onClick={handleIngest}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
            >
              <Zap className="h-3.5 w-3.5" />
              {isIngesting ? "Ingesting..." : "Ingest & Run Z-Score Detector"}
            </button>
          </div>
        </div>

        <div className="space-y-4 lg:col-span-6">
          <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-rose-400" />
                <span className="text-xs font-semibold text-zinc-100">
                  Deterministic Static Rule Catches
                </span>
              </div>
              {analysis && (
                <div className="flex items-center gap-2 font-mono text-[11px]">
                  <span
                    className={`rounded px-2 py-0.5 font-semibold ${
                      analysis.risk_score >= 60
                        ? "bg-rose-500/15 text-rose-400"
                        : analysis.risk_score > 0
                        ? "bg-[#141418] text-zinc-200"
                        : "bg-emerald-500/10 text-emerald-400"
                    }`}
                  >
                    RISK SCORE: {analysis.risk_score}/100
                  </span>
                  <span className="text-zinc-500">
                    {analysis.analyzer_latency_ms}ms
                  </span>
                </div>
              )}
            </div>

            {analysis && analysis.static_findings.length > 0 ? (
              <div className="space-y-2.5">
                {analysis.static_findings.map((f) => (
                  <div
                    key={f.rule_id}
                    className="rounded border border-white/[0.08] bg-[#09090B] p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-rose-400">
                        {f.rule_id}
                      </span>
                      <span className="rounded border border-rose-500/30 bg-rose-500/10 px-1.5 py-0.5 font-mono text-[9px] uppercase text-rose-400">
                        {f.severity}
                      </span>
                    </div>
                    <div className="mt-1 font-semibold text-zinc-100">{f.title}</div>
                    <p className="mt-1 text-[11px] text-zinc-400">{f.explanation}</p>
                    <div className="mt-2 rounded bg-[#070709] px-2 py-1 font-mono text-[10px] text-emerald-400">
                      Fix: {f.remediation_hint}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded border border-white/[0.08] bg-[#09090B] p-6 text-center text-xs text-zinc-400">
                <CheckCircle2 className="mx-auto mb-1.5 h-5 w-5 text-emerald-400" />
                Zero static anti-patterns detected in current SQL / Diff.
              </div>
            )}
          </div>

          {ingestResult && (
            <div className="rounded-lg border border-white/[0.12] bg-[#0E0E11] p-4 text-xs">
              <div className="mb-2 flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-100">
                  <AlertTriangle className="h-4 w-4 text-rose-400" />
                  Live Ingestion Result ({ingestResult.event_id})
                </span>
                <span className="font-mono text-[11px] text-zinc-400">
                  Detector: {ingestResult.detector_latency_ms}ms
                </span>
              </div>
              <div className="grid grid-cols-3 gap-2 font-mono">
                <div className="rounded border border-white/[0.08] bg-[#09090B] p-2">
                  <div className="text-[10px] text-zinc-500">Cloud Z-Score</div>
                  <div className="text-sm font-semibold text-zinc-100">
                    {ingestResult.z_score_cloud.toFixed(2)}σ
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#09090B] p-2">
                  <div className="text-[10px] text-zinc-500">Tenant Z-Score</div>
                  <div className="text-sm font-semibold text-rose-400">
                    {ingestResult.z_score_tenant.toFixed(2)}σ
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#09090B] p-2">
                  <div className="text-[10px] text-zinc-500">Incidents</div>
                  <div className="text-sm font-semibold text-zinc-100">
                    {ingestResult.triggered_incidents.length} matched
                  </div>
                </div>
              </div>
              {ingestResult.triggered_incidents[0] && (
                <div className="mt-2.5 rounded border border-white/[0.08] bg-[#09090B] p-2.5 font-mono text-[11px] text-zinc-300">
                  Triggered: {ingestResult.triggered_incidents[0].title} (
                  {formatCurrency(
                    ingestResult.triggered_incidents[0].total_exposure_usd
                  )}{" "}
                  total exposure)
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
