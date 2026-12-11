"use client";

import React, { useState } from "react";
import { Cpu, Database, Globe, Webhook, X, Zap } from "lucide-react";
import { ScenarioType, TenantSummary, formatCurrency } from "@/lib/api";

interface ScenarioModalProps {
  isOpen: boolean;
  onClose: () => void;
  tenants: TenantSummary[];
  onInject: (
    scenario: ScenarioType,
    targetTenantId: string | null,
    severityMultiplier: number
  ) => Promise<void>;
  isSubmitting: boolean;
}

const SCENARIOS: {
  id: ScenarioType;
  title: string;
  tag: string;
  description: string;
  needsTenant: boolean;
  icon: React.ReactNode;
}[] = [
  {
    id: "unindexed_sql_deploy",
    title: "Unindexed SQL Deploy (Dual Impact)",
    tag: "CloudLeak + ChurnRadar",
    description:
      "Simulates a deploy adding an unindexed ILIKE scan on audit_events, spiking RDS burn and enterprise tenant 504 errors.",
    needsTenant: true,
    icon: <Database className="h-4 w-4 text-rose-400" />,
  },
  {
    id: "rogue_autoscaler_loop",
    title: "Rogue EKS Worker Retry Loop",
    tag: "CloudLeak",
    description:
      "Simulates backoff=0 on a dead-letter webhook consumer, spinning up Karpenter nodes and surging compute spend.",
    needsTenant: false,
    icon: <Cpu className="h-4 w-4 text-zinc-300" />,
  },
  {
    id: "s3_egress_leak",
    title: "S3 Public NAT Egress Leak",
    tag: "CloudLeak",
    description:
      "Simulates disabling the S3 VPC Gateway Endpoint in Terraform, routing analytics sync over paid NAT egress.",
    needsTenant: false,
    icon: <Globe className="h-4 w-4 text-zinc-300" />,
  },
  {
    id: "enterprise_webhook_stall",
    title: "Enterprise Webhook HMAC Regression",
    tag: "ChurnRadar",
    description:
      "Simulates rejecting legacy SHA-256 webhook signatures, spiking 401 failures and dropping active seats.",
    needsTenant: true,
    icon: <Webhook className="h-4 w-4 text-rose-400" />,
  },
];

export function ScenarioModal({
  isOpen,
  onClose,
  tenants,
  onInject,
  isSubmitting,
}: ScenarioModalProps) {
  const [selected, setSelected] = useState<ScenarioType>("unindexed_sql_deploy");
  const [targetTenantId, setTargetTenantId] = useState<string>(
    tenants[0]?.tenant_id ?? "ten_stark"
  );
  const [multiplier, setMultiplier] = useState<number>(1.0);

  if (!isOpen) return null;

  const activeScenario = SCENARIOS.find((s) => s.id === selected) ?? SCENARIOS[0];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onInject(
      selected,
      activeScenario.needsTenant ? targetTenantId : null,
      multiplier
    );
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl rounded-xl border border-white/[0.08] bg-[#0E0E11] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md border border-white/[0.08] bg-[#141418] text-zinc-200">
              <Zap className="h-3.5 w-3.5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-zinc-100">
                Demo Scenario Injector
              </h2>
              <p className="text-xs text-zinc-400">
                Simulate synthetic failure modes to test deterministic correlation
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {SCENARIOS.map((sc) => {
              const isSelected = sc.id === selected;
              return (
                <button
                  key={sc.id}
                  type="button"
                  onClick={() => setSelected(sc.id)}
                  className={`flex flex-col items-start rounded-lg border p-3.5 text-left transition ${
                    isSelected
                      ? "border-white/[0.22] bg-[#141418]"
                      : "border-white/[0.08] bg-[#09090B] hover:border-white/[0.15]"
                  }`}
                >
                  <div className="flex w-full items-center justify-between">
                    {sc.icon}
                    <span className="rounded border border-white/[0.08] bg-[#0E0E11] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                      {sc.tag}
                    </span>
                  </div>
                  <div className="mt-2 text-xs font-semibold text-zinc-100">
                    {sc.title}
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">
                    {sc.description}
                  </p>
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {activeScenario.needsTenant && (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-300">
                  Target Enterprise Account
                </label>
                <select
                  value={targetTenantId}
                  onChange={(e) => setTargetTenantId(e.target.value)}
                  className="w-full rounded-md border border-white/[0.08] bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-zinc-500 focus:outline-none"
                >
                  {tenants.map((t) => (
                    <option key={t.tenant_id} value={t.tenant_id}>
                      {t.tenant_name} ({formatCurrency(t.arr_usd, true)} ARR)
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-300">
                Anomaly Severity Multiplier
              </label>
              <div className="grid grid-cols-4 gap-1.5">
                {[0.75, 1.0, 1.5, 2.0].map((val) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setMultiplier(val)}
                    className={`rounded-md border py-2 font-mono text-xs font-medium transition ${
                      multiplier === val
                        ? "border-white/[0.25] bg-[#141418] text-zinc-100"
                        : "border-white/[0.08] bg-[#09090B] text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {val}x
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/[0.08] pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-white/[0.08] px-3.5 py-1.5 text-xs font-medium text-zinc-300 hover:bg-[#141418]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-4 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-60"
            >
              <Zap className="h-3.5 w-3.5" />
              {isSubmitting ? "Injecting..." : "Inject Scenario"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
