import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.equipment import Equipment
from app.models.meter import Meter
from app.models.plant import Plant
from app.schemas.area import (
    AreaCreate,
    AreaFilters,
    AreaListResponse,
    AreaResponse,
    AreaUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.areas")


def _require_plant(db: Session, plant_id: str) -> Plant:
    plant = db.get(Plant, plant_id)
    if plant is None:
        raise MasterDataNotFoundError(f"Plant '{plant_id}' was not found.")
    return plant


def _require_unique_area_name(
    db: Session,
    *,
    plant_id: str,
    parent_area_id: str | None,
    area_name: str,
    exclude_area_id: str | None = None,
) -> None:
    statement = select(Area.area_id).where(
        Area.plant_id == plant_id,
        Area.area_name == area_name,
    )
    if parent_area_id is None:
        statement = statement.where(Area.parent_area_id.is_(None))
    else:
        statement = statement.where(Area.parent_area_id == parent_area_id)

    if exclude_area_id is not None:
        statement = statement.where(Area.area_id != exclude_area_id)

    if db.scalar(statement) is not None:
        scope_label = (
            f"root level of plant '{plant_id}'"
            if parent_area_id is None
            else f"parent area '{parent_area_id}'"
        )
        raise MasterDataConflictError(
            f"Area name '{area_name}' already exists under {scope_label}."
        )


def _validate_parent_area(
    db: Session,
    *,
    area_id: str,
    plant_id: str,
    parent_area_id: str | None,
    require_active_parent: bool,
) -> None:
    if parent_area_id is None:
        return
    if parent_area_id == area_id:
        raise MasterDataValidationError(
            "An area cannot reference itself as parent_area_id."
        )

    parent = db.get(Area, parent_area_id)
    if parent is None:
        raise MasterDataValidationError(
            f"Referenced parent_area_id '{parent_area_id}' does not exist."
        )
    if parent.plant_id != plant_id:
        raise MasterDataValidationError(
            f"parent_area_id '{parent_area_id}' belongs to a different plant."
        )
    if require_active_parent and not parent.is_active:
        raise MasterDataValidationError(
            f"Referenced parent_area_id '{parent_area_id}' is inactive."
        )

    # Walk ancestors upward to prevent multi-hop circular hierarchies.
    visited = {area_id}
    cursor_id: str | None = parent.area_id
    while cursor_id is not None:
        if cursor_id in visited:
            raise MasterDataValidationError(
                "Circular area hierarchy is not allowed."
            )
        visited.add(cursor_id)
        cursor_id = db.scalar(
            select(Area.parent_area_id).where(Area.area_id == cursor_id)
        )


def create_area(
    db: Session,
    *,
    plant_id: str,
    payload: AreaCreate,
) -> AreaResponse:
    """Register an area/department under an active plant."""
    plant = _require_plant(db, plant_id)
    if not plant.is_active:
        raise MasterDataValidationError(
            f"Cannot register an area under inactive plant '{plant_id}'."
        )

    if db.get(Area, payload.area_id) is not None:
        raise MasterDataConflictError(
            f"Area '{payload.area_id}' already exists."
        )

    _require_unique_area_name(
        db,
        plant_id=plant_id,
        parent_area_id=payload.parent_area_id,
        area_name=payload.area_name,
    )

    _validate_parent_area(
        db,
        area_id=payload.area_id,
        plant_id=plant_id,
        parent_area_id=payload.parent_area_id,
        require_active_parent=True,
    )

    area = Area(plant_id=plant_id, **payload.model_dump())
    db.add(area)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Area '{payload.area_id}' conflicts with an existing record.",
        action_label="Area insert",
        refresh_target=area,
    )
    return to_utc_response(area, AreaResponse, db)


def list_plant_areas(
    db: Session,
    *,
    plant_id: str,
    filters: AreaFilters,
) -> AreaListResponse:
    """List areas belonging to a specific plant with optional filters."""
    try:
        _require_plant(db, plant_id)
        statement = select(Area).where(Area.plant_id == plant_id)
        if filters.parent_area_id is not None:
            statement = statement.where(
                Area.parent_area_id == filters.parent_area_id
            )
        if filters.area_type is not None:
            statement = statement.where(Area.area_type == filters.area_type)
        if filters.is_active is not None:
            statement = statement.where(Area.is_active == filters.is_active)
        statement = statement.order_by(Area.area_name.asc(), Area.area_id.asc())
        rows = list(db.scalars(statement).all())
    except MasterDataNotFoundError:
        raise
    except SQLAlchemyError as exc:
        logger.error("Area query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, AreaResponse, db) for row in rows]
    return AreaListResponse(items=items, total=len(items))


def get_area(db: Session, area_id: str) -> AreaResponse:
    """Retrieve a single area by area_id."""
    try:
        area = db.get(Area, area_id)
    except SQLAlchemyError as exc:
        logger.error("Area lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if area is None:
        raise MasterDataNotFoundError(f"Area '{area_id}' was not found.")
    return to_utc_response(area, AreaResponse, db)


def update_area(
    db: Session,
    area_id: str,
    payload: AreaUpdate,
) -> AreaResponse:
    """Update mutable attributes, parent link, or active state for an area."""
    try:
        area = db.get(Area, area_id)
    except SQLAlchemyError as exc:
        logger.error("Area lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if area is None:
        raise MasterDataNotFoundError(f"Area '{area_id}' was not found.")

    updates = payload.model_dump(exclude_unset=True)
    next_is_active = updates.get("is_active", area.is_active)
    next_parent_area_id = updates.get("parent_area_id", area.parent_area_id)
    next_area_name = updates.get("area_name", area.area_name)

    if area.is_active and next_is_active is False:
        active_child = db.scalar(
            select(Area.area_id).where(
                Area.parent_area_id == area_id,
                Area.is_active.is_(True),
            )
        )
        if active_child is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate area '{area_id}' while active child areas exist."
            )
        active_equipment = db.scalar(
            select(Equipment.equipment_id).where(
                Equipment.area_id == area_id,
                Equipment.is_active.is_(True),
            )
        )
        if active_equipment is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate area '{area_id}' while active equipment references it."
            )
        active_meter = db.scalar(
            select(Meter.meter_id).where(
                Meter.area_id == area_id,
                Meter.is_active.is_(True),
            )
        )
        if active_meter is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate area '{area_id}' while active meters reference it."
            )

    if next_is_active is True:
        plant = _require_plant(db, area.plant_id)
        if not plant.is_active:
            raise MasterDataValidationError(
                f"Area '{area_id}' cannot remain active or be modified as active "
                f"under inactive plant '{area.plant_id}'."
            )

    if "parent_area_id" in updates or next_is_active is True:
        _validate_parent_area(
            db,
            area_id=area_id,
            plant_id=area.plant_id,
            parent_area_id=next_parent_area_id,
            require_active_parent=bool(next_is_active),
        )

    if "area_name" in updates or "parent_area_id" in updates:
        _require_unique_area_name(
            db,
            plant_id=area.plant_id,
            parent_area_id=next_parent_area_id,
            area_name=next_area_name,
            exclude_area_id=area_id,
        )

    for field_name, value in updates.items():
        setattr(area, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Area '{area_id}' conflicts with an existing record.",
        action_label="Area update",
        refresh_target=area,
    )
    return to_utc_response(area, AreaResponse, db)
