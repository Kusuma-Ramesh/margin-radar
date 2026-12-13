"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy, Pause, Play, Radio, Send, Terminal } from "lucide-react";
import {
  StreamEvent,
  fetchStreamEvents,
  getPublicOrigin,
  ingestTelemetry,
} from "@/lib/api";
import { useTelemetry } from "@/components/TelemetryProvider";

function buildCurlSnippet(origin: string): string {
  return `curl -X POST ${origin}/api/v1/ingest \\
  -H "Content-Type: application/json" \\
  -d '{
    "service": "aws-rds-prod",
    "hourly_cost_usd": 195.0,
    "sql_query": "SELECT * FROM ledger_entries WHERE tenant_id = '\''ten_acme'\'' AND metadata::text ILIKE '\''%us%'\''",
    "latency_ms": 3850.0,
    "status_code": 504,
    "tenant_id": "ten_acme",
    "commit_sha": "wh81c04",
    "code_diff": "+ WHERE metadata::text ILIKE '\''%us%'\''"
  }'`;
}

export default function LiveStreamPage() {
  const { data, toggleStream, refresh, showToast } = useTelemetry();
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [copied, setCopied] = useState(false);
  const [sendingWebhook, setSendingWebhook] = useState(false);
  const [origin, setOrigin] = useState("http://localhost:3000");

  useEffect(() => {
    setOrigin(getPublicOrigin());
  }, []);

  const curlSnippet = buildCurlSnippet(origin);

  const loadEvents = useCallback(async () => {
    try {
      const list = await fetchStreamEvents(60);
      setEvents(list);
    } catch {
      // handled by context
    }
  }, []);

  useEffect(() => {
    loadEvents();
  }, [loadEvents, data?.stream_status?.tick_count]);

  const streamActive = data?.stream_status?.active ?? true;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(curlSnippet);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore
    }
  };

  const handleFireSampleWebhook = async () => {
    setSendingWebhook(true);
    try {
      const res = await ingestTelemetry({
        service: "aws-rds-prod",
        hourly_cost_usd: 195.0,
        sql_query:
          "SELECT * FROM ledger_entries WHERE tenant_id = 'ten_acme' AND metadata::text ILIKE '%us%'",
        latency_ms: 3850.0,
        status_code: 504,
        tenant_id: "ten_acme",
        commit_sha: "wh81c04",
        code_diff: "+ WHERE metadata::text ILIKE '%us%'",
      });
      await loadEvents();
      await refresh();
      showToast(
        `Webhook ${res.event_id} ingested (${res.static_findings.length} static catches, z=${res.z_score_cloud})`
      );
    } finally {
      setSendingWebhook(false);
    }
  };

  const visibleEvents = events.filter((ev) =>
    sourceFilter === "all" ? true : ev.source === sourceFilter
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Radio
                className={`h-4 w-4 ${
                  streamActive ? "text-emerald-400 animate-pulse" : "text-zinc-500"
                }`}
              />
              <h1 className="text-sm font-semibold text-zinc-100">
                Real-Time Stream Engine
              </h1>
            </div>
            <button
              type="button"
              onClick={toggleStream}
              className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-[11px] font-medium ${
                streamActive
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                  : "border-white/[0.08] bg-[#09090B] text-zinc-300"
              }`}
            >
              {streamActive ? (
                <>
                  <Pause className="h-3 w-3" /> Pause 3s Ticks
                </>
              ) : (
                <>
                  <Play className="h-3 w-3" /> Resume 3s Ticks
                </>
              )}
            </button>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-zinc-400">
            Background async worker emits continuous SaaS spend, latency, and tenant health ticks every{" "}
            <span className="font-mono text-zinc-200">3s</span>. External apps push real telemetry into{" "}
            <code className="rounded bg-[#09090B] px-1.5 py-0.5 font-mono text-zinc-200">
              POST /api/v1/ingest
            </code>
            .
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={sendingWebhook}
              onClick={handleFireSampleWebhook}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
            >
              <Send className="h-3.5 w-3.5" />
              {sendingWebhook ? "Sending..." : "Fire Sample Webhook"}
            </button>
            <span className="font-mono text-[11px] text-zinc-500">
              Total ticks: {data?.stream_status?.tick_count ?? 0}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-7">
          <div className="mb-2 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold text-zinc-300">
              <Terminal className="h-3.5 w-3.5 text-zinc-400" />
              External Webhook Ingestion (cURL)
            </span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] px-2 py-1 text-[11px] text-zinc-300 hover:border-white/[0.2]"
            >
              {copied ? (
                <>
                  <Check className="h-3 w-3 text-emerald-400" /> Copied
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" /> Copy cURL
                </>
              )}
            </button>
          </div>
          <pre className="overflow-x-auto rounded border border-white/[0.06] bg-[#070709] p-3 font-mono text-[11px] leading-relaxed text-zinc-300">
            {curlSnippet}
          </pre>
        </div>
      </div>

      <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] px-4 py-2.5">
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold text-zinc-100">
              Incoming Telemetry Stream ({visibleEvents.length})
            </span>
            {streamActive && (
              <span className="rounded border border-emerald-500/20 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-400">
                AUTO-REFRESH 3S
              </span>
            )}
          </div>

          <div className="flex items-center gap-1 rounded border border-white/[0.08] bg-[#09090B] p-0.5 text-[11px]">
            {[
              { id: "all", label: "All" },
              { id: "stream_worker", label: "Stream Worker" },
              { id: "webhook_ingest", label: "Webhook Ingest" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setSourceFilter(item.id)}
                className={`rounded px-2.5 py-1 font-medium ${
                  sourceFilter === item.id
                    ? "bg-[#141418] text-zinc-100"
                    : "text-zinc-500 hover:text-zinc-300"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className="max-h-[500px] overflow-auto">
          <table className="w-full border-collapse text-left font-mono text-[11px]">
            <thead className="sticky top-0 bg-[#0B0B0E] text-[10px] uppercase text-zinc-500">
              <tr className="border-b border-white/[0.08]">
                <th className="px-3 py-2">Timestamp (UTC)</th>
                <th className="px-3 py-2">Data Provenance</th>
                <th className="px-3 py-2">Service</th>
                <th className="px-3 py-2">Tenant</th>
                <th className="px-3 py-2 text-right">Cost/hr</th>
                <th className="px-3 py-2 text-right">Latency</th>
                <th className="px-3 py-2 text-right">Status</th>
                <th className="px-3 py-2 text-right">Z-Score</th>
                <th className="px-3 py-2">Query / Endpoint</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {visibleEvents.map((ev) => {
                const isErr = ev.status_code >= 400;
                const isSpike = ev.z_score >= 2.8;
                return (
                  <tr
                    key={ev.event_id}
                    className={
                      isErr || isSpike
                        ? "bg-rose-500/[0.04] hover:bg-rose-500/[0.08]"
                        : "hover:bg-[#141418]"
                    }
                  >
                    <td className="whitespace-nowrap px-3 py-2 text-zinc-500">
                      {ev.timestamp.replace("T", " ").replace("Z", "")}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] ${
                          ev.data_source === "SANDBOX_SIM"
                            ? "border-white/[0.08] bg-[#09090B] text-zinc-500"
                            : "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                        }`}
                      >
                        {ev.data_source}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-zinc-200">
                      {ev.service}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-zinc-300">
                      {ev.tenant_name || "—"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right text-zinc-200">
                      ${ev.hourly_cost_usd.toFixed(2)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right text-zinc-300">
                      {ev.latency_ms.toFixed(0)}ms
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          isErr
                            ? "bg-rose-500/15 text-rose-400"
                            : "bg-emerald-500/10 text-emerald-400"
                        }`}
                      >
                        {ev.status_code}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <span
                        className={
                          isSpike
                            ? "font-semibold text-rose-400"
                            : "text-zinc-500"
                        }
                      >
                        {ev.z_score.toFixed(2)}σ
                      </span>
                    </td>
                    <td className="max-w-xs truncate px-3 py-2 text-zinc-400">
                      {ev.sql_query || "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
