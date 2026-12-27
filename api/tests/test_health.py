"""Tests for the Phase 1 /health endpoint."""

from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import check_database_health, reset_engine
from app.main import create_app


def test_check_database_health_unconfigured(monkeypatch) -> None:
    """check_database_health reports unconfigured when DATABASE_URL is absent."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    reset_engine()
    monkeypatch.setattr(
        "app.db.get_settings",
        lambda: type("S", (), {"database_url": None})(),
    )
    ok, postgis, detail = check_database_health()
    assert ok is False
    assert postgis is None
    assert detail == "DATABASE_URL is not configured"


def test_health_ok(monkeypatch) -> None:
    """GET /health returns 200 OK when the database check succeeds."""
    monkeypatch.setattr(
        "app.main.check_database_health",
        lambda: (True, "3.4.2", None),
    )
    client = TestClient(create_app())

    res = client.get("/health")

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["postgis"] == "3.4.2"
    assert body["detail"] is None
    assert "timestamp_utc" in body


def test_health_degraded_when_db_fails(monkeypatch) -> None:
    """GET /health returns 503 Service Unavailable when the database check fails."""
    monkeypatch.setattr(
        "app.main.check_database_health",
        lambda: (False, None, "OperationalError"),
    )
    client = TestClient(create_app())

    res = client.get("/health")

    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["database"] == "error"
    assert body["detail"] == "OperationalError"
