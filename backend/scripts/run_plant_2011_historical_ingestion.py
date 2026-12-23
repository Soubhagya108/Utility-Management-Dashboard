"""Controlled CLI runner for Plant 2011 historical telemetry ingestion (Milestone 4F).

Architecture path:
    Historical CSV Simulator (CsvTelemetryReplayAdapter)
    -> Provider-independent Pipeline (process_raw_telemetry_batch)
    -> Mapping Resolver & Normalization & Quality Validation
    -> PostgreSQL Persistence Service (persist_telemetry_batches)

Defaults strictly to ``dry-run`` mode. Persistence requires BOTH
``--mode persist`` and ``--confirm INGEST-PLANT-2011-PILOT`` plus passing
database identity, Alembic revision, master-data, source-integrity, and
pilot-boundary safeguards.

Run from the backend directory:
    .\\.venv\\Scripts\\python.exe -m scripts.run_plant_2011_historical_ingestion
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sys
from typing import Sequence

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.database.session import dispose_engine, get_database_url
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.telemetry_csv_replay import CsvQuarantinedRecord, CsvSeriesMappingCandidate
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    TelemetryBatchProcessingResult,
    TelemetrySeriesTarget,
)
from app.schemas.telemetry_persistence import (
    TelemetryJobMetadata,
    TelemetryPersistenceJobResult,
)
from app.services.telemetry_csv_replay import (
    CsvSeriesLookup,
    CsvTelemetryReplayAdapter,
    build_csv_series_lookup_from_db,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batches


logger = logging.getLogger("scripts.run_plant_2011_historical_ingestion")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV_PATH = (
    REPO_ROOT
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z"
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv"
)
DEFAULT_JSON_PATH = (
    REPO_ROOT
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z"
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json"
)

EXPECTED_DB_NAME = "utility_dashboard_test"
EXPECTED_ALEMBIC_REVISION = "0006_telemetry_persistence"
EXPECTED_PLANT_ID = "2011"
EXPECTED_PLANT_CODE = "2011"
EXPECTED_PLANT_NAME = "Plant 2011"
EXPECTED_SOURCE_ID = "SRC-PLANT2011-INFLUX-HIST"
EXPECTED_SOURCE_NAME = "Plant 2011 Historical InfluxDB Simulator"
EXPECTED_SOURCE_BUCKET = "NMPL_COMPLEX_EMS"
EXPECTED_MEASUREMENT = "ENERGY_DATA/2011"

EXPECTED_CSV_SHA256 = (
    "2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7"
)
EXPECTED_JSON_SHA256 = (
    "c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4"
)
EXPECTED_CSV_ROW_COUNT = 30359

PILOT_START_UTC = datetime(2026, 12, 20, 7, 8, 26, tzinfo=timezone.utc)
PILOT_END_UTC = datetime(2026, 12, 21, 7, 8, 27, tzinfo=timezone.utc)
CONFIRMATION_TOKEN = "INGEST-PLANT-2011-PILOT"
DEFAULT_BATCH_SIZE = 2000

APPROVED_METER_NAMES: dict[str, str] = {
    "2": "Plant_SSC_1",
    "4": "EOT-5/6/7",
    "16": "WBL_1_Coil_Feed_Line",
    "21": "Tool_Room",
}
APPROVED_METER_EXPECTED_COUNTS: dict[str, int] = {
    "2": 125,
    "4": 125,
    "16": 95,
    "21": 125,
}
APPROVED_FIELD_TO_PARAMETER: dict[str, str] = {
    "ActivePowerAVG": "active_power",
    "ReactivePowerAVG": "reactive_power",
    "ApparentPowerAVG": "apparent_power",
    "PowerFactorAVG": "power_factor",
    "Frequency": "frequency",
}
APPROVED_PARAMETER_EXPECTED_COUNTS: dict[str, int] = {
    "active_power": 94,
    "reactive_power": 94,
    "apparent_power": 94,
    "power_factor": 94,
    "frequency": 94,
}
EXPECTED_PILOT_OBSERVATION_COUNT = 470

_PERSISTENCE_TABLES: tuple[str, ...] = (
    "telemetry_ingestion_jobs",
    "telemetry_source_observations",
    "normalized_telemetry_samples",
    "cumulative_register_intervals",
    "quarantined_telemetry_records",
)

_EXCLUDED_NON_PILOT_REASONS = frozenset(
    {
        "unmapped_meter",
        "unmapped_field",
        "conflicting_meter_identity",
        "missing_meter_identity",
    }
)
_PILOT_GENUINE_QUARANTINE_REASONS = frozenset(
    {
        "malformed_timestamp",
        "malformed_tags_json",
        "outside_effective_window",
        "draft_mapping_only",
        "ambiguous_series_mapping",
    }
)


class RunnerPreflightError(RuntimeError):
    """Raised when database, source-file, confirmation, or boundary safeguards fail."""


@dataclass(slots=True)
class SourceIntegrityVerification:
    """Verified checksums, row count, and manifest metadata."""

    csv_path: Path
    json_path: Path
    csv_sha256: str
    json_sha256: str
    csv_row_count: int
    manifest_bucket: str
    manifest_measurement: str


@dataclass(slots=True)
class DatabasePreflightVerification:
    """Verified target database identity, revision, master data, and baseline counts."""

    database_name: str
    alembic_revision: str | None
    approved_meter_parameter_ids: set[int]
    mp_id_to_meter_id: dict[int, str]
    mp_id_to_parameter_code: dict[int, str]
    persistence_table_counts: dict[str, int]


@dataclass(slots=True)
class PilotExecutionSummary:
    """Structured execution report emitted by both dry-run and persist runs."""

    mode: str
    database_name: str
    source_id: str
    plant_id: str
    start_time_utc: datetime
    end_time_utc: datetime
    source_integrity: SourceIntegrityVerification
    batches_executed: int = 0
    total_csv_rows_read: int = 0
    outside_window_rows: int = 0
    pilot_records_submitted: int = 0
    pilot_normalized_count: int = 0
    pilot_usable_count: int = 0
    pilot_unusable_count: int = 0
    pilot_duplicate_rows: int = 0
    pilot_genuine_quarantined_count: int = 0
    excluded_out_of_scope_count: int = 0
    excluded_reason_counts: dict[str, int] = field(default_factory=dict)
    per_meter_counts: dict[str, int] = field(default_factory=dict)
    per_parameter_counts: dict[str, int] = field(default_factory=dict)
    outcome_counts: dict[str, int] = field(default_factory=dict)
    persistence_result: TelemetryPersistenceJobResult | None = None
    persisted_to_database: bool = False


def compute_file_sha256(file_path: Path) -> str:
    """Compute lowercase hex SHA-256 checksum streaming in 64 KiB chunks."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def parse_utc_timestamp(raw_value: str, label: str) -> datetime:
    """Parse an ISO-8601 timestamp string and require explicit timezone awareness."""
    text_val = raw_value.strip()
    if not text_val:
        raise RunnerPreflightError(f"{label} timestamp must not be empty.")
    try:
        dt = datetime.fromisoformat(text_val)
    except ValueError as exc:
        raise RunnerPreflightError(f"Invalid {label} timestamp '{raw_value}'.") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise RunnerPreflightError(
            f"{label} timestamp '{raw_value}' must include an explicit UTC offset or 'Z'."
        )
    return dt.astimezone(timezone.utc)


