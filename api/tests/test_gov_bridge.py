"""Phase 6 tests: retries/backoff, crash recovery, SKIP LOCKED, manual adapter, and status sync."""

import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import Settings, get_settings
from app.domain.enums import FilingStatus, WorkflowStatus
from app.main import create_app
from app.models import Complaint, FilingJob, Incident
from app.rate_limit import rate_limiter
from app.routers.complaints import get_gemini_client
from app.seed import seed_all
from app.services.bridge_worker import process_next_filing_job, run_status_sync_sweep
from app.services.portal_adapter import (
    ManualAssistedAdapter,
    MockPortalAdapter,
    PortalAutomationError,
    PortalJobContext,
    PortalStatusResult,
    PortalSubmitResult,
)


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
    reason="PostgreSQL + PostGIS DB not reachable; start docker compose DB for Phase 6 tests",
)


class _StubGemini:
    def generate_triage_json(self, *, model: str, text: str, timeout_ms: int) -> str:
        return json.dumps(
            {
                "category": "garbage",
                "hazard": False,
                "summary_en": "Garbage collection request.",
                "confidence": 0.90,
            }
        )


@pytest.fixture(scope="module")
def p6_setup(tmp_path_factory):
    assert DB_URL is not None
    upload_dir = tmp_path_factory.mktemp("p6_uploads")
    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-phase6-32bytes"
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
    yield client, engine, app, upload_dir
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


def test_mock_portal_disabled_when_demo_mode_false(p6_setup, tmp_path: Path) -> None:
    """Mock portal endpoints and MockPortalAdapter are disabled unless DEMO_MODE=true."""
    client, _engine, app, _upload = p6_setup
    non_demo = Settings(
        database_url=DB_URL,
        environment="development",
        demo_mode=False,
        jwt_secret="test-jwt-secret-key-for-phase6-32bytes",
    )
    app.dependency_overrides[get_settings] = lambda: non_demo
    try:
        res = client.get("/mock-portal-api/submissions")
        assert res.status_code == 404
        assert res.json()["code"] == "DEMO_PORTAL_DISABLED"
    finally:
        app.dependency_overrides.pop(get_settings, None)

    with pytest.raises(RuntimeError, match="DEMO_MODE=true"):
        MockPortalAdapter(
            base_url="http://localhost:3000",
            screenshot_dir=tmp_path,
            demo_mode=False,
        )


def test_portal_down_saves_complaint_and_retries_3_times_to_needs_human(p6_setup) -> None:
    """Complaint is saved/trackable if portal is down; 3 failed retries -> NEEDS_HUMAN."""
    client, engine, _app, _upload = p6_setup
    cit_tok = _citizen_token(client, "9876800001")
    created = client.post(
        "/complaints",
        data={
            "category": "garbage",
            "lat": "26.4610",
            "lng": "80.3210",
            "text": "Overflowing bin while portal is down",
            "idempotency_key": f"p6-down-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {cit_tok}"},
    )
    assert created.status_code == 201
    comp_id = uuid.UUID(created.json()["complaint_id"])
    track_tok = created.json()["tracking_token"]

    # Trackable immediately even before portal succeeds
    assert client.get(f"/track/{track_tok}").status_code == 200

    class _DownAdapter:
        adapter_name = "down_portal"

        def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
            return None

        def submit(self, context: PortalJobContext) -> PortalSubmitResult:
            raise ConnectionError("Portal connection refused")

        def fetch_status(
            self, external_reference: str, complaint_id: uuid.UUID
        ) -> PortalStatusResult | None:
            return None

    with Session(engine) as session:
        job_id = session.scalar(
            select(FilingJob.id).where(FilingJob.complaint_id == comp_id)
        )
        assert job_id is not None

    t0 = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)

    # Attempt 1 -> FAILED, next_retry_at = t0 + 30s
    with Session(engine) as session:
        with session.begin():
            j1 = process_next_filing_job(
                session, adapter_override=_DownAdapter(), job_id=job_id, clock=lambda: t0
            )
            assert j1 is not None
            assert j1.status == FilingStatus.FAILED.value
            assert j1.attempt_count == 1
            assert j1.next_retry_at == t0 + timedelta(seconds=30)

    # Before backoff expires -> general queue poll skips it
    with Session(engine) as session:
        with session.begin():
            skipped = process_next_filing_job(
                session,
                adapter_override=_DownAdapter(),
                clock=lambda: t0 + timedelta(seconds=10),
            )
            assert skipped is None

    # Attempt 2 at t0+30s -> FAILED, next_retry_at = t0+30s+120s
    t1 = t0 + timedelta(seconds=30)
    with Session(engine) as session:
        with session.begin():
            j2 = process_next_filing_job(
                session, adapter_override=_DownAdapter(), job_id=job_id, clock=lambda: t1
            )
            assert j2 is not None
            assert j2.status == FilingStatus.FAILED.value
            assert j2.attempt_count == 2
            assert j2.next_retry_at == t1 + timedelta(seconds=120)

    # Attempt 3 at t1+120s -> NEEDS_HUMAN (max 3 attempts)
    t2 = t1 + timedelta(seconds=120)
    with Session(engine) as session:
        with session.begin():
            j3 = process_next_filing_job(
                session, adapter_override=_DownAdapter(), job_id=job_id, clock=lambda: t2
            )
            assert j3 is not None
            assert j3.status == FilingStatus.NEEDS_HUMAN.value
            assert j3.attempt_count == 3
            assert j3.next_retry_at is None
            comp = session.get(Complaint, comp_id)
            assert comp is not None and comp.filing_status == FilingStatus.NEEDS_HUMAN.value


