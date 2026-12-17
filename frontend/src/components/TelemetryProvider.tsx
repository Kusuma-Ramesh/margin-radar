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
  AuthRegisterRequest,
  DashboardResponse,
  DataMode,
  Incident,
  IncidentStatus,
  ScenarioType,
  UserSummary,
  fetchAuthStatus,
  fetchDemoPreview,
  fetchOverview,
  loginAdmin,
  loginUser,
  pollAllConnectors,
  registerUser,
  resetEnvironment,
  setStoredAdminToken,
  setStoredIngestKey,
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
  currentUser: UserSummary | null;
  isPreviewMode: boolean;
  authError: string | null;
  clearAuthError: () => void;
  unlockWorkspace: (passcode: string) => Promise<void>;
  loginAccount: (email: string, password: string) => Promise<void>;
  registerAccount: (payload: AuthRegisterRequest) => Promise<void>;
  enterPreviewDemo: () => Promise<void>;
  exitPreviewDemo: () => void;
  lockSignOut: () => void;
}

const TelemetryContext = createContext<TelemetryContextValue | null>(null);

function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (!(err instanceof Error)) return fallback;
  const raw = err.message.replace(/^API \d+:\s*/, "");
  try {
    const parsed = JSON.parse(raw) as { detail?: string };
    if (parsed?.detail) return parsed.detail;
  } catch {
    // non-JSON error body
  }
  return raw || fallback;
}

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
  const [currentUser, setCurrentUser] = useState<UserSummary | null>(null);
  const [isPreviewMode, setIsPreviewMode] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const clearAuthError = useCallback(() => setAuthError(null), []);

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
      setCurrentUser(auth.user ?? null);
      if (auth.auth_required && !auth.authenticated) {
        setLoading(false);
        return;
      }
      setIsPreviewMode(false);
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
        setCurrentUser(null);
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
        setIsPreviewMode(false);
        setAuthenticated(true);
        setAuthRequired(true);
        setCurrentUser(res.user ?? null);
        setLoading(true);
        await refresh();
        showToast("Workspace unlocked");
      } catch (err) {
        setAuthError(
          extractApiErrorMessage(err, "Invalid workspace admin passcode")
        );
      }
    },
    [refresh, showToast]
  );

  const loginAccount = useCallback(
    async (email: string, password: string) => {
      setAuthError(null);
      try {
        const res = await loginUser(email, password);
        setStoredAdminToken(res.token);
        setIsPreviewMode(false);
        setAuthenticated(true);
        setAuthRequired(true);
        setCurrentUser(res.user ?? null);
        setLoading(true);
        await refresh();
        showToast(`Signed in to ${res.org_name ?? "workspace"}`);
      } catch (err) {
        setAuthError(extractApiErrorMessage(err, "Invalid email or password."));
      }
    },
    [refresh, showToast]
  );

  const registerAccount = useCallback(
    async (payload: AuthRegisterRequest) => {
      setAuthError(null);
      try {
        const res = await registerUser(payload);
        setStoredAdminToken(res.token);
        if (res.plaintext_api_key) {
          setStoredIngestKey(res.plaintext_api_key);
        }
        setIsPreviewMode(false);
        setAuthenticated(true);
        setAuthRequired(true);
        setCurrentUser(res.user ?? null);
        setLoading(true);
        await refresh();
        showToast(
          `Workspace '${res.org_name ?? payload.org_name}' created with isolated API key`
        );
      } catch (err) {
        setAuthError(extractApiErrorMessage(err, "Registration failed."));
      }
    },
    [refresh, showToast]
  );

  const enterPreviewDemo = useCallback(async () => {
    setAuthError(null);
    setLoading(true);
    try {
      const previewData = await fetchDemoPreview();
      setIsPreviewMode(true);
      setData(previewData);
      showToast("Viewing isolated read-only Demo Sandbox");
    } catch (err) {
      setAuthError(extractApiErrorMessage(err, "Unable to load demo preview."));
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  const exitPreviewDemo = useCallback(() => {
    setIsPreviewMode(false);
    setData(null);
    setSelectedIncidentId(null);
  }, []);

  const lockSignOut = useCallback(() => {
    setStoredAdminToken("");
    setStoredIngestKey("");
    setCurrentUser(null);
    setIsPreviewMode(false);
    setAuthenticated(false);
    setData(null);
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Continuous 3s polling when backend stream engine is active and workspace is unlocked
  const streamActive =
    (data?.stream_status?.active ?? false) && authenticated && !isPreviewMode;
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
