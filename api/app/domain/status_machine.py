"""Pure workflow status and filing status state machines."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.domain.enums import FilingStatus, WorkflowStatus
from app.domain.sla import default_utc_clock, ensure_utc


class InvalidStatusTransitionError(ValueError):
    """Raised when a workflow or filing transition violates the state machine."""


ALLOWED_WORKFLOW_TRANSITIONS: dict[WorkflowStatus, frozenset[WorkflowStatus]] = {
    WorkflowStatus.SUBMITTED: frozenset(
        {WorkflowStatus.ASSIGNED, WorkflowStatus.REJECTED}
    ),
    WorkflowStatus.ASSIGNED: frozenset(
        {WorkflowStatus.RESOLVED_PENDING_VERIFICATION, WorkflowStatus.REJECTED}
    ),
    WorkflowStatus.RESOLVED_PENDING_VERIFICATION: frozenset(
        {
            WorkflowStatus.VERIFIED_CLOSED,
            WorkflowStatus.UNVERIFIED_CLOSED,
            WorkflowStatus.REOPENED,
        }
    ),
    WorkflowStatus.REOPENED: frozenset(
        {
            WorkflowStatus.ASSIGNED,
            WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
            WorkflowStatus.REJECTED,
        }
    ),
    WorkflowStatus.VERIFIED_CLOSED: frozenset(),
    WorkflowStatus.UNVERIFIED_CLOSED: frozenset(),
    WorkflowStatus.REJECTED: frozenset(),
}

ALLOWED_FILING_TRANSITIONS: dict[FilingStatus, frozenset[FilingStatus]] = {
    FilingStatus.NOT_STARTED: frozenset({FilingStatus.QUEUED}),
    FilingStatus.QUEUED: frozenset(
        {FilingStatus.FILED, FilingStatus.FAILED, FilingStatus.NEEDS_HUMAN}
    ),
    FilingStatus.FAILED: frozenset({FilingStatus.QUEUED, FilingStatus.NEEDS_HUMAN}),
    FilingStatus.NEEDS_HUMAN: frozenset({FilingStatus.QUEUED, FilingStatus.FILED}),
    FilingStatus.FILED: frozenset(),
}


@dataclass(frozen=True)
class WorkflowTransitionResult:
    """Resulting state fields produced by a valid workflow transition."""

    from_status: WorkflowStatus
    to_status: WorkflowStatus
    resolved_at: datetime | None
    closed_at: datetime | None
    resolve_attempt: int
    rejection_reason: str | None
    transitioned_at: datetime


def transition_workflow_status(
    *,
    current_status: WorkflowStatus,
    target_status: WorkflowStatus,
    current_resolved_at: datetime | None = None,
    current_closed_at: datetime | None = None,
    current_resolve_attempt: int = 0,
    reason: str | None = None,
    clock: Callable[[], datetime] = default_utc_clock,
) -> WorkflowTransitionResult:
    """Validate and apply a workflow status transition with injectable clock."""
    allowed = ALLOWED_WORKFLOW_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise InvalidStatusTransitionError(
            f"Illegal workflow transition from {current_status.value} to {target_status.value}"
        )

    cleaned_reason = reason.strip() if reason is not None else None
    if target_status == WorkflowStatus.REJECTED and not cleaned_reason:
        raise InvalidStatusTransitionError(
            "Transition to REJECTED requires a non-empty rejection reason"
        )

    now_utc = ensure_utc(clock())
    next_resolved_at = current_resolved_at
    next_closed_at = current_closed_at
    next_resolve_attempt = current_resolve_attempt
    next_rejection_reason: str | None = None

    if target_status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION:
        next_resolved_at = now_utc
        next_closed_at = None
        next_resolve_attempt = current_resolve_attempt + 1
    elif target_status in {WorkflowStatus.VERIFIED_CLOSED, WorkflowStatus.UNVERIFIED_CLOSED}:
        next_closed_at = now_utc
    elif target_status == WorkflowStatus.REOPENED:
        # SLA clock runs continuously from creation on reopen
        next_resolved_at = None
        next_closed_at = None
    elif target_status == WorkflowStatus.REJECTED:
        next_closed_at = now_utc
        next_rejection_reason = cleaned_reason

    return WorkflowTransitionResult(
        from_status=current_status,
        to_status=target_status,
        resolved_at=next_resolved_at,
        closed_at=next_closed_at,
        resolve_attempt=next_resolve_attempt,
        rejection_reason=next_rejection_reason,
        transitioned_at=now_utc,
    )


def transition_filing_status(
    *,
    current_status: FilingStatus,
    target_status: FilingStatus,
) -> FilingStatus:
    """Validate and apply a government-bridge filing status transition."""
    allowed = ALLOWED_FILING_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise InvalidStatusTransitionError(
            f"Illegal filing transition from {current_status.value} to {target_status.value}"
        )
    return target_status
