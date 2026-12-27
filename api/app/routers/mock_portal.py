"""Fictional Demo Grievance Portal API (enabled strictly when DEMO_MODE=true)."""

import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.errors import AppError
from app.models import MockPortalSubmission
from app.schemas import (
    MockPortalStatusUpdate,
    MockPortalSubmissionCreate,
    MockPortalSubmissionResponse,
)

router = APIRouter(prefix="/mock-portal-api", tags=["mock-portal"])


def _ensure_demo_mode(settings: Settings) -> None:
    if not settings.demo_mode:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DEMO_PORTAL_DISABLED",
            message="Demo portal is disabled unless DEMO_MODE=true",
        )


def _to_response(row: MockPortalSubmission) -> MockPortalSubmissionResponse:
    return MockPortalSubmissionResponse(
        id=row.id,
        reference_number=row.reference_number,
        complaint_id=row.complaint_id,
        category=row.category,
        ward_name=row.ward_name,
        description=row.description,
        location_text=row.location_text,
        portal_status=row.portal_status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post(
    "/submissions",
    response_model=MockPortalSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_mock_submission(
    payload: MockPortalSubmissionCreate,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MockPortalSubmissionResponse:
    """Create a fictional DEMO- prefixed submission in the Demo Grievance Portal."""
    _ensure_demo_mode(settings)

    existing = session.scalar(
        select(MockPortalSubmission).where(
            MockPortalSubmission.complaint_id == payload.complaint_id
        )
    )
    if existing is not None:
        return _to_response(existing)

    now = datetime.now(UTC)
    ref = f"DEMO-{now.year}-{secrets.token_hex(3).upper()}"
    row = MockPortalSubmission(
        reference_number=ref,
        complaint_id=payload.complaint_id,
        category=payload.category.value,
        ward_name=payload.ward_name.strip(),
        description=payload.description.strip(),
        location_text=payload.location_text.strip(),
        portal_status="SUBMITTED",
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _to_response(row)


@router.get("/submissions", response_model=list[MockPortalSubmissionResponse])
def list_or_search_mock_submissions(
    q: str | None = Query(default=None),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[MockPortalSubmissionResponse]:
    """Search Demo Grievance Portal submissions by DEMO- reference or complaint_id."""
    _ensure_demo_mode(settings)

    stmt = select(MockPortalSubmission)
    if q and q.strip():
        needle = q.strip()
        stmt = stmt.where(
            (MockPortalSubmission.reference_number == needle)
            | (
                MockPortalSubmission.complaint_id.cast(
                    MockPortalSubmission.reference_number.type
                )
                == needle
            )
        )
    rows = session.scalars(
        stmt.order_by(MockPortalSubmission.created_at.desc()).limit(25)
    ).all()
    return [_to_response(r) for r in rows]


@router.post(
    "/submissions/{reference_number}/status",
    response_model=MockPortalSubmissionResponse,
)
def update_mock_submission_status(
    reference_number: str,
    payload: MockPortalStatusUpdate,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MockPortalSubmissionResponse:
    """Update a fictional demo ticket's status (for stage demos and sync testing)."""
    _ensure_demo_mode(settings)

    row = session.scalar(
        select(MockPortalSubmission).where(
            MockPortalSubmission.reference_number == reference_number
        )
    )
    if row is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DEMO_SUBMISSION_NOT_FOUND",
            message="Demo portal reference not found",
        )
    row.portal_status = payload.portal_status
    row.updated_at = datetime.now(UTC)
    session.commit()
    session.refresh(row)
    return _to_response(row)
