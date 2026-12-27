"""Transactional complaint intake and PostGIS clustering service."""

import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.clustering import (
    CandidateIncident,
    ClusteringAction,
    ClusteringDecision,
    decide_clustering,
)
from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import Category, FilingStatus, Urgency, WorkflowStatus
from app.domain.sla import default_utc_clock, ensure_utc
from app.domain.urgency import compute_urgency, detect_hazard
from app.models import Complaint, FilingJob, Incident, StatusEvent
from app.services.wards import assign_ward_id_for_point

CATEGORY_LOCK_IDS: dict[Category, int] = {
    Category.GARBAGE: 1,
    Category.WATER_SEWAGE: 2,
    Category.POTHOLE: 3,
    Category.STREETLIGHT: 4,
    Category.OTHER: 5,
}


@dataclass(frozen=True)
class IntakeResult:
    """Result of submitting a citizen complaint."""

    complaint: Complaint
    incident: Incident
    decision: ClusteringDecision
    created: bool


def _is_near_sensitive_poi(
    session: Session, *, lat: float, lon: float, radius_m: float
) -> bool:
    row = session.execute(
        text(
            """
            SELECT 1
            FROM pois
            WHERE ST_DWithin(
                location,
                ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                :radius_m
            )
            LIMIT 1
            """
        ),
        {"lat": lat, "lon": lon, "radius_m": radius_m},
    ).first()
    return row is not None


def _load_nearby_candidates(
    session: Session,
    *,
    category: Category,
    lat: float,
    lon: float,
    radius_m: float,
) -> tuple[list[CandidateIncident], dict[uuid.UUID | str, float]]:
    rows = session.execute(
        text(
            """
            SELECT
                id,
                category,
                status,
                created_at,
                ST_Y(anchor_point::geometry) AS anchor_lat,
                ST_X(anchor_point::geometry) AS anchor_lon,
                ST_Distance(
                    anchor_point,
                    ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography
                ) AS dist_m
            FROM incidents
            WHERE category = :category
              AND status IN (
                  'SUBMITTED',
                  'ASSIGNED',
                  'REOPENED',
                  'RESOLVED_PENDING_VERIFICATION'
              )
              AND ST_DWithin(
                  anchor_point,
                  ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                  :radius_m
              )
            ORDER BY dist_m ASC, created_at ASC, id ASC
            """
        ),
        {
            "category": category.value,
            "lat": lat,
            "lon": lon,
            "radius_m": radius_m,
        },
    ).all()

    candidates: list[CandidateIncident] = []
    distances: dict[uuid.UUID | str, float] = {}
    for row in rows:
        inc_id = row[0]
        candidates.append(
            CandidateIncident(
                incident_id=inc_id,
                category=Category(row[1]),
                status=WorkflowStatus(row[2]),
                created_at=row[3],
                anchor_lat=float(row[4]),
                anchor_lon=float(row[5]),
            )
        )
        distances[inc_id] = float(row[6])

    return candidates, distances


