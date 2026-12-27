"""Database engine, session factory, and declarative base."""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine | None:
    """Return a lazily initialized SQLAlchemy engine when DATABASE_URL is configured."""
    global _engine, _session_factory
    settings = get_settings()
    if not settings.database_url:
        return None
    if _engine is None:
        _engine = create_engine(settings.database_url, pool_pre_ping=True)
        _session_factory = sessionmaker(bind=_engine, autocommit=False, autoflush=False)
    return _engine


def reset_engine() -> None:
    """Dispose and reset cached engine state (used in tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy session."""
    get_engine()
    if _session_factory is None:
        raise RuntimeError("DATABASE_URL is not configured")
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()


def check_database_health() -> tuple[bool, str | None, str | None]:
    """Verify database connectivity and PostGIS availability.

    Returns:
        Tuple of (is_healthy, postgis_version, error_summary).
    """
    engine = get_engine()
    if engine is None:
        return False, None, "DATABASE_URL is not configured"

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            postgis_version: str | None = None
            if engine.dialect.name == "postgresql":
                row = conn.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")
                ).first()
                if row is not None:
                    postgis_version = str(row[0])
            return True, postgis_version, None
    except Exception as exc:  # noqa: BLE001
        return False, None, type(exc).__name__
