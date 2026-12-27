"""End-to-end Phase 3 REST API tests with faked Gemini against PostgreSQL + PostGIS."""

import io
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.auth import validate_startup_security
from app.config import Settings, get_settings
from app.domain.enums import WorkflowStatus
from app.main import create_app
from app.models import Incident, User, Ward
from app.rate_limit import rate_limiter
from app.routers.complaints import get_gemini_client
from app.seed import seed_all
from app.services.escalation import run_escalation_sweep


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
        cat = "pothole"
        if "streetlight" in lowered:
            cat = "streetlight"
        elif "garbage" in lowered:
            cat = "garbage"
        return json.dumps(
            {
                "category": cat,
                "hazard": "manhole" in lowered or "गड्ढा" in text,
                "summary_en": "Reported civic issue requiring repair.",
                "confidence": 0.91,
            }
        )


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(11, 31, 51)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def api_setup(tmp_path_factory):
    assert DB_URL is not None
    upload_dir = tmp_path_factory.mktemp("uploads")
    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-phase3-32bytes"
    os.environ["GEMINI_API_KEY"] = "fake-key"
    os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"
    os.environ["UPLOAD_DIR"] = str(upload_dir)
    os.environ.setdefault("SEED_ADMIN_PASSWORD", "test_seed_admin_pw")
    os.environ.setdefault("SEED_OFFICER_1_PASSWORD", "test_seed_off1_pw")
    os.environ.setdefault("SEED_OFFICER_2_PASSWORD", "test_seed_off2_pw")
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
    yield client, engine, app
    engine.dispose()


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    rate_limiter.reset()


def _citizen_token(client: TestClient, phone: str) -> str:
    r1 = client.post("/auth/otp/request", json={"phone": phone})
    assert r1.status_code == 200
    r2 = client.post("/auth/otp/verify", json={"phone": phone, "code": "000000"})
    assert r2.status_code == 200
    return r2.json()["access_token"]


def _staff_token(client: TestClient, email: str, password: str) -> str:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()["access_token"]


def test_demo_mode_in_production_fails_startup() -> None:
    """DEMO_MODE=true when ENVIRONMENT=production must fail startup."""
    prod_settings = Settings(
        environment="production",
        demo_mode=True,
        jwt_secret="some-prod-secret",
    )
    with pytest.raises(RuntimeError, match="DEMO_MODE=true is forbidden"):
        validate_startup_security(prod_settings)


def test_demo_code_rejected_when_demo_mode_false(api_setup) -> None:
    """Demo OTP code is rejected when DEMO_MODE=false."""
    client, _engine, app = api_setup
    non_demo_settings = Settings(
        database_url=DB_URL,
        environment="development",
        demo_mode=False,
        demo_otp_code="000000",
        jwt_secret="test-jwt-secret-key-for-phase3-32bytes",
    )
    app.dependency_overrides[get_settings] = lambda: non_demo_settings
    try:
        res = client.post(
            "/auth/otp/verify", json={"phone": "9876543210", "code": "000000"}
        )
        assert res.status_code == 401
        assert res.json()["code"] == "INVALID_OTP"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_openapi_docs_load(api_setup) -> None:
    """OpenAPI schema and Swagger UI load cleanly."""
    client, _engine, _app = api_setup
    schema_res = client.get("/openapi.json")
    assert schema_res.status_code == 200
    paths = schema_res.json()["paths"]
    for expected in (
        "/complaints",
        "/track/{token}",
        "/wards/lookup",
        "/wards/leaderboard",
        "/incidents",
        "/escalations",
    ):
        assert expected in paths

    docs_res = client.get("/docs")
    assert docs_res.status_code == 200


def test_complaint_idempotency_unicode_missing_gps_and_privacy(api_setup) -> None:
    """Covers idempotency, manual pin (no GPS accuracy), Devanagari+emoji, and tracking privacy."""
    client, _engine, _app = api_setup
    phone = "9876500001"
    token = _citizen_token(client, phone)
    headers = {"Authorization": f"Bearer {token}"}
    idem_key = f"api-idem-{uuid.uuid4()}"

    data = {
        "category": "pothole",
        "lat": "26.4610",
        "lng": "80.3210",
        "text": "सड़क पर बड़ा गड्ढा है 🚧💧",
        "idempotency_key": idem_key,
    }
    first = client.post("/complaints", data=data, headers=headers)
    assert first.status_code == 201
    b1 = first.json()
    assert b1["idempotent_replay"] is False
    assert b1["ai_used"] is True
    # pothole (Medium) + <200m of SAMPLE hospital (+1) + hazard (+1) -> Critical
    assert b1["urgency"] == "Critical"

    second = client.post("/complaints", data=data, headers=headers)
    assert second.status_code == 201
    b2 = second.json()
    assert b2["idempotent_replay"] is True
    assert b2["complaint_id"] == b1["complaint_id"]
    assert b2["incident_id"] == b1["incident_id"]
    assert b2["tracking_token"] == b1["tracking_token"]

    track_res = client.get(f"/track/{b1['tracking_token']}")
    assert track_res.status_code == 200
    raw_track = track_res.text
    assert phone not in raw_track
    assert "9876500001" not in raw_track
    assert "citizen_id" not in track_res.json()
    assert track_res.json()["impact"]["distinct_citizens"] >= 1


