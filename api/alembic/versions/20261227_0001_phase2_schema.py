"""Phase 2 core civic grievance schema.

Revision ID: 20261227_0001
Revises:
Create Date: 2026-12-27 00:01:00+00:00
"""

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261227_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE_VALUES = "'citizen', 'officer', 'admin'"
POI_VALUES = "'hospital', 'school'"
CATEGORY_VALUES = "'garbage', 'water_sewage', 'pothole', 'streetlight', 'other'"
URGENCY_VALUES = "'Low', 'Medium', 'High', 'Critical'"
WORKFLOW_VALUES = (
    "'SUBMITTED', 'ASSIGNED', 'RESOLVED_PENDING_VERIFICATION', "
    "'VERIFIED_CLOSED', 'UNVERIFIED_CLOSED', 'REOPENED', 'REJECTED'"
)
FILING_VALUES = "'NOT_STARTED', 'QUEUED', 'FILED', 'FAILED', 'NEEDS_HUMAN'"
PHOTO_VALUES = "'before', 'after'"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "wards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("is_sample", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "boundary",
            geoalchemy2.types.Geometry(
                geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_wards_boundary_gist", "wards", ["boundary"], postgresql_using="gist")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True, unique=True),
        sa.Column("phone", sa.String(length=32), nullable=True, unique=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column(
            "ward_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("wards.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("department", sa.String(length=120), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"role IN ({ROLE_VALUES})", name="ck_users_role_valid"),
    )

    op.create_table(
        "pois",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("poi_type", sa.String(length=32), nullable=False),
        sa.Column("is_sample", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "location",
            geoalchemy2.types.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"poi_type IN ({POI_VALUES})", name="ck_pois_type_valid"),
        sa.UniqueConstraint("name", "poi_type", name="uq_pois_name_type"),
    )
    op.create_index("ix_pois_location_gist", "pois", ["location"], postgresql_using="gist")

    op.create_table(
        "incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "ward_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("wards.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "anchor_point",
            geoalchemy2.types.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("urgency", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column(
            "assigned_officer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("review_reason", sa.String(length=64), nullable=True),
        sa.Column(
            "related_incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("link_type", sa.String(length=64), nullable=True),
        sa.Column("resolve_attempt", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sla_hours", sa.Integer(), nullable=False),
        sa.Column("sla_escalated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"category IN ({CATEGORY_VALUES})", name="ck_incidents_category_valid"),
        sa.CheckConstraint(f"urgency IN ({URGENCY_VALUES})", name="ck_incidents_urgency_valid"),
        sa.CheckConstraint(f"status IN ({WORKFLOW_VALUES})", name="ck_incidents_status_valid"),
        sa.CheckConstraint(
            "(status != 'REJECTED') OR (rejection_reason IS NOT NULL AND length(btrim(rejection_reason)) > 0)",
            name="ck_incidents_rejection_reason_required",
        ),
        sa.CheckConstraint("resolve_attempt >= 0", name="ck_incidents_resolve_attempt_nonneg"),
        sa.CheckConstraint("sla_hours > 0", name="ck_incidents_sla_hours_positive"),
    )
    op.create_index(
        "ix_incidents_anchor_point_gist", "incidents", ["anchor_point"], postgresql_using="gist"
    )
    op.create_index("ix_incidents_cat_status", "incidents", ["category", "status"])
    op.create_index("ix_incidents_ward_created", "incidents", ["ward_id", "created_at"])

    op.create_table(
        "complaints",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "citizen_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "point",
            geoalchemy2.types.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("gps_accuracy_m", sa.Float(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("filing_status", sa.String(length=32), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False, unique=True),
        sa.Column("tracking_token", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"status IN ({WORKFLOW_VALUES})", name="ck_complaints_status_valid"),
        sa.CheckConstraint(
            f"filing_status IN ({FILING_VALUES})", name="ck_complaints_filing_status_valid"
        ),
        sa.CheckConstraint(
            "gps_accuracy_m IS NULL OR gps_accuracy_m >= 0",
            name="ck_complaints_gps_accuracy_nonneg",
        ),
    )
    op.create_index("ix_complaints_point_gist", "complaints", ["point"], postgresql_using="gist")
    op.create_index("ix_complaints_incident_citizen", "complaints", ["incident_id", "citizen_id"])

    op.create_table(
        "photos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "complaint_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("complaints.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("photo_type", sa.String(length=16), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column(
            "uploaded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"photo_type IN ({PHOTO_VALUES})", name="ck_photos_type_valid"),
    )

    op.create_table(
        "verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "citizen_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("resolve_attempt", sa.Integer(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("resolve_attempt >= 1", name="ck_verifications_attempt_positive"),
        sa.UniqueConstraint(
            "incident_id",
            "citizen_id",
            "resolve_attempt",
            name="uq_verifications_incident_citizen_attempt",
        ),
    )

    op.create_table(
        "status_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({WORKFLOW_VALUES})",
            name="ck_status_events_from_valid",
        ),
        sa.CheckConstraint(
            f"to_status IN ({WORKFLOW_VALUES})",
            name="ck_status_events_to_valid",
        ),
    )
    op.create_index(
        "ix_status_events_incident_created", "status_events", ["incident_id", "created_at"]
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_status_events_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'status_events is append-only and cannot be updated or deleted';
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_status_events_append_only
        BEFORE UPDATE OR DELETE ON status_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_status_events_mutation();
        """
    )

    op.create_table(
        "filing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "complaint_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("complaints.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("external_reference", sa.String(length=128), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"status IN ({FILING_VALUES})", name="ck_filing_jobs_status_valid"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_filing_jobs_attempt_nonneg"),
    )


def downgrade() -> None:
    op.drop_table("filing_jobs")
    op.execute("DROP TRIGGER IF EXISTS trg_status_events_append_only ON status_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_status_events_mutation()")
    op.drop_index("ix_status_events_incident_created", table_name="status_events")
    op.drop_table("status_events")
    op.drop_table("verifications")
    op.drop_table("photos")
    op.drop_index("ix_complaints_incident_citizen", table_name="complaints")
    op.drop_index("ix_complaints_point_gist", table_name="complaints")
    op.drop_table("complaints")
    op.drop_index("ix_incidents_ward_created", table_name="incidents")
    op.drop_index("ix_incidents_cat_status", table_name="incidents")
    op.drop_index("ix_incidents_anchor_point_gist", table_name="incidents")
    op.drop_table("incidents")
    op.drop_index("ix_pois_location_gist", table_name="pois")
    op.drop_table("pois")
    op.drop_table("users")
    op.drop_index("ix_wards_boundary_gist", table_name="wards")
    op.drop_table("wards")
