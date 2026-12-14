import logging
from datetime import timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.electricity_measurement import ElectricityMeasurement
from app.schemas.electricity_measurement import (
    ElectricityMeasurementCreate,
    ElectricityMeasurementFilters,
    ElectricityMeasurementListResponse,
    ElectricityMeasurementResponse,
)


logger = logging.getLogger("app.api.electricity_measurements")
router = APIRouter(prefix="/electricity/measurements", tags=["electricity"])


def _response_for_measurement(
    measurement: ElectricityMeasurement,
    db: Session,
) -> ElectricityMeasurementResponse:
    if db.get_bind().dialect.name != "sqlite":
        return ElectricityMeasurementResponse.model_validate(measurement)

    values = {
        field_name: getattr(measurement, field_name)
        for field_name in ElectricityMeasurementResponse.model_fields
    }
    # API writes are normalized to UTC; SQLite drops offsets when reading dates.
    for field_name in ("timestamp", "last_communication_at", "created_at"):
        value = values[field_name]
        if value is not None and value.utcoffset() is None:
            values[field_name] = value.replace(tzinfo=timezone.utc)

    return ElectricityMeasurementResponse.model_validate(values)


@router.post(
    "",
    response_model=ElectricityMeasurementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_electricity_measurement(
    measurement: ElectricityMeasurementCreate,
    db: Session = Depends(get_db),
) -> ElectricityMeasurementResponse:
    measurement_values = measurement.model_dump()
    measurement_values["timestamp"] = measurement.timestamp.astimezone(timezone.utc)
    if measurement.last_communication_at is not None:
        measurement_values["last_communication_at"] = (
            measurement.last_communication_at.astimezone(timezone.utc)
        )
    new_measurement = ElectricityMeasurement(**measurement_values)
    db.add(new_measurement)

    try:
        db.commit()
        db.refresh(new_measurement)
    except IntegrityError as exc:
        db.rollback()
        logger.warning(
            "Electricity measurement insert violated an integrity constraint (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Measurement violates a database integrity constraint.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "Electricity measurement insert failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc

    return _response_for_measurement(new_measurement, db)


def _measurement_filter_clauses(
    filters: ElectricityMeasurementFilters,
) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []
    for field_name in (
        "plant_id",
        "equipment_id",
        "meter_id",
        "parameter",
        "quality_status",
        "scope",
    ):
        value = getattr(filters, field_name)
        if value is not None:
            clauses.append(getattr(ElectricityMeasurement, field_name) == value)

    if filters.start_time is not None:
        clauses.append(ElectricityMeasurement.timestamp >= filters.start_time)
    if filters.end_time is not None:
        clauses.append(ElectricityMeasurement.timestamp <= filters.end_time)

    return clauses


@router.get(
    "",
    response_model=ElectricityMeasurementListResponse,
)
def list_electricity_measurements(
    filters: Annotated[ElectricityMeasurementFilters, Query()],
    db: Session = Depends(get_db),
) -> ElectricityMeasurementListResponse:
    filter_clauses = _measurement_filter_clauses(filters)
    count_statement = (
        select(func.count())
        .select_from(ElectricityMeasurement)
        .where(*filter_clauses)
    )
    statement = (
        select(ElectricityMeasurement)
        .where(*filter_clauses)
        .order_by(
            ElectricityMeasurement.timestamp.desc(),
            ElectricityMeasurement.id.desc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )

    try:
        total = db.scalar(count_statement) or 0
        measurements = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error(
            "Electricity measurements query failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc

    items = [
        _response_for_measurement(measurement, db)
        for measurement in measurements
    ]
    return ElectricityMeasurementListResponse(
        items=items,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        has_more=filters.offset + len(items) < total,
    )
