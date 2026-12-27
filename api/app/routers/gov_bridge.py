"""Officer & Admin Government Bridge queue, retry, manual entry, and sync endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthenticatedPrincipal, assert_officer_ward_access, require_staff
from app.config import Settings, get_settings
from app.db import get_db
from app.domain.enums import Category, FilingStatus, UserRole, WorkflowStatus
from app.errors import AppError
from app.models import Complaint, FilingJob, Incident
from app.schemas import (
    BridgeSyncResponse,
    FilingJobResponse,
    ManualReferencePayload,
)
from app.services.bridge_worker import process_next_filing_job, run_status_sync_sweep
from app.services.media import resolve_writable_upload_dir
from app.services.portal_adapter import ManualAssistedAdapter

router = APIRouter(prefix="/gov-bridge", tags=["gov-bridge"])


def _to_job_response(job: FilingJob, incident: Incident) -> FilingJobResponse:
    return FilingJobResponse(
        id=job.id,
        complaint_id=job.complaint_id,
        incident_id=job.incident_id,
        status=FilingStatus(job.status),
        adapter_name=job.adapter_name,
        external_reference=job.external_reference,
        attempt_count=job.attempt_count,
        last_error=job.last_error,
        has_screenshot=bool(job.screenshot_path),
        manual_payload=job.manual_payload,
        portal_status=job.portal_status,
        next_retry_at=job.next_retry_at,
        last_synced_at=job.last_synced_at,
        category=Category(incident.category),
        incident_status=WorkflowStatus(incident.status),
        ward_id=incident.ward_id,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _load_job_with_access(
    session: Session, job_id: uuid.UUID, principal: AuthenticatedPrincipal
) -> tuple[FilingJob, Incident]:
    job = session.get(FilingJob, job_id)
    if job is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="FILING_JOB_NOT_FOUND",
            message="Filing job not found",
        )
    incident = session.get(Incident, job.incident_id)
    if incident is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Incident not found",
        )
    assert_officer_ward_access(principal, incident)
    return job, incident


@router.get("/jobs", response_model=list[FilingJobResponse])
def list_filing_jobs(
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> list[FilingJobResponse]:
    """List government portal filing jobs scoped to officer's ward (all for admin)."""
    stmt = select(FilingJob, Incident).join(
        Incident, FilingJob.incident_id == Incident.id
    )
    if principal.role == UserRole.OFFICER:
        if principal.ward_id is None:
            return []
        stmt = stmt.where(Incident.ward_id == principal.ward_id)

    rows = session.execute(
        stmt.order_by(FilingJob.created_at.desc()).limit(100)
    ).all()
    return [_to_job_response(job, inc) for job, inc in rows]


@router.post("/jobs/{job_id}/retry", response_model=FilingJobResponse)
def retry_filing_job(
    job_id: uuid.UUID,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> FilingJobResponse:
    """Re-queue a failed or NEEDS_HUMAN filing job for background retry."""
    job, incident = _load_job_with_access(session, job_id, principal)
    job.status = FilingStatus.QUEUED.value
    job.attempt_count = 0
    job.next_retry_at = None
    job.last_error = None
    job.updated_at = datetime.now(UTC)

    complaint = session.get(Complaint, job.complaint_id)
    if complaint is not None:
        complaint.filing_status = FilingStatus.QUEUED.value

    session.commit()
    return _to_job_response(job, incident)


@router.post("/jobs/{job_id}/run", response_model=FilingJobResponse)
def run_filing_job_now(
    job_id: uuid.UUID,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FilingJobResponse:
    """Execute one filing job immediately using the configured PortalAdapter."""
    job, incident = _load_job_with_access(session, job_id, principal)
    if job.status in {FilingStatus.FAILED.value, FilingStatus.NOT_STARTED.value}:
        job.status = FilingStatus.QUEUED.value
        job.next_retry_at = None
        session.flush()

    updated = process_next_filing_job(
        session, job_id=job.id, settings=settings
    )
    session.commit()
    target = updated or job
    return _to_job_response(target, incident)


@router.post("/jobs/{job_id}/manual-reference", response_model=FilingJobResponse)
def set_manual_reference(
    job_id: uuid.UUID,
    payload: ManualReferencePayload,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> FilingJobResponse:
    """Record an official portal reference pasted by an officer for ManualAssistedAdapter."""
    job, incident = _load_job_with_access(session, job_id, principal)
    cleaned = payload.external_reference.strip()
    if not cleaned:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_REFERENCE",
            message="Official reference number cannot be blank",
            fields={"external_reference": "Enter the official portal reference"},
        )

    now = datetime.now(UTC)
    job.external_reference = cleaned
    job.status = FilingStatus.FILED.value
    job.portal_status = "SUBMITTED"
    job.last_error = None
    job.next_retry_at = None
    job.updated_at = now
    if job.manual_payload is None:
        job.manual_payload = ManualAssistedAdapter().submit(
            # Populate minimal payload metadata if absent
            type(
                "_Ctx",
                (),
                {
                    "complaint_id": job.complaint_id,
                    "category": incident.category,
                    "ward_name": str(incident.ward_id or "Unassigned"),
                    "description": "",
                    "lat": 0.0,
                    "lng": 0.0,
                },
            )()
        ).manual_payload

    complaint = session.get(Complaint, job.complaint_id)
    if complaint is not None:
        complaint.filing_status = FilingStatus.FILED.value

    session.commit()
    return _to_job_response(job, incident)


@router.post("/sync", response_model=BridgeSyncResponse)
def trigger_status_sync(
    _principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BridgeSyncResponse:
    """Run portal status synchronization sweep across FILED jobs."""
    res = run_status_sync_sweep(session, settings=settings)
    session.commit()
    return BridgeSyncResponse(
        checked_count=res.checked_count,
        moved_to_verification_count=res.moved_to_verification_count,
    )


@router.get("/screenshots/{job_id}")
def get_job_screenshot(
    job_id: uuid.UUID,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve captured Playwright screenshot for a filing job."""
    job, _incident = _load_job_with_access(session, job_id, principal)
    if not job.screenshot_path:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SCREENSHOT_NOT_FOUND",
            message="No screenshot recorded for this job",
        )

    bridge_root = (resolve_writable_upload_dir(settings.upload_dir) / "bridge").resolve()
    target = (bridge_root / job.screenshot_path).resolve()
    if not str(target).startswith(str(bridge_root)) or not target.is_file():
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="SCREENSHOT_NOT_FOUND",
            message="Screenshot file not found",
        )

    return FileResponse(path=target, media_type="image/png")