def verify_source_integrity(
    *,
    csv_path: Path,
    json_path: Path,
    expected_csv_sha256: str = EXPECTED_CSV_SHA256,
    expected_json_sha256: str = EXPECTED_JSON_SHA256,
    expected_row_count: int = EXPECTED_CSV_ROW_COUNT,
    expected_measurement: str = EXPECTED_MEASUREMENT,
    expected_bucket: str = EXPECTED_SOURCE_BUCKET,
) -> SourceIntegrityVerification:
    """Verify CSV and JSON existence, SHA-256 checksums, manifest, and data row count."""
    if not csv_path.is_file():
        raise RunnerPreflightError(f"Source CSV file does not exist: {csv_path}")
    if not json_path.is_file():
        raise RunnerPreflightError(f"Source JSON manifest does not exist: {json_path}")

    actual_csv_sha = compute_file_sha256(csv_path)
    if actual_csv_sha.lower() != expected_csv_sha256.lower():
        raise RunnerPreflightError(
            f"CSV SHA-256 mismatch: expected {expected_csv_sha256}, got {actual_csv_sha}."
        )

    actual_json_sha = compute_file_sha256(json_path)
    if actual_json_sha.lower() != expected_json_sha256.lower():
        raise RunnerPreflightError(
            f"JSON SHA-256 mismatch: expected {expected_json_sha256}, got {actual_json_sha}."
        )

    try:
        manifest = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RunnerPreflightError(f"Failed to parse JSON manifest: {exc}") from exc

    manifest_bucket = str(manifest.get("bucket") or "")
    manifest_measurement = str(manifest.get("measurement") or "")
    if manifest_bucket != expected_bucket:
        raise RunnerPreflightError(
            f"JSON manifest bucket '{manifest_bucket}' != expected '{expected_bucket}'."
        )
    if manifest_measurement != expected_measurement:
        raise RunnerPreflightError(
            f"JSON manifest measurement '{manifest_measurement}' != expected '{expected_measurement}'."
        )

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            raise RunnerPreflightError("Source CSV is empty (missing header).")
        row_count = sum(1 for _ in reader)

    if row_count != expected_row_count:
        raise RunnerPreflightError(
            f"CSV row count mismatch: expected {expected_row_count}, got {row_count}."
        )

    return SourceIntegrityVerification(
        csv_path=csv_path,
        json_path=json_path,
        csv_sha256=actual_csv_sha,
        json_sha256=actual_json_sha,
        csv_row_count=row_count,
        manifest_bucket=manifest_bucket,
        manifest_measurement=manifest_measurement,
    )


