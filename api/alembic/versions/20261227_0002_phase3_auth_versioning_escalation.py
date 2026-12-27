"""Phase 3 auth OTP, incident optimistic versioning, AI metadata, and escalation events.

Revision ID: 20261227_0002
Revises: 20261227_0001
Create Date: 2026-12-27 00:02:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261227_0002"
down_revision: str | None = "20261227_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "incidents",
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "incidents",
        sa.Column("escalation_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "incidents",
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column("incidents", sa.Column("ai_summary_en", sa.Text(), nullable=True))
    op.add_column("incidents", sa.Column("ai_category", sa.String(length=32), nullable=True))
    op.add_column("incidents", sa.Column("ai_confidence", sa.Float(), nullable=True))
    op.create_check_constraint(
        "ck_incidents_version_positive", "incidents", "version >= 1"
    )
    op.create_check_constraint(
        "ck_incidents_escalation_count_nonneg", "incidents", "escalation_count >= 0"
    )

    op.create_table(
        "otp_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("otp_hash", sa.String(length=255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("attempts >= 0", name="ck_otp_challenges_attempts_nonneg"),
    )
    op.create_index(
        "ix_otp_challenges_phone_created", "otp_challenges", ["phone", "created_at"]
    )

    op.create_table(
        "escalation_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sla_percent", sa.Float(), nullable=False),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("incident_id", name="uq_escalation_events_incident_id"),
    )


def downgrade() -> None:
    op.drop_table("escalation_events")
    op.drop_index("ix_otp_challenges_phone_created", table_name="otp_challenges")
    op.drop_table("otp_challenges")
    op.drop_constraint("ck_incidents_escalation_count_nonneg", "incidents", type_="check")
    op.drop_constraint("ck_incidents_version_positive", "incidents", type_="check")
    op.drop_column("incidents", "ai_confidence")
    op.drop_column("incidents", "ai_category")
    op.drop_column("incidents", "ai_summary_en")
    op.drop_column("incidents", "version")
    op.drop_column("incidents", "escalation_count")
    op.drop_column("incidents", "escalated_at")
