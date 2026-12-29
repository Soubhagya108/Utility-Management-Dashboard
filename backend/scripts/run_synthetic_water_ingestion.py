"""Controlled historical ingestion runner for the synthetic Water pilot (Milestone W2B).

Architecture path:
    Clean Synthetic Water CSV (CsvTelemetryReplayAdapter)
    -> Provider-independent Pipeline (process_raw_telemetry_batch)
    -> Mapping Resolver & Normalization & Quality Validation
    -> PostgreSQL Persistence Service (persist_telemetry_batches)

Strictly ingests ONLY the clean `water_telemetry.csv` dataset (`34,560` rows across
`6` meters and `2` parameters at 15-minute / 900-second cadence). Explicitly rejects
`water_telemetry_anomalies.csv` or any row carrying anomaly tags.

Defaults strictly to `--mode dry-run` (zero database writes).
Persistence requires BOTH `--mode persist` and `--confirm INGEST-SYNTHETIC-WATER-PILOT`.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
import csv
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sys
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, joinedload

from app.database.session import dispose_engine, get_database_url
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_persistence import NormalizedTelemetrySample
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.telemetry_csv_replay import CsvQuarantinedRecord
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    TelemetryBatchProcessingResult,
    TelemetrySeriesTarget,
)
from app.schemas.telemetry_persistence import (
    TelemetryJobMetadata,
    TelemetryPersistenceJobResult,
)
from app.schemas.telemetry_sample import (
    NormalizedTelemetrySample as NormalizedTelemetrySampleDto,
)
from app.services.cumulative_register import compute_cumulative_consumption
from app.services.telemetry_csv_replay import (
    CsvSeriesLookup,
    CsvTelemetryReplayAdapter,
    build_csv_series_lookup_from_db,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batches


logger = logging.getLogger("scripts.run_synthetic_water_ingestion")

REPO_ROOT = Path(__file__).resolve().parents[2]
WATER_PILOT_DIR = REPO_ROOT / "synthetic_data" / "water_pilot_v1"
DEFAULT_CSV_PATH = WATER_PILOT_DIR / "water_telemetry.csv"
DEFAULT_ANOMALY_CSV_PATH = WATER_PILOT_DIR / "water_telemetry_anomalies.csv"
DEFAULT_JSON_PATH = WATER_PILOT_DIR / "water_manifest.json"
DEFAULT_METERS_JSON_PATH = WATER_PILOT_DIR / "water_meters.json"

EXPECTED_DB_NAME = "utility_dashboard_test"
EXPECTED_ALEMBIC_REVISION = "0006_telemetry_persistence"
EXPECTED_PLANT_ID = "SIM-PLANT-WATER-01"
EXPECTED_PLANT_NAME = "Synthetic Water Pilot Plant (Simulated)"
EXPECTED_PLANT_TIMEZONE = "Asia/Kolkata"
EXPECTED_SOURCE_ID = "SRC-SYNTHETIC-WATER-SIM"
EXPECTED_SOURCE_NAME = "Synthetic Water Pilot CSV Simulator"
EXPECTED_SOURCE_BUCKET = "SYNTHETIC_WATER_SIM"
EXPECTED_MEASUREMENT = "SYNTHETIC_WATER_DATA/SIM"
EXPECTED_DATASET_TAG = "synthetic_water_pilot_v1"

PLANT_2011_ID = "2011"
MAX_BATCH_SIZE = 2000
DEFAULT_BATCH_SIZE = 2000
CONFIRMATION_TOKEN = "INGEST-SYNTHETIC-WATER-PILOT"
EXPECTED_SAMPLING_SECONDS = 900

EXPECTED_WATER_METER_NAMES: dict[str, str] = {
    "SIM-WTR-M01": "Sim_Municipal_Fresh_Intake",
    "SIM-WTR-M02": "Sim_Borewell_Fresh_Intake",
    "SIM-WTR-M03": "Sim_Process_Water_Consumer",
    "SIM-WTR-M04": "Sim_Cooling_Tower_Makeup",
    "SIM-WTR-M05": "Sim_Other_Utility_Consumer",
    "SIM-WTR-M06": "Sim_ETP_Treated_Reuse_Supply",
}
EXPECTED_FIELD_TO_PARAMETER: dict[str, dict[str, str]] = {
    "WaterFlowRate": {"parameter_code": "water_flow_rate", "unit_code": "KL/hr"},
    "TotalVolume": {"parameter_code": "total_volume", "unit_code": "KL"},
}
EXPECTED_CLEAN_ROW_COUNT = 34560
EXPECTED_ROWS_PER_METER = 5760
EXPECTED_ROWS_PER_PARAMETER = 17280

_PERSISTENCE_TABLES: tuple[str, ...] = (
    "telemetry_ingestion_jobs",
    "telemetry_source_observations",
    "normalized_telemetry_samples",
    "cumulative_register_intervals",
    "quarantined_telemetry_records",
)


class WaterIngestionPreflightError(RuntimeError):
    """Raised when source integrity, anomaly exclusion, or master-data checks fail."""


@dataclass(slots=True)
class WaterSourceIntegrity:
    csv_path: Path
    json_path: Path
    meters_json_path: Path
    csv_sha256: str
    manifest_expected_csv_sha256: str
    json_sha256: str
    csv_row_count: int
    start_time_utc: datetime
    end_time_utc: datetime
    start_time_local: str
    end_time_local: str
    manifest_bucket: str
    manifest_measurement: str
    sampling_interval_seconds: int


@dataclass(slots=True)
class WaterDatabasePreflight:
    database_name: str
    alembic_revision: str | None
    plant_timezone: str
    approved_meter_parameter_ids: set[int]
    mp_id_to_meter_id: dict[int, str]
    mp_id_to_parameter_code: dict[int, str]
    mp_id_to_unit_code: dict[int, str]
    baseline_table_counts: dict[str, int]
    plant_2011_sample_count: int


@dataclass(slots=True)
class WaterIngestionSummary:
    mode: str
    persisted_to_database: bool
    database_name: str
    alembic_revision: str | None
    plant_id: str
    plant_timezone: str
    source_id: str
    csv_path: str
    csv_sha256: str
    manifest_expected_csv_sha256: str
    json_sha256: str
    window_utc: list[str]
    window_local_ist: list[str]
    sampling_interval_seconds: int
    batch_size: int
    batches_executed: int
    total_csv_rows_read: int
    outside_window_rows: int
    records_mapped: int
    normalized_count: int
    usable_count: int
    unusable_count: int
    already_persisted_sample_count: int
    new_eligible_sample_count: int
    duplicate_rows_count: int
    quarantined_rows_count: int
    anomaly_rows_detected: int
    mapping_resolution_failures: int
    per_meter_counts: dict[str, int] = field(default_factory=dict)
    per_parameter_counts: dict[str, int] = field(default_factory=dict)
    per_unit_counts: dict[str, int] = field(default_factory=dict)
    outcome_counts: dict[str, int] = field(default_factory=dict)
    cumulative_preview_status_counts: dict[str, int] = field(default_factory=dict)
    baseline_db_counts: dict[str, int] = field(default_factory=dict)
    plant_2011_samples_before: int = 0
    plant_2011_samples_after: int = 0
    persistence_job: dict[str, Any] | None = None


def compute_file_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _parse_aware_utc(raw_value: object, label: str) -> datetime:
    text_val = str(raw_value or "").strip()
    if not text_val:
        raise WaterIngestionPreflightError(f"{label} must not be empty.")
    try:
        dt = datetime.fromisoformat(text_val)
    except ValueError as exc:
        raise WaterIngestionPreflightError(
            f"Invalid ISO-8601 timestamp for {label}: {raw_value!r}."
        ) from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise WaterIngestionPreflightError(
            f"{label} ({raw_value!r}) must be timezone-aware."
        )
    return dt.astimezone(timezone.utc)


def _ensure_not_anomaly_csv(csv_path: Path) -> None:
    resolved = csv_path.resolve()
    if resolved == DEFAULT_ANOMALY_CSV_PATH.resolve() or "anomal" in csv_path.name.lower():
        raise WaterIngestionPreflightError(
            f"Refusing anomaly dataset '{csv_path.name}': anomaly CSV must never be ingested."
        )


def verify_water_source_integrity(
    *,
    csv_path: Path = DEFAULT_CSV_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    meters_json_path: Path = DEFAULT_METERS_JSON_PATH,
) -> WaterSourceIntegrity:
    """Validate clean Water CSV checksum, row count, manifest metadata, and anomaly exclusion."""
    _ensure_not_anomaly_csv(csv_path)

    if not csv_path.is_file():
        raise WaterIngestionPreflightError(f"Clean CSV file does not exist: {csv_path}")
    if not json_path.is_file():
        raise WaterIngestionPreflightError(f"Manifest JSON file does not exist: {json_path}")
    if not meters_json_path.is_file():
        raise WaterIngestionPreflightError(f"Meters JSON file does not exist: {meters_json_path}")

    try:
        manifest = json.loads(json_path.read_text(encoding="utf-8"))
        meters_doc = json.loads(meters_json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WaterIngestionPreflightError(
            f"Failed to read synthetic metadata JSON: {exc}"
        ) from exc

    if manifest.get("is_synthetic") is not True or meters_doc.get("is_synthetic") is not True:
        raise WaterIngestionPreflightError(
            "Both water_manifest.json and water_meters.json must set is_synthetic=true."
        )

    if str(manifest.get("plant_id") or "") != EXPECTED_PLANT_ID:
        raise WaterIngestionPreflightError(
            f"Manifest plant_id mismatch: expected '{EXPECTED_PLANT_ID}', got {manifest.get('plant_id')!r}."
        )
    if str(meters_doc.get("source_id") or "") != EXPECTED_SOURCE_ID:
        raise WaterIngestionPreflightError(
            f"Meters metadata source_id mismatch: expected '{EXPECTED_SOURCE_ID}', got {meters_doc.get('source_id')!r}."
        )

    manifest_bucket = str(manifest.get("bucket") or "")
    manifest_measurement = str(manifest.get("measurement") or "")
    if manifest_bucket != EXPECTED_SOURCE_BUCKET:
        raise WaterIngestionPreflightError(
            f"Manifest bucket mismatch: expected '{EXPECTED_SOURCE_BUCKET}', got {manifest_bucket!r}."
        )
    if manifest_measurement != EXPECTED_MEASUREMENT:
        raise WaterIngestionPreflightError(
            f"Manifest measurement mismatch: expected '{EXPECTED_MEASUREMENT}', got {manifest_measurement!r}."
        )

    sampling_seconds = manifest.get("sampling_interval_seconds")
    if sampling_seconds != EXPECTED_SAMPLING_SECONDS:
        raise WaterIngestionPreflightError(
            f"Manifest sampling_interval_seconds={sampling_seconds!r}, expected {EXPECTED_SAMPLING_SECONDS}."
        )

    clean_meta = manifest.get("clean_dataset")
    if not isinstance(clean_meta, dict):
        raise WaterIngestionPreflightError("Manifest missing 'clean_dataset' object.")

    expected_csv_name = str(clean_meta.get("file") or "")
    if expected_csv_name and csv_path.name != expected_csv_name:
        raise WaterIngestionPreflightError(
            f"CSV filename '{csv_path.name}' does not match manifest clean_dataset.file '{expected_csv_name}'."
        )

    manifest_expected_sha = str(clean_meta.get("sha256") or "").strip().lower()
    if len(manifest_expected_sha) != 64:
        raise WaterIngestionPreflightError("Manifest clean_dataset.sha256 is invalid or missing.")

    manifest_expected_rows = clean_meta.get("row_count")
    if not isinstance(manifest_expected_rows, int) or manifest_expected_rows <= 0:
        raise WaterIngestionPreflightError("Manifest clean_dataset.row_count is invalid.")

    actual_csv_sha = compute_file_sha256(csv_path).lower()
    if actual_csv_sha != manifest_expected_sha:
        raise WaterIngestionPreflightError(
            f"Clean CSV SHA-256 mismatch against manifest: expected {manifest_expected_sha}, got {actual_csv_sha}."
        )
    actual_json_sha = compute_file_sha256(json_path).lower()

    start_utc = _parse_aware_utc(manifest.get("start_utc_inclusive"), "start_utc_inclusive")
    end_utc = _parse_aware_utc(manifest.get("end_utc_exclusive"), "end_utc_exclusive")
    if start_utc >= end_utc:
        raise WaterIngestionPreflightError("Manifest start_utc_inclusive must precede end_utc_exclusive.")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            raise WaterIngestionPreflightError("Clean CSV is empty (missing header).")
        row_count = sum(1 for _ in reader)

    if row_count != manifest_expected_rows:
        raise WaterIngestionPreflightError(
            f"Clean CSV row count mismatch: expected {manifest_expected_rows}, got {row_count}."
        )

    ist_zone = ZoneInfo(EXPECTED_PLANT_TIMEZONE)
    return WaterSourceIntegrity(
        csv_path=csv_path,
        json_path=json_path,
        meters_json_path=meters_json_path,
        csv_sha256=actual_csv_sha,
        manifest_expected_csv_sha256=manifest_expected_sha,
        json_sha256=actual_json_sha,
        csv_row_count=row_count,
        start_time_utc=start_utc,
        end_time_utc=end_utc,
        start_time_local=start_utc.astimezone(ist_zone).isoformat(),
        end_time_local=end_utc.astimezone(ist_zone).isoformat(),
        manifest_bucket=manifest_bucket,
        manifest_measurement=manifest_measurement,
        sampling_interval_seconds=sampling_seconds,
    )


def _count_plant_2011_samples(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(NormalizedTelemetrySample)
            .join(MeterParameter, MeterParameter.id == NormalizedTelemetrySample.meter_parameter_id)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )


def verify_water_database_preflight(
    db: Session,
    *,
    expected_db_name: str = EXPECTED_DB_NAME,
    expected_alembic_revision: str | None = EXPECTED_ALEMBIC_REVISION,
    require_postgres: bool = True,
) -> WaterDatabasePreflight:
    """Verify PostgreSQL identity, Alembic revision, and W2A synthetic Water registration."""
    bind = db.get_bind()
    dialect_name = bind.dialect.name
    if require_postgres and dialect_name != "postgresql":
        raise WaterIngestionPreflightError(
            f"Refusing execution on non-PostgreSQL dialect '{dialect_name}'."
        )

    if dialect_name == "postgresql":
        actual_db_name = str(db.execute(text("SELECT current_database()")).scalar_one())
        if actual_db_name != expected_db_name:
            raise WaterIngestionPreflightError(
                f"Connected database '{actual_db_name}' != expected '{expected_db_name}'."
            )
    else:
        actual_db_name = "sqlite"

    insp = inspect(bind)
    for tbl in _PERSISTENCE_TABLES:
        if not insp.has_table(tbl):
            raise WaterIngestionPreflightError(f"Missing required persistence table '{tbl}'.")

    alembic_revision: str | None = None
    if expected_alembic_revision is not None:
        if not insp.has_table("alembic_version"):
            raise WaterIngestionPreflightError("Missing 'alembic_version' table.")
        revs = [row[0] for row in db.execute(text("SELECT version_num FROM alembic_version")).fetchall()]
        if revs != [expected_alembic_revision]:
            raise WaterIngestionPreflightError(
                f"Alembic revision mismatch: expected [{expected_alembic_revision}], got {revs}."
            )
        alembic_revision = revs[0]

    table_counts = {
        tbl: int(db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one())
        for tbl in _PERSISTENCE_TABLES
    }

    plant = db.get(Plant, EXPECTED_PLANT_ID)
    if (
        plant is None
        or not plant.is_active
        or plant.plant_name != EXPECTED_PLANT_NAME
        or plant.timezone != EXPECTED_PLANT_TIMEZONE
    ):
        raise WaterIngestionPreflightError(
            f"Active synthetic Plant '{EXPECTED_PLANT_ID}' ('{EXPECTED_PLANT_NAME}', tz='{EXPECTED_PLANT_TIMEZONE}') is missing or misconfigured."
        )

    source = db.get(TelemetrySource, EXPECTED_SOURCE_ID)
    if (
        source is None
        or not source.is_active
        or source.source_name != EXPECTED_SOURCE_NAME
        or source.influx_bucket != EXPECTED_SOURCE_BUCKET
        or source.default_timezone != "UTC"
    ):
        raise WaterIngestionPreflightError(
            f"Active synthetic TelemetrySource '{EXPECTED_SOURCE_ID}' is missing or misconfigured."
        )

    meters = list(
        db.scalars(select(Meter).where(Meter.plant_id == EXPECTED_PLANT_ID)).all()
    )
    meters_by_id = {m.meter_id: m for m in meters}
    if set(meters_by_id) != set(EXPECTED_WATER_METER_NAMES):
        raise WaterIngestionPreflightError(
            f"Registered meters under '{EXPECTED_PLANT_ID}' {sorted(meters_by_id)} do not match "
            f"expected {sorted(EXPECTED_WATER_METER_NAMES)}."
        )

    for mid, expected_name in EXPECTED_WATER_METER_NAMES.items():
        m_obj = meters_by_id[mid]
        if (
            not m_obj.is_active
            or m_obj.meter_name != expected_name
            or m_obj.utility_type != "water"
        ):
            raise WaterIngestionPreflightError(
                f"Meter '{mid}' failed active/name/utility verification."
            )

    expected_mp_specs = {
        spec["parameter_code"]: spec["unit_code"]
        for spec in EXPECTED_FIELD_TO_PARAMETER.values()
    }
    mp_rows = list(
        db.scalars(
            select(MeterParameter).where(
                MeterParameter.meter_id.in_(sorted(EXPECTED_WATER_METER_NAMES))
            )
        ).all()
    )
    expected_pair_count = len(EXPECTED_WATER_METER_NAMES) * len(expected_mp_specs)
    if len(mp_rows) != expected_pair_count:
        raise WaterIngestionPreflightError(
            f"Expected {expected_pair_count} MeterParameters on synthetic Water meters, found {len(mp_rows)}."
        )

    approved_mp_ids: set[int] = set()
    mp_id_to_meter: dict[int, str] = {}
    mp_id_to_param: dict[int, str] = {}
    mp_id_to_unit: dict[int, str] = {}

    for mp in mp_rows:
        expected_unit = expected_mp_specs.get(mp.parameter_code)
        if expected_unit is None:
            raise WaterIngestionPreflightError(
                f"Unexpected MeterParameter '{mp.parameter_code}' on synthetic meter '{mp.meter_id}'."
            )
        if not mp.is_active or mp.target_unit_code != expected_unit:
            raise WaterIngestionPreflightError(
                f"MeterParameter {mp.meter_id}.{mp.parameter_code} unit/active mismatch: "
                f"expected unit '{expected_unit}', got '{mp.target_unit_code}'."
            )
        if mp.parameter_code == "total_volume" and (
            mp.reading_mode != "cumulative_register"
            or mp.expected_interval_seconds != EXPECTED_SAMPLING_SECONDS
        ):
            raise WaterIngestionPreflightError(
                f"MeterParameter {mp.meter_id}.total_volume failed cumulative 900s contract."
            )
        approved_mp_ids.add(mp.id)
        mp_id_to_meter[mp.id] = mp.meter_id
        mp_id_to_param[mp.id] = mp.parameter_code
        mp_id_to_unit[mp.id] = mp.target_unit_code

    mappings = list(
        db.scalars(
            select(MeterParameterMapping).where(
                MeterParameterMapping.meter_parameter_id.in_(sorted(approved_mp_ids)),
                MeterParameterMapping.is_active.is_(True),
            )
        ).all()
    )
    if len(mappings) != expected_pair_count:
        raise WaterIngestionPreflightError(
            f"Expected {expected_pair_count} active mappings, found {len(mappings)}."
        )

    for mapping in mappings:
        param_code = mp_id_to_param[mapping.meter_parameter_id]
        expected_unit = mp_id_to_unit[mapping.meter_parameter_id]
        expected_field = next(
            field
            for field, info in EXPECTED_FIELD_TO_PARAMETER.items()
            if info["parameter_code"] == param_code
        )
        if (
            mapping.source_id != EXPECTED_SOURCE_ID
            or mapping.source_measurement != EXPECTED_MEASUREMENT
            or mapping.source_field != expected_field
            or mapping.source_unit_code != expected_unit
            or mapping.mapping_status != "verified"
        ):
            raise WaterIngestionPreflightError(
                f"Mapping id={mapping.id} failed synthetic Water contract verification."
            )

    return WaterDatabasePreflight(
        database_name=actual_db_name,
        alembic_revision=alembic_revision,
        plant_timezone=plant.timezone,
        approved_meter_parameter_ids=approved_mp_ids,
        mp_id_to_meter_id=mp_id_to_meter,
        mp_id_to_parameter_code=mp_id_to_param,
        mp_id_to_unit_code=mp_id_to_unit,
        baseline_table_counts=table_counts,
        plant_2011_sample_count=_count_plant_2011_samples(db),
    )


def _build_strict_water_lookup(
    full_lookup: CsvSeriesLookup,
) -> tuple[CsvSeriesLookup, list[TelemetrySeriesTarget]]:
    filtered_candidates = []
    targets: list[TelemetrySeriesTarget] = []
    seen_targets: set[tuple[int, str | None, str | None]] = set()

    for candidates in full_lookup.candidates_by_series.values():
        for cand in candidates:
            field_spec = EXPECTED_FIELD_TO_PARAMETER.get(cand.source_field or "")
            if (
                cand.meter_id not in EXPECTED_WATER_METER_NAMES
                or cand.source_measurement != EXPECTED_MEASUREMENT
                or field_spec is None
                or cand.parameter_code != field_spec["parameter_code"]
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

    strict_lookup = CsvSeriesLookup.from_candidates(
        source_id=full_lookup.source_id,
        candidates=filtered_candidates,
        registered_meters=dict(EXPECTED_WATER_METER_NAMES),
        source_timezone=full_lookup.source_timezone,
        include_draft=False,
    )
    return strict_lookup, targets


def execute_synthetic_water_ingestion(
    db: Session,
    *,
    mode: str = "dry-run",
    confirm: str | None = None,
    expected_db_name: str = EXPECTED_DB_NAME,
    expected_alembic_revision: str | None = EXPECTED_ALEMBIC_REVISION,
    csv_path: Path = DEFAULT_CSV_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    meters_json_path: Path = DEFAULT_METERS_JSON_PATH,
    batch_size: int = DEFAULT_BATCH_SIZE,
    require_postgres: bool = True,
    enforce_expected_dataset_counts: bool = True,
) -> WaterIngestionSummary:
    """Execute controlled synthetic Water telemetry ingestion in dry-run or persist mode."""
    if mode not in ("dry-run", "persist"):
        raise WaterIngestionPreflightError(
            f"Unsupported mode '{mode}'. Expected 'dry-run' or 'persist'."
        )
    if mode == "persist" and confirm != CONFIRMATION_TOKEN:
        raise WaterIngestionPreflightError(
            f"Persist mode requires explicit confirmation token --confirm {CONFIRMATION_TOKEN}."
        )
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1 or batch_size > MAX_BATCH_SIZE:
        raise WaterIngestionPreflightError(
            f"batch_size must be between 1 and {MAX_BATCH_SIZE} (got {batch_size!r})."
        )

    integrity = verify_water_source_integrity(
        csv_path=csv_path,
        json_path=json_path,
        meters_json_path=meters_json_path,
    )
    db_check = verify_water_database_preflight(
        db,
        expected_db_name=expected_db_name,
        expected_alembic_revision=expected_alembic_revision,
        require_postgres=require_postgres,
    )

    full_lookup = build_csv_series_lookup_from_db(
        db,
        source_id=EXPECTED_SOURCE_ID,
        plant_id=EXPECTED_PLANT_ID,
        include_draft=False,
    )
    strict_lookup, water_targets = _build_strict_water_lookup(full_lookup)
    expected_target_count = len(EXPECTED_WATER_METER_NAMES) * len(EXPECTED_FIELD_TO_PARAMETER)
    if len(water_targets) != expected_target_count:
        raise WaterIngestionPreflightError(
            f"Expected {expected_target_count} Water series targets, got {len(water_targets)}."
        )

    mp_by_id = {
        mp.id: mp
        for mp in db.scalars(
            select(MeterParameter)
            .options(joinedload(MeterParameter.parameter))
            .where(MeterParameter.id.in_(sorted(db_check.approved_meter_parameter_ids)))
        ).all()
    }

    existing_canonical_keys: set[tuple[str, str, datetime]] = set()
    existing_rows = db.execute(
        select(
            NormalizedTelemetrySample.meter_parameter_id,
            NormalizedTelemetrySample.timestamp_utc,
        ).where(
            NormalizedTelemetrySample.meter_parameter_id.in_(
                sorted(db_check.approved_meter_parameter_ids)
            )
        )
    ).all()
    for existing_mp_id, existing_ts in existing_rows:
        aware_ts = (
            existing_ts.replace(tzinfo=timezone.utc)
            if existing_ts.tzinfo is None
            else existing_ts.astimezone(timezone.utc)
        )
        mp_int = int(existing_mp_id)
        existing_canonical_keys.add(
            (
                db_check.mp_id_to_meter_id[mp_int],
                db_check.mp_id_to_parameter_code[mp_int],
                aware_ts,
            )
        )

    adapter = CsvTelemetryReplayAdapter(
        csv_path=csv_path,
        source_id=EXPECTED_SOURCE_ID,
        series_lookup=strict_lookup,
        expected_meter_names=EXPECTED_WATER_METER_NAMES,
        default_source_timezone="UTC",
        localize_naive_timestamps=False,
        max_batch_records=batch_size,
    )

    total_rows = [0]
    outside_window = [0]
    batches_executed = 0
    records_mapped = 0
    normalized_total = 0
    usable_total = 0
    unusable_total = 0
    duplicate_rows_count = 0
    quarantined_rows_count = 0
    anomaly_rows_detected = 0
    mapping_resolution_failures = 0
    already_persisted_count = 0
    new_eligible_count = 0

    per_meter_counts: Counter[str] = Counter()
    per_param_counts: Counter[str] = Counter()
    per_unit_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    cumulative_samples_by_key: dict[tuple[str, str], list[NormalizedTelemetrySampleDto]] = defaultdict(list)

    batches_for_persistence: list[
        tuple[
            TelemetryBatchProcessingResult,
            Sequence[CsvQuarantinedRecord],
            Sequence[ProviderRawTelemetryRecord],
        ]
    ] = []

    for batch in adapter.iter_batches(
        start_time_utc=integrity.start_time_utc,
        end_time_utc=integrity.end_time_utc,
        targets=water_targets,
        batch_size=batch_size,
        outside_window_counter=outside_window,
        total_rows_counter=total_rows,
    ):
        batches_executed += 1
        raw_records = list(batch.batch_response.records)

        duplicate_rows_count += len(batch.duplicate_observations)
        quarantined_rows_count += len(batch.quarantined_records)
        if batch.duplicate_observations:
            raise WaterIngestionPreflightError(
                f"Detected {len(batch.duplicate_observations)} duplicate observation(s) in clean CSV batch {batch.batch_index}."
            )
        if batch.quarantined_records:
            first_q = batch.quarantined_records[0]
            raise WaterIngestionPreflightError(
                f"Quarantined row in clean CSV at line {first_q.csv_line_number} "
                f"(reason={first_q.reason}): {first_q.detail}"
            )

        for rec in raw_records:
            if rec.meter_parameter_id not in db_check.approved_meter_parameter_ids:
                raise WaterIngestionPreflightError(
                    f"Unexpected out-of-scope meter_parameter_id {rec.meter_parameter_id}."
                )
            tags = rec.source_tags or {}
            if "synthetic_scenario" in tags or tags.get("dataset") != EXPECTED_DATASET_TAG:
                anomaly_rows_detected += 1
                raise WaterIngestionPreflightError(
                    f"Detected non-clean or anomaly-tagged row at {rec.external_record_id}."
                )
            expected_field = EXPECTED_FIELD_TO_PARAMETER.get(rec.source_field or "")
            if expected_field is None:
                raise WaterIngestionPreflightError(
                    f"Unexpected source_field {rec.source_field!r}."
                )
            per_meter_counts[db_check.mp_id_to_meter_id[rec.meter_parameter_id]] += 1
            per_param_counts[db_check.mp_id_to_parameter_code[rec.meter_parameter_id]] += 1

        records_mapped += len(raw_records)

        processed = process_raw_telemetry_batch(
            db,
            raw_records,
            fallback_policy="on_missing_primary",
            localize_naive_timestamps=False,
            provider_errors=(),
        )
        for status_key, cnt in processed.outcome_counts.items():
            outcome_counts[status_key] += cnt
            if status_key != "normalized":
                mapping_resolution_failures += cnt

        for sample in processed.normalized_samples:
            expected_unit = next(
                info["unit_code"]
                for info in EXPECTED_FIELD_TO_PARAMETER.values()
                if info["parameter_code"] == sample.parameter_code
            )
            if sample.target_unit_code != expected_unit:
                raise WaterIngestionPreflightError(
                    f"Unexpected target unit '{sample.target_unit_code}' for {sample.parameter_code} "
                    f"(expected '{expected_unit}')."
                )
            if sample.quality_status != "valid" or not sample.is_usable_for_official_kpi:
                raise WaterIngestionPreflightError(
                    f"Unexpected non-valid sample in clean CSV ({sample.meter_id}.{sample.parameter_code} "
                    f"at {sample.timestamp_utc.isoformat()}: status={sample.quality_status}, flags={sample.validation_flags})."
                )
            per_unit_counts[sample.target_unit_code] += 1
            normalized_total += 1
            usable_total += 1

            sample_key = (
                sample.meter_id,
                sample.parameter_code,
                sample.timestamp_utc.astimezone(timezone.utc),
            )
            if sample_key in existing_canonical_keys:
                already_persisted_count += 1
            else:
                new_eligible_count += 1

            if mode == "dry-run" and sample.parameter_code == "total_volume":
                cumulative_samples_by_key[(sample.meter_id, sample.parameter_code)].append(sample)

        if raw_records:
            batches_for_persistence.append((processed, (), raw_records))

    if outside_window[0] != 0:
        raise WaterIngestionPreflightError(
            f"Found {outside_window[0]} out-of-window CSV rows outside manifest UTC bounds."
        )
    if mapping_resolution_failures != 0:
        raise WaterIngestionPreflightError(
            f"Encountered {mapping_resolution_failures} non-normalized ingestion outcomes."
        )

    if enforce_expected_dataset_counts:
        if records_mapped != EXPECTED_CLEAN_ROW_COUNT or normalized_total != EXPECTED_CLEAN_ROW_COUNT:
            raise WaterIngestionPreflightError(
                f"Expected {EXPECTED_CLEAN_ROW_COUNT} clean mapped/normalized rows, got "
                f"mapped={records_mapped}, normalized={normalized_total}."
            )
        for mid in EXPECTED_WATER_METER_NAMES:
            if per_meter_counts[mid] != EXPECTED_ROWS_PER_METER:
                raise WaterIngestionPreflightError(
                    f"Expected {EXPECTED_ROWS_PER_METER} rows for {mid}, got {per_meter_counts[mid]}."
                )
        for spec in EXPECTED_FIELD_TO_PARAMETER.values():
            pcode = spec["parameter_code"]
            if per_param_counts[pcode] != EXPECTED_ROWS_PER_PARAMETER:
                raise WaterIngestionPreflightError(
                    f"Expected {EXPECTED_ROWS_PER_PARAMETER} rows for {pcode}, got {per_param_counts[pcode]}."
                )

    cum_preview_counts: Counter[str] = Counter()
    if mode == "dry-run":
        for mp_obj in sorted(mp_by_id.values(), key=lambda m: m.id):
            if mp_obj.reading_mode != "cumulative_register":
                continue
            samples_for_mp = cumulative_samples_by_key.get(
                (mp_obj.meter_id, mp_obj.parameter_code), []
            )
            if not samples_for_mp:
                continue
            cum_eval = compute_cumulative_consumption(
                samples_for_mp,
                meter_parameter=mp_obj,
                bounds=mp_obj.parameter,
                policy=CumulativeDeltaPolicy(max_gap_seconds=EXPECTED_SAMPLING_SECONDS),
            )
            for k, cnt in cum_eval.status_counts.items():
                cum_preview_counts[k] += cnt

    p2011_before = db_check.plant_2011_sample_count
    persistence_job_dict: dict[str, Any] | None = None
    persisted = False

    # Close read-only preflight snapshot cleanly before returning or starting persistence job.
    db.rollback()

    if mode == "persist":
        job_metadata = TelemetryJobMetadata(
            source_id=EXPECTED_SOURCE_ID,
            plant_id=EXPECTED_PLANT_ID,
            job_type="csv_replay",
            ingestion_mode="persist",
            source_reference=csv_path.name,
            source_checksum_sha256=integrity.csv_sha256,
            window_start_utc=integrity.start_time_utc,
            window_end_utc=integrity.end_time_utc,
        )
        persistence_result = persist_telemetry_batches(
            db,
            metadata=job_metadata,
            batches=batches_for_persistence,
            persist_cumulative_intervals=False,
        )
        persistence_job_dict = persistence_result.model_dump(mode="json")
        persisted = True

    p2011_after = _count_plant_2011_samples(db)
    if p2011_after != p2011_before:
        raise WaterIngestionPreflightError(
            f"Plant 2011 telemetry count drifted unexpectedly ({p2011_before} -> {p2011_after})."
        )

    return WaterIngestionSummary(
        mode=mode,
        persisted_to_database=persisted,
        database_name=db_check.database_name,
        alembic_revision=db_check.alembic_revision,
        plant_id=EXPECTED_PLANT_ID,
        plant_timezone=db_check.plant_timezone,
        source_id=EXPECTED_SOURCE_ID,
        csv_path=str(csv_path),
        csv_sha256=integrity.csv_sha256,
        manifest_expected_csv_sha256=integrity.manifest_expected_csv_sha256,
        json_sha256=integrity.json_sha256,
        window_utc=[
            integrity.start_time_utc.isoformat(),
            integrity.end_time_utc.isoformat(),
        ],
        window_local_ist=[
            integrity.start_time_local,
            integrity.end_time_local,
        ],
        sampling_interval_seconds=integrity.sampling_interval_seconds,
        batch_size=batch_size,
        batches_executed=batches_executed,
        total_csv_rows_read=total_rows[0],
        outside_window_rows=outside_window[0],
        records_mapped=records_mapped,
        normalized_count=normalized_total,
        usable_count=usable_total,
        unusable_count=unusable_total,
        already_persisted_sample_count=already_persisted_count,
        new_eligible_sample_count=new_eligible_count,
        duplicate_rows_count=duplicate_rows_count,
        quarantined_rows_count=quarantined_rows_count,
        anomaly_rows_detected=anomaly_rows_detected,
        mapping_resolution_failures=mapping_resolution_failures,
        per_meter_counts=dict(sorted(per_meter_counts.items())),
        per_parameter_counts=dict(sorted(per_param_counts.items())),
        per_unit_counts=dict(sorted(per_unit_counts.items())),
        outcome_counts=dict(sorted(outcome_counts.items())),
        cumulative_preview_status_counts=dict(sorted(cum_preview_counts.items())),
        baseline_db_counts=dict(db_check.baseline_table_counts),
        plant_2011_samples_before=p2011_before,
        plant_2011_samples_after=p2011_after,
        persistence_job=persistence_job_dict,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Controlled synthetic Water telemetry ingestion runner (clean dataset only; "
            "defaults to non-persistent dry-run)."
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
            f"Confirmation token required for --mode persist: {CONFIRMATION_TOKEN}"
        ),
    )
    parser.add_argument(
        "--expected-db",
        default=EXPECTED_DB_NAME,
        help=f"Expected target PostgreSQL database (default: {EXPECTED_DB_NAME}).",
    )
    parser.add_argument(
        "--csv-path",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help="Path to clean synthetic water CSV.",
    )
    parser.add_argument(
        "--json-path",
        type=Path,
        default=DEFAULT_JSON_PATH,
        help="Path to synthetic water_manifest.json.",
    )
    parser.add_argument(
        "--meters-json-path",
        type=Path,
        default=DEFAULT_METERS_JSON_PATH,
        help="Path to synthetic water_meters.json.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Maximum records per ingestion batch, <= {MAX_BATCH_SIZE} (default: {DEFAULT_BATCH_SIZE}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mode == "persist" and args.confirm != CONFIRMATION_TOKEN:
        parser.error(
            f"--mode persist requires --confirm {CONFIRMATION_TOKEN}"
        )

    engine: Engine | None = None
    try:
        db_url = get_database_url()
        engine = create_engine(db_url, pool_pre_ping=True)
        with Session(bind=engine, expire_on_commit=False) as db:
            summary = execute_synthetic_water_ingestion(
                db,
                mode=args.mode,
                confirm=args.confirm,
                expected_db_name=args.expected_db,
                csv_path=args.csv_path,
                json_path=args.json_path,
                meters_json_path=args.meters_json_path,
                batch_size=args.batch_size,
                require_postgres=True,
                enforce_expected_dataset_counts=True,
            )
        print(json.dumps(asdict(summary), indent=2))
        return 0
    except WaterIngestionPreflightError as exc:
        logger.error("Preflight safeguard blocked execution: %s", exc)
        return 2
    except Exception as exc:
        logger.error("Water ingestion runner failed (%s): %s", type(exc).__name__, exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
