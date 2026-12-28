"""Database-backed cumulative consumption & interval ledger query services (Steps E1 & E2).

Reads persisted `cumulative_register_intervals` and `normalized_telemetry_samples`
without accessing CSV files or computing unconfigured rollovers/plant-wide totals.
"""

import base64
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, func, or_, select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter
from app.models.telemetry_persistence import (
    CumulativeRegisterInterval,
    NormalizedTelemetrySample as NormalizedSampleModel,
)
from app.schemas.cumulative_consumption import CumulativeCalculationStatus
from app.schemas.telemetry_query import (
    BoundaryMode,
    CadenceStatus,
    CumulativeIntervalLedgerItem,
    CumulativeIntervalLedgerResult,
    IntervalClassification,
    MeterPeriodConsumptionResult,
    MultiMeterPeriodConsumptionItem,
    MultiMeterPeriodConsumptionResult,
    PeriodAnchorSource,
    PeriodConsumptionStatus,
    PeriodType,
)
from app.services.cumulative_persistence import _cumulative_anchor_filters
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_queries import (
    DEFAULT_TELEMETRY_QUERY_LIMIT,
    MAX_MULTI_METER_QUERY_COUNT,
    _normalize_required_identifier,
    _restore_utc,
    _validate_limit,
    _validate_meters_in_plant,
    _validate_plant_and_parameter,
    _validate_time_window,
)


logger = logging.getLogger("app.services.cumulative_queries")

_EIGHT_DECIMAL_PLACES = Decimal("0.00000001")
_FOUR_DECIMAL_PLACES = Decimal("0.0001")

MAX_MULTI_METER_INTERVAL_SCAN_ROWS = 50_000

_SUPPORTED_PERIOD_TYPES = frozenset(
    {"today", "yesterday", "current_month", "previous_month", "custom"}
)
_SUPPORTED_BOUNDARY_MODES = frozenset({"strict", "observed_span"})
_SKIPPED_INVALID_CODES = frozenset({"INVALID_INPUT_SAMPLE", "MISSING_INPUT_VALUE"})
_SUPPORTED_CALCULATION_STATUSES = frozenset(
    {
        "computed",
        "rollover_computed",
        "reset_computed",
        "gap_computed",
        "no_baseline",
        "unresolved",
    }
)
_PLANT_TOTAL_BLOCKED_REASON = (
    "Plant-wide cumulative totals are blocked pending verified SLD hierarchy "
    "and include_in_plant_total configuration."
)
_SELECTED_TOTAL_NOTE = (
    "Arithmetic sum of caller-selected meters only without hierarchy deduplication; "
    "plant_total_value and plant_total_kwh remain null until hierarchy rules are confirmed."
)


def _kwh_compat_value(value: Decimal | None, unit_code: str | None) -> Decimal | None:
    """Populate legacy *_kwh fields only when the configured unit_code is exactly 'kWh'."""
    return value if unit_code == "kWh" else None


@dataclass(frozen=True, slots=True)
class _ResolvedWindow:
    period_type: PeriodType
    anchor_source: PeriodAnchorSource
    reference_date_local: date | None
    requested_start_utc: datetime
    requested_end_utc: datetime
    requested_start_local: datetime
    requested_end_local: datetime
    expected_seconds: int


def _resolve_plant_zone(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise MasterDataValidationError(
            f"Unsupported plant timezone '{timezone_name}'."
        ) from exc


def _coerce_reference_date(raw_value: date | str | None) -> date | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        return raw_value.date()
    if isinstance(raw_value, date):
        return raw_value
    if isinstance(raw_value, str):
        text_val = raw_value.strip()
        if not text_val:
            raise MasterDataValidationError("reference_date_local must not be blank.")
        try:
            return date.fromisoformat(text_val)
        except ValueError as exc:
            raise MasterDataValidationError(
                "reference_date_local must be a valid ISO calendar date (YYYY-MM-DD)."
            ) from exc
    raise MasterDataValidationError(
        "reference_date_local must be a date or ISO-8601 date string."
    )


def _month_bounds(anchor_date: date, *, previous_month: bool) -> tuple[date, date]:
    first_of_month = anchor_date.replace(day=1)
    if previous_month:
        prev_last_day = first_of_month - timedelta(days=1)
        return prev_last_day.replace(day=1), first_of_month
    if first_of_month.month == 12:
        next_month = date(first_of_month.year + 1, 1, 1)
    else:
        next_month = date(first_of_month.year, first_of_month.month + 1, 1)
    return first_of_month, next_month


def _resolve_period_window(
    *,
    plant_tz: ZoneInfo,
    period_type: str,
    reference_date_local: date | str | None,
    use_live_clock: bool,
    start_time_utc: datetime | str | None,
    end_time_utc: datetime | str | None,
) -> _ResolvedWindow:
    if period_type not in _SUPPORTED_PERIOD_TYPES:
        raise MasterDataValidationError(
            f"Unsupported period_type '{period_type}'. Expected one of "
            f"{sorted(_SUPPORTED_PERIOD_TYPES)}."
        )

    coerced_ref = _coerce_reference_date(reference_date_local)

    if period_type == "custom":
        if coerced_ref is not None or use_live_clock:
            raise MasterDataValidationError(
                "reference_date_local and use_live_clock are not valid with period_type='custom'."
            )
        if start_time_utc is None or end_time_utc is None:
            raise MasterDataValidationError(
                "start_time_utc and end_time_utc are required for period_type='custom'."
            )
        req_start_utc, req_end_utc = _validate_time_window(start_time_utc, end_time_utc)
        req_start_local = req_start_utc.astimezone(plant_tz)
        req_end_local = req_end_utc.astimezone(plant_tz)
        expected_seconds = int((req_end_utc - req_start_utc).total_seconds())
        return _ResolvedWindow(
            period_type="custom",
            anchor_source="custom_utc_bounds",
            reference_date_local=None,
            requested_start_utc=req_start_utc,
            requested_end_utc=req_end_utc,
            requested_start_local=req_start_local,
            requested_end_local=req_end_local,
            expected_seconds=expected_seconds,
        )

    if start_time_utc is not None or end_time_utc is not None:
        raise MasterDataValidationError(
            "start_time_utc and end_time_utc are only allowed when period_type='custom'."
        )
    if coerced_ref is not None and use_live_clock:
        raise MasterDataValidationError(
            "reference_date_local and use_live_clock=true cannot be combined."
        )

    if coerced_ref is not None:
        anchor_date = coerced_ref
        anchor_source: PeriodAnchorSource = "explicit_reference_date"
    elif use_live_clock:
        anchor_date = datetime.now(plant_tz).date()
        anchor_source = "live_clock"
    else:
        raise MasterDataValidationError(
            "reference_date_local is required for relative period presets unless "
            "use_live_clock=true is explicitly requested."
        )

    if period_type == "today":
        local_start_date = anchor_date
        local_end_date = anchor_date + timedelta(days=1)
    elif period_type == "yesterday":
        local_start_date = anchor_date - timedelta(days=1)
        local_end_date = anchor_date
    elif period_type == "current_month":
        local_start_date, local_end_date = _month_bounds(anchor_date, previous_month=False)
    else:  # previous_month
        local_start_date, local_end_date = _month_bounds(anchor_date, previous_month=True)

    req_start_local = datetime.combine(local_start_date, time.min, tzinfo=plant_tz)
    req_end_local = datetime.combine(local_end_date, time.min, tzinfo=plant_tz)
    req_start_utc = req_start_local.astimezone(timezone.utc)
    req_end_utc = req_end_local.astimezone(timezone.utc)
    expected_seconds = int((req_end_utc - req_start_utc).total_seconds())

    return _ResolvedWindow(
        period_type=period_type,  # type: ignore[arg-type]
        anchor_source=anchor_source,
        reference_date_local=anchor_date,
        requested_start_utc=req_start_utc,
        requested_end_utc=req_end_utc,
        requested_start_local=req_start_local,
        requested_end_local=req_end_local,
        expected_seconds=expected_seconds,
    )


def _find_strict_boundary_sample(
    db: Session,
    *,
    anchor_filters: list[object],
    target_utc: datetime,
    tolerance_seconds: int | None,
) -> NormalizedSampleModel | None:
    if tolerance_seconds is None or tolerance_seconds <= 0:
        return (
            db.execute(
                select(NormalizedSampleModel).where(
                    *anchor_filters,
                    NormalizedSampleModel.timestamp_utc == target_utc,
                )
            )
            .scalars()
            .first()
        )

    tol_delta = timedelta(seconds=tolerance_seconds)
    candidates = (
        db.execute(
            select(NormalizedSampleModel)
            .where(
                *anchor_filters,
                NormalizedSampleModel.timestamp_utc >= target_utc - tol_delta,
                NormalizedSampleModel.timestamp_utc <= target_utc + tol_delta,
            )
            .order_by(NormalizedSampleModel.timestamp_utc.asc())
        )
        .scalars()
        .all()
    )
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda row: (
            abs((_restore_utc(row.timestamp_utc) - target_utc).total_seconds()),
            _restore_utc(row.timestamp_utc),
        ),
    )