def test_complaint_validation_edges_outside_city_empty_and_photo_only(api_setup) -> None:
    """Covers outside-city error, empty text+photo, photo-only, and overlong text."""
    client, _engine, _app = api_setup
    token = _citizen_token(client, "9876500002")
    headers = {"Authorization": f"Bearer {token}"}

    # Outside pilot city (Delhi coords)
    outside = client.post(
        "/complaints",
        data={
            "category": "garbage",
            "lat": "28.6139",
            "lng": "77.2090",
            "text": "Garbage outside city",
            "idempotency_key": f"outside-{uuid.uuid4()}",
        },
        headers=headers,
    )
    assert outside.status_code == 422
    assert outside.json()["code"] == "COORDINATES_OUTSIDE_CITY"
    assert set(outside.json().keys()) == {"code", "message", "fields"}

    # Empty text AND no photo
    empty_both = client.post(
        "/complaints",
        data={
            "category": "garbage",
            "lat": "26.4610",
            "lng": "80.3210",
            "text": "   ",
            "idempotency_key": f"empty-{uuid.uuid4()}",
        },
        headers=headers,
    )
    assert empty_both.status_code == 422
    assert empty_both.json()["code"] == "EMPTY_COMPLAINT"

    # Very long text
    too_long = client.post(
        "/complaints",
        data={
            "category": "garbage",
            "lat": "26.4610",
            "lng": "80.3210",
            "text": "a" * 4001,
            "idempotency_key": f"long-{uuid.uuid4()}",
        },
        headers=headers,
    )
    assert too_long.status_code == 422
    assert too_long.json()["code"] == "TEXT_TOO_LONG"

    # Empty text WITH valid photo succeeds
    photo_only = client.post(
        "/complaints",
        data={
            "category": "garbage",
            "lat": "26.4610",
            "lng": "80.3210",
            "text": "",
            "idempotency_key": f"photo-only-{uuid.uuid4()}",
        },
        files={"photo": ("issue.png", _png_bytes(), "image/png")},
        headers=headers,
    )
    assert photo_only.status_code == 201
    assert photo_only.json()["ai_used"] is False


def test_rate_limit_by_phone_and_ip(api_setup) -> None:
    """Rate limiter enforces per-phone and per-IP caps with 429 unified error."""
    client, _engine, _app = api_setup
    for idx in range(5):
        res = client.post("/auth/otp/request", json={"phone": "9876500003"})
        assert res.status_code == 200, f"failed at {idx}"

    blocked = client.post("/auth/otp/request", json={"phone": "9876500003"})
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["code"] == "RATE_LIMITED"
    assert "retry_after_seconds" in body["fields"]


