from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import logging

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.equipment import Equipment
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import (
    Meter,
    MeterEquipmentLink,
    MeterParameter,
    MeterParameterMapping,
)
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import (
    MeterCreate,
    MeterDetailResponse,
    MeterEquipmentLinkResponse,
    MeterEquipmentLinksUpdate,
    MeterFilters,
    MeterListResponse,
    MeterParameterCreate,
    MeterParameterDetailResponse,
    MeterParameterListResponse,
    MeterParameterMappingCreate,
    MeterParameterMappingListResponse,
    MeterParameterMappingResponse,
    MeterParameterMappingUpdate,
    MeterParameterResponse,
    MeterParameterUpdate,
    MeterResponse,
    MeterUpdate,
    validate_cumulative_parameter_settings,
    validate_mapping_completeness,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataServiceError,
    MasterDataValidationError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.meters")

_DISALLOWED_PLANT_TOTAL_ROLES = frozenset(
    {"sub_feeder", "equipment_meter", "dg_incomer", "solar_incomer"}
)
_COMPATIBLE_READING_MODES: dict[str, frozenset[str]] = {
    "instantaneous": frozenset({"instantaneous"}),
    "cumulative_register": frozenset({"cumulative_register", "interval_delta"}),
    "interval_delta": frozenset({"interval_delta", "cumulative_register"}),
    "state_flag": frozenset({"state_flag"}),
}


@contextmanager
def _db_read_guard(action_label: str) -> Iterator[None]:
    """Convert unexpected database lookup errors into MasterDataDatabaseError."""
    try:
        yield
    except MasterDataServiceError:
        raise
    except SQLAlchemyError as exc:
        logger.error("%s failed (%s).", action_label, type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def _normalize_optional_utc(
    value: datetime | None,
    is_sqlite: bool,
) -> datetime | None:
    if value is not None and is_sqlite and value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _serialize_mapping(
    mapping: MeterParameterMapping,
    db: Session,
) -> MeterParameterMappingResponse:
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        return MeterParameterMappingResponse.model_validate(mapping)
    values = {
        field_name: getattr(mapping, field_name)
        for field_name in MeterParameterMappingResponse.model_fields
    }
    for field_name in ("effective_from", "effective_to", "created_at", "updated_at"):
        values[field_name] = _normalize_optional_utc(values[field_name], True)
    return MeterParameterMappingResponse.model_validate(values)


def _serialize_parameter_detail(
    param: MeterParameter,
    db: Session,
) -> MeterParameterDetailResponse:
    base = to_utc_response(param, MeterParameterResponse, db)
    mappings = [
        _serialize_mapping(mapping, db)
        for mapping in sorted(param.mappings, key=lambda item: (item.priority, item.id))
    ]
    return MeterParameterDetailResponse(**base.model_dump(), mappings=mappings)


def _serialize_meter_detail(meter: Meter, db: Session) -> MeterDetailResponse:
    base = to_utc_response(meter, MeterResponse, db)
    links = [
        to_utc_response(link, MeterEquipmentLinkResponse, db, ("created_at",))
        for link in sorted(meter.equipment_links, key=lambda item: item.equipment_id)
    ]
    params = [
        _serialize_parameter_detail(param, db)
        for param in sorted(meter.parameters, key=lambda item: item.parameter_code)
    ]
    return MeterDetailResponse(
        **base.model_dump(),
        equipment_links=links,
        parameters=params,
    )


def _validate_plant(db: Session, plant_id: str, *, require_active: bool) -> Plant:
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


def _validate_area(
    db: Session,
    area_id: str | None,
    *,
    plant_id: str,
    scope_type: str,
    require_active: bool,
) -> None:
    if scope_type == "plant" and area_id is not None:
        raise MasterDataValidationError(
            "plant-scoped meters cannot specify area_id."
        )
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


def _validate_parent_meter(
    db: Session,
    *,
    meter_id: str,
    plant_id: str,
    parent_meter_id: str | None,
    require_active: bool,
) -> None:
    if parent_meter_id is None:
        return
    if parent_meter_id == meter_id:
        raise MasterDataValidationError(
            "A meter cannot reference itself as parent_meter_id."
        )
    parent = db.get(Meter, parent_meter_id)
    if parent is None:
        raise MasterDataValidationError(
            f"Referenced parent_meter_id '{parent_meter_id}' does not exist."
        )
    if parent.plant_id != plant_id:
        raise MasterDataValidationError(
            f"parent_meter_id '{parent_meter_id}' belongs to a different plant."
        )
    if require_active and not parent.is_active:
        raise MasterDataValidationError(
            f"Referenced parent_meter_id '{parent_meter_id}' is inactive."
        )

    visited = {meter_id}
    cursor_id: str | None = parent.meter_id
    while cursor_id is not None:
        if cursor_id in visited:
            raise MasterDataValidationError(
                "Circular meter hierarchy is not allowed."
            )
        visited.add(cursor_id)
        cursor_id = db.scalar(
            select(Meter.parent_meter_id).where(Meter.meter_id == cursor_id)
        )


def _validate_plant_total_rules(
    *,
    include_in_plant_total: bool,
    scope_type: str,
    meter_role: str | None,
) -> None:
    if not include_in_plant_total:
        return
    if scope_type in ("equipment", "multi_equipment"):
        raise MasterDataValidationError(
            "equipment and multi_equipment meters cannot set include_in_plant_total."
        )
    if meter_role is not None and meter_role.lower() in _DISALLOWED_PLANT_TOTAL_ROLES:
        raise MasterDataValidationError(
            f"meter_role '{meter_role}' cannot set include_in_plant_total."
        )


def _validate_hierarchy_plant_total_exclusivity(
    db: Session,
    *,
    meter_id: str,
    parent_meter_id: str | None,
    is_active: bool,
    include_in_plant_total: bool,
) -> None:
    """Prevent active ancestor and descendant meters from both flagging plant totals."""
    if not (is_active and include_in_plant_total):
        return

    visited_ancestors = {meter_id}
    cursor_id = parent_meter_id
    while cursor_id is not None and cursor_id not in visited_ancestors:
        visited_ancestors.add(cursor_id)
        ancestor = db.execute(
            select(
                Meter.meter_id,
                Meter.parent_meter_id,
                Meter.is_active,
                Meter.include_in_plant_total,
            ).where(Meter.meter_id == cursor_id)
        ).first()
        if ancestor is None:
            break
        if ancestor.is_active and ancestor.include_in_plant_total:
            raise MasterDataValidationError(
                f"Cannot set include_in_plant_total on meter '{meter_id}' while "
                f"active ancestor meter '{ancestor.meter_id}' is included in plant totals."
            )
        cursor_id = ancestor.parent_meter_id

    visited_descendants = {meter_id}
    frontier = [meter_id]
    while frontier:
        children = db.execute(
            select(Meter.meter_id, Meter.include_in_plant_total).where(
                Meter.parent_meter_id.in_(frontier),
                Meter.is_active.is_(True),
            )
        ).all()
        next_frontier: list[str] = []
        for child in children:
            if child.include_in_plant_total:
                raise MasterDataValidationError(
                    f"Cannot set include_in_plant_total on meter '{meter_id}' while "
                    f"active descendant meter '{child.meter_id}' is included in plant totals."
                )
            if child.meter_id not in visited_descendants:
                visited_descendants.add(child.meter_id)
                next_frontier.append(child.meter_id)
        frontier = next_frontier


def _validate_linked_equipment_active(db: Session, *, meter_id: str) -> None:
    """Reject keeping or activating a meter when any linked equipment is inactive."""
    linked_rows = db.execute(
        select(
            MeterEquipmentLink.equipment_id,
            Equipment.is_active,
        )
        .outerjoin(
            Equipment,
            Equipment.equipment_id == MeterEquipmentLink.equipment_id,
        )
        .where(MeterEquipmentLink.meter_id == meter_id)
    ).all()
    for eq_id, eq_is_active in linked_rows:
        if eq_is_active is not True:
            raise MasterDataValidationError(
                f"Cannot activate or keep meter '{meter_id}' active while linked "
                f"equipment '{eq_id}' is inactive."
            )


def _require_unique_meter_code(
    db: Session,
    *,
    plant_id: str,
    meter_code: str | None,
    exclude_meter_id: str | None = None,
) -> None:
    if meter_code is None:
        return
    statement = select(Meter.meter_id).where(
        Meter.plant_id == plant_id,
        Meter.meter_code == meter_code,
    )
    if exclude_meter_id is not None:
        statement = statement.where(Meter.meter_id != exclude_meter_id)
    if db.scalar(statement) is not None:
        raise MasterDataConflictError(
            f"Meter code '{meter_code}' is already assigned in plant '{plant_id}'."
        )


def _load_meter_detail(db: Session, meter_id: str) -> Meter | None:
    statement = (
        select(Meter)
        .options(
            selectinload(Meter.equipment_links),
            selectinload(Meter.parameters).selectinload(MeterParameter.mappings),
        )
        .where(Meter.meter_id == meter_id)
    )
    return db.scalar(statement)


def create_meter(db: Session, payload: MeterCreate) -> MeterDetailResponse:
    """Register a utility meter under an active plant and optional area/parent."""
    with _db_read_guard("Meter pre-check"):
        if db.get(Meter, payload.meter_id) is not None:
            raise MasterDataConflictError(
                f"Meter '{payload.meter_id}' already exists."
            )

        _validate_plant(db, payload.plant_id, require_active=True)
        _validate_area(
            db,
            payload.area_id,
            plant_id=payload.plant_id,
            scope_type=payload.scope_type,
            require_active=True,
        )
        _validate_parent_meter(
            db,
            meter_id=payload.meter_id,
            plant_id=payload.plant_id,
            parent_meter_id=payload.parent_meter_id,
            require_active=True,
        )
        _validate_plant_total_rules(
            include_in_plant_total=payload.include_in_plant_total,
            scope_type=payload.scope_type,
            meter_role=payload.meter_role,
        )
        _validate_hierarchy_plant_total_exclusivity(
            db,
            meter_id=payload.meter_id,
            parent_meter_id=payload.parent_meter_id,
            is_active=payload.is_active,
            include_in_plant_total=payload.include_in_plant_total,
        )
        _require_unique_meter_code(
            db,
            plant_id=payload.plant_id,
            meter_code=payload.meter_code,
        )

    meter = Meter(**payload.model_dump())
    db.add(meter)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Meter '{payload.meter_id}' conflicts with an existing record.",
        action_label="Meter insert",
        refresh_target=meter,
    )
    loaded = _load_meter_detail(db, meter.meter_id)
    assert loaded is not None
    return _serialize_meter_detail(loaded, db)


def list_meters(db: Session, filters: MeterFilters) -> MeterListResponse:
    """Return a paginated list of registered meters matching optional filters."""
    clauses = []
    for field_name in ("plant_id", "area_id", "utility_type", "scope_type", "is_active"):
        value = getattr(filters, field_name)
        if value is not None:
            clauses.append(getattr(Meter, field_name) == value)

    base_query = select(Meter)
    if filters.equipment_id is not None:
        base_query = base_query.join(
            MeterEquipmentLink,
            Meter.meter_id == MeterEquipmentLink.meter_id,
        ).where(MeterEquipmentLink.equipment_id == filters.equipment_id)

    filtered_subquery = base_query.where(*clauses).subquery()
    count_statement = select(func.count()).select_from(filtered_subquery)
    statement = (
        base_query.where(*clauses)
        .order_by(Meter.plant_id.asc(), Meter.meter_name.asc(), Meter.meter_id.asc())
        .limit(filters.limit)
        .offset(filters.offset)
    )

    try:
        total = db.scalar(count_statement) or 0
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Meter query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, MeterResponse, db) for row in rows]
    return MeterListResponse(
        items=items,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        has_more=filters.offset + len(items) < total,
    )


