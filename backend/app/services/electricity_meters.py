from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.electricity_measurement import ElectricityMeasurement
from app.schemas.electricity_measurement import QualityStatus
from app.schemas.electricity_meter import (
    ElectricityLatestParameterReading,
    ElectricityMeterDiscoveryResponse,
    ElectricityMeterLatestResponse,
    ElectricityMeterSummary,
)

# Priority used strictly to combine latest per-parameter statuses without
# conflating missing measurements with offline communication.
_QUALITY_SEVERITY: dict[QualityStatus, int] = {
    "valid": 0,
    "stale": 1,
    "missing": 2,
    "invalid": 3,
    "offline": 4,
}


def _restore_utc_if_sqlite(
    value: datetime | None,
    is_sqlite: bool,
) -> datetime | None:
    if value is not None and is_sqlite and value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _derive_overall_quality(statuses: list[QualityStatus]) -> QualityStatus:
    worst: QualityStatus = "valid"
    for candidate in statuses:
        if _QUALITY_SEVERITY[candidate] > _QUALITY_SEVERITY[worst]:
            worst = candidate
    return worst


def _fetch_latest_per_meter_parameter(
    db: Session,
    *,
    meter_id: str | None = None,
    plant_id: str | None = None,
    equipment_id: str | None = None,
) -> list[ElectricityMeasurement]:
    ranked = select(
        ElectricityMeasurement.id.label("measurement_id"),
        func.row_number()
        .over(
            partition_by=[
                ElectricityMeasurement.meter_id,
                ElectricityMeasurement.parameter,
            ],
            order_by=[
                ElectricityMeasurement.timestamp.desc(),
                ElectricityMeasurement.id.desc(),
            ],
        )
        .label("row_num"),
    ).where(ElectricityMeasurement.meter_id.is_not(None))

    if meter_id is not None:
        ranked = ranked.where(ElectricityMeasurement.meter_id == meter_id)
    if plant_id is not None:
        ranked = ranked.where(ElectricityMeasurement.plant_id == plant_id)
    if equipment_id is not None:
        ranked = ranked.where(ElectricityMeasurement.equipment_id == equipment_id)

    ranked_subquery = ranked.subquery()
    statement = (
        select(ElectricityMeasurement)
        .join(
            ranked_subquery,
            ElectricityMeasurement.id == ranked_subquery.c.measurement_id,
        )
        .where(ranked_subquery.c.row_num == 1)
        .order_by(
            ElectricityMeasurement.meter_id.asc(),
            ElectricityMeasurement.parameter.asc(),
        )
    )
    return list(db.scalars(statement).all())


def _summarize_meter_context(
    rows: list[ElectricityMeasurement],
    is_sqlite: bool,
) -> tuple[str | None, str | None, datetime, datetime | None, QualityStatus]:
    newest_first = sorted(
        rows,
        key=lambda row: (
            _restore_utc_if_sqlite(row.timestamp, is_sqlite),
            row.id,
        ),
        reverse=True,
    )
    plant_id = next((row.plant_id for row in newest_first if row.plant_id), None)
    equipment_id = next(
        (row.equipment_id for row in newest_first if row.equipment_id),
        None,
    )
    latest_timestamp = _restore_utc_if_sqlite(newest_first[0].timestamp, is_sqlite)
    assert latest_timestamp is not None

    communication_times = [
        restored
        for row in rows
        if (restored := _restore_utc_if_sqlite(row.last_communication_at, is_sqlite))
        is not None
    ]
    last_communication_at = max(communication_times) if communication_times else None
    overall_quality = _derive_overall_quality(
        [row.quality_status for row in rows]  # type: ignore[arg-type]
    )
    return (
        plant_id,
        equipment_id,
        latest_timestamp,
        last_communication_at,
        overall_quality,
    )


def discover_electricity_meters(
    db: Session,
    *,
    plant_id: str | None = None,
) -> ElectricityMeterDiscoveryResponse:
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    latest_rows = _fetch_latest_per_meter_parameter(db, plant_id=plant_id)

    unresolved_statement = (
        select(func.count())
        .select_from(ElectricityMeasurement)
        .where(
            ElectricityMeasurement.scope == "meter",
            ElectricityMeasurement.meter_id.is_(None),
        )
    )
    if plant_id is not None:
        unresolved_statement = unresolved_statement.where(
            ElectricityMeasurement.plant_id == plant_id
        )
    unresolved_count = db.scalar(unresolved_statement) or 0

    rows_by_meter: dict[str, list[ElectricityMeasurement]] = defaultdict(list)
    for row in latest_rows:
        if row.meter_id is not None:
            rows_by_meter[row.meter_id].append(row)

    items: list[ElectricityMeterSummary] = []
    for meter_id in sorted(rows_by_meter):
        meter_rows = rows_by_meter[meter_id]
        (
            resolved_plant_id,
            resolved_equipment_id,
            latest_timestamp,
            last_communication_at,
            overall_quality,
        ) = _summarize_meter_context(meter_rows, is_sqlite)

        items.append(
            ElectricityMeterSummary(
                meter_id=meter_id,
                plant_id=resolved_plant_id,
                equipment_id=resolved_equipment_id,
                parameters=sorted({row.parameter for row in meter_rows}),
                latest_timestamp=latest_timestamp,
                last_communication_at=last_communication_at,
                quality_status=overall_quality,
            )
        )

    return ElectricityMeterDiscoveryResponse(
        items=items,
        total=len(items),
        unresolved_measurements=unresolved_count,
    )


def get_latest_meter_readings(
    db: Session,
    *,
    meter_id: str,
    plant_id: str | None = None,
    equipment_id: str | None = None,
) -> ElectricityMeterLatestResponse | None:
    is_sqlite = db.get_bind().dialect.name == "sqlite"
    latest_rows = _fetch_latest_per_meter_parameter(
        db,
        meter_id=meter_id,
        plant_id=plant_id,
        equipment_id=equipment_id,
    )
    if not latest_rows:
        return None

    (
        resolved_plant_id,
        resolved_equipment_id,
        latest_timestamp,
        last_communication_at,
        overall_quality,
    ) = _summarize_meter_context(latest_rows, is_sqlite)

    readings = [
        ElectricityLatestParameterReading(
            id=row.id,
            parameter=row.parameter,
            value=row.value,
            unit=row.unit,
            timestamp=_restore_utc_if_sqlite(row.timestamp, is_sqlite),  # type: ignore[arg-type]
            quality_status=row.quality_status,  # type: ignore[arg-type]
            last_communication_at=_restore_utc_if_sqlite(
                row.last_communication_at,
                is_sqlite,
            ),
            source=row.source,
            created_at=_restore_utc_if_sqlite(row.created_at, is_sqlite),  # type: ignore[arg-type]
        )
        for row in sorted(latest_rows, key=lambda r: r.parameter)
    ]

    return ElectricityMeterLatestResponse(
        meter_id=meter_id,
        plant_id=resolved_plant_id,
        equipment_id=resolved_equipment_id,
        latest_timestamp=latest_timestamp,
        last_communication_at=last_communication_at,
        quality_status=overall_quality,
        readings=readings,
    )