def verify_database_preflight(
    db: Session,
    *,
    expected_db_name: str = EXPECTED_DB_NAME,
    expected_alembic_revision: str | None = EXPECTED_ALEMBIC_REVISION,
    plant_id: str = EXPECTED_PLANT_ID,
    source_id: str = EXPECTED_SOURCE_ID,
    require_empty_persistence_tables: bool = True,
    require_postgres: bool = True,
) -> DatabasePreflightVerification:
    """Verify database identity, revision, pilot master data, and baseline table state."""
    bind = db.get_bind()
    dialect_name = bind.dialect.name
    if require_postgres and dialect_name != "postgresql":
        raise RunnerPreflightError(
            f"Refusing execution on non-PostgreSQL dialect '{dialect_name}'."
        )

    if dialect_name == "postgresql":
        actual_db_name = str(
            db.execute(text("SELECT current_database()")).scalar_one()
        )
        if actual_db_name != expected_db_name:
            raise RunnerPreflightError(
                f"Connected database '{actual_db_name}' does not match expected "
                f"target '{expected_db_name}'."
            )
    else:
        actual_db_name = "sqlite"

    insp = inspect(bind)
    for tbl in _PERSISTENCE_TABLES:
        if not insp.has_table(tbl):
            raise RunnerPreflightError(f"Required telemetry persistence table '{tbl}' is missing.")

    alembic_revision: str | None = None
    if expected_alembic_revision is not None:
        if not insp.has_table("alembic_version"):
            raise RunnerPreflightError("Missing 'alembic_version' table in target database.")
        revs = [
            row[0]
            for row in db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        ]
        if revs != [expected_alembic_revision]:
            raise RunnerPreflightError(
                f"Alembic revision mismatch: expected [{expected_alembic_revision}], got {revs}."
            )
        alembic_revision = revs[0]

    table_counts = {
        tbl: int(db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one())
        for tbl in _PERSISTENCE_TABLES
    }
    if require_empty_persistence_tables:
        non_empty = {t: c for t, c in table_counts.items() if c != 0}
        if non_empty:
            raise RunnerPreflightError(
                f"Telemetry persistence tables are not empty at baseline: {non_empty}. "
                "Use --allow-replay for explicit idempotent re-runs."
            )

    plant = db.get(Plant, plant_id)
    if plant is None or not plant.is_active or plant.plant_name != EXPECTED_PLANT_NAME:
        raise RunnerPreflightError(
            f"Expected active Plant '{plant_id}' ('{EXPECTED_PLANT_NAME}') was not verified."
        )

    source = db.get(TelemetrySource, source_id)
    if (
        source is None
        or not source.is_active
        or source.source_name != EXPECTED_SOURCE_NAME
        or source.influx_bucket != EXPECTED_SOURCE_BUCKET
        or source.default_timezone != "UTC"
    ):
        raise RunnerPreflightError(
            f"Expected active TelemetrySource '{source_id}' was not verified."
        )

    meters = (
        db.execute(select(Meter).where(Meter.plant_id == plant_id))
        .scalars()
        .all()
    )
    meters_by_id = {m.meter_id: m for m in meters}
    if not set(APPROVED_METER_NAMES).issubset(meters_by_id):
        raise RunnerPreflightError(
            f"Registered meters under plant '{plant_id}' {sorted(meters_by_id)} do not include "
            f"all approved pilot meters {sorted(APPROVED_METER_NAMES)}."
        )
    for mid, expected_name in APPROVED_METER_NAMES.items():
        m_obj = meters_by_id[mid]
        if (
            not m_obj.is_active
            or m_obj.meter_name != expected_name
            or m_obj.include_in_plant_total
        ):
            raise RunnerPreflightError(
                f"Meter '{mid}' configuration failed pilot verification."
            )

    mp_rows = (
        db.execute(
            select(MeterParameter).where(
                MeterParameter.meter_id.in_(sorted(APPROVED_METER_NAMES))
            )
        )
        .scalars()
        .all()
    )
    approved_mps = [
        mp
        for mp in mp_rows
        if mp.parameter_code in APPROVED_PARAMETER_EXPECTED_COUNTS and mp.is_active
    ]
    if len(approved_mps) != 20:
        raise RunnerPreflightError(
            f"Expected 20 active approved pilot MeterParameters, found {len(approved_mps)}."
        )

    approved_mp_ids = {mp.id for mp in approved_mps}
    mp_id_to_meter = {mp.id: mp.meter_id for mp in approved_mps}
    mp_id_to_param = {mp.id: mp.parameter_code for mp in approved_mps}

    active_mappings = (
        db.execute(
            select(MeterParameterMapping).where(
                MeterParameterMapping.meter_parameter_id.in_(sorted(approved_mp_ids)),
                MeterParameterMapping.source_id == source_id,
                MeterParameterMapping.is_active.is_(True),
                MeterParameterMapping.mapping_status == "verified",
            )
        )
        .scalars()
        .all()
    )
    if len(active_mappings) != 20:
        raise RunnerPreflightError(
            f"Expected 20 verified active pilot mappings for source '{source_id}', "
            f"found {len(active_mappings)}."
        )

    return DatabasePreflightVerification(
        database_name=actual_db_name,
        alembic_revision=alembic_revision,
        approved_meter_parameter_ids=approved_mp_ids,
        mp_id_to_meter_id=mp_id_to_meter,
        mp_id_to_parameter_code=mp_id_to_param,
        persistence_table_counts=table_counts,
    )


