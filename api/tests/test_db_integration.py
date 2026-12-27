"""PostgreSQL + PostGIS integration tests for Phase 2 schema, concurrency, and seed.

These tests verify:
- Alembic migrations on a clean database
- Idempotent seed execution (twice with zero duplicates)
- Concurrent duplicate reports creating ONE incident via pg_advisory_xact_lock
- PostGIS ward lookup outside all wards (None) and on shared boundary (deterministic)
- Verification uniqueness per citizen per resolve attempt
- Append-only trigger on status_events
- GeoJSON ward replacement import
"""

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError, InternalError, ProgrammingError
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.domain.enums import Category, UserRole, WorkflowStatus
from app.models import Complaint, Poi, StatusEvent, User, Verification, Ward
from app.seed import seed_all
from app.services.intake import submit_complaint_in_transaction
from app.services.wards import assign_ward_id_for_point, import_wards_from_geojson
from app.services.workflow import apply_incident_transition


def _get_test_db_url() -> str | None:
    url = os.environ.get("TEST_DATABASE_URL") or get_settings().database_url
    if not url:
        return None
    try:
        eng = create_engine(url, pool_pre_ping=True)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        return url
    except Exception:
        return None


DB_URL = _get_test_db_url()
pytestmark = pytest.mark.skipif(
    DB_URL is None,
    reason="PostgreSQL + PostGIS DB not reachable; start docker compose DB for integration tests",
)


@pytest.fixture(scope="module")
def pg_engine():
    assert DB_URL is not None
    os.environ["DATABASE_URL"] = DB_URL
    os.environ.setdefault("SEED_ADMIN_PASSWORD", "test_seed_admin_pw")
    os.environ.setdefault("SEED_OFFICER_1_PASSWORD", "test_seed_off1_pw")
    os.environ.setdefault("SEED_OFFICER_2_PASSWORD", "test_seed_off2_pw")
    get_settings.cache_clear()

    engine = create_engine(DB_URL, pool_pre_ping=True)
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", DB_URL)

    # Reset cleanly and migrate from empty DB
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    yield engine
    engine.dispose()


def test_seed_runs_twice_without_duplicates(pg_engine) -> None:
    """Running seed_all twice creates exactly 4 wards, 4 POIs, 1 admin, and 2 officers."""
    with Session(pg_engine) as session:
        with session.begin():
            seed_all(session)
    with Session(pg_engine) as session:
        with session.begin():
            seed_all(session)

    with Session(pg_engine) as session:
        ward_count = session.scalar(select(func.count()).select_from(Ward))
        poi_count = session.scalar(select(func.count()).select_from(Poi))
        admin_count = session.scalar(
            select(func.count()).select_from(User).where(User.role == UserRole.ADMIN.value)
        )
        officer_count = session.scalar(
            select(func.count()).select_from(User).where(User.role == UserRole.OFFICER.value)
        )
        assert ward_count == 4
        assert poi_count == 4
        assert admin_count == 1
        assert officer_count == 2


def test_ward_assignment_outside_and_shared_boundary(pg_engine) -> None:
    """Point outside all wards is unassigned; point on shared boundary is deterministic."""
    with Session(pg_engine) as session:
        # Outside all 4 sample rectangles (Kanpur grid spans lat 26.43..26.47, lon 80.31..80.35)
        outside = assign_ward_id_for_point(session, lat=26.9000, lon=80.9000)
        assert outside is None

        # Exact shared boundary between all 4 sample polygons: lat=26.45, lon=80.33
        first_pick = assign_ward_id_for_point(session, lat=26.4500, lon=80.3300)
        second_pick = assign_ward_id_for_point(session, lat=26.4500, lon=80.3300)
        assert first_pick is not None
        assert first_pick == second_pick

        picked_ward = session.get(Ward, first_pick)
        assert picked_ward is not None
        # Alphabetical deterministic code among SAMPLE-KANPUR-{NE,NW,SE,SW} is NE
        assert picked_ward.code == "SAMPLE-KANPUR-NE"


