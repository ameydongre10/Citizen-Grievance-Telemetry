"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  Clock,
  FileCheck2,
  ImageOff,
  Landmark,
  MapPin,
  RefreshCw,
  RotateCcw,
  SearchX,
  ShieldAlert,
  Users,
  XCircle,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  FilingStatusBadge,
  Input,
  Skeleton,
  SlaTimer,
  StatusBadge,
  Timeline,
  Toast,
  UrgencyBadge,
  WorkflowStatusBadge,
  formatIstTimestamp,
} from "@/components/ui";
import {
  ApiClientError,
  fetchTracking,
  getPhotoUrl,
  requestOtp,
  submitVerification,
  verifyOtp,
} from "@/lib/api";
import { CATEGORIES } from "@/lib/i18n";
import { processSelectedPhoto } from "@/lib/imageCompression";
import type { TrackingResponse } from "@/lib/types";

const POLL_INTERVAL_MS = 15_000;
const RESEND_COOLDOWN_SECONDS = 30;

interface TrackingFetchOutcome {
  data: TrackingResponse | null;
  notFound: boolean;
  fetchError: string | null;
  lastUpdatedIst: string | null;
}

async function fetchTrackingOutcome(
  token: string,
  accessToken: string | null
): Promise<TrackingFetchOutcome> {
  try {
    const res = await fetchTracking(token, accessToken);
    return {
      data: res,
      notFound: false,
      fetchError: null,
      lastUpdatedIst: formatIstTimestamp(new Date().toISOString()),
    };
  } catch (err) {
    if (err instanceof ApiClientError && err.status === 404) {
      return {
        data: null,
        notFound: true,
        fetchError: null,
        lastUpdatedIst: null,
      };
    }
    if (err instanceof ApiClientError) {
      return {
        data: null,
        notFound: false,
        fetchError: err.message,
        lastUpdatedIst: null,
      };
    }
    return {
      data: null,
      notFound: false,
      fetchError: "Unable to load tracking details. Check your connection.",
      lastUpdatedIst: null,
    };
  }
}

interface MilestoneStage {
  key: string;
  label: string;
  detail: string;
  tone: "green" | "amber" | "red" | "info" | "neutral";
}

function buildMilestoneStages(data: TrackingResponse): MilestoneStage[] {
  const events = data.timeline;
  const submittedAt = formatIstTimestamp(data.created_at);

  const hasAssigned =
    data.status === "ASSIGNED" ||
    data.status === "RESOLVED_PENDING_VERIFICATION" ||
    data.status === "VERIFIED_CLOSED" ||
    data.status === "UNVERIFIED_CLOSED" ||
    events.some((e) => e.to_status === "ASSIGNED");

  // Stage 2: Filing on portal (truthful states only; never "Filed" without reference)
  let filingStage: MilestoneStage;
  if (data.filing_status === "FILED" && data.external_reference) {
    filingStage = {
      key: "filed",
      label: "Filed on portal",
      detail: `Official Ref: ${data.external_reference}`,
      tone: "green",
    };
  } else if (data.filing_status === "QUEUED") {
    filingStage = {
      key: "filed",
      label: "Filed on portal",
      detail: "Queued for municipal portal filing",
      tone: "info",
    };
  } else if (data.filing_status === "FAILED") {
    filingStage = {
      key: "filed",
      label: "Portal filing failed",
      detail: data.filing_last_error || "Filing failed; workflow continues independently",
      tone: "red",
    };
  } else if (data.filing_status === "NEEDS_HUMAN") {
    filingStage = {
      key: "filed",
      label: "Needs human filing",
      detail: data.filing_last_error || "Manual officer filing needed on municipal portal",
      tone: "amber",
    };
  } else {
    filingStage = {
      key: "filed",
      label: "Filed on portal",
      detail: "Not started yet (local tracking active)",
      tone: "neutral",
    };
  }

  // Stage 3: Officer assigned
  const assignedEvent = events.find((e) => e.to_status === "ASSIGNED");
  const assignedStage: MilestoneStage = hasAssigned
    ? {
        key: "assigned",
        label: "Officer assigned",
        detail: assignedEvent
          ? `${formatIstTimestamp(assignedEvent.created_at)} IST`
          : "Assigned to ward team",
        tone: "green",
      }
    : {
        key: "assigned",
        label: "Officer assigned",
        detail: "Waiting for ward assignment",
        tone: "neutral",
      };

  // Stage 4: Verify fix
  let verifyStage: MilestoneStage;
  if (data.status === "VERIFIED_CLOSED") {
    verifyStage = {
      key: "verify",
      label: "Verify fix",
      detail: "Verified fixed and closed",
      tone: "green",
    };
  } else if (data.status === "UNVERIFIED_CLOSED") {
    verifyStage = {
      key: "verify",
      label: "Verify fix",
      detail: "Closed after 72h without confirmation (unverified)",
      tone: "amber",
    };
  } else if (data.status === "RESOLVED_PENDING_VERIFICATION") {
    verifyStage = {
      key: "verify",
      label: "Verify fix",
      detail: "Awaiting citizen verification",
      tone: "amber",
    };
  } else if (data.status === "REOPENED") {
    verifyStage = {
      key: "verify",
      label: "Verify fix",
      detail: "Reopened after citizen reported issue unfixed",
      tone: "red",
    };
  } else if (data.status === "REJECTED") {
    verifyStage = {
      key: "verify",
      label: "Closed (Rejected)",
      detail: data.rejection_reason || "Rejected by officer",
      tone: "red",
    };
  } else {
    verifyStage = {
      key: "verify",
      label: "Verify fix",
      detail: "Opens after officer uploads repair photo",
      tone: "neutral",
    };
  }

  return [
    {
      key: "submitted",
      label: "Submitted",
      detail: `${submittedAt} IST`,
      tone: "green",
    },
    filingStage,
    assignedStage,
    verifyStage,
  ];
}