def filter_pilot_series_lookup(
    full_lookup: CsvSeriesLookup,
) -> tuple[CsvSeriesLookup, list[TelemetrySeriesTarget]]:
    """Restrict `CsvSeriesLookup` strictly to approved Plant 2011 pilot meters and fields."""
    filtered_candidates: list[CsvSeriesMappingCandidate] = []
    targets: list[TelemetrySeriesTarget] = []
    seen_targets: set[tuple[int, str | None, str | None]] = set()

    for candidates in full_lookup.candidates_by_series.values():
        for cand in candidates:
            if cand.meter_id not in APPROVED_METER_NAMES:
                continue
            if cand.parameter_code not in APPROVED_PARAMETER_EXPECTED_COUNTS:
                continue
            if (
                cand.source_measurement != EXPECTED_MEASUREMENT
                or cand.source_field not in APPROVED_FIELD_TO_PARAMETER
                or APPROVED_FIELD_TO_PARAMETER[cand.source_field] != cand.parameter_code
            ):
                continue
            filtered_candidates.append(cand)
            tgt_key = (cand.meter_parameter_id, cand.source_measurement, cand.source_field)
            if tgt_key not in seen_targets:
                seen_targets.add(tgt_key)
                targets.append(
                    TelemetrySeriesTarget(
                        meter_parameter_id=cand.meter_parameter_id,
                        source_measurement=cand.source_measurement,
                        source_field=cand.source_field,
                        source_tag_filters=cand.source_tag_filters,
                    )
                )

    pilot_lookup = CsvSeriesLookup.from_candidates(
        source_id=full_lookup.source_id,
        candidates=filtered_candidates,
        registered_meters=dict(APPROVED_METER_NAMES),
        source_timezone=full_lookup.source_timezone,
        include_draft=False,
    )
    return pilot_lookup, targets


