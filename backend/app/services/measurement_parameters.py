import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import MeterParameter
from app.schemas.measurement_parameter import (
    MeasurementParameterCreate,
    MeasurementParameterFilters,
    MeasurementParameterListResponse,
    MeasurementParameterResponse,
    MeasurementParameterUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.measurement_parameters")


def _require_active_unit(db: Session, unit_code: str) -> None:
    unit = db.get(EngineeringUnit, unit_code)
    if unit is None:
        raise MasterDataValidationError(
            f"Referenced default_unit_code '{unit_code}' does not exist."
        )
    if not unit.is_active:
        raise MasterDataValidationError(
            f"Referenced default_unit_code '{unit_code}' is inactive."
        )


def create_parameter(
    db: Session,
    payload: MeasurementParameterCreate,
) -> MeasurementParameterResponse:
    """Register a canonical measurement parameter bound to an active unit."""
    if db.get(MeasurementParameter, payload.parameter_code) is not None:
        raise MasterDataConflictError(
            f"Measurement parameter '{payload.parameter_code}' already exists."
        )

    _require_active_unit(db, payload.default_unit_code)

    parameter = MeasurementParameter(**payload.model_dump())
    db.add(parameter)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Measurement parameter '{payload.parameter_code}' already exists."
        ),
        action_label="Measurement parameter insert",
        refresh_target=parameter,
    )
    return to_utc_response(parameter, MeasurementParameterResponse, db)


def list_parameters(
    db: Session,
    filters: MeasurementParameterFilters,
) -> MeasurementParameterListResponse:
    """List canonical measurement parameters matching optional filters."""
    statement = select(MeasurementParameter)
    if filters.utility_type is not None:
        statement = statement.where(
            MeasurementParameter.utility_type == filters.utility_type
        )
    if filters.is_active is not None:
        statement = statement.where(
            MeasurementParameter.is_active == filters.is_active
        )
    statement = statement.order_by(MeasurementParameter.parameter_code.asc())

    try:
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Measurement parameter query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, MeasurementParameterResponse, db) for row in rows]
    return MeasurementParameterListResponse(items=items, total=len(items))


def get_parameter(
    db: Session,
    parameter_code: str,
) -> MeasurementParameterResponse:
    """Retrieve a single measurement parameter by parameter_code."""
    try:
        parameter = db.get(MeasurementParameter, parameter_code)
    except SQLAlchemyError as exc:
        logger.error("Measurement parameter lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if parameter is None:
        raise MasterDataNotFoundError(
            f"Measurement parameter '{parameter_code}' was not found."
        )
    return to_utc_response(parameter, MeasurementParameterResponse, db)


def update_parameter(
    db: Session,
    parameter_code: str,
    payload: MeasurementParameterUpdate,
) -> MeasurementParameterResponse:
    """Update mutable metadata, bounds, unit, or status for a parameter."""
    try:
        parameter = db.get(MeasurementParameter, parameter_code)
    except SQLAlchemyError as exc:
        logger.error("Measurement parameter lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if parameter is None:
        raise MasterDataNotFoundError(
            f"Measurement parameter '{parameter_code}' was not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    next_unit_code = updates.get("default_unit_code", parameter.default_unit_code)
    next_is_active = updates.get("is_active", parameter.is_active)

    if parameter.is_active and next_is_active is False:
        active_meter_param = db.scalar(
            select(MeterParameter.id).where(
                MeterParameter.parameter_code == parameter_code,
                MeterParameter.is_active.is_(True),
            )
        )
        if active_meter_param is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate measurement parameter '{parameter_code}' "
                "while active meter parameters reference it."
            )

    if "default_unit_code" in updates or next_is_active is True:
        _require_active_unit(db, next_unit_code)

    next_min = updates.get("min_valid_value", parameter.min_valid_value)
    next_max = updates.get("max_valid_value", parameter.max_valid_value)
    if next_min is not None and next_max is not None and next_min > next_max:
        raise MasterDataValidationError(
            "min_valid_value must not exceed max_valid_value."
        )

    for field_name, value in updates.items():
        setattr(parameter, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Measurement parameter '{parameter_code}' conflicts with an existing record."
        ),
        action_label="Measurement parameter update",
        refresh_target=parameter,
    )
    return to_utc_response(parameter, MeasurementParameterResponse, db)