def get_meter(db: Session, meter_id: str) -> MeterDetailResponse:
    """Retrieve a single registered meter with its equipment links and parameters."""
    try:
        meter = _load_meter_detail(db, meter_id)
    except SQLAlchemyError as exc:
        logger.error("Meter lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if meter is None:
        raise MasterDataNotFoundError(f"Meter '{meter_id}' was not found.")
    return _serialize_meter_detail(meter, db)


def update_meter(
    db: Session,
    meter_id: str,
    payload: MeterUpdate,
) -> MeterDetailResponse:
    """Partially update a meter and validate its effective resulting state."""
    try:
        meter = db.get(Meter, meter_id)
    except SQLAlchemyError as exc:
        logger.error("Meter lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if meter is None:
        raise MasterDataNotFoundError(f"Meter '{meter_id}' was not found.")

    updates = payload.model_dump(exclude_unset=True)
    next_is_active = updates.get("is_active", meter.is_active)
    next_plant_id = updates.get("plant_id", meter.plant_id)
    next_area_id = updates.get("area_id", meter.area_id)
    next_parent_id = updates.get("parent_meter_id", meter.parent_meter_id)
    next_scope_type = updates.get("scope_type", meter.scope_type)
    next_meter_role = updates.get("meter_role", meter.meter_role)
    next_include_total = updates.get(
        "include_in_plant_total", meter.include_in_plant_total
    )
    next_meter_code = updates.get("meter_code", meter.meter_code)

    with _db_read_guard("Meter update validation"):
        if meter.is_active and next_is_active is False:
            active_child = db.scalar(
                select(Meter.meter_id).where(
                    Meter.parent_meter_id == meter_id,
                    Meter.is_active.is_(True),
                )
            )
            if active_child is not None:
                raise MasterDataConflictError(
                    f"Cannot deactivate meter '{meter_id}' while active child meters exist."
                )
            active_param = db.scalar(
                select(MeterParameter.id).where(
                    MeterParameter.meter_id == meter_id,
                    MeterParameter.is_active.is_(True),
                )
            )
            if active_param is not None:
                raise MasterDataConflictError(
                    f"Cannot deactivate meter '{meter_id}' while active meter "
                    "parameters exist."
                )

        _validate_plant_total_rules(
            include_in_plant_total=next_include_total,
            scope_type=next_scope_type,
            meter_role=next_meter_role,
        )

        if "plant_id" in updates or next_is_active is True:
            _validate_plant(db, next_plant_id, require_active=bool(next_is_active))

        if (
            "area_id" in updates
            or "plant_id" in updates
            or "scope_type" in updates
            or next_is_active is True
        ):
            _validate_area(
                db,
                next_area_id,
                plant_id=next_plant_id,
                scope_type=next_scope_type,
                require_active=bool(next_is_active),
            )

        if (
            "parent_meter_id" in updates
            or "plant_id" in updates
            or next_is_active is True
        ):
            _validate_parent_meter(
                db,
                meter_id=meter_id,
                plant_id=next_plant_id,
                parent_meter_id=next_parent_id,
                require_active=bool(next_is_active),
            )

        if next_is_active is True:
            _validate_linked_equipment_active(db, meter_id=meter_id)
            if next_include_total:
                _validate_hierarchy_plant_total_exclusivity(
                    db,
                    meter_id=meter_id,
                    parent_meter_id=next_parent_id,
                    is_active=True,
                    include_in_plant_total=True,
                )

        if "scope_type" in updates:
            existing_link_count = db.scalar(
                select(func.count())
                .select_from(MeterEquipmentLink)
                .where(MeterEquipmentLink.meter_id == meter_id)
            ) or 0
            if existing_link_count > 0 and next_scope_type not in (
                "equipment",
                "multi_equipment",
            ):
                raise MasterDataValidationError(
                    f"Cannot change scope_type to '{next_scope_type}' while "
                    "equipment links exist."
                )
            if next_scope_type == "equipment" and existing_link_count > 1:
                raise MasterDataValidationError(
                    "scope_type 'equipment' supports at most one linked equipment asset."
                )

        if "plant_id" in updates:
            linked_other_plant = db.scalar(
                select(MeterEquipmentLink.equipment_id)
                .join(
                    Equipment,
                    Equipment.equipment_id == MeterEquipmentLink.equipment_id,
                )
                .where(
                    MeterEquipmentLink.meter_id == meter_id,
                    Equipment.plant_id != next_plant_id,
                )
            )
            if linked_other_plant is not None:
                raise MasterDataValidationError(
                    "Cannot move meter to another plant while equipment links exist "
                    "in the original plant."
                )

        if "meter_code" in updates or "plant_id" in updates:
            _require_unique_meter_code(
                db,
                plant_id=next_plant_id,
                meter_code=next_meter_code,
                exclude_meter_id=meter_id,
            )

    for field_name, value in updates.items():
        setattr(meter, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Meter '{meter_id}' conflicts with an existing record.",
        action_label="Meter update",
        refresh_target=meter,
    )
    loaded = _load_meter_detail(db, meter_id)
    assert loaded is not None
    return _serialize_meter_detail(loaded, db)


def replace_meter_equipment_links(
    db: Session,
    meter_id: str,
    payload: MeterEquipmentLinksUpdate,
) -> MeterDetailResponse:
    """Replace the equipment links associated with a registered meter."""
    with _db_read_guard("Meter equipment links pre-check"):
        meter = db.get(Meter, meter_id)
        if meter is None:
            raise MasterDataNotFoundError(f"Meter '{meter_id}' was not found.")

        if payload.links:
            if not meter.is_active:
                raise MasterDataValidationError(
                    f"Cannot link equipment to inactive meter '{meter_id}'."
                )
            if meter.scope_type not in ("equipment", "multi_equipment"):
                raise MasterDataValidationError(
                    f"Meters with scope_type '{meter.scope_type}' cannot link equipment."
                )
            if meter.scope_type == "equipment" and len(payload.links) > 1:
                raise MasterDataValidationError(
                    "scope_type 'equipment' supports at most one linked equipment asset; "
                    "use 'multi_equipment' for shared meters."
                )

        seen_equipment: set[str] = set()
        for item in payload.links:
            if item.equipment_id in seen_equipment:
                raise MasterDataValidationError(
                    f"Duplicate equipment_id '{item.equipment_id}' in request."
                )
            seen_equipment.add(item.equipment_id)

            equipment = db.get(Equipment, item.equipment_id)
            if equipment is None:
                raise MasterDataValidationError(
                    f"Referenced equipment_id '{item.equipment_id}' does not exist."
                )
            if equipment.plant_id != meter.plant_id:
                raise MasterDataValidationError(
                    f"equipment_id '{item.equipment_id}' belongs to a different plant."
                )
            if not equipment.is_active:
                raise MasterDataValidationError(
                    f"Referenced equipment_id '{item.equipment_id}' is inactive."
                )

    db.execute(
        delete(MeterEquipmentLink).where(MeterEquipmentLink.meter_id == meter_id)
    )
    for item in payload.links:
        db.add(
            MeterEquipmentLink(
                meter_id=meter_id,
                equipment_id=item.equipment_id,
                relationship_role=item.relationship_role,
            )
        )

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=f"Equipment links for meter '{meter_id}' failed integrity checks.",
        action_label="Meter equipment links replace",
    )
    loaded = _load_meter_detail(db, meter_id)
    assert loaded is not None
    return _serialize_meter_detail(loaded, db)


def _require_active_unit(db: Session, unit_code: str, label: str) -> EngineeringUnit:
    unit = db.get(EngineeringUnit, unit_code)
    if unit is None:
        raise MasterDataValidationError(
            f"Referenced {label} '{unit_code}' does not exist."
        )
    if not unit.is_active:
        raise MasterDataValidationError(
            f"Referenced {label} '{unit_code}' is inactive."
        )
    return unit


def _require_active_parameter_def(
    db: Session,
    parameter_code: str,
) -> MeasurementParameter:
    param_def = db.get(MeasurementParameter, parameter_code)
    if param_def is None:
        raise MasterDataValidationError(
            f"Referenced parameter_code '{parameter_code}' does not exist."
        )
    if not param_def.is_active:
        raise MasterDataValidationError(
            f"Referenced parameter_code '{parameter_code}' is inactive."
        )
    return param_def


def _validate_compatible_units(
    source_unit: EngineeringUnit | None,
    target_unit: EngineeringUnit,
) -> None:
    if source_unit is None:
        return
    if source_unit.quantity_type != target_unit.quantity_type:
        raise MasterDataValidationError(
            f"Incompatible unit conversion from '{source_unit.unit_code}' "
            f"({source_unit.quantity_type}) to '{target_unit.unit_code}' "
            f"({target_unit.quantity_type})."
        )


def _validate_meter_parameter_thresholds(
    *,
    freshness_stale_seconds: int | None,
    offline_timeout_seconds: int | None,
) -> None:
    if (
        offline_timeout_seconds is not None
        and freshness_stale_seconds is not None
        and offline_timeout_seconds < freshness_stale_seconds
    ):
        raise MasterDataValidationError(
            "offline_timeout_seconds must be greater than or equal to "
            "freshness_stale_seconds."
        )


def _validate_meter_parameter_contract(
    *,
    parameter_def: MeasurementParameter,
    reading_mode: str,
    register_max_value: Decimal | None,
    rollover_threshold_ratio: Decimal | None,
    reset_policy: str,
    boundary_tolerance_seconds: int | None,
    freshness_stale_seconds: int | None,
    offline_timeout_seconds: int | None,
) -> None:
    _validate_meter_parameter_thresholds(
        freshness_stale_seconds=freshness_stale_seconds,
        offline_timeout_seconds=offline_timeout_seconds,
    )
    allowed_modes = _COMPATIBLE_READING_MODES.get(
        parameter_def.value_semantics, frozenset()
    )
    if reading_mode not in allowed_modes:
        raise MasterDataValidationError(
            f"reading_mode '{reading_mode}' is incompatible with parameter "
            f"'{parameter_def.parameter_code}' value_semantics "
            f"'{parameter_def.value_semantics}'."
        )
    try:
        validate_cumulative_parameter_settings(
            reading_mode=reading_mode,  # type: ignore[arg-type]
            register_max_value=register_max_value,
            rollover_threshold_ratio=rollover_threshold_ratio,
            reset_policy=reset_policy,  # type: ignore[arg-type]
            boundary_tolerance_seconds=boundary_tolerance_seconds,
        )
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc


def _validate_mapping_completeness_service(
    *,
    mapping_status: str,
    source_measurement: str | None,
    source_field: str | None,
    source_data_type: str,
    source_unit_code: str | None,
) -> None:
    try:
        validate_mapping_completeness(
            mapping_status=mapping_status,  # type: ignore[arg-type]
            source_measurement=source_measurement,
            source_field=source_field,
            source_data_type=source_data_type,  # type: ignore[arg-type]
            source_unit_code=source_unit_code,
        )
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc


def create_meter_parameter(
    db: Session,
    *,
    meter_id: str,
    payload: MeterParameterCreate,
) -> MeterParameterDetailResponse:
    """Bind a standardized parameter contract to an active meter."""
    with _db_read_guard("Meter parameter pre-check"):
        meter = db.get(Meter, meter_id)
        if meter is None:
            raise MasterDataNotFoundError(f"Meter '{meter_id}' was not found.")
        if not meter.is_active:
            raise MasterDataValidationError(
                f"Cannot configure parameters on inactive meter '{meter_id}'."
            )

        existing = db.scalar(
            select(MeterParameter.id).where(
                MeterParameter.meter_id == meter_id,
                MeterParameter.parameter_code == payload.parameter_code,
            )
        )
        if existing is not None:
            raise MasterDataConflictError(
                f"Parameter '{payload.parameter_code}' is already configured on meter '{meter_id}'."
            )

        param_def = _require_active_parameter_def(db, payload.parameter_code)
        _require_active_unit(db, payload.target_unit_code, "target_unit_code")
        _validate_meter_parameter_contract(
            parameter_def=param_def,
            reading_mode=payload.reading_mode,
            register_max_value=payload.register_max_value,
            rollover_threshold_ratio=payload.rollover_threshold_ratio,
            reset_policy=payload.reset_policy,
            boundary_tolerance_seconds=payload.boundary_tolerance_seconds,
            freshness_stale_seconds=payload.freshness_stale_seconds,
            offline_timeout_seconds=payload.offline_timeout_seconds,
        )

    meter_param = MeterParameter(meter_id=meter_id, **payload.model_dump())
    db.add(meter_param)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Parameter '{payload.parameter_code}' on meter '{meter_id}' conflicts "
            "with an existing record."
        ),
        action_label="Meter parameter insert",
        refresh_target=meter_param,
    )
    loaded = db.scalar(
        select(MeterParameter)
        .options(selectinload(MeterParameter.mappings))
        .where(MeterParameter.id == meter_param.id)
    )
    assert loaded is not None
    return _serialize_parameter_detail(loaded, db)


