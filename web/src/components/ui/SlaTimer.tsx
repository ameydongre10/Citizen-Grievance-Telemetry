import { AlertTriangle, CheckCircle2, Clock, PauseCircle } from "lucide-react";
import type { SlaBand } from "@/lib/types";

export interface SlaTimerProps {
  percent: number;
  band: SlaBand;
  elapsedSeconds: number;
  allowedSeconds: number;
  isClockStopped?: boolean;
  autoEscalated?: boolean;
}

function formatDuration(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  return `${hours}h ${String(minutes).padStart(2, "0")}m`;
}

function formatOverdueHours(overdueSeconds: number): string {
  const hours = overdueSeconds / 3600;
  if (hours >= 10) {
    return `${Math.round(hours)} h`;
  }
  return `${hours.toFixed(1)} h`;
}

const BAND_CONFIG: Record<
  SlaBand,
  { border: string; text: string; bar: string; label: string }
> = {
  GREEN: {
    border: "border-status-green",
    text: "text-status-green",
    bar: "bg-status-green",
    label: "On Track",
  },
  AMBER: {
    border: "border-status-amber",
    text: "text-status-amber",
    bar: "bg-status-amber",
    label: "Due Soon",
  },
  RED: {
    border: "border-status-red",
    text: "text-status-red",
    bar: "bg-status-red",
    label: "SLA Breached",
  },
};

export function SlaTimer({
  percent,
  band,
  elapsedSeconds,
  allowedSeconds,
  isClockStopped = false,
  autoEscalated = false,
}: SlaTimerProps) {
  const cfg = BAND_CONFIG[band];
  const clampedWidth = Math.min(100, Math.max(0, percent));
  const diffSeconds = allowedSeconds - elapsedSeconds;
  const isOverdue = diffSeconds < 0;

  const countdownText = isOverdue
    ? `Overdue by ${formatOverdueHours(Math.abs(diffSeconds))}`
    : isClockStopped
      ? `Stopped with ${formatDuration(diffSeconds)} left`
      : `Time left: ${formatDuration(diffSeconds)}`;

  return (
    <div className={`rounded-control border bg-surface p-3 ${cfg.border}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          className={`inline-flex items-center gap-1.5 text-sm font-semibold ${cfg.text}`}
        >
          {isClockStopped ? (
            <PauseCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : band === "RED" ? (
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : band === "GREEN" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <Clock className="h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          <span>
            {autoEscalated
              ? "SLA Breached · Escalated"
              : isClockStopped
                ? `${cfg.label} · Clock Stopped`
                : cfg.label}
          </span>
        </div>

        <span className={`text-sm font-semibold tabular-nums ${cfg.text}`}>
          {percent.toFixed(1)}%
        </span>
      </div>

      <div
        className="mt-2 h-2 w-full overflow-hidden rounded-control bg-border"
        role="progressbar"
        aria-valuenow={Math.round(clampedWidth)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="SLA elapsed percentage"
      >
        <div
          className={`h-full transition-all ${cfg.bar}`}
          style={{ width: `${clampedWidth}%` }}
        />
      </div>

      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-sm tabular-nums">
        <span className={`font-semibold ${isOverdue ? "text-status-red" : "text-text"}`}>
          {countdownText}
        </span>
        <span className="text-muted">
          {formatDuration(elapsedSeconds)} / {formatDuration(allowedSeconds)}
        </span>
      </div>
    </div>
  );
}