def _split_quarantined_for_pilot_policy(
    quarantined_records: Sequence[CsvQuarantinedRecord],
    *,
    excluded_reasons_counter: Counter[str],
) -> tuple[list[CsvQuarantinedRecord], int]:
    """Keep excluded out-of-scope rows out of DB while preserving genuine pilot errors."""
    pilot_genuine: list[CsvQuarantinedRecord] = []
    excluded_count = 0
    for q in quarantined_records:
        if q.reason in _EXCLUDED_NON_PILOT_REASONS:
            excluded_reasons_counter[q.reason] += 1
            excluded_count += 1
            continue
        is_pilot_series = (
            q.csv_meter_id in APPROVED_METER_NAMES
            and q.field in APPROVED_FIELD_TO_PARAMETER
        )
        if is_pilot_series and q.reason in _PILOT_GENUINE_QUARANTINE_REASONS:
            pilot_genuine.append(q)
        else:
            excluded_reasons_counter[q.reason] += 1
            excluded_count += 1
    return pilot_genuine, excluded_count


def execute_pilot_ingestion(
    db: Session,
    *,
    mode: str = "dry-run",
    confirm: str | None = None,
    expected_db_name: str = EXPECTED_DB_NAME,
    expected_alembic_revision: str | None = EXPECTED_ALEMBIC_REVISION,
    csv_path: Path = DEFAULT_CSV_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    expected_csv_sha256: str = EXPECTED_CSV_SHA256,
    expected_json_sha256: str = EXPECTED_JSON_SHA256,
    expected_row_count: int = EXPECTED_CSV_ROW_COUNT,
    source_id: str = EXPECTED_SOURCE_ID,
    plant_id: str = EXPECTED_PLANT_ID,
    start_time_utc: datetime = PILOT_START_UTC,
    end_time_utc: datetime = PILOT_END_UTC,
    batch_size: int = DEFAULT_BATCH_SIZE,
    require_empty_persistence_tables: bool = True,
    require_postgres: bool = True,
    enforce_expected_pilot_counts: bool = True,
) -> PilotExecutionSummary:
    """Execute controlled Plant 2011 ingestion in ``dry-run`` or ``persist`` mode."""
    if mode not in ("dry-run", "persist"):
        raise RunnerPreflightError(f"Unsupported mode '{mode}'. Expected 'dry-run' or 'persist'.")
    if mode == "persist" and confirm != CONFIRMATION_TOKEN:
        raise RunnerPreflightError(
            "Persist mode requires explicit confirmation token "
            f"--confirm {CONFIRMATION_TOKEN}."
        )
    if start_time_utc.tzinfo is None or end_time_utc.tzinfo is None:
        raise RunnerPreflightError("start_time_utc and end_time_utc must be timezone-aware.")
    if start_time_utc >= end_time_utc:
        raise RunnerPreflightError("start_time_utc must precede end_time_utc.")

    integrity = verify_source_integrity(
        csv_path=csv_path,
        json_path=json_path,
        expected_csv_sha256=expected_csv_sha256,
        expected_json_sha256=expected_json_sha256,
        expected_row_count=expected_row_count,
    )
    db_check = verify_database_preflight(
        db,
        expected_db_name=expected_db_name,
        expected_alembic_revision=expected_alembic_revision,
        plant_id=plant_id,
        source_id=source_id,
        require_empty_persistence_tables=require_empty_persistence_tables,
        require_postgres=require_postgres,
    )

    full_lookup = build_csv_series_lookup_from_db(
        db,
        source_id=source_id,
        plant_id=plant_id,
        include_draft=False,
    )
    pilot_lookup, pilot_targets = filter_pilot_series_lookup(full_lookup)
    if len(pilot_targets) != 20:
        raise RunnerPreflightError(
            f"Expected 20 pilot targets after strict filtering, got {len(pilot_targets)}."
        )

    adapter = CsvTelemetryReplayAdapter(
        csv_path=csv_path,
        source_id=source_id,
        series_lookup=pilot_lookup,
        expected_meter_names=APPROVED_METER_NAMES,
        default_source_timezone="UTC",
        localize_naive_timestamps=False,
        max_batch_records=batch_size,
    )

    total_rows = [0]
    outside_window = [0]
    excluded_reasons: Counter[str] = Counter()
    excluded_total = 0
    genuine_quarantined_total = 0
    per_meter_counts: Counter[str] = Counter()
    per_param_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    duplicate_rows_count = 0
    normalized_total = 0
    usable_total = 0
    unusable_total = 0
    records_submitted = 0
    batches_executed = 0

    batches_for_persistence: list[
        tuple[
            TelemetryBatchProcessingResult,
            Sequence[CsvQuarantinedRecord],
            Sequence[ProviderRawTelemetryRecord],
        ]
    ] = []

    for batch in adapter.iter_batches(
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
        targets=pilot_targets,
        batch_size=batch_size,
        outside_window_counter=outside_window,
        total_rows_counter=total_rows,
    ):
        batches_executed += 1
        raw_records = list(batch.batch_response.records)
        # Strict double-guard: ensure every raw record belongs strictly to the 20 pilot MPs.
        for rec in raw_records:
            if rec.meter_parameter_id not in db_check.approved_meter_parameter_ids:
                raise RunnerPreflightError(
                    f"Unexpected non-pilot meter_parameter_id {rec.meter_parameter_id} in batch."
                )
            if rec.source_field not in APPROVED_FIELD_TO_PARAMETER:
                raise RunnerPreflightError(
                    f"Unexpected non-pilot source_field '{rec.source_field}' in batch."
                )
            per_meter_counts[db_check.mp_id_to_meter_id[rec.meter_parameter_id]] += 1
            per_param_counts[db_check.mp_id_to_parameter_code[rec.meter_parameter_id]] += 1

        records_submitted += len(raw_records)
        duplicate_rows_count += len(batch.duplicate_observations)
        pilot_genuine_q, batch_excluded = _split_quarantined_for_pilot_policy(
            batch.quarantined_records,
            excluded_reasons_counter=excluded_reasons,
        )
        excluded_total += batch_excluded
        genuine_quarantined_total += len(pilot_genuine_q)

        processed = process_raw_telemetry_batch(
            db,
            raw_records,
            fallback_policy="on_missing_primary",
            localize_naive_timestamps=False,
            provider_errors=(),
        )
        for status_key, cnt in processed.outcome_counts.items():
            outcome_counts[status_key] += cnt

        norm_cnt = len(processed.normalized_samples)
        usable_cnt = sum(
            1 for s in processed.normalized_samples if s.is_usable_for_official_kpi
        )
        normalized_total += norm_cnt
        usable_total += usable_cnt
        unusable_total += norm_cnt - usable_cnt

        if raw_records or pilot_genuine_q or processed.provider_errors:
            batches_for_persistence.append((processed, pilot_genuine_q, raw_records))

    if enforce_expected_pilot_counts:
        if records_submitted != EXPECTED_PILOT_OBSERVATION_COUNT:
            raise RunnerPreflightError(
                f"Pilot record count mismatch: expected {EXPECTED_PILOT_OBSERVATION_COUNT}, "
                f"got {records_submitted} (outside_window_rows={outside_window[0]}). "
                "Verify time window [2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)."
            )
        if dict(per_meter_counts) != APPROVED_METER_EXPECTED_COUNTS:
            raise RunnerPreflightError(
                f"Per-meter pilot count mismatch: expected {APPROVED_METER_EXPECTED_COUNTS}, "
                f"got {dict(sorted(per_meter_counts.items()))}."
            )
        if dict(per_param_counts) != APPROVED_PARAMETER_EXPECTED_COUNTS:
            raise RunnerPreflightError(
                f"Per-parameter pilot count mismatch: expected "
                f"{APPROVED_PARAMETER_EXPECTED_COUNTS}, got {dict(sorted(per_param_counts.items()))}."
            )

    summary = PilotExecutionSummary(
        mode=mode,
        database_name=db_check.database_name,
        source_id=source_id,
        plant_id=plant_id,
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
        source_integrity=integrity,
        batches_executed=batches_executed,
        total_csv_rows_read=total_rows[0],
        outside_window_rows=outside_window[0],
        pilot_records_submitted=records_submitted,
        pilot_normalized_count=normalized_total,
        pilot_usable_count=usable_total,
        pilot_unusable_count=unusable_total,
        pilot_duplicate_rows=duplicate_rows_count,
        pilot_genuine_quarantined_count=genuine_quarantined_total,
        excluded_out_of_scope_count=excluded_total,
        excluded_reason_counts=dict(sorted(excluded_reasons.items())),
        per_meter_counts=dict(sorted(per_meter_counts.items())),
        per_parameter_counts=dict(sorted(per_param_counts.items())),
        outcome_counts=dict(sorted(outcome_counts.items())),
    )

    if mode == "dry-run":
        db.rollback()
        return summary

    # Persist mode: rollback read-only preflight transaction cleanly before job writes.
    db.rollback()
    job_metadata = TelemetryJobMetadata(
        source_id=source_id,
        plant_id=plant_id,
        job_type="csv_replay",
        ingestion_mode="persist",
        source_reference=csv_path.name,
        source_checksum_sha256=integrity.csv_sha256,
        window_start_utc=start_time_utc,
        window_end_utc=end_time_utc,
    )
    persistence_result = persist_telemetry_batches(
        db,
        metadata=job_metadata,
        batches=batches_for_persistence,
    )
    summary.persistence_result = persistence_result
    summary.persisted_to_database = True
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Controlled Plant 2011 historical telemetry ingestion runner. "
            "Defaults to non-persistent dry-run mode."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("dry-run", "persist"),
        default="dry-run",
        help="Execution mode (default: dry-run).",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        help=(
            f"Explicit confirmation token required for --mode persist "
            f"({CONFIRMATION_TOKEN})."
        ),
    )
    parser.add_argument(
        "--expected-db",
        default=EXPECTED_DB_NAME,
        help=f"Expected target PostgreSQL database name (default: {EXPECTED_DB_NAME}).",
    )
    parser.add_argument(
        "--csv-path",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help="Path to historical Plant 2011 CSV export.",
    )
    parser.add_argument(
        "--json-path",
        type=Path,
        default=DEFAULT_JSON_PATH,
        help="Path to historical Plant 2011 JSON manifest.",
    )
    parser.add_argument(
        "--start-utc",
        default=PILOT_START_UTC.isoformat().replace("+00:00", "Z"),
        help="Inclusive UTC window start timestamp.",
    )
    parser.add_argument(
        "--end-utc",
        default=PILOT_END_UTC.isoformat().replace("+00:00", "Z"),
        help="Exclusive UTC window end timestamp.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Maximum records per ingestion batch (default: {DEFAULT_BATCH_SIZE}).",
    )
    parser.add_argument(
        "--allow-replay",
        action="store_true",
        help="Allow execution when telemetry persistence tables already contain rows.",
    )
    return parser


