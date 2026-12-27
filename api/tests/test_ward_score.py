"""Tests for 30-day rolling ward score calculation and edge cases."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.enums import WorkflowStatus
from app.domain.ward_score import WardIncidentRecord, compute_ward_score


def test_ward_score_no_data() -> None:
    """Zero items returns Not enough data with None score and None factors."""
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    result = compute_ward_score([], clock=lambda: now)

    assert result.total_items == 0
    assert result.score is None
    assert result.display_label == "Not enough data"
    assert result.speed_score is None
    assert result.sla_compliance_score is None
    assert result.verification_pass_rate_score is None


def test_ward_score_fewer_than_five_items() -> None:
    """Fewer than 5 items returns Not enough data even if resolved and verified."""
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    items = [
        WardIncidentRecord(
            created_at=now - timedelta(days=2),
            sla_hours=24,
            status=WorkflowStatus.VERIFIED_CLOSED,
            resolved_at=now - timedelta(days=2) + timedelta(hours=6),
        )
        for _ in range(4)
    ]
    result = compute_ward_score(items, clock=lambda: now)

    assert result.total_items == 4
    assert result.score is None
    assert result.display_label == "Not enough data"


def test_ward_score_only_open_breached_items_never_fabricates_missing_factors() -> None:
    """Only open breached items: compliance=0, speed=None, pass_rate=None, score=None."""
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    items = [
        WardIncidentRecord(
            created_at=now - timedelta(hours=40),
            sla_hours=12,
            status=WorkflowStatus.ASSIGNED,
        )
        for _ in range(6)
    ]
    result = compute_ward_score(items, clock=lambda: now)

    assert result.total_items == 6
    assert result.sla_compliance_score == pytest.approx(0.0)
    assert result.speed_score is None
    assert result.verification_pass_rate_score is None
    assert "speed" in result.missing_factors
    assert "verification_pass_rate" in result.missing_factors
    assert result.score is None
    assert result.display_label == "Not enough data"


def test_ward_score_division_by_zero_verification_factor_not_treated_as_zero_or_100() -> None:
    """If resolved items exist but none are verified or reopened, pass rate is None."""
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    items = [
        WardIncidentRecord(
            created_at=now - timedelta(days=1),
            sla_hours=24,
            status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
            resolved_at=now - timedelta(days=1) + timedelta(hours=6),
        )
        for _ in range(5)
    ]
    result = compute_ward_score(items, clock=lambda: now)

    assert result.total_items == 5
    assert result.speed_score is not None
    assert result.sla_compliance_score == pytest.approx(100.0)
    assert result.verification_pass_rate_score is None
    assert result.missing_factors == ("verification_pass_rate",)
    assert result.score is None
    assert result.display_label == "Not enough data"


def test_ward_score_complete_calculation_with_fake_closure_penalty() -> None:
    """Full 5+ incident ward score computes weighted formula minus capped fake-closure penalty."""
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    # 5 verified incidents resolved in 12h with 24h SLA:
    # speed = (1 - 12 / 48) * 100 = 75.0
    # compliance = 5 / 5 * 100 = 100.0
    # pass_rate = 5 / (5 + 1) * 100 = 83.333...
    # penalty = min(30, 5 * 1) = 5
    # score = 0.30*75 + 0.35*100 + 0.35*(500/6) - 5 = 22.5 + 35 + 29.1667 - 5 = 81.67
    items = [
        WardIncidentRecord(
            created_at=now - timedelta(days=3),
            sla_hours=24,
            status=WorkflowStatus.VERIFIED_CLOSED,
            resolved_at=now - timedelta(days=3) + timedelta(hours=12),
            reopened_count=1 if i == 0 else 0,
            fake_closure_count=1 if i == 0 else 0,
        )
        for i in range(5)
    ]
    result = compute_ward_score(items, clock=lambda: now)

    assert result.total_items == 5
    assert result.missing_factors == ()
    assert result.speed_score == pytest.approx(75.0)
    assert result.sla_compliance_score == pytest.approx(100.0)
    assert result.verification_pass_rate_score == pytest.approx(83.33, abs=0.01)
    assert result.penalty_points == 5.0
    assert result.score == pytest.approx(81.67, abs=0.01)