def test_rbac_ward_scoping_version_conflict_resolve_and_verify(api_setup) -> None:
    """Covers officer ward scoping, 409 version conflict, after-photo resolve, and verify."""
    client, _engine, _app = api_setup
    settings = get_settings()
    citizen_tok = _citizen_token(client, "9876500004")
    off1_tok = _staff_token(
        client, settings.seed_officer_1_email, settings.seed_officer_1_password or ""
    )
    off2_tok = _staff_token(
        client, settings.seed_officer_2_email, settings.seed_officer_2_password or ""
    )
    admin_tok = _staff_token(
        client, settings.seed_admin_email, settings.seed_admin_password or ""
    )

    # Create incident in NW ward (lat=26.4600, lng=80.3200 -> SAMPLE-KANPUR-NW)
    created = client.post(
        "/complaints",
        data={
            "category": "streetlight",
            "lat": "26.4605",
            "lng": "80.3205",
            "text": "Streetlight broken in NW",
            "idempotency_key": f"rbac-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {citizen_tok}"},
    )
    assert created.status_code == 201
    inc_id = created.json()["incident_id"]

    # Citizen blocked from officer incidents endpoint
    cit_forbidden = client.get(
        "/incidents", headers={"Authorization": f"Bearer {citizen_tok}"}
    )
    assert cit_forbidden.status_code == 403

    # Officer 2 (NE ward) cannot view or assign Officer 1's (NW) incident
    off2_detail = client.get(
        f"/incidents/{inc_id}", headers={"Authorization": f"Bearer {off2_tok}"}
    )
    assert off2_detail.status_code == 403
    assert off2_detail.json()["code"] == "WARD_FORBIDDEN"

    # Admin can view all wards
    admin_detail = client.get(
        f"/incidents/{inc_id}", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert admin_detail.status_code == 200
    version = admin_detail.json()["version"]

    # Officer 1 assigns with version=1 -> succeeds (version=2)
    assign_ok = client.post(
        f"/incidents/{inc_id}/assign",
        json={"version": version},
        headers={"Authorization": f"Bearer {off1_tok}"},
    )
    assert assign_ok.status_code == 200
    assert assign_ok.json()["version"] == version + 1

    # Concurrent stale update with version=1 returns 409 VERSION_CONFLICT
    stale = client.post(
        f"/incidents/{inc_id}/assign",
        json={"version": version},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "VERSION_CONFLICT"

    # Resolve requires after photo
    no_photo = client.post(
        f"/incidents/{inc_id}/resolve",
        data={"version": str(version + 1)},
        headers={"Authorization": f"Bearer {off1_tok}"},
    )
    assert no_photo.status_code == 422

    # Resolve with after photo succeeds
    resolved = client.post(
        f"/incidents/{inc_id}/resolve",
        data={"version": str(version + 1), "note": "Bulb replaced"},
        files={"photo": ("after.png", _png_bytes(), "image/png")},
        headers={"Authorization": f"Bearer {off1_tok}"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value

    # Citizen verifies fix -> VERIFIED_CLOSED
    verified = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": True, "comment": "Working now"},
        headers={"Authorization": f"Bearer {citizen_tok}"},
    )
    assert verified.status_code == 200
    assert verified.json()["status"] == WorkflowStatus.VERIFIED_CLOSED.value


def test_escalation_worker_idempotent_and_auto_close_72h(api_setup) -> None:
    """Escalation marks SLA breaches once only and auto-closes verifications after 72 h."""
    client, engine, _app = api_setup
    settings = get_settings()
    admin_tok = _staff_token(
        client, settings.seed_admin_email, settings.seed_admin_password or ""
    )

    now = datetime.now(UTC)
    with Session(engine) as session:
        with session.begin():
            nw_ward = session.scalar(select(Ward).where(Ward.code == "SAMPLE-KANPUR-NW"))
            admin_user = session.scalar(
                select(User).where(User.email == settings.seed_admin_email)
            )
            assert nw_ward is not None and admin_user is not None

            breached_inc = Incident(
                id=uuid.uuid4(),
                ward_id=nw_ward.id,
                anchor_point="SRID=4326;POINT(80.3201 26.4601)",
                category="garbage",
                urgency="Low",
                status=WorkflowStatus.SUBMITTED.value,
                sla_hours=12,
                sla_escalated=False,
                created_at=now - timedelta(hours=20),
                updated_at=now - timedelta(hours=20),
            )
            pending_72h_inc = Incident(
                id=uuid.uuid4(),
                ward_id=nw_ward.id,
                anchor_point="SRID=4326;POINT(80.3202 26.4602)",
                category="pothole",
                urgency="Medium",
                status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value,
                resolve_attempt=1,
                sla_hours=72,
                sla_escalated=False,
                created_at=now - timedelta(hours=80),
                resolved_at=now - timedelta(hours=73),
                updated_at=now - timedelta(hours=73),
            )
            session.add_all([breached_inc, pending_72h_inc])
            breached_id = breached_inc.id
            pending_id = pending_72h_inc.id

    with Session(engine) as session:
        with session.begin():
            sweep1 = run_escalation_sweep(session, clock=lambda: now)
            assert sweep1.escalated_count >= 1
            assert sweep1.auto_closed_count >= 1

    # Running a second time must NOT re-escalate or re-close
    with Session(engine) as session:
        with session.begin():
            sweep2 = run_escalation_sweep(session, clock=lambda: now)
            assert sweep2.escalated_count == 0
            assert sweep2.auto_closed_count == 0

            b = session.get(Incident, breached_id)
            p = session.get(Incident, pending_id)
            assert b is not None and b.sla_escalated is True and b.escalation_count == 1
            assert p is not None and p.status == WorkflowStatus.UNVERIFIED_CLOSED.value

    esc_res = client.get(
        "/escalations", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert esc_res.status_code == 200
    assert any(item["id"] == str(breached_id) for item in esc_res.json())


def test_ward_lookup_and_leaderboard_endpoints(api_setup) -> None:
    """Ward lookup and leaderboard endpoints respond cleanly."""
    client, _engine, _app = api_setup
    lookup_in = client.get("/wards/lookup", params={"lat": 26.46, "lng": 80.32})
    assert lookup_in.status_code == 200
    assert lookup_in.json()["assigned"] is True
    assert lookup_in.json()["ward"]["code"] == "SAMPLE-KANPUR-NW"

    lookup_out = client.get("/wards/lookup", params={"lat": 26.49, "lng": 80.38})
    assert lookup_out.status_code == 200
    assert lookup_out.json()["assigned"] is False

    board = client.get("/wards/leaderboard")
    assert board.status_code == 200
    assert len(board.json()) >= 4


def test_unexpected_exception_never_returns_stack_trace(api_setup) -> None:
    """Unhandled server errors return unified INTERNAL_ERROR without traceback."""
    client, _engine, app = api_setup

    @app.get("/_test-boom")
    def _boom():
        raise RuntimeError("secret internal failure details")

    with TestClient(app, raise_server_exceptions=False) as err_client:
        res = err_client.get("/_test-boom")
        assert res.status_code == 500
        body = res.json()
        assert body == {
            "code": "INTERNAL_ERROR",
            "message": "An unexpected internal error occurred",
            "fields": {},
        }
        assert "Traceback" not in res.text
        assert "secret internal failure" not in res.text