def test_crash_recovery_searches_by_complaint_id_and_never_submits_twice(p6_setup) -> None:
    """If portal already has our complaint_id from a crash, worker saves ref without re-filing."""
    client, engine, _app, _upload = p6_setup
    cit_tok = _citizen_token(client, "9876800002")
    created = client.post(
        "/complaints",
        data={
            "category": "streetlight",
            "lat": "26.4620",
            "lng": "80.3220",
            "text": "Crash recovery test streetlight",
            "idempotency_key": f"p6-crash-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {cit_tok}"},
    )
    assert created.status_code == 201
    comp_id = uuid.UUID(created.json()["complaint_id"])

    submit_calls = 0

    class _CrashRecoveredAdapter:
        adapter_name = "mock_portal"

        def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
            if complaint_id == comp_id:
                return "DEMO-2026-CRASH99"
            return None

        def submit(self, context: PortalJobContext) -> PortalSubmitResult:
            nonlocal submit_calls
            submit_calls += 1
            raise AssertionError("submit() must NOT be called when existing reference exists")

        def fetch_status(
            self, external_reference: str, complaint_id: uuid.UUID
        ) -> PortalStatusResult | None:
            return PortalStatusResult(portal_status="RESOLVED", raw_label="RESOLVED")

    with Session(engine) as session:
        job_id = session.scalar(
            select(FilingJob.id).where(FilingJob.complaint_id == comp_id)
        )
        assert job_id is not None

    with Session(engine) as session:
        with session.begin():
            job = process_next_filing_job(
                session, adapter_override=_CrashRecoveredAdapter(), job_id=job_id
            )
            assert job is not None
            assert job.status == FilingStatus.FILED.value
            assert job.external_reference == "DEMO-2026-CRASH99"
            assert submit_calls == 0

    # Status sync saying RESOLVED moves ONLY to RESOLVED_PENDING_VERIFICATION, never closed
    with Session(engine) as session:
        with session.begin():
            sync = run_status_sync_sweep(
                session, adapter_override=_CrashRecoveredAdapter()
            )
            assert sync.moved_to_verification_count >= 1

    with Session(engine) as session:
        inc = session.get(Incident, uuid.UUID(created.json()["incident_id"]))
        assert inc is not None
        assert inc.status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value


