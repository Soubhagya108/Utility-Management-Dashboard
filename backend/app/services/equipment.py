import logging

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.equipment import Equipment
from app.models.meter import Meter, MeterEquipmentLink
from app.models.plant import Plant
from app.schemas.equipment import (
    EquipmentCreate,
    EquipmentFilters,
    EquipmentListResponse,
    EquipmentResponse,
    EquipmentUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.equipment")


def _validate_plant_reference(
    db: Session,
    plant_id: str,
    *,
    require_active: bool,
) -> Plant:
    plant = db.get(Plant, plant_id)
    if plant is None:
        raise MasterDataValidationError(
            f"Referenced plant_id '{plant_id}' does not exist."
        )
    if require_active and not plant.is_active:
        raise MasterDataValidationError(
            f"Referenced plant_id '{plant_id}' is inactive."
        )
    return plant


def _validate_area_reference(
    db: Session,
    area_id: str | None,
    *,
    plant_id: str,
    require_active: bool,
) -> None:
    if area_id is None:
        return
    area = db.get(Area, area_id)
    if area is None:
        raise MasterDataValidationError(
            f"Referenced area_id '{area_id}' does not exist."
        )
    if area.plant_id != plant_id:
        raise MasterDataValidationError(
            f"area_id '{area_id}' does not belong to plant '{plant_id}'."
        )
    if require_active and not area.is_active:
        raise MasterDataValidationError(
            f"Referenced area_id '{area_id}' is inactive."
        )


def _validate_unit_reference(
    db: Session,
    unit_code: str | None,
    *,
    require_active: bool,
) -> None:
    if unit_code is None:
        return
    unit = db.get(EngineeringUnit, unit_code)
    if unit is None:
        raise MasterDataValidationError(
            f"Referenced rated_capacity_unit '{unit_code}' does not exist."
        )
    if require_active and not unit.is_active:
        raise MasterDataValidationError(
            f"Referenced rated_capacity_unit '{unit_code}' is inactive."
        )


def _require_unique_equipment_code(
    db: Session,
    *,
    plant_id: str,
    equipment_code: str | None,
    exclude_equipment_id: str | None = None,
) -> None:
    if equipment_code is None:
        return
    statement = select(Equipment.equipment_id).where(
        Equipment.plant_id == plant_id,
        Equipment.equipment_code == equipment_code,
    )
    if exclude_equipment_id is not None:
        statement = statement.where(
            Equipment.equipment_id != exclude_equipment_id
        )
    if db.scalar(statement) is not None:
        raise MasterDataConflictError(
            f"Equipment code '{equipment_code}' is already assigned in plant '{plant_id}'."
        )


def create_equipment(
    db: Session,
    payload: EquipmentCreate,
) -> EquipmentResponse:
    """Register an equipment asset under an active plant and optional area."""
    if db.get(Equipment, payload.equipment_id) is not None:
        raise MasterDataConflictError(
            f"Equipment '{payload.equipment_id}' already exists."
        )

    _validate_plant_reference(db, payload.plant_id, require_active=True)
    _validate_area_reference(
        db,
        payload.area_id,
        plant_id=payload.plant_id,
        require_active=True,
    )
    _validate_unit_reference(
        db,
        payload.rated_capacity_unit,
        require_active=True,
    )
    _require_unique_equipment_code(
        db,
        plant_id=payload.plant_id,
        equipment_code=payload.equipment_code,
    )

    equipment = Equipment(**payload.model_dump())
    db.add(equipment)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Equipment '{payload.equipment_id}' conflicts with an existing record."
        ),
        action_label="Equipment insert",
        refresh_target=equipment,
    )
    return to_utc_response(equipment, EquipmentResponse, db)


