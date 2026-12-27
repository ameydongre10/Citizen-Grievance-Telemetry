"""Idempotent scheduled worker for SLA breach escalation and 72h verification close."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import get_engine
from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import WorkflowStatus
from app.domain.sla import default_utc_clock, ensure_utc, evaluate_sla
from app.models import Incident, Verification
from app.services.workflow import apply_incident_transition

OPEN_BREACH_STATUSES = (
    WorkflowStatus.SUBMITTED.value,
    WorkflowStatus.ASSIGNED.value,
    WorkflowStatus.REOPENED.value,
)


@dataclass(frozen=True)
class EscalationSweepResult:
    """Counts produced by one run of the scheduled escalation & auto-close worker."""

    escalated_count: int
    auto_closed_count: int


def run_escalation_sweep(
    session: Session,
    *,
    clock: Callable[[], datetime] = default_utc_clock,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> EscalationSweepResult:
    """Mark SLA breaches (once only) and auto-close pending verifications after 72 h.

    Safe to run repeatedly or after downtime.
    """
    now_utc = ensure_utc(clock())
    escalated_count = 0
    auto_closed_count = 0

    open_incidents = session.scalars(
        select(Incident).where(
            Incident.status.in_(OPEN_BREACH_STATUSES),
            Incident.sla_escalated.is_(False),
        )
    ).all()

    for incident in open_incidents:
        sla_eval = evaluate_sla(
            created_at=incident.created_at,
            sla_hours=incident.sla_hours,
            status=WorkflowStatus(incident.status),
            resolved_at=incident.resolved_at,
            closed_at=incident.closed_at,
            clock=lambda n=now_utc: n,
            config=config,
        )
        if not sla_eval.auto_escalated:
            continue

        inserted = session.execute(
            text(
                """
                INSERT INTO escalation_events (id, incident_id, sla_percent, escalated_at)
                VALUES (:id, :incident_id, :sla_percent, :escalated_at)
                ON CONFLICT (incident_id) DO NOTHING
                RETURNING id
                """
            ),
            {
                "id": uuid.uuid4(),
                "incident_id": incident.id,
                "sla_percent": sla_eval.percent,
                "escalated_at": now_utc,
            },
        ).first()

        if inserted is not None:
            incident.sla_escalated = True
            incident.escalated_at = now_utc
            incident.escalation_count += 1
            incident.updated_at = now_utc
            escalated_count += 1

    cutoff = now_utc - timedelta(hours=config.verification_auto_close_hours)
    pending_incidents = session.scalars(
        select(Incident).where(
            Incident.status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value,
            Incident.resolved_at.is_not(None),
            Incident.resolved_at <= cutoff,
        )
    ).all()

    for incident in pending_incidents:
        has_confirmation = (
            session.scalar(
                select(Verification.id).where(
                    Verification.incident_id == incident.id,
                    Verification.resolve_attempt == incident.resolve_attempt,
                    Verification.verified.is_(True),
                )
            )
            is not None
        )
        target_status = (
            WorkflowStatus.VERIFIED_CLOSED
            if has_confirmation
            else WorkflowStatus.UNVERIFIED_CLOSED
        )
        reason = (
            f"Auto-closed as verified after {config.verification_auto_close_hours}h "
            "window with citizen confirmation"
            if has_confirmation
            else f"Auto-closed after {config.verification_auto_close_hours}h "
            "verification window without confirmation"
        )
        apply_incident_transition(
            session,
            incident=incident,
            target_status=target_status,
            reason=reason,
            clock=lambda n=now_utc: n,
        )
        incident.version += 1
        auto_closed_count += 1

    session.flush()
    return EscalationSweepResult(
        escalated_count=escalated_count,
        auto_closed_count=auto_closed_count,
    )


def main() -> None:
    """CLI entrypoint: python -m app.services.escalation."""
    engine = get_engine()
    if engine is None:
        raise SystemExit("DATABASE_URL is not configured")

    with Session(engine) as session:
        with session.begin():
            res = run_escalation_sweep(session)
    print(
        f"Escalation sweep complete: escalated={res.escalated_count}, "
        f"auto_closed={res.auto_closed_count}"
    )


if __name__ == "__main__":
    main()
