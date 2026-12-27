"""Idempotent SAMPLE seed script for Kanpur pilot foundation (Phase 2).

WARNING: All seeded wards and POIs are synthetic SAMPLE placeholders for local
development and testing only. Replace sample wards with real municipal boundaries
using `python -m app.services.wards <path-to-wards.geojson>`.
"""

import argparse
import json
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.domain.enums import PoiType, UserRole
from app.models import User, Ward
from app.security import hash_password
from app.services.wards import import_wards_from_geojson

# 4 adjacent SAMPLE ward polygons centered around Kanpur (26.45, 80.33).
# Shared boundary at lat=26.45 and lon=80.33 allows deterministic boundary testing.
SAMPLE_WARDS_GEOJSON: dict[str, object] = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "code": "SAMPLE-KANPUR-NW",
                "name": "SAMPLE Ward 1 (North-West Placeholder)",
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [80.3100, 26.4500],
                        [80.3300, 26.4500],
                        [80.3300, 26.4700],
                        [80.3100, 26.4700],
                        [80.3100, 26.4500],
                    ]
                ],
            },
        },
        {
            "type": "Feature",
            "properties": {
                "code": "SAMPLE-KANPUR-NE",
                "name": "SAMPLE Ward 2 (North-East Placeholder)",
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [80.3300, 26.4500],
                        [80.3500, 26.4500],
                        [80.3500, 26.4700],
                        [80.3300, 26.4700],
                        [80.3300, 26.4500],
                    ]
                ],
            },
        },
        {
            "type": "Feature",
            "properties": {
                "code": "SAMPLE-KANPUR-SW",
                "name": "SAMPLE Ward 3 (South-West Placeholder)",
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [80.3100, 26.4300],
                        [80.3300, 26.4300],
                        [80.3300, 26.4500],
                        [80.3100, 26.4500],
                        [80.3100, 26.4300],
                    ]
                ],
            },
        },
        {
            "type": "Feature",
            "properties": {
                "code": "SAMPLE-KANPUR-SE",
                "name": "SAMPLE Ward 4 (South-East Placeholder)",
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [80.3300, 26.4300],
                        [80.3500, 26.4300],
                        [80.3500, 26.4500],
                        [80.3300, 26.4500],
                        [80.3300, 26.4300],
                    ]
                ],
            },
        },
    ],
}

SAMPLE_POIS: tuple[dict[str, object], ...] = (
    {
        "name": "SAMPLE District Hospital North",
        "poi_type": PoiType.HOSPITAL.value,
        "lat": 26.4600,
        "lon": 80.3200,
    },
    {
        "name": "SAMPLE Community Health Centre South",
        "poi_type": PoiType.HOSPITAL.value,
        "lat": 26.4400,
        "lon": 80.3400,
    },
    {
        "name": "SAMPLE Government High School East",
        "poi_type": PoiType.SCHOOL.value,
        "lat": 26.4600,
        "lon": 80.3400,
    },
    {
        "name": "SAMPLE Primary School West",
        "poi_type": PoiType.SCHOOL.value,
        "lat": 26.4400,
        "lon": 80.3200,
    },
)


def _upsert_sample_wards(session: Session) -> dict[str, uuid.UUID]:
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".geojson", encoding="utf-8", delete=False
    ) as tmp:
        json.dump(SAMPLE_WARDS_GEOJSON, tmp)
        tmp_path = Path(tmp.name)

    try:
        import_wards_from_geojson(
            session,
            tmp_path,
            replace_existing=False,
            is_sample=True,
        )
    finally:
        tmp_path.unlink(missing_ok=True)

    wards = session.scalars(select(Ward)).all()
    return {ward.code: ward.id for ward in wards}


def _upsert_sample_pois(session: Session) -> None:
    now = datetime.now(UTC)
    for poi in SAMPLE_POIS:
        session.execute(
            text(
                """
                INSERT INTO pois (id, name, poi_type, is_sample, location, created_at)
                VALUES (
                    :id,
                    :name,
                    :poi_type,
                    true,
                    ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                    :now
                )
                ON CONFLICT (name, poi_type) DO UPDATE SET
                    is_sample = true,
                    location = EXCLUDED.location
                """
            ),
            {
                "id": uuid.uuid4(),
                "name": poi["name"],
                "poi_type": poi["poi_type"],
                "lat": poi["lat"],
                "lon": poi["lon"],
                "now": now,
            },
        )


def _upsert_user(
    session: Session,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    password: str,
    ward_id: uuid.UUID | None = None,
    department: str | None = None,
) -> None:
    existing = session.scalar(select(User).where(User.email == email))
    if existing is not None:
        existing.full_name = full_name
        existing.role = role.value
        existing.password_hash = hash_password(password)
        existing.ward_id = ward_id
        existing.department = department
        existing.is_active = True
        return

    session.add(
        User(
            id=uuid.uuid4(),
            email=email,
            full_name=full_name,
            role=role.value,
            password_hash=hash_password(password),
            ward_id=ward_id,
            department=department,
            is_active=True,
            created_at=datetime.now(UTC),
        )
    )


def seed_all(session: Session) -> None:
    """Idempotently seed SAMPLE wards, SAMPLE POIs, 1 admin, and 2 officers."""
    settings = get_settings()
    if settings.environment.strip().lower() in {"production", "prod"}:
        raise RuntimeError("SAMPLE seed_all cannot run when ENVIRONMENT is production")
    missing = [
        name
        for name, val in (
            ("SEED_ADMIN_PASSWORD", settings.seed_admin_password),
            ("SEED_OFFICER_1_PASSWORD", settings.seed_officer_1_password),
            ("SEED_OFFICER_2_PASSWORD", settings.seed_officer_2_password),
        )
        if not val
    ]
    if missing:
        raise RuntimeError(
            f"Missing required seed password environment variable(s): {', '.join(missing)}"
        )

    ward_ids = _upsert_sample_wards(session)
    _upsert_sample_pois(session)

    _upsert_user(
        session,
        email=settings.seed_admin_email,
        full_name="SAMPLE Platform Admin",
        role=UserRole.ADMIN,
        password=settings.seed_admin_password or "",
    )
    _upsert_user(
        session,
        email=settings.seed_officer_1_email,
        full_name="SAMPLE Officer Sanitation NW",
        role=UserRole.OFFICER,
        password=settings.seed_officer_1_password or "",
        ward_id=ward_ids["SAMPLE-KANPUR-NW"],
        department="Sanitation & Solid Waste",
    )
    _upsert_user(
        session,
        email=settings.seed_officer_2_email,
        full_name="SAMPLE Officer Roads & Water NE",
        role=UserRole.OFFICER,
        password=settings.seed_officer_2_password or "",
        ward_id=ward_ids["SAMPLE-KANPUR-NE"],
        department="Public Works & Water",
    )
    session.flush()


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint: python -m app.seed [--skip-in-prod]."""
    parser = argparse.ArgumentParser(description="Seed SAMPLE Kanpur fixtures")
    parser.add_argument(
        "--skip-in-prod",
        action="store_true",
        help="Exit 0 without seeding when ENVIRONMENT is production",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.skip_in_prod and settings.environment.strip().lower() in {
        "production",
        "prod",
    }:
        print("Skipping SAMPLE seed because ENVIRONMENT is production.")
        return

    engine = get_engine()
    if engine is None:
        raise SystemExit("DATABASE_URL is not configured")

    with Session(engine) as session:
        with session.begin():
            seed_all(session)
    print("Seeded SAMPLE wards, SAMPLE POIs, 1 admin, and 2 officers.")


if __name__ == "__main__":
    main()
