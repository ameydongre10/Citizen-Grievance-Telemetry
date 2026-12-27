"""Phase 8 full-lifecycle Playwright E2E + Slow-3G resilience test."""

import io
import json
import os
import socket
import subprocess
import time
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from PIL import Image
from playwright.sync_api import sync_playwright
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.domain.enums import Category, FilingStatus, WorkflowStatus
from app.models import FilingJob, Incident, Ward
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


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become ready at {url}")


def _write_png(path: Path) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(15, 118, 110)).save(buf, format="PNG")
    path.write_bytes(buf.getvalue())


DB_URL = _get_test_db_url()
WEB_BUILT = (
    Path(__file__).resolve().parents[2] / "web" / ".next" / "BUILD_ID"
).is_file()

pytestmark = pytest.mark.skipif(
    DB_URL is None or not WEB_BUILT,
    reason="Requires live PostGIS DB and built web/ (.next/BUILD_ID) for Phase 8 E2E",
)


def _api_json(
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    token: str | None = None,
) -> dict | list:
    headers: dict[str, str] = {}
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_15_citizens_full_lifecycle_and_slow_3g_playwright(tmp_path: Path) -> None:
    """E2E: 15 citizens cluster -> demo portal -> breach -> resolve -> reopen -> score drops."""
    assert DB_URL is not None
    repo_root = Path(__file__).resolve().parents[2]
    api_dir = repo_root / "api"
    web_dir = repo_root / "web"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    after_photo_path = tmp_path / "repair_after.png"
    reopen_photo_path = tmp_path / "still_leaking.png"
    _write_png(after_photo_path)
    _write_png(reopen_photo_path)

    os.environ["DATABASE_URL"] = DB_URL
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DEMO_MODE"] = "true"
    os.environ["DEMO_OTP_CODE"] = "000000"
    os.environ["JWT_SECRET"] = "test-jwt-secret-key-for-p8-e2e-32bytes"
    os.environ["UPLOAD_DIR"] = str(upload_dir)
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["SEED_ADMIN_PASSWORD"] = "test_p8_admin_pw"
    os.environ["SEED_OFFICER_1_PASSWORD"] = "test_p8_off1_pw"
    os.environ["SEED_OFFICER_2_PASSWORD"] = "test_p8_off2_pw"
    get_settings.cache_clear()

    engine = create_engine(DB_URL, pool_pre_ping=True)
    alembic_cfg = Config(str(api_dir / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", DB_URL)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    with Session(engine) as session:
        with session.begin():
            seed_all(session)
            # Pre-seed 5 fast verified closures in SAMPLE-KANPUR-NW for baseline score
            nw_ward = session.scalar(
                select(Ward).where(Ward.code == "SAMPLE-KANPUR-NW")
            )
            assert nw_ward is not None
            now = datetime.now(UTC)
            for _ in range(5):
                session.add(
                    Incident(
                        id=uuid.uuid4(),
                        ward_id=nw_ward.id,
                        anchor_point="SRID=4326;POINT(80.3200 26.4600)",
                        category=Category.GARBAGE.value,
                        urgency="Low",
                        status=WorkflowStatus.VERIFIED_CLOSED.value,
                        sla_hours=12,
                        created_at=now - timedelta(hours=3),
                        resolved_at=now - timedelta(hours=2),
                        closed_at=now - timedelta(hours=1),
                        updated_at=now,
                    )
                )

    api_port = 8000
    web_port = _free_port()
    api_base = f"http://localhost:{api_port}"
    web_base = f"http://localhost:{web_port}"

    api_env = os.environ.copy()
    api_env["MOCK_PORTAL_BASE_URL"] = web_base
    api_env["CORS_ORIGINS"] = f"{web_base},http://127.0.0.1:{web_port},http://localhost:3000"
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
        _wait_http(f"{api_base}/health")
        _wait_http(f"{web_base}/mock-portal")

        # Baseline leaderboard score for SAMPLE-KANPUR-NW
        lb_before = _api_json(f"{api_base}/wards/leaderboard")
        assert isinstance(lb_before, list)
        nw_before = next(r for r in lb_before if r["ward"]["code"] == "SAMPLE-KANPUR-NW")
        baseline_score = float(nw_before["score"])
        assert baseline_score > 90.0

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # A. Slow 3G test + Citizen #1 files pipeline burst through the UI (/)
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send(
                "Network.emulateNetworkConditions",
                {
                    "offline": False,
                    "downloadThroughput": 50 * 1024,  # 400 kbps Slow 3G
                    "uploadThroughput": 25 * 1024,
                    "latency": 300,
                },
            )

            page.goto(web_base, wait_until="networkidle", timeout=30000)
            # Step 1: Location -> manual coordinates inside SAMPLE-KANPUR-NW
            page.get_by_label("Latitude").fill("26.4625")
            page.get_by_label("Longitude").fill("80.3225")
            page.get_by_role("button", name="Update Pin").click()
            page.get_by_text("SAMPLE Ward 1", exact=False).wait_for(timeout=20000)
            page.get_by_role("button", name="Next").click()

            # Step 2: Water & Sewage pipeline burst
            page.get_by_role("radio", name="Water & Sewage", exact=False).click()
            page.locator("#complaint-text").fill(
                "Major water pipeline burst flooding road near SAMPLE Ward 1"
            )
            page.get_by_role("button", name="Next").click()

            # Step 3: Skip optional photo
            page.get_by_role("button", name="Skip photo & Continue").click()

            # Step 4: Phone OTP + Submit under Slow 3G
            page.get_by_label("Mobile Number").fill("9666666600")
            page.get_by_role("button", name="Send OTP").click()
            page.get_by_label("Enter OTP").wait_for(timeout=15000)
            page.get_by_label("Enter OTP").fill("000000")
            submit_btn = page.get_by_role("button", name="Verify & Submit Report")
            submit_btn.click()

            # Wait for Step 5 tracking link
            track_link = page.locator("a[href^='/track/']").first
            track_link.wait_for(timeout=25000)
            track_href = track_link.get_attribute("href")
            assert track_href is not None
            token_c1 = track_href.split("/track/")[-1]

            # Restore normal network speed for Citizens 2-15 & officer dashboard flow
            cdp.send(
                "Network.emulateNetworkConditions",
                {
                    "offline": False,
                    "downloadThroughput": -1,
                    "uploadThroughput": -1,
                    "latency": 0,
                },
            )

            # B. Citizens #2 through #15 report the exact same pipeline burst
            boundary_headers = {"Content-Type": "application/json"}
            for idx in range(2, 16):
                phone = f"96666666{idx:02d}"
                _api_json(
                    f"{api_base}/auth/otp/request",
                    method="POST",
                    body={"phone": phone},
                )
                auth_data = _api_json(
                    f"{api_base}/auth/otp/verify",
                    method="POST",
                    body={"phone": phone, "code": "000000"},
                )
                assert isinstance(auth_data, dict)
                c_tok = auth_data["access_token"]
                # Multipart POST using boundary
                boundary = f"----P8Bound{uuid.uuid4().hex}"
                parts = []
                for field, val in [
                    ("category", "water_sewage"),
                    ("lat", f"{26.4625 + idx * 0.00002:.6f}"),
                    ("lng", f"{80.3225 + idx * 0.00002:.6f}"),
                    ("text", f"Pipeline burst flooding junction citizen {idx}"),
                    ("idempotency_key", f"p8-burst-{idx}-{uuid.uuid4()}"),
                ]:
                    parts.append(
                        f"--{boundary}\r\n"
                        f'Content-Disposition: form-data; name="{field}"\r\n\r\n'
                        f"{val}\r\n"
                    )
                payload_bytes = ("".join(parts) + f"--{boundary}--\r\n").encode("utf-8")
                req = urllib.request.Request(
                    f"{api_base}/complaints",
                    data=payload_bytes,
                    headers={
                        "Authorization": f"Bearer {c_tok}",
                        "Content-Type": f"multipart/form-data; boundary={boundary}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    assert resp.status == 201
                _ = boundary_headers

            # Confirm all 15 distinct citizens merged into ONE incident
            track_data = _api_json(f"{api_base}/track/{token_c1}")
            assert isinstance(track_data, dict)
            burst_inc_id = track_data["incident_id"]
            assert track_data["impact"]["distinct_citizens"] == 15
            assert track_data["impact"]["is_hotspot"] is True

            # C. Officer logs in and runs worker job to file on Demo Portal via MockPortalAdapter
            off_login = _api_json(
                f"{api_base}/auth/login",
                method="POST",
                body={
                    "email": "officer1@kanpur-sample.local",
                    "password": "test_p8_off1_pw",
                },
            )
            assert isinstance(off_login, dict)
            off_tok = off_login["access_token"]

            with Session(engine) as session:
                job = session.scalar(
                    select(FilingJob)
                    .where(FilingJob.incident_id == uuid.UUID(burst_inc_id))
                    .order_by(FilingJob.created_at.asc())
                    .limit(1)
                )
                assert job is not None
                job_id = str(job.id)

            filed_job = _api_json(
                f"{api_base}/gov-bridge/jobs/{job_id}/run",
                method="POST",
                token=off_tok,
            )
            assert isinstance(filed_job, dict)
            assert filed_job["status"] == FilingStatus.FILED.value, filed_job
            assert str(filed_job["external_reference"]).startswith("DEMO-")

            # D. Advance demo clock +25h (past 24h water_sewage SLA) -> breach & auto-escalate
            clock_res = _api_json(
                f"{api_base}/demo/advance-clock",
                method="POST",
                body={"hours": 25},
                token=off_tok,
            )
            assert isinstance(clock_res, dict)
            assert clock_res["escalated_count"] >= 1

            # E. Officer signs into /dashboard, opens Escalation Queue, Resolves with photo
            off_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            off_page = off_ctx.new_page()
            off_page.goto(f"{web_base}/dashboard", wait_until="domcontentloaded")
            off_page.locator("#dashboard-staff-email").fill("officer1@kanpur-sample.local")
            off_page.locator("#dashboard-staff-password").fill("test_p8_off1_pw")
            off_page.get_by_role("button", name="Sign in to Command Centre").click()
            off_page.get_by_role("button", name="Escalation Queue").wait_for(timeout=15000)
            off_page.get_by_role("button", name="Escalation Queue").click()
            off_page.get_by_text("Hotspot (15)", exact=False).wait_for(timeout=15000)
            off_page.get_by_role("button", name="Assign to me").first.click()
            off_page.get_by_role("button", name="Resolve").first.wait_for(timeout=15000)
            off_page.get_by_role("button", name="Resolve").first.click()
            off_page.locator("#resolve-after-photo").set_input_files(str(after_photo_path))
            off_page.get_by_role("button", name="Submit Repair & Resolve").click()
            off_page.get_by_text("No at-risk or breached incidents", exact=False).wait_for(
                timeout=15000
            )
            off_ctx.close()

            # F. Citizen #1 opens /track/[token], logs in via OTP, and reopens with a photo
            page.goto(f"{web_base}/track/{token_c1}", wait_until="domcontentloaded")
            page.get_by_text("15 citizens", exact=False).wait_for(timeout=15000)
            page.get_by_label("Reporter Mobile Number").fill("9666666600")
            page.get_by_role("button", name="Send OTP").click()
            page.get_by_label("Enter OTP").wait_for(timeout=15000)
            page.get_by_label("Enter OTP").fill("000000")
            page.get_by_role("button", name="Verify Phone").click()
            page.get_by_role("button", name="Nahi, reopen karein").wait_for(timeout=15000)
            page.locator("input[type='file']").set_input_files(str(reopen_photo_path))
            page.get_by_role("button", name="Nahi, reopen karein").click()
            page.get_by_text("Reopened", exact=True).first.wait_for(timeout=15000)

            ctx.close()
            browser.close()

        # G. Verify incident is REOPENED and ward score fell vs baseline
        final_track = _api_json(f"{api_base}/track/{token_c1}")
        assert isinstance(final_track, dict)
        assert final_track["status"] == WorkflowStatus.REOPENED.value

        lb_after = _api_json(f"{api_base}/wards/leaderboard")
        assert isinstance(lb_after, list)
        nw_after = next(r for r in lb_after if r["ward"]["code"] == "SAMPLE-KANPUR-NW")
        assert nw_after["fake_closures"] == 1
        assert float(nw_after["score"]) < baseline_score
    finally:
        for proc in (api_proc, web_proc):
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                proc.terminate()
                proc.wait(timeout=10)
        engine.dispose()
