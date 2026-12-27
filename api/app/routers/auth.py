"""Authentication endpoints: citizen phone OTP and officer/admin login."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.auth import (
    authenticate_staff_user,
    create_otp_challenge,
    issue_access_token,
    normalize_indian_phone,
    verify_otp_and_get_citizen,
)
from app.config import Settings, get_settings
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG
from app.rate_limit import enforce_ip_rate_limit, enforce_phone_rate_limit
from app.schemas import (
    AuthTokenResponse,
    OfficerLoginPayload,
    OtpRequestPayload,
    OtpRequestResponse,
    OtpVerifyPayload,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/otp/request", response_model=OtpRequestResponse)
def request_otp(
    payload: OtpRequestPayload,
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OtpRequestResponse:
    """Request a phone OTP challenge (no real SMS sent)."""
    enforce_ip_rate_limit(request, scope="otp_request")
    phone = normalize_indian_phone(payload.phone)
    enforce_phone_rate_limit(phone, scope="otp_request")

    create_otp_challenge(session, phone=phone, settings=settings)
    session.commit()
    return OtpRequestResponse(
        status="otp_sent",
        phone=phone,
        expires_in_seconds=DEFAULT_RULES_CONFIG.otp_ttl_seconds,
        demo_mode=settings.demo_mode,
    )


@router.post("/otp/verify", response_model=AuthTokenResponse)
def verify_otp(
    payload: OtpVerifyPayload,
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    """Verify phone OTP (or DEMO_OTP_CODE when DEMO_MODE=true) and issue JWT."""
    enforce_ip_rate_limit(request, scope="otp_verify")
    phone = normalize_indian_phone(payload.phone)
    enforce_phone_rate_limit(phone, scope="otp_verify")

    try:
        citizen = verify_otp_and_get_citizen(
            session,
            phone=phone,
            code=payload.code,
            settings=settings,
        )
        session.commit()
    except Exception:
        session.commit()
        raise

    token = issue_access_token(citizen, settings)
    return AuthTokenResponse(
        access_token=token,
        user_id=citizen.id,
        role=citizen.role,
    )


@router.post("/login", response_model=AuthTokenResponse)
def officer_login(
    payload: OfficerLoginPayload,
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    """Authenticate an officer or admin using email and hashed password."""
    enforce_ip_rate_limit(request, scope="staff_login")
    user = authenticate_staff_user(
        session, email=payload.email, password=payload.password
    )
    token = issue_access_token(user, settings)
    return AuthTokenResponse(
        access_token=token,
        user_id=user.id,
        role=user.role,
        ward_id=user.ward_id,
        department=user.department,
    )
