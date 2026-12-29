"""Idempotent master-data registration for the synthetic Water pilot (Milestone W2A).

Reads the validated synthetic Water metadata files:
    - synthetic_data/water_pilot_v1/water_manifest.json
    - synthetic_data/water_pilot_v1/water_meters.json

Registers in one atomic transaction (when `--mode persist --confirm ...` is passed):
    - 1 isolated synthetic plant (`SIM-PLANT-WATER-01`)
    - 1 telemetry source (`SRC-SYNTHETIC-WATER-SIM`)
    - 6 synthetic water meters (`SIM-WTR-M01` through `SIM-WTR-M06`)
    - 12 meter parameters (`water_flow_rate` + `total_volume` per meter)
    - 12 verified source parameter mappings

Defaults strictly to `--mode dry-run` (read-only validation; zero database writes).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.session import dispose_engine, get_engine
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import (
    MeterCreate,
    MeterParameterCreate,
    MeterParameterMappingCreate,
)
from app.schemas.plant import PlantCreate
from app.schemas.telemetry_source import TelemetrySourceCreate
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataValidationError,
)
from app.services.meter_hierarchy_aggregation import validate_meter_hierarchy
from app.services.meters import (
    _COMPATIBLE_READING_MODES,
    _validate_plant_total_rules,
)
from app.services.telemetry_mapping_resolver import resolve_mapping_for_timestamp


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST_PATH = (
    REPO_ROOT / "synthetic_data" / "water_pilot_v1" / "water_manifest.json"
)
DEFAULT_METERS_PATH = (
    REPO_ROOT / "synthetic_data" / "water_pilot_v1" / "water_meters.json"
)

EXPECTED_DB_NAME = "utility_dashboard_test"
EXPECTED_ALEMBIC_REVISION = "0006_telemetry_persistence"

SYNTHETIC_PLANT_ID = "SIM-PLANT-WATER-01"
SYNTHETIC_PLANT_CODE = "SIM-WTR-01"
SYNTHETIC_PLANT_NAME = "Synthetic Water Pilot Plant (Simulated)"
SYNTHETIC_PLANT_TIMEZONE = "Asia/Kolkata"
SYNTHETIC_PLANT_LOCATION = "Simulated Water Dataset (Non-Production)"

SYNTHETIC_SOURCE_ID = "SRC-SYNTHETIC-WATER-SIM"
SYNTHETIC_SOURCE_NAME = "Synthetic Water Pilot CSV Simulator"
SYNTHETIC_SOURCE_TYPE = "manual"
SYNTHETIC_SOURCE_BUCKET = "SYNTHETIC_WATER_SIM"
SYNTHETIC_SOURCE_MEASUREMENT = "SYNTHETIC_WATER_DATA/SIM"
SYNTHETIC_SOURCE_NOTES = (
    "Synthetic Water simulation dataset ONLY (synthetic_water_pilot_v1). "
    "Does not represent real plant SCADA or InfluxDB telemetry."
)

SYNTHETIC_EXPECTED_METER_IDS: tuple[str, ...] = (
    "SIM-WTR-M01",
    "SIM-WTR-M02",
    "SIM-WTR-M03",
    "SIM-WTR-M04",
    "SIM-WTR-M05",
    "SIM-WTR-M06",
)
SYNTHETIC_FRESH_INCOMER_IDS: tuple[str, ...] = ("SIM-WTR-M01", "SIM-WTR-M02")
SYNTHETIC_EXPECTED_PARENT_MAP: dict[str, str | None] = {
    "SIM-WTR-M01": None,
    "SIM-WTR-M02": None,
    "SIM-WTR-M03": None,
    "SIM-WTR-M04": None,
    "SIM-WTR-M05": None,
    "SIM-WTR-M06": "SIM-WTR-M04",
}
SYNTHETIC_METER_CODES: dict[str, str] = {
    "SIM-WTR-M01": "SIM_WTR_M01",
    "SIM-WTR-M02": "SIM_WTR_M02",
    "SIM-WTR-M03": "SIM_WTR_M03",
    "SIM-WTR-M04": "SIM_WTR_M04",
    "SIM-WTR-M05": "SIM_WTR_M05",
    "SIM-WTR-M06": "SIM_WTR_M06",
}
SYNTHETIC_TAG_FILTERS: dict[str, str] = {
    "dataset": "synthetic_water_pilot_v1",
    "is_synthetic": "true",
    "plant_id": SYNTHETIC_PLANT_ID,
    "utility_type": "water",
}

EXPECTED_PARAMETER_SPECS: dict[str, dict[str, Any]] = {
    "water_flow_rate": {
        "target_unit_code": "KL/hr",
        "quantity_type": "volume_flow_rate",
        "reading_mode": "instantaneous",
        "reset_policy": "flag_unavailable",
        "expected_interval_seconds": None,
        "source_field": "WaterFlowRate",
    },
    "total_volume": {
        "target_unit_code": "KL",
        "quantity_type": "volume",
        "reading_mode": "cumulative_register",
        "reset_policy": "flag_unavailable",
        "expected_interval_seconds": 900,
        "source_field": "TotalVolume",
    },
}

PLANT_2011_ID = "2011"
REGISTRATION_CONFIRMATION_TOKEN = "REGISTER-SYNTHETIC-WATER-PILOT"


@dataclass(frozen=True, slots=True)
class SyntheticWaterParameterSpec:
    parameter_code: str
    target_unit_code: str
    reading_mode: str
    reset_policy: str
    expected_interval_seconds: int | None
    dedup_policy: str
    source_field: str


@dataclass(frozen=True, slots=True)
class SyntheticWaterMeterSpec:
    meter_id: str
    meter_code: str
    meter_name: str
    utility_type: str
    scope_type: str
    meter_role: str
    parent_meter_id: str | None
    include_in_plant_total: bool
    remarks: str
    parameters: tuple[SyntheticWaterParameterSpec, ...]


@dataclass(frozen=True, slots=True)
class SyntheticWaterRegistrationSpec:
    plant: PlantCreate
    source: TelemetrySourceCreate
    measurement: str
    sampling_interval_seconds: int
    meters: tuple[SyntheticWaterMeterSpec, ...]


@dataclass(frozen=True, slots=True)
class WaterRegistrationSummary:
    """Structured execution report for synthetic Water master-data registration."""

    mode: str
    dry_run: bool
    database_name: str
    alembic_revision: str | None
    plant_id: str
    source_id: str
    expected_meter_count: int
    expected_parameter_count: int
    expected_mapping_count: int
    registered_meter_ids: tuple[str, ...]
    fresh_incomer_meter_ids: tuple[str, ...]
    m06_parent_meter_id: str | None
    plant_created: int
    plant_existing: int
    source_created: int
    source_existing: int
    meters_created: int
    meters_existing: int
    parameters_created: int
    parameters_existing: int
    mappings_created: int
    mappings_existing: int
    resolver_verified_count: int
    hierarchy_valid: bool
    plant_2011_meters_before: int
    plant_2011_meters_after: int
    plant_2011_parameters_before: int
    plant_2011_parameters_after: int


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise MasterDataValidationError(
            f"Required {label} file does not exist: {path}"
        )
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MasterDataValidationError(
            f"Malformed JSON in {label} ({path}): {exc.msg}."
        ) from exc
    if not isinstance(loaded, dict):
        raise MasterDataValidationError(
            f"{label} ({path}) must decode to a JSON object."
        )
    return loaded


def _sort_meters_parent_first(
    specs: list[SyntheticWaterMeterSpec],
) -> tuple[SyntheticWaterMeterSpec, ...]:
    """Topologically order meters so parent meters precede child meters."""
    remaining = {spec.meter_id: spec for spec in specs}
    ordered: list[SyntheticWaterMeterSpec] = []
    inserted: set[str] = set()

    while remaining:
        progressed = False
        for meter_id in sorted(remaining):
            spec = remaining[meter_id]
            if spec.parent_meter_id is None or spec.parent_meter_id in inserted:
                ordered.append(spec)
                inserted.add(meter_id)
                del remaining[meter_id]
                progressed = True
        if not progressed:
            raise MasterDataValidationError(
                "Circular or unresolved parent_meter_id dependency in synthetic water metadata."
            )
    return tuple(ordered)


def load_synthetic_water_spec(
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    meters_path: Path = DEFAULT_METERS_PATH,
) -> SyntheticWaterRegistrationSpec:
    """Load and strictly validate synthetic Water metadata JSON artifacts."""
    manifest = _read_json_object(manifest_path, "water_manifest.json")
    meters_doc = _read_json_object(meters_path, "water_meters.json")

    if manifest.get("is_synthetic") is not True or meters_doc.get("is_synthetic") is not True:
        raise MasterDataValidationError(
            "Both water_manifest.json and water_meters.json must explicitly set is_synthetic=true."
        )

    plant_id = str(meters_doc.get("plant_id") or "").strip()
    manifest_plant_id = str(manifest.get("plant_id") or "").strip()
    if plant_id != SYNTHETIC_PLANT_ID or manifest_plant_id != SYNTHETIC_PLANT_ID:
        raise MasterDataValidationError(
            f"Plant ID mismatch: expected '{SYNTHETIC_PLANT_ID}', got "
            f"manifest='{manifest_plant_id}', meters='{plant_id}'."
        )
    if plant_id == PLANT_2011_ID:
        raise MasterDataValidationError(
            "Refusing synthetic registration targeting Plant 2011."
        )

    source_id = str(meters_doc.get("source_id") or "").strip()
    if source_id != SYNTHETIC_SOURCE_ID:
        raise MasterDataValidationError(
            f"Source ID mismatch: expected '{SYNTHETIC_SOURCE_ID}', got '{source_id}'."
        )

    measurement = str(meters_doc.get("measurement") or "").strip()
    manifest_measurement = str(manifest.get("measurement") or "").strip()
    if (
        measurement != SYNTHETIC_SOURCE_MEASUREMENT
        or manifest_measurement != SYNTHETIC_SOURCE_MEASUREMENT
    ):
        raise MasterDataValidationError(
            f"Measurement mismatch: expected '{SYNTHETIC_SOURCE_MEASUREMENT}', got "
            f"manifest='{manifest_measurement}', meters='{measurement}'."
        )

    bucket = str(manifest.get("bucket") or "").strip()
    if bucket != SYNTHETIC_SOURCE_BUCKET:
        raise MasterDataValidationError(
            f"Manifest bucket mismatch: expected '{SYNTHETIC_SOURCE_BUCKET}', got '{bucket}'."
        )

    sampling_seconds = meters_doc.get("sampling_interval_seconds")
    manifest_sampling = manifest.get("sampling_interval_seconds")
    if sampling_seconds != 900 or manifest_sampling != 900:
        raise MasterDataValidationError(
            f"Expected sampling_interval_seconds=900, got manifest={manifest_sampling}, meters={sampling_seconds}."
        )

    timezone_reporting = str(meters_doc.get("timezone_reporting") or "").strip()
    if timezone_reporting != SYNTHETIC_PLANT_TIMEZONE:
        raise MasterDataValidationError(
            f"Expected timezone_reporting='{SYNTHETIC_PLANT_TIMEZONE}', got '{timezone_reporting}'."
        )

    raw_meters = meters_doc.get("meters")
    manifest_meter_count = manifest.get("meter_count")
    if not isinstance(raw_meters, list) or len(raw_meters) != len(SYNTHETIC_EXPECTED_METER_IDS):
        raise MasterDataValidationError(
            f"Expected {len(SYNTHETIC_EXPECTED_METER_IDS)} meters in water_meters.json."
        )
    if manifest_meter_count != len(SYNTHETIC_EXPECTED_METER_IDS):
        raise MasterDataValidationError(
            f"Manifest meter_count={manifest_meter_count} does not match expected {len(SYNTHETIC_EXPECTED_METER_IDS)}."
        )

    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    parsed_meters: list[SyntheticWaterMeterSpec] = []

    for raw_meter in raw_meters:
        if not isinstance(raw_meter, dict):
            raise MasterDataValidationError("Each meter entry must be a JSON object.")

        meter_id = str(raw_meter.get("meter_id") or "").strip()
        meter_name = str(raw_meter.get("meter_name") or "").strip()
        utility_type = str(raw_meter.get("utility_type") or "").strip()
        scope_type = str(raw_meter.get("scope_type") or "").strip()
        meter_role = str(raw_meter.get("meter_role") or "").strip()
        raw_parent = raw_meter.get("parent_meter_id")
        parent_meter_id = (
            str(raw_parent).strip() if raw_parent is not None else None
        )
        include_in_plant_total = raw_meter.get("include_in_plant_total")

        if meter_id not in SYNTHETIC_EXPECTED_METER_IDS:
            raise MasterDataValidationError(
                f"Unexpected synthetic water meter_id '{meter_id}'."
            )
        if meter_id in seen_ids:
            raise MasterDataValidationError(f"Duplicate meter_id '{meter_id}'.")
        if not meter_name or meter_name in seen_names:
            raise MasterDataValidationError(
                f"Invalid or duplicate meter_name '{meter_name}'."
            )
        seen_ids.add(meter_id)
        seen_names.add(meter_name)

        if utility_type != "water":
            raise MasterDataValidationError(
                f"Meter '{meter_id}' must have utility_type='water', got '{utility_type}'."
            )
        if not isinstance(include_in_plant_total, bool):
            raise MasterDataValidationError(
                f"Meter '{meter_id}' include_in_plant_total must be boolean."
            )
        expected_fresh = meter_id in SYNTHETIC_FRESH_INCOMER_IDS
        if include_in_plant_total is not expected_fresh:
            raise MasterDataValidationError(
                f"Meter '{meter_id}' include_in_plant_total={include_in_plant_total} "
                f"violates expected fresh-incomer rule ({expected_fresh})."
            )
        if expected_fresh and (scope_type != "plant" or meter_role != "fresh_incomer"):
            raise MasterDataValidationError(
                f"Fresh incomer '{meter_id}' must have scope_type='plant' and meter_role='fresh_incomer'."
            )
        if parent_meter_id != SYNTHETIC_EXPECTED_PARENT_MAP[meter_id]:
            raise MasterDataValidationError(
                f"Meter '{meter_id}' parent_meter_id={parent_meter_id!r}, expected "
                f"{SYNTHETIC_EXPECTED_PARENT_MAP[meter_id]!r}."
            )
        if meter_id == "SIM-WTR-M06" and meter_role != "sub_feeder":
            raise MasterDataValidationError(
                "SIM-WTR-M06 must carry meter_role='sub_feeder'."
            )

        raw_params = raw_meter.get("parameters")
        if not isinstance(raw_params, list) or len(raw_params) != len(EXPECTED_PARAMETER_SPECS):
            raise MasterDataValidationError(
                f"Meter '{meter_id}' must define exactly {len(EXPECTED_PARAMETER_SPECS)} parameters."
            )

        parsed_params: list[SyntheticWaterParameterSpec] = []
        seen_param_codes: set[str] = set()
        for raw_param in raw_params:
            if not isinstance(raw_param, dict):
                raise MasterDataValidationError(
                    f"Parameter definition on '{meter_id}' must be a JSON object."
                )
            param_code = str(raw_param.get("parameter_code") or "").strip()
            expected_spec = EXPECTED_PARAMETER_SPECS.get(param_code)
            if expected_spec is None or param_code in seen_param_codes:
                raise MasterDataValidationError(
                    f"Unexpected or duplicate parameter '{param_code}' on meter '{meter_id}'."
                )
            seen_param_codes.add(param_code)

            target_unit = str(raw_param.get("target_unit_code") or "").strip()
            reading_mode = str(raw_param.get("reading_mode") or "").strip()
            reset_policy = str(
                raw_param.get("reset_policy") or expected_spec["reset_policy"]
            ).strip()
            expected_interval = raw_param.get("expected_interval_seconds")
            source_field = str(raw_param.get("source_field") or "").strip()

            if target_unit != expected_spec["target_unit_code"]:
                raise MasterDataValidationError(
                    f"{meter_id}.{param_code} target_unit_code={target_unit!r}, "
                    f"expected {expected_spec['target_unit_code']!r}."
                )
            if reading_mode != expected_spec["reading_mode"]:
                raise MasterDataValidationError(
                    f"{meter_id}.{param_code} reading_mode={reading_mode!r}, "
                    f"expected {expected_spec['reading_mode']!r}."
                )
            if reset_policy != expected_spec["reset_policy"]:
                raise MasterDataValidationError(
                    f"{meter_id}.{param_code} reset_policy={reset_policy!r}, "
                    f"expected {expected_spec['reset_policy']!r}."
                )
            if expected_interval != expected_spec["expected_interval_seconds"]:
                raise MasterDataValidationError(
                    f"{meter_id}.{param_code} expected_interval_seconds={expected_interval!r}, "
                    f"expected {expected_spec['expected_interval_seconds']!r}."
                )
            if source_field != expected_spec["source_field"]:
                raise MasterDataValidationError(
                    f"{meter_id}.{param_code} source_field={source_field!r}, "
                    f"expected {expected_spec['source_field']!r}."
                )

            parsed_params.append(
                SyntheticWaterParameterSpec(
                    parameter_code=param_code,
                    target_unit_code=target_unit,
                    reading_mode=reading_mode,
                    reset_policy=reset_policy,
                    expected_interval_seconds=expected_interval,
                    dedup_policy="latest_wins",
                    source_field=source_field,
                )
            )

        boundary_desc = str(raw_meter.get("boundary_description") or "").strip()
        remarks = f"SYNTHETIC SIMULATION METER: {boundary_desc}"[:500]

        parsed_meters.append(
            SyntheticWaterMeterSpec(
                meter_id=meter_id,
                meter_code=SYNTHETIC_METER_CODES[meter_id],
                meter_name=meter_name,
                utility_type=utility_type,
                scope_type=scope_type,
                meter_role=meter_role,
                parent_meter_id=parent_meter_id,
                include_in_plant_total=include_in_plant_total,
                remarks=remarks,
                parameters=tuple(
                    sorted(parsed_params, key=lambda item: item.parameter_code)
                ),
            )
        )

    if seen_ids != set(SYNTHETIC_EXPECTED_METER_IDS):
        raise MasterDataValidationError(
            f"Incomplete synthetic water meter set: {sorted(seen_ids)}"
        )

    ordered_meters = _sort_meters_parent_first(parsed_meters)

    # Validate parsed hierarchy rules with existing hierarchy engine before any DB action.
    preview_nodes = [
        Meter(
            meter_id=spec.meter_id,
            meter_code=spec.meter_code,
            meter_name=spec.meter_name,
            utility_type=spec.utility_type,
            scope_type=spec.scope_type,
            meter_role=spec.meter_role,
            plant_id=SYNTHETIC_PLANT_ID,
            area_id=None,
            parent_meter_id=spec.parent_meter_id,
            include_in_plant_total=spec.include_in_plant_total,
            is_active=True,
        )
        for spec in ordered_meters
    ]
    hierarchy_report = validate_meter_hierarchy(
        preview_nodes,
        expected_plant_id=SYNTHETIC_PLANT_ID,
    )
    if not hierarchy_report.is_valid:
        raise MasterDataValidationError(
            f"Synthetic meter hierarchy validation failed: {hierarchy_report.issues}"
        )

    plant_payload = PlantCreate(
        plant_id=SYNTHETIC_PLANT_ID,
        plant_code=SYNTHETIC_PLANT_CODE,
        plant_name=SYNTHETIC_PLANT_NAME,
        timezone=SYNTHETIC_PLANT_TIMEZONE,
        location=SYNTHETIC_PLANT_LOCATION,
        is_active=True,
    )
    source_payload = TelemetrySourceCreate(
        source_id=SYNTHETIC_SOURCE_ID,
        source_name=SYNTHETIC_SOURCE_NAME,
        source_type=SYNTHETIC_SOURCE_TYPE,
        connection_profile_key=None,
        influx_org=None,
        influx_bucket=SYNTHETIC_SOURCE_BUCKET,
        default_timezone="UTC",
        notes=SYNTHETIC_SOURCE_NOTES,
        is_active=True,
    )

    return SyntheticWaterRegistrationSpec(
        plant=plant_payload,
        source=source_payload,
        measurement=measurement,
        sampling_interval_seconds=sampling_seconds,
        meters=ordered_meters,
    )


def _verify_database_and_catalogs(
    db: Session,
    *,
    expected_db_name: str | None,
) -> tuple[str, str | None, int, int]:
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        db_name = "sqlite"
        revision = None
    else:
        db_name = str(db.execute(text("SELECT current_database()")).scalar_one())
        if expected_db_name is not None and db_name != expected_db_name:
            raise MasterDataValidationError(
                f"Refusing execution against database '{db_name}'; expected '{expected_db_name}'."
            )
        revision_raw = db.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
        revision = str(revision_raw) if revision_raw is not None else None
        if revision != EXPECTED_ALEMBIC_REVISION:
            raise MasterDataValidationError(
                f"Unexpected Alembic revision '{revision}'; expected '{EXPECTED_ALEMBIC_REVISION}'."
            )

    for param_code, spec in EXPECTED_PARAMETER_SPECS.items():
        param_row = db.get(MeasurementParameter, param_code)
        if (
            param_row is None
            or not param_row.is_active
            or param_row.utility_type != "water"
            or param_row.default_unit_code != spec["target_unit_code"]
            or param_row.value_semantics != spec["reading_mode"]
        ):
            raise MasterDataValidationError(
                f"MeasurementParameter '{param_code}' catalog definition is missing, "
                "inactive, or incompatible."
            )
        unit_row = db.get(EngineeringUnit, spec["target_unit_code"])
        if (
            unit_row is None
            or not unit_row.is_active
            or unit_row.quantity_type != spec["quantity_type"]
        ):
            raise MasterDataValidationError(
                f"EngineeringUnit '{spec['target_unit_code']}' is missing, inactive, "
                f"or has unexpected quantity_type."
            )

    p2011_meters = int(
        db.scalar(
            select(func.count()).select_from(Meter).where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )
    p2011_params = int(
        db.scalar(
            select(func.count())
            .select_from(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )
    return db_name, revision, p2011_meters, p2011_params


def _validate_existing_plant(existing: Plant, expected: PlantCreate) -> None:
    if (
        existing.plant_code != expected.plant_code
        or existing.plant_name != expected.plant_name
        or existing.timezone != expected.timezone
        or existing.location != expected.location
        or existing.is_active != expected.is_active
    ):
        raise MasterDataConflictError(
            f"Existing Plant '{existing.plant_id}' conflicts with synthetic Water plant spec."
        )


def _validate_existing_source(
    existing: TelemetrySource,
    expected: TelemetrySourceCreate,
) -> None:
    if (
        existing.source_name != expected.source_name
        or existing.source_type != expected.source_type
        or existing.influx_bucket != expected.influx_bucket
        or existing.default_timezone != expected.default_timezone
        or existing.notes != expected.notes
        or existing.is_active != expected.is_active
    ):
        raise MasterDataConflictError(
            f"Existing TelemetrySource '{existing.source_id}' conflicts with synthetic Water source spec."
        )


def _validate_existing_meter(existing: Meter, expected: MeterCreate) -> None:
    if (
        existing.plant_id != expected.plant_id
        or existing.meter_code != expected.meter_code
        or existing.meter_name != expected.meter_name
        or existing.utility_type != expected.utility_type
        or existing.scope_type != expected.scope_type
        or existing.meter_role != expected.meter_role
        or existing.area_id != expected.area_id
        or existing.parent_meter_id != expected.parent_meter_id
        or existing.include_in_plant_total != expected.include_in_plant_total
        or existing.remarks != expected.remarks
        or existing.is_active != expected.is_active
    ):
        raise MasterDataConflictError(
            f"Existing Meter '{existing.meter_id}' conflicts with synthetic Water meter spec."
        )


def _validate_existing_meter_parameter(
    existing: MeterParameter,
    expected: MeterParameterCreate,
) -> None:
    if (
        existing.target_unit_code != expected.target_unit_code
        or existing.reading_mode != expected.reading_mode
        or existing.register_max_value is not None
        or existing.rollover_threshold_ratio is not None
        or existing.reset_policy != expected.reset_policy
        or existing.boundary_tolerance_seconds != expected.boundary_tolerance_seconds
        or existing.expected_interval_seconds != expected.expected_interval_seconds
        or existing.freshness_stale_seconds != expected.freshness_stale_seconds
        or existing.offline_timeout_seconds != expected.offline_timeout_seconds
        or existing.dedup_policy != expected.dedup_policy
        or existing.is_active != expected.is_active
    ):
        raise MasterDataConflictError(
            f"Existing MeterParameter id={existing.id} ({existing.meter_id}.{existing.parameter_code}) "
            "conflicts with synthetic Water parameter spec."
        )


def _validate_existing_mapping(
    existing: MeterParameterMapping,
    expected: MeterParameterMappingCreate,
) -> None:
    if (
        existing.source_id != expected.source_id
        or existing.priority != expected.priority
        or existing.effective_from != expected.effective_from
        or existing.effective_to != expected.effective_to
        or existing.source_measurement != expected.source_measurement
        or existing.source_field != expected.source_field
        or existing.source_tag_filters != expected.source_tag_filters
        or existing.source_data_type != expected.source_data_type
        or existing.source_unit_code != expected.source_unit_code
        or Decimal(existing.conversion_factor) != Decimal(expected.conversion_factor)
        or Decimal(existing.conversion_offset) != Decimal(expected.conversion_offset)
        or existing.timestamp_convention != expected.timestamp_convention
        or existing.source_timestamp_tz != expected.source_timestamp_tz
        or existing.mapping_status != expected.mapping_status
        or existing.is_active != expected.is_active
    ):
        raise MasterDataConflictError(
            f"Existing MeterParameterMapping id={existing.id} "
            f"(meter_parameter_id={existing.meter_parameter_id}) conflicts with synthetic Water mapping spec."
        )


def register_synthetic_water_master_data(
    db: Session,
    *,
    dry_run: bool = True,
    expected_db_name: str | None = EXPECTED_DB_NAME,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    meters_path: Path = DEFAULT_METERS_PATH,
    verify_instant_utc: datetime | None = None,
) -> WaterRegistrationSummary:
    """Idempotently register synthetic Water plant, source, 6 meters, 12 parameters, and 12 mappings.

    When `dry_run=True`, performs strictly read-only verification and makes zero
    SQLAlchemy inserts, updates, flushes, or commits.
    When `dry_run=False`, performs all inserts within one atomic database
    transaction and rolls back completely if any conflict or resolver error occurs.
    """
    spec = load_synthetic_water_spec(
        manifest_path=manifest_path,
        meters_path=meters_path,
    )
    db_name, revision, p2011_meters_before, p2011_params_before = (
        _verify_database_and_catalogs(db, expected_db_name=expected_db_name)
    )

    # Guard against unexpected meters already attached to SIM-PLANT-WATER-01.
    unexpected_plant_meters = list(
        db.scalars(
            select(Meter.meter_id).where(
                Meter.plant_id == spec.plant.plant_id,
                Meter.meter_id.not_in(SYNTHETIC_EXPECTED_METER_IDS),
            )
        ).all()
    )
    if unexpected_plant_meters:
        raise MasterDataConflictError(
            f"Unexpected meters found under '{spec.plant.plant_id}': {sorted(unexpected_plant_meters)}."
        )

    plant_created = 0
    plant_existing = 0
    source_created = 0
    source_existing = 0
    meters_created = 0
    meters_existing = 0
    parameters_created = 0
    parameters_existing = 0
    mappings_created = 0
    mappings_existing = 0
    resolver_verified_count = 0

    try:
        # 1. Plant
        existing_plant = db.get(Plant, spec.plant.plant_id)
        if existing_plant is None:
            duplicate_code_plant = db.scalar(
                select(Plant.plant_id).where(Plant.plant_code == spec.plant.plant_code)
            )
            if duplicate_code_plant is not None:
                raise MasterDataConflictError(
                    f"Plant code '{spec.plant.plant_code}' already used by '{duplicate_code_plant}'."
                )
            plant_created = 1
            if not dry_run:
                db.add(Plant(**spec.plant.model_dump()))
                db.flush()
        else:
            _validate_existing_plant(existing_plant, spec.plant)
            plant_existing = 1

        # 2. Telemetry Source
        existing_source = db.get(TelemetrySource, spec.source.source_id)
        if existing_source is None:
            duplicate_name_source = db.scalar(
                select(TelemetrySource.source_id).where(
                    TelemetrySource.source_name == spec.source.source_name
                )
            )
            if duplicate_name_source is not None:
                raise MasterDataConflictError(
                    f"Telemetry source name '{spec.source.source_name}' already used by '{duplicate_name_source}'."
                )
            source_created = 1
            if not dry_run:
                db.add(TelemetrySource(**spec.source.model_dump()))
                db.flush()
        else:
            _validate_existing_source(existing_source, spec.source)
            source_existing = 1

        # 3. Meters + 4. MeterParameters + 5. MeterParameterMappings
        mp_expectations: list[tuple[int, SyntheticWaterParameterSpec]] = []

        for meter_spec in spec.meters:
            meter_payload = MeterCreate(
                meter_id=meter_spec.meter_id,
                meter_code=meter_spec.meter_code,
                meter_name=meter_spec.meter_name,
                utility_type=meter_spec.utility_type,
                scope_type=meter_spec.scope_type,  # type: ignore[arg-type]
                meter_role=meter_spec.meter_role,
                plant_id=spec.plant.plant_id,
                area_id=None,
                parent_meter_id=meter_spec.parent_meter_id,
                include_in_plant_total=meter_spec.include_in_plant_total,
                communication_protocol=None,
                communication_address=None,
                remarks=meter_spec.remarks,
                is_active=True,
            )
            _validate_plant_total_rules(
                include_in_plant_total=meter_payload.include_in_plant_total,
                scope_type=meter_payload.scope_type,
                meter_role=meter_payload.meter_role,
            )

            existing_meter = db.get(Meter, meter_payload.meter_id)
            if existing_meter is None:
                dup_code = db.scalar(
                    select(Meter.meter_id).where(
                        Meter.plant_id == meter_payload.plant_id,
                        Meter.meter_code == meter_payload.meter_code,
                    )
                )
                if dup_code is not None:
                    raise MasterDataConflictError(
                        f"Meter code '{meter_payload.meter_code}' already assigned to '{dup_code}'."
                    )
                if not dry_run and meter_payload.parent_meter_id is not None:
                    parent_row = db.get(Meter, meter_payload.parent_meter_id)
                    if parent_row is None or parent_row.plant_id != meter_payload.plant_id:
                        raise MasterDataValidationError(
                            f"Missing or cross-plant parent meter '{meter_payload.parent_meter_id}'."
                        )
                meters_created += 1
                if not dry_run:
                    db.add(Meter(**meter_payload.model_dump()))
                    db.flush()
            else:
                _validate_existing_meter(existing_meter, meter_payload)
                meters_existing += 1

            # Check no unexpected parameters already exist on this meter.
            expected_param_codes = {p.parameter_code for p in meter_spec.parameters}
            unexpected_mps = list(
                db.scalars(
                    select(MeterParameter.parameter_code).where(
                        MeterParameter.meter_id == meter_spec.meter_id,
                        MeterParameter.parameter_code.not_in(expected_param_codes),
                    )
                ).all()
            )
            if unexpected_mps:
                raise MasterDataConflictError(
                    f"Unexpected parameters on meter '{meter_spec.meter_id}': {sorted(unexpected_mps)}."
                )

            for param_spec in meter_spec.parameters:
                param_def = db.get(MeasurementParameter, param_spec.parameter_code)
                assert param_def is not None
                if param_spec.reading_mode not in _COMPATIBLE_READING_MODES.get(
                    param_def.value_semantics, frozenset()
                ):
                    raise MasterDataValidationError(
                        f"Incompatible reading_mode '{param_spec.reading_mode}' for '{param_spec.parameter_code}'."
                    )

                param_payload = MeterParameterCreate(
                    parameter_code=param_spec.parameter_code,
                    target_unit_code=param_spec.target_unit_code,
                    reading_mode=param_spec.reading_mode,  # type: ignore[arg-type]
                    register_max_value=None,
                    rollover_threshold_ratio=None,
                    reset_policy=param_spec.reset_policy,  # type: ignore[arg-type]
                    boundary_tolerance_seconds=None,
                    expected_interval_seconds=param_spec.expected_interval_seconds,
                    freshness_stale_seconds=None,
                    offline_timeout_seconds=None,
                    dedup_policy=param_spec.dedup_policy,  # type: ignore[arg-type]
                    is_active=True,
                )
                mapping_payload = MeterParameterMappingCreate(
                    source_id=spec.source.source_id,
                    priority=1,
                    effective_from=None,
                    effective_to=None,
                    source_measurement=spec.measurement,
                    source_field=param_spec.source_field,
                    source_tag_filters=dict(SYNTHETIC_TAG_FILTERS),
                    source_data_type="float",
                    source_unit_code=param_spec.target_unit_code,
                    conversion_factor=Decimal("1"),
                    conversion_offset=Decimal("0"),
                    timestamp_convention="point_in_time",
                    source_timestamp_tz="UTC",
                    source_value_mapping=None,
                    sentinel_error_values=None,
                    mapping_status="verified",
                    is_active=True,
                )

                existing_mp = (
                    db.scalar(
                        select(MeterParameter).where(
                            MeterParameter.meter_id == meter_spec.meter_id,
                            MeterParameter.parameter_code == param_spec.parameter_code,
                        )
                    )
                    if existing_meter is not None
                    else None
                )

                if existing_mp is None:
                    parameters_created += 1
                    mappings_created += 1
                    if not dry_run:
                        mp_row = MeterParameter(
                            meter_id=meter_spec.meter_id,
                            **param_payload.model_dump(),
                        )
                        db.add(mp_row)
                        db.flush()
                        mapping_row = MeterParameterMapping(
                            meter_parameter_id=mp_row.id,
                            **mapping_payload.model_dump(),
                        )
                        db.add(mapping_row)
                        db.flush()
                        mp_expectations.append((mp_row.id, param_spec))
                else:
                    _validate_existing_meter_parameter(existing_mp, param_payload)
                    parameters_existing += 1
                    mp_expectations.append((existing_mp.id, param_spec))

                    existing_mappings = list(
                        db.scalars(
                            select(MeterParameterMapping).where(
                                MeterParameterMapping.meter_parameter_id == existing_mp.id,
                                MeterParameterMapping.is_active.is_(True),
                            )
                        ).all()
                    )
                    if not existing_mappings:
                        mappings_created += 1
                        if not dry_run:
                            mapping_row = MeterParameterMapping(
                                meter_parameter_id=existing_mp.id,
                                **mapping_payload.model_dump(),
                            )
                            db.add(mapping_row)
                            db.flush()
                    elif len(existing_mappings) == 1:
                        _validate_existing_mapping(existing_mappings[0], mapping_payload)
                        mappings_existing += 1
                    else:
                        raise MasterDataConflictError(
                            f"Multiple active mappings ({len(existing_mappings)}) found for "
                            f"meter '{meter_spec.meter_id}' parameter '{param_spec.parameter_code}'."
                        )

        if not dry_run:
            # Verify persisted hierarchy on DB rows and resolver across all 12 parameters before commit.
            db_meters = list(
                db.scalars(
                    select(Meter)
                    .where(Meter.plant_id == spec.plant.plant_id)
                    .order_by(Meter.meter_id.asc())
                ).all()
            )
            post_hierarchy = validate_meter_hierarchy(
                db_meters,
                expected_plant_id=spec.plant.plant_id,
            )
            if not post_hierarchy.is_valid:
                raise MasterDataValidationError(
                    f"Persisted meter hierarchy invalid: {post_hierarchy.issues}"
                )

            check_ts = verify_instant_utc or datetime(
                2026, 12, 1, 0, 0, tzinfo=timezone.utc
            )
            for mp_id, param_spec in mp_expectations:
                resolved = resolve_mapping_for_timestamp(
                    db,
                    meter_parameter_id=mp_id,
                    timestamp=check_ts,
                    source_id=spec.source.source_id,
                )
                if (
                    resolved.parameter_code != param_spec.parameter_code
                    or resolved.target_unit_code != param_spec.target_unit_code
                    or resolved.source_field != param_spec.source_field
                    or resolved.mapping_status != "verified"
                ):
                    raise MasterDataValidationError(
                        f"Mapping resolver mismatch for meter_parameter_id={mp_id}."
                    )
                resolver_verified_count += 1

            db.commit()
    except Exception:
        if not dry_run:
            db.rollback()
        raise

    p2011_meters_after = int(
        db.scalar(
            select(func.count()).select_from(Meter).where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )
    p2011_params_after = int(
        db.scalar(
            select(func.count())
            .select_from(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )
    if (
        p2011_meters_after != p2011_meters_before
        or p2011_params_after != p2011_params_before
    ):
        raise MasterDataValidationError(
            "Plant 2011 baseline invariant changed unexpectedly!"
        )

    return WaterRegistrationSummary(
        mode="dry-run" if dry_run else "persist",
        dry_run=dry_run,
        database_name=db_name,
        alembic_revision=revision,
        plant_id=spec.plant.plant_id,
        source_id=spec.source.source_id,
        expected_meter_count=len(spec.meters),
        expected_parameter_count=sum(len(m.parameters) for m in spec.meters),
        expected_mapping_count=sum(len(m.parameters) for m in spec.meters),
        registered_meter_ids=tuple(
            sorted(m.meter_id for m in spec.meters)
        ),
        fresh_incomer_meter_ids=tuple(
            sorted(m.meter_id for m in spec.meters if m.include_in_plant_total)
        ),
        m06_parent_meter_id=next(
            m.parent_meter_id for m in spec.meters if m.meter_id == "SIM-WTR-M06"
        ),
        plant_created=plant_created,
        plant_existing=plant_existing,
        source_created=source_created,
        source_existing=source_existing,
        meters_created=meters_created,
        meters_existing=meters_existing,
        parameters_created=parameters_created,
        parameters_existing=parameters_existing,
        mappings_created=mappings_created,
        mappings_existing=mappings_existing,
        resolver_verified_count=resolver_verified_count,
        hierarchy_valid=True,
        plant_2011_meters_before=p2011_meters_before,
        plant_2011_meters_after=p2011_meters_after,
        plant_2011_parameters_before=p2011_params_before,
        plant_2011_parameters_after=p2011_params_after,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently register synthetic Water plant SIM-PLANT-WATER-01, source "
            "SRC-SYNTHETIC-WATER-SIM, 6 synthetic meters, 12 parameters, and 12 mappings."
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
            f"Required confirmation token when --mode persist is set: "
            f"{REGISTRATION_CONFIRMATION_TOKEN}"
        ),
    )
    parser.add_argument(
        "--expected-db",
        default=EXPECTED_DB_NAME,
        help=f"Expected PostgreSQL database name (default: {EXPECTED_DB_NAME}).",
    )
    parser.add_argument(
        "--manifest-path",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Path to synthetic water_manifest.json.",
    )
    parser.add_argument(
        "--meters-path",
        type=Path,
        default=DEFAULT_METERS_PATH,
        help="Path to synthetic water_meters.json.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    dry_run = args.mode == "dry-run"
    if not dry_run and args.confirm != REGISTRATION_CONFIRMATION_TOKEN:
        parser.error(
            f"--mode persist requires --confirm {REGISTRATION_CONFIRMATION_TOKEN}"
        )

    engine = get_engine()
    try:
        with Session(engine) as db:
            summary = register_synthetic_water_master_data(
                db,
                dry_run=dry_run,
                expected_db_name=args.expected_db,
                manifest_path=args.manifest_path,
                meters_path=args.meters_path,
            )
    finally:
        dispose_engine()

    print(json.dumps(asdict(summary), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
