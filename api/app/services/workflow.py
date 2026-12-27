"""Database-backed workflow transition service with append-only audit log."""

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.enums import WorkflowStatus
from app.domain.sla import default_utc_clock
from app.domain.status_machine import WorkflowTransitionResult, transition_workflow_status
from app.models import Incident, StatusEvent


def apply_incident_transition(
    session: Session,
    *,
    incident: Incident,
    target_status: WorkflowStatus,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
    clock: Callable[[], datetime] = default_utc_clock,
) -> WorkflowTransitionResult:
    """Apply a validated workflow transition and append an audit StatusEvent."""
    result = transition_workflow_status(
        current_status=WorkflowStatus(incident.status),
        target_status=target_status,
        current_resolved_at=incident.resolved_at,
        current_closed_at=incident.closed_at,
        current_resolve_attempt=incident.resolve_attempt,
        reason=reason,
        clock=clock,
    )

    incident.status = result.to_status.value
    incident.resolved_at = result.resolved_at
    incident.closed_at = result.closed_at
    incident.resolve_attempt = result.resolve_attempt
    incident.rejection_reason = result.rejection_reason
    incident.updated_at = result.transitioned_at

    session.add(
        StatusEvent(
            id=uuid.uuid4(),
            incident_id=incident.id,
            actor_id=actor_id,
            from_status=result.from_status.value,
            to_status=result.to_status.value,
            reason=reason,
            created_at=result.transitioned_at,
        )
    )
    session.flush()
    return result
