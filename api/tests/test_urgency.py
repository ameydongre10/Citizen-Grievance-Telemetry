"""Tests for urgency computation rules."""

from app.domain.enums import Category, Urgency
from app.domain.urgency import compute_urgency, detect_hazard


def test_urgency_base_proximity_hazard_and_cap() -> None:
    """Urgency follows base levels, +1 POI, +1 hazard, capped at Critical."""
    assert compute_urgency(category=Category.GARBAGE) == Urgency.LOW
    assert compute_urgency(category=Category.POTHOLE) == Urgency.MEDIUM
    assert compute_urgency(category=Category.WATER_SEWAGE) == Urgency.HIGH

    # Garbage (Low) + POI (+1) + Hazard (+1) = High
    assert (
        compute_urgency(
            category=Category.GARBAGE,
            near_hospital_or_school=True,
            has_hazard=True,
        )
        == Urgency.HIGH
    )

    # Water/sewage (High) + POI (+1) + Hazard (+1) -> capped at Critical
    assert (
        compute_urgency(
            category=Category.WATER_SEWAGE,
            near_hospital_or_school=True,
            has_hazard=True,
        )
        == Urgency.CRITICAL
    )


def test_ai_may_raise_never_lower_urgency() -> None:
    """AI suggestion can raise rule-computed urgency, never lower it."""
    assert (
        compute_urgency(
            category=Category.WATER_SEWAGE,
            ai_suggested_urgency=Urgency.LOW,
        )
        == Urgency.HIGH
    )
    assert (
        compute_urgency(
            category=Category.GARBAGE,
            ai_suggested_urgency=Urgency.CRITICAL,
        )
        == Urgency.CRITICAL
    )


def test_hazard_keyword_detection() -> None:
    """Known hazardous conditions trigger hazard detection."""
    assert detect_hazard("There is an open manhole near the crossing") is True
    assert detect_hazard("Dangling live wire near bus stop") is True
    assert detect_hazard("Severe sewage overflow on main street") is True
    assert detect_hazard("Uncollected garbage bag on corner") is False
