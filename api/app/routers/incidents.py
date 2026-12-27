"""Incident management, escalation queue, and citizen verification endpoints."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import (
    AuthenticatedPrincipal,
    assert_officer_ward_access,
    require_citizen,
    require_staff,
)
from app.config import Settings, get_settings
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG
from app.domain.enums import (
    Category,
    FilingStatus,
    PhotoType,
    SlaBand,
    Urgency,
    UserRole,
    WorkflowStatus,
)
from app.domain.impact import compute_impact
from app.domain.sla import evaluate_sla
from app.domain.status_machine import InvalidStatusTransitionError
from app.domain.urgency import compute_urgency, detect_hazard
from app.errors import AppError
from app.models import (
    Complaint,
    FilingJob,
    Incident,
    Photo,
    StatusEvent,
    User,
    Verification,
    Ward,
)
from app.schemas import (
    AssignIncidentPayload,
    DetachComplaintPayload,
    DetachComplaintResponse,
    ImpactResponse,
    IncidentComplaintItem,
    IncidentDetailResponse,
    IncidentListItem,
    IncidentListResponse,
    IncidentMutationResponse,
    MergeIncidentsPayload,
    MergeIncidentsResponse,
    PhotoSummary,
    RejectIncidentPayload,
    SlaSummary,
    TimelineEventResponse,
    VerifyIncidentPayload,
    WardSummary,
)
from app.services.escalation import OPEN_BREACH_STATUSES
from app.services.media import read_and_store_upload
from app.services.wards import assign_ward_id_for_point
from app.services.workflow import apply_incident_transition

router = APIRouter(tags=["incidents"])


def _build_incident_list_item(session: Session, inc: Incident) -> IncidentListItem:
    citizen_ids = session.scalars(
        select(Complaint.citizen_id).where(Complaint.incident_id == inc.id)
    ).all()
    impact = compute_impact(citizen_ids)
    sla = evaluate_sla(
        created_at=inc.created_at,
        sla_hours=inc.sla_hours,
        status=WorkflowStatus(inc.status),
        resolved_at=inc.resolved_at,
        closed_at=inc.closed_at,
    )
    return IncidentListItem(
        id=inc.id,
        ward_id=inc.ward_id,
        category=Category(inc.category),
        urgency=Urgency(inc.urgency),
        status=WorkflowStatus(inc.status),
        version=inc.version,
        sla_hours=inc.sla_hours,
        sla_escalated=inc.sla_escalated,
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
        needs_review=inc.needs_review,
        assigned_officer_id=inc.assigned_officer_id,
        created_at=inc.created_at,
        resolved_at=inc.resolved_at,
        updated_at=inc.updated_at,
    )


def _lock_incident_with_version(
    session: Session,
    *,
    incident_id: uuid.UUID,
    expected_version: int,
    principal: AuthenticatedPrincipal,
) -> Incident:
    incident = session.scalar(
        select(Incident).where(Incident.id == incident_id).with_for_update()
    )
    if incident is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Incident not found",
        )
    assert_officer_ward_access(principal, incident)
    if incident.version != expected_version:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="VERSION_CONFLICT",
            message="Incident was modified concurrently; reload and retry with latest version",
            fields={"version": f"Expected version {incident.version}, got {expected_version}"},
        )
    return incident


@router.get("/incidents", response_model=IncidentListResponse)
def list_incidents(
    status_filter: WorkflowStatus | None = Query(default=None, alias="status"),
    category: Category | None = Query(default=None),
    urgency: Urgency | None = Query(default=None),
    ward_id: uuid.UUID | None = Query(default=None),
    sla_escalated: bool | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=DEFAULT_RULES_CONFIG.default_page_size,
        ge=1,
        le=DEFAULT_RULES_CONFIG.max_page_size,
    ),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> IncidentListResponse:
    """List incidents with filters and pagination (officers scoped to their ward)."""
    stmt = select(Incident)
    if principal.role == UserRole.OFFICER:
        if principal.ward_id is None:
            return IncidentListResponse(items=[], total=0, page=page, page_size=page_size)
        if ward_id is not None and ward_id != principal.ward_id:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="WARD_FORBIDDEN",
                message="Officers can only query their assigned ward",
                fields={"ward_id": "Not authorized for requested ward"},
            )
        stmt = stmt.where(Incident.ward_id == principal.ward_id)
    elif ward_id is not None:
        stmt = stmt.where(Incident.ward_id == ward_id)

    if status_filter is not None:
        stmt = stmt.where(Incident.status == status_filter.value)
    if category is not None:
        stmt = stmt.where(Incident.category == category.value)
    if urgency is not None:
        stmt = stmt.where(Incident.urgency == urgency.value)
    if sla_escalated is not None:
        stmt = stmt.where(Incident.sla_escalated == sla_escalated)
    if date_from is not None:
        stmt = stmt.where(Incident.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Incident.created_at <= date_to)

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(Incident.created_at.desc(), Incident.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return IncidentListResponse(
        items=[_build_incident_list_item(session, row) for row in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/escalations", response_model=list[IncidentListItem])
def escalation_queue(
    ward_id: uuid.UUID | None = Query(default=None),
    category: Category | None = Query(default=None),
    status_filter: WorkflowStatus | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> list[IncidentListItem]:
    """Return Amber and Red open incidents sorted worst SLA percentage first."""
    stmt = select(Incident).where(Incident.status.in_(OPEN_BREACH_STATUSES))
    if principal.role == UserRole.OFFICER:
        if principal.ward_id is None:
            return []
        if ward_id is not None and ward_id != principal.ward_id:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="WARD_FORBIDDEN",
                message="Officers can only access escalations in their assigned ward",
                fields={"ward_id": "Not authorized for requested ward"},
            )
        stmt = stmt.where(Incident.ward_id == principal.ward_id)
    elif ward_id is not None:
        stmt = stmt.where(Incident.ward_id == ward_id)

    if category is not None:
        stmt = stmt.where(Incident.category == category.value)
    if status_filter is not None:
        stmt = stmt.where(Incident.status == status_filter.value)
    if date_from is not None:
        stmt = stmt.where(Incident.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Incident.created_at <= date_to)

    rows = session.scalars(stmt).all()
    items = [_build_incident_list_item(session, row) for row in rows]
    at_risk_or_breached = [
        item
        for item in items
        if item.sla.band in {SlaBand.AMBER, SlaBand.RED}
    ]
    at_risk_or_breached.sort(
        key=lambda item: (-item.sla.percent, item.created_at)
    )
    return at_risk_or_breached


@router.get("/incidents/{incident_id}", response_model=IncidentDetailResponse)
def get_incident_detail(
    incident_id: uuid.UUID,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> IncidentDetailResponse:
    """Fetch detailed incident record including linked complaints (ward-scoped for officers)."""
    inc = session.get(Incident, incident_id)
    if inc is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Incident not found",
        )
    assert_officer_ward_access(principal, inc)

    base = _build_incident_list_item(session, inc)
    ward_summary: WardSummary | None = None
    if inc.ward_id is not None:
        ward = session.get(Ward, inc.ward_id)
        if ward is not None:
            ward_summary = WardSummary(
                id=ward.id, code=ward.code, name=ward.name, is_sample=ward.is_sample
            )

    anchor_row = session.execute(
        text(
            "SELECT ST_Y(anchor_point::geometry) AS lat, ST_X(anchor_point::geometry) AS lng "
            "FROM incidents WHERE id = :iid"
        ),
        {"iid": inc.id},
    ).first()
    anchor_lat = float(anchor_row[0]) if anchor_row else None
    anchor_lng = float(anchor_row[1]) if anchor_row else None

    photos = session.scalars(
        select(Photo).where(Photo.incident_id == inc.id).order_by(Photo.created_at.asc())
    ).all()
    events = session.scalars(
        select(StatusEvent)
        .where(StatusEvent.incident_id == inc.id)
        .order_by(StatusEvent.created_at.asc())
    ).all()

    complaint_rows = session.execute(
        text(
            """
            SELECT
                id,
                citizen_id,
                ST_Y(point::geometry) AS lat,
                ST_X(point::geometry) AS lng,
                gps_accuracy_m,
                text,
                status,
                filing_status,
                needs_review,
                tracking_token,
                created_at
            FROM complaints
            WHERE incident_id = :iid
            ORDER BY created_at ASC
            """
        ),
        {"iid": inc.id},
    ).all()

    complaints = [
        IncidentComplaintItem(
            id=row[0],
            citizen_id=row[1],
            lat=float(row[2]),
            lng=float(row[3]),
            gps_accuracy_m=float(row[4]) if row[4] is not None else None,
            text=row[5],
            status=WorkflowStatus(row[6]),
            filing_status=FilingStatus(row[7]),
            needs_review=bool(row[8]),
            tracking_token=row[9],
            created_at=row[10],
        )
        for row in complaint_rows
    ]

    return IncidentDetailResponse(
        **base.model_dump(),
        ward=ward_summary,
        anchor_lat=anchor_lat,
        anchor_lng=anchor_lng,
        rejection_reason=inc.rejection_reason,
        review_reason=inc.review_reason,
        related_incident_id=inc.related_incident_id,
        link_type=inc.link_type,
        resolve_attempt=inc.resolve_attempt,
        escalated_at=inc.escalated_at,
        escalation_count=inc.escalation_count,
        ai_summary_en=inc.ai_summary_en,
        ai_category=inc.ai_category,
        ai_confidence=inc.ai_confidence,
        closed_at=inc.closed_at,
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
        complaints=complaints,
    )


@router.post("/incidents/{incident_id}/assign", response_model=IncidentMutationResponse)
def assign_incident(
    incident_id: uuid.UUID,
    payload: AssignIncidentPayload,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> IncidentMutationResponse:
    """Assign an incident to an officer with optimistic version locking."""
    incident = _lock_incident_with_version(
        session,
        incident_id=incident_id,
        expected_version=payload.version,
        principal=principal,
    )

    target_officer_id = payload.officer_id or principal.user_id
    if principal.role == UserRole.OFFICER and target_officer_id != principal.user_id:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
            message="Officers may only assign incidents to themselves",
            fields={"officer_id": "Cannot assign to another officer"},
        )

    assignee = session.get(User, target_officer_id)
    if assignee is None or assignee.role not in {UserRole.OFFICER.value, UserRole.ADMIN.value}:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_ASSIGNEE",
            message="Assigned user must be an active officer or admin",
            fields={"officer_id": "Invalid officer_id"},
        )

    try:
        apply_incident_transition(
            session,
            incident=incident,
            target_status=WorkflowStatus.ASSIGNED,
            actor_id=principal.user_id,
        )
    except InvalidStatusTransitionError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="INVALID_STATUS_TRANSITION",
            message=str(exc),
        ) from exc

    incident.assigned_officer_id = target_officer_id
    incident.version += 1
    session.commit()

    return IncidentMutationResponse(
        id=incident.id,
        status=WorkflowStatus(incident.status),
        version=incident.version,
        assigned_officer_id=incident.assigned_officer_id,
        resolve_attempt=incident.resolve_attempt,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        rejection_reason=incident.rejection_reason,
    )


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentMutationResponse)
async def resolve_incident(
    incident_id: uuid.UUID,
    version: int = Form(..., ge=1),
    note: str | None = Form(default=None),
    photo: UploadFile = File(...),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IncidentMutationResponse:
    """Resolve an incident (after-photo required) and transition to pending verification."""
    incident = _lock_incident_with_version(
        session,
        incident_id=incident_id,
        expected_version=version,
        principal=principal,
    )

    stored_photo_name = await read_and_store_upload(photo, upload_dir=settings.upload_dir)

    try:
        res = apply_incident_transition(
            session,
            incident=incident,
            target_status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
            actor_id=principal.user_id,
            reason=note.strip() if note else None,
        )
    except InvalidStatusTransitionError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="INVALID_STATUS_TRANSITION",
            message=str(exc),
        ) from exc

    session.add(
        Photo(
            id=uuid.uuid4(),
            incident_id=incident.id,
            complaint_id=None,
            photo_type=PhotoType.AFTER.value,
            storage_path=stored_photo_name,
            uploaded_by_id=principal.user_id,
            created_at=res.transitioned_at,
        )
    )
    incident.version += 1
    session.commit()

    return IncidentMutationResponse(
        id=incident.id,
        status=WorkflowStatus(incident.status),
        version=incident.version,
        assigned_officer_id=incident.assigned_officer_id,
        resolve_attempt=incident.resolve_attempt,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        rejection_reason=incident.rejection_reason,
    )


@router.post("/incidents/{incident_id}/reject", response_model=IncidentMutationResponse)
def reject_incident(
    incident_id: uuid.UUID,
    payload: RejectIncidentPayload,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> IncidentMutationResponse:
    """Reject an incident with a required reason."""
    incident = _lock_incident_with_version(
        session,
        incident_id=incident_id,
        expected_version=payload.version,
        principal=principal,
    )

    try:
        apply_incident_transition(
            session,
            incident=incident,
            target_status=WorkflowStatus.REJECTED,
            actor_id=principal.user_id,
            reason=payload.reason,
        )
    except InvalidStatusTransitionError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_STATUS_TRANSITION",
            message=str(exc),
            fields={"reason": "Non-empty reason required for valid REJECTED transition"},
        ) from exc

    incident.version += 1
    session.commit()

    return IncidentMutationResponse(
        id=incident.id,
        status=WorkflowStatus(incident.status),
        version=incident.version,
        assigned_officer_id=incident.assigned_officer_id,
        resolve_attempt=incident.resolve_attempt,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        rejection_reason=incident.rejection_reason,
    )


@router.post("/incidents/{incident_id}/verify", response_model=IncidentMutationResponse)
async def verify_incident_fix(
    incident_id: uuid.UUID,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_citizen),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IncidentMutationResponse:
    """Citizen verifies or rejects a resolved incident fix for the current resolve attempt.

    Accepts either application/json (VerifyIncidentPayload) or multipart/form-data
    with fields `verified` (bool), optional `comment` (str), and optional `photo` (file).
    """
    content_type = request.headers.get("content-type", "").lower()
    uploaded_photo: UploadFile | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_verified = str(form.get("verified", "")).strip().lower()
        if raw_verified not in {"true", "false", "1", "0"}:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="VALIDATION_ERROR",
                message="verified boolean is required",
                fields={"verified": "Must be true or false"},
            )
        verified_flag = raw_verified in {"true", "1"}
        raw_comment = form.get("comment")
        comment_text = str(raw_comment).strip() if raw_comment else None
        maybe_file = form.get("photo")
        if hasattr(maybe_file, "read") and getattr(maybe_file, "filename", None):
            uploaded_photo = maybe_file  # type: ignore[assignment]
    else:
        try:
            body = await request.json()
            parsed = VerifyIncidentPayload.model_validate(body)
        except (ValueError, ValidationError) as exc:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="VALIDATION_ERROR",
                message="Invalid verification payload",
                fields={"body": "Expected JSON {verified, comment}"},
            ) from exc
        verified_flag = parsed.verified
        comment_text = parsed.comment.strip() if parsed.comment else None

    incident = session.scalar(
        select(Incident).where(Incident.id == incident_id).with_for_update()
    )
    if incident is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Incident not found",
        )

    citizen_complaint = session.scalar(
        select(Complaint).where(
            Complaint.incident_id == incident.id,
            Complaint.citizen_id == principal.user_id,
        )
    )
    if citizen_complaint is None:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
            message="Only citizens who reported this incident can verify its resolution",
        )

    if incident.status != WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="NOT_PENDING_VERIFICATION",
            message="Verification window is closed or incident status has changed",
        )

    now_utc = datetime.now(UTC)
    if incident.resolved_at is not None and (
        now_utc - incident.resolved_at
        >= timedelta(hours=DEFAULT_RULES_CONFIG.verification_auto_close_hours)
    ):
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="VERIFICATION_WINDOW_CLOSED",
            message="The 72-hour verification window has closed",
        )

    existing_vote = session.scalar(
        select(Verification.id).where(
            Verification.incident_id == incident.id,
            Verification.citizen_id == principal.user_id,
            Verification.resolve_attempt == incident.resolve_attempt,
        )
    )
    if existing_vote is not None:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="ALREADY_VERIFIED",
            message="You have already voted for this resolve attempt",
        )

    stored_photo_name: str | None = None
    if uploaded_photo is not None:
        stored_photo_name = await read_and_store_upload(
            uploaded_photo, upload_dir=settings.upload_dir
        )

    session.add(
        Verification(
            id=uuid.uuid4(),
            incident_id=incident.id,
            citizen_id=principal.user_id,
            resolve_attempt=incident.resolve_attempt,
            verified=verified_flag,
            comment=comment_text,
            created_at=now_utc,
        )
    )
    if stored_photo_name is not None:
        session.add(
            Photo(
                id=uuid.uuid4(),
                incident_id=incident.id,
                complaint_id=citizen_complaint.id,
                photo_type=PhotoType.BEFORE.value,
                storage_path=stored_photo_name,
                uploaded_by_id=principal.user_id,
                created_at=now_utc,
            )
        )

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="ALREADY_VERIFIED",
            message="You have already voted for this resolve attempt",
        ) from exc

    distinct_reporters = (
        session.scalar(
            select(func.count(func.distinct(Complaint.citizen_id))).where(
                Complaint.incident_id == incident.id
            )
        )
        or 1
    )
    attempt_votes = session.scalars(
        select(Verification).where(
            Verification.incident_id == incident.id,
            Verification.resolve_attempt == incident.resolve_attempt,
        )
    ).all()
    confirm_votes = sum(1 for v in attempt_votes if v.verified)
    reject_votes = sum(1 for v in attempt_votes if not v.verified)

    should_reopen = (not verified_flag) and (
        stored_photo_name is not None
        or distinct_reporters <= 1
        or reject_votes >= DEFAULT_RULES_CONFIG.verification_rejects_required_without_photo
    )
    should_close_verified = (
        verified_flag
        and reject_votes == 0
        and (distinct_reporters <= 1 or confirm_votes >= distinct_reporters)
    )

    if should_reopen:
        try:
            apply_incident_transition(
                session,
                incident=incident,
                target_status=WorkflowStatus.REOPENED,
                actor_id=principal.user_id,
                reason=comment_text or "Citizen reported issue not fixed",
                clock=lambda: now_utc,
            )
        except InvalidStatusTransitionError as exc:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="INVALID_STATUS_TRANSITION",
                message=str(exc),
            ) from exc
    elif should_close_verified:
        try:
            apply_incident_transition(
                session,
                incident=incident,
                target_status=WorkflowStatus.VERIFIED_CLOSED,
                actor_id=principal.user_id,
                reason=comment_text or "Verified fixed by citizen",
                clock=lambda: now_utc,
            )
        except InvalidStatusTransitionError as exc:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="INVALID_STATUS_TRANSITION",
                message=str(exc),
            ) from exc
    else:
        incident.updated_at = now_utc

    incident.version += 1
    session.commit()

    return IncidentMutationResponse(
        id=incident.id,
        status=WorkflowStatus(incident.status),
        version=incident.version,
        assigned_officer_id=incident.assigned_officer_id,
        resolve_attempt=incident.resolve_attempt,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        rejection_reason=incident.rejection_reason,
    )


def _recompute_incident_urgency(session: Session, incident: Incident) -> str:
    """Recompute rule-based urgency across remaining complaints on an incident."""
    coords = session.execute(
        text(
            "SELECT ST_Y(anchor_point::geometry), ST_X(anchor_point::geometry) "
            "FROM incidents WHERE id = :iid"
        ),
        {"iid": incident.id},
    ).first()
    near_poi = False
    if coords:
        near_poi = (
            session.execute(
                text(
                    "SELECT 1 FROM pois WHERE ST_DWithin("
                    "location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :r) LIMIT 1"
                ),
                {
                    "lat": float(coords[0]),
                    "lon": float(coords[1]),
                    "r": DEFAULT_RULES_CONFIG.poi_proximity_radius_m,
                },
            ).first()
            is not None
        )
    texts = session.scalars(
        select(Complaint.text).where(Complaint.incident_id == incident.id)
    ).all()
    has_hazard = any(detect_hazard(t) for t in texts)
    return compute_urgency(
        category=Category(incident.category),
        near_hospital_or_school=near_poi,
        has_hazard=has_hazard,
    ).value


@router.post("/incidents/{incident_id}/detach", response_model=DetachComplaintResponse)
def detach_complaint_from_incident(
    incident_id: uuid.UUID,
    payload: DetachComplaintPayload,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> DetachComplaintResponse:
    """Split a wrongly clustered complaint into its own new incident with full audit."""
    source_incident = _lock_incident_with_version(
        session,
        incident_id=incident_id,
        expected_version=payload.version,
        principal=principal,
    )
    complaint = session.get(Complaint, payload.complaint_id)
    if complaint is None or complaint.incident_id != source_incident.id:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="COMPLAINT_NOT_FOUND",
            message="Complaint does not belong to this incident",
        )

    total_complaints = (
        session.scalar(
            select(func.count())
            .select_from(Complaint)
            .where(Complaint.incident_id == source_incident.id)
        )
        or 0
    )
    if total_complaints <= 1:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="CANNOT_DETACH_LAST_COMPLAINT",
            message="Cannot detach the only complaint linked to an incident",
        )

    pt_row = session.execute(
        text(
            "SELECT ST_Y(point::geometry), ST_X(point::geometry) FROM complaints WHERE id = :cid"
        ),
        {"cid": complaint.id},
    ).first()
    lat = float(pt_row[0]) if pt_row else 0.0
    lng = float(pt_row[1]) if pt_row else 0.0
    new_ward_id = assign_ward_id_for_point(session, lat=lat, lon=lng)

    near_poi = (
        session.execute(
            text(
                "SELECT 1 FROM pois WHERE ST_DWithin("
                "location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :r) LIMIT 1"
            ),
            {"lat": lat, "lon": lng, "r": DEFAULT_RULES_CONFIG.poi_proximity_radius_m},
        ).first()
        is not None
    )
    cat = Category(source_incident.category)
    new_urgency = compute_urgency(
        category=cat,
        near_hospital_or_school=near_poi,
        has_hazard=detect_hazard(complaint.text),
    )

    now_utc = datetime.now(UTC)
    new_incident = Incident(
        id=uuid.uuid4(),
        ward_id=new_ward_id,
        anchor_point=f"SRID=4326;POINT({lng} {lat})",
        category=cat.value,
        urgency=new_urgency.value,
        status=WorkflowStatus.SUBMITTED.value,
        needs_review=False,
        related_incident_id=source_incident.id,
        link_type="detached_from",
        resolve_attempt=0,
        sla_hours=DEFAULT_RULES_CONFIG.sla_hours_for(cat),
        sla_escalated=False,
        version=1,
        created_at=complaint.created_at,
        updated_at=now_utc,
    )
    session.add(new_incident)
    session.flush()

    complaint.incident_id = new_incident.id
    complaint.status = WorkflowStatus.SUBMITTED.value
    for photo in session.scalars(
        select(Photo).where(Photo.complaint_id == complaint.id)
    ).all():
        photo.incident_id = new_incident.id
    for job in session.scalars(
        select(FilingJob).where(FilingJob.complaint_id == complaint.id)
    ).all():
        job.incident_id = new_incident.id
    session.flush()

    source_incident.urgency = _recompute_incident_urgency(session, source_incident)
    source_incident.version += 1
    source_incident.updated_at = now_utc

    reason_cleaned = payload.reason.strip()
    session.add(
        StatusEvent(
            id=uuid.uuid4(),
            incident_id=source_incident.id,
            actor_id=principal.user_id,
            from_status=source_incident.status,
            to_status=source_incident.status,
            reason=f"Detached complaint {complaint.id} -> {new_incident.id}: {reason_cleaned}",
            metadata_json={
                "action": "detach",
                "complaint_id": str(complaint.id),
                "new_incident_id": str(new_incident.id),
            },
            created_at=now_utc,
        )
    )
    session.add(
        StatusEvent(
            id=uuid.uuid4(),
            incident_id=new_incident.id,
            actor_id=principal.user_id,
            from_status=None,
            to_status=WorkflowStatus.SUBMITTED.value,
            reason=f"Created by detaching from {source_incident.id}: {reason_cleaned}",
            metadata_json={
                "action": "detach_create",
                "source_incident_id": str(source_incident.id),
                "complaint_id": str(complaint.id),
            },
            created_at=now_utc,
        )
    )
    session.commit()

    return DetachComplaintResponse(
        source_incident_id=source_incident.id,
        source_version=source_incident.version,
        new_incident_id=new_incident.id,
        complaint_id=complaint.id,
    )


@router.post("/incidents/merge", response_model=MergeIncidentsResponse)
def merge_incidents(
    payload: MergeIncidentsPayload,
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> MergeIncidentsResponse:
    """Merge source_incident into target_incident with optimistic locking & full audit."""
    if payload.source_incident_id == payload.target_incident_id:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="SAME_INCIDENT",
            message="Source and target incidents must be different",
        )

    # Lock in deterministic UUID order to prevent deadlocks
    ordered_ids = sorted([payload.source_incident_id, payload.target_incident_id])
    locked = {
        inc.id: inc
        for inc in session.scalars(
            select(Incident).where(Incident.id.in_(ordered_ids)).with_for_update()
        ).all()
    }
    source = locked.get(payload.source_incident_id)
    target = locked.get(payload.target_incident_id)
    if source is None or target is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INCIDENT_NOT_FOUND",
            message="Source or target incident not found",
        )

    assert_officer_ward_access(principal, source)
    assert_officer_ward_access(principal, target)

    if source.version != payload.source_version or target.version != payload.target_version:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="VERSION_CONFLICT",
            message="Incident version changed concurrently; refresh and retry",
        )

    terminal = {
        WorkflowStatus.VERIFIED_CLOSED.value,
        WorkflowStatus.UNVERIFIED_CLOSED.value,
        WorkflowStatus.REJECTED.value,
    }
    if source.status in terminal or target.status in terminal:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            code="CANNOT_MERGE_CLOSED",
            message="Cannot merge closed or rejected incidents",
        )

    now_utc = datetime.now(UTC)
    source_complaints = session.scalars(
        select(Complaint).where(Complaint.incident_id == source.id)
    ).all()
    for c in source_complaints:
        c.incident_id = target.id
        c.status = target.status

    for p in session.scalars(select(Photo).where(Photo.incident_id == source.id)).all():
        p.incident_id = target.id
    for j in session.scalars(
        select(FilingJob).where(FilingJob.incident_id == source.id)
    ).all():
        j.incident_id = target.id
    session.flush()

    order = DEFAULT_RULES_CONFIG.urgency_order
    if order.index(Urgency(source.urgency)) > order.index(Urgency(target.urgency)):
        target.urgency = source.urgency
    target.version += 1
    target.updated_at = now_utc

    reason_cleaned = payload.reason.strip()
    merge_reason = f"Merged into incident {target.id}: {reason_cleaned}"
    apply_incident_transition(
        session,
        incident=source,
        target_status=WorkflowStatus.REJECTED,
        actor_id=principal.user_id,
        reason=merge_reason,
        clock=lambda: now_utc,
    )
    source.version += 1

    session.add(
        StatusEvent(
            id=uuid.uuid4(),
            incident_id=target.id,
            actor_id=principal.user_id,
            from_status=target.status,
            to_status=target.status,
            reason=(
                f"Merged {len(source_complaints)} complaint(s) "
                f"from {source.id}: {reason_cleaned}"
            ),
            metadata_json={
                "action": "merge_target",
                "source_incident_id": str(source.id),
                "moved_complaints": len(source_complaints),
            },
            created_at=now_utc,
        )
    )
    session.commit()

    return MergeIncidentsResponse(
        source_incident_id=source.id,
        target_incident_id=target.id,
        target_version=target.version,
        moved_complaints_count=len(source_complaints),
    )
