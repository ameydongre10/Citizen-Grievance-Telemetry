"""Pure SLA calculation service with injectable clock."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import SlaBand, WorkflowStatus

ClockFn = Callable[[], datetime]

FROZEN_SLA_STATUSES = frozenset(
    {
        WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
        WorkflowStatus.VERIFIED_CLOSED,
        WorkflowStatus.UNVERIFIED_CLOSED,
    }
)


def default_utc_clock() -> datetime:
    """Default injectable clock returning current UTC time."""
    return datetime.now(UTC)


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class SlaEvaluation:
    """Result of evaluating an incident's SLA at a specific instant."""

    elapsed_seconds: float
    allowed_seconds: float
    percent: float
    band: SlaBand
    auto_escalated: bool
    is_clock_stopped: bool


def evaluate_sla(
    *,
    created_at: datetime,
    sla_hours: int | float,
    status: WorkflowStatus,
    resolved_at: datetime | None = None,
    closed_at: datetime | None = None,
    clock: ClockFn = default_utc_clock,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> SlaEvaluation:
    """Compute SLA elapsed time, percentage, band, and escalation flag.

    Clock semantics (SPEC.md):
    - Starts at created_at.
    - Stops at resolved_at while status is RESOLVED_PENDING_VERIFICATION,
      VERIFIED_CLOSED, or UNVERIFIED_CLOSED.
    - On REOPENED (or active post-reopen), counts continuously from created_at
      including the time the incident appeared resolved.
    - For REJECTED, stops at closed_at (or clock() if not provided).
    """
    if sla_hours <= 0:
        raise ValueError("sla_hours must be positive")

    created_utc = ensure_utc(created_at)
    now_utc = ensure_utc(clock())

    if status in FROZEN_SLA_STATUSES and resolved_at is not None:
        end_utc = ensure_utc(resolved_at)
        clock_stopped = True
    elif status == WorkflowStatus.REJECTED and closed_at is not None:
        end_utc = ensure_utc(closed_at)
        clock_stopped = True
    else:
        end_utc = now_utc
        clock_stopped = False

    elapsed_delta: timedelta = end_utc - created_utc
    elapsed_seconds = max(0.0, elapsed_delta.total_seconds())
    allowed_seconds = float(sla_hours) * 3600.0
    percent = (elapsed_seconds / allowed_seconds) * 100.0

    if percent >= config.sla_red_threshold_pct:
        band = SlaBand.RED
        auto_escalated = True
    elif percent >= config.sla_amber_threshold_pct:
        band = SlaBand.AMBER
        auto_escalated = False
    else:
        band = SlaBand.GREEN
        auto_escalated = False

    return SlaEvaluation(
        elapsed_seconds=elapsed_seconds,
        allowed_seconds=allowed_seconds,
        percent=percent,
        band=band,
        auto_escalated=auto_escalated,
        is_clock_stopped=clock_stopped,
    )
