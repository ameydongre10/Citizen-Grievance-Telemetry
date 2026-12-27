"""Phase 7 backend tests for Municipal GIS Dashboard, Deduplication, Escalations & Leaderboard."""

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.domain.enums import Category, WorkflowStatus
from app.main import create_app
from app.models import Complaint, Incident, StatusEvent, Ward
from app.rate_limit import rate_limiter
from app.routers.complaints import get_gemini_client
from app.seed import seed_all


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
    reason="PostgreSQL + PostGIS DB not reachable; start docker compose DB for API tests",
)


class _StubGemini:
    def generate_triage_json(self, *, model: str, text: str, timeout_ms: int) -> str:
        lowered = text.lower()
        cat = "garbage"
        if "pothole" in lowered:
            cat = "pothole"
        elif "streetlight" in lowered:
            cat = "streetlight"
        return json.dumps(
            {
                "category": cat,
                "hazard": "manhole" in lowered,
                "summary_en": "Stubbed Phase 7 summary.",
                "confidence": 0.9,
            }
        )


@pytest.fixture(scope="module")
def dashboard_setup(tmp_path_factory):
    assert DB_URL is not None
    upload_dir = tmp_path_factory.mktemp("uploads_p7")
    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-phase7-32bytes"
    os.environ["GEMINI_API_KEY"] = "fake-key"
    os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"
    os.environ["UPLOAD_DIR"] = str(upload_dir)
    os.environ["SEED_ADMIN_PASSWORD"] = "test_p7_admin_pw"
    os.environ["SEED_OFFICER_1_PASSWORD"] = "test_p7_off1_pw"
    os.environ["SEED_OFFICER_2_PASSWORD"] = "test_p7_off2_pw"
    get_settings.cache_clear()

    engine = create_engine(DB_URL, pool_pre_ping=True)
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", DB_URL)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    with Session(engine) as session:
        with session.begin():
            seed_all(session)

    app = create_app()
    app.dependency_overrides[get_gemini_client] = lambda: _StubGemini()
    client = TestClient(app)
    yield client, engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    rate_limiter.reset()


def _citizen_headers(client: TestClient, phone: str) -> dict[str, str]:
    r1 = client.post("/auth/otp/request", json={"phone": phone})
    assert r1.status_code == 200
    r2 = client.post("/auth/otp/verify", json={"phone": phone, "code": "000000"})
    assert r2.status_code == 200
    return {"Authorization": f"Bearer {r2.json()['access_token']}"}


