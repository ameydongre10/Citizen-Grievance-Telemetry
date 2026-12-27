"""Tests for impact score and hotspot rules."""

from uuid import uuid4

from app.domain.impact import compute_impact


def test_same_citizen_reporting_10_times_counts_once() -> None:
    """Repeated reports from the same citizen count as n=1 distinct citizen."""
    citizen_a = uuid4()
    summary = compute_impact([citizen_a] * 10)

    assert summary.distinct_citizens == 1
    assert summary.score == 20
    assert summary.is_hotspot is False


def test_five_distinct_citizens_triggers_red_hotspot() -> None:
    """At least 5 distinct citizens marks the incident as a hotspot."""
    citizens = [uuid4() for _ in range(5)]
    summary = compute_impact(citizens)

    assert summary.distinct_citizens == 5
    assert summary.score == 52  # round(20 * log2(6)) == 52
    assert summary.is_hotspot is True


def test_impact_capped_at_100() -> None:
    """Large numbers of distinct citizens cap impact at 100."""
    citizens = [uuid4() for _ in range(50)]
    summary = compute_impact(citizens)
    assert summary.score == 100
