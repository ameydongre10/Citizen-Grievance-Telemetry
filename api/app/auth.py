"""Authentication, JWT tokens, phone OTP verification, and RBAC dependencies."""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import UserRole
from app.errors import AppError
from app.models import Incident, OtpChallenge, User
from app.security import verify_password

_EPHEMERAL_DEV_JWT_SECRET = secrets.token_urlsafe(32)
_bearer_scheme = HTTPBearer(auto_error=False)
_PHONE_RE = re.compile(r"^(?:\+91|91|0)?([6-9]\d{9})$")


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Server-verified identity extracted from JWT."""

    user_id: uuid.UUID
    role: UserRole
    ward_id: uuid.UUID | None
    department: str | None
    phone: str | None
    email: str | None


def validate_startup_security(settings: Settings) -> None:
    """Fail startup if DEMO_MODE is enabled or secrets/CORS are unsafe in production."""
    env_normalized = settings.environment.strip().lower()
    if settings.demo_mode and env_normalized in {"production", "prod"}:
        raise RuntimeError("DEMO_MODE=true is forbidden when ENVIRONMENT is production")
    if env_normalized in {"production", "prod"}:
        if not settings.jwt_secret or len(settings.jwt_secret) < 32:
            raise RuntimeError(
                "JWT_SECRET (at least 32 characters) must be set when ENVIRONMENT is production"
            )
        if "*" in settings.cors_origin_list:
            raise RuntimeError(
                "Wildcard '*' in CORS_ORIGINS is forbidden when ENVIRONMENT is production"
            )


def _jwt_signing_key(settings: Settings) -> str:
    if settings.jwt_secret:
        return settings.jwt_secret
    return _EPHEMERAL_DEV_JWT_SECRET


def normalize_indian_phone(raw_phone: str) -> str:
    """Normalize Indian mobile number to +91XXXXXXXXXX or raise AppError."""
    cleaned = re.sub(r"[\s\-()]+", "", raw_phone.strip())
    match = _PHONE_RE.match(cleaned)
    if not match:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_PHONE",
            message="Invalid Indian mobile phone number",
            fields={"phone": "Enter a valid 10-digit Indian mobile number"},
        )
    return f"+91{match.group(1)}"


def _hash_otp(phone: str, code: str, settings: Settings) -> str:
    secret = _jwt_signing_key(settings).encode("utf-8")
    msg = f"{phone}:{code}".encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def issue_access_token(user: User, settings: Settings) -> str:
    """Create a signed JWT access token for the authenticated user."""
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=settings.jwt_ttl_minutes)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "ward_id": str(user.ward_id) if user.ward_id else None,
        "department": user.department,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, _jwt_signing_key(settings), algorithm="HS256")


def create_otp_challenge(
    session: Session,
    *,
    phone: str,
    settings: Settings,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
    now: datetime | None = None,
) -> tuple[OtpChallenge, str]:
    """Create a hashed OTP challenge without sending real SMS."""
    now_utc = now or datetime.now(UTC)
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = OtpChallenge(
        id=uuid.uuid4(),
        phone=phone,
        otp_hash=_hash_otp(phone, code, settings),
        expires_at=now_utc + timedelta(seconds=config.otp_ttl_seconds),
        attempts=0,
        created_at=now_utc,
    )
    session.add(challenge)
    session.flush()
    return challenge, code


def verify_otp_and_get_citizen(
    session: Session,
    *,
    phone: str,
    code: str,
    settings: Settings,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
    now: datetime | None = None,
) -> User:
    """Verify phone OTP (or DEMO_OTP_CODE strictly when DEMO_MODE=true) and return citizen."""
    now_utc = now or datetime.now(UTC)
    cleaned_code = code.strip()
    if not cleaned_code:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_OTP",
            message="Invalid or expired OTP code",
            fields={"code": "OTP code is required"},
        )

    demo_accepted = (
        settings.demo_mode
        and settings.environment.strip().lower() not in {"production", "prod"}
        and bool(settings.demo_otp_code)
        and hmac.compare_digest(cleaned_code, settings.demo_otp_code or "")
    )

    if not demo_accepted:
        challenge = session.scalar(
            select(OtpChallenge)
            .where(OtpChallenge.phone == phone, OtpChallenge.consumed_at.is_(None))
            .order_by(OtpChallenge.created_at.desc())
        )
        if challenge is None or challenge.expires_at < now_utc:
            raise AppError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="INVALID_OTP",
                message="Invalid or expired OTP code",
                fields={"code": "Request a fresh OTP and try again"},
            )
        if challenge.attempts >= config.otp_max_attempts:
            raise AppError(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="OTP_ATTEMPTS_EXCEEDED",
                message="Maximum OTP verification attempts exceeded",
                fields={"code": "Request a new OTP"},
            )
        challenge.attempts += 1
        expected_hash = _hash_otp(phone, cleaned_code, settings)
        if not hmac.compare_digest(challenge.otp_hash, expected_hash):
            session.flush()
            raise AppError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="INVALID_OTP",
                message="Invalid or expired OTP code",
                fields={"code": "Incorrect OTP code"},
            )
        challenge.consumed_at = now_utc

    citizen = session.scalar(select(User).where(User.phone == phone))
    if citizen is None:
        citizen = User(
            id=uuid.uuid4(),
            phone=phone,
            full_name=f"Citizen {phone[-4:]}",
            role=UserRole.CITIZEN.value,
            is_active=True,
            created_at=now_utc,
        )
        session.add(citizen)
        session.flush()
    return citizen


def authenticate_staff_user(
    session: Session, *, email: str, password: str
) -> User:
    """Authenticate an officer or admin by email and scrypt-hashed password."""
    normalized_email = email.strip().lower()
    user = session.scalar(select(User).where(User.email == normalized_email))
    if (
        user is None
        or not user.is_active
        or user.role not in {UserRole.OFFICER.value, UserRole.ADMIN.value}
        or not user.password_hash
        or not verify_password(password, user.password_hash)
    ):
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password",
            fields={},
        )
    return user


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedPrincipal:
    """Decode JWT Bearer token and verify user still exists and is active."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
            message="Authentication credentials are required",
            fields={},
        )
    try:
        payload = jwt.decode(
            credentials.credentials,
            _jwt_signing_key(settings),
            algorithms=["HS256"],
        )
        user_id = uuid.UUID(str(payload["sub"]))
    except Exception as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_TOKEN",
            message="Invalid or expired access token",
            fields={},
        ) from exc

    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
            message="User account is inactive or missing",
            fields={},
        )
    return AuthenticatedPrincipal(
        user_id=user.id,
        role=UserRole(user.role),
        ward_id=user.ward_id,
        department=user.department,
        phone=user.phone,
        email=user.email,
    )


