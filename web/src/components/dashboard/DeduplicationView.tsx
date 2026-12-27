"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  GitMerge,
  Scissors,
  ShieldAlert,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  FilingStatusBadge,
  Input,
  Modal,
  Select,
  Skeleton,
  StatusBadge,
  Toast,
  UrgencyBadge,
  WorkflowStatusBadge,
  formatIstTimestamp,
} from "@/components/ui";
import {
  ApiClientError,
  detachComplaint,
  fetchIncidentDetail,
  mergeIncidents,
} from "@/lib/api";
import type {
  IncidentComplaintItem,
  IncidentDetailResponse,
  IncidentListItem,
} from "@/lib/types";
import { PhotoThumb } from "./PhotoThumb";
import { formatCategoryLabel, shortUuid } from "./dashboardHelpers";

export interface DeduplicationViewProps {
  token: string;
  incidents: IncidentListItem[];
  total: number;
  page: number;
  pageSize: number;
  loadingList: boolean;
  listError: string | null;
  selectedIncidentId: string | null;
  refreshSignal: number;
  onSelectIncident: (id: string) => void;
  onPageChange: (nextPage: number) => void;
  onRetryList: () => void;
  onMutated: (message: string, focusIncidentId?: string) => void;
  onUnauthorized: () => void;
}

const TERMINAL_STATUSES = new Set([
  "VERIFIED_CLOSED",
  "UNVERIFIED_CLOSED",
  "REJECTED",
]);

