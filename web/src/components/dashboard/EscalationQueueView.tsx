"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Flame,
  PanelRightOpen,
  UserCheck,
  XCircle,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  SlaTimer,
  StatusBadge,
  UrgencyBadge,
  WorkflowStatusBadge,
  formatIstTimestamp,
} from "@/components/ui";
import type { IncidentListItem } from "@/lib/types";
import type { IncidentActionTarget } from "./IncidentActionModals";
import { formatCategoryLabel, shortUuid } from "./dashboardHelpers";

export interface EscalationQueueViewProps {
  items: IncidentListItem[];
  loading: boolean;
  error: string | null;
  assigningId: string | null;
  onRetry: () => void;
  onAssignSelf: (incidentId: string, version: number) => void;
  onOpenResolve: (target: IncidentActionTarget) => void;
  onOpenReject: (target: IncidentActionTarget) => void;
  onInspectIncident: (incidentId: string) => void;
}

export function EscalationQueueView({
  items,
  loading,
  error,
  assigningId,
  onRetry,
  onAssignSelf,
  onOpenResolve,
  onOpenReject,
  onInspectIncident,
}: EscalationQueueViewProps) {
  if (loading) {
    return (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorState
        title="Could not load escalation queue"
        message={error}
        onRetry={onRetry}
      />
    );
  }

  if (items.length === 0) {
    return (
      <EmptyState
        title="No at-risk or breached incidents"
        description="No Amber (75–99% SLA) or Red (>=100% SLA) open incidents match the current filters."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-semibold text-text text-balance">
            Escalation Queue ({items.length})
          </h2>
          <p className="text-sm text-muted">
            Sorted worst SLA percentage first across open Amber (75–99%) and Red (&gt;=100%) incidents.
          </p>
        </div>
      </div>

      <div className="space-y-3">
        {items.map((item, idx) => (
          <Card key={item.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 rounded-control border border-border bg-background px-2 py-0.5 text-xs font-bold tabular-nums text-text">
                    <AlertTriangle
                      className={`h-3.5 w-3.5 ${
                        item.sla.band === "RED"
                          ? "text-status-red"
                          : "text-status-amber"
                      }`}
                      aria-hidden="true"
                    />
                    Priority #{idx + 1}
                  </span>
                  <span className="font-mono text-sm font-semibold text-text">
                    #{shortUuid(item.id)}
                  </span>
                  <span className="text-sm font-medium text-text">
                    {formatCategoryLabel(item.category)}
                  </span>
                  <WorkflowStatusBadge status={item.status} />
                  <UrgencyBadge urgency={item.urgency} />
                  {item.impact.is_hotspot && (
                    <StatusBadge
                      tone="red"
                      label={`Hotspot (${item.impact.distinct_citizens})`}
                      icon={<Flame className="h-4 w-4 shrink-0" aria-hidden="true" />}
                    />
                  )}
                </div>
                <p className="text-xs text-muted tabular-nums">
                  Created: {formatIstTimestamp(item.created_at)} IST · Impact{" "}
                  {item.impact.score}/100 ({item.impact.distinct_citizens} citizen
                  {item.impact.distinct_citizens === 1 ? "" : "s"}) · Version{" "}
                  {item.version}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="md"
                  onClick={() => onInspectIncident(item.id)}
                  leftIcon={<PanelRightOpen className="h-4 w-4" aria-hidden="true" />}
                >
                  Inspect
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="md"
                  loading={assigningId === item.id}
                  onClick={() => onAssignSelf(item.id, item.version)}
                  leftIcon={<UserCheck className="h-4 w-4" aria-hidden="true" />}
                >
                  Assign to me
                </Button>
                {(item.status === "ASSIGNED" || item.status === "REOPENED") && (
                  <Button
                    type="button"
                    size="md"
                    onClick={() =>
                      onOpenResolve({ id: item.id, version: item.version })
                    }
                    leftIcon={
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    }
                  >
                    Resolve
                  </Button>
                )}
                <Button
                  type="button"
                  variant="danger"
                  size="md"
                  onClick={() =>
                    onOpenReject({ id: item.id, version: item.version })
                  }
                  leftIcon={<XCircle className="h-4 w-4" aria-hidden="true" />}
                >
                  Reject
                </Button>
              </div>
            </div>

            <SlaTimer
              percent={item.sla.percent}
              band={item.sla.band}
              elapsedSeconds={item.sla.elapsed_seconds}
              allowedSeconds={item.sla.allowed_seconds}
              isClockStopped={item.sla.is_clock_stopped}
              autoEscalated={item.sla.auto_escalated}
            />
          </Card>
        ))}
      </div>
    </div>
  );
}
