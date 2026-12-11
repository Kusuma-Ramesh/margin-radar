"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileSpreadsheet,
  GitBranch,
  GitCommitHorizontal,
  Loader2,
  Upload,
  X,
} from "lucide-react";
import {
  CsvIngestResponse,
  GitHubScanResponse,
  ingestCsvLogs,
  scanGitHubRepo,
} from "@/lib/api";
import { useTelemetry } from "./TelemetryProvider";

interface ConnectDataModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const SAMPLE_CSV = `service,hourly_cost_usd,latency_ms,status_code,tenant_id,sql_query,commit_sha
aws-rds-prod,196.40,3920,504,ten_stark,"SELECT * FROM ledger_entries WHERE tenant_id = 'ten_stark' AND metadata::text ILIKE '%us%'",csv901e`;

export function ConnectDataModal({ isOpen, onClose }: ConnectDataModalProps) {
  const { refresh, showToast } = useTelemetry();
  const [tab, setTab] = useState<"github" | "csv">("github");

  // GitHub scanner state
  const [repo, setRepo] = useState("tiangolo/fastapi");
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState<GitHubScanResponse | null>(null);
  const [scanError, setScanError] = useState<string | null>(null);

  // CSV ingest state
  const [csvText, setCsvText] = useState(SAMPLE_CSV);
  const [csvFilename, setCsvFilename] = useState("production_telemetry.csv");
  const [ingestingCsv, setIngestingCsv] = useState(false);
  const [csvResult, setCsvResult] = useState<CsvIngestResponse | null>(null);
  const [csvError, setCsvError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setScanning(true);
    setScanError(null);
    try {
      const res = await scanGitHubRepo(repo, 10);
      setScanResult(res);
      showToast(
        `Scanned ${res.scanned_commits_count} real commits from ${res.repo} (${res.flagged_commits_count} flagged)`
      );
    } catch (err) {
      setScanError(err instanceof Error ? err.message : "Failed to scan GitHub repository");
    } finally {
      setScanning(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCsvFilename(file.name);
    const text = await file.text();
    setCsvText(text);
  };

  const handleCsvIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    setIngestingCsv(true);
    setCsvError(null);
    try {
      const res = await ingestCsvLogs(csvText, csvFilename);
      setCsvResult(res);
      await refresh();
      showToast(`Ingested ${res.rows_parsed} CSV rows from ${res.filename}`);
    } catch (err) {
      setCsvError(err instanceof Error ? err.message : "CSV ingestion failed");
    } finally {
      setIngestingCsv(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-white/[0.08] bg-[#0E0E11] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">
              Connect Real Repository or Telemetry Data
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Scan live public GitHub commit diffs or upload real CSV telemetry logs into the detector.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Switch Tabs */}
        <div className="flex items-center gap-1 border-b border-white/[0.08] bg-[#09090B] px-5 py-2">
          <button
            type="button"
            onClick={() => setTab("github")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              tab === "github"
                ? "bg-[#141418] text-zinc-100 border border-white/[0.08]"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <GitBranch className="h-3.5 w-3.5" />
            Scan Public GitHub Repo
          </button>
          <button
            type="button"
            onClick={() => setTab("csv")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              tab === "csv"
                ? "bg-[#141418] text-zinc-100 border border-white/[0.08]"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Upload CSV Telemetry Logs
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5">
          {tab === "github" ? (
            <div className="space-y-4">
              <form onSubmit={handleScan} className="flex flex-col gap-2 sm:flex-row">
                <input
                  value={repo}
                  onChange={(e) => setRepo(e.target.value)}
                  placeholder="owner/repo or https://github.com/owner/repo"
                  className="flex-1 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={scanning || !repo.trim()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-md bg-zinc-100 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
                >
                  {scanning ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Scanning GitHub...
                    </>
                  ) : (
                    <>
                      <GitCommitHorizontal className="h-3.5 w-3.5" />
                      Scan Latest 10 Commits
                    </>
                  )}
                </button>
              </form>

              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
                <span>Try:</span>
                {["tiangolo/fastapi", "pallets/flask", "encode/httpx"].map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    onClick={() => setRepo(sample)}
                    className="rounded border border-white/[0.08] bg-[#09090B] px-2 py-0.5 font-mono text-[11px] text-zinc-300 hover:border-zinc-600"
                  >
                    {sample}
                  </button>
                ))}
              </div>

              {scanError && (
                <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
                  {scanError}
                </div>
              )}

              {scanResult && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-2 font-mono text-[11px]">
                    <span className="text-zinc-200">
                      {scanResult.repo} • {scanResult.scanned_commits_count} commits fetched
                    </span>
                    <span className="text-zinc-400">
                      {scanResult.flagged_commits_count} flagged • {scanResult.scan_latency_ms}ms
                    </span>
                  </div>

                  <div className="space-y-2">
                    {scanResult.commits.map((c) => (
                      <div
                        key={c.sha}
                        className="rounded-md border border-white/[0.08] bg-[#09090B] p-3 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                              <span className="rounded bg-[#141418] px-1.5 py-0.5 text-zinc-200">
                                {c.short_sha}
                              </span>
                              <span className="text-zinc-400">{c.author}</span>
                              {c.risk_score > 0 ? (
                                <span className="rounded border border-rose-500/30 bg-rose-500/10 px-1.5 py-0.5 text-[10px] text-rose-300">
                                  RISK {c.risk_score}/100
                                </span>
                              ) : (
                                <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                  CLEAN
                                </span>
                              )}
                            </div>
                            <div className="mt-1 truncate font-medium text-zinc-100">
                              {c.message}
                            </div>
                          </div>

                          <a
                            href={c.html_url}
                            target="_blank"
                            rel="noreferrer"
                            className="shrink-0 rounded p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
                            title="View commit on GitHub"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        </div>

                        {c.findings.length > 0 && (
                          <div className="mt-2 space-y-1.5 border-t border-white/[0.06] pt-2">
                            {c.findings.map((f, idx) => (
                              <div
                                key={`${c.sha}_${f.rule_id}_${idx}`}
                                className="flex items-start gap-2 rounded bg-[#141418] px-2.5 py-1.5 text-[11px]"
                              >
                                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-rose-400" />
                                <div>
                                  <span className="font-mono font-semibold text-rose-300">
                                    {f.rule_id}
                                  </span>{" "}
                                  <span className="text-zinc-200">— {f.title}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <form onSubmit={handleCsvIngest} className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-1.5 text-xs text-zinc-200 hover:border-zinc-600">
                  <Upload className="h-3.5 w-3.5" />
                  <span>Choose .CSV File</span>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    onChange={handleFileChange}
                    className="hidden"
                  />
                </label>
                <span className="font-mono text-[11px] text-zinc-400">
                  File: {csvFilename}
                </span>
              </div>

              <textarea
                rows={6}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                className="w-full rounded-md border border-white/[0.08] bg-[#09090B] p-3 font-mono text-[11px] text-zinc-200 focus:border-zinc-500 focus:outline-none"
              />

              {csvError && (
                <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
                  {csvError}
                </div>
              )}

              {csvResult && (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    Ingested {csvResult.rows_parsed} CSV rows ({csvResult.static_findings.length} static rule catches)
                  </div>
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={ingestingCsv || !csvText.trim()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
                >
                  {ingestingCsv ? "Ingesting CSV..." : "Analyze & Ingest CSV"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
