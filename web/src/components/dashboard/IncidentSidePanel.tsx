"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Camera,
  CheckCircle2,
  ExternalLink,
  Flame,
  MapPin,
  ShieldAlert,
  UserCheck,
  X,
  XCircle,
} from "lucide-react";
import {
  Button,
  Card,
  ErrorState,
  FilingStatusBadge,
  Skeleton,
  SlaTimer,
  StatusBadge,
  Timeline,
  UrgencyBadge,
  WorkflowStatusBadge,
  formatIstTimestamp,
} from "@/components/ui";
import {
  ApiClientError,
  assignIncident,
  fetchIncidentDetail,
} from "@/lib/api";
import type { IncidentDetailResponse } from "@/lib/types";
import type { IncidentActionTarget } from "./IncidentActionModals";
import { PhotoThumb } from "./PhotoThumb";
import { formatCategoryLabel, shortUuid } from "./dashboardHelpers";

export interface IncidentSidePanelProps {
  incidentId: string;
  token: string;
  refreshSignal: number;
  onClose: () => void;
  onOpenResolve: (target: IncidentActionTarget) => void;
  onOpenReject: (target: IncidentActionTarget) => void;
  onAssigned: (message: string) => void;
  onUnauthorized: () => void;
}

const ASSIGNABLE_STATUSES = new Set(["SUBMITTED", "REOPENED", "ASSIGNED"]);
const RESOLVABLE_STATUSES = new Set(["ASSIGNED", "REOPENED"]);
const REJECTABLE_STATUSES = new Set(["SUBMITTED", "ASSIGNED", "REOPENED"]);

