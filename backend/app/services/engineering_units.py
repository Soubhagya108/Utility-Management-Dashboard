import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.engineering_unit import EngineeringUnit
from app.models.equipment import Equipment
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import MeterParameter, MeterParameterMapping
from app.schemas.engineering_unit import (
    EngineeringUnitCreate,
    EngineeringUnitFilters,
    EngineeringUnitListResponse,
    EngineeringUnitResponse,
    EngineeringUnitUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.engineering_units")


def create_unit(
    db: Session,
    payload: EngineeringUnitCreate,
) -> EngineeringUnitResponse:
    """Register a new canonical engineering unit."""
    existing = db.get(EngineeringUnit, payload.unit_code)
    if existing is not None:
        raise MasterDataConflictError(
            f"Engineering unit '{payload.unit_code}' already exists."
        )

    unit = EngineeringUnit(**payload.model_dump())
    db.add(unit)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Engineering unit '{payload.unit_code}' already exists.",
        action_label="Engineering unit insert",
        refresh_target=unit,
    )
    return to_utc_response(unit, EngineeringUnitResponse, db, ("created_at",))


def list_units(
    db: Session,
    filters: EngineeringUnitFilters,
) -> EngineeringUnitListResponse:
    """List engineering units matching optional quantity_type and active filters."""
    statement = select(EngineeringUnit)
    if filters.quantity_type is not None:
        statement = statement.where(
            EngineeringUnit.quantity_type == filters.quantity_type
        )
    if filters.is_active is not None:
        statement = statement.where(EngineeringUnit.is_active == filters.is_active)
    statement = statement.order_by(EngineeringUnit.unit_code.asc())

    try:
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Engineering unit query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [
        to_utc_response(row, EngineeringUnitResponse, db, ("created_at",))
        for row in rows
    ]
    return EngineeringUnitListResponse(items=items, total=len(items))


def get_unit(db: Session, unit_code: str) -> EngineeringUnitResponse:
    """Retrieve a single engineering unit by unit_code."""
    try:
        unit = db.get(EngineeringUnit, unit_code)
    except SQLAlchemyError as exc:
        logger.error("Engineering unit lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if unit is None:
        raise MasterDataNotFoundError(
            f"Engineering unit '{unit_code}' was not found."
        )
    return to_utc_response(unit, EngineeringUnitResponse, db, ("created_at",))


def update_unit(
    db: Session,
    unit_code: str,
    payload: EngineeringUnitUpdate,
) -> EngineeringUnitResponse:
    """Update mutable metadata or active status for an engineering unit."""
    try:
        unit = db.get(EngineeringUnit, unit_code)
    except SQLAlchemyError as exc:
        logger.error("Engineering unit lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if unit is None:
        raise MasterDataNotFoundError(
            f"Engineering unit '{unit_code}' was not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    if unit.is_active and updates.get("is_active") is False:
        active_param = db.scalar(
            select(MeasurementParameter.parameter_code).where(
                MeasurementParameter.default_unit_code == unit_code,
                MeasurementParameter.is_active.is_(True),
            )
        )
        if active_param is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate engineering unit '{unit_code}' while active "
                "measurement parameters reference it."
            )
        active_equipment = db.scalar(
            select(Equipment.equipment_id).where(
                Equipment.rated_capacity_unit == unit_code,
                Equipment.is_active.is_(True),
            )
        )
        if active_equipment is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate engineering unit '{unit_code}' while active "
                "equipment references it."
            )
        active_meter_param = db.scalar(
            select(MeterParameter.id).where(
                MeterParameter.target_unit_code == unit_code,
                MeterParameter.is_active.is_(True),
            )
        )
        if active_meter_param is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate engineering unit '{unit_code}' while active "
                "meter parameters use it as target_unit_code."
            )
        active_mapping = db.scalar(
            select(MeterParameterMapping.id).where(
                MeterParameterMapping.source_unit_code == unit_code,
                MeterParameterMapping.is_active.is_(True),
            )
        )
        if active_mapping is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate engineering unit '{unit_code}' while active "
                "meter parameter mappings use it as source_unit_code."
            )

    for field_name, value in updates.items():
        setattr(unit, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Engineering unit '{unit_code}' conflicts with an existing record.",
        action_label="Engineering unit update",
        refresh_target=unit,
    )
    return to_utc_response(unit, EngineeringUnitResponse, db, ("created_at",))
