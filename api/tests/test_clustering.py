"""Tests for pure clustering edge cases."""

import math
from datetime import UTC, datetime
from uuid import uuid4

from app.domain.clustering import (
    CandidateIncident,
    ClusteringAction,
    decide_clustering,
    haversine_distance_m,
)
from app.domain.enums import Category, WorkflowStatus


def _move_east(lat: float, lon: float, meters: float) -> tuple[float, float]:
    """Offset a coordinate eastward by approximately `meters` at `lat`."""
    meters_per_deg_lon = 111_320.0 * math.cos(math.radians(lat))
    return lat, lon + (meters / meters_per_deg_lon)


def test_chain_of_140m_reports_does_not_grow_beyond_anchor_radius() -> None:
    """Reports 140 m apart: 2nd joins 1st, 3rd (280 m from anchor) creates a new incident."""
    base_lat, base_lon = 26.4500, 80.3300
    lat2, lon2 = _move_east(base_lat, base_lon, 140.0)
    lat3, lon3 = _move_east(base_lat, base_lon, 280.0)

    # Sanity check geodesic step distances
    assert 139.0 <= haversine_distance_m(base_lat, base_lon, lat2, lon2) <= 141.0
    assert 139.0 <= haversine_distance_m(lat2, lon2, lat3, lon3) <= 141.0
    assert haversine_distance_m(base_lat, base_lon, lat3, lon3) > 150.0

    incident_1 = CandidateIncident(
        incident_id=uuid4(),
        category=Category.POTHOLE,
        anchor_lat=base_lat,
        anchor_lon=base_lon,
        status=WorkflowStatus.SUBMITTED,
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )

    # Report 2 at 140 m from anchor -> merges into incident 1 (anchor stays at base_lat, base_lon)
    decision_2 = decide_clustering(
        category=Category.POTHOLE,
        lat=lat2,
        lon=lon2,
        gps_accuracy_m=15.0,
        candidates=[incident_1],
    )
    assert decision_2.action == ClusteringAction.MERGE_EXISTING
    assert decision_2.target_incident_id == incident_1.incident_id

    # Report 3 at 280 m from anchor (140 m from Report 2) -> must NOT merge into incident 1
    decision_3 = decide_clustering(
        category=Category.POTHOLE,
        lat=lat3,
        lon=lon3,
        gps_accuracy_m=15.0,
        candidates=[incident_1],
    )
    assert decision_3.action == ClusteringAction.CREATE_NEW
    assert decision_3.target_incident_id is None


def test_gps_accuracy_worse_than_100m_flags_for_review_and_does_not_auto_merge() -> None:
    """GPS accuracy > 100 m never auto-merges and flags for review."""
    incident = CandidateIncident(
        incident_id=uuid4(),
        category=Category.GARBAGE,
        anchor_lat=26.4500,
        anchor_lon=80.3300,
        status=WorkflowStatus.ASSIGNED,
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )

    decision_bad = decide_clustering(
        category=Category.GARBAGE,
        lat=26.4500,
        lon=80.3300,
        gps_accuracy_m=100.1,
        candidates=[incident],
    )
    assert decision_bad.action == ClusteringAction.CREATE_NEEDS_REVIEW
    assert decision_bad.target_incident_id is None
    assert decision_bad.needs_review is True
    assert decision_bad.review_reason == "LOW_GPS_ACCURACY"

    # Exactly 100.0 m is acceptable for auto-merge
    decision_ok = decide_clustering(
        category=Category.GARBAGE,
        lat=26.4500,
        lon=80.3300,
        gps_accuracy_m=100.0,
        candidates=[incident],
    )
    assert decision_ok.action == ClusteringAction.MERGE_EXISTING
    assert decision_ok.target_incident_id == incident.incident_id


def test_report_near_pending_verification_creates_possible_recurrence() -> None:
    """New report near RESOLVED_PENDING_VERIFICATION creates a new linked incident."""
    pending_incident = CandidateIncident(
        incident_id=uuid4(),
        category=Category.WATER_SEWAGE,
        anchor_lat=26.4500,
        anchor_lon=80.3300,
        status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )

    decision = decide_clustering(
        category=Category.WATER_SEWAGE,
        lat=26.4502,
        lon=80.3302,
        gps_accuracy_m=10.0,
        candidates=[pending_incident],
    )
    assert decision.action == ClusteringAction.CREATE_POSSIBLE_RECURRENCE
    assert decision.target_incident_id is None
    assert decision.related_incident_id == pending_incident.incident_id
    assert decision.link_type == "possible_recurrence"