def get_optional_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedPrincipal | None:
    """Decode Bearer JWT if supplied; return None for anonymous/invalid tokens."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    try:
        return get_current_principal(
            credentials=credentials, session=session, settings=settings
        )
    except AppError:
        return None


def require_roles(*allowed_roles: UserRole):
    """Dependency enforcing server-side role checks."""

    def _dependency(
        principal: AuthenticatedPrincipal = Depends(get_current_principal),
    ) -> AuthenticatedPrincipal:
        if principal.role not in allowed_roles:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="FORBIDDEN",
                message="You do not have permission to perform this action",
                fields={},
            )
        return principal

    return _dependency


require_citizen = require_roles(UserRole.CITIZEN)
require_staff = require_roles(UserRole.OFFICER, UserRole.ADMIN)


def assert_officer_ward_access(
    principal: AuthenticatedPrincipal, incident: Incident
) -> None:
    """Enforce that officers can only view or modify incidents in their assigned ward."""
    if principal.role == UserRole.ADMIN:
        return
    if principal.role == UserRole.OFFICER:
        if principal.ward_id is None or incident.ward_id != principal.ward_id:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="WARD_FORBIDDEN",
                message="Officers can only access incidents in their assigned ward",
                fields={},
            )
        return
    raise AppError(
        status_code=status.HTTP_403_FORBIDDEN,
        code="FORBIDDEN",
        message="Access denied",
        fields={},
    )
