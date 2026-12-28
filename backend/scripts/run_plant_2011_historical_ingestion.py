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
from collections import Counter, defaultdict
from collections.abc import Mapping
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sys
from typing import Literal, Sequence

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, joinedload

from app.database.session import dispose_engine, get_database_url
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_persistence import (
    NormalizedTelemetrySample,
    TelemetrySourceObservation,
)
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.meter import validate_cumulative_parameter_settings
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
from app.services.telemetry_persistence import (
    _build_observation_fields,
    persist_telemetry_batches,
)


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
WAVE1_METER_NAMES: dict[str, str] = {
    "2": "Plant_SSC_1",
    "3": "Slitting_Line",
    "4": "EOT-5/6/7",
    "5": "PBL_2",
    "6": "PBL_1",
    "7": "New_office_light",
    "8": "Piler_Magnet_1&2",
    "9": "Unico_Drive_System",
    "10": "Lighiting_Panel",
    "11": "EOT-08",
    "12": "Press_400_Ton",
    "13": "MCC_1_Panel",
    "14": "MMC_2_Panel+OSL_Shear_Panel",
    "15": "Uncoiler+Leveller",
    "16": "WBL_1_Coil_Feed_Line",
    "17": "WBL_1_Press_500T",
    "18": "WBL_1_Feeder",
    "19": "WBL_AC_Panel",
    "20": "WBL_Magnetic_stacker",
    "21": "Tool_Room",
    "22": "Shade_Light",
    "23": "EH_1",
    "24": "MBL",
    "25": "NBL_02",
    "26": "EOT-2/4",
    "27": "EOT-1/3",
    "28": "Air_Compressor_(SSC-1)",
    "29": "NBL_01",
    "30": "CTL",
    "95": "Utility_SSC_2",
    "98": "Utility_SSC_1",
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
CURRENT_FIELD_TO_PARAMETER: dict[str, str] = {
    "CurrentAVG": "current",
}
VOLTAGE_EXCLUDED_METER_IDS: frozenset[str] = frozenset({"22"})
VOLTAGE_CLEAN_METER_NAMES: dict[str, str] = {
    mid: mname
    for mid, mname in WAVE1_METER_NAMES.items()
    if mid not in VOLTAGE_EXCLUDED_METER_IDS
}
VOLTAGE_FIELD_TO_PARAMETER: dict[str, str] = {
    "VoltageP2NAVG": "voltage_p2n",
    "VoltageP2PAVG": "voltage_p2p",
}
ENERGY_FIELD_TO_PARAMETER: dict[str, str] = {
    "EnergyConsumption": "energy_consumption",
}
EXPECTED_PILOT_OBSERVATION_COUNT = 470
EXPECTED_WAVE1_OBSERVATION_COUNT = 3320
EXPECTED_WAVE1_CURRENT_OBSERVATION_COUNT = 664
EXPECTED_WAVE1_VOLTAGE_CLEAN_OBSERVATION_COUNT = 1278
EXPECTED_WAVE1_VOLTAGE_ALL_OBSERVATION_COUNT = 1328
EXPECTED_WAVE1_ENERGY_CLEAN_OBSERVATION_COUNT = 639

IngestionScope = Literal[
    "pilot",
    "wave1",
    "wave1_current",
    "wave1_voltage",
    "wave1_voltage_all",
    "wave1_energy",
]

_SCOPE_EXPECTED_COUNTS: dict[str, int] = {
    "pilot": EXPECTED_PILOT_OBSERVATION_COUNT,
    "wave1": EXPECTED_WAVE1_OBSERVATION_COUNT,
    "wave1_current": EXPECTED_WAVE1_CURRENT_OBSERVATION_COUNT,
    "wave1_voltage": EXPECTED_WAVE1_VOLTAGE_CLEAN_OBSERVATION_COUNT,
    "wave1_voltage_all": EXPECTED_WAVE1_VOLTAGE_ALL_OBSERVATION_COUNT,
    "wave1_energy": EXPECTED_WAVE1_ENERGY_CLEAN_OBSERVATION_COUNT,
}


def resolve_scope_meters(scope: IngestionScope) -> dict[str, str]:
    """Return the approved `(meter_id -> meter_name)` dictionary for a controlled scope."""
    if scope == "pilot":
        return dict(APPROVED_METER_NAMES)
    if scope in ("wave1", "wave1_current", "wave1_voltage_all"):
        return dict(WAVE1_METER_NAMES)
    if scope in ("wave1_voltage", "wave1_energy"):
        return dict(VOLTAGE_CLEAN_METER_NAMES)
    raise RunnerPreflightError(
        f"Unsupported scope '{scope}'. Expected 'pilot', 'wave1', 'wave1_current', "
        "'wave1_voltage', 'wave1_voltage_all', or 'wave1_energy'."
    )


def resolve_scope_fields(scope: IngestionScope) -> dict[str, str]:
    """Return the approved `(source_field -> parameter_code)` mapping for a controlled scope."""
    if scope in ("pilot", "wave1"):
        return dict(APPROVED_FIELD_TO_PARAMETER)
    if scope == "wave1_current":
        return dict(CURRENT_FIELD_TO_PARAMETER)
    if scope in ("wave1_voltage", "wave1_voltage_all"):
        return dict(VOLTAGE_FIELD_TO_PARAMETER)
    if scope == "wave1_energy":
        return dict(ENERGY_FIELD_TO_PARAMETER)
    raise RunnerPreflightError(
        f"Unsupported scope '{scope}'. Expected 'pilot', 'wave1', 'wave1_current', "
        "'wave1_voltage', 'wave1_voltage_all', or 'wave1_energy'."
    )


def resolve_scope_diagnostic_invalid_meters(scope: IngestionScope) -> frozenset[str]:
    """Return meter IDs whose readings must be flagged ``source_quality_status='invalid'``."""
    if scope == "wave1_voltage_all":
        return VOLTAGE_EXCLUDED_METER_IDS
    return frozenset()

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
    scope: str = "pilot"
    net_new_only: bool = False
    expected_planning_count: int | None = None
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
    excluded_existing_count: int = 0
    fingerprint_collisions: int = 0
    canonical_key_collisions: int = 0
    already_persisted_sample_count: int = 0
    new_eligible_sample_count: int = 0
    negative_active_power_count: int = 0
    mapping_resolution_failures: int = 0
    timestamps_observed: list[str] = field(default_factory=list)
    baseline_db_counts: dict[str, int] = field(default_factory=dict)
    excluded_reason_counts: dict[str, int] = field(default_factory=dict)
    per_meter_counts: dict[str, int] = field(default_factory=dict)
    per_parameter_counts: dict[str, int] = field(default_factory=dict)
    outcome_counts: dict[str, int] = field(default_factory=dict)
    cumulative_validation_status_counts: dict[str, int] = field(default_factory=dict)
    cumulative_validation_diagnostic_counts: dict[str, int] = field(default_factory=dict)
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
    scope: IngestionScope = "pilot",
    approved_meter_names: Mapping[str, str] | None = None,
    approved_field_to_parameter: Mapping[str, str] | None = None,
) -> DatabasePreflightVerification:
    """Verify database identity, revision, master data, and baseline table state."""
    target_meters = (
        dict(approved_meter_names)
        if approved_meter_names is not None
        else resolve_scope_meters(scope)
    )
    target_fields = (
        dict(approved_field_to_parameter)
        if approved_field_to_parameter is not None
        else resolve_scope_fields(scope)
    )
    expected_pair_count = len(target_meters) * len(target_fields)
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
    if not set(target_meters).issubset(meters_by_id):
        raise RunnerPreflightError(
            f"Registered meters under plant '{plant_id}' {sorted(meters_by_id)} do not include "
            f"all approved '{scope}' meters {sorted(target_meters)}."
        )
    for mid, expected_name in target_meters.items():
        m_obj = meters_by_id[mid]
        if (
            not m_obj.is_active
            or m_obj.meter_name != expected_name
            or m_obj.include_in_plant_total
        ):
            raise RunnerPreflightError(
                f"Meter '{mid}' configuration failed '{scope}' verification."
            )

    mp_rows = (
        db.execute(
            select(MeterParameter).where(
                MeterParameter.meter_id.in_(sorted(target_meters))
            )
        )
        .scalars()
        .all()
    )
    approved_param_codes = set(target_fields.values())
    approved_mps = [
        mp
        for mp in mp_rows
        if mp.parameter_code in approved_param_codes and mp.is_active
    ]
    if len(approved_mps) != expected_pair_count:
        raise RunnerPreflightError(
            f"Expected {expected_pair_count} active approved '{scope}' MeterParameters, "
            f"found {len(approved_mps)}."
        )

    approved_mp_ids = {mp.id for mp in approved_mps}
    for mp in approved_mps:
        if mp.reading_mode == "cumulative_register":
            try:
                validate_cumulative_parameter_settings(
                    reading_mode="cumulative_register",
                    register_max_value=mp.register_max_value,
                    rollover_threshold_ratio=mp.rollover_threshold_ratio,
                    reset_policy=mp.reset_policy,  # type: ignore[arg-type]
                    boundary_tolerance_seconds=mp.boundary_tolerance_seconds,
                )
            except ValueError as exc:
                raise RunnerPreflightError(
                    f"Cumulative configuration validation failed for MeterParameter id={mp.id}: {exc}"
                ) from exc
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
    if len(active_mappings) != expected_pair_count:
        raise RunnerPreflightError(
            f"Expected {expected_pair_count} verified active '{scope}' mappings for "
            f"source '{source_id}', found {len(active_mappings)}."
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
    *,
    approved_meter_names: Mapping[str, str] = APPROVED_METER_NAMES,
    approved_field_to_parameter: Mapping[str, str] = APPROVED_FIELD_TO_PARAMETER,
) -> tuple[CsvSeriesLookup, list[TelemetrySeriesTarget]]:
    """Restrict `CsvSeriesLookup` strictly to approved Plant 2011 meters and fields."""
    filtered_candidates: list[CsvSeriesMappingCandidate] = []
    targets: list[TelemetrySeriesTarget] = []
    seen_targets: set[tuple[int, str | None, str | None]] = set()
    allowed_params = set(approved_field_to_parameter.values())

    for candidates in full_lookup.candidates_by_series.values():
        for cand in candidates:
            if cand.meter_id not in approved_meter_names:
                continue
            if cand.parameter_code not in allowed_params:
                continue
            if (
                cand.source_measurement != EXPECTED_MEASUREMENT
                or cand.source_field not in approved_field_to_parameter
                or approved_field_to_parameter[cand.source_field] != cand.parameter_code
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
        registered_meters=dict(approved_meter_names),
        source_timezone=full_lookup.source_timezone,
        include_draft=False,
    )
    return pilot_lookup, targets


