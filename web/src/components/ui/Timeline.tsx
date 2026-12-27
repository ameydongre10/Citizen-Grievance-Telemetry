import { CheckCircle2, CircleDot, Clock, RotateCcw, XCircle } from "lucide-react";
import type { TimelineEventItem } from "@/lib/types";

export function formatIstTimestamp(isoString: string): string {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return isoString;
  }
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
    hour12: true,
  }).format(date);
}

function eventIcon(toStatus: string) {
  switch (toStatus) {
    case "VERIFIED_CLOSED":
      return <CheckCircle2 className="h-4 w-4 text-status-green" aria-hidden="true" />;
    case "REOPENED":
      return <RotateCcw className="h-4 w-4 text-status-red" aria-hidden="true" />;
    case "REJECTED":
      return <XCircle className="h-4 w-4 text-status-red" aria-hidden="true" />;
    case "RESOLVED_PENDING_VERIFICATION":
    case "UNVERIFIED_CLOSED":
      return <Clock className="h-4 w-4 text-status-amber" aria-hidden="true" />;
    default:
      return <CircleDot className="h-4 w-4 text-status-info" aria-hidden="true" />;
  }
}

export function Timeline({ events }: { events: TimelineEventItem[] }) {
  if (events.length === 0) {
    return (
      <p className="text-sm text-muted">No status events recorded yet.</p>
    );
  }

  return (
    <ol className="space-y-4">
      {events.map((ev, index) => (
        <li key={ev.id} className="relative flex gap-3">
          {index < events.length - 1 && (
            <span
              className="absolute left-[11px] top-7 bottom-[-16px] w-px bg-border"
              aria-hidden="true"
            />
          )}
          <div className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-surface">
            {eventIcon(ev.to_status)}
          </div>
          <div className="min-w-0 flex-1 pb-1">
            <p className="text-sm font-semibold text-text">
              {ev.from_status ? `${ev.from_status} → ${ev.to_status}` : ev.to_status}
            </p>
            {ev.reason && (
              <p className="mt-0.5 text-sm text-muted text-pretty">{ev.reason}</p>
            )}
            <p className="mt-1 text-sm text-muted tabular-nums">
              {formatIstTimestamp(ev.created_at)} IST
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
