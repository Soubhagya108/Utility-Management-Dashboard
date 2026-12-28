"""Transaction-safe, provider-independent telemetry persistence service (Milestone 4D).

Accepts processed pipeline outputs (`TelemetryBatchProcessingResult`) and optional
quarantined records (`CsvQuarantinedRecord` or raw records) without depending on
CSV files, InfluxDB SDKs, or FastAPI HTTP handlers.

Transaction Ownership:
- Low-level helpers (`create_ingestion_job`, `lock_meter_parameters_for_update`,
  `persist_pipeline_batch_in_transaction`, `finalize_ingestion_job`) accept a
  caller-owned SQLAlchemy `Session` and flush only; they NEVER call `commit()`
  or `rollback()`.
- High-level entrypoints (`persist_telemetry_batch`,
  `persist_telemetry_batches`) own the transaction lifecycle on the provided
  `Session`, apply bounded retries strictly for PostgreSQL SQLSTATE `40P01`
  (deadlock detected) and `40001` (serialization failure), roll back cleanly on
  failure, and record failed-job audit metadata safely.

Cumulative Boundary:
- `cumulative_register_intervals` is NOT written or computed here.

SQLite Note:
- SQLite ignores `SELECT ... FOR UPDATE` and does not provide PostgreSQL row-level
  locking or `40P01`/`40001` concurrency semantics; row locking and deadlock
  guarantees apply to PostgreSQL.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import math
import random
import time
from typing import Callable, Sequence

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.meter import MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_persistence import (
    NormalizedTelemetrySample as NormalizedSampleModel,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySourceObservation,
    compute_observation_fingerprint,
    compute_quarantine_fingerprint,
)
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.telemetry_csv_replay import CsvQuarantinedRecord
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    RecordProcessingOutcome,
    TelemetryBatchProcessingResult,
)
from app.schemas.telemetry_persistence import (
    IngestionJobStatus,
    TelemetryJobMetadata,
    TelemetryPersistenceBatchCounts,
    TelemetryPersistenceJobResult,
)
from app.services.cumulative_persistence import (
    sync_cumulative_intervals_for_meter_parameter_in_transaction,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataServiceError,
    MasterDataValidationError,
)


logger = logging.getLogger("app.services.telemetry_persistence")

_RETRYABLE_PG_SQLSTATES = frozenset({"40P01", "40001"})
_DEFAULT_MAX_RETRY_ATTEMPTS = 3
_EIGHT_DECIMAL_PLACES = Decimal("0.00000001")
_MAX_NUMERIC_DIGITS = 24

_PRE_MAPPING_QUARANTINE_STATUSES = frozenset(
    {
        "missing_mapping",
        "conflicting_mappings",
        "invalid_mapping_configuration",
        "malformed_timestamp",
        "series_mismatch",
    }
)

_PRIMARY_OBSERVATION_STATUSES = frozenset(
    {
        "normalized",
        "unsupported_source_data_type",
        "missing_value",
    }
)

_SECONDARY_OBSERVATION_STATUSES = frozenset(
    {
        "deduplicated",
        "suppressed_by_priority",
        "superseded_by_fallback",
    }
)


class TelemetryPersistenceError(MasterDataServiceError):
    """Base error raised by telemetry persistence operations."""


class TelemetryPersistenceNotFoundError(
    TelemetryPersistenceError,
    MasterDataNotFoundError,
):
    """Raised when a referenced telemetry source, plant, or job does not exist."""


class TelemetryPersistenceValidationError(
    TelemetryPersistenceError,
    MasterDataValidationError,
):
    """Raised when persistence input violates an invariant or job contract."""


class TelemetryPersistenceConflictError(
    TelemetryPersistenceError,
    MasterDataConflictError,
):
    """Raised when a persistence write violates a database uniqueness constraint."""


class TelemetryPersistenceDatabaseError(
    TelemetryPersistenceError,
    MasterDataDatabaseError,
):
    """Raised when the database fails or exhausts retry attempts."""


@dataclass(slots=True)
class _QuarantineCandidate:
    source_id: str
    meter_id: str | None
    meter_parameter_id: int | None
    observation_id: int | None
    source_measurement: str | None
    source_meter_id: str | None
    source_meter_name: str | None
    source_field: str | None
    source_timestamp_raw: str | None
    timestamp_utc: datetime | None
    raw_value_text: str | None
    source_tags: dict[str, str] | None
    external_record_id: str | None
    reason_code: str
    diagnostic_detail: str
    missing_config_hint: dict[str, object] | None
    resolution_status: str
    reprocess_eligible: bool


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _clip_text(value: object, max_len: int) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        text = value.isoformat()
    else:
        text = str(value)
    if len(text) <= max_len:
        return text
    return text[:max_len]


def _safe_raw_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            return None
        dec = Decimal(str(value))
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            dec = Decimal(text)
        except InvalidOperation:
            return None
    else:
        return None

    if not dec.is_finite():
        return None
    exp = dec.as_tuple().exponent
    if isinstance(exp, int) and exp < -8:
        dec = dec.quantize(_EIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)
    dec_tuple = dec.as_tuple()
    total_digits = len(dec_tuple.digits)
    exp_val = dec_tuple.exponent if isinstance(dec_tuple.exponent, int) else 0
    integer_digits = max(total_digits + exp_val, 0) if exp_val < 0 else total_digits + exp_val
    fractional_digits = max(-exp_val, 0)
    if (
        integer_digits > (_MAX_NUMERIC_DIGITS - 8)
        or (integer_digits + fractional_digits) > _MAX_NUMERIC_DIGITS
    ):
        return None
    return dec


def _parse_series_key(
    series_key: tuple[tuple[str, str], ...],
) -> tuple[str | None, str | None, dict[str, str] | None]:
    measurement: str | None = None
    field: str | None = None
    tags: dict[str, str] = {}
    for key, val in series_key:
        if key == "measurement" and val:
            measurement = val
        elif key == "field" and val:
            field = val
        elif key.startswith("tag:"):
            tags[key[4:]] = val
    return measurement, field, (tags if tags else None)


def _extract_pg_sqlstate(exc: BaseException) -> str | None:
    """Inspect wrapped DBAPI exceptions for PostgreSQL SQLSTATE codes (`40P01`, `40001`)."""
    visited: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        orig = getattr(current, "orig", None)
        if orig is not None:
            for attr in ("sqlstate", "pgcode"):
                code = getattr(orig, attr, None)
                if isinstance(code, str) and code:
                    return code
            orig_cause = getattr(orig, "__cause__", None)
            if isinstance(orig_cause, BaseException) and id(orig_cause) not in visited:
                for attr in ("sqlstate", "pgcode"):
                    code = getattr(orig_cause, attr, None)
                    if isinstance(code, str) and code:
                        return code
        for attr in ("sqlstate", "pgcode"):
            code = getattr(current, attr, None)
            if isinstance(code, str) and code:
                return code
        current = current.__cause__ or current.__context__
    return None


def is_retryable_postgres_error(exc: BaseException) -> bool:
    """Return True strictly for PostgreSQL deadlock (`40P01`) or serialization (`40001`)."""
    if not isinstance(exc, DBAPIError):
        return False
    return _extract_pg_sqlstate(exc) in _RETRYABLE_PG_SQLSTATES


def _classify_csv_quarantine_status(reason: str) -> tuple[str, bool]:
    if reason in ("unmapped_meter", "unmapped_field"):
        return "deferred_unmapped", True
    if reason in ("conflicting_meter_identity", "ambiguous_series_mapping"):
        return "pending_engineering_review", True
    if reason in ("outside_effective_window", "draft_mapping_only"):
        return "open", True
    return "open", False


def _classify_outcome_quarantine(
    outcome: RecordProcessingOutcome,
) -> tuple[str, str, bool]:
    reason = outcome.diagnostic_detail or outcome.status
    if reason in ("no_mapping_found", "missing_telemetry_source", "inactive_telemetry_source"):
        return reason, "deferred_unmapped", True
    if outcome.status == "conflicting_mappings":
        return reason, "pending_engineering_review", True
    if outcome.status == "malformed_timestamp":
        return reason, "open", False
    if outcome.status == "missing_mapping":
        return reason, "deferred_unmapped", True
    return reason, "open", True


def lock_meter_parameters_for_update(
    db: Session,
    meter_parameter_ids: Sequence[int] | set[int],
) -> dict[int, MeterParameter]:
    """Lock target `meter_parameters` rows in deterministic ascending ID order.

    Acquiring locks in sorted `(id ASC)` order prevents cross-parameter deadlocks
    when concurrent PostgreSQL ingestion transactions touch overlapping meters.
    Does not commit or roll back the session.
    """
    sorted_ids = sorted({int(mp_id) for mp_id in meter_parameter_ids if int(mp_id) > 0})
    if not sorted_ids:
        return {}

    stmt = (
        select(MeterParameter)
        .where(MeterParameter.id.in_(sorted_ids))
        .order_by(MeterParameter.id.asc())
        .with_for_update()
    )
    rows = db.execute(stmt).scalars().all()
    return {row.id: row for row in rows}


def create_ingestion_job(
    db: Session,
    *,
    metadata: TelemetryJobMetadata,
) -> TelemetryIngestionJob:
    """Create and flush a new `TelemetryIngestionJob` inside the caller's transaction.

    Validates that `metadata.source_id` and optional `metadata.plant_id` exist.
    Does NOT call `db.commit()` or `db.rollback()`.
    """
    source = db.get(TelemetrySource, metadata.source_id)
    if source is None:
        raise TelemetryPersistenceNotFoundError(
            f"Telemetry source '{metadata.source_id}' was not found."
        )
    if metadata.plant_id is not None:
        plant = db.get(Plant, metadata.plant_id)
        if plant is None:
            raise TelemetryPersistenceNotFoundError(
                f"Plant '{metadata.plant_id}' was not found."
            )

    job = TelemetryIngestionJob(
        source_id=metadata.source_id,
        plant_id=metadata.plant_id,
        job_type=metadata.job_type,
        ingestion_mode=metadata.ingestion_mode,
        status="running",
        started_at_utc=_utc_now(),
        source_reference=metadata.source_reference,
        source_checksum_sha256=metadata.source_checksum_sha256,
        window_start_utc=metadata.window_start_utc,
        window_end_utc=metadata.window_end_utc,
    )
    db.add(job)
    db.flush()
    return job


def _resolve_job_status(
    *,
    job: TelemetryIngestionJob,
    provider_errors: Sequence[ProviderSourceError],
    active_quarantine_errors: int,
    failed_reason: str | None,
) -> IngestionJobStatus:
    if failed_reason is not None:
        return "failed"
    if (
        provider_errors
        or job.rejected_count > 0
        or job.conflict_count > 0
        or active_quarantine_errors > 0
    ):
        return "completed_with_errors"
    return "completed"


def finalize_ingestion_job(
    db: Session,
    *,
    job: TelemetryIngestionJob,
    counts: TelemetryPersistenceBatchCounts,
    provider_errors: Sequence[ProviderSourceError] = (),
    failed_reason: str | None = None,
    active_quarantine_errors: int = 0,
) -> TelemetryIngestionJob:
    """Update ingestion job counters, completion time, status, and error summary.

    Does NOT call `db.commit()` or `db.rollback()`.
    """
    job.total_records_scanned += counts.total_records_scanned
    job.accepted_count += counts.accepted_count
    job.rejected_count += counts.rejected_count
    job.quarantined_count += counts.quarantined_inserted + counts.quarantined_deduplicated
    job.duplicate_count += counts.observations_deduplicated
    job.superseded_count += counts.superseded_count
    job.conflict_count += counts.conflict_count

    error_payload: dict[str, object] | None = None
    if failed_reason is not None or provider_errors:
        error_payload = {
            "failed_reason": failed_reason,
            "provider_errors": [err.model_dump(mode="json") for err in provider_errors],
        }
        job.error_summary = error_payload

    job.status = _resolve_job_status(
        job=job,
        provider_errors=provider_errors,
        active_quarantine_errors=active_quarantine_errors,
        failed_reason=failed_reason,
    )
    job.completed_at_utc = _utc_now()
    db.flush()
    return job


def _build_observation_fields(
    *,
    outcome: RecordProcessingOutcome,
    mp: MeterParameter,
    mapping: MeterParameterMapping | None,
    raw_record: ProviderRawTelemetryRecord | None,
) -> dict[str, object]:
    series_measurement, series_field, series_tags = _parse_series_key(outcome.series_key)
    source_measurement = (
        (raw_record.source_measurement if raw_record is not None else None)
        or series_measurement
        or (mapping.source_measurement if mapping is not None else None)
    )
    source_field = (
        (raw_record.source_field if raw_record is not None else None)
        or series_field
        or (mapping.source_field if mapping is not None else None)
        or mp.parameter_code
    )
    source_tags = (
        raw_record.source_tags
        if raw_record is not None and raw_record.source_tags is not None
        else series_tags
    )
    ts_utc = _ensure_utc(outcome.timestamp_utc)
    if ts_utc is None:
        raise TelemetryPersistenceValidationError(
            f"Observation outcome index {outcome.record_index} is missing timestamp_utc."
        )
    raw_ts_text = _clip_text(
        raw_record.timestamp if raw_record is not None else outcome.raw_timestamp,
        64,
    )
    raw_val_input = (
        raw_record.raw_value if raw_record is not None else outcome.original_raw_value
    )
    raw_value_text = _clip_text(raw_val_input, 255)
    raw_value_dec = (
        outcome.normalized_sample.raw_value
        if outcome.normalized_sample is not None and outcome.normalized_sample.raw_value is not None
        else _safe_raw_decimal(raw_val_input)
    )
    raw_unit_code = (
        (raw_record.raw_unit_code if raw_record is not None else None)
        or (outcome.normalized_sample.raw_unit_code if outcome.normalized_sample is not None else None)
        or (mapping.source_unit_code if mapping is not None else None)
    )
    fingerprint = compute_observation_fingerprint(
        source_id=outcome.source_id,
        meter_id=mp.meter_id,
        meter_parameter_id=mp.id,
        mapping_id=outcome.mapping_id,
        source_measurement=source_measurement,
        source_field=source_field,
        timestamp_utc=ts_utc,
        source_timestamp_raw=raw_ts_text,
        raw_value_text=raw_value_text,
        source_tags=source_tags,
    )
    return {
        "source_id": outcome.source_id,
        "meter_id": mp.meter_id,
        "meter_parameter_id": mp.id,
        "mapping_id": outcome.mapping_id,
        "mapping_priority": (
            mapping.priority if mapping is not None else outcome.resolved_priority
        ),
        "source_measurement": _clip_text(source_measurement, 150),
        "source_field": _clip_text(source_field, 150) or mp.parameter_code,
        "source_timestamp_raw": raw_ts_text,
        "timestamp_utc": ts_utc,
        "source_timestamp_tz": (
            mapping.source_timestamp_tz if mapping is not None else "UTC"
        ),
        "timestamp_convention": (
            mapping.timestamp_convention if mapping is not None else "point_in_time"
        ),
        "raw_value": raw_value_dec,
        "raw_value_text": raw_value_text,
        "raw_unit_code": _clip_text(raw_unit_code, 32),
        "source_tags": source_tags,
        "external_record_id": _clip_text(outcome.external_record_id, 255),
        "observation_fingerprint": fingerprint,
    }


def _same_canonical_values(
    existing: NormalizedSampleModel,
    candidate_raw: Decimal | None,
    candidate_norm: Decimal | None,
    candidate_unit: str,
) -> bool:
    return (
        existing.raw_value == candidate_raw
        and existing.normalized_value == candidate_norm
        and existing.target_unit_code == candidate_unit
    )


def _merge_flag(flags: Sequence[str], flag: str) -> list[str]:
    merged = list(flags)
    if flag not in merged:
        merged.append(flag)
    return merged


def persist_pipeline_batch_in_transaction(
    db: Session,
    *,
    job: TelemetryIngestionJob,
    processing_result: TelemetryBatchProcessingResult,
    quarantined_records: Sequence[CsvQuarantinedRecord] = (),
    raw_records: Sequence[ProviderRawTelemetryRecord] = (),
    persist_cumulative_intervals: bool = False,
    cumulative_policy: CumulativeDeltaPolicy | None = None,
) -> tuple[TelemetryPersistenceBatchCounts, int]:
    """Persist observations, canonical samples, and quarantine rows inside caller TX.

    Returns `(counts, active_quarantine_errors)`. Never calls `db.commit()` or
    `db.rollback()`, allowing callers to integrate into larger atomic transactions.
    """
    raw_by_index: dict[int, ProviderRawTelemetryRecord] = {
        idx: rec for idx, rec in enumerate(raw_records)
    }

    mp_ids_in_batch = {
        outcome.meter_parameter_id for outcome in processing_result.record_outcomes
    }
    locked_mps = lock_meter_parameters_for_update(db, mp_ids_in_batch)

    mapping_ids = sorted(
        {
            outcome.mapping_id
            for outcome in processing_result.record_outcomes
            if outcome.mapping_id is not None
        }
    )
    mappings_by_id: dict[int, MeterParameterMapping] = {}
    if mapping_ids:
        mapping_rows = db.execute(
            select(MeterParameterMapping).where(MeterParameterMapping.id.in_(mapping_ids))
        ).scalars().all()
        mappings_by_id = {row.id: row for row in mapping_rows}

    source_ids_to_check = {job.source_id} | {
        outcome.source_id for outcome in processing_result.record_outcomes
    }
    existing_sources = set(
        db.execute(
            select(TelemetrySource.source_id).where(
                TelemetrySource.source_id.in_(sorted(source_ids_to_check))
            )
        )
        .scalars()
        .all()
    )

    quarantine_queue: list[_QuarantineCandidate] = []
    for csv_q in quarantined_records:
        q_status, reprocess_eligible = _classify_csv_quarantine_status(csv_q.reason)
        q_tags: dict[str, str] | None = None
        if csv_q.other_tags_json and csv_q.other_tags_json != "{}":
            q_tags = {"raw_other_tags_json": csv_q.other_tags_json}
        quarantine_queue.append(
            _QuarantineCandidate(
                source_id=job.source_id,
                meter_id=None,
                meter_parameter_id=None,
                observation_id=None,
                source_measurement=_clip_text(csv_q.measurement, 150),
                source_meter_id=_clip_text(csv_q.csv_meter_id, 100),
                source_meter_name=_clip_text(csv_q.csv_meter_name, 150),
                source_field=_clip_text(csv_q.field, 150),
                source_timestamp_raw=_clip_text(csv_q.raw_timestamp, 64),
                timestamp_utc=_ensure_utc(csv_q.timestamp_utc),
                raw_value_text=_clip_text(csv_q.raw_value, 500),
                source_tags=q_tags,
                external_record_id=_clip_text(
                    f"{csv_q.source_file}:{csv_q.csv_line_number}",
                    255,
                ),
                reason_code=_clip_text(csv_q.reason, 64) or "quarantined",
                diagnostic_detail=_clip_text(csv_q.detail, 500) or "Quarantined record.",
                missing_config_hint=csv_q.missing_config_hint,
                resolution_status=q_status,
                reprocess_eligible=reprocess_eligible,
            )
        )

    grouped_outcomes: dict[tuple[int, datetime], list[RecordProcessingOutcome]] = defaultdict(list)
    min_ts: datetime | None = None
    max_ts: datetime | None = None
    candidate_obs_payloads: dict[int, dict[str, object]] = {}

    for outcome in processing_result.record_outcomes:
        if outcome.status == "provider_error":
            continue

        mp = locked_mps.get(outcome.meter_parameter_id)
        if (
            outcome.status in _PRE_MAPPING_QUARANTINE_STATUSES
            or mp is None
            or outcome.timestamp_utc is None
            or outcome.source_id not in existing_sources
        ):
            reason_code, q_status, reprocess_eligible = _classify_outcome_quarantine(outcome)
            raw_rec = raw_by_index.get(outcome.record_index)
            meas, field, tags = _parse_series_key(outcome.series_key)
            fk_source_id = (
                outcome.source_id if outcome.source_id in existing_sources else job.source_id
            )
            hint: dict[str, object] = {
                "requested_source_id": outcome.source_id,
                "requested_meter_parameter_id": outcome.meter_parameter_id,
            }
            if outcome.diagnostic_detail:
                hint["diagnostic_detail"] = outcome.diagnostic_detail
            quarantine_queue.append(
                _QuarantineCandidate(
                    source_id=fk_source_id,
                    meter_id=(mp.meter_id if mp is not None else None),
                    meter_parameter_id=(mp.id if mp is not None else None),
                    observation_id=None,
                    source_measurement=_clip_text(
                        (raw_rec.source_measurement if raw_rec is not None else None) or meas,
                        150,
                    ),
                    source_meter_id=(mp.meter_id if mp is not None else None),
                    source_meter_name=None,
                    source_field=_clip_text(
                        (raw_rec.source_field if raw_rec is not None else None) or field,
                        150,
                    ),
                    source_timestamp_raw=_clip_text(
                        raw_rec.timestamp if raw_rec is not None else outcome.raw_timestamp,
                        64,
                    ),
                    timestamp_utc=_ensure_utc(outcome.timestamp_utc),
                    raw_value_text=_clip_text(
                        raw_rec.raw_value if raw_rec is not None else outcome.original_raw_value,
                        500,
                    ),
                    source_tags=(
                        raw_rec.source_tags
                        if raw_rec is not None and raw_rec.source_tags is not None
                        else tags
                    ),
                    external_record_id=_clip_text(outcome.external_record_id, 255),
                    reason_code=_clip_text(reason_code, 64) or outcome.status,
                    diagnostic_detail=_clip_text(
                        outcome.diagnostic_message or outcome.diagnostic_detail or outcome.status,
                        500,
                    )
                    or outcome.status,
                    missing_config_hint=hint,
                    resolution_status=q_status,
                    reprocess_eligible=reprocess_eligible,
                )
            )
            continue

        mapping = (
            mappings_by_id.get(outcome.mapping_id)
            if outcome.mapping_id is not None
            else None
        )
        payload = _build_observation_fields(
            outcome=outcome,
            mp=mp,
            mapping=mapping,
            raw_record=raw_by_index.get(outcome.record_index),
        )
        candidate_obs_payloads[outcome.record_index] = payload
        ts_utc = payload["timestamp_utc"]
        assert isinstance(ts_utc, datetime)
        min_ts = ts_utc if min_ts is None or ts_utc < min_ts else min_ts
        max_ts = ts_utc if max_ts is None or ts_utc > max_ts else max_ts
        grouped_outcomes[(mp.id, ts_utc)].append(outcome)

    # Batch-preload existing observations by fingerprint and canonical samples for locked MPs.
    all_obs_fps = sorted(
        {str(p["observation_fingerprint"]) for p in candidate_obs_payloads.values()}
    )
    obs_by_fp: dict[str, TelemetrySourceObservation] = {}
    if all_obs_fps:
        existing_obs_rows = db.execute(
            select(TelemetrySourceObservation).where(
                TelemetrySourceObservation.observation_fingerprint.in_(all_obs_fps)
            )
        ).scalars().all()
        obs_by_fp = {row.observation_fingerprint: row for row in existing_obs_rows}

    samples_by_key: dict[tuple[int, datetime], NormalizedSampleModel] = {}
    obs_by_id: dict[int, TelemetrySourceObservation] = {
        row.id: row for row in obs_by_fp.values()
    }
    if locked_mps and min_ts is not None and max_ts is not None:
        existing_samples = db.execute(
            select(NormalizedSampleModel).where(
                NormalizedSampleModel.meter_parameter_id.in_(sorted(locked_mps)),
                NormalizedSampleModel.timestamp_utc >= min_ts,
                NormalizedSampleModel.timestamp_utc <= max_ts,
            )
        ).scalars().all()
        winner_ids_needed: list[int] = []
        for s_row in existing_samples:
            key = (s_row.meter_parameter_id, _ensure_utc(s_row.timestamp_utc))  # type: ignore[arg-type]
            samples_by_key[key] = s_row
            if s_row.winning_observation_id not in obs_by_id:
                winner_ids_needed.append(s_row.winning_observation_id)
        if winner_ids_needed:
            winner_rows = db.execute(
                select(TelemetrySourceObservation).where(
                    TelemetrySourceObservation.id.in_(sorted(set(winner_ids_needed)))
                )
            ).scalars().all()
            for w_row in winner_rows:
                obs_by_id[w_row.id] = w_row
                obs_by_fp.setdefault(w_row.observation_fingerprint, w_row)

    counts = TelemetryPersistenceBatchCounts(
        total_records_scanned=len(processing_result.record_outcomes) + len(quarantined_records),
        locked_meter_parameter_ids=sorted(locked_mps),
    )
    now_utc = _utc_now()
    changed_cumulative_timestamps_by_mp: dict[int, list[datetime]] = defaultdict(list)

    def _priority_rank(status: str) -> int:
        if status in _PRIMARY_OBSERVATION_STATUSES:
            return 0
        return 1

    for (mp_id, ts_utc) in sorted(grouped_outcomes):
        mp = locked_mps[mp_id]
        before_canonical_mutations = (
            counts.canonical_inserted
            + counts.canonical_updated
            + counts.canonical_conflicted
        )
        ordered = sorted(
            grouped_outcomes[(mp_id, ts_utc)],
            key=lambda out: (_priority_rank(out.status), out.record_index),
        )

        # Pass 1: primary outcomes (normalized, unsupported_source_data_type, missing_value)
        for outcome in ordered:
            if outcome.status not in _PRIMARY_OBSERVATION_STATUSES:
                continue

            payload = candidate_obs_payloads[outcome.record_index]
            fp = str(payload["observation_fingerprint"])
            existing_obs = obs_by_fp.get(fp)
            if existing_obs is not None:
                existing_obs.occurrence_count += 1
                existing_obs.last_seen_job_id = job.id
                existing_obs.last_seen_at_utc = now_utc
                counts.observations_deduplicated += 1
                continue

            sample_dto = outcome.normalized_sample
            if sample_dto is None:
                raise TelemetryPersistenceValidationError(
                    f"Outcome index {outcome.record_index} status '{outcome.status}' "
                    "is missing normalized_sample."
                )

            has_batch_conflict = "DUPLICATE_TIMESTAMP_CONFLICT" in sample_dto.validation_flags
            existing_sample = samples_by_key.get((mp_id, ts_utc))
            existing_winner_obs = (
                obs_by_id.get(existing_sample.winning_observation_id)
                if existing_sample is not None
                else None
            )
            new_priority = payload["mapping_priority"]
            existing_priority = (
                existing_winner_obs.mapping_priority
                if existing_winner_obs is not None
                else None
            )

            new_obs = TelemetrySourceObservation(
                ingestion_job_id=job.id,
                last_seen_job_id=job.id,
                resolution_status="pending",
                resolved_at_utc=now_utc,
                **payload,
            )

            # Subcase 1A: Within-batch conflict detected by normalization engine
            if has_batch_conflict:
                new_obs.resolution_status = "value_conflict"
                new_obs.resolution_reason = (
                    outcome.diagnostic_message
                    or "Conflicting duplicate timestamp values in batch."
                )
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1

                if existing_sample is None:
                    flags = _merge_flag(sample_dto.validation_flags, "VALUE_CONFLICT")
                    canon = NormalizedSampleModel(
                        meter_parameter_id=mp_id,
                        timestamp_utc=ts_utc,
                        raw_value=sample_dto.raw_value,
                        raw_unit_code=sample_dto.raw_unit_code,
                        normalized_value=sample_dto.normalized_value,
                        target_unit_code=sample_dto.target_unit_code,
                        winning_observation_id=new_obs.id,
                        source_id=str(payload["source_id"]),
                        mapping_id=outcome.mapping_id,
                        last_job_id=job.id,
                        quality_status="invalid",
                        resolution_status="conflicted",
                        is_conflicted=True,
                        is_usable_for_official_kpi=False,
                        validation_flags=flags,
                    )
                    db.add(canon)
                    db.flush()
                    samples_by_key[(mp_id, ts_utc)] = canon
                    counts.canonical_inserted += 1
                    counts.canonical_conflicted += 1
                else:
                    if existing_winner_obs is not None and existing_winner_obs.resolution_status == "selected":
                        existing_winner_obs.resolution_status = "value_conflict"
                        existing_winner_obs.resolved_at_utc = now_utc
                    if not existing_sample.is_conflicted:
                        counts.canonical_conflicted += 1
                    existing_sample.resolution_status = "conflicted"
                    existing_sample.is_conflicted = True
                    existing_sample.is_usable_for_official_kpi = False
                    existing_sample.last_job_id = job.id
                    existing_sample.validation_flags = _merge_flag(
                        existing_sample.validation_flags,
                        "VALUE_CONFLICT",
                    )

                counts.conflict_count += 1
                quarantine_queue.append(
                    _QuarantineCandidate(
                        source_id=str(payload["source_id"]),
                        meter_id=mp.meter_id,
                        meter_parameter_id=mp_id,
                        observation_id=new_obs.id,
                        source_measurement=payload["source_measurement"],  # type: ignore[arg-type]
                        source_meter_id=mp.meter_id,
                        source_meter_name=None,
                        source_field=str(payload["source_field"]),
                        source_timestamp_raw=payload["source_timestamp_raw"],  # type: ignore[arg-type]
                        timestamp_utc=ts_utc,
                        raw_value_text=_clip_text(payload["raw_value_text"], 500),
                        source_tags=payload["source_tags"],  # type: ignore[arg-type]
                        external_record_id=payload["external_record_id"],  # type: ignore[arg-type]
                        reason_code="value_conflict",
                        diagnostic_detail="Conflicting observations at equal priority.",
                        missing_config_hint=None,
                        resolution_status="open_conflict",
                        reprocess_eligible=True,
                    )
                )
                continue

            # Subcase 1B: Post-mapping invalid / missing / stale / offline reading
            if sample_dto.quality_status != "valid" or sample_dto.normalized_value is None:
                new_obs.resolution_status = "rejected_invalid"
                new_obs.resolution_reason = (
                    outcome.diagnostic_message
                    or outcome.diagnostic_detail
                    or ",".join(sample_dto.validation_flags)
                    or sample_dto.quality_status
                )[:500]
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1
                counts.rejected_count += 1

                if existing_sample is not None and (
                    existing_sample.quality_status == "valid" or existing_sample.is_conflicted
                ):
                    # Preserve valid or already-conflicted canonical slot; never overwrite with invalid.
                    new_obs.superseded_by_observation_id = existing_sample.winning_observation_id
                elif existing_sample is None:
                    canon = NormalizedSampleModel(
                        meter_parameter_id=mp_id,
                        timestamp_utc=ts_utc,
                        raw_value=sample_dto.raw_value,
                        raw_unit_code=sample_dto.raw_unit_code,
                        normalized_value=sample_dto.normalized_value,
                        target_unit_code=sample_dto.target_unit_code,
                        winning_observation_id=new_obs.id,
                        source_id=str(payload["source_id"]),
                        mapping_id=outcome.mapping_id,
                        last_job_id=job.id,
                        quality_status=sample_dto.quality_status,
                        resolution_status="canonical_selected",
                        is_conflicted=False,
                        is_usable_for_official_kpi=False,
                        validation_flags=list(sample_dto.validation_flags),
                    )
                    db.add(canon)
                    db.flush()
                    samples_by_key[(mp_id, ts_utc)] = canon
                    counts.canonical_inserted += 1
                else:
                    # Existing sample was also non-valid; keep latest invalid diagnostic record.
                    if existing_winner_obs is not None:
                        existing_winner_obs.superseded_by_observation_id = new_obs.id
                    existing_sample.raw_value = sample_dto.raw_value
                    existing_sample.raw_unit_code = sample_dto.raw_unit_code
                    existing_sample.normalized_value = sample_dto.normalized_value
                    existing_sample.target_unit_code = sample_dto.target_unit_code
                    existing_sample.winning_observation_id = new_obs.id
                    existing_sample.source_id = str(payload["source_id"])
                    existing_sample.mapping_id = outcome.mapping_id
                    existing_sample.last_job_id = job.id
                    existing_sample.quality_status = sample_dto.quality_status
                    existing_sample.is_usable_for_official_kpi = False
                    existing_sample.validation_flags = list(sample_dto.validation_flags)
                    counts.canonical_updated += 1

                quarantine_reason = (
                    sample_dto.validation_flags[0]
                    if sample_dto.validation_flags
                    else (outcome.diagnostic_detail or sample_dto.quality_status)
                )
                quarantine_queue.append(
                    _QuarantineCandidate(
                        source_id=str(payload["source_id"]),
                        meter_id=mp.meter_id,
                        meter_parameter_id=mp_id,
                        observation_id=new_obs.id,
                        source_measurement=payload["source_measurement"],  # type: ignore[arg-type]
                        source_meter_id=mp.meter_id,
                        source_meter_name=None,
                        source_field=str(payload["source_field"]),
                        source_timestamp_raw=payload["source_timestamp_raw"],  # type: ignore[arg-type]
                        timestamp_utc=ts_utc,
                        raw_value_text=_clip_text(payload["raw_value_text"], 500),
                        source_tags=payload["source_tags"],  # type: ignore[arg-type]
                        external_record_id=payload["external_record_id"],  # type: ignore[arg-type]
                        reason_code=_clip_text(quarantine_reason, 64) or "invalid_source_record",
                        diagnostic_detail=_clip_text(new_obs.resolution_reason, 500)
                        or "Invalid telemetry reading.",
                        missing_config_hint=None,
                        resolution_status="open",
                        reprocess_eligible=False,
                    )
                )
                continue

            # Subcase 1C: Valid observation
            if existing_sample is None:
                new_obs.resolution_status = "selected"
                new_obs.resolution_reason = "Selected as canonical observation."
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1

                canon = NormalizedSampleModel(
                    meter_parameter_id=mp_id,
                    timestamp_utc=ts_utc,
                    raw_value=sample_dto.raw_value,
                    raw_unit_code=sample_dto.raw_unit_code,
                    normalized_value=sample_dto.normalized_value,
                    target_unit_code=sample_dto.target_unit_code,
                    winning_observation_id=new_obs.id,
                    source_id=str(payload["source_id"]),
                    mapping_id=outcome.mapping_id,
                    last_job_id=job.id,
                    quality_status="valid",
                    resolution_status="canonical_selected",
                    is_conflicted=False,
                    is_usable_for_official_kpi=True,
                    validation_flags=list(sample_dto.validation_flags),
                )
                db.add(canon)
                db.flush()
                samples_by_key[(mp_id, ts_utc)] = canon
                counts.canonical_inserted += 1
                counts.accepted_count += 1
                continue

            if existing_sample.quality_status != "valid" and not existing_sample.is_conflicted:
                # Promote valid observation over previously non-valid canonical placeholder.
                new_obs.resolution_status = "selected"
                new_obs.resolution_reason = (
                    "Promoted valid observation over prior non-valid sample."
                )
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1

                if existing_winner_obs is not None:
                    existing_winner_obs.superseded_by_observation_id = new_obs.id

                existing_sample.raw_value = sample_dto.raw_value
                existing_sample.raw_unit_code = sample_dto.raw_unit_code
                existing_sample.normalized_value = sample_dto.normalized_value
                existing_sample.target_unit_code = sample_dto.target_unit_code
                existing_sample.winning_observation_id = new_obs.id
                existing_sample.source_id = str(payload["source_id"])
                existing_sample.mapping_id = outcome.mapping_id
                existing_sample.last_job_id = job.id
                existing_sample.quality_status = "valid"
                existing_sample.resolution_status = "canonical_selected"
                existing_sample.is_conflicted = False
                existing_sample.is_usable_for_official_kpi = True
                existing_sample.validation_flags = list(sample_dto.validation_flags)
                counts.canonical_updated += 1
                counts.accepted_count += 1
                continue

            # Existing sample is valid or already conflicted: compare priorities cleanly.
            if (
                isinstance(new_priority, int)
                and isinstance(existing_priority, int)
                and new_priority < existing_priority
            ):
                # Higher priority supersedes existing canonical observation cleanly.
                new_obs.resolution_status = "selected"
                new_obs.resolution_reason = (
                    f"Priority {new_priority} superseded existing priority {existing_priority}."
                )
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1

                if existing_winner_obs is not None:
                    existing_winner_obs.resolution_status = "superseded_by_priority"
                    existing_winner_obs.superseded_by_observation_id = new_obs.id
                    existing_winner_obs.resolved_at_utc = now_utc

                existing_sample.raw_value = sample_dto.raw_value
                existing_sample.raw_unit_code = sample_dto.raw_unit_code
                existing_sample.normalized_value = sample_dto.normalized_value
                existing_sample.target_unit_code = sample_dto.target_unit_code
                existing_sample.winning_observation_id = new_obs.id
                existing_sample.source_id = str(payload["source_id"])
                existing_sample.mapping_id = outcome.mapping_id
                existing_sample.last_job_id = job.id
                existing_sample.quality_status = "valid"
                existing_sample.resolution_status = "canonical_selected"
                existing_sample.is_conflicted = False
                existing_sample.is_usable_for_official_kpi = True
                existing_sample.validation_flags = list(sample_dto.validation_flags)
                counts.canonical_updated += 1
                counts.superseded_count += 1
                counts.accepted_count += 1
                continue

            if (
                isinstance(new_priority, int)
                and isinstance(existing_priority, int)
                and new_priority > existing_priority
            ):
                # Lower priority is preserved in the observation ledger without modifying canonical.
                new_obs.resolution_status = "superseded_by_priority"
                new_obs.superseded_by_observation_id = existing_sample.winning_observation_id
                new_obs.resolution_reason = (
                    f"Superseded by higher-priority ({existing_priority}) canonical observation."
                )
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1
                counts.superseded_count += 1
                continue

            # Equal priority (or missing priority metadata): check if values agree or conflict.
            if not existing_sample.is_conflicted and _same_canonical_values(
                existing_sample,
                sample_dto.raw_value,
                sample_dto.normalized_value,
                sample_dto.target_unit_code,
            ):
                new_obs.resolution_status = "superseded_by_latest"
                new_obs.superseded_by_observation_id = existing_sample.winning_observation_id
                new_obs.resolution_reason = (
                    "Equal-priority observation matched existing canonical value."
                )
                db.add(new_obs)
                db.flush()
                obs_by_fp[fp] = new_obs
                obs_by_id[new_obs.id] = new_obs
                counts.observations_inserted += 1
                counts.superseded_count += 1
                continue

            # Equal priority with differing value -> flag conflict without silently overwriting.
            new_obs.resolution_status = "value_conflict"
            new_obs.resolution_reason = (
                f"Equal-priority conflicting value against canonical observation "
                f"{existing_sample.winning_observation_id}."
            )
            db.add(new_obs)
            db.flush()
            obs_by_fp[fp] = new_obs
            obs_by_id[new_obs.id] = new_obs
            counts.observations_inserted += 1

            if existing_winner_obs is not None and existing_winner_obs.resolution_status == "selected":
                existing_winner_obs.resolution_status = "value_conflict"
                existing_winner_obs.resolved_at_utc = now_utc

            if not existing_sample.is_conflicted:
                counts.canonical_conflicted += 1
            existing_sample.resolution_status = "conflicted"
            existing_sample.is_conflicted = True
            existing_sample.is_usable_for_official_kpi = False
            existing_sample.last_job_id = job.id
            existing_sample.validation_flags = _merge_flag(
                existing_sample.validation_flags,
                "VALUE_CONFLICT",
            )
            counts.conflict_count += 1
            quarantine_queue.append(
                _QuarantineCandidate(
                    source_id=str(payload["source_id"]),
                    meter_id=mp.meter_id,
                    meter_parameter_id=mp_id,
                    observation_id=new_obs.id,
                    source_measurement=payload["source_measurement"],  # type: ignore[arg-type]
                    source_meter_id=mp.meter_id,
                    source_meter_name=None,
                    source_field=str(payload["source_field"]),
                    source_timestamp_raw=payload["source_timestamp_raw"],  # type: ignore[arg-type]
                    timestamp_utc=ts_utc,
                    raw_value_text=_clip_text(payload["raw_value_text"], 500),
                    source_tags=payload["source_tags"],  # type: ignore[arg-type]
                    external_record_id=payload["external_record_id"],  # type: ignore[arg-type]
                    reason_code="value_conflict",
                    diagnostic_detail=new_obs.resolution_reason,
                    missing_config_hint=None,
                    resolution_status="open_conflict",
                    reprocess_eligible=True,
                )
            )

        # Pass 2: secondary outcomes (deduplicated, suppressed_by_priority, superseded_by_fallback)
        for outcome in ordered:
            if outcome.status not in _SECONDARY_OBSERVATION_STATUSES:
                continue

            payload = candidate_obs_payloads[outcome.record_index]
            fp = str(payload["observation_fingerprint"])
            existing_obs = obs_by_fp.get(fp)
            if existing_obs is not None:
                existing_obs.occurrence_count += 1
                existing_obs.last_seen_job_id = job.id
                existing_obs.last_seen_at_utc = now_utc
                counts.observations_deduplicated += 1
                continue

            current_sample = samples_by_key.get((mp_id, ts_utc))
            winner_obs_id = (
                current_sample.winning_observation_id if current_sample is not None else None
            )

            if outcome.status == "suppressed_by_priority":
                res_status = "superseded_by_priority"
                sup_id = winner_obs_id
            elif outcome.status == "superseded_by_fallback":
                res_status = "superseded_by_fallback"
                sup_id = winner_obs_id
            else:
                sample_flags = (
                    outcome.normalized_sample.validation_flags
                    if outcome.normalized_sample is not None
                    else []
                )
                if "DUPLICATE_TIMESTAMP_CONFLICT" in sample_flags:
                    res_status = "value_conflict"
                    sup_id = None
                else:
                    res_status = "superseded_by_latest"
                    sup_id = winner_obs_id

            sec_obs = TelemetrySourceObservation(
                ingestion_job_id=job.id,
                last_seen_job_id=job.id,
                resolution_status=res_status,
                resolution_reason=_clip_text(
                    outcome.diagnostic_message or outcome.diagnostic_detail or outcome.status,
                    500,
                ),
                resolved_at_utc=now_utc,
                superseded_by_observation_id=sup_id,
                **payload,
            )
            db.add(sec_obs)
            db.flush()
            obs_by_fp[fp] = sec_obs
            obs_by_id[sec_obs.id] = sec_obs
            counts.observations_inserted += 1

            if res_status == "value_conflict":
                counts.conflict_count += 1
                quarantine_queue.append(
                    _QuarantineCandidate(
                        source_id=str(payload["source_id"]),
                        meter_id=mp.meter_id,
                        meter_parameter_id=mp_id,
                        observation_id=sec_obs.id,
                        source_measurement=payload["source_measurement"],  # type: ignore[arg-type]
                        source_meter_id=mp.meter_id,
                        source_meter_name=None,
                        source_field=str(payload["source_field"]),
                        source_timestamp_raw=payload["source_timestamp_raw"],  # type: ignore[arg-type]
                        timestamp_utc=ts_utc,
                        raw_value_text=_clip_text(payload["raw_value_text"], 500),
                        source_tags=payload["source_tags"],  # type: ignore[arg-type]
                        external_record_id=payload["external_record_id"],  # type: ignore[arg-type]
                        reason_code="value_conflict",
                        diagnostic_detail="Conflicting duplicate timestamp in batch.",
                        missing_config_hint=None,
                        resolution_status="open_conflict",
                        reprocess_eligible=True,
                    )
                )
            else:
                counts.superseded_count += 1

        after_canonical_mutations = (
            counts.canonical_inserted
            + counts.canonical_updated
            + counts.canonical_conflicted
        )
        if (
            after_canonical_mutations > before_canonical_mutations
            and mp.reading_mode == "cumulative_register"
        ):
            changed_cumulative_timestamps_by_mp[mp_id].append(ts_utc)

    # Persist deduplicated quarantine records in one preloaded lookup.
    active_quarantine_errors = 0
    q_fingerprints: list[str] = []
    q_candidates_with_fp: list[tuple[str, _QuarantineCandidate]] = []
    for item in quarantine_queue:
        qfp = compute_quarantine_fingerprint(
            source_id=item.source_id,
            reason_code=item.reason_code,
            source_measurement=item.source_measurement,
            source_meter_id=item.source_meter_id,
            source_meter_name=item.source_meter_name,
            source_field=item.source_field,
            timestamp_utc=item.timestamp_utc,
            source_timestamp_raw=item.source_timestamp_raw,
            raw_value_text=item.raw_value_text,
            source_tags=item.source_tags,
        )
        q_fingerprints.append(qfp)
        q_candidates_with_fp.append((qfp, item))

    quarantine_by_fp: dict[str, QuarantinedTelemetryRecord] = {}
    if q_fingerprints:
        existing_q_rows = db.execute(
            select(QuarantinedTelemetryRecord).where(
                QuarantinedTelemetryRecord.quarantine_fingerprint.in_(
                    sorted(set(q_fingerprints))
                )
            )
        ).scalars().all()
        quarantine_by_fp = {
            row.quarantine_fingerprint: row for row in existing_q_rows
        }

    for qfp, item in q_candidates_with_fp:
        if item.resolution_status != "deferred_unmapped":
            active_quarantine_errors += 1

        existing_q = quarantine_by_fp.get(qfp)
        if existing_q is not None:
            existing_q.occurrence_count += 1
            existing_q.last_seen_job_id = job.id
            existing_q.last_seen_at_utc = now_utc
            counts.quarantined_deduplicated += 1
            continue

        new_q = QuarantinedTelemetryRecord(
            ingestion_job_id=job.id,
            last_seen_job_id=job.id,
            source_id=item.source_id,
            meter_id=item.meter_id,
            meter_parameter_id=item.meter_parameter_id,
            observation_id=item.observation_id,
            source_measurement=item.source_measurement,
            source_meter_id=item.source_meter_id,
            source_meter_name=item.source_meter_name,
            source_field=item.source_field,
            source_timestamp_raw=item.source_timestamp_raw,
            timestamp_utc=item.timestamp_utc,
            raw_value_text=item.raw_value_text,
            source_tags=item.source_tags,
            external_record_id=item.external_record_id,
            reason_code=item.reason_code,
            diagnostic_detail=item.diagnostic_detail,
            missing_config_hint=item.missing_config_hint,
            quarantine_fingerprint=qfp,
            resolution_status=item.resolution_status,
            reprocess_eligible=item.reprocess_eligible,
        )
        db.add(new_q)
        db.flush()
        quarantine_by_fp[qfp] = new_q
        counts.quarantined_inserted += 1

    if persist_cumulative_intervals and changed_cumulative_timestamps_by_mp:
        for mp_id in sorted(changed_cumulative_timestamps_by_mp):
            ts_list = changed_cumulative_timestamps_by_mp[mp_id]
            sync_cumulative_intervals_for_meter_parameter_in_transaction(
                db,
                meter_parameter=locked_mps[mp_id],
                start_time_utc=min(ts_list),
                end_time_utc=max(ts_list),
                ingestion_job_id=job.id,
                policy=cumulative_policy,
                dry_run=False,
            )

    db.flush()
    return counts, active_quarantine_errors


def _run_batch_with_retry(
    *,
    db: Session,
    max_retries: int,
    backoff_base_seconds: float,
    operation: Callable[[], tuple[TelemetryPersistenceBatchCounts, int]],
    sleep_fn: Callable[[float], None],
) -> tuple[TelemetryPersistenceBatchCounts, int, int]:
    """Execute a transactional batch operation with bounded retries on PG 40P01/40001."""
    retry_attempts = 0
    while True:
        try:
            counts, active_q_errors = operation()
            db.commit()
            return counts, active_q_errors, retry_attempts
        except Exception as exc:
            db.rollback()
            if is_retryable_postgres_error(exc) and retry_attempts < max_retries:
                retry_attempts += 1
                delay = (backoff_base_seconds * (2 ** (retry_attempts - 1))) + random.uniform(
                    0.0, 0.01
                )
                logger.warning(
                    "Retryable PostgreSQL concurrency error (%s); retry %d/%d.",
                    _extract_pg_sqlstate(exc),
                    retry_attempts,
                    max_retries,
                )
                if delay > 0:
                    sleep_fn(delay)
                continue
            raise


def _mark_job_failed_safely(
    db: Session,
    *,
    job_id: int,
    reason: str,
) -> TelemetryIngestionJob | None:
    try:
        job = db.get(TelemetryIngestionJob, job_id)
        if job is None:
            return None
        job.status = "failed"
        job.completed_at_utc = _utc_now()
        job.error_summary = {"failed_reason": _clip_text(reason, 500)}
        db.commit()
        return job
    except SQLAlchemyError:
        db.rollback()
        return None


def persist_telemetry_batch(
    db: Session,
    *,
    metadata: TelemetryJobMetadata,
    processing_result: TelemetryBatchProcessingResult,
    quarantined_records: Sequence[CsvQuarantinedRecord] = (),
    raw_records: Sequence[ProviderRawTelemetryRecord] = (),
    persist_cumulative_intervals: bool = False,
    cumulative_policy: CumulativeDeltaPolicy | None = None,
    max_retries: int = _DEFAULT_MAX_RETRY_ATTEMPTS,
    backoff_base_seconds: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> TelemetryPersistenceJobResult:
    """Persist one processed telemetry batch atomically with bounded PG retries.

    This entrypoint owns the `Session` transactions:
    1. Creates and commits the initial `TelemetryIngestionJob` (`running`).
    2. Executes observation, canonical sample, quarantine, and job finalization
       writes inside one atomic transaction with sorted `FOR UPDATE` locking and
       bounded retries only for PostgreSQL `40P01` and `40001`.
    3. Rolls back completely on failure and updates job status to `failed`.
    """
    if max_retries < 0:
        raise TelemetryPersistenceValidationError("max_retries must be non-negative.")

    try:
        job = create_ingestion_job(db, metadata=metadata)
        db.commit()
    except TelemetryPersistenceError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise TelemetryPersistenceConflictError(
            "Telemetry ingestion job violates a database constraint."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise TelemetryPersistenceDatabaseError("The database is unavailable.") from exc

    job_id = job.id

    def _attempt() -> tuple[TelemetryPersistenceBatchCounts, int]:
        loaded_job = db.get(TelemetryIngestionJob, job_id)
        assert loaded_job is not None
        counts, active_q_errors = persist_pipeline_batch_in_transaction(
            db,
            job=loaded_job,
            processing_result=processing_result,
            quarantined_records=quarantined_records,
            raw_records=raw_records,
            persist_cumulative_intervals=persist_cumulative_intervals,
            cumulative_policy=cumulative_policy,
        )
        finalize_ingestion_job(
            db,
            job=loaded_job,
            counts=counts,
            provider_errors=processing_result.provider_errors,
            active_quarantine_errors=active_q_errors,
        )
        return counts, active_q_errors

    try:
        counts, _, retries = _run_batch_with_retry(
            db=db,
            max_retries=max_retries,
            backoff_base_seconds=backoff_base_seconds,
            operation=_attempt,
            sleep_fn=sleep_fn,
        )
    except TelemetryPersistenceError as exc:
        _mark_job_failed_safely(db, job_id=job_id, reason=str(exc))
        raise
    except IntegrityError as exc:
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise TelemetryPersistenceConflictError(
            "Telemetry persistence batch violated a database integrity constraint."
        ) from exc
    except SQLAlchemyError as exc:
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise TelemetryPersistenceDatabaseError(
            "Telemetry persistence failed due to a database error."
        ) from exc
    except Exception as exc:
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise

    final_job = db.get(TelemetryIngestionJob, job_id)
    assert final_job is not None
    return TelemetryPersistenceJobResult(
        job_id=final_job.id,
        source_id=final_job.source_id,
        plant_id=final_job.plant_id,
        job_type=final_job.job_type,  # type: ignore[arg-type]
        ingestion_mode=final_job.ingestion_mode,  # type: ignore[arg-type]
        status=final_job.status,  # type: ignore[arg-type]
        started_at_utc=_ensure_utc(final_job.started_at_utc) or _utc_now(),
        completed_at_utc=_ensure_utc(final_job.completed_at_utc),
        retry_attempts=retries,
        counts=counts,
        error_summary=final_job.error_summary,
    )


def persist_telemetry_batches(
    db: Session,
    *,
    metadata: TelemetryJobMetadata,
    batches: Sequence[tuple[TelemetryBatchProcessingResult, Sequence[CsvQuarantinedRecord], Sequence[ProviderRawTelemetryRecord]]],
    persist_cumulative_intervals: bool = False,
    cumulative_policy: CumulativeDeltaPolicy | None = None,
    max_retries: int = _DEFAULT_MAX_RETRY_ATTEMPTS,
    backoff_base_seconds: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> TelemetryPersistenceJobResult:
    """Persist multiple pipeline batches under a single `TelemetryIngestionJob`.

    Each batch commits atomically with sorted `FOR UPDATE` locking and bounded
    retries on `40P01`/`40001`, updating job counters cumulatively across batches.
    """
    if max_retries < 0:
        raise TelemetryPersistenceValidationError("max_retries must be non-negative.")

    try:
        job = create_ingestion_job(db, metadata=metadata)
        db.commit()
    except TelemetryPersistenceError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise TelemetryPersistenceConflictError(
            "Telemetry ingestion job violates a database constraint."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise TelemetryPersistenceDatabaseError("The database is unavailable.") from exc

    job_id = job.id
    aggregate_counts = TelemetryPersistenceBatchCounts()
    total_retries = 0
    all_provider_errors: list[ProviderSourceError] = []
    total_active_q_errors = 0

    try:
        for processing_result, csv_quarantined, raw_recs in batches:
            all_provider_errors.extend(processing_result.provider_errors)

            def _attempt_one(
                res: TelemetryBatchProcessingResult = processing_result,
                cq: Sequence[CsvQuarantinedRecord] = csv_quarantined,
                rr: Sequence[ProviderRawTelemetryRecord] = raw_recs,
            ) -> tuple[TelemetryPersistenceBatchCounts, int]:
                loaded_job = db.get(TelemetryIngestionJob, job_id)
                assert loaded_job is not None
                batch_counts, active_q = persist_pipeline_batch_in_transaction(
                    db,
                    job=loaded_job,
                    processing_result=res,
                    quarantined_records=cq,
                    raw_records=rr,
                    persist_cumulative_intervals=persist_cumulative_intervals,
                    cumulative_policy=cumulative_policy,
                )
                loaded_job.total_records_scanned += batch_counts.total_records_scanned
                loaded_job.accepted_count += batch_counts.accepted_count
                loaded_job.rejected_count += batch_counts.rejected_count
                loaded_job.quarantined_count += (
                    batch_counts.quarantined_inserted + batch_counts.quarantined_deduplicated
                )
                loaded_job.duplicate_count += batch_counts.observations_deduplicated
                loaded_job.superseded_count += batch_counts.superseded_count
                loaded_job.conflict_count += batch_counts.conflict_count
                db.flush()
                return batch_counts, active_q

            batch_counts, active_q, batch_retries = _run_batch_with_retry(
                db=db,
                max_retries=max_retries,
                backoff_base_seconds=backoff_base_seconds,
                operation=_attempt_one,
                sleep_fn=sleep_fn,
            )
            total_retries += batch_retries
            total_active_q_errors += active_q
            aggregate_counts.total_records_scanned += batch_counts.total_records_scanned
            aggregate_counts.observations_inserted += batch_counts.observations_inserted
            aggregate_counts.observations_deduplicated += batch_counts.observations_deduplicated
            aggregate_counts.canonical_inserted += batch_counts.canonical_inserted
            aggregate_counts.canonical_updated += batch_counts.canonical_updated
            aggregate_counts.canonical_conflicted += batch_counts.canonical_conflicted
            aggregate_counts.accepted_count += batch_counts.accepted_count
            aggregate_counts.rejected_count += batch_counts.rejected_count
            aggregate_counts.quarantined_inserted += batch_counts.quarantined_inserted
            aggregate_counts.quarantined_deduplicated += batch_counts.quarantined_deduplicated
            aggregate_counts.superseded_count += batch_counts.superseded_count
            aggregate_counts.conflict_count += batch_counts.conflict_count
            aggregate_counts.locked_meter_parameter_ids = sorted(
                set(aggregate_counts.locked_meter_parameter_ids)
                | set(batch_counts.locked_meter_parameter_ids)
            )

        loaded_job = db.get(TelemetryIngestionJob, job_id)
        assert loaded_job is not None
        finalize_ingestion_job(
            db,
            job=loaded_job,
            counts=TelemetryPersistenceBatchCounts(),
            provider_errors=all_provider_errors,
            active_quarantine_errors=total_active_q_errors,
        )
        db.commit()
    except TelemetryPersistenceError as exc:
        db.rollback()
        _mark_job_failed_safely(db, job_id=job_id, reason=str(exc))
        raise
    except IntegrityError as exc:
        db.rollback()
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise TelemetryPersistenceConflictError(
            "Telemetry persistence batch violated a database integrity constraint."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise TelemetryPersistenceDatabaseError(
            "Telemetry persistence failed due to a database error."
        ) from exc
    except Exception as exc:
        db.rollback()
        _mark_job_failed_safely(db, job_id=job_id, reason=type(exc).__name__)
        raise

    final_job = db.get(TelemetryIngestionJob, job_id)
    assert final_job is not None
    return TelemetryPersistenceJobResult(
        job_id=final_job.id,
        source_id=final_job.source_id,
        plant_id=final_job.plant_id,
        job_type=final_job.job_type,  # type: ignore[arg-type]
        ingestion_mode=final_job.ingestion_mode,  # type: ignore[arg-type]
        status=final_job.status,  # type: ignore[arg-type]
        started_at_utc=_ensure_utc(final_job.started_at_utc) or _utc_now(),
        completed_at_utc=_ensure_utc(final_job.completed_at_utc),
        retry_attempts=total_retries,
        counts=aggregate_counts,
        error_summary=final_job.error_summary,
    )
