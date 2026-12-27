"""Demo-only endpoints for clock simulation and SAMPLE data reset."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth import AuthenticatedPrincipal, require_staff
from app.config import Settings, get_settings
from app.db import get_db
from app.demo import advance_demo_clock, assert_demo_only, reset_and_seed_sample_data
from app.domain.enums import UserRole
from app.errors import AppError
from app.schemas import DemoAdvanceClockPayload, DemoAdvanceClockResponse, DemoResetResponse

router = APIRouter(prefix="/demo", tags=["demo"])


def _guard_demo_endpoint(settings: Settings) -> None:
    try:
        assert_demo_only(settings)
    except RuntimeError as exc:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="DEMO_DISABLED",
            message=str(exc),
        ) from exc


@router.post("/advance-clock", response_model=DemoAdvanceClockResponse)
def demo_advance_clock(
    payload: DemoAdvanceClockPayload,
    _principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DemoAdvanceClockResponse:
    """Advance demo SLA timers forward by N hours and evaluate breaches."""
    _guard_demo_endpoint(settings)
    result = advance_demo_clock(session, hours=payload.hours, settings=settings)
    session.commit()
    return DemoAdvanceClockResponse(
        shifted_hours=result.shifted_hours,
        escalated_count=result.escalated_count,
        auto_closed_count=result.auto_closed_count,
    )


@router.post("/reset", response_model=DemoResetResponse)
def demo_reset_sample_data(
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DemoResetResponse:
    """Reset transactional data and re-seed SAMPLE fixtures (admin only in demo mode)."""
    _guard_demo_endpoint(settings)
    if principal.role != UserRole.ADMIN:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
            message="Only administrators can reset demo data",
        )
    reset_and_seed_sample_data(session, settings=settings)
    session.commit()
    return DemoResetResponse(
        status="ok",
        message="Reset transactional data and re-seeded SAMPLE fixtures",
    )
