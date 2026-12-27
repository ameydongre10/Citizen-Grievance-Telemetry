"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  XCircle,
} from "lucide-react";

interface HealthPayload {
  status: string;
  database: string;
  postgis: string | null;
  detail: string | null;
  timestamp_utc: string;
}

type FetchState =
  | { kind: "loading" }
  | { kind: "ok"; httpStatus: number; payload: HealthPayload }
  | { kind: "degraded"; httpStatus: number; payload: HealthPayload }
  | { kind: "error"; message: string };

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function formatIst(isoTimestamp: string): string {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) {
    return isoTimestamp;
  }
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "medium",
    hour12: false,
  }).format(date);
}

async function fetchHealthState(): Promise<FetchState> {
  try {
    const res = await fetch(`${API_BASE_URL}/health`, {
      cache: "no-store",
    });
    const payload = (await res.json()) as HealthPayload;
    if (res.ok && payload.status === "ok") {
      return { kind: "ok", httpStatus: res.status, payload };
    }
    return { kind: "degraded", httpStatus: res.status, payload };
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Unable to reach API service";
    return { kind: "error", message };
  }
}

export function HealthStatusCard() {
  const [state, setState] = useState<FetchState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    void fetchHealthState().then((nextState) => {
      if (active) {
        setState(nextState);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  async function handleRefresh() {
    setState({ kind: "loading" });
    const nextState = await fetchHealthState();
    setState(nextState);
  }

  return (
    <section
      aria-labelledby="health-heading"
      className="bg-surface border border-border rounded-card shadow-soft p-6"
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2
            id="health-heading"
            className="text-xl font-semibold text-text text-balance"
          >
            System Health Check
          </h2>
          <p className="mt-1 text-sm text-muted text-pretty">
            Live status from <code className="font-mono">GET /health</code>{" "}
            verifying FastAPI and PostgreSQL + PostGIS connectivity.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleRefresh()}
          disabled={state.kind === "loading"}
          className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-control bg-primary px-4 py-2 text-sm font-medium text-surface transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-60"
        >
          <RefreshCw
            className={`h-4 w-4 ${state.kind === "loading" ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Re-check Health</span>
        </button>
      </div>

      <div className="mt-6 border-t border-border pt-6">
        {state.kind === "loading" && (
          <div className="flex items-center gap-3 text-status-info">
            <RefreshCw className="h-5 w-5 animate-spin" aria-hidden="true" />
            <span className="text-base font-medium">
              Checking backend and database connectivity...
            </span>
          </div>
        )}

        {state.kind === "ok" && (
          <div className="space-y-4">
            <div className="inline-flex min-h-[44px] items-center gap-2 rounded-control border border-status-green bg-background px-4 py-2 text-status-green">
              <CheckCircle2 className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span className="text-base font-semibold">
                Healthy (HTTP{" "}
                <span className="tabular-nums">{state.httpStatus}</span>)
              </span>
            </div>

            <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="rounded-control border border-border bg-background p-4">
                <dt className="flex items-center gap-2 text-sm font-medium text-muted">
                  <Server className="h-4 w-4" aria-hidden="true" />
                  <span>API Status</span>
                </dt>
                <dd className="mt-1 text-base font-semibold uppercase text-text">
                  {state.payload.status}
                </dd>
              </div>

              <div className="rounded-control border border-border bg-background p-4">
                <dt className="flex items-center gap-2 text-sm font-medium text-muted">
                  <Database className="h-4 w-4" aria-hidden="true" />
                  <span>PostgreSQL + PostGIS</span>
                </dt>
                <dd className="mt-1 text-base font-semibold text-text tabular-nums">
                  {state.payload.database.toUpperCase()}
                  {state.payload.postgis
                    ? ` (PostGIS ${state.payload.postgis})`
                    : ""}
                </dd>
              </div>
            </dl>

            <p className="text-sm text-muted tabular-nums">
              Checked at {formatIst(state.payload.timestamp_utc)} IST (
              {state.payload.timestamp_utc})
            </p>
          </div>
        )}

        {state.kind === "degraded" && (
          <div className="space-y-4">
            <div className="inline-flex min-h-[44px] items-center gap-2 rounded-control border border-status-amber bg-background px-4 py-2 text-status-amber">
              <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span className="text-base font-semibold">
                Degraded (HTTP{" "}
                <span className="tabular-nums">{state.httpStatus}</span>)
              </span>
            </div>

            <div className="rounded-control border border-border bg-background p-4 text-sm text-text">
              <p className="font-medium">
                Database status:{" "}
                <span className="uppercase">{state.payload.database}</span>
              </p>
              {state.payload.detail && (
                <p className="mt-1 text-muted">
                  Detail: {state.payload.detail}
                </p>
              )}
            </div>

            <p className="text-sm text-muted tabular-nums">
              Checked at {formatIst(state.payload.timestamp_utc)} IST
            </p>
          </div>
        )}

        {state.kind === "error" && (
          <div className="space-y-3">
            <div className="inline-flex min-h-[44px] items-center gap-2 rounded-control border border-status-red bg-background px-4 py-2 text-status-red">
              <XCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span className="text-base font-semibold">API Unreachable</span>
            </div>
            <p className="text-sm text-muted text-pretty">
              Could not reach{" "}
              <code className="font-mono">{API_BASE_URL}/health</code>:{" "}
              {state.message}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
