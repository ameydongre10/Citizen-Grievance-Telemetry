"""Tests for workflow and filing status state machines."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.enums import FilingStatus, WorkflowStatus
from app.domain.status_machine import (
    InvalidStatusTransitionError,
    transition_filing_status,
    transition_workflow_status,
)


@pytest.mark.parametrize(
    ("current_status", "target_status"),
    [
        (WorkflowStatus.SUBMITTED, WorkflowStatus.VERIFIED_CLOSED),
        (WorkflowStatus.SUBMITTED, WorkflowStatus.REOPENED),
        (WorkflowStatus.ASSIGNED, WorkflowStatus.VERIFIED_CLOSED),
        (WorkflowStatus.ASSIGNED, WorkflowStatus.REOPENED),
        (WorkflowStatus.VERIFIED_CLOSED, WorkflowStatus.REOPENED),
        (WorkflowStatus.VERIFIED_CLOSED, WorkflowStatus.ASSIGNED),
        (WorkflowStatus.UNVERIFIED_CLOSED, WorkflowStatus.REOPENED),
        (WorkflowStatus.REJECTED, WorkflowStatus.SUBMITTED),
        (WorkflowStatus.REJECTED, WorkflowStatus.ASSIGNED),
    ],
)
def test_illegal_workflow_transitions_rejected(
    current_status: WorkflowStatus, target_status: WorkflowStatus
) -> None:
    """Illegal state machine transitions raise InvalidStatusTransitionError."""
    with pytest.raises(InvalidStatusTransitionError):
        transition_workflow_status(
            current_status=current_status,
            target_status=target_status,
            reason="attempted invalid jump",
        )


def test_reject_requires_non_empty_reason() -> None:
    """Transitioning to REJECTED without a reason is rejected."""
    with pytest.raises(InvalidStatusTransitionError):
        transition_workflow_status(
            current_status=WorkflowStatus.SUBMITTED,
            target_status=WorkflowStatus.REJECTED,
            reason="   ",
        )


def test_resolve_and_reopen_lifecycle_timestamps() -> None:
    """Resolve sets resolved_at and increments attempt; reopen clears resolved_at."""
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    t_resolve = t0 + timedelta(hours=5)
    t_reopen = t0 + timedelta(hours=14)

    assigned = transition_workflow_status(
        current_status=WorkflowStatus.SUBMITTED,
        target_status=WorkflowStatus.ASSIGNED,
        clock=lambda: t0,
    )
    assert assigned.to_status == WorkflowStatus.ASSIGNED

    resolved = transition_workflow_status(
        current_status=assigned.to_status,
        target_status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
        current_resolve_attempt=assigned.resolve_attempt,
        clock=lambda: t_resolve,
    )
    assert resolved.resolved_at == t_resolve
    assert resolved.resolve_attempt == 1

    reopened = transition_workflow_status(
        current_status=resolved.to_status,
        target_status=WorkflowStatus.REOPENED,
        current_resolved_at=resolved.resolved_at,
        current_resolve_attempt=resolved.resolve_attempt,
        clock=lambda: t_reopen,
    )
    assert reopened.resolved_at is None
    assert reopened.resolve_attempt == 1


def test_filing_status_state_machine_independent_of_workflow() -> None:
    """Filing transitions follow their own rules and reject invalid jumps."""
    s1 = transition_filing_status(
        current_status=FilingStatus.NOT_STARTED, target_status=FilingStatus.QUEUED
    )
    s2 = transition_filing_status(
        current_status=s1, target_status=FilingStatus.NEEDS_HUMAN
    )
    s3 = transition_filing_status(current_status=s2, target_status=FilingStatus.FILED)
    assert s3 == FilingStatus.FILED

    with pytest.raises(InvalidStatusTransitionError):
        transition_filing_status(
            current_status=FilingStatus.FILED, target_status=FilingStatus.QUEUED
        )