export function IncidentSidePanel({
  incidentId,
  token,
  refreshSignal,
  onClose,
  onOpenResolve,
  onOpenReject,
  onAssigned,
  onUnauthorized,
}: IncidentSidePanelProps) {
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [assigning, setAssigning] = useState(false);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchIncidentDetail(incidentId, token);
      setDetail(data);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setErrorMsg(
        err instanceof ApiClientError
          ? err.message
          : "Could not load incident details."
      );
    } finally {
      setLoading(false);
    }
  }, [incidentId, token, onUnauthorized]);

  useEffect(() => {
    queueMicrotask(() => {
      void loadDetail();
    });
  }, [loadDetail, refreshSignal]);

  const handleAssignSelf = async () => {
    if (!detail) return;
    setAssigning(true);
    setErrorMsg(null);
    try {
      await assignIncident(detail.id, detail.version, token);
      onAssigned(`Assigned incident #${shortUuid(detail.id)} to you.`);
      await loadDetail();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setErrorMsg(
        err instanceof ApiClientError
          ? err.message
          : "Could not assign incident."
      );
    } finally {
      setAssigning(false);
    }
  };

  return (
    <Card className="flex h-full flex-col gap-4 border-border">
      <div className="flex items-start justify-between gap-3 border-b border-border pb-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">
            Incident Detail
          </p>
          <h3 className="text-lg font-semibold text-text tabular-nums">
            #{shortUuid(incidentId)}
          </h3>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close incident panel"
          className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-control border border-border bg-surface text-text hover:bg-background focus-visible:outline-2 focus-visible:outline-primary"
        >
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>

      {loading && (
        <div className="space-y-3" aria-busy="true">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      )}

      {!loading && errorMsg && (
        <ErrorState
          title="Could not load incident"
          message={errorMsg}
          onRetry={() => void loadDetail()}
        />
      )}

      {!loading && !errorMsg && detail && (
        <div className="space-y-4 overflow-y-auto pr-1">
          <div className="flex flex-wrap items-center gap-2">
            <WorkflowStatusBadge status={detail.status} />
            <UrgencyBadge urgency={detail.urgency} />
            {detail.impact.is_hotspot && (
              <StatusBadge
                tone="red"
                label={`Hotspot (${detail.impact.distinct_citizens})`}
                icon={<Flame className="h-4 w-4 shrink-0" aria-hidden="true" />}
              />
            )}
            {detail.needs_review && (
              <StatusBadge
                tone="amber"
                label="Needs GPS Review"
                icon={<ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />}
              />
            )}
          </div>

          <SlaTimer
            percent={detail.sla.percent}
            band={detail.sla.band}
            elapsedSeconds={detail.sla.elapsed_seconds}
            allowedSeconds={detail.sla.allowed_seconds}
            isClockStopped={detail.sla.is_clock_stopped}
            autoEscalated={detail.sla.auto_escalated}
          />

          <div className="grid grid-cols-2 gap-3 rounded-control border border-border bg-background p-3 text-sm">
            <div>
              <p className="text-xs text-muted">Category</p>
              <p className="font-semibold text-text">
                {formatCategoryLabel(detail.category)}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">Impact / Citizens</p>
              <p className="font-semibold tabular-nums text-text">
                {detail.impact.score}/100 ({detail.impact.distinct_citizens} citizen
                {detail.impact.distinct_citizens === 1 ? "" : "s"})
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">Ward</p>
              <p className="font-medium text-text">
                {detail.ward
                  ? `${detail.ward.name}${detail.ward.is_sample ? " (SAMPLE)" : ""}`
                  : "Unassigned"}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">Created (IST)</p>
              <p className="font-medium tabular-nums text-text">
                {formatIstTimestamp(detail.created_at)}
              </p>
            </div>
            {detail.anchor_lat !== null && detail.anchor_lng !== null && (
              <div className="col-span-2 flex items-center gap-1.5 text-xs text-muted tabular-nums">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>
                  Anchor: {detail.anchor_lat.toFixed(5)}, {detail.anchor_lng.toFixed(5)} ·
                  Version {detail.version}
                </span>
              </div>
            )}
          </div>

          {detail.ai_summary_en && (
            <div className="rounded-control border border-border bg-surface p-3">
              <p className="text-xs font-semibold text-muted">
                AI Triage Summary (Plain Text)
              </p>
              <p className="mt-1 text-sm text-text text-pretty">
                {detail.ai_summary_en}
              </p>
            </div>
          )}

          {detail.rejection_reason && (
            <div className="rounded-control border border-status-red bg-surface p-3">
              <p className="text-xs font-semibold text-status-red">
                Rejection Reason
              </p>
              <p className="mt-1 text-sm text-text">{detail.rejection_reason}</p>
            </div>
          )}

          {/* Action bar */}
          {(ASSIGNABLE_STATUSES.has(detail.status) ||
            RESOLVABLE_STATUSES.has(detail.status) ||
            REJECTABLE_STATUSES.has(detail.status)) && (
            <div className="flex flex-wrap gap-2 border-y border-border py-3">
              {ASSIGNABLE_STATUSES.has(detail.status) && (
                <Button
                  type="button"
                  variant="secondary"
                  size="md"
                  loading={assigning}
                  onClick={() => void handleAssignSelf()}
                  leftIcon={<UserCheck className="h-4 w-4" aria-hidden="true" />}
                >
                  Assign to me
                </Button>
              )}
              {RESOLVABLE_STATUSES.has(detail.status) && (
                <Button
                  type="button"
                  size="md"
                  onClick={() =>
                    onOpenResolve({ id: detail.id, version: detail.version })
                  }
                  leftIcon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                >
                  Resolve (After Photo)
                </Button>
              )}
              {REJECTABLE_STATUSES.has(detail.status) && (
                <Button
                  type="button"
                  variant="danger"
                  size="md"
                  onClick={() =>
                    onOpenReject({ id: detail.id, version: detail.version })
                  }
                  leftIcon={<XCircle className="h-4 w-4" aria-hidden="true" />}
                >
                  Reject
                </Button>
              )}
            </div>
          )}

          {/* Linked Complaints (strictly plain text) */}
          <div className="space-y-2">
            <h4 className="text-sm font-semibold text-text">
              Linked Complaints ({detail.complaints.length})
            </h4>
            <div className="space-y-2">
              {detail.complaints.map((c) => (
                <div
                  key={c.id}
                  className="rounded-control border border-border bg-background p-3 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <FilingStatusBadge status={c.filing_status} />
                    <Link
                      href={`/track/${c.tracking_token}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                    >
                      <span>Track #{shortUuid(c.id)}</span>
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </div>
                  <p className="mt-2 whitespace-pre-wrap break-words text-sm text-text">
                    {c.text ? c.text : "(Photo-only complaint)"}
                  </p>
                  <p className="mt-1.5 text-xs text-muted tabular-nums">
                    {formatIstTimestamp(c.created_at)} · Pin{" "}
                    {c.lat.toFixed(5)}, {c.lng.toFixed(5)}
                    {c.gps_accuracy_m !== null
                      ? ` · ±${Math.round(c.gps_accuracy_m)} m`
                      : ""}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* Photos */}
          <div className="space-y-2">
            <h4 className="text-sm font-semibold text-text">
              Evidence Photos ({detail.photos.length})
            </h4>
            {detail.photos.length === 0 ? (
              <div className="flex items-center gap-2 rounded-control border border-border bg-background p-3 text-xs text-muted">
                <Camera className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>No photos attached to this incident.</span>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {detail.photos.map((photo) => (
                  <PhotoThumb
                    key={photo.id}
                    photoId={photo.id}
                    photoType={photo.photo_type}
                    createdAt={photo.created_at}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Timeline */}
          <div className="space-y-2">
            <h4 className="text-sm font-semibold text-text">Audit Timeline</h4>
            <Timeline events={detail.timeline} />
          </div>
        </div>
      )}
    </Card>
  );
}
