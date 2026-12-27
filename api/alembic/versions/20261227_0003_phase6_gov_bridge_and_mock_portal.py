"""Phase 6 filing_jobs retry/screenshot/sync columns and mock_portal_submissions.

Revision ID: 20261227_0003
Revises: 20261227_0002
Create Date: 20261227 00:03:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261227_0003"
down_revision: str | None = "20261227_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "filing_jobs",
        sa.Column(
            "adapter_name",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'manual_assisted'"),
        ),
    )
    op.add_column("filing_jobs", sa.Column("screenshot_path", sa.Text(), nullable=True))
    op.add_column(
        "filing_jobs",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "filing_jobs",
        sa.Column("manual_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "filing_jobs", sa.Column("portal_status", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "filing_jobs",
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "mock_portal_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("reference_number", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "complaint_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True
        ),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("ward_name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("location_text", sa.String(length=120), nullable=False),
        sa.Column(
            "portal_status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'SUBMITTED'"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "portal_status IN ('SUBMITTED', 'IN_PROGRESS', 'RESOLVED')",
            name="ck_mock_portal_status_valid",
        ),
    )


def downgrade() -> None:
    op.drop_table("mock_portal_submissions")
    op.drop_column("filing_jobs", "last_synced_at")
    op.drop_column("filing_jobs", "portal_status")
    op.drop_column("filing_jobs", "manual_payload")
    op.drop_column("filing_jobs", "next_retry_at")
    op.drop_column("filing_jobs", "screenshot_path")
    op.drop_column("filing_jobs", "adapter_name")
