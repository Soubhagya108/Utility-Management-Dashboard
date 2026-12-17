import logging
from datetime import datetime, timezone
from typing import TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session


ResponseModelT = TypeVar("ResponseModelT", bound=BaseModel)


class MasterDataServiceError(Exception):
    """Base error raised by master-data service operations."""


class MasterDataNotFoundError(MasterDataServiceError):
    """Raised when a requested master-data resource does not exist."""


class MasterDataConflictError(MasterDataServiceError):
    """Raised when an operation violates a uniqueness or conflict rule."""


class MasterDataValidationError(MasterDataServiceError):
    """Raised when an operation violates a business relationship or state rule."""


class MasterDataDatabaseError(MasterDataServiceError):
    """Raised when the database fails unexpectedly during a master-data call."""


def to_utc_response(
    record: object,
    response_model: type[ResponseModelT],
    db: Session,
    timestamp_fields: tuple[str, ...] = ("created_at", "updated_at"),
) -> ResponseModelT:
    """Serialize an ORM model while restoring UTC offsets dropped by SQLite."""
    if db.get_bind().dialect.name != "sqlite":
        return response_model.model_validate(record)

    values = {
        field_name: getattr(record, field_name)
        for field_name in response_model.model_fields
    }
    for field_name in timestamp_fields:
        value = values.get(field_name)
        if isinstance(value, datetime) and value.utcoffset() is None:
            values[field_name] = value.replace(tzinfo=timezone.utc)

    return response_model.model_validate(values)


def commit_or_raise(
    db: Session,
    *,
    logger: logging.Logger,
    conflict_detail: str,
    action_label: str,
    refresh_target: object | None = None,
) -> None:
    """Commit the current transaction and translate database errors consistently."""
    try:
        db.commit()
        if refresh_target is not None:
            db.refresh(refresh_target)
    except IntegrityError as exc:
        db.rollback()
        logger.warning(
            "%s violated a database integrity constraint (%s).",
            action_label,
            type(exc).__name__,
        )
        raise MasterDataConflictError(conflict_detail) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("%s failed (%s).", action_label, type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def http_exception_for_service_error(exc: MasterDataServiceError) -> HTTPException:
    """Map a master-data service exception to an HTTPException."""
    if isinstance(exc, MasterDataNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, MasterDataConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, MasterDataValidationError):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=str(exc),
    )


def require_nonempty_path_id(raw_value: str, field_name: str) -> str:
    """Strip a path identifier and raise 422 if blank."""
    normalized = raw_value.strip()
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{field_name} must not be blank.",
        )
    return normalized