def test_two_workers_never_take_same_job_skip_locked(p6_setup) -> None:
    """Concurrent workers using FOR UPDATE SKIP LOCKED process a queued job once only."""
    client, engine, _app, _upload = p6_setup
    # Drain any remaining queued jobs from prior tests first
    with Session(engine) as session:
        with session.begin():
            session.execute(
                text(
                    "UPDATE filing_jobs SET status = 'NEEDS_HUMAN' "
                    "WHERE status IN ('QUEUED', 'FAILED')"
                )
            )

    cit_tok = _citizen_token(client, "9876800003")
    created = client.post(
        "/complaints",
        data={
            "category": "water_sewage",
            "lat": "26.4630",
            "lng": "80.3230",
            "text": "Concurrent lock test pipe leak",
            "idempotency_key": f"p6-lock-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {cit_tok}"},
    )
    assert created.status_code == 201
    comp_id = uuid.UUID(created.json()["complaint_id"])

    lock = threading.Lock()
    submit_count = 0

    class _SlowAdapter:
        adapter_name = "slow_mock"

        def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
            return None

        def submit(self, context: PortalJobContext) -> PortalSubmitResult:
            nonlocal submit_count
            time.sleep(0.25)
            with lock:
                submit_count += 1
            return PortalSubmitResult(
                status=FilingStatus.FILED,
                external_reference=f"DEMO-LOCK-{context.complaint_id.hex[:6].upper()}",
            )

        def fetch_status(
            self, external_reference: str, complaint_id: uuid.UUID
        ) -> PortalStatusResult | None:
            return None

    def _worker() -> str | None:
        with Session(engine) as s:
            with s.begin():
                job = process_next_filing_job(s, adapter_override=_SlowAdapter())
                return str(job.id) if job else None

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker)
        f2 = pool.submit(_worker)
        r1 = f1.result()
        r2 = f2.result()

    assert sum(1 for r in (r1, r2) if r is not None) == 1
    assert submit_count == 1
    with Session(engine) as session:
        job = session.scalar(select(FilingJob).where(FilingJob.complaint_id == comp_id))
        assert job is not None and job.status == FilingStatus.FILED.value


def test_changed_selector_fails_loudly_with_screenshot(tmp_path: Path) -> None:
    """When portal DOM selectors change, MockPortalAdapter fails loudly and saves a screenshot."""

    class _BrokenSelectorHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h1>Portal Layout Changed</h1><p>No form here</p></body></html>"
            )

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), _BrokenSelectorHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        adapter = MockPortalAdapter(
            base_url=f"http://127.0.0.1:{port}",
            screenshot_dir=tmp_path,
            demo_mode=True,
            timeout_ms=1500,
        )
        ctx = PortalJobContext(
            job_id=uuid.uuid4(),
            complaint_id=uuid.uuid4(),
            incident_id=uuid.uuid4(),
            category="pothole",
            ward_name="SAMPLE Ward 1",
            description="Changed selector check",
            lat=26.46,
            lng=80.32,
        )
        with pytest.raises(PortalAutomationError, match="MockPortalAdapter failed") as exc_info:
            adapter.submit(ctx)
        assert exc_info.value.screenshot_path is not None
        assert (tmp_path / exc_info.value.screenshot_path).is_file()
    finally:
        server.shutdown()
        server.server_close()


def test_manual_assisted_adapter_and_officer_reference_paste(p6_setup) -> None:
    """ManualAssistedAdapter sets NEEDS_HUMAN with copyable text; officer can paste reference."""
    client, engine, _app, _upload = p6_setup
    cit_tok = _citizen_token(client, "9876800004")
    created = client.post(
        "/complaints",
        data={
            "category": "other",
            "lat": "26.4612",
            "lng": "80.3212",
            "text": "Manual portal handoff complaint",
            "idempotency_key": f"p6-manual-{uuid.uuid4()}",
        },
        headers={"Authorization": f"Bearer {cit_tok}"},
    )
    assert created.status_code == 201
    comp_id = uuid.UUID(created.json()["complaint_id"])

    with Session(engine) as session:
        job_id = session.scalar(
            select(FilingJob.id).where(FilingJob.complaint_id == comp_id)
        )
        assert job_id is not None

    with Session(engine) as session:
        with session.begin():
            job = process_next_filing_job(
                session, adapter_override=ManualAssistedAdapter(), job_id=job_id
            )
            assert job is not None
            assert job.status == FilingStatus.NEEDS_HUMAN.value
            assert job.manual_payload is not None
            assert "Manual portal handoff complaint" in str(
                job.manual_payload.get("copy_text", "")
            )

    off_tok = _officer1_token(client)
    res_ref = client.post(
        f"/gov-bridge/jobs/{job_id}/manual-reference",
        json={"external_reference": "KMC-OFFICIAL-7721"},
        headers={"Authorization": f"Bearer {off_tok}"},
    )
    assert res_ref.status_code == 200
    assert res_ref.json()["status"] == FilingStatus.FILED.value
    assert res_ref.json()["external_reference"] == "KMC-OFFICIAL-7721"
