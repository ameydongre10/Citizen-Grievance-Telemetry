"use client";

import { useState, type ChangeEvent, type FormEvent } from "react";
import { Upload } from "lucide-react";
import { Button, Input, Modal, Toast } from "@/components/ui";
import { ApiClientError, rejectIncident, resolveIncident } from "@/lib/api";
import { shortUuid } from "./dashboardHelpers";

export interface IncidentActionTarget {
  id: string;
  version: number;
}

export interface IncidentActionModalsProps {
  token: string;
  resolveTarget: IncidentActionTarget | null;
  rejectTarget: IncidentActionTarget | null;
  onClose: () => void;
  onSuccess: (message: string) => void;
  onUnauthorized: () => void;
}

export function IncidentActionModals({
  token,
  resolveTarget,
  rejectTarget,
  onClose,
  onSuccess,
  onUnauthorized,
}: IncidentActionModalsProps) {
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const resetAndClose = () => {
    setPhotoFile(null);
    setRejectReason("");
    setErrorMsg(null);
    onClose();
  };

  const handlePhotoChange = (e: ChangeEvent<HTMLInputElement>) => {
    setErrorMsg(null);
    const file = e.target.files?.[0] ?? null;
    setPhotoFile(file);
  };

  const handleResolveSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!resolveTarget || !photoFile) {
      setErrorMsg("An after-repair photo is required to mark an incident resolved.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await resolveIncident(resolveTarget.id, resolveTarget.version, photoFile, token);
      resetAndClose();
      onSuccess(
        `Incident #${shortUuid(resolveTarget.id)} marked resolved (pending citizen verification).`
      );
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setErrorMsg(
        err instanceof ApiClientError
          ? err.message
          : "Could not mark incident resolved."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleRejectSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = rejectReason.trim();
    if (!rejectTarget || !cleaned) {
      setErrorMsg("A clear rejection reason is required.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await rejectIncident(rejectTarget.id, rejectTarget.version, cleaned, token);
      resetAndClose();
      onSuccess(`Incident #${shortUuid(rejectTarget.id)} rejected with audit reason.`);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Could not reject incident."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <Modal
        open={resolveTarget !== null}
        onClose={resetAndClose}
        title={
          resolveTarget
            ? `Resolve Incident #${shortUuid(resolveTarget.id)}`
            : "Resolve Incident"
        }
        description="Upload an after-repair photo. This moves the incident to Awaiting Verification and stops the SLA clock while citizens audit the fix."
      >
        <form onSubmit={handleResolveSubmit} className="space-y-4">
          {errorMsg && <Toast tone="error" title="Cannot resolve" message={errorMsg} />}
          <div>
            <label
              htmlFor="resolve-after-photo"
              className="block text-sm font-medium text-text"
            >
              After-repair photo (JPEG, PNG, or WebP, max 8 MB)
            </label>
            <label
              htmlFor="resolve-after-photo"
              className="mt-2 flex min-h-[44px] cursor-pointer items-center justify-center gap-2 rounded-control border border-dashed border-border bg-background px-4 py-3 text-sm font-medium text-text hover:border-primary"
            >
              <Upload className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>{photoFile ? photoFile.name : "Choose after-repair photo"}</span>
            </label>
            <input
              id="resolve-after-photo"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={handlePhotoChange}
              className="sr-only"
            />
          </div>

          <div className="flex flex-wrap justify-end gap-3 pt-2">
            <Button type="button" variant="secondary" onClick={resetAndClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={submitting}
              disabled={!photoFile || submitting}
            >
              Submit Repair &amp; Resolve
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={rejectTarget !== null}
        onClose={resetAndClose}
        title={
          rejectTarget
            ? `Reject Incident #${shortUuid(rejectTarget.id)}`
            : "Reject Incident"
        }
        description="Rejection closes the incident with a mandatory audit reason visible on citizen tracking."
      >
        <form onSubmit={handleRejectSubmit} className="space-y-4">
          {errorMsg && <Toast tone="error" title="Cannot reject" message={errorMsg} />}
          <Input
            id="reject-incident-reason"
            label="Rejection reason"
            placeholder="e.g., Duplicate of resolved drain work or out of municipal jurisdiction"
            value={rejectReason}
            onChange={(e) => {
              setErrorMsg(null);
              setRejectReason(e.target.value);
            }}
            required
          />
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            <Button type="button" variant="secondary" onClick={resetAndClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="danger"
              loading={submitting}
              disabled={!rejectReason.trim() || submitting}
            >
              Confirm Reject
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
