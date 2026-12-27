"""Municipal GIS Dashboard KPI summary and bounds-filtered map endpoints."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.auth import AuthenticatedPrincipal, require_staff
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG
from app.domain.enums import Category, SlaBand, Urgency, UserRole, WorkflowStatus
from app.domain.impact import compute_impact
from app.domain.sla import evaluate_sla
from app.errors import AppError
from app.models import Complaint, Incident, StatusEvent
from app.schemas import DashboardMapResponse, DashboardSummaryResponse, MapIncidentPin

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

OPEN_STATUSES = (
    WorkflowStatus.SUBMITTED.value,
    WorkflowStatus.ASSIGNED.value,
    WorkflowStatus.REOPENED.value,
)


def _resolve_scoped_ward_id(
    principal: AuthenticatedPrincipal, ward_id: uuid.UUID | None
) -> uuid.UUID | None:
    if principal.role == UserRole.OFFICER:
        if ward_id is not None and ward_id != principal.ward_id:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="WARD_FORBIDDEN",
                message="Officers can only access their assigned ward",
                fields={"ward_id": "Not authorized for requested ward"},
            )
        return principal.ward_id
    return ward_id


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    ward_id: uuid.UUID | None = Query(default=None),
    category: Category | None = Query(default=None),
    status_filter: WorkflowStatus | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Compute live KPI counts (open, at risk, breached, fake closures) from DB."""
    if principal.role == UserRole.OFFICER and principal.ward_id is None:
        return DashboardSummaryResponse(
            open_count=0,
            at_risk_count=0,
            breached_count=0,
            fake_closures_count=0,
            generated_at_utc=datetime.now(UTC),
        )

    effective_ward = _resolve_scoped_ward_id(principal, ward_id)
    now_utc = datetime.now(UTC)

    stmt = select(Incident)
    if effective_ward is not None:
        stmt = stmt.where(Incident.ward_id == effective_ward)
    if category is not None:
        stmt = stmt.where(Incident.category == category.value)
    if status_filter is not None:
        stmt = stmt.where(Incident.status == status_filter.value)
    if date_from is not None:
        stmt = stmt.where(Incident.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Incident.created_at <= date_to)

    incidents = session.scalars(stmt).all()
    open_count = 0
    at_risk_count = 0
    breached_count = 0

    for inc in incidents:
        if inc.status in OPEN_STATUSES:
            open_count += 1
            sla = evaluate_sla(
                created_at=inc.created_at,
                sla_hours=inc.sla_hours,
                status=WorkflowStatus(inc.status),
                resolved_at=inc.resolved_at,
                closed_at=inc.closed_at,
                clock=lambda n=now_utc: n,
            )
            if sla.band == SlaBand.RED:
                breached_count += 1
            elif sla.band == SlaBand.AMBER:
                at_risk_count += 1

    incident_ids = [inc.id for inc in incidents]
    fake_closures_count = 0
    if incident_ids:
        fake_closures_count = (
            session.scalar(
                select(func.count())
                .select_from(StatusEvent)
                .where(
                    StatusEvent.incident_id.in_(incident_ids),
                    StatusEvent.to_status == WorkflowStatus.REOPENED.value,
                )
            )
            or 0
        )

    return DashboardSummaryResponse(
        open_count=open_count,
        at_risk_count=at_risk_count,
        breached_count=breached_count,
        fake_closures_count=int(fake_closures_count),
        generated_at_utc=now_utc,
    )


@router.get("/map", response_model=DashboardMapResponse)
def get_dashboard_map(
    min_lat: float = Query(default=DEFAULT_RULES_CONFIG.city_lat_min),
    max_lat: float = Query(default=DEFAULT_RULES_CONFIG.city_lat_max),
    min_lng: float = Query(default=DEFAULT_RULES_CONFIG.city_lon_min),
    max_lng: float = Query(default=DEFAULT_RULES_CONFIG.city_lon_max),
    ward_id: uuid.UUID | None = Query(default=None),
    category: Category | None = Query(default=None),
    status_filter: WorkflowStatus | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> DashboardMapResponse:
    """Load incidents within map bounding box using PostGIS spatial index."""
    now_utc = datetime.now(UTC)
    if principal.role == UserRole.OFFICER and principal.ward_id is None:
        return DashboardMapResponse(
            pins=[], total_in_bounds=0, truncated=False, generated_at_utc=now_utc
        )

    effective_ward = _resolve_scoped_ward_id(principal, ward_id)

    where_clauses = [
        "ST_Intersects("
        "anchor_point::geometry, "
        "ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326)"
        ")"
    ]
    params: dict[str, object] = {
        "min_lat": min_lat,
        "max_lat": max_lat,
        "min_lng": min_lng,
        "max_lng": max_lng,
        "limit_plus": limit + 1,
    }
    if effective_ward is not None:
        where_clauses.append("ward_id = :ward_id")
        params["ward_id"] = effective_ward
    if category is not None:
        where_clauses.append("category = :category")
        params["category"] = category.value
    if status_filter is not None:
        where_clauses.append("status = :status")
        params["status"] = status_filter.value
    if date_from is not None:
        where_clauses.append("created_at >= :date_from")
        params["date_from"] = date_from
    if date_to is not None:
        where_clauses.append("created_at <= :date_to")
        params["date_to"] = date_to

    where_sql = " AND ".join(where_clauses)
    total_in_bounds = (
        session.execute(
            text(f"SELECT COUNT(*) FROM incidents WHERE {where_sql}"), params
        ).scalar()
        or 0
    )

    rows = session.execute(
        text(
            f"""
            SELECT
                id,
                ST_Y(anchor_point::geometry) AS lat,
                ST_X(anchor_point::geometry) AS lng,
                category,
                urgency,
                status,
                sla_hours,
                ward_id,
                created_at,
                resolved_at,
                closed_at
            FROM incidents
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT :limit_plus
            """
        ),
        params,
    ).all()

    truncated = len(rows) > limit
    selected_rows = rows[:limit]
    inc_ids = [row[0] for row in selected_rows]

    citizens_by_inc: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    if inc_ids:
        c_rows = session.execute(
            select(Complaint.incident_id, Complaint.citizen_id).where(
                Complaint.incident_id.in_(inc_ids)
            )
        ).all()
        for iid, cid in c_rows:
            citizens_by_inc[iid].append(cid)

    pins: list[MapIncidentPin] = []
    for row in selected_rows:
        iid = row[0]
        inc_status = WorkflowStatus(row[5])
        sla = evaluate_sla(
            created_at=row[8],
            sla_hours=int(row[6]),
            status=inc_status,
            resolved_at=row[9],
            closed_at=row[10],
            clock=lambda n=now_utc: n,
        )
        impact = compute_impact(citizens_by_inc.get(iid, []))
        pins.append(
            MapIncidentPin(
                id=iid,
                lat=float(row[1]),
                lng=float(row[2]),
                category=Category(row[3]),
                urgency=Urgency(row[4]),
                status=inc_status,
                sla_band=sla.band,
                sla_percent=round(sla.percent, 2),
                distinct_citizens=impact.distinct_citizens,
                is_hotspot=impact.is_hotspot,
                ward_id=row[7],
                created_at=row[8],
            )
        )

    return DashboardMapResponse(
        pins=pins,
        total_in_bounds=int(total_in_bounds),
        truncated=truncated,
        generated_at_utc=now_utc,
    )
