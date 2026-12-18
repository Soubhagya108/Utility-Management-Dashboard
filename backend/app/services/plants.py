import logging

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.equipment import Equipment
from app.models.meter import Meter
from app.models.plant import Plant
from app.schemas.plant import (
    PlantCreate,
    PlantFilters,
    PlantListResponse,
    PlantResponse,
    PlantUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.plants")


def create_plant(db: Session, payload: PlantCreate) -> PlantResponse:
    """Create a manufacturing plant master record."""
    if db.get(Plant, payload.plant_id) is not None:
        raise MasterDataConflictError(
            f"Plant '{payload.plant_id}' already exists."
        )
    if payload.plant_code is not None:
        duplicate_code = db.scalar(
            select(Plant.plant_id).where(Plant.plant_code == payload.plant_code)
        )
        if duplicate_code is not None:
            raise MasterDataConflictError(
                f"Plant code '{payload.plant_code}' is already assigned."
            )

    plant = Plant(**payload.model_dump())
    db.add(plant)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Plant '{payload.plant_id}' conflicts with an existing record.",
        action_label="Plant insert",
        refresh_target=plant,
    )
    return to_utc_response(plant, PlantResponse, db)


def list_plants(db: Session, filters: PlantFilters) -> PlantListResponse:
    """Return a paginated list of plants matching optional filters."""
    clauses = []
    if filters.is_active is not None:
        clauses.append(Plant.is_active == filters.is_active)

    count_statement = select(func.count()).select_from(Plant).where(*clauses)
    statement = (
        select(Plant)
        .where(*clauses)
        .order_by(Plant.plant_id.asc())
        .limit(filters.limit)
        .offset(filters.offset)
    )

    try:
        total = db.scalar(count_statement) or 0
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Plant query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, PlantResponse, db) for row in rows]
    return PlantListResponse(
        items=items,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        has_more=filters.offset + len(items) < total,
    )


def get_plant(db: Session, plant_id: str) -> PlantResponse:
    """Retrieve a single plant by plant_id."""
    try:
        plant = db.get(Plant, plant_id)
    except SQLAlchemyError as exc:
        logger.error("Plant lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if plant is None:
        raise MasterDataNotFoundError(f"Plant '{plant_id}' was not found.")
    return to_utc_response(plant, PlantResponse, db)


def update_plant(
    db: Session,
    plant_id: str,
    payload: PlantUpdate,
) -> PlantResponse:
    """Update mutable attributes or active status for an existing plant."""
    try:
        plant = db.get(Plant, plant_id)
    except SQLAlchemyError as exc:
        logger.error("Plant lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if plant is None:
        raise MasterDataNotFoundError(f"Plant '{plant_id}' was not found.")

    updates = payload.model_dump(exclude_unset=True)
    if plant.is_active and updates.get("is_active") is False:
        active_area = db.scalar(
            select(Area.area_id).where(
                Area.plant_id == plant_id,
                Area.is_active.is_(True),
            )
        )
        if active_area is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate plant '{plant_id}' while active areas exist under it."
            )
        active_equipment = db.scalar(
            select(Equipment.equipment_id).where(
                Equipment.plant_id == plant_id,
                Equipment.is_active.is_(True),
            )
        )
        if active_equipment is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate plant '{plant_id}' while active equipment references it."
            )
        active_meter = db.scalar(
            select(Meter.meter_id).where(
                Meter.plant_id == plant_id,
                Meter.is_active.is_(True),
            )
        )
        if active_meter is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate plant '{plant_id}' while active meters exist under it."
            )

    if "plant_code" in updates and updates["plant_code"] is not None:
        duplicate_code = db.scalar(
            select(Plant.plant_id).where(
                Plant.plant_code == updates["plant_code"],
                Plant.plant_id != plant_id,
            )
        )
        if duplicate_code is not None:
            raise MasterDataConflictError(
                f"Plant code '{updates['plant_code']}' is already assigned."
            )

    for field_name, value in updates.items():
        setattr(plant, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Plant '{plant_id}' conflicts with an existing record.",
        action_label="Plant update",
        refresh_target=plant,
    )
    return to_utc_response(plant, PlantResponse, db)
