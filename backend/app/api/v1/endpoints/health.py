import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database.session import (
    DatabaseConfigurationError,
    DatabaseNotConfiguredError,
    get_engine,
)


logger = logging.getLogger("app.api.health")
router = APIRouter(tags=["health"])


@router.get("/health")
def read_health() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/readiness")
def read_readiness(response: Response) -> dict[str, object]:
    try:
        engine = get_engine()
    except DatabaseNotConfiguredError:
        database_status = {
            "status": "not_configured",
            "detail": "DATABASE_URL is not configured.",
        }
    except DatabaseConfigurationError:
        database_status = {
            "status": "invalid_configuration",
            "detail": "DATABASE_URL is invalid; expected a PostgreSQL Psycopg URL.",
        }
    else:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            logger.error("Database readiness check failed (%s).", type(exc).__name__)
            database_status = {
                "status": "unavailable",
                "detail": "The configured database is unavailable.",
            }
        else:
            database_status = {"status": "ready"}

    is_ready = database_status["status"] == "ready"
    response.status_code = (
        status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    )

    return {
        "status": "ready" if is_ready else "initializing",
        "database": database_status,
    }
