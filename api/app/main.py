"""FastAPI application entrypoint."""

from datetime import UTC, datetime

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.auth import validate_startup_security
from app.config import get_settings
from app.db import check_database_health
from app.errors import register_exception_handlers
from app.routers import (
    auth,
    complaints,
    dashboard,
    demo,
    gov_bridge,
    incidents,
    mock_portal,
    wards,
)


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str
    database: str
    postgis: str | None = None
    detail: str | None = None
    timestamp_utc: datetime


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    validate_startup_security(settings)

    application = FastAPI(
        title="Civic Grievance Platform API",
        version="0.3.0",
        description="REST API for Tier-2/3 Indian city grievance management (Kanpur pilot).",
    )

    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
        summary="Check API and database health",
    )
    def health(response: Response) -> HealthResponse:
        is_healthy, postgis_version, error_summary = check_database_health()
        now_utc = datetime.now(UTC)

        if not is_healthy:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return HealthResponse(
                status="degraded",
                database="error",
                postgis=None,
                detail=error_summary,
                timestamp_utc=now_utc,
            )

        return HealthResponse(
            status="ok",
            database="ok",
            postgis=postgis_version,
            detail=None,
            timestamp_utc=now_utc,
        )

    application.include_router(auth.router)
    application.include_router(wards.router)
    application.include_router(complaints.router)
    application.include_router(incidents.router)
    application.include_router(mock_portal.router)
    application.include_router(gov_bridge.router)
    application.include_router(dashboard.router)
    application.include_router(demo.router)

    return application


app = create_app()