def list_meter_parameters(
    db: Session,
    *,
    meter_id: str,
    is_active: bool | None = None,
) -> MeterParameterListResponse:
    """List parameter contracts configured on a registered meter."""
    with _db_read_guard("Meter parameter query"):
        if db.get(Meter, meter_id) is None:
            raise MasterDataNotFoundError(f"Meter '{meter_id}' was not found.")

        statement = (
            select(MeterParameter)
            .options(selectinload(MeterParameter.mappings))
            .where(MeterParameter.meter_id == meter_id)
        )
        if is_active is not None:
            statement = statement.where(MeterParameter.is_active == is_active)
        statement = statement.order_by(MeterParameter.parameter_code.asc())

        rows = list(db.scalars(statement).all())
    items = [_serialize_parameter_detail(row, db) for row in rows]
    return MeterParameterListResponse(items=items, total=len(items))


def update_meter_parameter(
    db: Session,
    *,
    meter_id: str,
    meter_parameter_id: int,
    payload: MeterParameterUpdate,
) -> MeterParameterDetailResponse:
    """Update a meter parameter contract and validate effective resulting state."""
    with _db_read_guard("Meter parameter update validation"):
        meter_param = db.scalar(
            select(MeterParameter)
            .options(selectinload(MeterParameter.mappings))
            .where(
                MeterParameter.id == meter_parameter_id,
                MeterParameter.meter_id == meter_id,
            )
        )
        if meter_param is None:
            raise MasterDataNotFoundError(
                f"Meter parameter '{meter_parameter_id}' was not found on meter '{meter_id}'."
            )

        updates = payload.model_dump(exclude_unset=True)
        next_is_active = updates.get("is_active", meter_param.is_active)
        next_target_unit_code = updates.get(
            "target_unit_code", meter_param.target_unit_code
        )
        next_reading_mode = updates.get("reading_mode", meter_param.reading_mode)
        next_register_max = updates.get(
            "register_max_value", meter_param.register_max_value
        )
        next_rollover_ratio = updates.get(
            "rollover_threshold_ratio", meter_param.rollover_threshold_ratio
        )
        next_reset_policy = updates.get("reset_policy", meter_param.reset_policy)
        next_boundary_tolerance = updates.get(
            "boundary_tolerance_seconds", meter_param.boundary_tolerance_seconds
        )
        next_stale = updates.get(
            "freshness_stale_seconds", meter_param.freshness_stale_seconds
        )
        next_offline = updates.get(
            "offline_timeout_seconds", meter_param.offline_timeout_seconds
        )

        if meter_param.is_active and next_is_active is False:
            active_mapping = db.scalar(
                select(MeterParameterMapping.id).where(
                    MeterParameterMapping.meter_parameter_id == meter_parameter_id,
                    MeterParameterMapping.is_active.is_(True),
                )
            )
            if active_mapping is not None:
                raise MasterDataConflictError(
                    f"Cannot deactivate meter parameter '{meter_parameter_id}' while "
                    "active source mappings exist."
                )

        if next_is_active is True:
            meter = db.get(Meter, meter_id)
            if meter is None or not meter.is_active:
                raise MasterDataValidationError(
                    f"Meter '{meter_id}' must be active for parameter to remain active."
                )
            param_def = _require_active_parameter_def(db, meter_param.parameter_code)
        else:
            param_def = db.get(MeasurementParameter, meter_param.parameter_code)
            assert param_def is not None

        _validate_meter_parameter_contract(
            parameter_def=param_def,
            reading_mode=next_reading_mode,
            register_max_value=next_register_max,
            rollover_threshold_ratio=next_rollover_ratio,
            reset_policy=next_reset_policy,
            boundary_tolerance_seconds=next_boundary_tolerance,
            freshness_stale_seconds=next_stale,
            offline_timeout_seconds=next_offline,
        )

        if "target_unit_code" in updates or next_is_active is True:
            next_target_unit = _require_active_unit(
                db, next_target_unit_code, "target_unit_code"
            )
            for mapping in meter_param.mappings:
                if mapping.is_active and mapping.source_unit_code is not None:
                    src_unit = db.get(EngineeringUnit, mapping.source_unit_code)
                    _validate_compatible_units(src_unit, next_target_unit)

    for field_name, value in updates.items():
        setattr(meter_param, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Meter parameter '{meter_parameter_id}' conflicts with an existing record."
        ),
        action_label="Meter parameter update",
        refresh_target=meter_param,
    )
    loaded = db.scalar(
        select(MeterParameter)
        .options(selectinload(MeterParameter.mappings))
        .where(MeterParameter.id == meter_parameter_id)
    )
    assert loaded is not None
    return _serialize_parameter_detail(loaded, db)


