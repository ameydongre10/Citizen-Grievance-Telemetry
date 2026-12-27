"""In-memory sliding-window rate limiter keyed by IP address and phone number."""

import threading
import time
from collections import defaultdict, deque

from fastapi import Request, status

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.errors import AppError


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        """Clear all rate-limit counters (useful in automated tests)."""
        with self._lock:
            self._buckets.clear()

    def check_and_record(
        self,
        *,
        key: str,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Record an event if under limit; returns (allowed, retry_after_seconds)."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - float(window_seconds)
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - ts) + 1)
                return False, retry_after
            bucket.append(ts)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP from X-Forwarded-For or connection peer."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_ip_rate_limit(
    request: Request,
    *,
    scope: str,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> None:
    """Enforce per-IP rate limit for the given endpoint scope."""
    ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(
        key=f"ip:{scope}:{ip}",
        limit=config.rate_limit_ip_max,
        window_seconds=config.rate_limit_window_seconds,
    )
    if not allowed:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMITED",
            message="Too many requests from this IP address",
            fields={"retry_after_seconds": str(retry_after)},
        )


def enforce_phone_rate_limit(
    phone: str,
    *,
    scope: str,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> None:
    """Enforce per-phone rate limit for the given endpoint scope."""
    allowed, retry_after = rate_limiter.check_and_record(
        key=f"phone:{scope}:{phone}",
        limit=config.rate_limit_phone_max,
        window_seconds=config.rate_limit_window_seconds,
    )
    if not allowed:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMITED",
            message="Too many requests for this phone number",
            fields={"phone": "Rate limit exceeded", "retry_after_seconds": str(retry_after)},
        )