function stageIcon(tone: MilestoneStage["tone"]) {
  switch (tone) {
    case "green":
      return <CheckCircle2 className="h-5 w-5 text-status-green shrink-0" aria-hidden="true" />;
    case "amber":
      return <AlertTriangle className="h-5 w-5 text-status-amber shrink-0" aria-hidden="true" />;
    case "red":
      return <XCircle className="h-5 w-5 text-status-red shrink-0" aria-hidden="true" />;
    case "info":
      return <Clock className="h-5 w-5 text-status-info shrink-0" aria-hidden="true" />;
    default:
      return <Clock className="h-5 w-5 text-muted shrink-0" aria-hidden="true" />;
  }
}

export function TrackIncidentView({ token }: { token: string }) {
  const [data, setData] = useState<TrackingResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [lastUpdatedIst, setLastUpdatedIst] = useState<string | null>(null);
  const [isTabHidden, setIsTabHidden] = useState(false);

  // Reporter OTP login & verification state
  const [citizenToken, setCitizenToken] = useState<string | null>(null);
  const [phone, setPhone] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [otpSentInfo, setOtpSentInfo] = useState<{
    phone: string;
    demoMode: boolean;
  } | null>(null);
  const [resendSeconds, setResendSeconds] = useState(0);
  const [otpSending, setOtpSending] = useState(false);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [comment, setComment] = useState("");
  const [reopenPhotoFile, setReopenPhotoFile] = useState<File | null>(null);
  const [reopenPhotoPreview, setReopenPhotoPreview] = useState<string | null>(null);
  const [reopenPhotoError, setReopenPhotoError] = useState<string | null>(null);
  const [verifySubmitting, setVerifySubmitting] = useState(false);
  const [verifyError, setVerifyError] = useState<{
    code?: string;
    message: string;
  } | null>(null);
  const [verifySuccessToast, setVerifySuccessToast] = useState<string | null>(null);
  const [brokenPhotoIds, setBrokenPhotoIds] = useState<Record<string, boolean>>({});
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const applyOutcome = useCallback((outcome: TrackingFetchOutcome) => {
    setData(outcome.data);
    setNotFound(outcome.notFound);
    setFetchError(outcome.fetchError);
    if (outcome.lastUpdatedIst) {
      setLastUpdatedIst(outcome.lastUpdatedIst);
    }
    setLoading(false);
  }, []);

  const loadTracking = useCallback(
    async (authTok?: string | null) => {
      const effectiveTok = authTok !== undefined ? authTok : citizenToken;
      const outcome = await fetchTrackingOutcome(token, effectiveTok);
      applyOutcome(outcome);
    },
    [token, citizenToken, applyOutcome]
  );

  // Initial load + 15s polling paused when tab is hidden
  useEffect(() => {
    let active = true;
    const runRefresh = () => {
      void fetchTrackingOutcome(token, citizenToken).then((outcome) => {
        if (active) {
          applyOutcome(outcome);
        }
      });
    };

    runRefresh();

    let intervalId: number | null = null;

    const startPolling = () => {
      if (intervalId !== null) return;
      intervalId = window.setInterval(() => {
        if (!document.hidden) {
          runRefresh();
        }
      }, POLL_INTERVAL_MS);
    };

    const stopPolling = () => {
      if (intervalId !== null) {
        window.clearInterval(intervalId);
        intervalId = null;
      }
    };

    const handleVisibility = () => {
      setIsTabHidden(document.hidden);
      if (document.hidden) {
        stopPolling();
      } else {
        runRefresh();
        startPolling();
      }
    };

    if (!document.hidden) {
      startPolling();
    }
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      active = false;
      stopPolling();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [token, citizenToken, applyOutcome]);

  // Resend countdown
  useEffect(() => {
    if (resendSeconds <= 0) return;
    const id = window.setInterval(() => {
      setResendSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [resendSeconds]);

  const handleSendOtp = async () => {
    setAuthError(null);
    setOtpSending(true);
    try {
      const res = await requestOtp(phone);
      setOtpSentInfo({ phone: res.phone, demoMode: res.demo_mode });
      setResendSeconds(RESEND_COOLDOWN_SECONDS);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setAuthError(err.fields.phone ?? err.message);
      } else {
        setAuthError("Could not send OTP. Check your network.");
      }
    } finally {
      setOtpSending(false);
    }
  };

  const handleSignInReporter = async () => {
    setAuthError(null);
    setAuthLoading(true);
    try {
      const auth = await verifyOtp(phone, otpCode);
      setCitizenToken(auth.access_token);
      await loadTracking(auth.access_token);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setAuthError(err.fields.code ?? err.message);
      } else {
        setAuthError("Could not verify OTP.");
      }
    } finally {
      setAuthLoading(false);
    }
  };

  const handleReopenPhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    setReopenPhotoError(null);
    const f = e.target.files?.[0];
    if (!f) return;
    try {
      const processed = await processSelectedPhoto(f);
      setReopenPhotoFile(processed.file);
      setReopenPhotoPreview(processed.dataUrl);
    } catch (err) {
      const code = err instanceof Error ? err.message : "";
      setReopenPhotoError(
        code === "TOO_LARGE"
          ? "Photo is larger than 8 MB even after compression."
          : "Unsupported file. Choose a JPEG, PNG, or WEBP image."
      );
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleVote = async (verified: boolean) => {
    if (!data || !citizenToken || verifySubmitting) return;
    setVerifySubmitting(true);
    setVerifyError(null);
    setVerifySuccessToast(null);

    try {
      const fd = new FormData();
      fd.append("verified", verified ? "true" : "false");
      if (comment.trim()) {
        fd.append("comment", comment.trim());
      }
      if (!verified && reopenPhotoFile) {
        fd.append("photo", reopenPhotoFile, reopenPhotoFile.name);
      }
      const res = await submitVerification(data.incident_id, citizenToken, fd);
      setVerifySuccessToast(
        res.status === "VERIFIED_CLOSED"
          ? "Verified! Incident is now closed."
          : res.status === "REOPENED"
            ? "Incident reopened for repair."
            : "Your vote was recorded."
      );
      setComment("");
      setReopenPhotoFile(null);
      setReopenPhotoPreview(null);
      await loadTracking(citizenToken);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setVerifyError({ code: err.code, message: err.message });
        // Refresh in case window closed or status changed while page was open
        await loadTracking(citizenToken);
      } else {
        setVerifyError({
          code: "NETWORK_ERROR",
          message: "Could not submit verification. Please retry.",
        });
      }
    } finally {
      setVerifySubmitting(false);
    }
  };

  const beforePhotos = data?.photos.filter((p) => p.photo_type === "before") ?? [];
  const afterPhotos = data?.photos.filter((p) => p.photo_type === "after") ?? [];
  const categoryLabel =
    CATEGORIES.find((c) => c.key === data?.category)?.label.en ??
    data?.category ??
    "";

  return (
    <div className="min-h-screen flex flex-col bg-background text-text">
      <header className="bg-navy text-surface border-b border-border">
        <div className="mx-auto flex min-h-[64px] w-full max-w-3xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Landmark className="h-6 w-6 shrink-0" aria-hidden="true" />
            <div>
              <h1 className="text-base font-semibold leading-tight sm:text-xl">
                Live Grievance Tracker
              </h1>
              <p className="font-mono text-sm text-surface tabular-nums">
                Token: {token}
              </p>
            </div>
          </div>

          <Link
            href="/"
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-control border border-surface px-3 py-2 text-sm font-medium text-surface transition-colors hover:bg-primary focus-visible:outline-2 focus-visible:outline-surface"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>New Report</span>
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 space-y-5 px-4 py-6 sm:px-6 sm:py-8">
        {loading && (
          <Card title="Loading grievance status...">
            <Skeleton lines={4} />
          </Card>
        )}

        {!loading && notFound && (
          <EmptyState
            title="Tracking token not found"
            description="We could not find a grievance matching this link. Please check the token or file a new complaint."
            icon={<SearchX className="h-6 w-6" aria-hidden="true" />}
            action={
              <Link
                href="/"
                className="inline-flex min-h-[44px] items-center justify-center rounded-control bg-primary px-4 py-2 text-sm font-medium text-surface hover:bg-primary-hover"
              >
                Report a Grievance
              </Link>
            }
          />
        )}

        {!loading && fetchError && !data && (
          <ErrorState
            title="Unable to load tracking details"
            message={fetchError}
            onRetry={() => void loadTracking()}
          />
        )}

        {data && (
          <>
            {/* Status & Polling Bar */}
            <Card
              title={`${categoryLabel} · Incident Status`}
              subtitle={
                data.ward
                  ? `${data.ward.name}${data.ward.is_sample ? " (SAMPLE)" : ""}`
                  : "Unassigned ward"
              }
              headerAction={
                <Button
                  variant="secondary"
                  onClick={() => void loadTracking()}
                  leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
                >
                  Refresh
                </Button>
              }
            >
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <WorkflowStatusBadge status={data.status} />
                  <UrgencyBadge urgency={data.urgency} />
                  <FilingStatusBadge
                    status={data.filing_status}
                    labelOverride={
                      data.filing_status === "FILED" && data.external_reference
                        ? `Portal Ref: ${data.external_reference}`
                        : undefined
                    }
                  />
                </div>

                {/* Reporter count & Hotspot */}
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    tone={data.impact.is_hotspot ? "red" : "info"}
                    label={
                      data.impact.distinct_citizens === 1
                        ? "1 citizen reported this issue"
                        : `${data.impact.distinct_citizens} citizens reported this issue`
                    }
                    icon={<Users className="h-4 w-4 shrink-0" aria-hidden="true" />}
                  />
                  {data.impact.is_hotspot && (
                    <StatusBadge
                      tone="red"
                      label="Red Hotspot (5+ citizens)"
                      icon={
                        <ShieldAlert
                          className="h-4 w-4 shrink-0"
                          aria-hidden="true"
                        />
                      }
                    />
                  )}
                </div>

                {/* Official Reference Number if present */}
                {data.external_reference && (
                  <div className="rounded-control border border-status-green bg-background p-3">
                    <div className="flex items-center gap-2 text-sm font-medium text-status-green">
                      <FileCheck2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>Official Municipal Reference Number</span>
                    </div>
                    <p className="mt-1 font-mono text-base font-semibold text-text tabular-nums">
                      {data.external_reference}
                    </p>
                  </div>
                )}

                {/* Rejection reason if REJECTED */}
                {data.status === "REJECTED" && data.rejection_reason && (
                  <ErrorState
                    title="Complaint Rejected"
                    message={data.rejection_reason}
                  />
                )}

                {/* SLA Countdown */}
                <SlaTimer
                  percent={data.sla.percent}
                  band={data.sla.band}
                  elapsedSeconds={data.sla.elapsed_seconds}
                  allowedSeconds={data.sla.allowed_seconds}
                  isClockStopped={data.sla.is_clock_stopped}
                  autoEscalated={data.sla.auto_escalated}
                />

                {/* Your description */}
                <div className="rounded-control border border-border bg-background p-3">
                  <p className="text-sm font-medium text-muted">Report Details</p>
                  <p className="mt-1 text-base text-text text-pretty">
                    {data.complaint_text.trim()
                      ? data.complaint_text
                      : "Photo-only submission"}
                  </p>
                </div>

                <p className="text-sm text-muted tabular-nums">
                  {isTabHidden
                    ? "Auto-refresh paused while tab is hidden."
                    : "Auto-refreshes every 15 s."}
                  {lastUpdatedIst ? ` Last checked: ${lastUpdatedIst} IST` : ""}
                </p>
              </div>
            </Card>

            {/* 4-Stage Progress Timeline */}
            <Card title="Progress Milestones">
              <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {buildMilestoneStages(data).map((stage) => (
                  <li
                    key={stage.key}
                    className="flex items-start gap-3 rounded-control border border-border bg-background p-3"
                  >
                    <div className="mt-0.5">{stageIcon(stage.tone)}</div>
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-text">
                        {stage.label}
                      </p>
                      <p className="mt-0.5 text-sm text-muted text-pretty">
                        {stage.detail}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </Card>

            {/* Before & After Photos */}
            <Card title="Evidence Photos">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-text">Before</h3>
                  {beforePhotos.length > 0 &&
                  !brokenPhotoIds[beforePhotos[0].id] ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={getPhotoUrl(beforePhotos[0].id)}
                      alt="Before repair evidence"
                      onError={() =>
                        setBrokenPhotoIds((prev) => ({
                          ...prev,
                          [beforePhotos[0].id]: true,
                        }))
                      }
                      className="h-56 w-full rounded-control border border-border bg-background object-cover"
                    />
                  ) : (
                    <div className="flex h-56 flex-col items-center justify-center rounded-control border border-border bg-background p-4 text-center text-muted">
                      <ImageOff className="h-8 w-8" aria-hidden="true" />
                      <p className="mt-2 text-sm">No before photo uploaded</p>
                    </div>
                  )}
                </div>

                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-text">After</h3>
                  {afterPhotos.length > 0 &&
                  !brokenPhotoIds[afterPhotos[afterPhotos.length - 1].id] ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={getPhotoUrl(afterPhotos[afterPhotos.length - 1].id)}
                      alt="After repair evidence"
                      onError={() =>
                        setBrokenPhotoIds((prev) => ({
                          ...prev,
                          [afterPhotos[afterPhotos.length - 1].id]: true,
                        }))
                      }
                      className="h-56 w-full rounded-control border border-border bg-background object-cover"
                    />
                  ) : (
                    <div className="flex h-56 flex-col items-center justify-center rounded-control border border-border bg-background p-4 text-center text-muted">
                      <Clock className="h-8 w-8" aria-hidden="true" />
                      <p className="mt-2 text-sm">
                        Waiting for officer repair photo
                      </p>
                    </div>
                  )}
                </div>
              </div>
            </Card>

            {/* Citizen Verification Loop (when RESOLVED_PENDING_VERIFICATION) */}
            {data.status === "RESOLVED_PENDING_VERIFICATION" && (
              <Card
                title="Verify the Fix"
                subtitle="Compare the Before and After photos above. Only citizens who reported this issue can vote."
              >
                <div className="space-y-4">
                  {verifySuccessToast && (
                    <Toast tone="success" title={verifySuccessToast} />
                  )}

                  {verifyError && (
                    <ErrorState
                      title="Could not record verification"
                      message={verifyError.message}
                      code={verifyError.code}
                    />
                  )}

                  <div className="rounded-control border border-border bg-background p-3 text-sm text-text space-y-1">
                    <p className="tabular-nums">
                      Resolve Attempt #{data.resolve_attempt}:{" "}
                      <strong>{data.verification_summary.confirm_count}</strong>{" "}
                      confirmed ·{" "}
                      <strong>{data.verification_summary.reject_count}</strong>{" "}
                      reported unfixed
                      {data.verification_summary.required_rejects_without_photo >
                      1
                        ? ` (${data.verification_summary.required_rejects_without_photo} needed without photo, or 1 with a new photo)`
                        : ""}
                    </p>
                    {data.verification_summary.window_ends_at && (
                      <p className="text-muted tabular-nums">
                        Verification window ends:{" "}
                        {formatIstTimestamp(
                          data.verification_summary.window_ends_at
                        )}{" "}
                        IST
                      </p>
                    )}
                  </div>

                  {!citizenToken ? (
                    <div className="space-y-3 rounded-control border border-border bg-background p-4">
                      <p className="text-sm font-semibold text-text">
                        Reporter OTP Login (Read-only for shared links)
                      </p>
                      <p className="text-sm text-muted text-pretty">
                        Sign in with the phone number used to report this issue
                        to confirm or reopen.
                      </p>

                      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                        <div className="flex-1">
                          <Input
                            label="Reporter Mobile Number"
                            placeholder="9876543210"
                            inputMode="tel"
                            value={phone}
                            onChange={(e) => {
                              setPhone(e.target.value);
                              setAuthError(null);
                            }}
                          />
                        </div>
                        <Button
                          variant="secondary"
                          loading={otpSending}
                          disabled={resendSeconds > 0 || !phone.trim()}
                          onClick={handleSendOtp}
                        >
                          {resendSeconds > 0
                            ? `Resend in ${resendSeconds}s`
                            : otpSentInfo
                              ? "Resend OTP"
                              : "Send OTP"}
                        </Button>
                      </div>

                      {otpSentInfo && (
                        <Toast
                          tone="info"
                          title={`OTP requested for ${otpSentInfo.phone}`}
                          message={
                            otpSentInfo.demoMode
                              ? "Demo mode enabled: use 000000."
                              : undefined
                          }
                        />
                      )}

                      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                        <div className="flex-1">
                          <Input
                            label="Enter OTP"
                            placeholder="000000"
                            inputMode="numeric"
                            value={otpCode}
                            onChange={(e) => {
                              setOtpCode(e.target.value);
                              setAuthError(null);
                            }}
                            error={authError ?? undefined}
                          />
                        </div>
                        <Button
                          variant="primary"
                          loading={authLoading}
                          disabled={!phone.trim() || !otpCode.trim()}
                          onClick={handleSignInReporter}
                        >
                          Verify Phone
                        </Button>
                      </div>
                    </div>
                  ) : data.verification_summary.viewer_is_reporter === false ? (
                    <Toast
                      tone="warning"
                      title="Read-only view"
                      message="This phone number did not report this incident, so verification controls are locked."
                    />
                  ) : data.verification_summary.viewer_already_voted ? (
                    <Toast
                      tone="info"
                      title="Vote already recorded"
                      message="You have already voted for this resolve attempt."
                    />
                  ) : (
                    <div className="space-y-4">
                      <Input
                        label="Comment (optional)"
                        placeholder="Share what you observed at the site..."
                        value={comment}
                        onChange={(e) => setComment(e.target.value)}
                      />

                      <div className="space-y-2">
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          capture="environment"
                          onChange={handleReopenPhoto}
                          className="sr-only"
                        />
                        <div className="flex flex-wrap items-center gap-3">
                          <Button
                            variant="secondary"
                            onClick={() => fileInputRef.current?.click()}
                            leftIcon={
                              <Camera className="h-4 w-4" aria-hidden="true" />
                            }
                          >
                            {reopenPhotoPreview
                              ? "Change proof photo"
                              : "Attach new photo (reopens at once)"}
                          </Button>
                          {reopenPhotoPreview && (
                            <Button
                              variant="ghost"
                              onClick={() => {
                                setReopenPhotoFile(null);
                                setReopenPhotoPreview(null);
                                if (fileInputRef.current) {
                                  fileInputRef.current.value = "";
                                }
                              }}
                            >
                              Remove
                            </Button>
                          )}
                        </div>
                        {reopenPhotoError && (
                          <p className="text-sm font-medium text-status-red" role="alert">
                            {reopenPhotoError}
                          </p>
                        )}
                        {reopenPhotoPreview && (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            src={reopenPhotoPreview}
                            alt="Reopen evidence preview"
                            className="max-h-48 rounded-control border border-border object-contain"
                          />
                        )}
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <Button
                          variant="primary"
                          size="lg"
                          fullWidth
                          loading={verifySubmitting}
                          onClick={() => void handleVote(true)}
                          leftIcon={
                            <CheckCircle2
                              className="h-5 w-5"
                              aria-hidden="true"
                            />
                          }
                        >
                          Haan, kaam ho gaya
                        </Button>

                        <Button
                          variant="danger"
                          size="lg"
                          fullWidth
                          loading={verifySubmitting}
                          onClick={() => void handleVote(false)}
                          leftIcon={
                            <RotateCcw className="h-5 w-5" aria-hidden="true" />
                          }
                        >
                          Nahi, reopen karein
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              </Card>
            )}

            {/* Audit Event Log */}
            <Card title="Audit Log">
              <Timeline events={data.timeline} />
            </Card>
          </>
        )}
      </main>

      <footer className="border-t border-border bg-surface py-4">
        <div className="mx-auto flex w-full max-w-3xl flex-wrap items-center justify-between gap-2 px-4 text-sm text-muted sm:px-6">
          <span className="inline-flex items-center gap-1.5">
            <MapPin className="h-4 w-4" aria-hidden="true" />
            <span>Kanpur Civic Grievance Pilot</span>
          </span>
          <Link
            href="/"
            className="inline-flex min-h-[44px] items-center font-medium text-primary hover:underline"
          >
            File Another Grievance
          </Link>
        </div>
      </footer>
    </div>
  );
}
