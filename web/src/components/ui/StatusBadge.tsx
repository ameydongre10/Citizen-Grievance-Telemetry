import type { ReactNode } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileCheck2,
  Info,
  RotateCcw,
  ShieldAlert,
  UserCheck,
  XCircle,
} from "lucide-react";
import type { FilingStatus, Urgency, WorkflowStatus } from "@/lib/types";

export type StatusTone = "green" | "amber" | "red" | "info" | "neutral";

export interface StatusBadgeProps {
  tone: StatusTone;
  label: string;
  icon?: ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<StatusTone, string> = {
  green: "border-status-green text-status-green bg-surface",
  amber: "border-status-amber text-status-amber bg-surface",
  red: "border-status-red text-status-red bg-surface",
  info: "border-status-info text-status-info bg-surface",
  neutral: "border-border text-muted bg-background",
};

const DEFAULT_ICONS: Record<StatusTone, ReactNode> = {
  green: <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />,
  amber: <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />,
  red: <XCircle className="h-4 w-4 shrink-0" aria-hidden="true" />,
  info: <Info className="h-4 w-4 shrink-0" aria-hidden="true" />,
  neutral: <Clock className="h-4 w-4 shrink-0" aria-hidden="true" />,
};

export function StatusBadge({
  tone,
  label,
  icon,
  className = "",
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-control border px-2.5 py-1 text-sm font-medium ${TONE_CLASSES[tone]} ${className}`}
    >
      {icon ?? DEFAULT_ICONS[tone]}
      <span>{label}</span>
    </span>
  );
}

const WORKFLOW_BADGE_MAP: Record<
  WorkflowStatus,
  { tone: StatusTone; label: string; icon: ReactNode }
> = {
  SUBMITTED: {
    tone: "info",
    label: "Submitted",
    icon: <Info className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  ASSIGNED: {
    tone: "info",
    label: "Assigned",
    icon: <UserCheck className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  RESOLVED_PENDING_VERIFICATION: {
    tone: "amber",
    label: "Awaiting Verification",
    icon: <Clock className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  VERIFIED_CLOSED: {
    tone: "green",
    label: "Verified Closed",
    icon: <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  UNVERIFIED_CLOSED: {
    tone: "amber",
    label: "Unverified Closed",
    icon: <FileCheck2 className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  REOPENED: {
    tone: "red",
    label: "Reopened",
    icon: <RotateCcw className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
  REJECTED: {
    tone: "red",
    label: "Rejected",
    icon: <XCircle className="h-4 w-4 shrink-0" aria-hidden="true" />,
  },
};

export function WorkflowStatusBadge({
  status,
  labelOverride,
}: {
  status: WorkflowStatus;
  labelOverride?: string;
}) {
  const cfg = WORKFLOW_BADGE_MAP[status];
  return (
    <StatusBadge
      tone={cfg.tone}
      label={labelOverride ?? cfg.label}
      icon={cfg.icon}
    />
  );
}

const URGENCY_BADGE_MAP: Record<
  Urgency,
  { tone: StatusTone; label: string }
> = {
  Low: { tone: "neutral", label: "Low Urgency" },
  Medium: { tone: "info", label: "Medium Urgency" },
  High: { tone: "amber", label: "High Urgency" },
  Critical: { tone: "red", label: "Critical Urgency" },
};

export function UrgencyBadge({
  urgency,
  labelOverride,
}: {
  urgency: Urgency;
  labelOverride?: string;
}) {
  const cfg = URGENCY_BADGE_MAP[urgency];
  return (
    <StatusBadge
      tone={cfg.tone}
      label={labelOverride ?? cfg.label}
      icon={
        urgency === "Critical" ? (
          <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
        ) : undefined
      }
    />
  );
}

const FILING_BADGE_MAP: Record<
  FilingStatus,
  { tone: StatusTone; label: string }
> = {
  NOT_STARTED: { tone: "neutral", label: "Bridge: Not Started" },
  QUEUED: { tone: "info", label: "Bridge: Queued" },
  FILED: { tone: "green", label: "Bridge: Filed" },
  FAILED: { tone: "red", label: "Bridge: Failed" },
  NEEDS_HUMAN: { tone: "amber", label: "Bridge: Needs Human" },
};

export function FilingStatusBadge({
  status,
  labelOverride,
}: {
  status: FilingStatus;
  labelOverride?: string;
}) {
  const cfg = FILING_BADGE_MAP[status];
  return <StatusBadge tone={cfg.tone} label={labelOverride ?? cfg.label} />;
}