def test_concurrent_same_spot_reports_create_one_incident(pg_engine) -> None:
    """Two simultaneous reports for the same spot create ONE incident via advisory lock."""
    with Session(pg_engine) as session:
        with session.begin():
            c1 = User(
                id=uuid.uuid4(),
                email=f"citizen1-{uuid.uuid4()}@example.local",
                full_name="Citizen One",
                role=UserRole.CITIZEN.value,
                created_at=datetime.now(UTC),
            )
            c2 = User(
                id=uuid.uuid4(),
                email=f"citizen2-{uuid.uuid4()}@example.local",
                full_name="Citizen Two",
                role=UserRole.CITIZEN.value,
                created_at=datetime.now(UTC),
            )
            session.add_all([c1, c2])
            c1_id, c2_id = c1.id, c2.id

    lat, lon = 26.4620, 80.3220

    def _submit(citizen_id: uuid.UUID, key: str) -> uuid.UUID:
        with Session(pg_engine) as s:
            with s.begin():
                res = submit_complaint_in_transaction(
                    s,
                    citizen_id=citizen_id,
                    category=Category.POTHOLE,
                    lat=lat,
                    lon=lon,
                    gps_accuracy_m=12.0,
                    complaint_text="Deep pothole on main road",
                    idempotency_key=key,
                )
                return res.incident.id

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit, c1_id, f"concurrent-1-{uuid.uuid4()}")
        f2 = pool.submit(_submit, c2_id, f"concurrent-2-{uuid.uuid4()}")
        inc1_id = f1.result()
        inc2_id = f2.result()

    assert inc1_id == inc2_id

    with Session(pg_engine) as session:
        complaint_count = session.scalar(
            select(func.count()).select_from(Complaint).where(Complaint.incident_id == inc1_id)
        )
        assert complaint_count == 2


def test_verification_unique_and_status_events_append_only(pg_engine) -> None:
    """Verification unique constraint & status_events append-only DB trigger are enforced."""
    with Session(pg_engine) as session:
        with session.begin():
            citizen = User(
                id=uuid.uuid4(),
                email=f"verifier-{uuid.uuid4()}@example.local",
                full_name="Citizen Verifier",
                role=UserRole.CITIZEN.value,
                created_at=datetime.now(UTC),
            )
            session.add(citizen)
            session.flush()

            intake = submit_complaint_in_transaction(
                session,
                citizen_id=citizen.id,
                category=Category.STREETLIGHT,
                lat=26.4350,
                lon=80.3150,
                gps_accuracy_m=8.0,
                complaint_text="Streetlight out",
                idempotency_key=f"verify-test-{uuid.uuid4()}",
            )
            incident = intake.incident
            apply_incident_transition(
                session, incident=incident, target_status=WorkflowStatus.ASSIGNED
            )
            apply_incident_transition(
                session,
                incident=incident,
                target_status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
            )
            inc_id = incident.id
            cit_id = citizen.id

    # Duplicate verification on same resolve_attempt=1 must fail
    with Session(pg_engine) as session:
        with session.begin():
            session.add(
                Verification(
                    id=uuid.uuid4(),
                    incident_id=inc_id,
                    citizen_id=cit_id,
                    resolve_attempt=1,
                    verified=False,
                    comment="Still dark",
                    created_at=datetime.now(UTC),
                )
            )
    with pytest.raises(IntegrityError):
        with Session(pg_engine) as session:
            with session.begin():
                session.add(
                    Verification(
                        id=uuid.uuid4(),
                        incident_id=inc_id,
                        citizen_id=cit_id,
                        resolve_attempt=1,
                        verified=True,
                        comment="Duplicate vote",
                        created_at=datetime.now(UTC),
                    )
                )

    # Append-only trigger blocks UPDATE on status_events
    with pytest.raises((InternalError, ProgrammingError), match="append-only"):
        with Session(pg_engine) as session:
            with session.begin():
                event = session.scalar(
                    select(StatusEvent).where(StatusEvent.incident_id == inc_id)
                )
                assert event is not None
                session.execute(
                    text("UPDATE status_events SET reason = 'tampered' WHERE id = :id"),
                    {"id": event.id},
                )


def test_geojson_ward_import_replaces_sample_wards(pg_engine, tmp_path: Path) -> None:
    """Importing a GeoJSON file replaces sample ward polygons with imported ones."""
    geojson_file = tmp_path / "real_wards.geojson"
    geojson_file.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"code": "KNP-01", "name": "Imported Ward 1"},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [80.30, 26.40],
                                    [80.36, 26.40],
                                    [80.36, 26.48],
                                    [80.30, 26.48],
                                    [80.30, 26.40],
                                ]
                            ],
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with Session(pg_engine) as session:
        with session.begin():
            count = import_wards_from_geojson(session, geojson_file, replace_existing=True)
            assert count == 1

    with Session(pg_engine) as session:
        wards = session.scalars(select(Ward)).all()
        assert len(wards) == 1
        assert wards[0].code == "KNP-01"
        assert wards[0].is_sample is False

    # Restore strictly the 4 sample wards after the import test
    with Session(pg_engine) as session:
        with session.begin():
            session.execute(text("UPDATE users SET ward_id = NULL WHERE ward_id IS NOT NULL"))
            session.execute(text("UPDATE incidents SET ward_id = NULL WHERE ward_id IS NOT NULL"))
            session.execute(text("DELETE FROM wards"))
            seed_all(session)