def _print_summary(summary: PilotExecutionSummary) -> None:
    payload = {
        "mode": summary.mode,
        "persisted_to_database": summary.persisted_to_database,
        "database_name": summary.database_name,
        "source_id": summary.source_id,
        "plant_id": summary.plant_id,
        "window_utc": [
            summary.start_time_utc.isoformat(),
            summary.end_time_utc.isoformat(),
        ],
        "csv_sha256": summary.source_integrity.csv_sha256,
        "json_sha256": summary.source_integrity.json_sha256,
        "csv_row_count": summary.source_integrity.csv_row_count,
        "batches_executed": summary.batches_executed,
        "outside_window_rows": summary.outside_window_rows,
        "pilot_records_submitted": summary.pilot_records_submitted,
        "pilot_normalized_count": summary.pilot_normalized_count,
        "pilot_usable_count": summary.pilot_usable_count,
        "pilot_unusable_count": summary.pilot_unusable_count,
        "pilot_genuine_quarantined_count": summary.pilot_genuine_quarantined_count,
        "excluded_out_of_scope_count": summary.excluded_out_of_scope_count,
        "excluded_reason_counts": summary.excluded_reason_counts,
        "per_meter_counts": summary.per_meter_counts,
        "per_parameter_counts": summary.per_parameter_counts,
        "outcome_counts": summary.outcome_counts,
        "persistence_job": (
            summary.persistence_result.model_dump(mode="json")
            if summary.persistence_result is not None
            else None
        ),
    }
    print(json.dumps(payload, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    engine: Engine | None = None
    try:
        start_dt = parse_utc_timestamp(args.start_utc, "start-utc")
        end_dt = parse_utc_timestamp(args.end_utc, "end-utc")
        db_url = get_database_url()
        logger.info(
            "Starting Plant 2011 ingestion runner in mode=%s targeting %s.",
            args.mode,
            db_url.render_as_string(hide_password=True),
        )
        engine = create_engine(db_url, pool_pre_ping=True)
        with Session(bind=engine, expire_on_commit=False) as db:
            summary = execute_pilot_ingestion(
                db,
                mode=args.mode,
                confirm=args.confirm,
                expected_db_name=args.expected_db,
                csv_path=args.csv_path,
                json_path=args.json_path,
                start_time_utc=start_dt,
                end_time_utc=end_dt,
                batch_size=args.batch_size,
                require_empty_persistence_tables=not args.allow_replay,
                require_postgres=True,
                enforce_expected_pilot_counts=True,
            )
        _print_summary(summary)
        return 0
    except RunnerPreflightError as exc:
        logger.error("Preflight safeguard blocked execution: %s", exc)
        return 2
    except Exception as exc:
        logger.error("Ingestion runner failed (%s): %s", type(exc).__name__, exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
