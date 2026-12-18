import logging

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.meter import MeterParameterMapping
from app.models.telemetry_source import TelemetrySource
from app.schemas.telemetry_source import (
    TelemetrySourceCreate,
    TelemetrySourceFilters,
    TelemetrySourceListResponse,
    TelemetrySourceResponse,
    TelemetrySourceUpdate,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
    commit_or_raise,
    to_utc_response,
)


logger = logging.getLogger("app.services.telemetry_sources")


def _validate_influx_fields(
    *,
    source_type: str,
    influx_org: str | None,
    influx_bucket: str | None,
) -> None:
    if source_type in ("influxdb_v2", "influxdb_v3") and not influx_bucket:
        raise MasterDataValidationError(
            "influx_bucket is required for InfluxDB telemetry sources."
        )
    if source_type == "influxdb_v2" and not influx_org:
        raise MasterDataValidationError(
            "influx_org is required for influxdb_v2 telemetry sources."
        )


def create_telemetry_source(
    db: Session,
    payload: TelemetrySourceCreate,
) -> TelemetrySourceResponse:
    """Register a logical telemetry source."""
    try:
        if db.get(TelemetrySource, payload.source_id) is not None:
            raise MasterDataConflictError(
                f"Telemetry source '{payload.source_id}' already exists."
            )
        duplicate_name = db.scalar(
            select(TelemetrySource.source_id).where(
                TelemetrySource.source_name == payload.source_name
            )
        )
        if duplicate_name is not None:
            raise MasterDataConflictError(
                f"Telemetry source name '{payload.source_name}' already exists."
            )
    except MasterDataConflictError:
        raise
    except SQLAlchemyError as exc:
        logger.error("Telemetry source pre-check failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    source = TelemetrySource(**payload.model_dump())
    db.add(source)
    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Telemetry source '{payload.source_id}' conflicts with an existing record."
        ),
        action_label="Telemetry source insert",
        refresh_target=source,
    )
    return to_utc_response(source, TelemetrySourceResponse, db)


def list_telemetry_sources(
    db: Session,
    filters: TelemetrySourceFilters,
) -> TelemetrySourceListResponse:
    """Return a paginated list of telemetry sources."""
    clauses = []
    if filters.source_type is not None:
        clauses.append(TelemetrySource.source_type == filters.source_type)
    if filters.is_active is not None:
        clauses.append(TelemetrySource.is_active == filters.is_active)

    count_statement = (
        select(func.count()).select_from(TelemetrySource).where(*clauses)
    )
    statement = (
        select(TelemetrySource)
        .where(*clauses)
        .order_by(TelemetrySource.source_id.asc())
        .limit(filters.limit)
        .offset(filters.offset)
    )

    try:
        total = db.scalar(count_statement) or 0
        rows = list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Telemetry source query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    items = [to_utc_response(row, TelemetrySourceResponse, db) for row in rows]
    return TelemetrySourceListResponse(
        items=items,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        has_more=filters.offset + len(items) < total,
    )


def get_telemetry_source(db: Session, source_id: str) -> TelemetrySourceResponse:
    """Retrieve a single telemetry source by source_id."""
    try:
        source = db.get(TelemetrySource, source_id)
    except SQLAlchemyError as exc:
        logger.error("Telemetry source lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if source is None:
        raise MasterDataNotFoundError(
            f"Telemetry source '{source_id}' was not found."
        )
    return to_utc_response(source, TelemetrySourceResponse, db)


def update_telemetry_source(
    db: Session,
    source_id: str,
    payload: TelemetrySourceUpdate,
) -> TelemetrySourceResponse:
    """Update telemetry source metadata or active status."""
    try:
        source = db.get(TelemetrySource, source_id)
    except SQLAlchemyError as exc:
        logger.error("Telemetry source lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if source is None:
        raise MasterDataNotFoundError(
            f"Telemetry source '{source_id}' was not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    if source.is_active and updates.get("is_active") is False:
        active_mapping = db.scalar(
            select(MeterParameterMapping.id).where(
                MeterParameterMapping.source_id == source_id,
                MeterParameterMapping.is_active.is_(True),
            )
        )
        if active_mapping is not None:
            raise MasterDataConflictError(
                f"Cannot deactivate telemetry source '{source_id}' while active "
                "meter parameter mappings reference it."
            )

    if "source_name" in updates:
        duplicate_name = db.scalar(
            select(TelemetrySource.source_id).where(
                TelemetrySource.source_name == updates["source_name"],
                TelemetrySource.source_id != source_id,
            )
        )
        if duplicate_name is not None:
            raise MasterDataConflictError(
                f"Telemetry source name '{updates['source_name']}' already exists."
            )

    _validate_influx_fields(
        source_type=updates.get("source_type", source.source_type),
        influx_org=updates.get("influx_org", source.influx_org),
        influx_bucket=updates.get("influx_bucket", source.influx_bucket),
    )

    for field_name, value in updates.items():
        setattr(source, field_name, value)

    commit_or_raise(
        db,
        logger=logger,
        conflict_detail=(
            f"Telemetry source '{source_id}' conflicts with an existing record."
        ),
        action_label="Telemetry source update",
        refresh_target=source,
    )
    return to_utc_response(source, TelemetrySourceResponse, db)
