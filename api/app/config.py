"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Runtime settings for the FastAPI service."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str | None = None
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"
    environment: str = "development"
    demo_mode: bool = False
    demo_otp_code: str | None = None
    jwt_secret: str | None = None
    jwt_ttl_minutes: int = 480
    upload_dir: str = "uploads"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    mock_portal_base_url: str = "http://localhost:3000"
    portal_adapter_mode: str = "auto"

    # Seed credentials (must be provided via environment; never hardcoded)
    seed_admin_email: str = "admin@kanpur-sample.local"
    seed_admin_password: str | None = None
    seed_officer_1_email: str = "officer1@kanpur-sample.local"
    seed_officer_1_password: str | None = None
    seed_officer_2_email: str = "officer2@kanpur-sample.local"
    seed_officer_2_password: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