def _intervals_overlap(
    start_a: datetime | None,
    end_a: datetime | None,
    start_b: datetime | None,
    end_b: datetime | None,
) -> bool:
    min_dt = datetime.min.replace(tzinfo=timezone.utc)
    max_dt = datetime.max.replace(tzinfo=timezone.utc)
    a0 = start_a or min_dt
    a1 = end_a or max_dt
    b0 = start_b or min_dt
    b1 = end_b or max_dt
    return max(a0, b0) < min(a1, b1)


def _ensure_no_mapping_overlap(
    db: Session,
    *,
    meter_parameter_id: int,
    priority: int,
    effective_from: datetime | None,
    effective_to: datetime | None,
    exclude_mapping_id: int | None = None,
) -> None:
    """Validate that an active mapping window does not overlap another at the same priority.

    Note on concurrency: active open-ended mappings (`effective_to IS NULL`) are also
    protected atomically by partial unique index `uq_mpm_active_open_end`. Bounded
    window overlaps currently rely on this application-level check without row locking;
    future hardening should add row locking or a PostgreSQL range exclusion constraint.
    """
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    statement = select(MeterParameterMapping).where(
        MeterParameterMapping.meter_parameter_id == meter_parameter_id,
        MeterParameterMapping.priority == priority,
        MeterParameterMapping.is_active.is_(True),
    )
    if exclude_mapping_id is not None:
        statement = statement.where(
            MeterParameterMapping.id != exclude_mapping_id
        )

    for candidate in db.scalars(statement).all():
        cand_from = _normalize_optional_utc(candidate.effective_from, is_sqlite)
        cand_to = _normalize_optional_utc(candidate.effective_to, is_sqlite)
        if _intervals_overlap(effective_from, effective_to, cand_from, cand_to):
            raise MasterDataConflictError(
                f"Active mapping overlaps an existing mapping at priority {priority}."
            )