def _build_unavailable_item(
    *,
    meter_id: str,
    meter_name: str,
    mp: MeterParameter | None,
    unit_code: str | None,
    unit_symbol: str | None,
    latest_sample_utc: datetime | None,
    diagnostic_code: str,
    reason: str,
    actual_start_utc: datetime | None = None,
    actual_end_utc: datetime | None = None,
    actual_start_local: datetime | None = None,
    actual_end_local: datetime | None = None,
    covered_seconds: int = 0,
    coverage_ratio: Decimal = Decimal("0.0000"),
    unresolved_count: int = 0,
    interval_count: int = 0,
    quality_warnings: list[str] | None = None,
) -> MultiMeterPeriodConsumptionItem:
    expected_secs = mp.expected_interval_seconds if mp is not None else None
    cadence_status: CadenceStatus = (
        "configured" if expected_secs is not None else "unconfigured"
    )
    warnings = list(quality_warnings or [])
    if expected_secs is None and "EXPECTED_INTERVAL_UNCONFIGURED" not in warnings:
        warnings.append("EXPECTED_INTERVAL_UNCONFIGURED")

    return MultiMeterPeriodConsumptionItem(
        meter_id=meter_id,
        meter_name=meter_name,
        meter_parameter_id=mp.id if mp is not None else None,
        unit_code=unit_code,
        unit_symbol=unit_symbol,
        status="unavailable",
        consumption_value=None,
        consumption_kwh=None,
        actual_start_utc=actual_start_utc,
        actual_end_utc=actual_end_utc,
        actual_start_local=actual_start_local,
        actual_end_local=actual_end_local,
        covered_seconds=covered_seconds,
        coverage_ratio=coverage_ratio,
        latest_available_sample_utc=latest_sample_utc,
        expected_interval_seconds=expected_secs,
        cadence_status=cadence_status,
        is_continuous_verified=False,
        unresolved_interval_count=unresolved_count,
        interval_count=interval_count,
        quality_warnings=warnings,
        diagnostic_code=diagnostic_code,
        reason=reason,
    )


def _to_single_meter_result(
    item: MultiMeterPeriodConsumptionItem,
    *,
    plant_id: str,
    plant_name: str,
    plant_tz_name: str,
    parameter_code: str,
    parameter_display_name: str,
    window: _ResolvedWindow,
    boundary_mode: BoundaryMode,
) -> MeterPeriodConsumptionResult:
    return MeterPeriodConsumptionResult(
        plant_id=plant_id,
        plant_name=plant_name,
        timezone=plant_tz_name,
        parameter_code=parameter_code,
        parameter_display_name=parameter_display_name,
        period_type=window.period_type,
        boundary_mode=boundary_mode,
        period_anchor_source=window.anchor_source,
        reference_date_local=window.reference_date_local,
        requested_start_utc=window.requested_start_utc,
        requested_end_utc=window.requested_end_utc,
        requested_start_local=window.requested_start_local,
        requested_end_local=window.requested_end_local,
        expected_seconds=window.expected_seconds,
        **item.model_dump(),
    )


