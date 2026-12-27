"""Database engine, session factory, and declarative base."""

import ssl
from collections.abc import Generator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def prepare_pg8000_url_and_args(raw_url: str) -> tuple[str, dict[str, object]]:
    """Normalize Neon/Postgres URIs for pg8000 and map sslmode into ssl_context."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+pg8000://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+pg8000://" + url[len("postgresql://") :]

    parts = urlsplit(url)
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    connect_args: dict[str, object] = {}

    if parts.scheme.startswith("postgresql+pg8000"):
        filtered: list[tuple[str, str]] = []
        ssl_requested = False
        for k, v in query_items:
            lower_k = k.lower()
            if lower_k == "sslmode":
                if v.lower() not in {"disable", "allow"}:
                    ssl_requested = True
            elif lower_k == "channel_binding":
                continue
            else:
                filtered.append((k, v))
        if ssl_requested:
            connect_args["ssl_context"] = ssl.create_default_context()
        clean_query = urlencode(filtered)
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, clean_query, parts.fragment)
        )

    return url, connect_args


def build_sqlalchemy_engine(
    database_url: str, *, use_null_pool: bool = False
) -> Engine:
    """Create a SQLAlchemy Engine cleanly handling pg8000 TLS query parameters."""
    clean_url, connect_args = prepare_pg8000_url_and_args(database_url)
    kwargs: dict[str, object] = {
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }
    if use_null_pool:
        kwargs["poolclass"] = NullPool
    return create_engine(clean_url, **kwargs)


def get_engine() -> Engine | None:
    """Return a lazily initialized SQLAlchemy engine when DATABASE_URL is configured."""
    global _engine, _session_factory
    settings = get_settings()
    if not settings.database_url:
        return None
    if _engine is None:
        _engine = build_sqlalchemy_engine(settings.database_url)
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
