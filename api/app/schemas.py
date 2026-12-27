"""Pydantic request and response schemas for Phase 3 REST endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.domain.enums import Category, FilingStatus, SlaBand, Urgency, WorkflowStatus


class OtpRequestPayload(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class OtpRequestResponse(BaseModel):
    status: str
    phone: str
    expires_in_seconds: int
    demo_mode: bool


class OtpVerifyPayload(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    code: str = Field(min_length=4, max_length=12)


class OfficerLoginPayload(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=255)


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    role: str
    ward_id: uuid.UUID | None = None
    department: str | None = None


class WardSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    is_sample: bool


class WardLookupResponse(BaseModel):
    assigned: bool
    ward: WardSummary | None = None


class SlaSummary(BaseModel):
    elapsed_seconds: float
    allowed_seconds: float
    percent: float
    band: SlaBand
    auto_escalated: bool
    is_clock_stopped: bool


class ImpactResponse(BaseModel):
    distinct_citizens: int
    score: int
    is_hotspot: bool


class PhotoSummary(BaseModel):
    id: uuid.UUID
    photo_type: str
    created_at: datetime


class TimelineEventResponse(BaseModel):
    id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class ComplaintCreateResponse(BaseModel):
    complaint_id: uuid.UUID
    incident_id: uuid.UUID
    tracking_token: str
    status: WorkflowStatus
    filing_status: FilingStatus
    category: Category
    urgency: Urgency
    ward_id: uuid.UUID | None
    needs_review: bool
    idempotent_replay: bool
    ai_used: bool
    ai_summary_en: str | None = None
    created_at: datetime


class VerificationSummary(BaseModel):
    confirm_count: int
    reject_count: int
    distinct_reporters: int
    required_rejects_without_photo: int
    window_ends_at: datetime | None = None
    viewer_is_reporter: bool | None = None
    viewer_already_voted: bool | None = None


class TrackingResponse(BaseModel):
    tracking_token: str
    complaint_text: str
    filing_status: FilingStatus
    external_reference: str | None = None
    filing_last_error: str | None = None
    incident_id: uuid.UUID
    category: Category
    urgency: Urgency
    status: WorkflowStatus
    rejection_reason: str | None = None
    resolve_attempt: int
    ward: WardSummary | None
    sla: SlaSummary
    impact: ImpactResponse
    verification_summary: VerificationSummary
    photos: list[PhotoSummary]
    timeline: list[TimelineEventResponse]
    created_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None


class IncidentListItem(BaseModel):
    id: uuid.UUID
    ward_id: uuid.UUID | None
    category: Category
    urgency: Urgency
    status: WorkflowStatus
    version: int
    sla_hours: int
    sla_escalated: bool
    sla: SlaSummary
    impact: ImpactResponse
    needs_review: bool
    assigned_officer_id: uuid.UUID | None
    created_at: datetime
    resolved_at: datetime | None
    updated_at: datetime


class IncidentListResponse(BaseModel):
    items: list[IncidentListItem]
    total: int
    page: int
    page_size: int


class IncidentComplaintItem(BaseModel):
    id: uuid.UUID
    citizen_id: uuid.UUID
    lat: float
    lng: float
    gps_accuracy_m: float | None
    text: str
    status: WorkflowStatus
    filing_status: FilingStatus
    needs_review: bool
    tracking_token: str
    created_at: datetime


class IncidentDetailResponse(IncidentListItem):
    ward: WardSummary | None
    anchor_lat: float | None = None
    anchor_lng: float | None = None
    rejection_reason: str | None
    review_reason: str | None
    related_incident_id: uuid.UUID | None
    link_type: str | None
    resolve_attempt: int
    escalated_at: datetime | None
    escalation_count: int
    ai_summary_en: str | None
    ai_category: str | None
    ai_confidence: float | None
    closed_at: datetime | None
    photos: list[PhotoSummary]
    timeline: list[TimelineEventResponse]
    complaints: list[IncidentComplaintItem] = []


class AssignIncidentPayload(BaseModel):
    version: int = Field(ge=1)
    officer_id: uuid.UUID | None = None


class RejectIncidentPayload(BaseModel):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class VerifyIncidentPayload(BaseModel):
    verified: bool
    comment: str | None = Field(default=None, max_length=1000)


class IncidentMutationResponse(BaseModel):
    id: uuid.UUID
    status: WorkflowStatus
    version: int
    assigned_officer_id: uuid.UUID | None = None
    resolve_attempt: int
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    rejection_reason: str | None = None


class WardLeaderboardEntry(BaseModel):
    ward: WardSummary
    rank: int | None = None
    total_items: int
    score: float | None
    display_label: str
    speed_score: float | None
    sla_compliance_score: float | None
    verification_pass_rate_score: float | None
    fake_closures: int
    false_closure_rate: float | None = None
    penalty_points: float
    missing_factors: list[str]


class DashboardSummaryResponse(BaseModel):
    open_count: int
    at_risk_count: int
    breached_count: int
    fake_closures_count: int
    generated_at_utc: datetime


class MapIncidentPin(BaseModel):
    id: uuid.UUID
    lat: float
    lng: float
    category: Category
    urgency: Urgency
    status: WorkflowStatus
    sla_band: SlaBand
    sla_percent: float
    distinct_citizens: int
    is_hotspot: bool
    ward_id: uuid.UUID | None
    created_at: datetime


class DashboardMapResponse(BaseModel):
    pins: list[MapIncidentPin]
    total_in_bounds: int
    truncated: bool
    generated_at_utc: datetime


class DetachComplaintPayload(BaseModel):
    complaint_id: uuid.UUID
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class DetachComplaintResponse(BaseModel):
    source_incident_id: uuid.UUID
    source_version: int
    new_incident_id: uuid.UUID
    complaint_id: uuid.UUID


class MergeIncidentsPayload(BaseModel):
    source_incident_id: uuid.UUID
    target_incident_id: uuid.UUID
    source_version: int = Field(ge=1)
    target_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)


class MergeIncidentsResponse(BaseModel):
    source_incident_id: uuid.UUID
    target_incident_id: uuid.UUID
    target_version: int
    moved_complaints_count: int


class MockPortalSubmissionCreate(BaseModel):
    complaint_id: uuid.UUID
    category: Category
    ward_name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    location_text: str = Field(min_length=1, max_length=120)


class MockPortalStatusUpdate(BaseModel):
    portal_status: str = Field(pattern="^(SUBMITTED|IN_PROGRESS|RESOLVED)$")


class MockPortalSubmissionResponse(BaseModel):
    id: uuid.UUID
    reference_number: str
    complaint_id: uuid.UUID
    category: str
    ward_name: str
    description: str
    location_text: str
    portal_status: str
    created_at: datetime
    updated_at: datetime


class FilingJobResponse(BaseModel):
    id: uuid.UUID
    complaint_id: uuid.UUID
    incident_id: uuid.UUID
    status: FilingStatus
    adapter_name: str
    external_reference: str | None
    attempt_count: int
    last_error: str | None
    has_screenshot: bool
    manual_payload: dict[str, object] | None
    portal_status: str | None
    next_retry_at: datetime | None
    last_synced_at: datetime | None
    category: Category
    incident_status: WorkflowStatus
    ward_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ManualReferencePayload(BaseModel):
    external_reference: str = Field(min_length=1, max_length=128)


class BridgeSyncResponse(BaseModel):
    checked_count: int
    moved_to_verification_count: int


class DemoAdvanceClockPayload(BaseModel):
    hours: float = Field(gt=0, le=720)


class DemoAdvanceClockResponse(BaseModel):
    shifted_hours: float
    escalated_count: int
    auto_closed_count: int


class DemoResetResponse(BaseModel):
    status: str
    message: str
