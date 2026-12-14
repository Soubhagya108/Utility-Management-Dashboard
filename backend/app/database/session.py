import logging
from collections.abc import Generator
from threading import Lock

from fastapi import HTTPException, status
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings


logger = logging.getLogger("app.database")


class DatabaseConfigurationError(RuntimeError):
    """Raised when the database URL is invalid or uses an unsupported driver."""


class DatabaseNotConfiguredError(DatabaseConfigurationError):
    """Raised when no database URL has been provided."""


def get_database_url(configuration: Settings | None = None) -> URL:
    config = configuration or settings
    configured_url: SecretStr | None = config.database_url

    if configured_url is None or not configured_url.get_secret_value().strip():
        raise DatabaseNotConfiguredError(
            "Database is not configured. Set the DATABASE_URL environment variable."
        )

    try:
        database_url = make_url(configured_url.get_secret_value().strip())
    except ArgumentError as exc:
        raise DatabaseConfigurationError(
            "DATABASE_URL is invalid; expected a PostgreSQL Psycopg URL."
        ) from exc

    if database_url.drivername != "postgresql+psycopg":
        raise DatabaseConfigurationError(
            "DATABASE_URL is invalid; expected a PostgreSQL Psycopg URL."
        )

    return database_url


_engine: Engine | None = None
_engine_url: URL | None = None
_engine_lock = Lock()


def get_engine() -> Engine:
    global _engine, _engine_url

    database_url = get_database_url()
    with _engine_lock:
        if _engine is not None and _engine_url == database_url:
            return _engine

        if _engine is not None:
            _engine.dispose()

        try:
            _engine = create_engine(
                database_url,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10,
                pool_timeout=30,
            )
        except ArgumentError as exc:
            _engine = None
            _engine_url = None
            raise DatabaseConfigurationError(
                "DATABASE_URL is invalid; expected a PostgreSQL Psycopg URL."
            ) from exc

        _engine_url = database_url
        return _engine


def dispose_engine() -> None:
    global _engine, _engine_url

    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None
            _engine_url = None


def get_db() -> Generator[Session, None, None]:
    try:
        session = Session(bind=get_engine(), expire_on_commit=False)
    except DatabaseNotConfiguredError as exc:
        logger.warning("Database session requested without configuration.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except DatabaseConfigurationError as exc:
        logger.error("Database configuration is invalid.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database configuration is invalid.",
        ) from exc

    try:
        yield session
    finally:
        session.close()
