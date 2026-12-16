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
  fetchAuthStatus,
  fetchOverview,
  loginAdmin,
  pollAllConnectors,
  resetEnvironment,
  setStoredAdminToken,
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
  pollNow: () => Promise<void>;
  isPolling: boolean;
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
  authRequired: boolean;
  authenticated: boolean;
  authError: string | null;
  unlockWorkspace: (passcode: string) => Promise<void>;
  lockSignOut: () => void;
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
  const [isPolling, setIsPolling] = useState(false);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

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
      const auth = await fetchAuthStatus();
      setAuthRequired(auth.auth_required);
      setAuthenticated(auth.authenticated);
      if (auth.auth_required && !auth.authenticated) {
        setLoading(false);
        return;
      }
      const overview = await fetchOverview();
      setData(overview);
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Unable to connect to MarginRadar backend API";
      if (msg.startsWith("API 401:")) {
        setAuthRequired(true);
        setAuthenticated(false);
        setStoredAdminToken("");
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const unlockWorkspace = useCallback(
    async (passcode: string) => {
      setAuthError(null);
      try {
        const res = await loginAdmin(passcode);
        setStoredAdminToken(res.token);
        setAuthenticated(true);
        setAuthRequired(true);
        setLoading(true);
        await refresh();
        showToast("Workspace unlocked");
      } catch (err) {
        setAuthError(
          err instanceof Error && err.message.includes("401")
            ? "Invalid admin passcode"
            : err instanceof Error
            ? err.message
            : "Authentication failed"
        );
      }
    },
    [refresh, showToast]
  );

  const lockSignOut = useCallback(() => {
    setStoredAdminToken("");
    setAuthenticated(false);
    setData(null);
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Continuous 3s polling when backend stream engine is active and workspace is unlocked
  const streamActive = (data?.stream_status?.active ?? false) && authenticated;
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

  const pollNow = useCallback(async () => {
    setIsPolling(true);
    try {
      const res = await pollAllConnectors();
      setData(res.dashboard);
      showToast(`Polled ${res.probed_count} endpoint(s) & connected sources (${res.unhealthy_count} SLA alert)`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live connector poll failed");
    } finally {
      setIsPolling(false);
    }
  }, [showToast]);

  // Periodically poll real endpoints/repos every 30s when endpoints exist & stream is active
  const hasEndpoints = (data?.monitored_endpoints?.length ?? 0) > 0;
  useEffect(() => {
    if (!streamActive || !hasEndpoints || data?.data_mode !== "LIVE_REAL_SOURCES") return;
    const timer = setInterval(() => {
      pollAllConnectors().then((res) => setData(res.dashboard)).catch(() => {});
    }, 30000);
    return () => clearInterval(timer);
  }, [streamActive, hasEndpoints, data?.data_mode]);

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
        pollNow,
        isPolling,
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
        authRequired,
        authenticated,
        authError,
        unlockWorkspace,
        lockSignOut,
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
