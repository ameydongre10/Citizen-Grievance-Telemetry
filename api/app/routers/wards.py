"""Ward lookup and rolling 30-day ward leaderboard endpoints."""

import json
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.auth import AuthenticatedPrincipal, require_staff
from app.db import get_db
from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import UserRole, WorkflowStatus
from app.domain.ward_score import WardIncidentRecord, compute_ward_score
from app.errors import AppError
from app.models import Incident, StatusEvent, Ward
from app.schemas import WardLeaderboardEntry, WardLookupResponse, WardSummary
from app.services.wards import assign_ward_id_for_point

router = APIRouter(prefix="/wards", tags=["wards"])


def validate_city_coordinates(
    lat: float,
    lng: float,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> None:
    """Validate geographic coordinates and ensure they lie inside the Kanpur pilot area."""
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_COORDINATES",
            message="Latitude or longitude is out of valid geographic range",
            fields={"lat": "Must be between -90 and 90", "lng": "Must be between -180 and 180"},
        )
    if not (
        config.city_lat_min <= lat <= config.city_lat_max
        and config.city_lon_min <= lng <= config.city_lon_max
    ):
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="COORDINATES_OUTSIDE_CITY",
            message="Coordinates are outside the Kanpur pilot service area",
            fields={
                "lat": f"Expected within [{config.city_lat_min}, {config.city_lat_max}]",
                "lng": f"Expected within [{config.city_lon_min}, {config.city_lon_max}]",
            },
        )


@router.get("/lookup", response_model=WardLookupResponse)
def lookup_ward(
    lat: float = Query(...),
    lng: float = Query(...),
    session: Session = Depends(get_db),
) -> WardLookupResponse:
    """Resolve the ward polygon covering (lat, lng), or unassigned if outside every ward."""
    validate_city_coordinates(lat, lng)
    ward_id = assign_ward_id_for_point(session, lat=lat, lon=lng)
    if ward_id is None:
        return WardLookupResponse(assigned=False, ward=None)

    ward = session.get(Ward, ward_id)
    if ward is None:
        return WardLookupResponse(assigned=False, ward=None)
    return WardLookupResponse(
        assigned=True,
        ward=WardSummary(
            id=ward.id,
            code=ward.code,
            name=ward.name,
            is_sample=ward.is_sample,
        ),
    )


@router.get("/leaderboard", response_model=list[WardLeaderboardEntry])
def ward_leaderboard(
    session: Session = Depends(get_db),
) -> list[WardLeaderboardEntry]:
    """Compute rolling 30-day ward scores using Phase 2 compute_ward_score."""
    now_utc = datetime.now(UTC)
    window_start = now_utc - timedelta(days=DEFAULT_RULES_CONFIG.ward_score_window_days)

    wards = session.scalars(select(Ward).order_by(Ward.code.asc())).all()
    incidents = session.scalars(
        select(Incident).where(
            Incident.ward_id.is_not(None),
            Incident.created_at >= window_start,
        )
    ).all()

    incident_ids = [inc.id for inc in incidents]
    reopen_counts: dict[object, int] = {}

    if incident_ids:
        reopen_rows = session.execute(
            select(StatusEvent.incident_id, func.count())
            .where(
                StatusEvent.incident_id.in_(incident_ids),
                StatusEvent.to_status == WorkflowStatus.REOPENED.value,
            )
            .group_by(StatusEvent.incident_id)
        ).all()
        reopen_counts = {row[0]: int(row[1]) for row in reopen_rows}

    by_ward: dict[object, list[WardIncidentRecord]] = defaultdict(list)
    for inc in incidents:
        reopens = reopen_counts.get(inc.id, 0)
        by_ward[inc.ward_id].append(
            WardIncidentRecord(
                created_at=inc.created_at,
                sla_hours=inc.sla_hours,
                status=WorkflowStatus(inc.status),
                resolved_at=inc.resolved_at,
                closed_at=inc.closed_at,
                reopened_count=reopens,
                fake_closure_count=reopens,
            )
        )

    entries: list[WardLeaderboardEntry] = []
    for ward in wards:
        ward_items = by_ward.get(ward.id, [])
        score_res = compute_ward_score(ward_items, clock=lambda: now_utc)
        false_closure_rate = (
            round((score_res.fake_closures / score_res.total_items) * 100.0, 2)
            if score_res.total_items > 0
            else None
        )
        entries.append(
            WardLeaderboardEntry(
                ward=WardSummary(
                    id=ward.id,
                    code=ward.code,
                    name=ward.name,
                    is_sample=ward.is_sample,
                ),
                rank=None,
                total_items=score_res.total_items,
                score=score_res.score,
                display_label=score_res.display_label,
                speed_score=score_res.speed_score,
                sla_compliance_score=score_res.sla_compliance_score,
                verification_pass_rate_score=score_res.verification_pass_rate_score,
                fake_closures=score_res.fake_closures,
                false_closure_rate=false_closure_rate,
                penalty_points=score_res.penalty_points,
                missing_factors=list(score_res.missing_factors),
            )
        )

    entries.sort(
        key=lambda e: (e.score is None, -(e.score or 0.0), e.ward.code),
    )
    rank_counter = 1
    ranked_entries: list[WardLeaderboardEntry] = []
    for entry in entries:
        if entry.score is not None:
            ranked_entries.append(entry.model_copy(update={"rank": rank_counter}))
            rank_counter += 1
        else:
            ranked_entries.append(entry)
    return ranked_entries


@router.get("/geojson")
def wards_geojson(
    ward_id: uuid.UUID | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict[str, object]:
    """Return ward boundary polygons as GeoJSON (officers scoped to their ward)."""
    effective_ward_id = ward_id
    if principal.role == UserRole.OFFICER:
        if principal.ward_id is None:
            return {"type": "FeatureCollection", "features": []}
        if ward_id is not None and ward_id != principal.ward_id:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="WARD_FORBIDDEN",
                message="Officers can only access their assigned ward boundary",
                fields={"ward_id": "Not authorized for requested ward"},
            )
        effective_ward_id = principal.ward_id

    if effective_ward_id is not None:
        rows = session.execute(
            text(
                "SELECT id, code, name, is_sample, ST_AsGeoJSON(boundary) AS geom "
                "FROM wards WHERE id = :wid ORDER BY code ASC"
            ),
            {"wid": effective_ward_id},
        ).all()
    else:
        rows = session.execute(
            text(
                "SELECT id, code, name, is_sample, ST_AsGeoJSON(boundary) AS geom "
                "FROM wards ORDER BY code ASC"
            )
        ).all()

    features = [
        {
            "type": "Feature",
            "properties": {
                "id": str(row[0]),
                "code": row[1],
                "name": row[2],
                "is_sample": bool(row[3]),
            },
            "geometry": json.loads(row[4]),
        }
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features}