def create_meter_parameter_mapping(
    db: Session,
    *,
    meter_id: str,
    meter_parameter_id: int,
    payload: MeterParameterMappingCreate,
) -> MeterParameterMappingResponse:
    """Attach a schema-flexible source mapping to a meter parameter."""
    with _db_read_guard("Meter parameter mapping pre-check"):
        meter_param = db.scalar(
            select(MeterParameter).where(
                MeterParameter.id == meter_parameter_id,
                MeterParameter.meter_id == meter_id,
            )
        )
        if meter_param is None:
            raise MasterDataNotFoundError(
                f"Meter parameter '{meter_parameter_id}' was not found on meter '{meter_id}'."
            )
        if not meter_param.is_active:
            raise MasterDataValidationError(
                f"Cannot add mappings to inactive meter parameter '{meter_parameter_id}'."
            )

        _validate_mapping_completeness_service(
            mapping_status=payload.mapping_status,
            source_measurement=payload.source_measurement,
            source_field=payload.source_field,
            source_data_type=payload.source_data_type,
            source_unit_code=payload.source_unit_code,
        )

        source = db.get(TelemetrySource, payload.source_id)
        if source is None:
            raise MasterDataValidationError(
                f"Referenced source_id '{payload.source_id}' does not exist."
            )
        if not source.is_active:
            raise MasterDataValidationError(
                f"Referenced source_id '{payload.source_id}' is inactive."
            )

        if payload.source_unit_code is not None:
            source_unit = _require_active_unit(
                db, payload.source_unit_code, "source_unit_code"
            )
            target_unit = db.get(EngineeringUnit, meter_param.target_unit_code)
            assert target_unit is not None
            _validate_compatible_units(source_unit, target_unit)

        if payload.is_active:
            _ensure_no_mapping_overlap(
                db,
                meter_parameter_id=meter_parameter_id,
                priority=payload.priority,
                effective_from=payload.effective_from,
                effective_to=payload.effective_to,
            )

    values = payload.model_dump()
    if payload.effective_from is not None:
        values["effective_from"] = payload.effective_from.astimezone(timezone.utc)
    if payload.effective_to is not None:
        values["effective_to"] = payload.effective_to.astimezone(timezone.utc)

    mapping = MeterParameterMapping(
        meter_parameter_id=meter_parameter_id,
        **values,
    )
    db.add(mapping)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Mapping for meter parameter '{meter_parameter_id}' conflicts with "
            "an existing active mapping."
        ),
        action_label="Meter parameter mapping insert",
        refresh_target=mapping,
    )
    return _serialize_mapping(mapping, db)


