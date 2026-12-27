"""Citizen complaint creation and privacy-safe tracking endpoints."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthenticatedPrincipal, get_optional_principal, require_citizen
from app.config import Settings, get_settings
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG
from app.domain.enums import Category, FilingStatus, PhotoType, Urgency, WorkflowStatus
from app.domain.impact import compute_impact
from app.domain.sla import evaluate_sla
from app.errors import AppError
from app.models import (
    Complaint,
    FilingJob,
    Incident,
    Photo,
    StatusEvent,
    Verification,
    Ward,
)
from app.rate_limit import enforce_ip_rate_limit, enforce_phone_rate_limit
from app.routers.wards import validate_city_coordinates
from app.schemas import (
    ComplaintCreateResponse,
    ImpactResponse,
    PhotoSummary,
    SlaSummary,
    TimelineEventResponse,
    TrackingResponse,
    VerificationSummary,
    WardSummary,
)
from app.services.ai_triage import GeminiModelClient, triage_complaint_text
from app.services.intake import submit_complaint_in_transaction
from app.services.media import read_and_store_upload, resolve_writable_upload_dir

router = APIRouter(tags=["complaints"])


def get_gemini_client() -> GeminiModelClient | None:
    """Dependency hook allowing tests to override the Gemini client."""
    return None


@router.post(
    "/complaints",
    response_model=ComplaintCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_complaint(
    request: Request,
    category: Category = Form(...),
    lat: float = Form(...),
    lng: float = Form(...),
    gps_accuracy_m: float | None = Form(default=None),
    text: str = Form(default=""),
    idempotency_key: str = Form(..., min_length=1, max_length=128),
    photo: UploadFile | None = File(default=None),
    principal: AuthenticatedPrincipal = Depends(require_citizen),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    gemini_client: GeminiModelClient | None = Depends(get_gemini_client),
) -> ComplaintCreateResponse:
    """Submit a citizen grievance with optional photo, Gemini triage, and clustering."""
    enforce_ip_rate_limit(request, scope="create_complaint")
    if principal.phone:
        enforce_phone_rate_limit(principal.phone, scope="create_complaint")

    cleaned_key = idempotency_key.strip()
    if not cleaned_key:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_IDEMPOTENCY_KEY",
            message="idempotency_key must not be blank",
            fields={"idempotency_key": "Provide a non-empty idempotency key"},
        )

    existing_complaint = session.scalar(
        select(Complaint).where(Complaint.idempotency_key == cleaned_key)
    )
    if existing_complaint is not None:
        if existing_complaint.citizen_id != principal.user_id:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency key belongs to a different reporter",
                fields={"idempotency_key": "Use a unique idempotency key per request"},
            )
        existing_incident = session.get(Incident, existing_complaint.incident_id)
        if existing_incident is None:
            raise AppError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="INTERNAL_ERROR",
                message="Complaint references missing incident",
            )
        return ComplaintCreateResponse(
            complaint_id=existing_complaint.id,
            incident_id=existing_incident.id,
            tracking_token=existing_complaint.tracking_token,
            status=WorkflowStatus(existing_incident.status),
            filing_status=FilingStatus(existing_complaint.filing_status),
            category=Category(existing_incident.category),
            urgency=Urgency(existing_incident.urgency),
            ward_id=existing_incident.ward_id,
            needs_review=existing_complaint.needs_review,
            idempotent_replay=True,
            ai_used=existing_incident.ai_summary_en is not None,
            ai_summary_en=existing_incident.ai_summary_en,
            created_at=existing_complaint.created_at,
        )

    cleaned_text = text.strip()
    has_photo = photo is not None and bool(photo.filename)
    if not cleaned_text and not has_photo:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_COMPLAINT",
            message="Provide complaint description text or attach a photo",
            fields={"text": "Text or photo is required", "photo": "Text or photo is required"},
        )

    if len(cleaned_text) > DEFAULT_RULES_CONFIG.max_complaint_text_chars:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="TEXT_TOO_LONG",
            message=(
                f"Complaint text exceeds {DEFAULT_RULES_CONFIG.max_complaint_text_chars} characters"
            ),
            fields={
                "text": (
                    f"Maximum {DEFAULT_RULES_CONFIG.max_complaint_text_chars} characters allowed"
                )
            },
        )

    if gps_accuracy_m is not None and gps_accuracy_m < 0:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_GPS_ACCURACY",
            message="gps_accuracy_m must be non-negative",
            fields={"gps_accuracy_m": "Must be >= 0"},
        )

    validate_city_coordinates(lat, lng)

    stored_photo_name: str | None = None
    if has_photo and photo is not None:
        stored_photo_name = await read_and_store_upload(
            photo, upload_dir=settings.upload_dir
        )

    triage = triage_complaint_text(
        complaint_text=cleaned_text,
        user_category=category,
        settings=settings,
        client=gemini_client,
    )

    intake = submit_complaint_in_transaction(
        session,
        citizen_id=principal.user_id,
        category=category,
        lat=lat,
        lon=lng,
        gps_accuracy_m=gps_accuracy_m,
        complaint_text=cleaned_text,
        idempotency_key=cleaned_key,
        ai_hazard=triage.hazard,
        ai_category=triage.category,
        ai_summary_en=triage.summary_en,
        ai_confidence=triage.confidence,
    )

    if stored_photo_name is not None:
        session.add(
            Photo(
                id=uuid.uuid4(),
                incident_id=intake.incident.id,
                complaint_id=intake.complaint.id,
                photo_type=PhotoType.BEFORE.value,
                storage_path=stored_photo_name,
                uploaded_by_id=principal.user_id,
                created_at=intake.complaint.created_at,
            )
        )

    session.commit()

    return ComplaintCreateResponse(
        complaint_id=intake.complaint.id,
        incident_id=intake.incident.id,
        tracking_token=intake.complaint.tracking_token,
        status=WorkflowStatus(intake.incident.status),
        filing_status=FilingStatus(intake.complaint.filing_status),
        category=Category(intake.incident.category),
        urgency=Urgency(intake.incident.urgency),
        ward_id=intake.incident.ward_id,
        needs_review=intake.complaint.needs_review,
        idempotent_replay=not intake.created,
        ai_used=triage.used_ai,
        ai_summary_en=intake.incident.ai_summary_en,
        created_at=intake.complaint.created_at,
    )


_EXT_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


@router.get("/photos/{photo_id}")
def get_photo(
    photo_id: uuid.UUID,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve a sanitized uploaded before/after photo by ID."""
    photo = session.get(Photo, photo_id)
    if photo is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="PHOTO_NOT_FOUND",
            message="Photo not found",
        )
    upload_root = resolve_writable_upload_dir(settings.upload_dir)
    target_path = (upload_root / photo.storage_path).resolve()
    if not str(target_path).startswith(str(upload_root)) or not target_path.is_file():
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="PHOTO_NOT_FOUND",
            message="Photo file is unavailable",
        )
    media_type = _EXT_MEDIA_TYPES.get(target_path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        path=target_path,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "Cross-Origin-Resource-Policy": "cross-origin",
        },
    )


