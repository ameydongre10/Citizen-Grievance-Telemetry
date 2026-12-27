"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  Columns2,
  Copy,
  Eye,
  Landmark,
  LogOut,
  Play,
  RefreshCw,
  RotateCcw,
  Send,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  FilingStatusBadge,
  Input,
  Modal,
  Skeleton,
  StatusBadge,
  Toast,
  formatIstTimestamp,
} from "@/components/ui";
import {
  ApiClientError,
  fetchFilingJobs,
  fetchJobScreenshotBlobUrl,
  officerLogin,
  retryFilingJob,
  runFilingJobNow,
  saveManualReference,
  syncGovBridge,
} from "@/lib/api";
import type { FilingJobItem } from "@/lib/types";

const STAFF_TOKEN_STORAGE = "kanpur_staff_token_v1";

export default function GovBridgePage() {
  const [token, setToken] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  const [jobs, setJobs] = useState<FilingJobItem[]>([]);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [jobsError, setJobsError] = useState<string | null>(null);
  const [splitDemoView, setSplitDemoView] = useState(false);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const [manualRefs, setManualRefs] = useState<Record<string, string>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const [modalShotUrl, setModalShotUrl] = useState<string | null>(null);
  const [modalJobLabel, setModalJobLabel] = useState<string>("");
  const [splitShotUrl, setSplitShotUrl] = useState<string | null>(null);

  const refreshJobs = useCallback(async (authTok: string) => {
    setLoadingJobs(true);
    setJobsError(null);
    try {
      const list = await fetchFilingJobs(authTok);
      setJobs(list);
      const firstWithShot = list.find((j) => j.has_screenshot);
      if (firstWithShot) {
        try {
          const url = await fetchJobScreenshotBlobUrl(firstWithShot.id, authTok);
          setSplitShotUrl((prev) => {
            if (prev) URL.revokeObjectURL(prev);
            return url;
          });
        } catch {
          // Non-fatal
        }
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        setToken(null);
        try {
          window.sessionStorage.removeItem(STAFF_TOKEN_STORAGE);
        } catch {
          // Ignore
        }
      } else if (err instanceof ApiClientError) {
        setJobsError(err.message);
      } else {
        setJobsError("Could not load filing jobs.");
      }
    } finally {
      setLoadingJobs(false);
    }
  }, []);

  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = window.sessionStorage.getItem(STAFF_TOKEN_STORAGE);
    } catch {
      saved = null;
    }
    if (!saved) return;
    queueMicrotask(() => {
      setToken(saved);
      void refreshJobs(saved);
    });
  }, [refreshJobs]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setLoginLoading(true);
    setLoginError(null);
    try {
      const res = await officerLogin(email, password);
      setToken(res.access_token);
      try {
        window.sessionStorage.setItem(STAFF_TOKEN_STORAGE, res.access_token);
      } catch {
        // Ignore storage error
      }
      await refreshJobs(res.access_token);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setLoginError(err.message);
      } else {
        setLoginError("Unable to sign in.");
      }
    } finally {
      setLoginLoading(false);
    }
  };

  const handleLogout = () => {
    setToken(null);
    setJobs([]);
    try {
      window.sessionStorage.removeItem(STAFF_TOKEN_STORAGE);
    } catch {
      // Ignore
    }
  };

  const handleRunJob = async (jobId: string) => {
    if (!token) return;
    setBusyJobId(jobId);
    setToastMsg(null);
    try {
      const updated = await runFilingJobNow(jobId, token);
      setToastMsg(
        updated.external_reference
          ? `Filed with reference ${updated.external_reference}`
          : `Job updated to ${updated.status}`
      );
      await refreshJobs(token);
    } catch (err) {
      setJobsError(
        err instanceof ApiClientError ? err.message : "Failed to run job"
      );
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRetryJob = async (jobId: string) => {
    if (!token) return;
    setBusyJobId(jobId);
    try {
      await retryFilingJob(jobId, token);
      setToastMsg("Job re-queued for filing.");
      await refreshJobs(token);
    } catch (err) {
      setJobsError(
        err instanceof ApiClientError ? err.message : "Failed to retry job"
      );
    } finally {
      setBusyJobId(null);
    }
  };

  const handleSaveManualRef = async (jobId: string) => {
    if (!token) return;
    const refVal = (manualRefs[jobId] ?? "").trim();
    if (!refVal) return;
    setBusyJobId(jobId);
    try {
      const updated = await saveManualReference(jobId, refVal, token);
      setToastMsg(`Saved official reference ${updated.external_reference}`);
      await refreshJobs(token);
    } catch (err) {
      setJobsError(
        err instanceof ApiClientError ? err.message : "Failed to save reference"
      );
    } finally {
      setBusyJobId(null);
    }
  };

  const handleSyncAll = async () => {
    if (!token) return;
    setSyncing(true);
    setToastMsg(null);
    try {
      const res = await syncGovBridge(token);
      setToastMsg(
        `Synced ${res.checked_count} portal ticket(s); ${res.moved_to_verification_count} moved to pending verification.`
      );
      await refreshJobs(token);
    } catch (err) {
      setJobsError(
        err instanceof ApiClientError ? err.message : "Status sync failed"
      );
    } finally {
      setSyncing(false);
    }
  };

  const handleOpenScreenshot = async (job: FilingJobItem) => {
    if (!token) return;
    try {
      const url = await fetchJobScreenshotBlobUrl(job.id, token);
      setModalShotUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return url;
      });
      setModalJobLabel(
        job.external_reference
          ? `Screenshot · ${job.external_reference}`
          : `Failure Screenshot · ${job.id.slice(0, 8)}`
      );
    } catch (err) {
      setJobsError(
        err instanceof ApiClientError
          ? err.message
          : "Could not load screenshot"
      );
    }
  };

  return (
    <div className="min-h-screen bg-background text-text">
      <header className="bg-navy text-surface border-b border-border">
        <div className="mx-auto flex min-h-[64px] w-full max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Landmark className="h-6 w-6 shrink-0" aria-hidden="true" />
            <div>
              <h1 className="text-xl font-semibold">Government Portal Bridge</h1>
              <p className="text-sm text-surface">
                Filing queue, Playwright automation monitor, and manual-assisted handoff
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/"
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-control border border-surface px-3 py-2 text-sm font-medium text-surface hover:bg-primary"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>Citizen Form</span>
            </Link>
            {token && (
              <Button variant="secondary" onClick={handleLogout} leftIcon={<LogOut className="h-4 w-4" aria-hidden="true" />}>
                Sign Out
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {!token ? (
          <div className="mx-auto max-w-md">
            <Card
              title="Officer / Admin Sign In"
              subtitle="Sign in with your municipal officer or admin credentials."
            >
              <form onSubmit={handleLogin} className="space-y-4">
                <Input
                  label="Email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="officer1@kanpur-sample.local"
                  required
                />
                <Input
                  label="Password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                {loginError && (
                  <ErrorState title="Sign-in Failed" message={loginError} />
                )}
                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  fullWidth
                  loading={loginLoading}
                >
                  Sign In to Gov Bridge
                </Button>
              </form>
            </Card>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="secondary"
                  loading={loadingJobs}
                  onClick={() => void refreshJobs(token)}
                  leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
                >
                  Refresh Jobs
                </Button>
                <Button
                  variant="primary"
                  loading={syncing}
                  onClick={() => void handleSyncAll()}
                  leftIcon={<Send className="h-4 w-4" aria-hidden="true" />}
                >
                  Sync Portal Statuses
                </Button>
              </div>

              <Button
                variant={splitDemoView ? "primary" : "secondary"}
                onClick={() => setSplitDemoView((v) => !v)}
                leftIcon={<Columns2 className="h-4 w-4" aria-hidden="true" />}
              >
                {splitDemoView
                  ? "Hide Stage Demo Split View"
                  : "Stage Demo Split View"}
              </Button>
            </div>

            {toastMsg && (
              <Toast
                tone="info"
                title={toastMsg}
                onDismiss={() => setToastMsg(null)}
              />
            )}

            {jobsError && (
              <ErrorState
                title="Bridge Error"
                message={jobsError}
                onRetry={() => void refreshJobs(token)}
              />
            )}

            <div
              className={
                splitDemoView
                  ? "grid grid-cols-1 gap-6 lg:grid-cols-2"
                  : "space-y-4"
              }
            >
              {/* Left Column: Filing Jobs */}
              <div className="space-y-4">
                {loadingJobs && jobs.length === 0 ? (
                  <div className="space-y-3" aria-busy="true">
                    <Skeleton className="h-32 w-full" />
                    <Skeleton className="h-32 w-full" />
                  </div>
                ) : jobs.length === 0 ? (
                  <EmptyState
                    title="No filing jobs yet"
                    description="Filing jobs appear here automatically as citizen complaints are submitted."
                  />
                ) : (
                  jobs.map((job) => (
                    <Card
                      key={job.id}
                      title={`${job.category} · ${job.adapter_name}`}
                      subtitle={`Complaint ${job.complaint_id.slice(0, 8)} · Updated ${formatIstTimestamp(job.updated_at)} IST`}
                      headerAction={<FilingStatusBadge status={job.status} />}
                    >
                      <div className="space-y-3 text-sm">
                        <div className="flex flex-wrap items-center gap-3 tabular-nums">
                          <span>
                            Attempts: <strong>{job.attempt_count} / 3</strong>
                          </span>
                          {job.external_reference && (
                            <StatusBadge
                              tone="green"
                              label={`Ref: ${job.external_reference}`}
                            />
                          )}
                          {job.portal_status && (
                            <StatusBadge
                              tone="info"
                              label={`Portal: ${job.portal_status}`}
                            />
                          )}
                        </div>

                        {job.last_error && (
                          <ErrorState
                            title="Last Automation Error"
                            message={job.last_error}
                          />
                        )}

                        {job.manual_payload?.copy_text && (
                          <div className="space-y-2 rounded-control border border-border bg-background p-3">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-text">
                                Manual Portal Copy Text
                              </span>
                              <Button
                                variant="secondary"
                                onClick={async () => {
                                  await navigator.clipboard.writeText(
                                    job.manual_payload?.copy_text ?? ""
                                  );
                                  setCopiedId(job.id);
                                  window.setTimeout(
                                    () => setCopiedId(null),
                                    2000
                                  );
                                }}
                                leftIcon={
                                  copiedId === job.id ? (
                                    <Check className="h-4 w-4" aria-hidden="true" />
                                  ) : (
                                    <Copy className="h-4 w-4" aria-hidden="true" />
                                  )
                                }
                              >
                                {copiedId === job.id ? "Copied" : "Copy Text"}
                              </Button>
                            </div>
                            <pre className="whitespace-pre-wrap font-mono text-sm text-text">
                              {job.manual_payload.copy_text}
                            </pre>
                          </div>
                        )}

                        {job.status === "NEEDS_HUMAN" && (
                          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                            <div className="flex-1">
                              <Input
                                label="Paste Official Portal Reference"
                                placeholder="e.g. KMC-2026-8810"
                                value={manualRefs[job.id] ?? ""}
                                onChange={(e) =>
                                  setManualRefs((prev) => ({
                                    ...prev,
                                    [job.id]: e.target.value,
                                  }))
                                }
                              />
                            </div>
                            <Button
                              variant="primary"
                              loading={busyJobId === job.id}
                              disabled={!(manualRefs[job.id] ?? "").trim()}
                              onClick={() => void handleSaveManualRef(job.id)}
                            >
                              Save Reference
                            </Button>
                          </div>
                        )}

                        <div className="flex flex-wrap gap-2 pt-1">
                          {job.status !== "FILED" && (
                            <Button
                              variant="primary"
                              loading={busyJobId === job.id}
                              onClick={() => void handleRunJob(job.id)}
                              leftIcon={
                                <Play className="h-4 w-4" aria-hidden="true" />
                              }
                            >
                              Run Now
                            </Button>
                          )}

                          {(job.status === "FAILED" ||
                            job.status === "NEEDS_HUMAN") && (
                            <Button
                              variant="secondary"
                              loading={busyJobId === job.id}
                              onClick={() => void handleRetryJob(job.id)}
                              leftIcon={
                                <RotateCcw
                                  className="h-4 w-4"
                                  aria-hidden="true"
                                />
                              }
                            >
                              Retry
                            </Button>
                          )}

                          {job.has_screenshot && (
                            <Button
                              variant="secondary"
                              onClick={() => void handleOpenScreenshot(job)}
                              leftIcon={
                                <Eye className="h-4 w-4" aria-hidden="true" />
                              }
                            >
                              View Screenshot
                            </Button>
                          )}
                        </div>
                      </div>
                    </Card>
                  ))
                )}
              </div>

              {/* Right Column: Stage Demo Split View */}
              {splitDemoView && (
                <div className="space-y-4">
                  <Card
                    title="Stage Demo Split View · Live /mock-portal"
                    subtitle="Watch Playwright-automated submissions or test manual demo transitions side-by-side."
                  >
                    <div className="space-y-4">
                      <iframe
                        src="/mock-portal"
                        title="Demo Grievance Portal Split View"
                        className="h-[520px] w-full rounded-control border border-border bg-surface"
                      />
                      {splitShotUrl && (
                        <div className="space-y-2">
                          <p className="text-sm font-semibold text-text">
                            Latest Captured Playwright Screenshot
                          </p>
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={splitShotUrl}
                            alt="Latest Playwright bridge capture"
                            className="w-full rounded-control border border-border object-contain"
                          />
                        </div>
                      )}
                    </div>
                  </Card>
                </div>
              )}
            </div>
          </>
        )}
      </main>

      <Modal
        open={Boolean(modalShotUrl)}
        onClose={() => {
          if (modalShotUrl) URL.revokeObjectURL(modalShotUrl);
          setModalShotUrl(null);
        }}
        title={modalJobLabel || "Playwright Screenshot"}
      >
        {modalShotUrl && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={modalShotUrl}
            alt={modalJobLabel}
            className="max-h-[70vh] w-full rounded-control border border-border object-contain"
          />
        )}
      </Modal>
    </div>
  );
}