def list_meter_parameter_mappings(
    db: Session,
    *,
    meter_id: str,
    meter_parameter_id: int,
    is_active: bool | None = None,
) -> MeterParameterMappingListResponse:
    """List source mappings configured for a meter parameter."""
    with _db_read_guard("Meter parameter mapping query"):
        meter_param = db.scalar(
            select(MeterParameter).where(
                MeterParameter.id == meter_parameter_id,
                MeterParameter.meter_id == meter_id,
            )
        )
        if meter_param is None:
            raise MasterDataNotFoundError(
                f"Meter parameter '{meter_parameter_id}' was not found on meter '{meter_id}'."
            )

        statement = select(MeterParameterMapping).where(
            MeterParameterMapping.meter_parameter_id == meter_parameter_id
        )
        if is_active is not None:
            statement = statement.where(MeterParameterMapping.is_active == is_active)
        statement = statement.order_by(
            MeterParameterMapping.priority.asc(),
            MeterParameterMapping.id.asc(),
        )

        rows = list(db.scalars(statement).all())
    items = [_serialize_mapping(row, db) for row in rows]
    return MeterParameterMappingListResponse(items=items, total=len(items))


def update_meter_parameter_mapping(
    db: Session,
    *,
    meter_id: str,
    meter_parameter_id: int,
    mapping_id: int,
    payload: MeterParameterMappingUpdate,
) -> MeterParameterMappingResponse:
    """Partially update a meter parameter mapping and validate overlaps & units."""
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    with _db_read_guard("Meter parameter mapping update validation"):
        meter_param = db.scalar(
            select(MeterParameter).where(
                MeterParameter.id == meter_parameter_id,
                MeterParameter.meter_id == meter_id,
            )
        )
        if meter_param is None:
            raise MasterDataNotFoundError(
                f"Meter parameter '{meter_parameter_id}' was not found on meter '{meter_id}'."
            )

        mapping = db.scalar(
            select(MeterParameterMapping).where(
                MeterParameterMapping.id == mapping_id,
                MeterParameterMapping.meter_parameter_id == meter_parameter_id,
            )
        )
        if mapping is None:
            raise MasterDataNotFoundError(
                f"Mapping '{mapping_id}' was not found on meter parameter '{meter_parameter_id}'."
            )

        updates = payload.model_dump(exclude_unset=True)
        next_is_active = updates.get("is_active", mapping.is_active)
        next_source_id = updates.get("source_id", mapping.source_id)
        next_priority = updates.get("priority", mapping.priority)
        next_unit_code = updates.get("source_unit_code", mapping.source_unit_code)
        next_mapping_status = updates.get("mapping_status", mapping.mapping_status)
        next_source_measurement = updates.get(
            "source_measurement", mapping.source_measurement
        )
        next_source_field = updates.get("source_field", mapping.source_field)
        next_source_data_type = updates.get(
            "source_data_type", mapping.source_data_type
        )
        next_from = _normalize_optional_utc(
            updates.get("effective_from", mapping.effective_from), is_sqlite
        )
        next_to = _normalize_optional_utc(
            updates.get("effective_to", mapping.effective_to), is_sqlite
        )

        if next_from is not None and next_to is not None and next_from >= next_to:
            raise MasterDataValidationError("effective_from must precede effective_to.")

        _validate_mapping_completeness_service(
            mapping_status=next_mapping_status,
            source_measurement=next_source_measurement,
            source_field=next_source_field,
            source_data_type=next_source_data_type,
            source_unit_code=next_unit_code,
        )

        if next_is_active is True and not meter_param.is_active:
            raise MasterDataValidationError(
                f"Meter parameter '{meter_parameter_id}' must be active for mapping "
                "to remain active."
            )

        if "source_id" in updates or next_is_active is True:
            source = db.get(TelemetrySource, next_source_id)
            if source is None:
                raise MasterDataValidationError(
                    f"Referenced source_id '{next_source_id}' does not exist."
                )
            if next_is_active is True and not source.is_active:
                raise MasterDataValidationError(
                    f"Referenced source_id '{next_source_id}' is inactive."
                )

        if next_unit_code is not None and (
            "source_unit_code" in updates or next_is_active is True
        ):
            src_unit = _require_active_unit(db, next_unit_code, "source_unit_code")
            target_unit = db.get(EngineeringUnit, meter_param.target_unit_code)
            assert target_unit is not None
            _validate_compatible_units(src_unit, target_unit)

        if next_is_active is True:
            _ensure_no_mapping_overlap(
                db,
                meter_parameter_id=meter_parameter_id,
                priority=next_priority,
                effective_from=next_from,
                effective_to=next_to,
                exclude_mapping_id=mapping_id,
            )

    if "effective_from" in updates and updates["effective_from"] is not None:
        updates["effective_from"] = updates["effective_from"].astimezone(timezone.utc)
    if "effective_to" in updates and updates["effective_to"] is not None:
        updates["effective_to"] = updates["effective_to"].astimezone(timezone.utc)

    for field_name, value in updates.items():
        setattr(mapping, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Mapping '{mapping_id}' conflicts with an existing active mapping."
        ),
        action_label="Meter parameter mapping update",
        refresh_target=mapping,
    )
    return _serialize_mapping(mapping, db)