export function DeduplicationView({
  token,
  incidents,
  total,
  page,
  pageSize,
  loadingList,
  listError,
  selectedIncidentId,
  refreshSignal,
  onSelectIncident,
  onPageChange,
  onRetryList,
  onMutated,
  onUnauthorized,
}: DeduplicationViewProps) {
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [detachTarget, setDetachTarget] = useState<IncidentComplaintItem | null>(
    null
  );
  const [detachReason, setDetachReason] = useState("");
  const [mergeOpen, setMergeOpen] = useState(false);
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [mergeReason, setMergeReason] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const effectiveSelectedId =
    selectedIncidentId ?? (incidents.length > 0 ? incidents[0].id : null);

  const loadDetail = useCallback(async () => {
    if (!effectiveSelectedId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    setDetailError(null);
    try {
      const res = await fetchIncidentDetail(effectiveSelectedId, token);
      setDetail(res);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setDetailError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load incident cluster details."
      );
    } finally {
      setLoadingDetail(false);
    }
  }, [effectiveSelectedId, token, onUnauthorized]);

  useEffect(() => {
    queueMicrotask(() => {
      void loadDetail();
    });
  }, [loadDetail, refreshSignal]);

  const mergeCandidates = useMemo(() => {
    if (!detail) return [];
    return incidents.filter(
      (inc) =>
        inc.id !== detail.id &&
        !TERMINAL_STATUSES.has(inc.status) &&
        (inc.ward_id === detail.ward_id || (!inc.ward_id && !detail.ward_id))
    );
  }, [incidents, detail]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const handleDetachSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = detachReason.trim();
    if (!detail || !detachTarget || !cleaned) {
      setModalError("Please enter an audit reason for detaching this complaint.");
      return;
    }
    setSubmitting(true);
    setModalError(null);
    try {
      const res = await detachComplaint(
        detail.id,
        detachTarget.id,
        detail.version,
        cleaned,
        token
      );
      setDetachTarget(null);
      setDetachReason("");
      onMutated(
        `Complaint detached into new incident #${shortUuid(res.new_incident_id)}.`,
        detail.id
      );
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setModalError(
        err instanceof ApiClientError
          ? err.message
          : "Could not detach complaint."
      );
      if (err instanceof ApiClientError && err.status === 409) {
        void loadDetail();
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleMergeSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = mergeReason.trim();
    if (!detail || !mergeTargetId || !cleaned) {
      setModalError("Select a target master incident and enter an audit reason.");
      return;
    }
    const targetItem = mergeCandidates.find((c) => c.id === mergeTargetId);
    if (!targetItem) {
      setModalError("Selected target incident is no longer available.");
      return;
    }
    setSubmitting(true);
    setModalError(null);
    try {
      const res = await mergeIncidents(
        detail.id,
        detail.version,
        targetItem.id,
        targetItem.version,
        cleaned,
        token
      );
      setMergeOpen(false);
      setMergeTargetId("");
      setMergeReason("");
      onMutated(
        `Merged ${res.moved_complaints_count} complaint(s) from #${shortUuid(
          res.source_incident_id
        )} into #${shortUuid(res.target_incident_id)}.`,
        res.target_incident_id
      );
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setModalError(
        err instanceof ApiClientError ? err.message : "Could not merge incidents."
      );
      if (err instanceof ApiClientError && err.status === 409) {
        void loadDetail();
        onRetryList();
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (loadingList) {
    return (
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12" aria-busy="true">
        <Skeleton className="h-96 lg:col-span-5" />
        <Skeleton className="h-96 lg:col-span-7" />
      </div>
    );
  }

  if (listError) {
    return (
      <ErrorState
        title="Could not load master incidents"
        message={listError}
        onRetry={onRetryList}
      />
    );
  }

  if (incidents.length === 0) {
    return (
      <EmptyState
        title="No incidents to inspect"
        description="No master incidents match the active ward, category, status, or date filters."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-text text-balance">
          Deduplication &amp; Cluster Audit
        </h2>
        <p className="text-sm text-muted">
          Inspect linked citizen reports on a master incident, detach misclustered reports into their own incident, or merge duplicate incidents with full audit trail.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: paginated master incident selector */}
        <Card className="flex flex-col gap-3 lg:col-span-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h3 className="text-base font-semibold text-text">
              Master Incidents ({total})
            </h3>
            <span className="text-xs font-medium tabular-nums text-muted">
              Page {page} of {totalPages}
            </span>
          </div>

          <div className="space-y-2">
            {incidents.map((inc) => {
              const selected = inc.id === effectiveSelectedId;
              return (
                <button
                  key={inc.id}
                  type="button"
                  onClick={() => onSelectIncident(inc.id)}
                  className={`flex min-h-[44px] w-full flex-col gap-1.5 rounded-control border p-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-primary ${
                    selected
                      ? "border-primary bg-primary/5"
                      : "border-border bg-surface hover:bg-background"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-sm font-semibold text-text">
                      #{shortUuid(inc.id)}
                    </span>
                    <WorkflowStatusBadge status={inc.status} />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                    <span className="font-medium text-text">
                      {formatCategoryLabel(inc.category)}
                    </span>
                    <span className="tabular-nums">
                      {inc.impact.distinct_citizens} citizen
                      {inc.impact.distinct_citizens === 1 ? "" : "s"} · SLA{" "}
                      {inc.sla.percent.toFixed(0)}%
                    </span>
                  </div>
                  {inc.needs_review && (
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-status-amber">
                      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                      Low GPS accuracy flagged for review
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-border pt-3">
            <Button
              type="button"
              variant="secondary"
              size="md"
              disabled={page <= 1}
              onClick={() => onPageChange(page - 1)}
              leftIcon={<ChevronLeft className="h-4 w-4" aria-hidden="true" />}
            >
              Prev
            </Button>
            <span className="text-xs font-medium tabular-nums text-muted">
              Showing {incidents.length} of {total}
            </span>
            <Button
              type="button"
              variant="secondary"
              size="md"
              disabled={page >= totalPages}
              onClick={() => onPageChange(page + 1)}
              leftIcon={<ChevronRight className="h-4 w-4" aria-hidden="true" />}
            >
              Next
            </Button>
          </div>
        </Card>

        {/* Right: selected cluster breakdown */}
        <Card className="flex flex-col gap-4 lg:col-span-7">
          {loadingDetail && (
            <div className="space-y-3" aria-busy="true">
              <Skeleton className="h-10 w-1/2" />
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
          )}

          {!loadingDetail && detailError && (
            <ErrorState
              title="Could not load incident cluster"
              message={detailError}
              onRetry={() => void loadDetail()}
            />
          )}

          {!loadingDetail && !detailError && detail && (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-lg font-semibold text-text tabular-nums">
                      Cluster #{shortUuid(detail.id)}
                    </h3>
                    <WorkflowStatusBadge status={detail.status} />
                    <UrgencyBadge urgency={detail.urgency} />
                  </div>
                  <p className="text-xs text-muted tabular-nums">
                    {formatCategoryLabel(detail.category)} ·{" "}
                    {detail.ward
                      ? `${detail.ward.name}${detail.ward.is_sample ? " (SAMPLE)" : ""}`
                      : "Unassigned ward"}{" "}
                    · Version {detail.version} · Created{" "}
                    {formatIstTimestamp(detail.created_at)} IST
                  </p>
                </div>

                {!TERMINAL_STATUSES.has(detail.status) && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={mergeCandidates.length === 0}
                    onClick={() => {
                      setModalError(null);
                      setMergeTargetId(mergeCandidates[0]?.id ?? "");
                      setMergeOpen(true);
                    }}
                    leftIcon={<GitMerge className="h-4 w-4" aria-hidden="true" />}
                  >
                    Merge into Another
                  </Button>
                )}
              </div>

              {detail.related_incident_id && (
                <StatusBadge
                  tone="info"
                  label={`Linked (${detail.link_type ?? "related"}): #${shortUuid(
                    detail.related_incident_id
                  )}`}
                />
              )}

              {/* Linked complaints list */}
              <div className="space-y-3">
                <h4 className="text-sm font-semibold text-text">
                  Linked Citizen Reports ({detail.complaints.length})
                </h4>

                {detail.complaints.map((c) => {
                  const canDetach =
                    detail.complaints.length > 1 &&
                    !TERMINAL_STATUSES.has(detail.status);
                  return (
                    <div
                      key={c.id}
                      className="rounded-control border border-border bg-background p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-text">
                            Report #{shortUuid(c.id)}
                          </span>
                          <FilingStatusBadge status={c.filing_status} />
                          {c.needs_review && (
                            <StatusBadge
                              tone="amber"
                              label="GPS Review"
                            />
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <Link
                            href={`/track/${c.tracking_token}`}
                            className="inline-flex min-h-[44px] items-center gap-1 px-2 text-xs font-medium text-primary hover:underline"
                          >
                            <span>Tracking</span>
                            <ExternalLink className="h-3 w-3" aria-hidden="true" />
                          </Link>
                          <Button
                            type="button"
                            variant="secondary"
                            size="md"
                            disabled={!canDetach}
                            onClick={() => {
                              setModalError(null);
                              setDetachTarget(c);
                            }}
                            leftIcon={<Scissors className="h-4 w-4" aria-hidden="true" />}
                          >
                            Detach
                          </Button>
                        </div>
                      </div>

                      {/* Strict plain-text rendering of untrusted citizen input */}
                      <p className="mt-2 whitespace-pre-wrap break-words rounded-control border border-border bg-surface p-3 text-sm text-text">
                        {c.text ? c.text : "(Photo-only complaint)"}
                      </p>

                      <p className="mt-2 text-xs text-muted tabular-nums">
                        Reported: {formatIstTimestamp(c.created_at)} IST · Pin{" "}
                        {c.lat.toFixed(5)}, {c.lng.toFixed(5)}
                        {c.gps_accuracy_m !== null
                          ? ` · Accuracy ±${Math.round(c.gps_accuracy_m)} m`
                          : ""}
                      </p>
                    </div>
                  );
                })}
              </div>

              {/* Cluster photos */}
              <div className="space-y-2">
                <h4 className="text-sm font-semibold text-text">
                  Attached Photos ({detail.photos.length})
                </h4>
                {detail.photos.length === 0 ? (
                  <div className="flex items-center gap-2 rounded-control border border-border bg-background p-3 text-xs text-muted">
                    <Camera className="h-4 w-4" aria-hidden="true" />
                    <span>No photos uploaded for this cluster.</span>
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {detail.photos.map((p) => (
                      <PhotoThumb
                        key={p.id}
                        photoId={p.id}
                        photoType={p.photo_type}
                        createdAt={p.created_at}
                      />
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </Card>
      </div>

      {/* Detach Modal */}
      <Modal
        open={detachTarget !== null}
        onClose={() => {
          setDetachTarget(null);
          setDetachReason("");
          setModalError(null);
        }}
        title={
          detachTarget
            ? `Detach Report #${shortUuid(detachTarget.id)}`
            : "Detach Report"
        }
        description="Creates a new independent incident anchored at this complaint's coordinates and recalculates urgency and impact."
      >
        <form onSubmit={handleDetachSubmit} className="space-y-4">
          {modalError && (
            <Toast tone="error" title="Detach failed" message={modalError} />
          )}
          <Input
            id="detach-reason-input"
            label="Audit reason for detaching"
            placeholder="e.g., Different junction pole (~140 m away, separate repair needed)"
            value={detachReason}
            onChange={(e) => {
              setModalError(null);
              setDetachReason(e.target.value);
            }}
            required
          />
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setDetachTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              loading={submitting}
              disabled={!detachReason.trim() || submitting}
            >
              Detach Complaint
            </Button>
          </div>
        </form>
      </Modal>

      {/* Merge Modal */}
      <Modal
        open={mergeOpen}
        onClose={() => {
          setMergeOpen(false);
          setMergeReason("");
          setModalError(null);
        }}
        title={
          detail
            ? `Merge Incident #${shortUuid(detail.id)}`
            : "Merge Incidents"
        }
        description="Moves all complaints and photos from this incident into the selected target incident (in the same ward) and closes this duplicate record."
      >
        <form onSubmit={handleMergeSubmit} className="space-y-4">
          {modalError && (
            <Toast tone="error" title="Merge failed" message={modalError} />
          )}
          <Select
            id="merge-target-select"
            label="Target master incident"
            value={mergeTargetId}
            onChange={(e) => {
              setModalError(null);
              setMergeTargetId(e.target.value);
            }}
            options={mergeCandidates.map((cand) => ({
              value: cand.id,
              label: `#${shortUuid(cand.id)} · ${formatCategoryLabel(
                cand.category
              )} (${cand.impact.distinct_citizens} citizen${
                cand.impact.distinct_citizens === 1 ? "" : "s"
              })`,
            }))}
          />
          <Input
            id="merge-reason-input"
            label="Audit reason for merging"
            placeholder="e.g., Duplicate water leak at exact same intersection"
            value={mergeReason}
            onChange={(e) => {
              setModalError(null);
              setMergeReason(e.target.value);
            }}
            required
          />
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setMergeOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              loading={submitting}
              disabled={!mergeTargetId || !mergeReason.trim() || submitting}
            >
              Confirm Merge
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
