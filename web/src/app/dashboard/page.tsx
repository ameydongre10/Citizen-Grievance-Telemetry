"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Award,
  Clock,
  Flame,
  FolderOpen,
  GitMerge,
  Landmark,
  LogOut,
  Map as MapIcon,
  Menu,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  Button,
  Card,
  ErrorState,
  Input,
  Select,
  Skeleton,
  Toast,
  formatIstTimestamp,
} from "@/components/ui";
import type { MapBounds } from "@/components/dashboard/DashboardGisMap";
import { DeduplicationView } from "@/components/dashboard/DeduplicationView";
import { EscalationQueueView } from "@/components/dashboard/EscalationQueueView";
import {
  IncidentActionModals,
  type IncidentActionTarget,
} from "@/components/dashboard/IncidentActionModals";
import { IncidentSidePanel } from "@/components/dashboard/IncidentSidePanel";
import { WardLeaderboardView } from "@/components/dashboard/WardLeaderboardView";
import {
  ApiClientError,
  advanceDemoClock,
  assignIncident,
  fetchDashboardMap,
  fetchDashboardSummary,
  fetchEscalations,
  fetchIncidents,
  fetchWardLeaderboard,
  fetchWardsGeoJson,
  officerLogin,
  resetDemoData,
  type DashboardFilterParams,
} from "@/lib/api";
import type {
  DashboardMapResponse,
  DashboardSummaryResponse,
  IncidentListItem,
  WardGeoJsonCollection,
  WardLeaderboardEntry,
} from "@/lib/types";

const DashboardGisMap = dynamic(
  () =>
    import("@/components/dashboard/DashboardGisMap").then(
      (mod) => mod.DashboardGisMap
    ),
  {
    ssr: false,
    loading: () => (
      <Skeleton className="h-[440px] w-full rounded-control md:h-[520px]" />
    ),
  }
);

const STAFF_TOKEN_STORAGE = "kanpur_staff_token_v1";
const STAFF_META_STORAGE = "kanpur_staff_meta_v1";
const DEMO_CONTROLS_ENABLED = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

type DashboardTab = "map" | "dedup" | "escalations" | "leaderboard";

interface StaffMeta {
  email: string;
  role: string;
  ward_id: string | null;
  department: string | null;
}

interface FilterState {
  ward_id: string;
  category: string;
  status: string;
  date_from: string;
  date_to: string;
}

const DEFAULT_FILTERS: FilterState = {
  ward_id: "",
  category: "",
  status: "",
  date_from: "",
  date_to: "",
};

function toApiFilters(filters: FilterState): DashboardFilterParams {
  return {
    ward_id: filters.ward_id || undefined,
    category: filters.category || undefined,
    status: filters.status || undefined,
    date_from: filters.date_from
      ? `${filters.date_from}T00:00:00Z`
      : undefined,
    date_to: filters.date_to ? `${filters.date_to}T23:59:59Z` : undefined,
  };
}

