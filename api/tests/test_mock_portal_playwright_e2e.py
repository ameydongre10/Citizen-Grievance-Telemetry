"""End-to-end Playwright test filing through the live Next.js /mock-portal."""

import json
import os
import socket
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import Settings, get_settings
from app.domain.enums import Category, FilingStatus, WorkflowStatus
from app.models import FilingJob, Incident, MockPortalSubmission, User
from app.seed import seed_all
from app.services.bridge_worker import process_next_filing_job, run_status_sync_sweep
from app.services.intake import submit_complaint_in_transaction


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


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become ready at {url}")


DB_URL = _get_test_db_url()
WEB_BUILT = (Path(__file__).resolve().parents[2] / "web" / ".next" / "BUILD_ID").is_file()

pytestmark = pytest.mark.skipif(
    DB_URL is None or not WEB_BUILT,
    reason="Requires live PostGIS DB and built web/ (.next/BUILD_ID) for full Playwright E2E",
)


def test_end_to_end_mock_portal_playwright_and_sync(tmp_path: Path) -> None:
    """File via Playwright MockPortalAdapter, avoid duplicate on re-run, sync RESOLVED."""
    assert DB_URL is not None
    repo_root = Path(__file__).resolve().parents[2]
    api_dir = repo_root / "api"
    web_dir = repo_root / "web"

    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-p6-e2e-32bytes"
    os.environ["UPLOAD_DIR"] = str(tmp_path)
    os.environ.setdefault("SEED_ADMIN_PASSWORD", "test_seed_admin_pw")
    os.environ.setdefault("SEED_OFFICER_1_PASSWORD", "test_seed_off1_pw")
    os.environ.setdefault("SEED_OFFICER_2_PASSWORD", "test_seed_off2_pw")
    get_settings.cache_clear()

    engine = create_engine(DB_URL, pool_pre_ping=True)
    alembic_cfg = Config(str(api_dir / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", DB_URL)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    with Session(engine) as session:
        with session.begin():
            seed_all(session)
            citizen = User(
                id=uuid.uuid4(),
                phone="+919876900001",
                full_name="Playwright E2E Citizen",
                role="citizen",
            )
            session.add(citizen)
            session.flush()
            intake = submit_complaint_in_transaction(
                session,
                citizen_id=citizen.id,
                category=Category.POTHOLE,
                lat=26.4615,
                lon=80.3215,
                gps_accuracy_m=10.0,
                complaint_text="E2E Playwright mock portal filing test",
                idempotency_key=f"e2e-pw-{uuid.uuid4()}",
            )
            complaint_id = intake.complaint.id
            incident_id = intake.incident.id
            job = session.scalar(
                select(FilingJob).where(FilingJob.complaint_id == complaint_id)
            )
            assert job is not None
            job.adapter_name = "mock_portal"
            job_id = job.id

    api_port = 8000  # web/.next is built with NEXT_PUBLIC_API_URL=http://localhost:8000
    web_port = _free_port()

    api_env = os.environ.copy()
    api_env["MOCK_PORTAL_BASE_URL"] = f"http://127.0.0.1:{web_port}"
    api_env["CORS_ORIGINS"] = (
        f"http://127.0.0.1:{web_port},http://localhost:{web_port},http://localhost:3000"
    )
    web_env = os.environ.copy()
    web_env["PORT"] = str(web_port)

    api_proc = subprocess.Popen(
        [
            str(api_dir / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
        ],
        cwd=str(api_dir),
        env=api_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    web_proc = subprocess.Popen(
        ["cmd.exe", "/c", "npm", "run", "start", "--", "-p", str(web_port)],
        cwd=str(web_dir),
        env=web_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        _wait_http(f"http://127.0.0.1:{api_port}/health")
        _wait_http(f"http://127.0.0.1:{web_port}/mock-portal")

        e2e_settings = Settings(
            database_url=DB_URL,
            environment="development",
            demo_mode=True,
            upload_dir=str(tmp_path),
            mock_portal_base_url=f"http://127.0.0.1:{web_port}",
        )

        # 1. Playwright fills /mock-portal and reads back DEMO-... reference
        with Session(engine) as session:
            with session.begin():
                done_job = process_next_filing_job(
                    session, job_id=job_id, settings=e2e_settings
                )
                assert done_job is not None
                assert done_job.status == FilingStatus.FILED.value
                assert done_job.external_reference is not None
                assert done_job.external_reference.startswith("DEMO-")
                assert done_job.screenshot_path is not None
                assert (tmp_path / "bridge" / done_job.screenshot_path).is_file()
                ref_num = done_job.external_reference

        # 2. Re-running on same complaint (simulating crash recovery) does NOT create a 2nd row
        with Session(engine) as session:
            with session.begin():
                re_job = process_next_filing_job(
                    session, job_id=job_id, settings=e2e_settings
                )
                assert re_job is not None
                assert re_job.external_reference == ref_num
                rows = session.scalars(
                    select(MockPortalSubmission).where(
                        MockPortalSubmission.complaint_id == complaint_id
                    )
                ).all()
                assert len(rows) == 1

        # 3. Flip mock portal status to RESOLVED and run status sync sweep
        req = urllib.request.Request(
            f"http://127.0.0.1:{api_port}/mock-portal-api/submissions/{ref_num}/status",
            data=json.dumps({"portal_status": "RESOLVED"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200

        with Session(engine) as session:
            with session.begin():
                sync = run_status_sync_sweep(session, settings=e2e_settings)
                assert sync.moved_to_verification_count >= 1

        with Session(engine) as session:
            inc = session.get(Incident, incident_id)
            assert inc is not None
            assert inc.status == WorkflowStatus.RESOLVED_PENDING_VERIFICATION.value
    finally:
        api_proc.terminate()
        web_proc.terminate()
        api_proc.wait(timeout=5)
        web_proc.wait(timeout=5)
        engine.dispose()
