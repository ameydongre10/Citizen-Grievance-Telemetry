"""Tests for SLA calculation service and injectable clock semantics."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.enums import SlaBand, WorkflowStatus
from app.domain.sla import evaluate_sla


def _fixed_clock(dt: datetime):
    return lambda: dt


@pytest.mark.parametrize(
    ("percent_target", "expected_band", "expected_escalated"),
    [
        (74.99, SlaBand.GREEN, False),
        (75.00, SlaBand.AMBER, False),
        (99.99, SlaBand.AMBER, False),
        (100.00, SlaBand.RED, True),
    ],
)
def test_sla_threshold_boundaries(
    percent_target: float,
    expected_band: SlaBand,
    expected_escalated: bool,
) -> None:
    """SLA thresholds match exactly 74.99, 75, 99.99, and 100 percent."""
    created_at = datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC)
    allowed_hours = 100  # 1 hour == 1 percent for exact representation
    now = created_at + timedelta(hours=percent_target)

    result = evaluate_sla(
        created_at=created_at,
        sla_hours=allowed_hours,
        status=WorkflowStatus.ASSIGNED,
        clock=_fixed_clock(now),
    )

    assert result.percent == pytest.approx(percent_target, rel=1e-9)
    assert result.band == expected_band
    assert result.auto_escalated is expected_escalated
    assert result.is_clock_stopped is False


def test_sla_stops_on_resolve_and_counts_from_creation_on_reopen() -> None:
    """Resolve stops SLA clock; reopen counts continuously from creation including resolved gap."""
    created_at = datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC)
    resolved_at = created_at + timedelta(hours=6)

    # At T+20h while pending verification, clock remains frozen at 6h / 24h = 25%
    pending_eval = evaluate_sla(
        created_at=created_at,
        sla_hours=24,
        status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
        resolved_at=resolved_at,
        clock=_fixed_clock(created_at + timedelta(hours=20)),
    )
    assert pending_eval.is_clock_stopped is True
    assert pending_eval.elapsed_seconds == 6 * 3600
    assert pending_eval.percent == pytest.approx(25.0)
    assert pending_eval.band == SlaBand.GREEN

    # At T+20h while verified closed, clock remains frozen at 6h / 24h = 25%
    closed_eval = evaluate_sla(
        created_at=created_at,
        sla_hours=24,
        status=WorkflowStatus.VERIFIED_CLOSED,
        resolved_at=resolved_at,
        clock=_fixed_clock(created_at + timedelta(hours=50)),
    )
    assert closed_eval.is_clock_stopped is True
    assert closed_eval.elapsed_seconds == 6 * 3600

    # On reopen at T+25h, clock counts continuously from creation (25h / 24h > 100%)
    reopen_eval = evaluate_sla(
        created_at=created_at,
        sla_hours=24,
        status=WorkflowStatus.REOPENED,
        resolved_at=None,
        clock=_fixed_clock(created_at + timedelta(hours=25)),
    )
    assert reopen_eval.is_clock_stopped is False
    assert reopen_eval.elapsed_seconds == 25 * 3600
    assert reopen_eval.percent == pytest.approx((25 / 24) * 100)
    assert reopen_eval.band == SlaBand.RED
    assert reopen_eval.auto_escalated is True