@router.get("/track/{token}", response_model=TrackingResponse)
def track_by_token(
    token: str,
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    session: Session = Depends(get_db),
) -> TrackingResponse:
    """Return privacy-safe incident status, SLA, impact, photos, and timeline by token."""
    complaint = session.scalar(
        select(Complaint).where(Complaint.tracking_token == token)
    )
    if complaint is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="TRACKING_TOKEN_NOT_FOUND",
            message="No grievance found for this tracking token",
            fields={"token": "Unknown tracking token"},
        )

    incident = session.get(Incident, complaint.incident_id)
    if incident is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Incident not found",
        )

    ward_summary: WardSummary | None = None
    if incident.ward_id is not None:
        ward = session.get(Ward, incident.ward_id)
        if ward is not None:
            ward_summary = WardSummary(
                id=ward.id, code=ward.code, name=ward.name, is_sample=ward.is_sample
            )

    citizen_ids = session.scalars(
        select(Complaint.citizen_id).where(Complaint.incident_id == incident.id)
    ).all()
    distinct_citizen_set = set(citizen_ids)
    impact = compute_impact(citizen_ids)

    sla = evaluate_sla(
        created_at=incident.created_at,
        sla_hours=incident.sla_hours,
        status=WorkflowStatus(incident.status),
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
    )

    latest_job = session.scalar(
        select(FilingJob)
        .where(FilingJob.complaint_id == complaint.id)
        .order_by(FilingJob.updated_at.desc())
    )
    external_reference = (
        latest_job.external_reference.strip()
        if latest_job and latest_job.external_reference and latest_job.external_reference.strip()
        else None
    )
    filing_status = FilingStatus(
        latest_job.status if latest_job else complaint.filing_status
    )
    if filing_status == FilingStatus.FILED and external_reference is None:
        # Never present "FILED" without an official portal reference number
        filing_status = FilingStatus.FAILED

    attempt_verifications = (
        session.scalars(
            select(Verification).where(
                Verification.incident_id == incident.id,
                Verification.resolve_attempt == incident.resolve_attempt,
            )
        ).all()
        if incident.resolve_attempt > 0
        else []
    )
    confirm_count = sum(1 for v in attempt_verifications if v.verified)
    reject_count = sum(1 for v in attempt_verifications if not v.verified)
    distinct_reporters = len(distinct_citizen_set)
    required_rejects = (
        1
        if distinct_reporters <= 1
        else DEFAULT_RULES_CONFIG.verification_rejects_required_without_photo
    )
    window_ends_at = (
        incident.resolved_at
        + timedelta(hours=DEFAULT_RULES_CONFIG.verification_auto_close_hours)
        if incident.status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value
        and incident.resolved_at is not None
        else None
    )
    viewer_is_reporter = (
        principal.user_id in distinct_citizen_set if principal is not None else None
    )
    viewer_already_voted = (
        any(v.citizen_id == principal.user_id for v in attempt_verifications)
        if principal is not None
        else None
    )

    photos = session.scalars(
        select(Photo)
        .where(Photo.incident_id == incident.id)
        .order_by(Photo.created_at.asc())
    ).all()

    events = session.scalars(
        select(StatusEvent)
        .where(StatusEvent.incident_id == incident.id)
        .order_by(StatusEvent.created_at.asc())
    ).all()

    return TrackingResponse(
        tracking_token=complaint.tracking_token,
        complaint_text=complaint.text,
        filing_status=filing_status,
        external_reference=external_reference,
        filing_last_error=latest_job.last_error if latest_job else None,
        incident_id=incident.id,
        category=Category(incident.category),
        urgency=Urgency(incident.urgency),
        status=WorkflowStatus(incident.status),
        rejection_reason=incident.rejection_reason,
        resolve_attempt=incident.resolve_attempt,
        ward=ward_summary,
        sla=SlaSummary(
            elapsed_seconds=sla.elapsed_seconds,
            allowed_seconds=sla.allowed_seconds,
            percent=sla.percent,
            band=sla.band,
            auto_escalated=sla.auto_escalated,
            is_clock_stopped=sla.is_clock_stopped,
        ),
        impact=ImpactResponse(
            distinct_citizens=impact.distinct_citizens,
            score=impact.score,
            is_hotspot=impact.is_hotspot,
        ),
        verification_summary=VerificationSummary(
            confirm_count=confirm_count,
            reject_count=reject_count,
            distinct_reporters=distinct_reporters,
            required_rejects_without_photo=required_rejects,
            window_ends_at=window_ends_at,
            viewer_is_reporter=viewer_is_reporter,
            viewer_already_voted=viewer_already_voted,
        ),
        photos=[
            PhotoSummary(id=p.id, photo_type=p.photo_type, created_at=p.created_at)
            for p in photos
        ],
        timeline=[
            TimelineEventResponse(
                id=e.id,
                from_status=e.from_status,
                to_status=e.to_status,
                reason=e.reason,
                created_at=e.created_at,
            )
            for e in events
        ],
        created_at=incident.created_at,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
    )
