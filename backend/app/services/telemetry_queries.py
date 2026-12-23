"""Database-backed query service for persisted canonical telemetry (Milestone 5B1).

Reads directly from ``normalized_telemetry_samples`` joined with master-data
entities (``Plant``, ``Meter``, ``MeterParameter``, ``MeasurementParameter``,
``EngineeringUnit``), strictly enforcing official KPI eligibility rules while
preserving negative active-power values and never substituting zero for missing
readings.

Freshness / health classification is intentionally NOT performed in this module.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from typing import Sequence

from sqlalchemy import Select, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter
from app.models.plant import Plant
from app.models.telemetry_persistence import (
    NormalizedTelemetrySample as NormalizedSampleModel,
)
from app.schemas._validators import require_timezone_aware
from app.schemas.telemetry_query import (
    MeterTelemetrySeriesItem,
    MultiMeterTelemetrySeriesResult,
    TelemetrySamplePoint,
    TelemetryTimeSeriesResult,
)
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)


logger = logging.getLogger("app.services.telemetry_queries")

DEFAULT_TELEMETRY_QUERY_LIMIT = 1000
MAX_TELEMETRY_QUERY_LIMIT = 5000
MAX_TELEMETRY_QUERY_SPAN_DAYS = 366
MAX_MULTI_METER_QUERY_COUNT = 200

_ELIGIBLE_RESOLUTION_STATUSES = ("canonical_selected", "superseded_override")


@dataclass(frozen=True, slots=True)
class _ResolvedMeterParameterMeta:
    plant_id: str
    plant_name: str
    meter_id: str
    meter_name: str
    meter_parameter_id: int
    parameter_code: str
    parameter_display_name: str
    unit_code: str
    unit_symbol: str


def _normalize_required_identifier(raw_value: str, field_name: str) -> str:
    if not isinstance(raw_value, str):
        raise MasterDataValidationError(f"{field_name} must be a non-empty string.")
    cleaned = raw_value.strip()
    if not cleaned:
        raise MasterDataValidationError(f"{field_name} must not be blank.")
    return cleaned


def _coerce_utc_datetime(raw_value: datetime | str, field_name: str) -> datetime:
    if isinstance(raw_value, str):
        text_val = raw_value.strip()
        if not text_val:
            raise MasterDataValidationError(f"{field_name} must not be empty.")
        try:
            parsed = datetime.fromisoformat(text_val)
        except ValueError as exc:
            raise MasterDataValidationError(
                f"{field_name} is not a valid ISO-8601 timestamp."
            ) from exc
    elif isinstance(raw_value, datetime):
        parsed = raw_value
    else:
        raise MasterDataValidationError(
            f"{field_name} must be a timezone-aware datetime or ISO-8601 string."
        )

    try:
        aware = require_timezone_aware(parsed, field_name)
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc
    return aware.astimezone(timezone.utc)


def _validate_time_window(
    start_time_utc: datetime | str,
    end_time_utc: datetime | str,
) -> tuple[datetime, datetime]:
    start_dt = _coerce_utc_datetime(start_time_utc, "start_time_utc")
    end_dt = _coerce_utc_datetime(end_time_utc, "end_time_utc")
    if start_dt >= end_dt:
        raise MasterDataValidationError("start_time_utc must precede end_time_utc.")
    if (end_dt - start_dt) > timedelta(days=MAX_TELEMETRY_QUERY_SPAN_DAYS):
        raise MasterDataValidationError(
            f"Requested time range cannot exceed {MAX_TELEMETRY_QUERY_SPAN_DAYS} days."
        )
    return start_dt, end_dt


def _validate_limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise MasterDataValidationError("limit must be an integer.")
    if limit < 1 or limit > MAX_TELEMETRY_QUERY_LIMIT:
        raise MasterDataValidationError(
            f"limit must be between 1 and {MAX_TELEMETRY_QUERY_LIMIT}."
        )
    return limit


def _restore_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _official_kpi_sample_filter(stmt: Select) -> Select:
    """Restrict query to canonical samples eligible for official KPIs."""
    return stmt.where(
        NormalizedSampleModel.is_usable_for_official_kpi.is_(True),
        NormalizedSampleModel.quality_status == "valid",
        NormalizedSampleModel.is_conflicted.is_(False),
        NormalizedSampleModel.resolution_status.in_(_ELIGIBLE_RESOLUTION_STATUSES),
        NormalizedSampleModel.normalized_value.is_not(None),
    )


def _validate_plant_and_parameter(
    db: Session,
    *,
    plant_id: str,
    parameter_code: str,
) -> tuple[Plant, MeasurementParameter]:
    plant = db.get(Plant, plant_id)
    if plant is None:
        raise MasterDataNotFoundError(f"Plant '{plant_id}' was not found.")
    param = db.get(MeasurementParameter, parameter_code)
    if param is None:
        raise MasterDataNotFoundError(
            f"Measurement parameter '{parameter_code}' was not found."
        )
    return plant, param


def _validate_meters_in_plant(
    db: Session,
    *,
    plant_id: str,
    meter_ids: Sequence[str] | None,
) -> list[Meter]:
    if meter_ids is None:
        stmt = (
            select(Meter)
            .where(Meter.plant_id == plant_id)
            .order_by(Meter.meter_id.asc())
        )
        return list(db.scalars(stmt).all())

    cleaned_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in meter_ids:
        mid = _normalize_required_identifier(raw_id, "meter_id")
        if mid not in seen:
            seen.add(mid)
            cleaned_ids.append(mid)

    if not cleaned_ids:
        raise MasterDataValidationError("meter_ids must not be empty when specified.")
    if len(cleaned_ids) > MAX_MULTI_METER_QUERY_COUNT:
        raise MasterDataValidationError(
            f"meter_ids cannot exceed {MAX_MULTI_METER_QUERY_COUNT} meters per query."
        )

    found = list(
        db.scalars(select(Meter).where(Meter.meter_id.in_(sorted(cleaned_ids)))).all()
    )
    by_id = {m.meter_id: m for m in found}
    for mid in cleaned_ids:
        meter = by_id.get(mid)
        if meter is None:
            raise MasterDataNotFoundError(f"Meter '{mid}' was not found.")
        if meter.plant_id != plant_id:
            raise MasterDataValidationError(
                f"Meter '{mid}' does not belong to plant '{plant_id}'."
            )
    return [by_id[mid] for mid in sorted(cleaned_ids)]


def _load_meter_parameter_metadata(
    db: Session,
    *,
    meter_ids: Sequence[str],
    parameter_code: str,
    plant: Plant,
    parameter: MeasurementParameter,
) -> dict[int, _ResolvedMeterParameterMeta]:
    if not meter_ids:
        return {}

    stmt = (
        select(
            MeterParameter.id,
            MeterParameter.meter_id,
            Meter.meter_name,
            MeterParameter.target_unit_code,
            EngineeringUnit.display_symbol,
        )
        .join(Meter, Meter.meter_id == MeterParameter.meter_id)
        .join(
            EngineeringUnit,
            EngineeringUnit.unit_code == MeterParameter.target_unit_code,
        )
        .where(
            Meter.plant_id == plant.plant_id,
            MeterParameter.meter_id.in_(sorted(set(meter_ids))),
            MeterParameter.parameter_code == parameter_code,
        )
    )
    rows = db.execute(stmt).all()
    return {
        int(row.id): _ResolvedMeterParameterMeta(
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            meter_id=str(row.meter_id),
            meter_name=str(row.meter_name),
            meter_parameter_id=int(row.id),
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            unit_code=str(row.target_unit_code),
            unit_symbol=str(row.display_symbol),
        )
        for row in rows
    }


def _to_sample_point(
    sample: NormalizedSampleModel,
    meta: _ResolvedMeterParameterMeta,
) -> TelemetrySamplePoint:
    return TelemetrySamplePoint(
        sample_id=sample.id,
        meter_parameter_id=sample.meter_parameter_id,
        plant_id=meta.plant_id,
        plant_name=meta.plant_name,
        meter_id=meta.meter_id,
        meter_name=meta.meter_name,
        parameter_code=meta.parameter_code,
        parameter_display_name=meta.parameter_display_name,
        value=sample.normalized_value,
        unit_code=sample.target_unit_code,
        unit_symbol=meta.unit_symbol,
        timestamp_utc=_restore_utc(sample.timestamp_utc),
        quality_status=sample.quality_status,  # type: ignore[arg-type]
        resolution_status=sample.resolution_status,
        is_conflicted=sample.is_conflicted,
        is_usable_for_official_kpi=sample.is_usable_for_official_kpi,
        source_id=sample.source_id,
        last_job_id=sample.last_job_id,
    )


def get_latest_telemetry_reading(
    db: Session,
    *,
    plant_id: str,
    meter_id: str,
    parameter_code: str,
) -> TelemetrySamplePoint | None:
    """Return the latest KPI-eligible canonical reading for `(plant_id, meter_id, parameter_code)`.

    Returns ``None`` when no eligible reading exists. Never fabricates ``0`` or
    returns invalid/conflicted samples.
    """
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_meter_id = _normalize_required_identifier(meter_id, "meter_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        meters = _validate_meters_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=[clean_meter_id],
        )
        meta_by_mp_id = _load_meter_parameter_metadata(
            db,
            meter_ids=[meters[0].meter_id],
            parameter_code=clean_param_code,
            plant=plant,
            parameter=parameter,
        )
        if not meta_by_mp_id:
            return None

        mp_id = next(iter(meta_by_mp_id))
        sample_stmt = _official_kpi_sample_filter(
            select(NormalizedSampleModel).where(
                NormalizedSampleModel.meter_parameter_id == mp_id
            )
        ).order_by(NormalizedSampleModel.timestamp_utc.desc()).limit(1)

        latest = db.scalars(sample_stmt).first()
        if latest is None:
            return None
        return _to_sample_point(latest, meta_by_mp_id[mp_id])
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Latest telemetry query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def get_telemetry_time_series(
    db: Session,
    *,
    plant_id: str,
    meter_id: str,
    parameter_code: str,
    start_time_utc: datetime | str,
    end_time_utc: datetime | str,
    limit: int = DEFAULT_TELEMETRY_QUERY_LIMIT,
) -> TelemetryTimeSeriesResult:
    """Return chronologically ordered KPI-eligible canonical readings in ``[start_time_utc, end_time_utc)``."""
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_meter_id = _normalize_required_identifier(meter_id, "meter_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")
    start_dt, end_dt = _validate_time_window(start_time_utc, end_time_utc)
    validated_limit = _validate_limit(limit)

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        meter = _validate_meters_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=[clean_meter_id],
        )[0]
        meta_by_mp_id = _load_meter_parameter_metadata(
            db,
            meter_ids=[meter.meter_id],
            parameter_code=clean_param_code,
            plant=plant,
            parameter=parameter,
        )
        if not meta_by_mp_id:
            return TelemetryTimeSeriesResult(
                plant_id=plant.plant_id,
                plant_name=plant.plant_name,
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                parameter_code=parameter.parameter_code,
                parameter_display_name=parameter.display_name,
                unit_code=None,
                unit_symbol=None,
                start_time_utc=start_dt,
                end_time_utc=end_dt,
                limit=validated_limit,
                returned_count=0,
                has_more=False,
                points=[],
            )

        mp_id = next(iter(meta_by_mp_id))
        meta = meta_by_mp_id[mp_id]
        sample_stmt = (
            _official_kpi_sample_filter(
                select(NormalizedSampleModel).where(
                    NormalizedSampleModel.meter_parameter_id == mp_id,
                    NormalizedSampleModel.timestamp_utc >= start_dt,
                    NormalizedSampleModel.timestamp_utc < end_dt,
                )
            )
            .order_by(NormalizedSampleModel.timestamp_utc.asc())
            .limit(validated_limit + 1)
        )
        rows = list(db.scalars(sample_stmt).all())
        has_more = len(rows) > validated_limit
        bounded_rows = rows[:validated_limit]
        points = [_to_sample_point(row, meta) for row in bounded_rows]

        return TelemetryTimeSeriesResult(
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            meter_id=meter.meter_id,
            meter_name=meter.meter_name,
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            unit_code=meta.unit_code,
            unit_symbol=meta.unit_symbol,
            start_time_utc=start_dt,
            end_time_utc=end_dt,
            limit=validated_limit,
            returned_count=len(points),
            has_more=has_more,
            points=points,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Telemetry time-series query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def get_multi_meter_telemetry_series(
    db: Session,
    *,
    plant_id: str,
    parameter_code: str,
    start_time_utc: datetime | str,
    end_time_utc: datetime | str,
    meter_ids: Sequence[str] | None = None,
    limit: int = DEFAULT_TELEMETRY_QUERY_LIMIT,
) -> MultiMeterTelemetrySeriesResult:
    """Return chronological KPI-eligible readings across multiple meters in one plant.

    Preserves per-meter identity and chronological order without executing N+1
    per-meter SQL queries or combining readings into plant-level totals.
    """
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")
    start_dt, end_dt = _validate_time_window(start_time_utc, end_time_utc)
    validated_limit = _validate_limit(limit)

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        meters = _validate_meters_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=meter_ids,
        )
        meta_by_mp_id = _load_meter_parameter_metadata(
            db,
            meter_ids=[m.meter_id for m in meters],
            parameter_code=clean_param_code,
            plant=plant,
            parameter=parameter,
        )
        meta_by_meter_id = {
            meta.meter_id: meta for meta in meta_by_mp_id.values()
        }

        points_by_mp_id: dict[int, list[TelemetrySamplePoint]] = defaultdict(list)
        has_more = False
        total_returned = 0

        if meta_by_mp_id:
            sorted_mp_ids = sorted(meta_by_mp_id)
            sample_stmt = (
                _official_kpi_sample_filter(
                    select(NormalizedSampleModel).where(
                        NormalizedSampleModel.meter_parameter_id.in_(sorted_mp_ids),
                        NormalizedSampleModel.timestamp_utc >= start_dt,
                        NormalizedSampleModel.timestamp_utc < end_dt,
                    )
                )
                .order_by(
                    NormalizedSampleModel.timestamp_utc.asc(),
                    NormalizedSampleModel.meter_parameter_id.asc(),
                )
                .limit(validated_limit + 1)
            )
            rows = list(db.scalars(sample_stmt).all())
            has_more = len(rows) > validated_limit
            bounded_rows = rows[:validated_limit]
            total_returned = len(bounded_rows)
            for row in bounded_rows:
                meta = meta_by_mp_id[row.meter_parameter_id]
                points_by_mp_id[row.meter_parameter_id].append(
                    _to_sample_point(row, meta)
                )

        meter_items: list[MeterTelemetrySeriesItem] = []
        for meter in sorted(meters, key=lambda m: m.meter_id):
            meta = meta_by_meter_id.get(meter.meter_id)
            if meta is None and meter_ids is None:
                # When meter_ids is omitted, include only meters configured for this parameter.
                continue
            pts = (
                points_by_mp_id.get(meta.meter_parameter_id, [])
                if meta is not None
                else []
            )
            meter_items.append(
                MeterTelemetrySeriesItem(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    meter_parameter_id=(
                        meta.meter_parameter_id if meta is not None else None
                    ),
                    unit_code=meta.unit_code if meta is not None else None,
                    unit_symbol=meta.unit_symbol if meta is not None else None,
                    returned_count=len(pts),
                    points=pts,
                )
            )

        return MultiMeterTelemetrySeriesResult(
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            start_time_utc=start_dt,
            end_time_utc=end_dt,
            limit=validated_limit,
            total_returned=total_returned,
            has_more=has_more,
            meters=meter_items,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Multi-meter telemetry query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc
