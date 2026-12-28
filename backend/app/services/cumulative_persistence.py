"""Database-backed cumulative interval calculation and idempotent persistence.

Reuses `compute_cumulative_consumption` from `app.services.cumulative_register`
and persists derived rows into the existing `cumulative_register_intervals` table
(Alembic revision `0006_telemetry_persistence`).
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.meter import MeterParameter
from app.models.telemetry_persistence import (
    CumulativeRegisterInterval,
    NormalizedTelemetrySample as NormalizedSampleModel,
)
from app.schemas.cumulative_consumption import (
    CumulativeDeltaPolicy,
    CumulativeIntervalConsumption,
    CumulativeIntervalPersistenceResult,
    MultiMeterCumulativePersistenceResult,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.cumulative_register import (
    _to_utc,
    compute_cumulative_consumption,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)


logger = logging.getLogger("app.services.cumulative_persistence")

DEFAULT_CUMULATIVE_INTERVAL_POLICY = CumulativeDeltaPolicy(max_gap_seconds=3600)


def _decimals_equal(left: Decimal | None, right: Decimal | None) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return Decimal(left) == Decimal(right)


def _datetimes_equal(left: datetime | None, right: datetime | None) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return _to_utc(left) == _to_utc(right)


def _orm_sample_to_schema(
    row: NormalizedSampleModel,
    *,
    meter_id: str,
    parameter_code: str,
) -> NormalizedTelemetrySample:
    flags = list(row.validation_flags or [])
    if row.is_conflicted and "CONFLICTED_CANONICAL_SAMPLE" not in flags:
        flags.append("CONFLICTED_CANONICAL_SAMPLE")
    if (
        not row.is_usable_for_official_kpi
        and row.quality_status == "valid"
        and not row.is_conflicted
        and "NON_KPI_USABLE_SAMPLE" not in flags
    ):
        flags.append("NON_KPI_USABLE_SAMPLE")

    return NormalizedTelemetrySample(
        meter_id=meter_id,
        parameter_code=parameter_code,
        raw_value=row.raw_value,
        raw_unit_code=row.raw_unit_code,
        normalized_value=row.normalized_value,
        target_unit_code=row.target_unit_code,
        timestamp_utc=_to_utc(row.timestamp_utc),
        quality_status=row.quality_status,  # type: ignore[arg-type]
        validation_flags=flags,
        source_id=row.source_id,
        mapping_id=row.mapping_id,
    )


def _lock_cumulative_meter_parameters(
    db: Session,
    meter_parameter_ids: Sequence[int],
) -> dict[int, MeterParameter]:
    unique_ids = sorted(set(meter_parameter_ids))
    if not unique_ids:
        return {}
    stmt = (
        select(MeterParameter)
        .where(MeterParameter.id.in_(unique_ids))
        .order_by(MeterParameter.id.asc())
        .with_for_update()
    )
    rows = db.execute(stmt).scalars().all()
    by_id = {row.id: row for row in rows}
    missing = [mp_id for mp_id in unique_ids if mp_id not in by_id]
    if missing:
        raise MasterDataNotFoundError(
            f"Unknown meter_parameter_id(s): {missing}."
        )
    return by_id


def _cumulative_anchor_filters(
    *,
    meter_parameter: MeterParameter,
) -> list[object]:
    """SQL predicates matching `_check_counter_validity` for valid baseline anchors."""
    filters: list[object] = [
        NormalizedSampleModel.meter_parameter_id == meter_parameter.id,
        NormalizedSampleModel.is_usable_for_official_kpi.is_(True),
        NormalizedSampleModel.quality_status == "valid",
        NormalizedSampleModel.is_conflicted.is_(False),
        NormalizedSampleModel.normalized_value.is_not(None),
        NormalizedSampleModel.normalized_value >= Decimal("0"),
        NormalizedSampleModel.target_unit_code == meter_parameter.target_unit_code,
    ]
    if meter_parameter.register_max_value is not None:
        filters.append(
            NormalizedSampleModel.normalized_value
            <= Decimal(meter_parameter.register_max_value)
        )
    param_bounds = meter_parameter.parameter
    if param_bounds is not None:
        if param_bounds.min_valid_value is not None:
            filters.append(
                NormalizedSampleModel.normalized_value
                >= Decimal(param_bounds.min_valid_value)
            )
        if param_bounds.max_valid_value is not None:
            filters.append(
                NormalizedSampleModel.normalized_value
                <= Decimal(param_bounds.max_valid_value)
            )
    return filters


def _load_window_samples_with_anchors(
    db: Session,
    *,
    meter_parameter: MeterParameter,
    start_time_utc: datetime | None,
    end_time_utc: datetime | None,
) -> tuple[datetime | None, list[NormalizedSampleModel]]:
    """Load canonical samples needed to compute intervals over `[start_time_utc, end_time_utc]`.

    Uses strictly valid cumulative-eligible samples before `start_time_utc` as the prior
    baseline anchor (invalid, negative, out-of-bounds, or conflicted samples can never act
    as baselines), and extends through the first valid cumulative-eligible sample after
    `end_time_utc` so any backfill or update recalculates its immediate downstream interval cleanly.
    """
    anchor_filters = _cumulative_anchor_filters(meter_parameter=meter_parameter)

    baseline_ts: datetime | None = None
    lower_bound_ts: datetime | None = None
    if start_time_utc is not None:
        start_utc = _to_utc(start_time_utc)
        baseline_row = (
            db.execute(
                select(NormalizedSampleModel)
                .where(
                    *anchor_filters,
                    NormalizedSampleModel.timestamp_utc < start_utc,
                )
                .order_by(NormalizedSampleModel.timestamp_utc.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if baseline_row is not None:
            baseline_ts = _to_utc(baseline_row.timestamp_utc)
            lower_bound_ts = baseline_ts

    upper_bound_ts: datetime | None = None
    if end_time_utc is not None:
        end_utc = _to_utc(end_time_utc)
        downstream_row = (
            db.execute(
                select(NormalizedSampleModel)
                .where(
                    *anchor_filters,
                    NormalizedSampleModel.timestamp_utc > end_utc,
                )
                .order_by(NormalizedSampleModel.timestamp_utc.asc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if downstream_row is not None:
            upper_bound_ts = _to_utc(downstream_row.timestamp_utc)

    stmt = select(NormalizedSampleModel).where(
        NormalizedSampleModel.meter_parameter_id == meter_parameter.id
    )
    if lower_bound_ts is not None:
        stmt = stmt.where(NormalizedSampleModel.timestamp_utc >= lower_bound_ts)
    if upper_bound_ts is not None:
        stmt = stmt.where(NormalizedSampleModel.timestamp_utc <= upper_bound_ts)
    stmt = stmt.order_by(NormalizedSampleModel.timestamp_utc.asc())

    rows = list(db.execute(stmt).scalars().all())
    return baseline_ts, rows


def _interval_matches_existing(
    existing: CumulativeRegisterInterval,
    *,
    interval: CumulativeIntervalConsumption,
    prev_sample_id: int | None,
    curr_sample_id: int | None,
    prev_obs_id: int | None,
    curr_obs_id: int | None,
) -> bool:
    return (
        existing.previous_sample_id == prev_sample_id
        and existing.current_sample_id == curr_sample_id
        and existing.previous_observation_id == prev_obs_id
        and existing.current_observation_id == curr_obs_id
        and _datetimes_equal(existing.interval_start_utc, interval.interval_start_utc)
        and _decimals_equal(existing.previous_value, interval.previous_value)
        and _decimals_equal(existing.current_value, interval.current_value)
        and _decimals_equal(existing.consumption_delta, interval.consumption_delta)
        and existing.unit_code == interval.unit_code
        and existing.calculation_status == interval.calculation_status
        and existing.diagnostic_code == interval.diagnostic_code
        and list(existing.diagnostic_flags or []) == list(interval.diagnostic_flags)
        and bool(existing.reset_applied) == bool(interval.reset_applied)
        and bool(existing.rollover_applied) == bool(interval.rollover_applied)
        and existing.reason == interval.reason
    )


def sync_cumulative_intervals_for_meter_parameter_in_transaction(
    db: Session,
    *,
    meter_parameter: MeterParameter,
    start_time_utc: datetime | None = None,
    end_time_utc: datetime | None = None,
    ingestion_job_id: int | None = None,
    policy: CumulativeDeltaPolicy | None = None,
    dry_run: bool = False,
) -> CumulativeIntervalPersistenceResult:
    """Compute and idempotently upsert cumulative intervals inside caller TX.

    Does NOT call `commit()` or `rollback()`. Caller should lock `meter_parameter`
    in sorted order via `FOR UPDATE` when concurrent writes may overlap.
    """
    if meter_parameter.reading_mode != "cumulative_register":
        raise MasterDataValidationError(
            f"Meter parameter {meter_parameter.id} ({meter_parameter.parameter_code}) "
            f"has reading_mode='{meter_parameter.reading_mode}', expected 'cumulative_register'."
        )

    active_policy = policy or DEFAULT_CUMULATIVE_INTERVAL_POLICY
    baseline_ts, orm_rows = _load_window_samples_with_anchors(
        db,
        meter_parameter=meter_parameter,
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
    )

    if not orm_rows:
        return CumulativeIntervalPersistenceResult(
            meter_id=meter_parameter.meter_id,
            meter_parameter_id=meter_parameter.id,
            parameter_code=meter_parameter.parameter_code,
            unit_code=meter_parameter.target_unit_code,
            dry_run=dry_run,
        )

    sample_by_ts: dict[datetime, NormalizedSampleModel] = {
        _to_utc(row.timestamp_utc): row for row in orm_rows
    }
    schema_samples = [
        _orm_sample_to_schema(
            row,
            meter_id=meter_parameter.meter_id,
            parameter_code=meter_parameter.parameter_code,
        )
        for row in orm_rows
    ]

    calc_result = compute_cumulative_consumption(
        schema_samples,
        meter_parameter=meter_parameter,
        bounds=meter_parameter.parameter,
        policy=active_policy,
    )

    start_filter = _to_utc(start_time_utc) if start_time_utc is not None else None
    target_intervals: list[CumulativeIntervalConsumption] = []
    for interval in calc_result.intervals:
        interval_end = _to_utc(interval.interval_end_utc)
        if baseline_ts is not None and interval_end <= baseline_ts:
            continue
        if (
            baseline_ts is None
            and start_filter is not None
            and interval_end < start_filter
        ):
            continue
        target_intervals.append(interval)

    if not target_intervals:
        return CumulativeIntervalPersistenceResult(
            meter_id=meter_parameter.meter_id,
            meter_parameter_id=meter_parameter.id,
            parameter_code=meter_parameter.parameter_code,
            unit_code=meter_parameter.target_unit_code,
            dry_run=dry_run,
        )

    target_ends = sorted({_to_utc(item.interval_end_utc) for item in target_intervals})
    existing_rows = (
        db.execute(
            select(CumulativeRegisterInterval).where(
                CumulativeRegisterInterval.meter_parameter_id == meter_parameter.id,
                CumulativeRegisterInterval.interval_end_utc.in_(target_ends),
            )
        )
        .scalars()
        .all()
    )
    existing_by_end: dict[datetime, CumulativeRegisterInterval] = {
        _to_utc(row.interval_end_utc): row for row in existing_rows
    }

    inserted = 0
    updated = 0
    unchanged = 0
    status_counts: dict[str, int] = defaultdict(int)
    diagnostic_counts: dict[str, int] = defaultdict(int)
    total_consumption = Decimal("0")

    for interval in target_intervals:
        curr_ts = _to_utc(interval.interval_end_utc)
        prev_ts = (
            _to_utc(interval.previous_timestamp_utc)
            if interval.previous_timestamp_utc is not None
            else None
        )
        curr_sample = sample_by_ts.get(curr_ts)
        prev_sample = sample_by_ts.get(prev_ts) if prev_ts is not None else None

        curr_sample_id = curr_sample.id if curr_sample is not None else None
        curr_obs_id = curr_sample.winning_observation_id if curr_sample is not None else None
        prev_sample_id = prev_sample.id if prev_sample is not None else None
        prev_obs_id = prev_sample.winning_observation_id if prev_sample is not None else None
        resolved_job_id = (
            ingestion_job_id
            if ingestion_job_id is not None
            else (curr_sample.last_job_id if curr_sample is not None else None)
        )

        status_counts[interval.calculation_status] += 1
        diagnostic_counts[interval.diagnostic_code] += 1
        if interval.is_usable_for_kpi and interval.consumption_delta is not None:
            total_consumption += interval.consumption_delta

        existing = existing_by_end.get(curr_ts)
        if existing is not None:
            if _interval_matches_existing(
                existing,
                interval=interval,
                prev_sample_id=prev_sample_id,
                curr_sample_id=curr_sample_id,
                prev_obs_id=prev_obs_id,
                curr_obs_id=curr_obs_id,
            ):
                unchanged += 1
                continue

            updated += 1
            if not dry_run:
                existing.previous_observation_id = prev_obs_id
                existing.current_observation_id = curr_obs_id
                existing.previous_sample_id = prev_sample_id
                existing.current_sample_id = curr_sample_id
                existing.ingestion_job_id = resolved_job_id
                existing.interval_start_utc = interval.interval_start_utc
                existing.previous_value = interval.previous_value
                existing.current_value = interval.current_value
                existing.consumption_delta = interval.consumption_delta
                existing.unit_code = interval.unit_code
                existing.calculation_status = interval.calculation_status
                existing.diagnostic_code = interval.diagnostic_code
                existing.diagnostic_flags = list(interval.diagnostic_flags)
                existing.reset_applied = interval.reset_applied
                existing.rollover_applied = interval.rollover_applied
                existing.reason = interval.reason
            continue

        inserted += 1
        if not dry_run:
            new_row = CumulativeRegisterInterval(
                meter_parameter_id=meter_parameter.id,
                previous_observation_id=prev_obs_id,
                current_observation_id=curr_obs_id,
                previous_sample_id=prev_sample_id,
                current_sample_id=curr_sample_id,
                ingestion_job_id=resolved_job_id,
                interval_start_utc=interval.interval_start_utc,
                interval_end_utc=curr_ts,
                previous_value=interval.previous_value,
                current_value=interval.current_value,
                consumption_delta=interval.consumption_delta,
                unit_code=interval.unit_code,
                calculation_status=interval.calculation_status,
                diagnostic_code=interval.diagnostic_code,
                diagnostic_flags=list(interval.diagnostic_flags),
                reset_applied=interval.reset_applied,
                rollover_applied=interval.rollover_applied,
                reason=interval.reason,
            )
            db.add(new_row)
            existing_by_end[curr_ts] = new_row

    if not dry_run:
        db.flush()

    return CumulativeIntervalPersistenceResult(
        meter_id=meter_parameter.meter_id,
        meter_parameter_id=meter_parameter.id,
        parameter_code=meter_parameter.parameter_code,
        unit_code=meter_parameter.target_unit_code,
        dry_run=dry_run,
        intervals_evaluated=len(target_intervals),
        intervals_inserted=inserted,
        intervals_updated=updated,
        intervals_unchanged=unchanged,
        status_counts=dict(sorted(status_counts.items())),
        diagnostic_counts=dict(sorted(diagnostic_counts.items())),
        total_computed_consumption=total_consumption,
    )


def sync_cumulative_intervals_for_meter_parameters(
    db: Session,
    *,
    meter_parameter_ids: Sequence[int],
    start_time_utc: datetime | None = None,
    end_time_utc: datetime | None = None,
    ingestion_job_id: int | None = None,
    policy: CumulativeDeltaPolicy | None = None,
    dry_run: bool = False,
) -> MultiMeterCumulativePersistenceResult:
    """Compute and idempotently persist cumulative intervals for meter parameters.

    Owns the Session transaction boundary: commits on non-dry-run success, rolls
    back on dry-run or any error. Locks `meter_parameters` in ascending ID order.
    """
    unique_ids = sorted(set(meter_parameter_ids))
    if not unique_ids:
        return MultiMeterCumulativePersistenceResult(dry_run=dry_run)

    try:
        locked_mps = _lock_cumulative_meter_parameters(db, unique_ids)
        per_mp_results: list[CumulativeIntervalPersistenceResult] = []
        status_totals: dict[str, int] = defaultdict(int)
        diag_totals: dict[str, int] = defaultdict(int)
        total_eval = 0
        total_ins = 0
        total_upd = 0
        total_unch = 0

        for mp_id in unique_ids:
            mp_obj = locked_mps[mp_id]
            res = sync_cumulative_intervals_for_meter_parameter_in_transaction(
                db,
                meter_parameter=mp_obj,
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                ingestion_job_id=ingestion_job_id,
                policy=policy,
                dry_run=dry_run,
            )
            per_mp_results.append(res)
            total_eval += res.intervals_evaluated
            total_ins += res.intervals_inserted
            total_upd += res.intervals_updated
            total_unch += res.intervals_unchanged
            for k, v in res.status_counts.items():
                status_totals[k] += v
            for k, v in res.diagnostic_counts.items():
                diag_totals[k] += v

        if dry_run:
            db.rollback()
        else:
            db.commit()

        return MultiMeterCumulativePersistenceResult(
            dry_run=dry_run,
            meter_parameters_processed=len(unique_ids),
            intervals_evaluated=total_eval,
            intervals_inserted=total_ins,
            intervals_updated=total_upd,
            intervals_unchanged=total_unch,
            status_counts=dict(sorted(status_totals.items())),
            diagnostic_counts=dict(sorted(diag_totals.items())),
            locked_meter_parameter_ids=unique_ids,
            per_meter_parameter=per_mp_results,
        )
    except (MasterDataNotFoundError, MasterDataValidationError):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise MasterDataConflictError(
            "Cumulative interval persistence violated a database integrity constraint."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise MasterDataDatabaseError(
            "Database error during cumulative interval persistence."
        ) from exc
    except Exception:
        db.rollback()
        raise


def sync_cumulative_intervals_for_meter_parameter(
    db: Session,
    *,
    meter_parameter_id: int,
    start_time_utc: datetime | None = None,
    end_time_utc: datetime | None = None,
    ingestion_job_id: int | None = None,
    policy: CumulativeDeltaPolicy | None = None,
    dry_run: bool = False,
) -> CumulativeIntervalPersistenceResult:
    """Single-meter-parameter convenience wrapper around `sync_cumulative_intervals_for_meter_parameters`."""
    summary = sync_cumulative_intervals_for_meter_parameters(
        db,
        meter_parameter_ids=[meter_parameter_id],
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
        ingestion_job_id=ingestion_job_id,
        policy=policy,
        dry_run=dry_run,
    )
    return summary.per_meter_parameter[0]