export default function DashboardPage() {
  const [token, setToken] = useState<string | null>(null);
  const [staffMeta, setStaffMeta] = useState<StaffMeta | null>(null);
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState(false);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<DashboardTab>("map");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  // Filter state stays intact across 401 session expiry -> re-login.
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const [bounds, setBounds] = useState<MapBounds | null>(null);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(
    null
  );
  const [dedupPage, setDedupPage] = useState(1);
  const [refreshSignal, setRefreshSignal] = useState(0);

  // Data states
  const [summary, setSummary] = useState<DashboardSummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const [wardsGeoJson, setWardsGeoJson] =
    useState<WardGeoJsonCollection | null>(null);

  const [mapData, setMapData] = useState<DashboardMapResponse | null>(null);
  const [mapLoading, setMapLoading] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);

  const [dedupList, setDedupList] = useState<{
    items: IncidentListItem[];
    total: number;
    page_size: number;
  }>({ items: [], total: 0, page_size: 20 });
  const [dedupLoading, setDedupLoading] = useState(false);
  const [dedupError, setDedupError] = useState<string | null>(null);

  const [escalations, setEscalations] = useState<IncidentListItem[]>([]);
  const [escalationsLoading, setEscalationsLoading] = useState(false);
  const [escalationsError, setEscalationsError] = useState<string | null>(null);

  const [leaderboard, setLeaderboard] = useState<WardLeaderboardEntry[]>([]);
  const [leaderboardLoading, setLeaderboardLoading] = useState(false);
  const [leaderboardError, setLeaderboardError] = useState<string | null>(null);

  // Shared mutation & feedback states
  const [assigningId, setAssigningId] = useState<string | null>(null);
  const [resolveTarget, setResolveTarget] =
    useState<IncidentActionTarget | null>(null);
  const [rejectTarget, setRejectTarget] = useState<IncidentActionTarget | null>(
    null
  );
  const [toast, setToast] = useState<{
    tone: "success" | "error" | "info";
    title: string;
    message?: string;
  } | null>(null);
  const [lastUpdatedIso, setLastUpdatedIso] = useState<string | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);

  const handleUnauthorized = useCallback(() => {
    setToken(null);
    setSessionExpiredNotice(true);
    try {
      window.sessionStorage.removeItem(STAFF_TOKEN_STORAGE);
    } catch {
      // Ignore storage errors
    }
  }, []);

  // Rehydrate session token after mount (SSR-safe under cacheComponents).
  useEffect(() => {
    let savedTok: string | null = null;
    let savedMetaRaw: string | null = null;
    try {
      savedTok = window.sessionStorage.getItem(STAFF_TOKEN_STORAGE);
      savedMetaRaw = window.sessionStorage.getItem(STAFF_META_STORAGE);
    } catch {
      savedTok = null;
    }
    if (!savedTok) return;
    queueMicrotask(() => {
      setToken(savedTok);
      if (savedMetaRaw) {
        try {
          const parsed = JSON.parse(savedMetaRaw) as StaffMeta;
          setStaffMeta(parsed);
          if (parsed.role === "officer" && parsed.ward_id) {
            setFilters((prev) => ({
              ...prev,
              ward_id: parsed.ward_id ?? "",
            }));
          }
        } catch {
          // Ignore corrupted meta
        }
      }
    });
  }, []);

  const apiFilters = useMemo(() => toApiFilters(filters), [filters]);

  const loadSummaryAndWards = useCallback(async () => {
    if (!token) return;
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const [sumRes, geoRes] = await Promise.all([
        fetchDashboardSummary(token, apiFilters),
        fetchWardsGeoJson(token),
      ]);
      setSummary(sumRes);
      setWardsGeoJson(geoRes);
      setLastUpdatedIso(sumRes.generated_at_utc);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setSummaryError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load KPI summary."
      );
    } finally {
      setSummaryLoading(false);
    }
  }, [token, apiFilters, handleUnauthorized]);

  const loadMapPins = useCallback(async () => {
    if (!token || activeTab !== "map") return;
    setMapLoading(true);
    setMapError(null);
    try {
      const res = await fetchDashboardMap(token, {
        ...apiFilters,
        ...(bounds ?? {}),
        limit: 500,
      });
      setMapData(res);
      setLastUpdatedIso(res.generated_at_utc);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setMapError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load incidents for map bounds."
      );
    } finally {
      setMapLoading(false);
    }
  }, [token, activeTab, apiFilters, bounds, handleUnauthorized]);

  const loadDedupIncidents = useCallback(async () => {
    if (!token || activeTab !== "dedup") return;
    setDedupLoading(true);
    setDedupError(null);
    try {
      const res = await fetchIncidents(token, {
        ...apiFilters,
        page: dedupPage,
        page_size: 20,
      });
      setDedupList({
        items: res.items,
        total: res.total,
        page_size: res.page_size,
      });
      setLastUpdatedIso(new Date().toISOString());
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setDedupError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load incident list."
      );
    } finally {
      setDedupLoading(false);
    }
  }, [token, activeTab, apiFilters, dedupPage, handleUnauthorized]);

  const loadEscalationQueue = useCallback(async () => {
    if (!token || activeTab !== "escalations") return;
    setEscalationsLoading(true);
    setEscalationsError(null);
    try {
      const items = await fetchEscalations(token, apiFilters);
      setEscalations(items);
      setLastUpdatedIso(new Date().toISOString());
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setEscalationsError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load escalation queue."
      );
    } finally {
      setEscalationsLoading(false);
    }
  }, [token, activeTab, apiFilters, handleUnauthorized]);

  const loadLeaderboard = useCallback(async () => {
    if (!token || activeTab !== "leaderboard") return;
    setLeaderboardLoading(true);
    setLeaderboardError(null);
    try {
      const rows = await fetchWardLeaderboard();
      setLeaderboard(rows);
      setLastUpdatedIso(new Date().toISOString());
    } catch (err) {
      setLeaderboardError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load ward leaderboard."
      );
    } finally {
      setLeaderboardLoading(false);
    }
  }, [token, activeTab]);

  useEffect(() => {
    if (!token) return;
    queueMicrotask(() => {
      void loadSummaryAndWards();
    });
  }, [token, loadSummaryAndWards, refreshSignal]);

  useEffect(() => {
    if (!token) return;
    queueMicrotask(() => {
      if (activeTab === "map") void loadMapPins();
      if (activeTab === "dedup") void loadDedupIncidents();
      if (activeTab === "escalations") void loadEscalationQueue();
      if (activeTab === "leaderboard") void loadLeaderboard();
    });
  }, [
    token,
    activeTab,
    refreshSignal,
    loadMapPins,
    loadDedupIncidents,
    loadEscalationQueue,
    loadLeaderboard,
  ]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setLoginLoading(true);
    setLoginError(null);
    try {
      const res = await officerLogin(email.trim(), password);
      const meta: StaffMeta = {
        email: email.trim(),
        role: res.role,
        ward_id: res.ward_id,
        department: res.department,
      };
      setToken(res.access_token);
      setStaffMeta(meta);
      setSessionExpiredNotice(false);
      setPassword("");
      if (res.role === "officer" && res.ward_id) {
        setFilters((prev) => ({ ...prev, ward_id: res.ward_id ?? "" }));
      }
      try {
        window.sessionStorage.setItem(STAFF_TOKEN_STORAGE, res.access_token);
        window.sessionStorage.setItem(STAFF_META_STORAGE, JSON.stringify(meta));
      } catch {
        // Ignore storage restrictions
      }
    } catch (err) {
      setLoginError(
        err instanceof ApiClientError
          ? err.message
          : "Sign in failed. Check credentials."
      );
    } finally {
      setLoginLoading(false);
    }
  };

  const handleLogout = () => {
    setToken(null);
    setStaffMeta(null);
    setSessionExpiredNotice(false);
    try {
      window.sessionStorage.removeItem(STAFF_TOKEN_STORAGE);
      window.sessionStorage.removeItem(STAFF_META_STORAGE);
    } catch {
      // Ignore
    }
  };

  const handleManualRefresh = () => {
    setRefreshSignal((s) => s + 1);
  };

  const handleDemoAdvanceClock = async (hours: number) => {
    if (!token) return;
    setDemoBusy(true);
    try {
      const res = await advanceDemoClock(hours, token);
      setToast({
        tone: "info",
        title: `Demo clock moved +${res.shifted_hours}h`,
        message: `Escalated ${res.escalated_count}, auto-closed ${res.auto_closed_count}.`,
      });
      setRefreshSignal((s) => s + 1);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setToast({
        tone: "error",
        title: "Demo clock failed",
        message:
          err instanceof ApiClientError ? err.message : "Could not advance clock.",
      });
    } finally {
      setDemoBusy(false);
    }
  };

  const handleDemoReset = async () => {
    if (!token) return;
    setDemoBusy(true);
    try {
      await resetDemoData(token);
      setSelectedIncidentId(null);
      setToast({
        tone: "success",
        title: "Demo SAMPLE data reset",
        message: "Transactional complaints cleared and SAMPLE fixtures restored.",
      });
      setRefreshSignal((s) => s + 1);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setToast({
        tone: "error",
        title: "Demo reset failed",
        message:
          err instanceof ApiClientError ? err.message : "Could not reset demo data.",
      });
    } finally {
      setDemoBusy(false);
    }
  };

  const handleAssignFromQueue = async (
    incidentId: string,
    version: number
  ) => {
    if (!token) return;
    setAssigningId(incidentId);
    try {
      await assignIncident(incidentId, version, token);
      setToast({
        tone: "success",
        title: "Incident assigned",
        message: "Incident assigned to your officer account.",
      });
      setRefreshSignal((s) => s + 1);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setToast({
        tone: "error",
        title: "Could not assign",
        message:
          err instanceof ApiClientError ? err.message : "Assignment failed.",
      });
    } finally {
      setAssigningId(null);
    }
  };

  const wardOptions = useMemo(() => {
    const features = wardsGeoJson?.features ?? [];
    const mapped = features.map((f) => ({
      value: f.properties.id,
      label: `${f.properties.name}${f.properties.is_sample ? " (SAMPLE)" : ""}`,
    }));
    if (staffMeta?.role === "officer") {
      return mapped;
    }
    return [{ value: "", label: "All Wards" }, ...mapped];
  }, [wardsGeoJson, staffMeta]);

  const activeFilterChips = Boolean(
    filters.category ||
      filters.status ||
      filters.date_from ||
      filters.date_to ||
      (staffMeta?.role !== "officer" && filters.ward_id)
  );

  // Unauthenticated view (also shown cleanly upon 401 session expiry while preserving filters)
  if (!token) {
    return (
      <div className="flex min-h-screen flex-col bg-background">
        <header className="bg-navy text-white">
          <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-4 sm:px-6">
            <div className="flex items-center gap-3">
              <Landmark className="h-6 w-6 text-white" aria-hidden="true" />
              <div>
                <h1 className="text-xl font-bold text-balance">
                  Kanpur Municipal GIS Dashboard
                </h1>
                <p className="text-xs text-white/80">
                  Command Centre &middot; Officer &amp; Admin Access
                </p>
              </div>
            </div>
            <Link
              href="/"
              className="inline-flex min-h-[44px] items-center rounded-control border border-white/25 px-3 text-sm font-medium text-white hover:bg-white/10"
            >
              Citizen Report
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-md flex-1 px-4 py-10">
          <Card className="space-y-4">
            <div className="flex items-center gap-2 text-navy">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
              <h2 className="text-xl font-semibold text-text">Staff Sign In</h2>
            </div>

            {sessionExpiredNotice && (
              <Toast
                tone="warning"
                title="Session expired"
                message="Sign in again to continue. Your active dashboard filters have been preserved."
              />
            )}

            <p className="text-sm text-muted">
              Officers see and manage only their assigned ward. Platform administrators have city-wide access across all wards.
            </p>

            {loginError && (
              <Toast tone="error" title="Sign in failed" message={loginError} />
            )}

            <form onSubmit={handleLogin} className="space-y-4">
              <Input
                id="dashboard-staff-email"
                label="Staff email"
                type="email"
                placeholder="officer1@kanpur-sample.local"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <Input
                id="dashboard-staff-password"
                label="Password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <Button type="submit" fullWidth loading={loginLoading}>
                Sign in to Command Centre
              </Button>
            </form>
          </Card>
        </main>
      </div>
    );
  }

  const navItems: Array<{
    key: DashboardTab;
    label: string;
    icon: typeof MapIcon;
  }> = [
    { key: "map", label: "GIS Map", icon: MapIcon },
    { key: "dedup", label: "Deduplication", icon: GitMerge },
    { key: "escalations", label: "Escalation Queue", icon: AlertTriangle },
    { key: "leaderboard", label: "Ward Leaderboard", icon: Award },
  ];

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-4 text-white">
      <div className="space-y-6">
        <div className="flex items-center justify-between gap-2 border-b border-white/15 pb-4">
          <div className="flex items-center gap-2.5">
            <Landmark className="h-6 w-6 shrink-0 text-white" aria-hidden="true" />
            <div>
              <p className="text-base font-bold leading-tight">Kanpur Civic</p>
              <p className="text-xs text-white/75">Command Centre</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation menu"
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-control text-white hover:bg-white/10 lg:hidden"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label="Dashboard views" className="space-y-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => {
                  setActiveTab(item.key);
                  setMobileNavOpen(false);
                }}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-[44px] w-full items-center gap-3 rounded-control px-3 py-2 text-left text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-white ${
                  active
                    ? "bg-primary text-white"
                    : "text-white/85 hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-white/15 pt-4 space-y-1.5">
          <p className="px-3 text-xs font-semibold uppercase tracking-wide text-white/60">
            Operations
          </p>
          <Link
            href="/gov-bridge"
            className="flex min-h-[44px] items-center gap-3 rounded-control px-3 py-2 text-sm font-medium text-white/85 hover:bg-white/10 hover:text-white"
          >
            <Landmark className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Gov Bridge</span>
          </Link>
        </div>
      </div>

      <div className="space-y-3 border-t border-white/15 pt-4">
        {staffMeta && (
          <div className="px-2 text-xs text-white/80">
            <p className="truncate font-semibold text-white">{staffMeta.email}</p>
            <p className="mt-0.5 capitalize">
              Role: {staffMeta.role}
              {staffMeta.department ? ` · ${staffMeta.department}` : ""}
            </p>
          </div>
        )}
        <button
          type="button"
          onClick={handleLogout}
          className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-control border border-white/25 bg-transparent px-3 py-2 text-sm font-medium text-white hover:bg-white/10"
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          <span>Sign Out</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-background text-text">
      {/* Desktop Navy Sidebar */}
      <aside className="hidden w-64 shrink-0 bg-navy lg:sticky lg:top-0 lg:block lg:h-screen">
        {sidebarContent}
      </aside>

      {/* Tablet / Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="presentation">
          <div
            className="fixed inset-0 bg-navy/60"
            onClick={() => setMobileNavOpen(false)}
          />
          <aside className="relative z-10 h-full w-64 bg-navy shadow-soft">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar & Filters */}
        <header className="border-b border-border bg-surface px-4 py-4 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileNavOpen(true)}
                aria-label="Open navigation menu"
                className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-control border border-border bg-surface text-text hover:bg-background lg:hidden"
              >
                <Menu className="h-5 w-5" aria-hidden="true" />
              </button>
              <div>
                <h1 className="text-2xl font-bold text-text text-balance">
                  Municipal GIS Command Centre
                </h1>
                <p className="text-xs text-muted tabular-nums">
                  {lastUpdatedIso
                    ? `Last updated: ${formatIstTimestamp(lastUpdatedIso)} IST`
                    : "Syncing live municipal state..."}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {DEMO_CONTROLS_ENABLED && (
                <div className="flex flex-wrap items-center gap-2 rounded-control border border-status-amber bg-background px-2.5 py-1">
                  <span className="text-xs font-semibold text-status-amber">
                    DEMO CLOCK
                  </span>
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={demoBusy}
                    onClick={() => void handleDemoAdvanceClock(25)}
                  >
                    +25h
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={demoBusy}
                    onClick={() => void handleDemoAdvanceClock(73)}
                  >
                    +73h
                  </Button>
                  {staffMeta?.role === "admin" && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="md"
                      disabled={demoBusy}
                      onClick={() => void handleDemoReset()}
                    >
                      Reset SAMPLE
                    </Button>
                  )}
                </div>
              )}
              {activeFilterChips && (
                <Button
                  type="button"
                  variant="ghost"
                  size="md"
                  onClick={() => {
                    setDedupPage(1);
                    setFilters((prev) => ({
                      ...DEFAULT_FILTERS,
                      ward_id:
                        staffMeta?.role === "officer" ? prev.ward_id : "",
                    }));
                  }}
                >
                  Clear Filters
                </Button>
              )}
              <Button
                type="button"
                variant="secondary"
                size="md"
                onClick={handleManualRefresh}
                leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              >
                Refresh
              </Button>
            </div>
          </div>

          {/* Filter controls row */}
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-5">
            <Select
              id="filter-ward"
              label="Ward"
              value={filters.ward_id}
              disabled={staffMeta?.role === "officer"}
              onChange={(e) => {
                setDedupPage(1);
                setFilters((prev) => ({ ...prev, ward_id: e.target.value }));
              }}
              options={
                wardOptions.length > 0
                  ? wardOptions
                  : [{ value: "", label: "Loading wards..." }]
              }
            />

            <Select
              id="filter-category"
              label="Category"
              value={filters.category}
              onChange={(e) => {
                setDedupPage(1);
                setFilters((prev) => ({ ...prev, category: e.target.value }));
              }}
              options={[
                { value: "", label: "All Categories" },
                { value: "garbage", label: "Garbage (12h SLA)" },
                { value: "water_sewage", label: "Water & Sewage (24h SLA)" },
                { value: "streetlight", label: "Streetlight (48h SLA)" },
                { value: "pothole", label: "Pothole (72h SLA)" },
                { value: "other", label: "Other (72h SLA)" },
              ]}
            />

            <Select
              id="filter-status"
              label="Status"
              value={filters.status}
              onChange={(e) => {
                setDedupPage(1);
                setFilters((prev) => ({ ...prev, status: e.target.value }));
              }}
              options={[
                { value: "", label: "All Statuses" },
                { value: "SUBMITTED", label: "Submitted" },
                { value: "ASSIGNED", label: "Assigned" },
                {
                  value: "RESOLVED_PENDING_VERIFICATION",
                  label: "Awaiting Verification",
                },
                { value: "REOPENED", label: "Reopened" },
                { value: "VERIFIED_CLOSED", label: "Verified Closed" },
                { value: "UNVERIFIED_CLOSED", label: "Unverified Closed" },
                { value: "REJECTED", label: "Rejected" },
              ]}
            />

            <Input
              id="filter-date-from"
              label="From Date"
              type="date"
              value={filters.date_from}
              onChange={(e) => {
                setDedupPage(1);
                setFilters((prev) => ({ ...prev, date_from: e.target.value }));
              }}
            />

            <Input
              id="filter-date-to"
              label="To Date"
              type="date"
              value={filters.date_to}
              onChange={(e) => {
                setDedupPage(1);
                setFilters((prev) => ({ ...prev, date_to: e.target.value }));
              }}
            />
          </div>
        </header>

        <main className="flex-1 space-y-6 p-4 sm:p-6">
          {toast && (
            <Toast
              tone={toast.tone}
              title={toast.title}
              message={toast.message}
              onDismiss={() => setToast(null)}
            />
          )}

          {/* 4 KPI Cards */}
          {summaryError ? (
            <ErrorState
              title="KPI summary unavailable"
              message={summaryError}
              onRetry={() => void loadSummaryAndWards()}
            />
          ) : (
            <section
              aria-label="Key Municipal Metrics"
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              <Card className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-medium text-muted">
                    Open Incidents
                  </p>
                  {summaryLoading || !summary ? (
                    <Skeleton className="mt-2 h-8 w-16" />
                  ) : (
                    <p className="mt-1 text-3xl font-bold tabular-nums text-text">
                      {summary.open_count}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-muted">
                    Submitted, Assigned, or Reopened
                  </p>
                </div>
                <span className="rounded-control bg-background p-2.5 text-status-info">
                  <FolderOpen className="h-5 w-5" aria-hidden="true" />
                </span>
              </Card>

              <Card className="flex items-start justify-between gap-3 border-l-4 border-l-status-amber">
                <div>
                  <p className="text-sm font-medium text-muted">
                    At Risk (75–99%)
                  </p>
                  {summaryLoading || !summary ? (
                    <Skeleton className="mt-2 h-8 w-16" />
                  ) : (
                    <p className="mt-1 text-3xl font-bold tabular-nums text-status-amber">
                      {summary.at_risk_count}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-muted">
                    Amber SLA threshold approaching
                  </p>
                </div>
                <span className="rounded-control bg-background p-2.5 text-status-amber">
                  <Clock className="h-5 w-5" aria-hidden="true" />
                </span>
              </Card>

              <Card className="flex items-start justify-between gap-3 border-l-4 border-l-status-red">
                <div>
                  <p className="text-sm font-medium text-muted">
                    SLA Breached (&gt;=100%)
                  </p>
                  {summaryLoading || !summary ? (
                    <Skeleton className="mt-2 h-8 w-16" />
                  ) : (
                    <p className="mt-1 text-3xl font-bold tabular-nums text-status-red">
                      {summary.breached_count}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-muted">
                    Red SLA &amp; auto-escalated
                  </p>
                </div>
                <span className="rounded-control bg-background p-2.5 text-status-red">
                  <Flame className="h-5 w-5" aria-hidden="true" />
                </span>
              </Card>

              <Card className="flex items-start justify-between gap-3 border-l-4 border-l-status-red">
                <div>
                  <p className="text-sm font-medium text-muted">
                    Fake Closures
                  </p>
                  {summaryLoading || !summary ? (
                    <Skeleton className="mt-2 h-8 w-16" />
                  ) : (
                    <p className="mt-1 text-3xl font-bold tabular-nums text-text">
                      {summary.fake_closures_count}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-muted">
                    Citizen reopens after closure
                  </p>
                </div>
                <span className="rounded-control bg-background p-2.5 text-status-red">
                  <RotateCcw className="h-5 w-5" aria-hidden="true" />
                </span>
              </Card>
            </section>
          )}

          {/* Active Dashboard View */}
          {activeTab === "map" && (
            <section
              aria-label="Municipal GIS Map"
              className="grid grid-cols-1 gap-4 xl:grid-cols-12"
            >
              <div
                className={
                  selectedIncidentId ? "xl:col-span-7" : "xl:col-span-12"
                }
              >
                <Card className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-xl font-semibold text-text text-balance">
                        Ward Spatial View
                      </h2>
                      <p className="text-sm text-muted">
                        Click any cluster to zoom in or select an incident pin to open officer actions.
                      </p>
                    </div>
                  </div>

                  {mapError ? (
                    <ErrorState
                      title="Map bounds failed to load"
                      message={mapError}
                      onRetry={() => void loadMapPins()}
                    />
                  ) : (
                    <DashboardGisMap
                      wardsGeoJson={wardsGeoJson}
                      pins={mapData?.pins ?? []}
                      totalInBounds={mapData?.total_in_bounds ?? 0}
                      truncated={mapData?.truncated ?? false}
                      selectedIncidentId={selectedIncidentId}
                      selectedWardId={filters.ward_id}
                      loading={mapLoading}
                      onBoundsChange={(next) => setBounds(next)}
                      onSelectIncident={(id) => setSelectedIncidentId(id)}
                    />
                  )}
                </Card>
              </div>

              {selectedIncidentId && (
                <div className="xl:col-span-5">
                  <IncidentSidePanel
                    incidentId={selectedIncidentId}
                    token={token}
                    refreshSignal={refreshSignal}
                    onClose={() => setSelectedIncidentId(null)}
                    onOpenResolve={(target) => setResolveTarget(target)}
                    onOpenReject={(target) => setRejectTarget(target)}
                    onAssigned={(msg) => {
                      setToast({
                        tone: "success",
                        title: "Assigned",
                        message: msg,
                      });
                      setRefreshSignal((s) => s + 1);
                    }}
                    onUnauthorized={handleUnauthorized}
                  />
                </div>
              )}
            </section>
          )}

          {activeTab === "dedup" && (
            <DeduplicationView
              token={token}
              incidents={dedupList.items}
              total={dedupList.total}
              page={dedupPage}
              pageSize={dedupList.page_size}
              loadingList={dedupLoading}
              listError={dedupError}
              selectedIncidentId={selectedIncidentId}
              refreshSignal={refreshSignal}
              onSelectIncident={(id) => setSelectedIncidentId(id)}
              onPageChange={(nextPage) => setDedupPage(nextPage)}
              onRetryList={() => void loadDedupIncidents()}
              onMutated={(msg, focusId) => {
                setToast({
                  tone: "success",
                  title: "Cluster Updated",
                  message: msg,
                });
                if (focusId) setSelectedIncidentId(focusId);
                setRefreshSignal((s) => s + 1);
              }}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeTab === "escalations" && (
            <EscalationQueueView
              items={escalations}
              loading={escalationsLoading}
              error={escalationsError}
              assigningId={assigningId}
              onRetry={() => void loadEscalationQueue()}
              onAssignSelf={(id, version) =>
                void handleAssignFromQueue(id, version)
              }
              onOpenResolve={(target) => setResolveTarget(target)}
              onOpenReject={(target) => setRejectTarget(target)}
              onInspectIncident={(id) => {
                setSelectedIncidentId(id);
                setActiveTab("map");
              }}
            />
          )}

          {activeTab === "leaderboard" && (
            <WardLeaderboardView
              entries={leaderboard}
              loading={leaderboardLoading}
              error={leaderboardError}
              onRetry={() => void loadLeaderboard()}
            />
          )}
        </main>
      </div>

      <IncidentActionModals
        token={token}
        resolveTarget={resolveTarget}
        rejectTarget={rejectTarget}
        onClose={() => {
          setResolveTarget(null);
          setRejectTarget(null);
        }}
        onSuccess={(msg) => {
          setToast({
            tone: "success",
            title: "Incident Updated",
            message: msg,
          });
          setRefreshSignal((s) => s + 1);
        }}
        onUnauthorized={handleUnauthorized}
      />
    </div>
  );
}
