"""Phase 5 backend tests covering verification quorum, 72h close, photos, and tracking."""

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
from app.config import get_settings
from app.domain.enums import FilingStatus, WorkflowStatus
from app.main import create_app
from app.models import Complaint, FilingJob, Incident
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
    reason="PostgreSQL + PostGIS DB not reachable; start docker compose DB for Phase 5 tests",
)


class _StubGemini:
    def generate_triage_json(self, *, model: str, text: str, timeout_ms: int) -> str:
        return json.dumps(
            {
                "category": "pothole",
                "hazard": False,
                "summary_en": "Road repair report.",
                "confidence": 0.90,
            }
        )


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), color=(15, 118, 110)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def p5_setup(tmp_path_factory):
    assert DB_URL is not None
    upload_dir = tmp_path_factory.mktemp("p5_uploads")
    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-phase5-32bytes"
    os.environ["GEMINI_API_KEY"] = "fake-key"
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
    yield client, engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _reset_limiter():
    rate_limiter.reset()


def _citizen_token(client: TestClient, phone: str) -> str:
    assert client.post("/auth/otp/request", json={"phone": phone}).status_code == 200
    r = client.post("/auth/otp/verify", json={"phone": phone, "code": "000000"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _officer1_token(client: TestClient) -> str:
    settings = get_settings()
    r = client.post(
        "/auth/login",
        json={
            "email": settings.seed_officer_1_email,
            "password": settings.seed_officer_1_password or "",
        },
    )
    assert r.status_code == 200
    return r.json()["access_token"]


def _create_cluster_and_resolve(
    client: TestClient, *, phones: list[str], lat: float, lng: float
) -> tuple[str, str, list[str]]:
    tokens: list[str] = []
    tracking_token = ""
    incident_id = ""
    for idx, ph in enumerate(phones):
        tok = _citizen_token(client, ph)
        tokens.append(tok)
        res = client.post(
            "/complaints",
            data={
                "category": "pothole",
                "lat": str(lat),
                "lng": str(lng),
                "text": f"Reporter {idx + 1} pothole report",
                "idempotency_key": f"p5-{uuid.uuid4()}",
            },
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert res.status_code == 201
        if idx == 0:
            incident_id = res.json()["incident_id"]
            tracking_token = res.json()["tracking_token"]
        else:
            assert res.json()["incident_id"] == incident_id

    off_tok = _officer1_token(client)
    detail = client.get(
        f"/incidents/{incident_id}",
        headers={"Authorization": f"Bearer {off_tok}"},
    ).json()
    assign_res = client.post(
        f"/incidents/{incident_id}/assign",
        json={"version": detail["version"]},
        headers={"Authorization": f"Bearer {off_tok}"},
    )
    assert assign_res.status_code == 200
    res_resolve = client.post(
        f"/incidents/{incident_id}/resolve",
        data={"version": str(assign_res.json()["version"]), "note": "Patched road"},
        files={"photo": ("after.png", _png_bytes(), "image/png")},
        headers={"Authorization": f"Bearer {off_tok}"},
    )
    assert res_resolve.status_code == 200
    return incident_id, tracking_token, tokens


def test_two_reporters_without_photo_needs_two_rejects_and_one_vote_per_attempt(
    p5_setup,
) -> None:
    """With 2 reporters and no photo: 1st reject stays pending; duplicate vote 409; 2nd reopens."""
    client, _engine = p5_setup
    inc_id, track_tok, cit_tokens = _create_cluster_and_resolve(
        client, phones=["9876600001", "9876600002"], lat=26.4611, lng=80.3211
    )

    # Stranger cannot verify (403)
    stranger_tok = _citizen_token(client, "9876600099")
    stranger_res = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": False, "comment": "Stranger"},
        headers={"Authorization": f"Bearer {stranger_tok}"},
    )
    assert stranger_res.status_code == 403

    # Reporter 1 rejects without photo -> stays RESOLVED_PENDING_VERIFICATION
    r1 = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": False, "comment": "Still broken"},
        headers={"Authorization": f"Bearer {cit_tokens[0]}"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value

    # Reporter 1 cannot vote twice on same resolve attempt
    dup = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": False, "comment": "Duplicate vote"},
        headers={"Authorization": f"Bearer {cit_tokens[0]}"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "ALREADY_VERIFIED"

    # Tracking shows 1 reject of 2 required
    tr = client.get(
        f"/track/{track_tok}",
        headers={"Authorization": f"Bearer {cit_tokens[0]}"},
    )
    assert tr.status_code == 200
    vs = tr.json()["verification_summary"]
    assert vs["reject_count"] == 1
    assert vs["required_rejects_without_photo"] == 2
    assert vs["viewer_is_reporter"] is True
    assert vs["viewer_already_voted"] is True

    # Reporter 2 rejects without photo -> now 2 rejects -> REOPENED
    r2 = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": False, "comment": "Confirmed still broken"},
        headers={"Authorization": f"Bearer {cit_tokens[1]}"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == WorkflowStatus.REOPENED.value


def test_not_fixed_with_photo_reopens_immediately_even_with_multiple_reporters(
    p5_setup,
) -> None:
    """With a new photo, one 'Nahi' vote reopens immediately even with 2 reporters."""
    client, _engine = p5_setup
    inc_id, track_tok, cit_tokens = _create_cluster_and_resolve(
        client, phones=["9876600003", "9876600004"], lat=26.4635, lng=80.3235
    )

    res = client.post(
        f"/incidents/{inc_id}/verify",
        data={"verified": "false", "comment": "Photo proof still damaged"},
        files={"photo": ("reopen.png", _png_bytes(), "image/png")},
        headers={"Authorization": f"Bearer {cit_tokens[0]}"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == WorkflowStatus.REOPENED.value

    # Photo endpoint streams the uploaded after/reopen photos cleanly
    tr = client.get(f"/track/{track_tok}")
    assert tr.status_code == 200
    photos = tr.json()["photos"]
    assert len(photos) >= 2
    photo_res = client.get(f"/photos/{photos[0]['id']}")
    assert photo_res.status_code == 200
    assert photo_res.headers["content-type"].startswith("image/")


def test_72h_auto_close_verified_if_confirmed_else_unverified(p5_setup) -> None:
    """After 72 h with no reopen: VERIFIED_CLOSED if confirmed, UNVERIFIED_CLOSED if no votes."""
    client, engine = p5_setup
    # 2 reporters: reporter 1 confirms, reporter 2 doesn't vote -> stays pending until 72h
    inc_confirmed, _t1, toks1 = _create_cluster_and_resolve(
        client, phones=["9876600005", "9876600006"], lat=26.4660, lng=80.3260
    )
    v1 = client.post(
        f"/incidents/{inc_confirmed}/verify",
        json={"verified": True, "comment": "Looks fixed"},
        headers={"Authorization": f"Bearer {toks1[0]}"},
    )
    assert v1.status_code == 200
    assert v1.json()["status"] == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value

    # Another 1-reporter incident with zero votes
    inc_unconfirmed, _t2, _toks2 = _create_cluster_and_resolve(
        client, phones=["9876600007"], lat=26.4685, lng=80.3285
    )

    future = datetime.now(UTC) + timedelta(hours=73)
    with Session(engine) as session:
        with session.begin():
            sweep = run_escalation_sweep(session, clock=lambda: future)
            assert sweep.auto_closed_count >= 2

    with Session(engine) as session:
        a = session.get(Incident, uuid.UUID(inc_confirmed))
        b = session.get(Incident, uuid.UUID(inc_unconfirmed))
        assert a is not None and a.status == WorkflowStatus.VERIFIED_CLOSED.value
        assert b is not None and b.status == WorkflowStatus.UNVERIFIED_CLOSED.value


def test_vote_after_72h_window_closed_rejected(p5_setup) -> None:
    """Voting after 72h elapsed (even before sweep runs) returns 409 VERIFICATION_WINDOW_CLOSED."""
    client, engine = p5_setup
    inc_id, _track, toks = _create_cluster_and_resolve(
        client, phones=["9876600008"], lat=26.4520, lng=80.3120
    )
    with Session(engine) as session:
        with session.begin():
            inc = session.get(Incident, uuid.UUID(inc_id))
            assert inc is not None
            inc.resolved_at = datetime.now(UTC) - timedelta(hours=73)

    res = client.post(
        f"/incidents/{inc_id}/verify",
        json={"verified": True, "comment": "Too late"},
        headers={"Authorization": f"Bearer {toks[0]}"},
    )
    assert res.status_code == 409
    assert res.json()["code"] == "VERIFICATION_WINDOW_CLOSED"


def test_tracking_never_shows_filed_without_reference_and_shows_rejection(p5_setup) -> None:
    """Never present FILED without external_reference; rejected shows reason; unknown 404."""
    client, engine = p5_setup
    tok = _citizen_token(client, "9876600009")
    created = client.post(
        "/complaints",
        data={
            "category": "other",
            "lat": "26.4550",
            "lng": "80.3150",
            "text": "Test filing & rejection display",
            "idempotency_key": f"p5-ref-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert created.status_code == 201
    c_id = uuid.UUID(created.json()["complaint_id"])
    inc_id = created.json()["incident_id"]
    track_tok = created.json()["tracking_token"]

    # Simulate FILED with missing external_reference -> API refuses to return FILED
    with Session(engine) as session:
        with session.begin():
            comp = session.get(Complaint, c_id)
            job = session.scalar(select(FilingJob).where(FilingJob.complaint_id == c_id))
            assert comp is not None and job is not None
            comp.filing_status = FilingStatus.FILED.value
            job.status = FilingStatus.FILED.value
            job.external_reference = None

    tr_bad = client.get(f"/track/{track_tok}")
    assert tr_bad.status_code == 200
    assert tr_bad.json()["filing_status"] != FilingStatus.FILED.value
    assert tr_bad.json()["external_reference"] is None

    # Now set a genuine official reference number
    with Session(engine) as session:
        with session.begin():
            job = session.scalar(select(FilingJob).where(FilingJob.complaint_id == c_id))
            assert job is not None
            job.status = FilingStatus.FILED.value
            job.external_reference = "KMC-2026-4412"

    tr_good = client.get(f"/track/{track_tok}")
    assert tr_good.status_code == 200
    assert tr_good.json()["filing_status"] == FilingStatus.FILED.value
    assert tr_good.json()["external_reference"] == "KMC-2026-4412"

    # Reject incident and verify tracking returns rejection_reason
    off_tok = _officer1_token(client)
    detail = client.get(
        f"/incidents/{inc_id}", headers={"Authorization": f"Bearer {off_tok}"}
    ).json()
    rej = client.post(
        f"/incidents/{inc_id}/reject",
        json={"version": detail["version"], "reason": "Duplicate outside municipal scope"},
        headers={"Authorization": f"Bearer {off_tok}"},
    )
    assert rej.status_code == 200
    tr_rej = client.get(f"/track/{track_tok}")
    assert tr_rej.status_code == 200
    assert tr_rej.json()["status"] == WorkflowStatus.REJECTED.value
    assert tr_rej.json()["rejection_reason"] == "Duplicate outside municipal scope"

    # Unknown token -> 404
    not_found = client.get("/track/does-not-exist-token")
    assert not_found.status_code == 404
    assert not_found.json()["code"] == "TRACKING_TOKEN_NOT_FOUND"
