"""Idempotent master-data registration for Plant 2011 cumulative energy (`energy_consumption`).

Reuses ``app.services.meters.create_meter_parameter`` and
``app.services.meters.create_meter_parameter_mapping`` without inventing a
parallel registration mechanism, scaling factor, or meter hierarchy.

Defaults to ``--mode dry-run``. Persisting master-data rows requires explicit
``--mode apply --confirm REGISTER-PLANT-2011-ENERGY``.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.session import dispose_engine, get_engine
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import MeterParameterCreate, MeterParameterMappingCreate
from app.services.master_data_common import MasterDataValidationError
from app.services.meters import create_meter_parameter, create_meter_parameter_mapping
from app.services.telemetry_mapping_resolver import resolve_mapping_for_timestamp
from scripts.run_plant_2011_historical_ingestion import (
    EXPECTED_ALEMBIC_REVISION,
    EXPECTED_DB_NAME,
    EXPECTED_MEASUREMENT,
    EXPECTED_PLANT_ID,
    EXPECTED_SOURCE_ID,
    VOLTAGE_CLEAN_METER_NAMES,
)


ENERGY_PARAMETER_CODE = "energy_consumption"
ENERGY_UNIT_CODE = "kWh"
ENERGY_READING_MODE = "cumulative_register"
ENERGY_RESET_POLICY = "flag_unavailable"
ENERGY_DEDUP_POLICY = "latest_wins"
ENERGY_SOURCE_FIELD = "EnergyConsumption"
ENERGY_SOURCE_TAG_FILTERS: dict[str, str] = {
    "companyId": "JBMGroup",
    "plantId": EXPECTED_PLANT_ID,
}
REGISTRATION_CONFIRMATION_TOKEN = "REGISTER-PLANT-2011-ENERGY"

APPROVED_ENERGY_METER_NAMES: dict[str, str] = dict(VOLTAGE_CLEAN_METER_NAMES)
APPROVED_ENERGY_METER_IDS_SORTED: tuple[str, ...] = tuple(
    sorted(APPROVED_ENERGY_METER_NAMES, key=lambda mid: int(mid))
)


@dataclass(frozen=True, slots=True)
class EnergyRegistrationSummary:
    """Structured execution report for Plant 2011 cumulative energy registration."""

    mode: str
    database_name: str
    alembic_revision: str | None
    plant_id: str
    source_id: str
    parameter_code: str
    target_unit_code: str
    reading_mode: str
    reset_policy: str
    dedup_policy: str
    approved_meter_count: int
    approved_meter_ids: tuple[str, ...]
    excluded_meter_ids: tuple[str, ...]
    parameters_created: int
    parameters_existing: int
    mappings_created: int
    mappings_existing: int
    resolver_verified_count: int
    dry_run: bool


def _verify_prereqs(
    db: Session,
    *,
    expected_db_name: str | None,
) -> tuple[str, str | None]:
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
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if revision != EXPECTED_ALEMBIC_REVISION:
            raise MasterDataValidationError(
                f"Unexpected Alembic revision '{revision}'; expected '{EXPECTED_ALEMBIC_REVISION}'."
            )

    plant = db.get(Plant, EXPECTED_PLANT_ID)
    if plant is None or not plant.is_active:
        raise MasterDataValidationError(
            f"Plant '{EXPECTED_PLANT_ID}' must exist and be active before registration."
        )

    source = db.get(TelemetrySource, EXPECTED_SOURCE_ID)
    if source is None or not source.is_active:
        raise MasterDataValidationError(
            f"Telemetry source '{EXPECTED_SOURCE_ID}' must exist and be active."
        )

    unit = db.get(EngineeringUnit, ENERGY_UNIT_CODE)
    if unit is None or not unit.is_active or unit.quantity_type != "energy":
        raise MasterDataValidationError(
            f"Engineering unit '{ENERGY_UNIT_CODE}' (quantity_type='energy') must be active."
        )

    param = db.get(MeasurementParameter, ENERGY_PARAMETER_CODE)
    if (
        param is None
        or not param.is_active
        or param.default_unit_code != ENERGY_UNIT_CODE
        or param.value_semantics != ENERGY_READING_MODE
    ):
        raise MasterDataValidationError(
            f"Measurement parameter '{ENERGY_PARAMETER_CODE}' must be active with "
            f"default_unit_code='{ENERGY_UNIT_CODE}' and value_semantics='{ENERGY_READING_MODE}'."
        )

    plant_meters = {
        m.meter_id: m
        for m in db.scalars(
            select(Meter).where(Meter.plant_id == EXPECTED_PLANT_ID)
        ).all()
    }
    for meter_id in APPROVED_ENERGY_METER_IDS_SORTED:
        meter = plant_meters.get(meter_id)
        expected_name = APPROVED_ENERGY_METER_NAMES[meter_id]
        if meter is None or not meter.is_active:
            raise MasterDataValidationError(
                f"Approved energy meter '{meter_id}' ({expected_name}) is missing or inactive."
            )
        if meter.meter_name != expected_name:
            raise MasterDataValidationError(
                f"Meter '{meter_id}' name mismatch: expected '{expected_name}', got '{meter.meter_name}'."
            )

    unexpected_energy_meters = [
        row.meter_id
        for row in db.scalars(
            select(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
                Meter.meter_id.not_in(APPROVED_ENERGY_METER_IDS_SORTED),
            )
        ).all()
    ]
    if unexpected_energy_meters:
        raise MasterDataValidationError(
            "Unexpected existing energy_consumption registrations found on non-approved "
            f"meters: {sorted(unexpected_energy_meters)}."
        )

    return db_name, (str(revision) if revision is not None else None)


def _validate_existing_parameter_contract(mp: MeterParameter) -> None:
    if (
        mp.target_unit_code != ENERGY_UNIT_CODE
        or mp.reading_mode != ENERGY_READING_MODE
        or mp.register_max_value is not None
        or mp.rollover_threshold_ratio is not None
        or mp.reset_policy != ENERGY_RESET_POLICY
        or mp.dedup_policy != ENERGY_DEDUP_POLICY
        or not mp.is_active
    ):
        raise MasterDataValidationError(
            f"Existing MeterParameter id={mp.id} on meter '{mp.meter_id}' does not match "
            "approved cumulative energy configuration."
        )


def _validate_existing_mapping_contract(mpm: MeterParameterMapping) -> None:
    if (
        mpm.source_id != EXPECTED_SOURCE_ID
        or mpm.source_measurement != EXPECTED_MEASUREMENT
        or mpm.source_field != ENERGY_SOURCE_FIELD
        or mpm.source_tag_filters != ENERGY_SOURCE_TAG_FILTERS
        or mpm.source_data_type != "float"
        or mpm.source_unit_code != ENERGY_UNIT_CODE
        or mpm.conversion_factor != Decimal("1")
        or mpm.conversion_offset != Decimal("0")
        or mpm.priority != 1
        or mpm.timestamp_convention != "point_in_time"
        or mpm.source_timestamp_tz != "UTC"
        or mpm.mapping_status != "verified"
        or not mpm.is_active
    ):
        raise MasterDataValidationError(
            f"Existing MeterParameterMapping id={mpm.id} for meter_parameter_id="
            f"{mpm.meter_parameter_id} does not match approved EnergyConsumption contract."
        )


def register_plant_2011_energy_parameters(
    db: Session,
    *,
    dry_run: bool = True,
    expected_db_name: str | None = EXPECTED_DB_NAME,
    verify_instant_utc: datetime | None = None,
) -> EnergyRegistrationSummary:
    """Idempotently register ``energy_consumption`` across the 30 clean Plant 2011 meters."""
    db_name, revision = _verify_prereqs(db, expected_db_name=expected_db_name)

    param_payload = MeterParameterCreate(
        parameter_code=ENERGY_PARAMETER_CODE,
        target_unit_code=ENERGY_UNIT_CODE,
        reading_mode=ENERGY_READING_MODE,
        register_max_value=None,
        rollover_threshold_ratio=None,
        reset_policy=ENERGY_RESET_POLICY,
        boundary_tolerance_seconds=None,
        expected_interval_seconds=None,
        freshness_stale_seconds=None,
        offline_timeout_seconds=None,
        dedup_policy=ENERGY_DEDUP_POLICY,
        is_active=True,
    )
    mapping_payload = MeterParameterMappingCreate(
        source_id=EXPECTED_SOURCE_ID,
        priority=1,
        effective_from=None,
        effective_to=None,
        source_measurement=EXPECTED_MEASUREMENT,
        source_field=ENERGY_SOURCE_FIELD,
        source_tag_filters=dict(ENERGY_SOURCE_TAG_FILTERS),
        source_data_type="float",
        source_unit_code=ENERGY_UNIT_CODE,
        conversion_factor=Decimal("1"),
        conversion_offset=Decimal("0"),
        timestamp_convention="point_in_time",
        source_timestamp_tz="UTC",
        source_value_mapping=None,
        sentinel_error_values=None,
        mapping_status="verified",
        is_active=True,
    )

    parameters_created = 0
    parameters_existing = 0
    mappings_created = 0
    mappings_existing = 0
    mp_ids: list[int] = []

    for meter_id in APPROVED_ENERGY_METER_IDS_SORTED:
        existing_mp = db.scalar(
            select(MeterParameter).where(
                MeterParameter.meter_id == meter_id,
                MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
            )
        )
        if existing_mp is None:
            if dry_run:
                parameters_created += 1
                mappings_created += 1
                continue
            created_mp = create_meter_parameter(
                db,
                meter_id=meter_id,
                payload=param_payload,
            )
            parameters_created += 1
            mp_id = created_mp.id
        else:
            _validate_existing_parameter_contract(existing_mp)
            parameters_existing += 1
            mp_id = existing_mp.id

        mp_ids.append(mp_id)
        existing_mappings = list(
            db.scalars(
                select(MeterParameterMapping).where(
                    MeterParameterMapping.meter_parameter_id == mp_id,
                    MeterParameterMapping.is_active.is_(True),
                )
            ).all()
        )
        if not existing_mappings:
            if dry_run:
                mappings_created += 1
                continue
            create_meter_parameter_mapping(
                db,
                meter_id=meter_id,
                meter_parameter_id=mp_id,
                payload=mapping_payload,
            )
            mappings_created += 1
        elif len(existing_mappings) == 1:
            _validate_existing_mapping_contract(existing_mappings[0])
            mappings_existing += 1
        else:
            raise MasterDataValidationError(
                f"Unexpected multiple active mappings ({len(existing_mappings)}) for "
                f"meter '{meter_id}' meter_parameter_id={mp_id}."
            )

    resolver_verified_count = 0
    if not dry_run:
        check_ts = verify_instant_utc or datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        for mp_id in mp_ids:
            resolved = resolve_mapping_for_timestamp(
                db,
                meter_parameter_id=mp_id,
                timestamp=check_ts,
                source_id=EXPECTED_SOURCE_ID,
            )
            if (
                resolved.parameter_code != ENERGY_PARAMETER_CODE
                or resolved.target_unit_code != ENERGY_UNIT_CODE
                or resolved.source_field != ENERGY_SOURCE_FIELD
                or resolved.mapping_status != "verified"
            ):
                raise MasterDataValidationError(
                    f"Mapping resolver mismatch for meter_parameter_id={mp_id}: "
                    f"param={resolved.parameter_code}, field={resolved.source_field}, status={resolved.mapping_status}"
                )
            resolver_verified_count += 1

    return EnergyRegistrationSummary(
        mode="dry-run" if dry_run else "apply",
        database_name=db_name,
        alembic_revision=revision,
        plant_id=EXPECTED_PLANT_ID,
        source_id=EXPECTED_SOURCE_ID,
        parameter_code=ENERGY_PARAMETER_CODE,
        target_unit_code=ENERGY_UNIT_CODE,
        reading_mode=ENERGY_READING_MODE,
        reset_policy=ENERGY_RESET_POLICY,
        dedup_policy=ENERGY_DEDUP_POLICY,
        approved_meter_count=len(APPROVED_ENERGY_METER_IDS_SORTED),
        approved_meter_ids=APPROVED_ENERGY_METER_IDS_SORTED,
        excluded_meter_ids=("1", "22"),
        parameters_created=parameters_created,
        parameters_existing=parameters_existing,
        mappings_created=mappings_created,
        mappings_existing=mappings_existing,
        resolver_verified_count=resolver_verified_count,
        dry_run=dry_run,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently register energy_consumption and EnergyConsumption mappings "
            "for the 30 clean Plant 2011 meters (excluding Meter 22 Shade_Light and Meter 1)."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("dry-run", "apply"),
        default="dry-run",
        help="Execution mode (default: dry-run).",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        help=(
            f"Required confirmation token when --mode apply is set: "
            f"{REGISTRATION_CONFIRMATION_TOKEN}"
        ),
    )
    parser.add_argument(
        "--expected-db",
        default=EXPECTED_DB_NAME,
        help=f"Expected PostgreSQL database name (default: {EXPECTED_DB_NAME}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    dry_run = args.mode == "dry-run"
    if not dry_run and args.confirm != REGISTRATION_CONFIRMATION_TOKEN:
        parser.error(
            f"--mode apply requires --confirm {REGISTRATION_CONFIRMATION_TOKEN}"
        )

    engine = get_engine()
    try:
        with Session(engine) as db:
            summary = register_plant_2011_energy_parameters(
                db,
                dry_run=dry_run,
                expected_db_name=args.expected_db,
            )
    finally:
        dispose_engine()

    print(json.dumps(asdict(summary), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
