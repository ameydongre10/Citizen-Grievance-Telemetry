"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  Search,
  Send,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Select,
  Skeleton,
  StatusBadge,
} from "@/components/ui";
import {
  ApiClientError,
  createMockSubmission,
  searchMockSubmissions,
  updateMockSubmissionStatus,
} from "@/lib/api";
import type { MockPortalSubmission } from "@/lib/types";

const DEMO_ENABLED = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

async function loadSubmissionsList(
  query?: string
): Promise<{ items: MockPortalSubmission[]; error: string | null }> {
  try {
    const items = await searchMockSubmissions(query);
    return { items, error: null };
  } catch (err) {
    if (err instanceof ApiClientError) {
      return { items: [], error: err.message };
    }
    return { items: [], error: "Unable to reach Demo Grievance Portal API" };
  }
}

export default function MockPortalPage() {
  const [complaintId, setComplaintId] = useState("");
  const [category, setCategory] = useState("pothole");
  const [wardName, setWardName] = useState("");
  const [locationText, setLocationText] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [createdSubmission, setCreatedSubmission] =
    useState<MockPortalSubmission | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [loadingList, setLoadingList] = useState(true);
  const [searching, setSearching] = useState(false);
  const [submissions, setSubmissions] = useState<MockPortalSubmission[]>([]);
  const [searchResult, setSearchResult] =
    useState<MockPortalSubmission | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  useEffect(() => {
    if (!DEMO_ENABLED) return;
    let active = true;
    void loadSubmissionsList().then((res) => {
      if (!active) return;
      setSubmissions(res.items);
      if (res.error) setStatusError(res.error);
      setLoadingList(false);
    });
    return () => {
      active = false;
    };
  }, []);

  if (!DEMO_ENABLED) {
    return (
      <main className="mx-auto max-w-2xl px-4 py-10">
        <EmptyState
          title="Demo Grievance Portal Disabled"
          description="This fictional portal is only active when DEMO_MODE=true in non-production environments."
          icon={<AlertTriangle className="h-6 w-6" aria-hidden="true" />}
        />
      </main>
    );
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createMockSubmission({
        complaint_id: complaintId.trim(),
        category,
        ward_name: wardName.trim(),
        location_text: locationText.trim(),
        description: description.trim(),
      });
      setCreatedSubmission(created);
      setSearchResult(created);
      const list = await loadSubmissionsList();
      setSubmissions(list.items);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSubmitError(err.message);
      } else {
        setSubmitError("Failed to submit to Demo Grievance Portal");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSearch = async () => {
    setSearching(true);
    setStatusError(null);
    const res = await loadSubmissionsList(searchQuery.trim() || undefined);
    if (res.error) {
      setStatusError(res.error);
    } else {
      setSearchResult(res.items[0] ?? null);
      if (!searchQuery.trim()) {
        setSubmissions(res.items);
      }
    }
    setSearching(false);
  };

  const handleFlipStatus = async (
    refNum: string,
    nextStatus: "SUBMITTED" | "IN_PROGRESS" | "RESOLVED"
  ) => {
    try {
      const updated = await updateMockSubmissionStatus(refNum, nextStatus);
      if (searchResult?.reference_number === refNum) {
        setSearchResult(updated);
      }
      setSubmissions((prev) =>
        prev.map((item) =>
          item.reference_number === refNum ? updated : item
        )
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        setStatusError(err.message);
      }
    }
  };

  return (
    <div className="min-h-screen bg-background text-text">
      {/* Permanent DEMO Banner */}
      <div
        role="banner"
        className="border-b border-status-amber bg-status-amber px-4 py-2 text-center text-sm font-semibold text-surface"
      >
        DEMO — Fictional Demo Grievance Portal (Training & Automation Testing Only · Not a Real Government Site)
      </div>

      <header className="bg-navy text-surface border-b border-border">
        <div className="mx-auto flex min-h-[64px] w-full max-w-5xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <ClipboardList className="h-6 w-6 shrink-0" aria-hidden="true" />
            <div>
              <h1 className="text-xl font-semibold">Demo Grievance Portal</h1>
              <p className="text-sm text-surface">
                Fictional Municipal Intake Simulator · DEMO Prefix References
              </p>
            </div>
          </div>
          <StatusBadge tone="amber" label="DEMO MODE" />
        </div>
      </header>

      <main className="mx-auto grid w-full max-w-5xl grid-cols-1 gap-6 px-4 py-6 sm:px-6 lg:grid-cols-2">
        <Card
          title="File Grievance (Demo Form)"
          subtitle="Automated Playwright bridge fills these fields during DEMO_MODE."
        >
          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              id="mock-complaint-id"
              name="complaint_id"
              label="Correlation Complaint ID (UUID)"
              placeholder="e.g. 550e8400-e29b-41d4-a716-446655440000"
              value={complaintId}
              onChange={(e) => setComplaintId(e.target.value)}
              required
            />

            <Select
              id="mock-category"
              name="category"
              label="Category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              options={[
                { value: "garbage", label: "Garbage" },
                { value: "water_sewage", label: "Water & Sewage" },
                { value: "pothole", label: "Pothole" },
                { value: "streetlight", label: "Streetlight" },
                { value: "other", label: "Other" },
              ]}
            />

            <Input
              id="mock-ward"
              name="ward_name"
              label="Ward Name"
              placeholder="SAMPLE Ward 1"
              value={wardName}
              onChange={(e) => setWardName(e.target.value)}
              required
            />

            <Input
              id="mock-location"
              name="location_text"
              label="Coordinates"
              placeholder="26.461000, 80.321000"
              value={locationText}
              onChange={(e) => setLocationText(e.target.value)}
              required
            />

            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="mock-description"
                className="text-sm font-medium text-text"
              >
                Description
              </label>
              <textarea
                id="mock-description"
                name="description"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
                className="w-full rounded-control border border-border bg-surface p-3 text-base text-text focus-visible:outline-2 focus-visible:outline-primary"
              />
            </div>

            {submitError && (
              <ErrorState title="Submission Error" message={submitError} />
            )}

            <Button
              id="mock-submit-btn"
              type="submit"
              variant="primary"
              size="lg"
              fullWidth
              loading={submitting}
              leftIcon={<Send className="h-4 w-4" aria-hidden="true" />}
            >
              Submit to Demo Portal
            </Button>

            {createdSubmission && (
              <div className="rounded-control border border-status-green bg-background p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-status-green">
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  <span>Demo Reference Generated</span>
                </div>
                <p
                  id="mock-ref-output"
                  className="mt-1 font-mono text-xl font-semibold text-text tabular-nums"
                >
                  {createdSubmission.reference_number}
                </p>
              </div>
            )}
          </form>
        </Card>

        <Card
          title="Demo Status Lookup"
          subtitle="Search by DEMO- reference or Complaint ID, and simulate status transitions."
        >
          <div className="space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
              <div className="flex-1">
                <Input
                  id="mock-status-search"
                  label="Reference or Complaint ID"
                  placeholder="DEMO-2026-... or UUID"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
              </div>
              <Button
                id="mock-status-search-btn"
                variant="secondary"
                loading={searching}
                onClick={handleSearch}
                leftIcon={<Search className="h-4 w-4" aria-hidden="true" />}
              >
                Lookup
              </Button>
            </div>

            {statusError && (
              <ErrorState title="Portal Lookup Error" message={statusError} />
            )}

            {searchResult && (
              <div
                id="mock-status-result"
                className="space-y-3 rounded-control border border-border bg-background p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    id="mock-status-ref"
                    className="font-mono text-base font-semibold text-text tabular-nums"
                  >
                    {searchResult.reference_number}
                  </span>
                  <span
                    id="mock-status-value"
                    className="rounded-control border border-status-info bg-surface px-2.5 py-1 text-sm font-semibold text-status-info"
                  >
                    {searchResult.portal_status}
                  </span>
                </div>
                <p className="text-sm text-muted">
                  Complaint ID:{" "}
                  <span className="font-mono">{searchResult.complaint_id}</span>
                </p>
                <p className="text-sm text-text">{searchResult.description}</p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button
                    variant="secondary"
                    onClick={() =>
                      void handleFlipStatus(
                        searchResult.reference_number,
                        "IN_PROGRESS"
                      )
                    }
                  >
                    Mark IN_PROGRESS
                  </Button>
                  <Button
                    variant="primary"
                    onClick={() =>
                      void handleFlipStatus(
                        searchResult.reference_number,
                        "RESOLVED"
                      )
                    }
                  >
                    Mark RESOLVED
                  </Button>
                </div>
              </div>
            )}

            <div className="space-y-2 border-t border-border pt-4">
              <p className="text-sm font-semibold text-text">
                Recent Demo Tickets ({submissions.length})
              </p>
              {loadingList ? (
                <div className="space-y-2" aria-busy="true">
                  <Skeleton className="h-14 w-full" />
                  <Skeleton className="h-14 w-full" />
                </div>
              ) : submissions.length === 0 ? (
                <p className="text-sm text-muted">No demo submissions yet.</p>
              ) : (
                <ul className="space-y-2">
                  {submissions.slice(0, 5).map((item) => (
                    <li
                      key={item.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border bg-surface p-3 text-sm"
                    >
                      <div>
                        <p className="font-mono font-semibold text-text">
                          {item.reference_number}
                        </p>
                        <p className="text-muted">
                          {item.category} · {item.ward_name}
                        </p>
                      </div>
                      <StatusBadge
                        tone={
                          item.portal_status === "RESOLVED"
                            ? "green"
                            : item.portal_status === "IN_PROGRESS"
                              ? "amber"
                              : "info"
                        }
                        label={item.portal_status}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>
      </main>
    </div>
  );
}
