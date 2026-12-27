"""Pure clustering decision service and geodesic distance helper."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import Category, WorkflowStatus

OPEN_CLUSTERING_STATUSES = frozenset(
    {
        WorkflowStatus.SUBMITTED,
        WorkflowStatus.ASSIGNED,
        WorkflowStatus.REOPENED,
    }
)


class ClusteringAction(StrEnum):
    MERGE_EXISTING = "MERGE_EXISTING"
    CREATE_NEW = "CREATE_NEW"
    CREATE_NEEDS_REVIEW = "CREATE_NEEDS_REVIEW"
    CREATE_POSSIBLE_RECURRENCE = "CREATE_POSSIBLE_RECURRENCE"


@dataclass(frozen=True)
class CandidateIncident:
    """Existing incident candidate for clustering evaluation."""

    incident_id: UUID | str
    category: Category
    anchor_lat: float
    anchor_lon: float
    status: WorkflowStatus
    created_at: datetime


@dataclass(frozen=True)
class ClusteringDecision:
    """Outcome of evaluating how a new complaint maps to an incident."""

    action: ClusteringAction
    target_incident_id: UUID | str | None = None
    related_incident_id: UUID | str | None = None
    link_type: str | None = None
    needs_review: bool = False
    review_reason: str | None = None


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 coordinates."""
    earth_radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_m * c


def decide_clustering(
    *,
    category: Category,
    lat: float,
    lon: float,
    gps_accuracy_m: float | None,
    candidates: Sequence[CandidateIncident],
    distances_m: dict[UUID | str, float] | None = None,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> ClusteringDecision:
    """Decide whether a report clusters into an existing incident or creates a new one.

    Rules (SPEC.md & Phase 2):
    - GPS accuracy worse than 100 m (> 100 m): never auto-merge; flag for review.
    - Same category, within 150 m of the incident's anchor point (first point, immutable).
    - Open or reopened incidents absorb the complaint (MERGE_EXISTING).
    - Incidents awaiting verification (RESOLVED_PENDING_VERIFICATION) do not absorb;
      instead create a new incident linked as "possible_recurrence".
    """
    if (
        gps_accuracy_m is not None
        and gps_accuracy_m > config.max_auto_merge_gps_accuracy_m
    ):
        return ClusteringDecision(
            action=ClusteringAction.CREATE_NEEDS_REVIEW,
            needs_review=True,
            review_reason="LOW_GPS_ACCURACY",
        )

    within_radius: list[tuple[float, CandidateIncident]] = []
    for cand in candidates:
        if cand.category != category:
            continue
        dist = (
            distances_m[cand.incident_id]
            if distances_m is not None and cand.incident_id in distances_m
            else haversine_distance_m(lat, lon, cand.anchor_lat, cand.anchor_lon)
        )
        if dist <= config.cluster_radius_m:
            within_radius.append((dist, cand))

    within_radius.sort(
        key=lambda pair: (pair[0], pair[1].created_at, str(pair[1].incident_id))
    )

    for _dist, cand in within_radius:
        if cand.status in OPEN_CLUSTERING_STATUSES:
            return ClusteringDecision(
                action=ClusteringAction.MERGE_EXISTING,
                target_incident_id=cand.incident_id,
            )

    for _dist, cand in within_radius:
        if cand.status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION:
            return ClusteringDecision(
                action=ClusteringAction.CREATE_POSSIBLE_RECURRENCE,
                related_incident_id=cand.incident_id,
                link_type="possible_recurrence",
            )

    return ClusteringDecision(action=ClusteringAction.CREATE_NEW)