def _split_quarantined_for_pilot_policy(
    quarantined_records: Sequence[CsvQuarantinedRecord],
    *,
    excluded_reasons_counter: Counter[str],
    approved_meter_names: Mapping[str, str] = APPROVED_METER_NAMES,
    approved_field_to_parameter: Mapping[str, str] = APPROVED_FIELD_TO_PARAMETER,
) -> tuple[list[CsvQuarantinedRecord], int]:
    """Keep excluded out-of-scope rows out of DB while preserving genuine approved-series errors."""
    pilot_genuine: list[CsvQuarantinedRecord] = []
    excluded_count = 0
    for q in quarantined_records:
        if q.reason in _EXCLUDED_NON_PILOT_REASONS:
            excluded_reasons_counter[q.reason] += 1
            excluded_count += 1
            continue
        is_pilot_series = (
            q.csv_meter_id in approved_meter_names
            and q.field in approved_field_to_parameter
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
    scope: IngestionScope = "pilot",
    net_new_only: bool = False,
    expected_net_new_count: int | None = None,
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
    require_empty_persistence_tables: bool | None = None,
    require_postgres: bool = True,
    enforce_expected_pilot_counts: bool | None = None,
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

    approved_meters = resolve_scope_meters(scope)
    approved_fields = resolve_scope_fields(scope)
    expected_target_count = len(approved_meters) * len(approved_fields)
    effective_require_empty = (
        (mode == "persist" and not net_new_only)
        if require_empty_persistence_tables is None
        else require_empty_persistence_tables
    )
    if net_new_only and effective_require_empty:
        raise RunnerPreflightError(
            "net_new_only mode requires reading existing observations rather than "
            "require_empty_persistence_tables=True."
        )
    effective_enforce_counts = (
        (scope == "pilot" and not net_new_only)
        if enforce_expected_pilot_counts is None
        else enforce_expected_pilot_counts
    )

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
        require_empty_persistence_tables=effective_require_empty,
        require_postgres=require_postgres,
        scope=scope,
        approved_meter_names=approved_meters,
        approved_field_to_parameter=approved_fields,
    )

    full_lookup = build_csv_series_lookup_from_db(
        db,
        source_id=source_id,
        plant_id=plant_id,
        include_draft=False,
    )
    pilot_lookup, pilot_targets = filter_pilot_series_lookup(
        full_lookup,
        approved_meter_names=approved_meters,
        approved_field_to_parameter=approved_fields,
    )
    if len(pilot_targets) != expected_target_count:
        raise RunnerPreflightError(
            f"Expected {expected_target_count} '{scope}' targets after strict filtering, "
            f"got {len(pilot_targets)}."
        )

    existing_canonical_keys: set[tuple[str, str, datetime]] = set()
    existing_canonical_mp_keys: set[tuple[int, datetime]] = set()
    existing_fingerprints: set[str] = set()
    mp_by_id: dict[int, MeterParameter] = {}
    mapping_by_id: dict[int, MeterParameterMapping] = {}
    if db_check.approved_meter_parameter_ids:
        mp_by_id = {
            mp.id: mp
            for mp in db.execute(
                select(MeterParameter)
                .options(joinedload(MeterParameter.parameter))
                .where(
                    MeterParameter.id.in_(sorted(db_check.approved_meter_parameter_ids))
                )
            ).scalars()
        }

    if (mode == "dry-run" or net_new_only) and db_check.approved_meter_parameter_ids:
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
            existing_canonical_mp_keys.add((mp_int, aware_ts))
            existing_canonical_keys.add(
                (
                    db_check.mp_id_to_meter_id[mp_int],
                    db_check.mp_id_to_parameter_code[mp_int],
                    aware_ts,
                )
            )

    if net_new_only:
        existing_fingerprints = set(
            db.execute(select(TelemetrySourceObservation.observation_fingerprint))
            .scalars()
            .all()
        )
        mapping_by_id = {
            m.id: m
            for m in db.execute(
                select(MeterParameterMapping).where(
                    MeterParameterMapping.meter_parameter_id.in_(
                        sorted(db_check.approved_meter_parameter_ids)
                    )
                )
            ).scalars()
        }

    adapter = CsvTelemetryReplayAdapter(
        csv_path=csv_path,
        source_id=source_id,
        series_lookup=pilot_lookup,
        expected_meter_names=approved_meters,
        default_source_timezone="UTC",
        localize_naive_timestamps=False,
        max_batch_records=batch_size,
    )

    total_rows = [0]
    outside_window = [0]
    excluded_reasons: Counter[str] = Counter()
    excluded_total = 0
    excluded_existing_count = 0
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
    already_persisted_count = 0
    new_eligible_count = 0
    negative_active_power_count = 0
    mapping_resolution_failures = 0
    observed_timestamps: set[str] = set()
    candidate_fingerprints: set[str] = set()
    candidate_canonical_mp_keys: set[tuple[int, datetime]] = set()
    cumulative_samples_by_key: dict[tuple[str, str], list[NormalizedTelemetrySampleDto]] = defaultdict(list)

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
        # Strict double-guard: ensure every raw record belongs strictly to approved scope MPs.
        for rec in raw_records:
            if rec.meter_parameter_id not in db_check.approved_meter_parameter_ids:
                raise RunnerPreflightError(
                    f"Unexpected out-of-scope meter_parameter_id {rec.meter_parameter_id} in batch."
                )
            if rec.source_field not in approved_fields:
                raise RunnerPreflightError(
                    f"Unexpected out-of-scope source_field '{rec.source_field}' in batch."
                )

        diagnostic_invalid_mids = resolve_scope_diagnostic_invalid_meters(scope)
        if diagnostic_invalid_mids:
            raw_records = [
                (
                    rec.model_copy(update={"source_quality_status": "invalid"})
                    if db_check.mp_id_to_meter_id[rec.meter_parameter_id] in diagnostic_invalid_mids
                    else rec
                )
                for rec in raw_records
            ]

        duplicate_rows_count += len(batch.duplicate_observations)
        pilot_genuine_q, batch_excluded = _split_quarantined_for_pilot_policy(
            batch.quarantined_records,
            excluded_reasons_counter=excluded_reasons,
            approved_meter_names=approved_meters,
            approved_field_to_parameter=approved_fields,
        )
        excluded_total += batch_excluded
        genuine_quarantined_total += len(pilot_genuine_q)

        selected_records = raw_records
        if net_new_only and raw_records:
            pre_processed = process_raw_telemetry_batch(
                db,
                raw_records,
                fallback_policy="on_missing_primary",
                localize_naive_timestamps=False,
                provider_errors=(),
            )
            if len(pre_processed.record_outcomes) != len(raw_records):
                raise RunnerPreflightError(
                    "Outcome count mismatch while isolating net-new observations."
                )
            net_new_records: list[ProviderRawTelemetryRecord] = []
            for rec, outcome in zip(raw_records, pre_processed.record_outcomes):
                if outcome.status != "normalized":
                    raise RunnerPreflightError(
                        f"Unexpected outcome status '{outcome.status}' during net-new selection "
                        f"(mp={rec.meter_parameter_id}, ts={rec.timestamp})."
                    )
                mp_obj = mp_by_id[rec.meter_parameter_id]
                mapping_obj = (
                    mapping_by_id.get(outcome.mapping_id)
                    if outcome.mapping_id is not None
                    else None
                )
                obs_fields = _build_observation_fields(
                    outcome=outcome,
                    mp=mp_obj,
                    mapping=mapping_obj,
                    raw_record=rec,
                )
                fp = str(obs_fields["observation_fingerprint"])
                ts_utc = obs_fields["timestamp_utc"]
                assert isinstance(ts_utc, datetime)
                ckey = (rec.meter_parameter_id, ts_utc)
                if fp in existing_fingerprints or ckey in existing_canonical_mp_keys:
                    excluded_existing_count += 1
                    continue
                if fp in candidate_fingerprints or ckey in candidate_canonical_mp_keys:
                    raise RunnerPreflightError(
                        f"Duplicate net-new candidate detected in CSV stream (mp={rec.meter_parameter_id}, ts={ts_utc})."
                    )
                candidate_fingerprints.add(fp)
                candidate_canonical_mp_keys.add(ckey)
                net_new_records.append(rec)
            selected_records = net_new_records

        for rec in selected_records:
            per_meter_counts[db_check.mp_id_to_meter_id[rec.meter_parameter_id]] += 1
            per_param_counts[db_check.mp_id_to_parameter_code[rec.meter_parameter_id]] += 1
            observed_timestamps.add(
                rec.timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            )

        records_submitted += len(selected_records)

        if selected_records:
            processed = process_raw_telemetry_batch(
                db,
                selected_records,
                fallback_policy="on_missing_primary",
                localize_naive_timestamps=False,
                provider_errors=(),
            )
        else:
            processed = TelemetryBatchProcessingResult(total_input_records=0)

        for status_key, cnt in processed.outcome_counts.items():
            outcome_counts[status_key] += cnt
            if status_key != "normalized":
                mapping_resolution_failures += cnt

        norm_cnt = len(processed.normalized_samples)
        usable_cnt = sum(
            1 for s in processed.normalized_samples if s.is_usable_for_official_kpi
        )
        normalized_total += norm_cnt
        usable_total += usable_cnt
        unusable_total += norm_cnt - usable_cnt

        for sample in processed.normalized_samples:
            if (
                sample.parameter_code == "active_power"
                and sample.normalized_value is not None
                and sample.normalized_value < 0
                and sample.is_usable_for_official_kpi
            ):
                negative_active_power_count += 1
            if mode == "dry-run" and sample.is_usable_for_official_kpi:
                sample_key = (
                    sample.meter_id,
                    sample.parameter_code,
                    sample.timestamp_utc.astimezone(timezone.utc),
                )
                if sample_key in existing_canonical_keys:
                    already_persisted_count += 1
                else:
                    new_eligible_count += 1
            if mode == "dry-run":
                cumulative_samples_by_key[(sample.meter_id, sample.parameter_code)].append(sample)

        if selected_records or pilot_genuine_q or processed.provider_errors:
            batches_for_persistence.append((processed, pilot_genuine_q, selected_records))

    fp_collisions = len(candidate_fingerprints & existing_fingerprints)
    ck_collisions = len(candidate_canonical_mp_keys & existing_canonical_mp_keys)
    if net_new_only:
        if fp_collisions != 0:
            raise RunnerPreflightError(
                f"Detected {fp_collisions} fingerprint collision(s) with existing observations."
            )
        if ck_collisions != 0:
            raise RunnerPreflightError(
                f"Detected {ck_collisions} canonical-key collision(s) with existing samples."
            )
        if expected_net_new_count is not None and records_submitted != expected_net_new_count:
            raise RunnerPreflightError(
                f"Net-new candidate count mismatch: expected {expected_net_new_count}, "
                f"got {records_submitted}."
            )

    if effective_enforce_counts:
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

    cumulative_status_counts: Counter[str] = Counter()
    cumulative_diag_counts: Counter[str] = Counter()
    if mode == "dry-run":
        for mp_obj in sorted(mp_by_id.values(), key=lambda m: m.id):
            if mp_obj.reading_mode != "cumulative_register":
                continue
            samples_for_mp = cumulative_samples_by_key.get(
                (mp_obj.meter_id, mp_obj.parameter_code), []
            )
            if not samples_for_mp:
                continue
            # Read-only in-memory validation via compute_cumulative_consumption; never persisted.
            cum_eval = compute_cumulative_consumption(
                samples_for_mp,
                meter_parameter=mp_obj,
                bounds=mp_obj.parameter,
                policy=CumulativeDeltaPolicy(max_gap_seconds=3600),
            )
            for status_k, status_cnt in cum_eval.status_counts.items():
                cumulative_status_counts[status_k] += status_cnt
            for interval in cum_eval.intervals:
                cumulative_diag_counts[interval.diagnostic_code] += 1

    expected_planning = _SCOPE_EXPECTED_COUNTS[scope]
    summary = PilotExecutionSummary(
        mode=mode,
        scope=scope,
        net_new_only=net_new_only,
        expected_planning_count=(
            expected_net_new_count
            if net_new_only and expected_net_new_count is not None
            else expected_planning
        ),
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
        excluded_existing_count=excluded_existing_count,
        fingerprint_collisions=fp_collisions,
        canonical_key_collisions=ck_collisions,
        already_persisted_sample_count=already_persisted_count,
        new_eligible_sample_count=new_eligible_count,
        negative_active_power_count=negative_active_power_count,
        mapping_resolution_failures=mapping_resolution_failures,
        timestamps_observed=sorted(observed_timestamps),
        baseline_db_counts=dict(db_check.persistence_table_counts),
        excluded_reason_counts=dict(sorted(excluded_reasons.items())),
        per_meter_counts=dict(sorted(per_meter_counts.items(), key=lambda x: int(x[0]))),
        per_parameter_counts=dict(sorted(per_param_counts.items())),
        outcome_counts=dict(sorted(outcome_counts.items())),
        cumulative_validation_status_counts=dict(sorted(cumulative_status_counts.items())),
        cumulative_validation_diagnostic_counts=dict(sorted(cumulative_diag_counts.items())),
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
        "--scope",
        choices=(
            "pilot",
            "wave1",
            "wave1_current",
            "wave1_voltage",
            "wave1_voltage_all",
            "wave1_energy",
        ),
        default="pilot",
        help=(
            "Meter/parameter scope to ingest or validate: 4-meter 'pilot', "
            "31-meter 'wave1', 31-meter 'wave1_current', 30-clean-meter "
            "'wave1_voltage', 31-meter 'wave1_voltage_all' (marks meter 22 "
            "as source_quality_status='invalid' diagnostics), or 30-clean-meter "
            "'wave1_energy' (default: pilot)."
        ),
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
        "--net-new-only",
        action="store_true",
        help="Exclude already-persisted observation fingerprints and canonical keys without replay.",
    )
    parser.add_argument(
        "--expected-net-new-count",
        type=int,
        default=None,
        help="Optional strict guard requiring an exact net-new candidate count before persistence.",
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
        "scope": summary.scope,
        "net_new_only": summary.net_new_only,
        "expected_planning_count": summary.expected_planning_count,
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
        "baseline_db_counts": summary.baseline_db_counts,
        "batches_executed": summary.batches_executed,
        "total_csv_rows_read": summary.total_csv_rows_read,
        "outside_window_rows": summary.outside_window_rows,
        "pilot_records_submitted": summary.pilot_records_submitted,
        "pilot_normalized_count": summary.pilot_normalized_count,
        "pilot_usable_count": summary.pilot_usable_count,
        "pilot_unusable_count": summary.pilot_unusable_count,
        "excluded_existing_count": summary.excluded_existing_count,
        "fingerprint_collisions": summary.fingerprint_collisions,
        "canonical_key_collisions": summary.canonical_key_collisions,
        "already_persisted_sample_count": summary.already_persisted_sample_count,
        "new_eligible_sample_count": summary.new_eligible_sample_count,
        "negative_active_power_count": summary.negative_active_power_count,
        "mapping_resolution_failures": summary.mapping_resolution_failures,
        "pilot_duplicate_rows": summary.pilot_duplicate_rows,
        "pilot_genuine_quarantined_count": summary.pilot_genuine_quarantined_count,
        "excluded_out_of_scope_count": summary.excluded_out_of_scope_count,
        "excluded_reason_counts": summary.excluded_reason_counts,
        "timestamps_observed": summary.timestamps_observed,
        "per_meter_counts": summary.per_meter_counts,
        "per_parameter_counts": summary.per_parameter_counts,
        "outcome_counts": summary.outcome_counts,
        "cumulative_validation_status_counts": summary.cumulative_validation_status_counts,
        "cumulative_validation_diagnostic_counts": summary.cumulative_validation_diagnostic_counts,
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
            "Starting Plant 2011 ingestion runner in mode=%s scope=%s targeting %s.",
            args.mode,
            args.scope,
            db_url.render_as_string(hide_password=True),
        )
        engine = create_engine(db_url, pool_pre_ping=True)
        if args.net_new_only and args.allow_replay:
            raise RunnerPreflightError("--net-new-only cannot be combined with --allow-replay.")
        require_empty = (
            (args.mode == "persist")
            and (not args.allow_replay)
            and (not args.net_new_only)
        )
        with Session(bind=engine, expire_on_commit=False) as db:
            summary = execute_pilot_ingestion(
                db,
                mode=args.mode,
                scope=args.scope,
                net_new_only=args.net_new_only,
                expected_net_new_count=args.expected_net_new_count,
                confirm=args.confirm,
                expected_db_name=args.expected_db,
                csv_path=args.csv_path,
                json_path=args.json_path,
                start_time_utc=start_dt,
                end_time_utc=end_dt,
                batch_size=args.batch_size,
                require_empty_persistence_tables=require_empty,
                require_postgres=True,
                enforce_expected_pilot_counts=(args.scope == "pilot" and not args.net_new_only),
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