def _evaluate_meter_period_from_intervals(
    *,
    meter: Meter,
    mp: MeterParameter,
    unit_symbol: str,
    plant_tz: ZoneInfo,
    window: _ResolvedWindow,
    latest_sample_utc: datetime | None,
    start_sample: NormalizedSampleModel,
    end_sample: NormalizedSampleModel,
    intervals_in_span: list[CumulativeRegisterInterval],
) -> MultiMeterPeriodConsumptionItem:
    """Validate persisted interval chain over `[actual_start_utc, actual_end_utc]`."""
    actual_start_utc = _restore_utc(start_sample.timestamp_utc)
    actual_end_utc = _restore_utc(end_sample.timestamp_utc)
    actual_start_local = actual_start_utc.astimezone(plant_tz)
    actual_end_local = actual_end_utc.astimezone(plant_tz)
    covered_seconds = int((actual_end_utc - actual_start_utc).total_seconds())
    raw_ratio = (
        Decimal(covered_seconds) / Decimal(window.expected_seconds)
    ).quantize(_FOUR_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    unresolved_rows = [
        r for r in intervals_in_span if r.calculation_status == "unresolved"
    ]
    for row in intervals_in_span:
        if row.calculation_status == "rollover_computed" or row.rollover_applied:
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=max(len(unresolved_rows), 1),
                interval_count=len(intervals_in_span),
                diagnostic_code="UNKNOWN_RESET_OR_ROLLOVER",
                reason=(
                    "Rollover computation is not supported; interval rollover cannot be verified."
                ),
            )
        if (row.calculation_status == "reset_computed" or row.reset_applied) and (
            mp.reset_policy == "flag_unavailable"
        ):
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=max(len(unresolved_rows), 1),
                interval_count=len(intervals_in_span),
                diagnostic_code="UNKNOWN_RESET_OR_ROLLOVER",
                reason=(
                    "Reset interval encountered under reset_policy='flag_unavailable'; "
                    "consumption remains unavailable."
                ),
            )
        if row.calculation_status == "no_baseline":
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=len(unresolved_rows),
                interval_count=len(intervals_in_span),
                diagnostic_code="INTERVAL_CHAIN_INCONSISTENT",
                reason=(
                    f"Unexpected no_baseline interval at {_restore_utc(row.interval_end_utc).isoformat()} "
                    "inside resolved period."
                ),
            )
        if (
            row.calculation_status == "unresolved"
            and row.diagnostic_code not in _SKIPPED_INVALID_CODES
        ):
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=len(unresolved_rows),
                interval_count=len(intervals_in_span),
                diagnostic_code=row.diagnostic_code,
                reason=row.reason,
            )

    computable_rows = [
        r
        for r in intervals_in_span
        if r.calculation_status in ("computed", "gap_computed", "reset_computed")
    ]
    expected_cursor = actual_start_utc
    seen_ends: set[datetime] = set()
    for row in computable_rows:
        if row.interval_start_utc is None or row.consumption_delta is None:
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=len(unresolved_rows),
                interval_count=len(intervals_in_span),
                diagnostic_code="INTERVAL_CHAIN_INCONSISTENT",
                reason="Persisted cumulative interval is missing start timestamp or delta.",
            )
        row_start = _restore_utc(row.interval_start_utc)
        row_end = _restore_utc(row.interval_end_utc)
        if row_end in seen_ends or row_start != expected_cursor or row.unit_code != mp.target_unit_code:
            return _build_unavailable_item(
                meter_id=meter.meter_id,
                meter_name=meter.meter_name,
                mp=mp,
                unit_code=mp.target_unit_code,
                unit_symbol=unit_symbol,
                latest_sample_utc=latest_sample_utc,
                actual_start_utc=actual_start_utc,
                actual_end_utc=actual_end_utc,
                actual_start_local=actual_start_local,
                actual_end_local=actual_end_local,
                covered_seconds=covered_seconds,
                coverage_ratio=raw_ratio,
                unresolved_count=len(unresolved_rows),
                interval_count=len(intervals_in_span),
                diagnostic_code="INTERVAL_CHAIN_INCONSISTENT",
                reason=(
                    "Cumulative intervals contain duplicate, overlapping, or gapped chain links "
                    f"around {row_end.isoformat()}."
                ),
            )
        seen_ends.add(row_end)
        expected_cursor = row_end

    if not computable_rows or expected_cursor != actual_end_utc:
        return _build_unavailable_item(
            meter_id=meter.meter_id,
            meter_name=meter.meter_name,
            mp=mp,
            unit_code=mp.target_unit_code,
            unit_symbol=unit_symbol,
            latest_sample_utc=latest_sample_utc,
            actual_start_utc=actual_start_utc,
            actual_end_utc=actual_end_utc,
            actual_start_local=actual_start_local,
            actual_end_local=actual_end_local,
            covered_seconds=covered_seconds,
            coverage_ratio=raw_ratio,
            unresolved_count=len(unresolved_rows),
            interval_count=len(intervals_in_span),
            diagnostic_code="INTERVAL_CHAIN_INCONSISTENT",
            reason=(
                "Persisted cumulative_register_intervals do not form a complete continuous "
                f"chain between {actual_start_utc.isoformat()} and {actual_end_utc.isoformat()}."
            ),
        )

    consumption_total = sum(
        (Decimal(row.consumption_delta) for row in computable_rows),
        Decimal("0"),
    ).quantize(_EIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    gap_rows = [r for r in computable_rows if r.calculation_status == "gap_computed"]
    has_gap_intervals = len(gap_rows) > 0
    gap_seconds_total = sum(
        int(
            (
                _restore_utc(r.interval_end_utc)
                - _restore_utc(r.interval_start_utc)  # type: ignore[arg-type]
            ).total_seconds()
        )
        for r in gap_rows
    )

    skipped_invalid_rows = [
        r for r in unresolved_rows if r.diagnostic_code in _SKIPPED_INVALID_CODES
    ]
    bridged_invalid_rows = [
        r
        for r in computable_rows
        if "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in list(r.diagnostic_flags or [])
    ]
    has_intermediate_invalid_skipped = bool(
        skipped_invalid_rows or bridged_invalid_rows
    )
    skipped_invalid_count = (
        len(skipped_invalid_rows)
        if skipped_invalid_rows
        else len(bridged_invalid_rows)
    )
    unverified_skipped_seconds = sum(
        int(
            (
                _restore_utc(r.interval_end_utc)
                - _restore_utc(r.interval_start_utc)  # type: ignore[arg-type]
            ).total_seconds()
        )
        for r in bridged_invalid_rows
    )

    durations = {
        int(
            (
                _restore_utc(r.interval_end_utc)
                - _restore_utc(r.interval_start_utc)  # type: ignore[arg-type]
            ).total_seconds()
        )
        for r in computable_rows
        if r.calculation_status == "computed" and r.interval_start_utc is not None
    }
    cadence_status: CadenceStatus = (
        "configured" if mp.expected_interval_seconds is not None else "unconfigured"
    )
    warnings: list[str] = []
    if mp.expected_interval_seconds is None:
        warnings.append("EXPECTED_INTERVAL_UNCONFIGURED")
    if len(durations) > 1 or (
        mp.expected_interval_seconds is not None
        and any(d < mp.expected_interval_seconds for d in durations)
    ):
        warnings.append("NON_UNIFORM_INTERVAL_DURATION")

    is_partial_boundary = (
        actual_start_utc > window.requested_start_utc
        or actual_end_utc < window.requested_end_utc
    )
    if is_partial_boundary:
        warnings.append("PARTIAL_PERIOD_COVERAGE")
    if has_intermediate_invalid_skipped:
        warnings.append("INTERMEDIATE_INVALID_SAMPLES_SKIPPED")
    if has_gap_intervals:
        warnings.append("PERIOD_CONTAINS_COMMUNICATION_GAPS")

    final_status: PeriodConsumptionStatus = (
        "partial"
        if (is_partial_boundary or has_intermediate_invalid_skipped)
        else "complete"
    )
    is_continuous_verified = (
        final_status == "complete"
        and not has_gap_intervals
        and not has_intermediate_invalid_skipped
    )

    if is_partial_boundary:
        diag_code = "OBSERVED_SPAN_PARTIAL"
        reason = (
            f"Computed observed-span consumption across {covered_seconds}s of "
            f"{window.expected_seconds}s requested window without prorating."
        )
    elif has_intermediate_invalid_skipped:
        diag_code = "INTERMEDIATE_INVALID_SAMPLES_SKIPPED"
        reason = (
            f"Computed consumption across bridged valid endpoints after excluding "
            f"{skipped_invalid_count} invalid intermediate sample(s)."
        )
    elif has_gap_intervals:
        diag_code = "PERIOD_CONTAINS_COMMUNICATION_GAPS"
        reason = (
            f"Computed consumption spans {len(gap_rows)} multi-hour communication "
            f"gap interval(s) ({gap_seconds_total}s unobserved; reset-free continuity unproven)."
        )
    else:
        diag_code = "PERIOD_CONSUMPTION_COMPLETE"
        reason = (
            f"Computed verified cumulative consumption across {len(computable_rows)} "
            "contiguous interval(s)."
        )

    job_ids = sorted(
        {
            int(r.ingestion_job_id)
            for r in intervals_in_span
            if r.ingestion_job_id is not None
        }
    )

    return MultiMeterPeriodConsumptionItem(
        meter_id=meter.meter_id,
        meter_name=meter.meter_name,
        meter_parameter_id=mp.id,
        unit_code=mp.target_unit_code,
        unit_symbol=unit_symbol,
        status=final_status,
        consumption_value=consumption_total,
        consumption_kwh=_kwh_compat_value(consumption_total, mp.target_unit_code),
        actual_start_utc=actual_start_utc,
        actual_end_utc=actual_end_utc,
        actual_start_local=actual_start_local,
        actual_end_local=actual_end_local,
        covered_seconds=covered_seconds,
        coverage_ratio=raw_ratio,
        latest_available_sample_utc=latest_sample_utc,
        expected_interval_seconds=mp.expected_interval_seconds,
        cadence_status=cadence_status,
        is_continuous_verified=is_continuous_verified,
        has_gap_intervals=has_gap_intervals,
        gap_interval_count=len(gap_rows),
        gap_seconds_total=gap_seconds_total,
        has_intermediate_invalid_skipped=has_intermediate_invalid_skipped,
        skipped_invalid_sample_count=skipped_invalid_count,
        unverified_skipped_seconds=unverified_skipped_seconds,
        unresolved_interval_count=len(unresolved_rows),
        computed_interval_count=len(computable_rows),
        interval_count=len(intervals_in_span),
        quality_warnings=warnings,
        diagnostic_code=diag_code,
        reason=reason,
        starting_sample_id=start_sample.id,
        ending_sample_id=end_sample.id,
        starting_observation_id=start_sample.winning_observation_id,
        ending_observation_id=end_sample.winning_observation_id,
        starting_reading_value=start_sample.normalized_value,
        ending_reading_value=end_sample.normalized_value,
        ingestion_job_ids=job_ids,
    )


def get_meter_period_consumption(
    db: Session,
    *,
    plant_id: str,
    meter_id: str,
    parameter_code: str,
    period_type: str,
    boundary_mode: str = "strict",
    reference_date_local: date | str | None = None,
    use_live_clock: bool = False,
    start_time_utc: datetime | str | None = None,
    end_time_utc: datetime | str | None = None,
) -> MeterPeriodConsumptionResult:
    """Calculate single-meter cumulative consumption from persisted intervals only.

    Enforces plant timezone (`Asia/Kolkata`), half-open calendar periods, explicit
    strict vs observed_span boundaries, fail-closed blocking on unknown resets,
    rollovers, negative deltas, or inconsistent interval chains, and zero
    proration/interpolation across gaps or partial windows.
    """
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_meter_id = _normalize_required_identifier(meter_id, "meter_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")
    if boundary_mode not in _SUPPORTED_BOUNDARY_MODES:
        raise MasterDataValidationError(
            f"Unsupported boundary_mode '{boundary_mode}'. Expected 'strict' or 'observed_span'."
        )
    mode_typed: BoundaryMode = boundary_mode  # type: ignore[assignment]

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        if parameter.value_semantics != "cumulative_register":
            raise MasterDataValidationError(
                f"Parameter '{parameter.parameter_code}' has value_semantics="
                f"'{parameter.value_semantics}', expected 'cumulative_register'."
            )

        meter = _validate_meters_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=[clean_meter_id],
        )[0]

        plant_tz = _resolve_plant_zone(plant.timezone)
        window = _resolve_period_window(
            plant_tz=plant_tz,
            period_type=period_type,
            reference_date_local=reference_date_local,
            use_live_clock=use_live_clock,
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
        )

        mp_row = db.execute(
            select(MeterParameter, EngineeringUnit.display_symbol)
            .join(
                EngineeringUnit,
                EngineeringUnit.unit_code == MeterParameter.target_unit_code,
            )
            .options(joinedload(MeterParameter.parameter))
            .where(
                MeterParameter.meter_id == meter.meter_id,
                MeterParameter.parameter_code == parameter.parameter_code,
            )
        ).first()
        if mp_row is None:
            raise MasterDataNotFoundError(
                f"Cumulative meter parameter configuration not found for plant "
                f"'{plant.plant_id}', meter '{meter.meter_id}', parameter "
                f"'{parameter.parameter_code}'."
            )
        mp, unit_symbol = mp_row
        if not mp.is_active:
            raise MasterDataValidationError(
                f"Meter parameter {mp.id} ({meter.meter_id}, {parameter.parameter_code}) "
                "is inactive."
            )
        if mp.reading_mode != "cumulative_register":
            raise MasterDataValidationError(
                f"Meter parameter {mp.id} has reading_mode='{mp.reading_mode}', "
                "expected 'cumulative_register'."
            )

        anchor_filters = _cumulative_anchor_filters(meter_parameter=mp)
        latest_raw = db.execute(
            select(func.max(NormalizedSampleModel.timestamp_utc)).where(*anchor_filters)
        ).scalar_one()
        latest_sample_utc = _restore_utc(latest_raw) if latest_raw is not None else None

        if mode_typed == "strict":
            start_sample = _find_strict_boundary_sample(
                db,
                anchor_filters=anchor_filters,
                target_utc=window.requested_start_utc,
                tolerance_seconds=mp.boundary_tolerance_seconds,
            )
            end_sample = _find_strict_boundary_sample(
                db,
                anchor_filters=anchor_filters,
                target_utc=window.requested_end_utc,
                tolerance_seconds=mp.boundary_tolerance_seconds,
            )
            if (
                start_sample is None
                or end_sample is None
                or _restore_utc(start_sample.timestamp_utc)
                >= _restore_utc(end_sample.timestamp_utc)
            ):
                unavailable_item = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=mp,
                    unit_code=mp.target_unit_code,
                    unit_symbol=str(unit_symbol),
                    latest_sample_utc=latest_sample_utc,
                    diagnostic_code="MISSING_BOUNDARY_READINGS",
                    reason=(
                        f"Strict boundary readings covering {window.requested_start_utc.isoformat()} "
                        f"and {window.requested_end_utc.isoformat()} were not found."
                    ),
                )
                return _to_single_meter_result(
                    unavailable_item,
                    plant_id=plant.plant_id,
                    plant_name=plant.plant_name,
                    plant_tz_name=plant.timezone,
                    parameter_code=parameter.parameter_code,
                    parameter_display_name=parameter.display_name,
                    window=window,
                    boundary_mode=mode_typed,
                )
        else:
            start_sample = (
                db.execute(
                    select(NormalizedSampleModel)
                    .where(
                        *anchor_filters,
                        NormalizedSampleModel.timestamp_utc >= window.requested_start_utc,
                        NormalizedSampleModel.timestamp_utc <= window.requested_end_utc,
                    )
                    .order_by(NormalizedSampleModel.timestamp_utc.asc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
            end_sample = (
                db.execute(
                    select(NormalizedSampleModel)
                    .where(
                        *anchor_filters,
                        NormalizedSampleModel.timestamp_utc >= window.requested_start_utc,
                        NormalizedSampleModel.timestamp_utc <= window.requested_end_utc,
                    )
                    .order_by(NormalizedSampleModel.timestamp_utc.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
            if (
                start_sample is None
                or end_sample is None
                or start_sample.id == end_sample.id
                or _restore_utc(start_sample.timestamp_utc)
                >= _restore_utc(end_sample.timestamp_utc)
            ):
                unavailable_item = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=mp,
                    unit_code=mp.target_unit_code,
                    unit_symbol=str(unit_symbol),
                    latest_sample_utc=latest_sample_utc,
                    diagnostic_code="INSUFFICIENT_OBSERVATIONS",
                    reason=(
                        "At least two valid baseline/closing readings inside the requested "
                        "window are required to compute observed-span consumption."
                    ),
                )
                return _to_single_meter_result(
                    unavailable_item,
                    plant_id=plant.plant_id,
                    plant_name=plant.plant_name,
                    plant_tz_name=plant.timezone,
                    parameter_code=parameter.parameter_code,
                    parameter_display_name=parameter.display_name,
                    window=window,
                    boundary_mode=mode_typed,
                )

        actual_start_utc = _restore_utc(start_sample.timestamp_utc)
        actual_end_utc = _restore_utc(end_sample.timestamp_utc)
        intervals_in_span = list(
            db.execute(
                select(CumulativeRegisterInterval)
                .where(
                    CumulativeRegisterInterval.meter_parameter_id == mp.id,
                    CumulativeRegisterInterval.interval_end_utc > actual_start_utc,
                    CumulativeRegisterInterval.interval_end_utc <= actual_end_utc,
                )
                .order_by(
                    CumulativeRegisterInterval.interval_end_utc.asc(),
                    CumulativeRegisterInterval.id.asc(),
                )
            )
            .scalars()
            .all()
        )
        evaluated = _evaluate_meter_period_from_intervals(
            meter=meter,
            mp=mp,
            unit_symbol=str(unit_symbol),
            plant_tz=plant_tz,
            window=window,
            latest_sample_utc=latest_sample_utc,
            start_sample=start_sample,
            end_sample=end_sample,
            intervals_in_span=intervals_in_span,
        )
        return _to_single_meter_result(
            evaluated,
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            plant_tz_name=plant.timezone,
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            window=window,
            boundary_mode=mode_typed,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Cumulative period consumption query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def _validate_multi_meter_ids_in_plant(
    db: Session,
    *,
    plant_id: str,
    meter_ids: Sequence[str] | None,
) -> list[Meter]:
    """Normalize, deduplicate, and deterministically validate explicit meter_ids."""
    if meter_ids is None:
        raise MasterDataValidationError(
            "Explicit meter_ids are required for cumulative multi-meter queries."
        )

    seen: set[str] = set()
    for raw_id in meter_ids:
        cleaned = _normalize_required_identifier(raw_id, "meter_id")
        seen.add(cleaned)

    if not seen:
        raise MasterDataValidationError(
            "meter_ids must contain at least one meter identifier."
        )

    sorted_ids = sorted(seen)
    if len(sorted_ids) > MAX_MULTI_METER_QUERY_COUNT:
        raise MasterDataValidationError(
            f"meter_ids cannot exceed {MAX_MULTI_METER_QUERY_COUNT} meters per query."
        )

    found = list(
        db.scalars(select(Meter).where(Meter.meter_id.in_(sorted_ids))).all()
    )
    by_id = {meter.meter_id: meter for meter in found}

    # Deterministic precedence: unknown meters (404) take priority over cross-plant (422).
    missing = [mid for mid in sorted_ids if mid not in by_id]
    if missing:
        raise MasterDataNotFoundError(f"Meter '{missing[0]}' was not found.")

    wrong_plant = [mid for mid in sorted_ids if by_id[mid].plant_id != plant_id]
    if wrong_plant:
        raise MasterDataValidationError(
            f"Meter '{wrong_plant[0]}' does not belong to plant '{plant_id}'."
        )

    return [by_id[mid] for mid in sorted_ids]


def _batched_anchor_filters(
    *,
    eligible_mps: Sequence[MeterParameter],
    parameter: MeasurementParameter,
) -> list[object]:
    """Build batched anchor predicates matching `_cumulative_anchor_filters`."""
    mp_ids = sorted(mp.id for mp in eligible_mps)
    filters: list[object] = [
        NormalizedSampleModel.meter_parameter_id.in_(mp_ids),
        NormalizedSampleModel.is_usable_for_official_kpi.is_(True),
        NormalizedSampleModel.quality_status == "valid",
        NormalizedSampleModel.is_conflicted.is_(False),
        NormalizedSampleModel.normalized_value.is_not(None),
        NormalizedSampleModel.normalized_value >= Decimal("0"),
    ]
    if parameter.min_valid_value is not None:
        filters.append(
            NormalizedSampleModel.normalized_value >= Decimal(parameter.min_valid_value)
        )
    if parameter.max_valid_value is not None:
        filters.append(
            NormalizedSampleModel.normalized_value <= Decimal(parameter.max_valid_value)
        )

    unique_units = {mp.target_unit_code for mp in eligible_mps}
    if len(unique_units) == 1:
        filters.append(NormalizedSampleModel.target_unit_code == next(iter(unique_units)))
    else:
        filters.append(
            or_(
                *[
                    and_(
                        NormalizedSampleModel.meter_parameter_id == mp.id,
                        NormalizedSampleModel.target_unit_code == mp.target_unit_code,
                    )
                    for mp in eligible_mps
                ]
            )
        )

    bounded_max = [mp for mp in eligible_mps if mp.register_max_value is not None]
    if bounded_max:
        bounded_ids = [mp.id for mp in bounded_max]
        filters.append(
            or_(
                NormalizedSampleModel.meter_parameter_id.notin_(bounded_ids),
                *[
                    and_(
                        NormalizedSampleModel.meter_parameter_id == mp.id,
                        NormalizedSampleModel.normalized_value
                        <= Decimal(mp.register_max_value),  # type: ignore[arg-type]
                    )
                    for mp in bounded_max
                ],
            )
        )
    return filters


def _fetch_batched_boundary_samples(
    db: Session,
    *,
    eligible_mps: Sequence[MeterParameter],
    anchor_filters: list[object],
    window: _ResolvedWindow,
    boundary_mode: BoundaryMode,
) -> dict[int, tuple[NormalizedSampleModel | None, NormalizedSampleModel | None]]:
    """Fetch opening/closing boundary samples across multiple MPs in O(1) queries."""
    resolved: dict[int, tuple[NormalizedSampleModel | None, NormalizedSampleModel | None]] = {
        mp.id: (None, None) for mp in eligible_mps
    }
    if not eligible_mps:
        return resolved

    if boundary_mode == "strict":
        exact_mps = [
            mp
            for mp in eligible_mps
            if mp.boundary_tolerance_seconds is None or mp.boundary_tolerance_seconds <= 0
        ]
        tol_mps = [
            mp
            for mp in eligible_mps
            if mp.boundary_tolerance_seconds is not None and mp.boundary_tolerance_seconds > 0
        ]
        if exact_mps:
            exact_ids = [mp.id for mp in exact_mps]
            exact_rows = list(
                db.scalars(
                    select(NormalizedSampleModel).where(
                        *anchor_filters,
                        NormalizedSampleModel.meter_parameter_id.in_(exact_ids),
                        NormalizedSampleModel.timestamp_utc.in_(
                            (window.requested_start_utc, window.requested_end_utc)
                        ),
                    )
                ).all()
            )
            by_mp_ts = {
                (row.meter_parameter_id, _restore_utc(row.timestamp_utc)): row
                for row in exact_rows
            }
            for mp in exact_mps:
                resolved[mp.id] = (
                    by_mp_ts.get((mp.id, window.requested_start_utc)),
                    by_mp_ts.get((mp.id, window.requested_end_utc)),
                )

        if tol_mps:
            max_tol = timedelta(
                seconds=max(
                    int(mp.boundary_tolerance_seconds)  # type: ignore[arg-type]
                    for mp in tol_mps
                )
            )
            tol_ids = [mp.id for mp in tol_mps]
            tol_rows = list(
                db.scalars(
                    select(NormalizedSampleModel)
                    .where(
                        *anchor_filters,
                        NormalizedSampleModel.meter_parameter_id.in_(tol_ids),
                        or_(
                            and_(
                                NormalizedSampleModel.timestamp_utc
                                >= window.requested_start_utc - max_tol,
                                NormalizedSampleModel.timestamp_utc
                                <= window.requested_start_utc + max_tol,
                            ),
                            and_(
                                NormalizedSampleModel.timestamp_utc
                                >= window.requested_end_utc - max_tol,
                                NormalizedSampleModel.timestamp_utc
                                <= window.requested_end_utc + max_tol,
                            ),
                        ),
                    )
                    .order_by(NormalizedSampleModel.timestamp_utc.asc())
                ).all()
            )
            rows_by_mp: dict[int, list[NormalizedSampleModel]] = defaultdict(list)
            for row in tol_rows:
                rows_by_mp[row.meter_parameter_id].append(row)

            for mp in tol_mps:
                tol_secs = float(mp.boundary_tolerance_seconds or 0)
                mp_rows = rows_by_mp.get(mp.id, [])
                start_candidates = [
                    r
                    for r in mp_rows
                    if abs((_restore_utc(r.timestamp_utc) - window.requested_start_utc).total_seconds())
                    <= tol_secs
                ]
                end_candidates = [
                    r
                    for r in mp_rows
                    if abs((_restore_utc(r.timestamp_utc) - window.requested_end_utc).total_seconds())
                    <= tol_secs
                ]
                best_start = (
                    min(
                        start_candidates,
                        key=lambda r: (
                            abs((_restore_utc(r.timestamp_utc) - window.requested_start_utc).total_seconds()),
                            _restore_utc(r.timestamp_utc),
                        ),
                    )
                    if start_candidates
                    else None
                )
                best_end = (
                    min(
                        end_candidates,
                        key=lambda r: (
                            abs((_restore_utc(r.timestamp_utc) - window.requested_end_utc).total_seconds()),
                            _restore_utc(r.timestamp_utc),
                        ),
                    )
                    if end_candidates
                    else None
                )
                resolved[mp.id] = (best_start, best_end)
        return resolved

    # observed_span: MIN/MAX aggregation + <= 2*N point lookup (no full-history scan).
    min_max_rows = db.execute(
        select(
            NormalizedSampleModel.meter_parameter_id,
            func.min(NormalizedSampleModel.timestamp_utc),
            func.max(NormalizedSampleModel.timestamp_utc),
        )
        .where(
            *anchor_filters,
            NormalizedSampleModel.timestamp_utc >= window.requested_start_utc,
            NormalizedSampleModel.timestamp_utc <= window.requested_end_utc,
        )
        .group_by(NormalizedSampleModel.meter_parameter_id)
    ).all()

    endpoints_by_mp: dict[int, tuple[datetime, datetime]] = {}
    endpoint_pairs: set[tuple[int, datetime]] = set()
    for mp_id_raw, min_ts_raw, max_ts_raw in min_max_rows:
        if min_ts_raw is None or max_ts_raw is None:
            continue
        min_ts = _restore_utc(min_ts_raw)
        max_ts = _restore_utc(max_ts_raw)
        if min_ts >= max_ts:
            continue
        mp_id = int(mp_id_raw)
        endpoints_by_mp[mp_id] = (min_ts, max_ts)
        endpoint_pairs.add((mp_id, min_ts))
        endpoint_pairs.add((mp_id, max_ts))

    if endpoint_pairs:
        fetched = list(
            db.scalars(
                select(NormalizedSampleModel).where(
                    tuple_(
                        NormalizedSampleModel.meter_parameter_id,
                        NormalizedSampleModel.timestamp_utc,
                    ).in_(sorted(endpoint_pairs))
                )
            ).all()
        )
        by_mp_ts = {
            (row.meter_parameter_id, _restore_utc(row.timestamp_utc)): row
            for row in fetched
        }
        for mp_id, (min_ts, max_ts) in endpoints_by_mp.items():
            resolved[mp_id] = (
                by_mp_ts.get((mp_id, min_ts)),
                by_mp_ts.get((mp_id, max_ts)),
            )

    return resolved


def get_multi_meter_period_consumption(
    db: Session,
    *,
    plant_id: str,
    parameter_code: str,
    meter_ids: Sequence[str] | None,
    period_type: str,
    boundary_mode: str = "strict",
    reference_date_local: date | str | None = None,
    use_live_clock: bool = False,
    start_time_utc: datetime | str | None = None,
    end_time_utc: datetime | str | None = None,
) -> MultiMeterPeriodConsumptionResult:
    """Calculate explicit multi-meter consumption without SLD-blocked plant totals."""
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")
    if boundary_mode not in _SUPPORTED_BOUNDARY_MODES:
        raise MasterDataValidationError(
            f"Unsupported boundary_mode '{boundary_mode}'. Expected 'strict' or 'observed_span'."
        )
    mode_typed: BoundaryMode = boundary_mode  # type: ignore[assignment]

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        if parameter.value_semantics != "cumulative_register":
            raise MasterDataValidationError(
                f"Parameter '{parameter.parameter_code}' has value_semantics="
                f"'{parameter.value_semantics}', expected 'cumulative_register'."
            )

        meters = _validate_multi_meter_ids_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=meter_ids,
        )
        requested_meter_ids = [meter.meter_id for meter in meters]

        plant_tz = _resolve_plant_zone(plant.timezone)
        window = _resolve_period_window(
            plant_tz=plant_tz,
            period_type=period_type,
            reference_date_local=reference_date_local,
            use_live_clock=use_live_clock,
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
        )

        # Query 4: batch load MeterParameter + EngineeringUnit metadata.
        mp_rows = db.execute(
            select(MeterParameter, EngineeringUnit.display_symbol)
            .join(
                EngineeringUnit,
                EngineeringUnit.unit_code == MeterParameter.target_unit_code,
            )
            .options(joinedload(MeterParameter.parameter))
            .where(
                MeterParameter.meter_id.in_(requested_meter_ids),
                MeterParameter.parameter_code == parameter.parameter_code,
            )
        ).all()
        mp_by_meter_id: dict[str, tuple[MeterParameter, str]] = {
            str(mp.meter_id): (mp, str(unit_symbol)) for mp, unit_symbol in mp_rows
        }

        items_by_meter_id: dict[str, MultiMeterPeriodConsumptionItem] = {}
        eligible_mps: list[MeterParameter] = []
        meter_by_mp_id: dict[int, Meter] = {}
        unit_symbol_by_mp_id: dict[int, str] = {}

        for meter in meters:
            mp_pair = mp_by_meter_id.get(meter.meter_id)
            mp = mp_pair[0] if mp_pair is not None else None
            unit_sym = mp_pair[1] if mp_pair is not None else None

            if not meter.is_active:
                items_by_meter_id[meter.meter_id] = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=mp,
                    unit_code=mp.target_unit_code if mp is not None else None,
                    unit_symbol=unit_sym,
                    latest_sample_utc=None,
                    diagnostic_code="METER_INACTIVE",
                    reason=f"Meter '{meter.meter_id}' is inactive.",
                )
            elif mp is None:
                items_by_meter_id[meter.meter_id] = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=None,
                    unit_code=None,
                    unit_symbol=None,
                    latest_sample_utc=None,
                    diagnostic_code="METER_PARAMETER_NOT_CONFIGURED",
                    reason=(
                        f"Meter '{meter.meter_id}' is not configured for cumulative "
                        f"parameter '{parameter.parameter_code}'."
                    ),
                )
            elif not mp.is_active:
                items_by_meter_id[meter.meter_id] = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=mp,
                    unit_code=mp.target_unit_code,
                    unit_symbol=unit_sym,
                    latest_sample_utc=None,
                    diagnostic_code="METER_PARAMETER_INACTIVE",
                    reason=(
                        f"Meter parameter {mp.id} ({meter.meter_id}, "
                        f"{parameter.parameter_code}) is inactive."
                    ),
                )
            elif mp.reading_mode != "cumulative_register":
                items_by_meter_id[meter.meter_id] = _build_unavailable_item(
                    meter_id=meter.meter_id,
                    meter_name=meter.meter_name,
                    mp=mp,
                    unit_code=mp.target_unit_code,
                    unit_symbol=unit_sym,
                    latest_sample_utc=None,
                    diagnostic_code="INVALID_METER_PARAMETER_MODE",
                    reason=(
                        f"Meter parameter {mp.id} has reading_mode='{mp.reading_mode}', "
                        "expected 'cumulative_register'."
                    ),
                )
            else:
                eligible_mps.append(mp)
                meter_by_mp_id[mp.id] = meter
                unit_symbol_by_mp_id[mp.id] = str(unit_sym)

        if eligible_mps:
            anchor_filters = _batched_anchor_filters(
                eligible_mps=eligible_mps,
                parameter=parameter,
            )

            # Query 5: batched latest sample timestamp per eligible MP.
            latest_rows = db.execute(
                select(
                    NormalizedSampleModel.meter_parameter_id,
                    func.max(NormalizedSampleModel.timestamp_utc),
                )
                .where(*anchor_filters)
                .group_by(NormalizedSampleModel.meter_parameter_id)
            ).all()
            latest_by_mp_id: dict[int, datetime] = {
                int(mp_id_raw): _restore_utc(ts_raw)
                for mp_id_raw, ts_raw in latest_rows
                if ts_raw is not None
            }

            # Query 6 (+7 in observed_span): batched boundary sample resolution.
            boundaries_by_mp_id = _fetch_batched_boundary_samples(
                db,
                eligible_mps=eligible_mps,
                anchor_filters=anchor_filters,
                window=window,
                boundary_mode=mode_typed,
            )

            resolved_mps: list[
                tuple[MeterParameter, NormalizedSampleModel, NormalizedSampleModel]
            ] = []
            span_to_mp_ids: dict[tuple[datetime, datetime], list[int]] = defaultdict(list)

            for mp in eligible_mps:
                meter = meter_by_mp_id[mp.id]
                unit_sym = unit_symbol_by_mp_id[mp.id]
                latest_ts = latest_by_mp_id.get(mp.id)
                start_sample, end_sample = boundaries_by_mp_id.get(mp.id, (None, None))

                if (
                    start_sample is None
                    or end_sample is None
                    or start_sample.id == end_sample.id
                    or _restore_utc(start_sample.timestamp_utc)
                    >= _restore_utc(end_sample.timestamp_utc)
                ):
                    if mode_typed == "strict":
                        diag_code = "MISSING_BOUNDARY_READINGS"
                        reason = (
                            f"Strict boundary readings covering {window.requested_start_utc.isoformat()} "
                            f"and {window.requested_end_utc.isoformat()} were not found."
                        )
                    else:
                        diag_code = "INSUFFICIENT_OBSERVATIONS"
                        reason = (
                            "At least two valid baseline/closing readings inside the requested "
                            "window are required to compute observed-span consumption."
                        )
                    items_by_meter_id[meter.meter_id] = _build_unavailable_item(
                        meter_id=meter.meter_id,
                        meter_name=meter.meter_name,
                        mp=mp,
                        unit_code=mp.target_unit_code,
                        unit_symbol=unit_sym,
                        latest_sample_utc=latest_ts,
                        diagnostic_code=diag_code,
                        reason=reason,
                    )
                else:
                    actual_start = _restore_utc(start_sample.timestamp_utc)
                    actual_end = _restore_utc(end_sample.timestamp_utc)
                    resolved_mps.append((mp, start_sample, end_sample))
                    span_to_mp_ids[(actual_start, actual_end)].append(mp.id)

            # Query 7/8: batched bounded interval scan scoped by resolved per-MP spans.
            intervals_by_mp_id: dict[int, list[CumulativeRegisterInterval]] = defaultdict(list)
            if span_to_mp_ids:
                span_clauses = [
                    and_(
                        CumulativeRegisterInterval.meter_parameter_id.in_(sorted(mp_ids)),
                        CumulativeRegisterInterval.interval_end_utc > span_start,
                        CumulativeRegisterInterval.interval_end_utc <= span_end,
                    )
                    for (span_start, span_end), mp_ids in span_to_mp_ids.items()
                ]
                interval_rows = list(
                    db.scalars(
                        select(CumulativeRegisterInterval)
                        .where(or_(*span_clauses))
                        .order_by(
                            CumulativeRegisterInterval.meter_parameter_id.asc(),
                            CumulativeRegisterInterval.interval_end_utc.asc(),
                            CumulativeRegisterInterval.id.asc(),
                        )
                        .limit(MAX_MULTI_METER_INTERVAL_SCAN_ROWS + 1)
                    ).all()
                )
                if len(interval_rows) > MAX_MULTI_METER_INTERVAL_SCAN_ROWS:
                    raise MasterDataValidationError(
                        f"Requested multi-meter window exceeds maximum interval scan limit of "
                        f"{MAX_MULTI_METER_INTERVAL_SCAN_ROWS} rows; narrow the time range or "
                        "select fewer meters."
                    )
                for row in interval_rows:
                    intervals_by_mp_id[row.meter_parameter_id].append(row)

            for mp, start_sample, end_sample in resolved_mps:
                meter = meter_by_mp_id[mp.id]
                items_by_meter_id[meter.meter_id] = _evaluate_meter_period_from_intervals(
                    meter=meter,
                    mp=mp,
                    unit_symbol=unit_symbol_by_mp_id[mp.id],
                    plant_tz=plant_tz,
                    window=window,
                    latest_sample_utc=latest_by_mp_id.get(mp.id),
                    start_sample=start_sample,
                    end_sample=end_sample,
                    intervals_in_span=intervals_by_mp_id.get(mp.id, []),
                )

        ordered_items = [items_by_meter_id[mid] for mid in requested_meter_ids]
        complete_count = sum(1 for i in ordered_items if i.status == "complete")
        partial_count = sum(1 for i in ordered_items if i.status == "partial")
        unavailable_count = sum(1 for i in ordered_items if i.status == "unavailable")

        unit_codes_present = {
            i.unit_code for i in ordered_items if i.unit_code is not None
        }
        has_unit_mismatch = len(unit_codes_present) > 1
        uniform_unit_code: str | None = (
            next(iter(unit_codes_present)) if len(unit_codes_present) == 1 else None
        )
        uniform_unit_symbol: str | None = (
            next(
                (
                    i.unit_symbol
                    for i in ordered_items
                    if i.unit_code == uniform_unit_code and i.unit_symbol is not None
                ),
                uniform_unit_code,
            )
            if uniform_unit_code is not None
            else None
        )

        if (
            unavailable_count > 0
            or has_unit_mismatch
            or any(i.consumption_value is None for i in ordered_items)
        ):
            selected_total_value: Decimal | None = None
            selected_total_status: PeriodConsumptionStatus = "unavailable"
            selected_is_continuous = False
        elif partial_count > 0:
            selected_total_value = sum(
                (i.consumption_value for i in ordered_items if i.consumption_value is not None),
                Decimal("0"),
            ).quantize(_EIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)
            selected_total_status = "partial"
            selected_is_continuous = False
        else:
            selected_total_value = sum(
                (i.consumption_value for i in ordered_items if i.consumption_value is not None),
                Decimal("0"),
            ).quantize(_EIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)
            selected_total_status = "complete"
            selected_is_continuous = all(
                i.is_continuous_verified for i in ordered_items
            )

        selected_total_kwh = _kwh_compat_value(selected_total_value, uniform_unit_code)

        selected_has_gaps = any(i.has_gap_intervals for i in ordered_items)
        combined_warnings: list[str] = ["UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION"]
        for code in (
            "EXPECTED_INTERVAL_UNCONFIGURED",
            "NON_UNIFORM_INTERVAL_DURATION",
            "PARTIAL_PERIOD_COVERAGE",
            "INTERMEDIATE_INVALID_SAMPLES_SKIPPED",
            "PERIOD_CONTAINS_COMMUNICATION_GAPS",
        ):
            if any(code in i.quality_warnings for i in ordered_items):
                combined_warnings.append(code)
        if has_unit_mismatch:
            combined_warnings.append("UNIT_MISMATCH_ACROSS_SELECTED_METERS")

        return MultiMeterPeriodConsumptionResult(
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            timezone=plant.timezone,
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            unit_code=uniform_unit_code,
            unit_symbol=uniform_unit_symbol,
            period_type=window.period_type,
            boundary_mode=mode_typed,
            period_anchor_source=window.anchor_source,
            reference_date_local=window.reference_date_local,
            requested_start_utc=window.requested_start_utc,
            requested_end_utc=window.requested_end_utc,
            requested_start_local=window.requested_start_local,
            requested_end_local=window.requested_end_local,
            expected_seconds=window.expected_seconds,
            requested_meter_ids=requested_meter_ids,
            plant_total_value=None,
            plant_total_kwh=None,
            plant_total_status="blocked_pending_sld",
            plant_total_reason=_PLANT_TOTAL_BLOCKED_REASON,
            selected_meters_total_value=selected_total_value,
            selected_meters_total_kwh=selected_total_kwh,
            selected_meters_total_status=selected_total_status,
            selected_meters_is_continuous_verified=selected_is_continuous,
            selected_meters_has_gap_intervals=selected_has_gaps,
            selected_meters_hierarchy_verified=False,
            selected_meters_quality_warnings=combined_warnings,
            selected_meters_total_note=_SELECTED_TOTAL_NOTE,
            requested_meter_count=len(ordered_items),
            complete_count=complete_count,
            partial_count=partial_count,
            unavailable_count=unavailable_count,
            meters=ordered_items,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Multi-meter cumulative consumption query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def _encode_ledger_cursor(end_utc: datetime, row_id: int) -> str:
    payload = {
        "v": 1,
        "end_utc": _restore_utc(end_utc).isoformat(),
        "id": row_id,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_ledger_cursor(raw_cursor: str) -> tuple[datetime, int]:
    if not isinstance(raw_cursor, str) or not raw_cursor.strip():
        raise MasterDataValidationError("Pagination cursor must not be blank.")
    text_val = raw_cursor.strip()
    padding = "=" * (-len(text_val) % 4)
    try:
        decoded = base64.urlsafe_b64decode(text_val + padding).decode("utf-8")
        obj = json.loads(decoded)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.") from exc

    if not isinstance(obj, dict) or obj.get("v") != 1:
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.")
    row_id = obj.get("id")
    end_raw = obj.get("end_utc")
    if isinstance(row_id, bool) or not isinstance(row_id, int) or row_id <= 0:
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.")
    if not isinstance(end_raw, str):
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.")
    try:
        parsed_end = datetime.fromisoformat(end_raw)
    except ValueError as exc:
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.") from exc
    if parsed_end.tzinfo is None or parsed_end.utcoffset() is None:
        raise MasterDataValidationError("Invalid cumulative interval pagination cursor.")
    return parsed_end.astimezone(timezone.utc), row_id


def _classify_ledger_row(
    row: CumulativeRegisterInterval,
    *,
    expected_interval_seconds: int | None,
    reset_policy: str,
) -> tuple[IntervalClassification, int | None, bool, bool]:
    """Return `(classification, duration_seconds, usable_period_total, usable_rate_kpi)`."""
    duration_seconds: int | None = None
    if row.interval_start_utc is not None:
        duration_seconds = int(
            (
                _restore_utc(row.interval_end_utc)
                - _restore_utc(row.interval_start_utc)
            ).total_seconds()
        )

    status_val = row.calculation_status
    if status_val == "no_baseline":
        return "no_baseline", duration_seconds, False, False
    if status_val == "unresolved":
        return "unresolved", duration_seconds, False, False
    if status_val == "gap_computed":
        return "long_gap", duration_seconds, True, False
    if status_val == "reset_computed":
        return "reset_computed", duration_seconds, (reset_policy != "flag_unavailable"), False
    if status_val == "rollover_computed":
        return "rollover_computed", duration_seconds, False, False

    # status_val == "computed"
    if expected_interval_seconds is None or expected_interval_seconds <= 0:
        return "duration_unverified", duration_seconds, True, False
    if duration_seconds == expected_interval_seconds:
        return "standard", duration_seconds, True, True
    if duration_seconds is not None and duration_seconds < expected_interval_seconds:
        return "partial_short", duration_seconds, True, False
    return "extended_span", duration_seconds, True, False


def get_cumulative_intervals(
    db: Session,
    *,
    plant_id: str,
    meter_id: str,
    parameter_code: str,
    start_time_utc: datetime | str,
    end_time_utc: datetime | str,
    calculation_statuses: Sequence[str] | None = None,
    standard_intervals_only: bool = False,
    cursor: str | None = None,
    limit: int = DEFAULT_TELEMETRY_QUERY_LIMIT,
) -> CumulativeIntervalLedgerResult:
    """Return keyset-paginated persisted cumulative intervals for one meter and parameter."""
    clean_plant_id = _normalize_required_identifier(plant_id, "plant_id")
    clean_meter_id = _normalize_required_identifier(meter_id, "meter_id")
    clean_param_code = _normalize_required_identifier(parameter_code, "parameter_code")
    start_dt, end_dt = _validate_time_window(start_time_utc, end_time_utc)
    validated_limit = _validate_limit(limit)

    validated_statuses: list[CumulativeCalculationStatus] | None = None
    if calculation_statuses is not None:
        cleaned_statuses: list[str] = []
        seen_statuses: set[str] = set()
        for raw_status in calculation_statuses:
            if not isinstance(raw_status, str) or not raw_status.strip():
                raise MasterDataValidationError(
                    "calculation_statuses must not contain blank values."
                )
            st = raw_status.strip()
            if st not in _SUPPORTED_CALCULATION_STATUSES:
                raise MasterDataValidationError(
                    f"Unsupported calculation_status '{st}'. Expected one of "
                    f"{sorted(_SUPPORTED_CALCULATION_STATUSES)}."
                )
            if st not in seen_statuses:
                seen_statuses.add(st)
                cleaned_statuses.append(st)
        if not cleaned_statuses:
            raise MasterDataValidationError(
                "calculation_statuses must not be empty when specified."
            )
        validated_statuses = sorted(cleaned_statuses)  # type: ignore[assignment]

    cursor_bounds: tuple[datetime, int] | None = None
    if cursor is not None:
        cursor_end_utc, cursor_id = _decode_ledger_cursor(cursor)
        if cursor_end_utc < start_dt or cursor_end_utc >= end_dt:
            raise MasterDataValidationError(
                "Pagination cursor timestamp falls outside [start_time_utc, end_time_utc)."
            )
        cursor_bounds = (cursor_end_utc, cursor_id)

    try:
        plant, parameter = _validate_plant_and_parameter(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_param_code,
        )
        if parameter.value_semantics != "cumulative_register":
            raise MasterDataValidationError(
                f"Parameter '{parameter.parameter_code}' has value_semantics="
                f"'{parameter.value_semantics}', expected 'cumulative_register'."
            )

        meter = _validate_meters_in_plant(
            db,
            plant_id=clean_plant_id,
            meter_ids=[clean_meter_id],
        )[0]

        mp_row = db.execute(
            select(MeterParameter, EngineeringUnit.display_symbol)
            .join(
                EngineeringUnit,
                EngineeringUnit.unit_code == MeterParameter.target_unit_code,
            )
            .where(
                MeterParameter.meter_id == meter.meter_id,
                MeterParameter.parameter_code == parameter.parameter_code,
            )
        ).first()
        if mp_row is None:
            raise MasterDataNotFoundError(
                f"Cumulative meter parameter configuration not found for plant "
                f"'{plant.plant_id}', meter '{meter.meter_id}', parameter "
                f"'{parameter.parameter_code}'."
            )
        mp, unit_symbol = mp_row
        if not mp.is_active:
            raise MasterDataValidationError(
                f"Meter parameter {mp.id} ({meter.meter_id}, {parameter.parameter_code}) "
                "is inactive."
            )
        if mp.reading_mode != "cumulative_register":
            raise MasterDataValidationError(
                f"Meter parameter {mp.id} has reading_mode='{mp.reading_mode}', "
                "expected 'cumulative_register'."
            )

        expected_secs = mp.expected_interval_seconds
        cadence_supported = expected_secs is not None and expected_secs > 0
        cadence_status: CadenceStatus = "configured" if cadence_supported else "unconfigured"

        if standard_intervals_only and not cadence_supported:
            raise MasterDataValidationError(
                "EXPECTED_INTERVAL_UNCONFIGURED: standard_intervals_only=true is "
                "unsupported because expected_interval_seconds is not configured (NULL) "
                f"for meter '{meter.meter_id}' parameter '{parameter.parameter_code}'."
            )

        base_filters: list[object] = [
            CumulativeRegisterInterval.meter_parameter_id == mp.id,
            CumulativeRegisterInterval.interval_end_utc >= start_dt,
            CumulativeRegisterInterval.interval_end_utc < end_dt,
        ]
        if validated_statuses is not None:
            base_filters.append(
                CumulativeRegisterInterval.calculation_status.in_(validated_statuses)
            )
        if standard_intervals_only:
            base_filters.append(CumulativeRegisterInterval.calculation_status == "computed")
            base_filters.append(CumulativeRegisterInterval.interval_start_utc.is_not(None))

        dialect_name = db.get_bind().dialect.name
        matched_rows: list[CumulativeRegisterInterval] = []
        if not standard_intervals_only or dialect_name == "postgresql":
            stmt = select(CumulativeRegisterInterval).where(*base_filters)
            if standard_intervals_only and expected_secs is not None:
                stmt = stmt.where(
                    func.extract(
                        "epoch",
                        CumulativeRegisterInterval.interval_end_utc
                        - CumulativeRegisterInterval.interval_start_utc,
                    )
                    == expected_secs
                )
            if cursor_bounds is not None:
                c_end, c_id = cursor_bounds
                stmt = stmt.where(
                    or_(
                        CumulativeRegisterInterval.interval_end_utc > c_end,
                        and_(
                            CumulativeRegisterInterval.interval_end_utc == c_end,
                            CumulativeRegisterInterval.id > c_id,
                        ),
                    )
                )
            matched_rows = list(
                db.scalars(
                    stmt.order_by(
                        CumulativeRegisterInterval.interval_end_utc.asc(),
                        CumulativeRegisterInterval.id.asc(),
                    ).limit(validated_limit + 1)
                ).all()
            )
        else:
            # Cross-dialect keyset scan loop for exact duration check on SQLite.
            scan_cursor = cursor_bounds
            chunk_size = min(max((validated_limit + 1) * 2, 250), 2000)
            while len(matched_rows) <= validated_limit:
                stmt = select(CumulativeRegisterInterval).where(*base_filters)
                if scan_cursor is not None:
                    c_end, c_id = scan_cursor
                    stmt = stmt.where(
                        or_(
                            CumulativeRegisterInterval.interval_end_utc > c_end,
                            and_(
                                CumulativeRegisterInterval.interval_end_utc == c_end,
                                CumulativeRegisterInterval.id > c_id,
                            ),
                        )
                    )
                chunk = list(
                    db.scalars(
                        stmt.order_by(
                            CumulativeRegisterInterval.interval_end_utc.asc(),
                            CumulativeRegisterInterval.id.asc(),
                        ).limit(chunk_size)
                    ).all()
                )
                if not chunk:
                    break
                for row in chunk:
                    if row.interval_start_utc is not None:
                        dur = int(
                            (
                                _restore_utc(row.interval_end_utc)
                                - _restore_utc(row.interval_start_utc)
                            ).total_seconds()
                        )
                        if dur == expected_secs:
                            matched_rows.append(row)
                            if len(matched_rows) > validated_limit:
                                break
                if len(chunk) < chunk_size or len(matched_rows) > validated_limit:
                    break
                last_chunk_row = chunk[-1]
                scan_cursor = (
                    _restore_utc(last_chunk_row.interval_end_utc),
                    last_chunk_row.id,
                )

        has_more = len(matched_rows) > validated_limit
        page_rows = matched_rows[:validated_limit]
        next_cursor = (
            _encode_ledger_cursor(
                _restore_utc(page_rows[-1].interval_end_utc),
                page_rows[-1].id,
            )
            if has_more and page_rows
            else None
        )

        items: list[CumulativeIntervalLedgerItem] = []
        observed_durations: set[int] = set()
        computed_durations: set[int] = set()
        peak_delta: Decimal | None = None
        peak_end_utc: datetime | None = None
        has_gaps = False
        has_skipped_invalid = False

        for row in page_rows:
            classification, duration_secs, usable_total, usable_rate = _classify_ledger_row(
                row,
                expected_interval_seconds=expected_secs,
                reset_policy=mp.reset_policy,
            )
            end_utc = _restore_utc(row.interval_end_utc)
            start_utc = (
                _restore_utc(row.interval_start_utc)
                if row.interval_start_utc is not None
                else None
            )
            if duration_secs is not None:
                observed_durations.add(duration_secs)
                if row.calculation_status == "computed":
                    computed_durations.add(duration_secs)
            if row.calculation_status == "gap_computed":
                has_gaps = True
            flags = list(row.diagnostic_flags or [])
            if "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in flags or (
                row.calculation_status == "unresolved"
                and row.diagnostic_code in _SKIPPED_INVALID_CODES
            ):
                has_skipped_invalid = True

            if usable_rate and row.consumption_delta is not None:
                delta_val = Decimal(row.consumption_delta)
                if peak_delta is None or delta_val > peak_delta:
                    peak_delta = delta_val
                    peak_end_utc = end_utc

            items.append(
                CumulativeIntervalLedgerItem(
                    interval_id=row.id,
                    meter_id=meter.meter_id,
                    meter_parameter_id=mp.id,
                    parameter_code=parameter.parameter_code,
                    interval_start_utc=start_utc,
                    interval_end_utc=end_utc,
                    duration_seconds=duration_secs,
                    previous_value=row.previous_value,
                    current_value=row.current_value,
                    consumption_delta=row.consumption_delta,
                    unit_code=row.unit_code,
                    unit_symbol=str(unit_symbol),
                    calculation_status=row.calculation_status,  # type: ignore[arg-type]
                    interval_classification=classification,
                    diagnostic_code=row.diagnostic_code,  # type: ignore[arg-type]
                    diagnostic_flags=flags,
                    reset_applied=row.reset_applied,
                    rollover_applied=row.rollover_applied,
                    is_usable_for_period_total=usable_total,
                    is_usable_for_rate_kpi=usable_rate,
                    previous_sample_id=row.previous_sample_id,
                    current_sample_id=row.current_sample_id,
                    previous_observation_id=row.previous_observation_id,
                    current_observation_id=row.current_observation_id,
                    ingestion_job_id=row.ingestion_job_id,
                    reason=row.reason,
                )
            )

        warnings: list[str] = []
        if not cadence_supported:
            warnings.append("EXPECTED_INTERVAL_UNCONFIGURED")
        if len(computed_durations) > 1 or (
            cadence_supported
            and expected_secs is not None
            and any(d < expected_secs for d in computed_durations)
        ):
            warnings.append("NON_UNIFORM_INTERVAL_DURATION")
        if has_gaps:
            warnings.append("PERIOD_CONTAINS_COMMUNICATION_GAPS")
        if has_skipped_invalid:
            warnings.append("INTERMEDIATE_INVALID_SAMPLES_SKIPPED")

        return CumulativeIntervalLedgerResult(
            plant_id=plant.plant_id,
            plant_name=plant.plant_name,
            timezone=plant.timezone,
            meter_id=meter.meter_id,
            meter_name=meter.meter_name,
            meter_parameter_id=mp.id,
            parameter_code=parameter.parameter_code,
            parameter_display_name=parameter.display_name,
            unit_code=mp.target_unit_code,
            unit_symbol=str(unit_symbol),
            start_time_utc=start_dt,
            end_time_utc=end_dt,
            expected_interval_seconds=expected_secs,
            cadence_status=cadence_status,
            standard_interval_filtering_supported=cadence_supported,
            observed_durations_seconds=sorted(observed_durations),
            standard_intervals_only=standard_intervals_only,
            calculation_statuses=validated_statuses,
            pagination_mode="keyset_cursor",
            limit=validated_limit,
            returned_count=len(items),
            has_more=has_more,
            next_cursor=next_cursor,
            quality_warnings=warnings,
            peak_standard_interval_delta=peak_delta if cadence_supported else None,
            peak_standard_interval_end_utc=peak_end_utc if cadence_supported else None,
            intervals=items,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Cumulative interval ledger query failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc
