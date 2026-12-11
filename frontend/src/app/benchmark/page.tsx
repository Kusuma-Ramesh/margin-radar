"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Gauge, Play, XCircle } from "lucide-react";
import { BenchmarkResponse, runBenchmarkSuite } from "@/lib/api";

export default function BenchmarkPage() {
  const [result, setResult] = useState<BenchmarkResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const executeBenchmark = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await runBenchmarkSuite();
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark run failed");
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    executeBenchmark();
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
        <div>
          <div className="flex items-center gap-2">
            <Gauge className="h-4 w-4 text-zinc-300" />
            <h1 className="text-sm font-semibold text-zinc-100">
              Deterministic Detection &amp; Root-Cause Attribution Benchmark (20 Scenarios)
            </h1>
          </div>
          <p className="mt-1 text-xs text-zinc-400">
            Executes 12 multi-vector fault scenarios and 8 nominal noisy baselines against isolated SQLite telemetry databases.
          </p>
        </div>

        <button
          type="button"
          disabled={running}
          onClick={executeBenchmark}
          className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
        >
          <Play className="h-3.5 w-3.5" />
          {running ? "Running 20 Scenarios..." : "Re-Run 20-Scenario Suite"}
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {running && !result && (
        <div className="h-64 animate-pulse rounded-lg border border-white/[0.08] bg-[#0E0E11]" />
      )}

      {result && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
              <div className="font-mono text-[10px] uppercase text-zinc-500">
                PRECISION
              </div>
              <div className="mt-2 font-mono text-2xl font-semibold text-emerald-400">
                {(result.precision * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
              <div className="font-mono text-[10px] uppercase text-zinc-500">
                RECALL
              </div>
              <div className="mt-2 font-mono text-2xl font-semibold text-emerald-400">
                {(result.recall * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
              <div className="font-mono text-[10px] uppercase text-zinc-500">
                F1 SCORE
              </div>
              <div className="mt-2 font-mono text-2xl font-semibold text-zinc-100">
                {(result.f1_score * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
              <div className="font-mono text-[10px] uppercase text-zinc-500">
                COMMIT ATTRIBUTION
              </div>
              <div className="mt-2 font-mono text-2xl font-semibold text-zinc-100">
                {(result.attribution_accuracy * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4">
              <div className="font-mono text-[10px] uppercase text-zinc-500">
                AVG LATENCY
              </div>
              <div className="mt-2 font-mono text-2xl font-semibold text-zinc-100">
                {result.avg_latency_ms.toFixed(1)}ms
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="rounded-lg border border-white/[0.08] bg-[#0E0E11] p-4 lg:col-span-4">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                Confusion Matrix ({result.total_scenarios} Runs)
              </h2>
              <div className="grid grid-cols-2 gap-2.5 font-mono">
                <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-3">
                  <div className="text-[10px] text-emerald-400">TRUE POSITIVE (TP)</div>
                  <div className="mt-1 text-2xl font-bold text-emerald-400">
                    {result.tp}
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#09090B] p-3">
                  <div className="text-[10px] text-zinc-500">FALSE POSITIVE (FP)</div>
                  <div className="mt-1 text-2xl font-bold text-zinc-200">
                    {result.fp}
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#09090B] p-3">
                  <div className="text-[10px] text-zinc-500">FALSE NEGATIVE (FN)</div>
                  <div className="mt-1 text-2xl font-bold text-zinc-200">
                    {result.fn}
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#141418] p-3">
                  <div className="text-[10px] text-zinc-300">TRUE NEGATIVE (TN)</div>
                  <div className="mt-1 text-2xl font-bold text-zinc-100">
                    {result.tn}
                  </div>
                </div>
              </div>
            </div>

            <div className="overflow-hidden rounded-lg border border-white/[0.08] bg-[#0E0E11] lg:col-span-8">
              <div className="border-b border-white/[0.08] px-4 py-3 text-xs font-semibold text-zinc-200">
                Scenario-by-Scenario Evaluation Log
              </div>
              <div className="max-h-[420px] overflow-auto">
                <table className="w-full border-collapse text-left font-mono text-[11px]">
                  <thead className="sticky top-0 bg-[#0B0B0E] text-[10px] uppercase text-zinc-500">
                    <tr className="border-b border-white/[0.08]">
                      <th className="px-3 py-2">Scenario</th>
                      <th className="px-3 py-2">Expected</th>
                      <th className="px-3 py-2">Predicted</th>
                      <th className="px-3 py-2">Commit Attr</th>
                      <th className="px-3 py-2 text-right">Outcome</th>
                      <th className="px-3 py-2 text-right">Latency</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.05]">
                    {result.results.map((r) => (
                      <tr key={r.scenario_id} className="hover:bg-[#141418]">
                        <td className="px-3 py-2 font-sans text-xs text-zinc-200">
                          {r.name}
                        </td>
                        <td className="px-3 py-2 text-zinc-400">
                          {r.expected_category}
                        </td>
                        <td className="px-3 py-2 text-zinc-200">
                          {r.predicted_category}
                        </td>
                        <td className="px-3 py-2">
                          {r.attribution_correct ? (
                            <span className="inline-flex items-center gap-1 text-emerald-400">
                              <CheckCircle2 className="h-3 w-3" />
                              {r.attributed_commit || "none"}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-rose-400">
                              <XCircle className="h-3 w-3" />
                              {r.attributed_commit || "miss"}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                              r.outcome === "TP" || r.outcome === "TN"
                                ? "bg-emerald-500/10 text-emerald-400"
                                : "bg-rose-500/15 text-rose-400"
                            }`}
                          >
                            {r.outcome}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-right text-zinc-500">
                          {r.latency_ms.toFixed(1)}ms
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