def submit_complaint_in_transaction(
    session: Session,
    *,
    citizen_id: uuid.UUID,
    category: Category,
    lat: float,
    lon: float,
    gps_accuracy_m: float | None,
    complaint_text: str,
    idempotency_key: str,
    ai_hazard: bool = False,
    ai_category: Category | None = None,
    ai_summary_en: str | None = None,
    ai_confidence: float | None = None,
    clock: Callable[[], datetime] = default_utc_clock,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> IntakeResult:
    """Create a complaint and cluster or create its master incident atomically.

    Must be called inside an active database transaction. Acquires a PostgreSQL
    transaction-scoped advisory lock per category so concurrent reports for the
    same location serialize and produce a single master incident.
    """
    existing_complaint = session.scalar(
        select(Complaint).where(Complaint.idempotency_key == idempotency_key)
    )
    if existing_complaint is not None:
        if existing_complaint.citizen_id != citizen_id:
            raise ValueError("Idempotency key belongs to a different citizen")
        existing_incident = session.get(Incident, existing_complaint.incident_id)
        if existing_incident is None:
            raise RuntimeError("Complaint references missing incident")
        return IntakeResult(
            complaint=existing_complaint,
            incident=existing_incident,
            decision=ClusteringDecision(
                action=ClusteringAction.MERGE_EXISTING,
                target_incident_id=existing_incident.id,
                needs_review=existing_complaint.needs_review,
            ),
            created=False,
        )

    effective_category = ai_category or category
    session.execute(
        text("SELECT pg_advisory_xact_lock(:ns, :cat_id)"),
        {
            "ns": config.advisory_lock_namespace,
            "cat_id": CATEGORY_LOCK_IDS[effective_category],
        },
    )

    now_utc = ensure_utc(clock())
    ward_id = assign_ward_id_for_point(session, lat=lat, lon=lon)
    near_poi = _is_near_sensitive_poi(
        session, lat=lat, lon=lon, radius_m=config.poi_proximity_radius_m
    )
    base_urgency = compute_urgency(
        category=category,
        near_hospital_or_school=near_poi,
        has_hazard=detect_hazard(complaint_text, config=config),
        config=config,
    )
    ai_computed_urgency = compute_urgency(
        category=effective_category,
        near_hospital_or_school=near_poi,
        has_hazard=ai_hazard or detect_hazard(complaint_text, config=config),
        config=config,
    )
    urgency = compute_urgency(
        category=category,
        near_hospital_or_school=near_poi,
        has_hazard=detect_hazard(complaint_text, config=config),
        ai_suggested_urgency=(
            ai_computed_urgency
            if config.urgency_order.index(ai_computed_urgency)
            > config.urgency_order.index(base_urgency)
            else None
        ),
        config=config,
    )

    candidates, distances = _load_nearby_candidates(
        session,
        category=effective_category,
        lat=lat,
        lon=lon,
        radius_m=config.cluster_radius_m,
    )

    decision = decide_clustering(
        category=effective_category,
        lat=lat,
        lon=lon,
        gps_accuracy_m=gps_accuracy_m,
        candidates=candidates,
        distances_m=distances,
        config=config,
    )

    point_wkt = f"SRID=4326;POINT({lon} {lat})"

    if decision.action == ClusteringAction.MERGE_EXISTING:
        incident = session.get(Incident, decision.target_incident_id)
        if incident is None:
            raise RuntimeError("Cluster target incident not found")
        order = config.urgency_order
        if order.index(urgency) > order.index(Urgency(incident.urgency)):
            incident.urgency = urgency.value
            incident.updated_at = now_utc
    else:
        incident = Incident(
            id=uuid.uuid4(),
            ward_id=ward_id,
            anchor_point=point_wkt,
            category=effective_category.value,
            urgency=urgency.value,
            status=WorkflowStatus.SUBMITTED.value,
            needs_review=decision.needs_review,
            review_reason=decision.review_reason,
            related_incident_id=(
                uuid.UUID(str(decision.related_incident_id))
                if decision.related_incident_id is not None
                else None
            ),
            link_type=decision.link_type,
            resolve_attempt=0,
            sla_hours=config.sla_hours_for(effective_category),
            sla_escalated=False,
            version=1,
            ai_summary_en=ai_summary_en,
            ai_category=ai_category.value if ai_category else None,
            ai_confidence=ai_confidence,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(incident)
        session.flush()

        session.add(
            StatusEvent(
                id=uuid.uuid4(),
                incident_id=incident.id,
                actor_id=citizen_id,
                from_status=None,
                to_status=WorkflowStatus.SUBMITTED.value,
                reason=decision.link_type or decision.review_reason,
                created_at=now_utc,
            )
        )

    complaint = Complaint(
        id=uuid.uuid4(),
        incident_id=incident.id,
        citizen_id=citizen_id,
        point=point_wkt,
        gps_accuracy_m=gps_accuracy_m,
        text=complaint_text,
        status=incident.status,
        filing_status=FilingStatus.QUEUED.value,
        needs_review=decision.needs_review,
        idempotency_key=idempotency_key,
        tracking_token=secrets.token_urlsafe(12),
        created_at=now_utc,
    )
    session.add(complaint)
    session.flush()

    settings = get_settings()
    adapter_name = (
        "mock_portal"
        if settings.demo_mode and settings.portal_adapter_mode != "manual"
        else "manual_assisted"
    )
    session.add(
        FilingJob(
            id=uuid.uuid4(),
            complaint_id=complaint.id,
            incident_id=incident.id,
            status=FilingStatus.QUEUED.value,
            adapter_name=adapter_name,
            attempt_count=0,
            created_at=now_utc,
            updated_at=now_utc,
        )
    )
    session.flush()

    return IntakeResult(
        complaint=complaint,
        incident=incident,
        decision=decision,
        created=True,
    )