def list_equipment(
    db: Session,
    filters: EquipmentFilters,
) -> EquipmentListResponse:
    """Return a paginated list of equipment matching optional filters."""
    clauses = []
    for field_name in (
        "plant_id",
        "area_id",
        "equipment_type",
        "utility_domain",
        "is_active",
    ):
        value = getattr(filters, field_name)
        if value is not None:
            clauses.append(getattr(Equipment, field_name) == value)

    count_statement = select(func.count()).select_from(Equipment).where(*clauses)
    statement = (
        select(Equipment)
        .where(*clauses)
        .order_by(
            Equipment.plant_id.asc(),
            Equipment.equipment_name.asc(),
            Equipment.equipment_id.asc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )

    try:
        total = db.scalar(count_statement) or 0
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Equipment query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, EquipmentResponse, db) for row in rows]
    return EquipmentListResponse(
        items=items,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        has_more=filters.offset + len(items) < total,
    )


def get_equipment(db: Session, equipment_id: str) -> EquipmentResponse:
    """Retrieve a single equipment record by equipment_id."""
    try:
        equipment = db.get(Equipment, equipment_id)
    except SQLAlchemyError as exc:
        logger.error("Equipment lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if equipment is None:
        raise MasterDataNotFoundError(
            f"Equipment '{equipment_id}' was not found."
        )
    return to_utc_response(equipment, EquipmentResponse, db)


def update_equipment(
    db: Session,
    equipment_id: str,
    payload: EquipmentUpdate,
) -> EquipmentResponse:
    """Partially update an equipment record and validate its effective resulting state."""
    try:
        equipment = db.get(Equipment, equipment_id)
    except SQLAlchemyError as exc:
        logger.error("Equipment lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if equipment is None:
        raise MasterDataNotFoundError(
            f"Equipment '{equipment_id}' was not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    next_plant_id = updates.get("plant_id", equipment.plant_id)
    next_area_id = updates.get("area_id", equipment.area_id)
    next_equipment_code = updates.get("equipment_code", equipment.equipment_code)
    next_capacity_value = updates.get(
        "rated_capacity_value", equipment.rated_capacity_value
    )
    next_capacity_unit = updates.get(
        "rated_capacity_unit", equipment.rated_capacity_unit
    )
    next_is_active = updates.get("is_active", equipment.is_active)

    if equipment.is_active and next_is_active is False:
        active_linked_meter = db.scalar(
            select(Meter.meter_id)
            .join(MeterEquipmentLink, Meter.meter_id == MeterEquipmentLink.meter_id)
            .where(
                MeterEquipmentLink.equipment_id == equipment_id,
                Meter.is_active.is_(True),
            )
        )
        if active_linked_meter is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate equipment '{equipment_id}' while active "
                "meters are linked to it."
            )

    if (next_capacity_value is None) != (next_capacity_unit is None):
        raise MasterDataValidationError(
            "rated_capacity_value and rated_capacity_unit must both be "
            "provided or both be null."
        )

    if "plant_id" in updates or next_is_active is True:
        _validate_plant_reference(
            db,
            next_plant_id,
            require_active=bool(next_is_active),
        )

    if (
        next_area_id is not None
        and (
            "area_id" in updates
            or "plant_id" in updates
            or next_is_active is True
        )
    ):
        _validate_area_reference(
            db,
            next_area_id,
            plant_id=next_plant_id,
            require_active=bool(next_is_active),
        )

    if (
        next_capacity_unit is not None
        and (
            "rated_capacity_unit" in updates
            or "rated_capacity_value" in updates
            or next_is_active is True
        )
    ):
        _validate_unit_reference(
            db,
            next_capacity_unit,
            require_active=True,
        )

    if "equipment_code" in updates or "plant_id" in updates:
        _require_unique_equipment_code(
            db,
            plant_id=next_plant_id,
            equipment_code=next_equipment_code,
            exclude_equipment_id=equipment_id,
        )

    for field_name, value in updates.items():
        setattr(equipment, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Equipment '{equipment_id}' conflicts with an existing record."
        ),
        action_label="Equipment update",
        refresh_target=equipment,
    )
    return to_utc_response(equipment, EquipmentResponse, db)