def _staff_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_complaint(
    client: TestClient,
    headers: dict[str, str],
    *,
    lat: float,
    lng: float,
    category: str = "garbage",
    text_body: str = "Overflowing waste bin near corner",
    gps_accuracy_m: float = 15.0,
) -> dict:
    res = client.post(
        "/complaints",
        headers=headers,
        data={
            "lat": str(lat),
            "lng": str(lng),
            "gps_accuracy_m": str(gps_accuracy_m),
            "category": category,
            "text": text_body,
            "idempotency_key": f"p7-{uuid.uuid4()}",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_dashboard_rejects_citizen_and_enforces_officer_ward_isolation(
    dashboard_setup,
) -> None:
    """Citizens get 403; officers cannot read or mutate another ward via query/path params."""
    client, engine = dashboard_setup
    cit_headers = _citizen_headers(client, "9111111111")
    off1_headers = _staff_headers(client, "officer1@kanpur-sample.local", "test_p7_off1_pw")
    off2_headers = _staff_headers(client, "officer2@kanpur-sample.local", "test_p7_off2_pw")
    admin_headers = _staff_headers(client, "admin@kanpur-sample.local", "test_p7_admin_pw")

    with Session(engine) as session:
        nw_ward = session.scalar(select(Ward).where(Ward.code == "SAMPLE-KANPUR-NW"))
        ne_ward = session.scalar(select(Ward).where(Ward.code == "SAMPLE-KANPUR-NE"))
        assert nw_ward is not None and ne_ward is not None
        nw_id, ne_id = nw_ward.id, ne_ward.id

    # Create one complaint in NW (officer 1's ward) and one in NE (officer 2's ward)
    nw_created = _create_complaint(client, cit_headers, lat=26.4600, lng=80.3200)
    ne_created = _create_complaint(client, cit_headers, lat=26.4600, lng=80.3400)

    # Citizens blocked from all dashboard endpoints
    blocked_calls: list[tuple[str, str, dict]] = [
        ("GET", "/dashboard/summary", {}),
        ("GET", "/dashboard/map", {}),
        ("GET", "/wards/geojson", {}),
        (
            "POST",
            f"/incidents/{nw_created['incident_id']}/detach",
            {
                "json": {
                    "complaint_id": nw_created["complaint_id"],
                    "version": 1,
                    "reason": "nope",
                }
            },
        ),
        (
            "POST",
            "/incidents/merge",
            {
                "json": {
                    "source_incident_id": nw_created["incident_id"],
                    "source_version": 1,
                    "target_incident_id": ne_created["incident_id"],
                    "target_version": 1,
                    "reason": "nope",
                }
            },
        ),
    ]
    for method, url, kwargs in blocked_calls:
        resp = client.request(method, url, headers=cit_headers, **kwargs)
        assert resp.status_code == 403, f"Expected 403 on {url}, got {resp.status_code}"

    # Officer 1 attempting to view Officer 2's ward gets 403 WARD_FORBIDDEN everywhere
    for url in [
        f"/dashboard/summary?ward_id={ne_id}",
        f"/dashboard/map?ward_id={ne_id}",
        f"/wards/geojson?ward_id={ne_id}",
        f"/incidents?ward_id={ne_id}",
        f"/escalations?ward_id={ne_id}",
        f"/incidents/{ne_created['incident_id']}",
    ]:
        r = client.get(url, headers=off1_headers)
        assert r.status_code == 403, f"Expected 403 on {url}, got {r.status_code}"
        assert r.json()["code"] in {"WARD_FORBIDDEN", "FORBIDDEN"}

    # Officer 1 sees only NW geojson & NW map pins by default
    geo_off1 = client.get("/wards/geojson", headers=off1_headers)
    assert geo_off1.status_code == 200
    assert len(geo_off1.json()["features"]) == 1
    assert geo_off1.json()["features"][0]["properties"]["id"] == str(nw_id)

    map_off1 = client.get("/dashboard/map", headers=off1_headers)
    assert map_off1.status_code == 200
    pin_wards = {p["ward_id"] for p in map_off1.json()["pins"]}
    assert pin_wards == {str(nw_id)}

    # Cross-ward merge is rejected with 403 for both officer 1 and officer 2
    cross_merge = client.post(
        "/incidents/merge",
        headers=off2_headers,
        json={
            "source_incident_id": nw_created["incident_id"],
            "source_version": 1,
            "target_incident_id": ne_created["incident_id"],
            "target_version": 1,
            "reason": "Cross-ward forbidden check",
        },
    )
    assert cross_merge.status_code == 403

    # Admin sees all 4 SAMPLE wards in GeoJSON and pins across both wards
    geo_admin = client.get("/wards/geojson", headers=admin_headers)
    assert geo_admin.status_code == 200
    assert len(geo_admin.json()["features"]) == 4

    map_admin = client.get("/dashboard/map", headers=admin_headers)
    assert map_admin.status_code == 200
    assert {str(nw_id), str(ne_id)}.issubset(
        {p["ward_id"] for p in map_admin.json()["pins"]}
    )


def test_map_bounds_hotspots_kpi_and_escalations(dashboard_setup) -> None:
    """Verify map bounds spatial query, hotspot threshold (n>=5), KPIs, and escalation sort."""
    client, engine = dashboard_setup
    admin_headers = _staff_headers(client, "admin@kanpur-sample.local", "test_p7_admin_pw")

    # 5 distinct citizens report at exact NW coordinate -> hotspot n >= 5
    hotspot_inc_id: str | None = None
    for idx in range(5):
        h = _citizen_headers(client, f"922222220{idx}")
        out = _create_complaint(
            client,
            h,
            lat=26.4620,
            lng=80.3220,
            category="pothole",
            text_body=f"Deep pothole citizen #{idx}",
        )
        hotspot_inc_id = out["incident_id"]
    assert hotspot_inc_id is not None

    # Create a separate garbage incident at SW ward to test bounds filtering and SLA bands
    h_sw = _citizen_headers(client, "9222222299")
    sw_out = _create_complaint(
        client,
        h_sw,
        lat=26.4400,
        lng=80.3200,
        category="garbage",
        text_body="SW garbage bin overflow",
    )

    # Backdate hotspot incident (72h SLA) by 60h -> 83.3% (AMBER)
    # Backdate SW incident (12h SLA) by 15h -> 125% (RED) + fake closure event
    now = datetime.now(UTC)
    with Session(engine) as session:
        inc_hot = session.get(Incident, uuid.UUID(hotspot_inc_id))
        inc_sw = session.get(Incident, uuid.UUID(sw_out["incident_id"]))
        assert inc_hot is not None and inc_sw is not None
        inc_hot.created_at = now - timedelta(hours=60)
        inc_sw.created_at = now - timedelta(hours=15)
        inc_sw.status = WorkflowStatus.REOPENED.value
        session.add(
            StatusEvent(
                id=uuid.uuid4(),
                incident_id=inc_sw.id,
                actor_id=None,
                from_status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value,
                to_status=WorkflowStatus.REOPENED.value,
                reason="Test fake closure reopen",
                created_at=now - timedelta(hours=1),
            )
        )
        session.commit()

    # Bounds covering only NW (lat >= 26.45, lng <= 80.33) excludes SW incident
    nw_map = client.get(
        "/dashboard/map?min_lat=26.455&max_lat=26.470&min_lng=80.310&max_lng=80.330",
        headers=admin_headers,
    )
    assert nw_map.status_code == 200
    data = nw_map.json()
    pin_ids = {p["id"] for p in data["pins"]}
    assert hotspot_inc_id in pin_ids
    assert sw_out["incident_id"] not in pin_ids
    hotspot_pin = next(p for p in data["pins"] if p["id"] == hotspot_inc_id)
    assert hotspot_pin["distinct_citizens"] == 5
    assert hotspot_pin["is_hotspot"] is True
    assert hotspot_pin["sla_band"] == "AMBER"

    # KPI summary matches at least 1 breached, 1 at_risk, 1 fake closure
    summary = client.get("/dashboard/summary", headers=admin_headers)
    assert summary.status_code == 200
    s_json = summary.json()
    assert s_json["open_count"] >= 2
    assert s_json["at_risk_count"] >= 1
    assert s_json["breached_count"] >= 1
    assert s_json["fake_closures_count"] >= 1

    # Escalation queue sorted worst SLA% first -> SW Red (125%) comes before NW Amber (83.3%)
    esc = client.get("/escalations", headers=admin_headers)
    assert esc.status_code == 200
    esc_items = esc.json()
    esc_ids = [item["id"] for item in esc_items]
    assert sw_out["incident_id"] in esc_ids
    assert hotspot_inc_id in esc_ids
    assert esc_ids.index(sw_out["incident_id"]) < esc_ids.index(hotspot_inc_id)
    assert esc_items[0]["sla"]["percent"] >= esc_items[1]["sla"]["percent"]


def test_detach_and_merge_audit_version_conflict_and_guards(dashboard_setup) -> None:
    """Test deduplication detach and merge workflows, optimistic locking, and guards."""
    client, engine = dashboard_setup
    off1_headers = _staff_headers(client, "officer1@kanpur-sample.local", "test_p7_off1_pw")
    c1 = _citizen_headers(client, "9333333301")
    c2 = _citizen_headers(client, "9333333302")

    # Cluster two NW complaints together by exact coordinate + category
    r1 = _create_complaint(
        client,
        c1,
        lat=26.4660,
        lng=80.3260,
        category="streetlight",
        text_body="Dark alley streetlight broken",
    )
    r2 = _create_complaint(
        client,
        c2,
        lat=26.4661,
        lng=80.3261,
        category="streetlight",
        text_body="Dark alley streetlight live wire spark hazard on adjacent pole",
    )
    assert r1["incident_id"] == r2["incident_id"]
    shared_inc_id = r1["incident_id"]

    # Detail endpoint exposes anchor_lat/anchor_lng & both complaints
    detail = client.get(f"/incidents/{shared_inc_id}", headers=off1_headers)
    assert detail.status_code == 200
    d_json = detail.json()
    assert len(d_json["complaints"]) == 2
    assert d_json["anchor_lat"] == pytest.approx(26.4660, abs=1e-4)

    # Stale version rejected with 409 VERSION_CONFLICT
    stale_detach = client.post(
        f"/incidents/{shared_inc_id}/detach",
        headers=off1_headers,
        json={
            "complaint_id": r2["complaint_id"],
            "version": 999,
            "reason": "Stale version test",
        },
    )
    assert stale_detach.status_code == 409
    assert stale_detach.json()["code"] == "VERSION_CONFLICT"

    # Valid detach splits r2 into a new incident and audits both
    detach_res = client.post(
        f"/incidents/{shared_inc_id}/detach",
        headers=off1_headers,
        json={
            "complaint_id": r2["complaint_id"],
            "version": d_json["version"],
            "reason": "Different street pole",
        },
    )
    assert detach_res.status_code == 200, detach_res.text
    det = detach_res.json()
    new_inc_id = det["new_incident_id"]
    assert new_inc_id != shared_inc_id
    assert det["source_version"] == d_json["version"] + 1

    # Detaching the only remaining complaint from source is rejected (422)
    last_detach = client.post(
        f"/incidents/{shared_inc_id}/detach",
        headers=off1_headers,
        json={
            "complaint_id": r1["complaint_id"],
            "version": det["source_version"],
            "reason": "Should fail",
        },
    )
    assert last_detach.status_code == 422
    assert last_detach.json()["code"] == "CANNOT_DETACH_LAST_COMPLAINT"

    # Stale target version on merge returns 409
    stale_merge = client.post(
        "/incidents/merge",
        headers=off1_headers,
        json={
            "source_incident_id": new_inc_id,
            "source_version": 1,
            "target_incident_id": shared_inc_id,
            "target_version": 999,
            "reason": "Stale target check",
        },
    )
    assert stale_merge.status_code == 409

    # Valid merge moves r2 back into shared_inc_id and rejects source_incident
    merge_res = client.post(
        "/incidents/merge",
        headers=off1_headers,
        json={
            "source_incident_id": new_inc_id,
            "source_version": 1,
            "target_incident_id": shared_inc_id,
            "target_version": det["source_version"],
            "reason": "Confirmed same junction fault",
        },
    )
    assert merge_res.status_code == 200, merge_res.text
    assert merge_res.json()["moved_complaints_count"] == 1

    after_target = client.get(f"/incidents/{shared_inc_id}", headers=off1_headers).json()
    assert len(after_target["complaints"]) == 2
    assert any("Merged" in (ev["reason"] or "") for ev in after_target["timeline"])

    after_source = client.get(f"/incidents/{new_inc_id}", headers=off1_headers).json()
    assert after_source["status"] == WorkflowStatus.REJECTED.value

    with Session(engine) as session:
        linked_count = len(
            session.scalars(
                select(Complaint).where(Complaint.incident_id == uuid.UUID(shared_inc_id))
            ).all()
        )
        assert linked_count == 2


def test_ward_leaderboard_ranks_computable_and_excludes_insufficient_data(
    dashboard_setup,
) -> None:
    """Wards with < 5 items have display_label='Not enough data' and rank=None."""
    client, engine = dashboard_setup
    c = _citizen_headers(client, "9444444401")

    # Seed 5 resolved-within-SLA incidents in SAMPLE-KANPUR-SE so SE becomes ranked (#1)
    with Session(engine) as session:
        se_ward = session.scalar(select(Ward).where(Ward.code == "SAMPLE-KANPUR-SE"))
        assert se_ward is not None
        now = datetime.now(UTC)
        for _ in range(5):
            inc = Incident(
                id=uuid.uuid4(),
                ward_id=se_ward.id,
                anchor_point="SRID=4326;POINT(80.3400 26.4400)",
                category=Category.GARBAGE.value,
                urgency="Low",
                status=WorkflowStatus.VERIFIED_CLOSED.value,
                sla_hours=12,
                created_at=now - timedelta(hours=3),
                resolved_at=now - timedelta(hours=1),
                closed_at=now,
                updated_at=now,
            )
            session.add(inc)
        session.commit()

    # Keep c unused check clean if needed, or verify SE leaderboard rank=1 and SW rank=None
    _ = c
    lb = client.get("/wards/leaderboard")
    assert lb.status_code == 200
    rows = lb.json()
    by_code = {r["ward"]["code"]: r for r in rows}

    se_row = by_code["SAMPLE-KANPUR-SE"]
    assert se_row["total_items"] >= 5
    assert se_row["score"] is not None
    assert se_row["rank"] == 1
    assert se_row["false_closure_rate"] == 0.0

    # NE has only 1 item (< 5) -> unranked
    ne_row = by_code["SAMPLE-KANPUR-NE"]
    assert ne_row["total_items"] < 5
    assert ne_row["display_label"] == "Not enough data"
    assert ne_row["score"] is None
    assert ne_row["rank"] is None
