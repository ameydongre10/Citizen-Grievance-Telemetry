"""SQLAlchemy ORM models for the civic grievance domain (Phase 2)."""

import uuid
from datetime import UTC, datetime

from geoalchemy2 import Geography, Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.domain.enums import (
    Category,
    FilingStatus,
    PhotoType,
    PoiType,
    Urgency,
    UserRole,
    WorkflowStatus,
)


def utc_now() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def _sql_in(values: list[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


ROLE_VALUES = _sql_in([r.value for r in UserRole])
POI_VALUES = _sql_in([p.value for p in PoiType])
CATEGORY_VALUES = _sql_in([c.value for c in Category])
URGENCY_VALUES = _sql_in([u.value for u in Urgency])
WORKFLOW_VALUES = _sql_in([s.value for s in WorkflowStatus])
FILING_VALUES = _sql_in([f.value for f in FilingStatus])
PHOTO_VALUES = _sql_in([t.value for t in PhotoType])


class Ward(Base):
    """Municipal ward boundary polygon (PostGIS MULTIPOLYGON, EPSG:4326)."""

    __tablename__ = "wards"
    __table_args__ = (
        Index("ix_wards_boundary_gist", "boundary", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    boundary: Mapped[object] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class User(Base):
    """Platform user: citizen, municipal officer (with ward & department), or admin."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({ROLE_VALUES})", name="ck_users_role_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ward_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wards.id", ondelete="SET NULL"), nullable=True
    )
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Poi(Base):
    """Sensitive point of interest (hospital or school) for proximity urgency boosts."""

    __tablename__ = "pois"
    __table_args__ = (
        CheckConstraint(f"poi_type IN ({POI_VALUES})", name="ck_pois_type_valid"),
        UniqueConstraint("name", "poi_type", name="uq_pois_name_type"),
        Index("ix_pois_location_gist", "location", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    poi_type: Mapped[str] = mapped_column(String(32), nullable=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    location: Mapped[object] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Incident(Base):
    """Master civic incident clustering one or more citizen complaints."""

    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(f"category IN ({CATEGORY_VALUES})", name="ck_incidents_category_valid"),
        CheckConstraint(f"urgency IN ({URGENCY_VALUES})", name="ck_incidents_urgency_valid"),
        CheckConstraint(f"status IN ({WORKFLOW_VALUES})", name="ck_incidents_status_valid"),
        CheckConstraint(
            "(status != 'REJECTED') OR "
            "(rejection_reason IS NOT NULL AND length(btrim(rejection_reason)) > 0)",
            name="ck_incidents_rejection_reason_required",
        ),
        CheckConstraint("resolve_attempt >= 0", name="ck_incidents_resolve_attempt_nonneg"),
        CheckConstraint("sla_hours > 0", name="ck_incidents_sla_hours_positive"),
        CheckConstraint("version >= 1", name="ck_incidents_version_positive"),
        CheckConstraint("escalation_count >= 0", name="ck_incidents_escalation_count_nonneg"),
        Index("ix_incidents_anchor_point_gist", "anchor_point", postgresql_using="gist"),
        Index("ix_incidents_cat_status", "category", "status"),
        Index("ix_incidents_ward_created", "ward_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ward_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wards.id", ondelete="SET NULL"), nullable=True
    )
    anchor_point: Mapped[object] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    urgency: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default=WorkflowStatus.SUBMITTED.value
    )
    assigned_officer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    related_incident_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True
    )
    link_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolve_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    sla_escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ai_summary_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Complaint(Base):
    """Individual citizen report linked to a master incident."""

    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint(f"status IN ({WORKFLOW_VALUES})", name="ck_complaints_status_valid"),
        CheckConstraint(
            f"filing_status IN ({FILING_VALUES})", name="ck_complaints_filing_status_valid"
        ),
        CheckConstraint(
            "gps_accuracy_m IS NULL OR gps_accuracy_m >= 0",
            name="ck_complaints_gps_accuracy_nonneg",
        ),
        Index("ix_complaints_point_gist", "point", postgresql_using="gist"),
        Index("ix_complaints_incident_citizen", "incident_id", "citizen_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    citizen_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    point: Mapped[object] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default=WorkflowStatus.SUBMITTED.value
    )
    filing_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=FilingStatus.NOT_STARTED.value
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    tracking_token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Photo(Base):
    """Before/after photo evidence attached to an incident or complaint."""

    __tablename__ = "photos"
    __table_args__ = (
        CheckConstraint(f"photo_type IN ({PHOTO_VALUES})", name="ck_photos_type_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    complaint_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True
    )
    photo_type: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Verification(Base):
    """Citizen verification response, unique per citizen per resolve attempt."""

    __tablename__ = "verifications"
    __table_args__ = (
        CheckConstraint("resolve_attempt >= 1", name="ck_verifications_attempt_positive"),
        UniqueConstraint(
            "incident_id",
            "citizen_id",
            "resolve_attempt",
            name="uq_verifications_incident_citizen_attempt",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    citizen_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    resolve_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class StatusEvent(Base):
    """Append-only audit log of workflow status changes."""

    __tablename__ = "status_events"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({WORKFLOW_VALUES})",
            name="ck_status_events_from_valid",
        ),
        CheckConstraint(
            f"to_status IN ({WORKFLOW_VALUES})",
            name="ck_status_events_to_valid",
        ),
        Index("ix_status_events_incident_created", "incident_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    from_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_status: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class FilingJob(Base):
    """Background government portal automation job tracked separately from workflow."""

    __tablename__ = "filing_jobs"
    __table_args__ = (
        CheckConstraint(f"status IN ({FILING_VALUES})", name="ck_filing_jobs_status_valid"),
        CheckConstraint("attempt_count >= 0", name="ck_filing_jobs_attempt_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    complaint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=FilingStatus.NOT_STARTED.value
    )
    adapter_name: Mapped[str] = mapped_column(
        String(64), nullable=False, default="manual_assisted"
    )
    external_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    manual_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    portal_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class MockPortalSubmission(Base):
    """Fictional Demo Grievance Portal submissions (active only when DEMO_MODE=true)."""

    __tablename__ = "mock_portal_submissions"
    __table_args__ = (
        CheckConstraint(
            "portal_status IN ('SUBMITTED', 'IN_PROGRESS', 'RESOLVED')",
            name="ck_mock_portal_status_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    complaint_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    ward_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    location_text: Mapped[str] = mapped_column(String(120), nullable=False)
    portal_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="SUBMITTED"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class OtpChallenge(Base):
    """Citizen phone OTP challenge stored hashed with short expiry."""

    __tablename__ = "otp_challenges"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="ck_otp_challenges_attempts_nonneg"),
        Index("ix_otp_challenges_phone_created", "phone", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class EscalationEvent(Base):
    """Idempotent record ensuring an incident SLA breach escalates once only."""

    __tablename__ = "escalation_events"
    __table_args__ = (
        UniqueConstraint("incident_id", name="uq_escalation_events_incident_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    sla_percent: Mapped[float] = mapped_column(Float, nullable=False)
    escalated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
