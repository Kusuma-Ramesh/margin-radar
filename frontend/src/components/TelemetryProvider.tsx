"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  DashboardResponse,
  DataMode,
  Incident,
  IncidentStatus,
  ScenarioType,
  fetchOverview,
  resetEnvironment,
  simulateScenario,
  switchDataMode,
  toggleLiveStream,
  triggerLiveProbe,
  updateIncidentStatus,
} from "@/lib/api";

interface TelemetryContextValue {
  data: DashboardResponse | null;
  loading: boolean;
  error: string | null;
  toast: string | null;
  dismissToast: () => void;
  showToast: (msg: string) => void;
  refresh: () => Promise<void>;
  toggleStream: () => Promise<void>;
  setDataMode: (mode: DataMode) => Promise<void>;
  applyDashboard: (next: DashboardResponse) => void;
  runLiveProbe: () => Promise<void>;
  isProbing: boolean;
  injectPreset: (
    scenario: ScenarioType,
    targetTenantId?: string | null,
    severityMultiplier?: number
  ) => Promise<void>;
  resetDemo: () => Promise<void>;
  updateIncident: (incidentId: string, status: IncidentStatus) => Promise<void>;
  busyIncidentId: string | null;
  isInjecting: boolean;
  isResetting: boolean;
  selectedIncident: Incident | null;
  setSelectedIncidentId: (id: string | null) => void;
  commandPaletteOpen: boolean;
  setCommandPaletteOpen: React.Dispatch<React.SetStateAction<boolean>>;
}

const TelemetryContext = createContext<TelemetryContextValue | null>(null);

export function TelemetryProvider({ children }: { children: React.ReactNode }) {
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busyIncidentId, setBusyIncidentId] = useState<string | null>(null);
  const [isInjecting, setIsInjecting] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [isProbing, setIsProbing] = useState(false);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((cur) => (cur === msg ? null : cur));
    }, 4500);
  }, []);

  const dismissToast = useCallback(() => setToast(null), []);

  const refresh = useCallback(async () => {
    try {
      setError(null);
      const overview = await fetchOverview();
      setData(overview);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to connect to MarginRadar backend API"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Continuous 3s polling when backend stream engine is active
  const streamActive = data?.stream_status?.active ?? false;
  useEffect(() => {
    if (!streamActive) return;
    const timer = setInterval(() => {
      refresh();
    }, 3000);
    return () => clearInterval(timer);
  }, [streamActive, refresh]);

  // Global Cmd+K / Ctrl+K shortcut for Command Palette
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
      if (e.key === "Escape") {
        setCommandPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const toggleStream = useCallback(async () => {
    try {
      const res = await toggleLiveStream();
      await refresh();
      showToast(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to toggle stream");
    }
  }, [refresh, showToast]);

  const injectPreset = useCallback(
    async (
      scenario: ScenarioType,
      targetTenantId: string | null = null,
      severityMultiplier = 1.0
    ) => {
      setIsInjecting(true);
      try {
        const res = await simulateScenario({
          scenario,
          target_tenant_id: targetTenantId,
          severity_multiplier: severityMultiplier,
        });
        setData(res.dashboard);
        showToast(res.message);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to inject scenario");
      } finally {
        setIsInjecting(false);
      }
    },
    [showToast]
  );

  const resetDemo = useCallback(async () => {
    setIsResetting(true);
    try {
      const res = await resetEnvironment();
      setData(res);
      setSelectedIncidentId(null);
      showToast("Reset telemetry to 14-day baseline + seeded anomalies");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset telemetry");
    } finally {
      setIsResetting(false);
    }
  }, [showToast]);

  const updateIncident = useCallback(
    async (incidentId: string, status: IncidentStatus) => {
      setBusyIncidentId(incidentId);
      try {
        const res = await updateIncidentStatus(incidentId, status);
        await refresh();
        showToast(res.message);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to update incident");
      } finally {
        setBusyIncidentId(null);
      }
    },
    [refresh, showToast]
  );

  const selectedIncident = useMemo(() => {
    if (!data || !selectedIncidentId) return null;
    return data.incidents.find((i) => i.id === selectedIncidentId) ?? null;
  }, [data, selectedIncidentId]);

  const setDataMode = useCallback(
    async (mode: DataMode) => {
      try {
        const res = await switchDataMode(mode);
        await refresh();
        showToast(res.message);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to switch data mode");
      }
    },
    [refresh, showToast]
  );

  const applyDashboard = useCallback((next: DashboardResponse) => {
    setData(next);
  }, []);

  const runLiveProbe = useCallback(async () => {
    setIsProbing(true);
    try {
      const res = await triggerLiveProbe();
      setData(res.dashboard);
      showToast(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live probe failed");
    } finally {
      setIsProbing(false);
    }
  }, [showToast]);

  return (
    <TelemetryContext.Provider
      value={{
        data,
        loading,
        error,
        toast,
        dismissToast,
        showToast,
        refresh,
        toggleStream,
        setDataMode,
        applyDashboard,
        runLiveProbe,
        isProbing,
        injectPreset,
        resetDemo,
        updateIncident,
        busyIncidentId,
        isInjecting,
        isResetting,
        selectedIncident,
        setSelectedIncidentId,
        commandPaletteOpen,
        setCommandPaletteOpen,
      }}
    >
      {children}
    </TelemetryContext.Provider>
  );
}

export function useTelemetry() {
  const ctx = useContext(TelemetryContext);
  if (!ctx) {
    throw new Error("useTelemetry must be used inside TelemetryProvider");
  }
  return ctx;
}
