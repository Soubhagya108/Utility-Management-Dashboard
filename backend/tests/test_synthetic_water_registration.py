"""Tests for idempotent synthetic Water master-data registration (Milestone W2A)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database.base import Base
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import MeterParameterCreate, MeterParameterMappingCreate
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataValidationError,
)
from app.services.meters import create_meter_parameter, create_meter_parameter_mapping
from app.services.telemetry_csv_replay import build_csv_series_lookup_from_db
from scripts.register_synthetic_water_master_data import (
    DEFAULT_MANIFEST_PATH,
    DEFAULT_METERS_PATH,
    SYNTHETIC_EXPECTED_METER_IDS,
    SYNTHETIC_FRESH_INCOMER_IDS,
    SYNTHETIC_PLANT_ID,
    SYNTHETIC_SOURCE_ID,
    build_arg_parser,
    load_synthetic_water_spec,
    main as cli_main,
    register_synthetic_water_master_data,
)
from scripts.seed_reference_catalogs import seed_reference_catalogs


def _sqlite_fk_engine() -> Engine:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine


def _seed_plant2011_baseline(db: Session) -> None:
    seed_reference_catalogs(db)
    db.add(
        Plant(
            plant_id="2011",
            plant_name="Plant 2011",
            timezone="Asia/Kolkata",
            is_active=True,
        )
    )
    db.add(
        TelemetrySource(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_name="Plant 2011 Historical InfluxDB Simulator",
            source_type="manual",
            default_timezone="UTC",
            is_active=True,
        )
    )
    db.add(
        Meter(
            meter_id="2",
            plant_id="2011",
            meter_name="Plant_SSC_1",
            utility_type="electricity",
            scope_type="area",
            include_in_plant_total=False,
            parent_meter_id=None,
            is_active=True,
        )
    )
    db.commit()

    mp = create_meter_parameter(
        db,
        meter_id="2",
        payload=MeterParameterCreate(
            parameter_code="active_power",
            target_unit_code="kW",
            reading_mode="instantaneous",
            reset_policy="flag_unavailable",
            dedup_policy="latest_wins",
        ),
    )
    create_meter_parameter_mapping(
        db,
        meter_id="2",
        meter_parameter_id=mp.id,
        payload=MeterParameterMappingCreate(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_measurement="ENERGY_DATA/2011",
            source_field="ActivePowerAVG",
            source_tag_filters={"companyId": "JBMGroup", "plantId": "2011"},
            source_data_type="float",
            source_unit_code="kW",
            mapping_status="verified",
        ),
    )


def test_load_synthetic_water_spec_validates_repo_metadata() -> None:
    spec = load_synthetic_water_spec(
        manifest_path=DEFAULT_MANIFEST_PATH,
        meters_path=DEFAULT_METERS_PATH,
    )
    assert spec.plant.plant_id == SYNTHETIC_PLANT_ID
    assert spec.source.source_id == SYNTHETIC_SOURCE_ID
    assert len(spec.meters) == 6
    assert tuple(sorted(m.meter_id for m in spec.meters)) == SYNTHETIC_EXPECTED_METER_IDS

    fresh_ids = tuple(sorted(m.meter_id for m in spec.meters if m.include_in_plant_total))
    assert fresh_ids == SYNTHETIC_FRESH_INCOMER_IDS

    by_id = {m.meter_id: m for m in spec.meters}
    assert by_id["SIM-WTR-M06"].parent_meter_id == "SIM-WTR-M04"
    assert by_id["SIM-WTR-M06"].meter_role == "sub_feeder"
    assert all(len(m.parameters) == 2 for m in spec.meters)
    assert by_id["SIM-WTR-M01"].parameters[0].parameter_code == "total_volume"
    assert by_id["SIM-WTR-M01"].parameters[0].expected_interval_seconds == 900
    assert by_id["SIM-WTR-M01"].parameters[0].target_unit_code == "KL"
    assert by_id["SIM-WTR-M01"].parameters[1].parameter_code == "water_flow_rate"
    assert by_id["SIM-WTR-M01"].parameters[1].target_unit_code == "KL/hr"


def test_load_synthetic_water_spec_rejects_tampered_metadata(tmp_path: Path) -> None:
    manifest = json.loads(DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    meters = json.loads(DEFAULT_METERS_PATH.read_text(encoding="utf-8"))

    # Case 1: non-synthetic flag rejected
    bad_manifest = dict(manifest, is_synthetic=False)
    m_path = tmp_path / "manifest.json"
    w_path = tmp_path / "meters.json"
    m_path.write_text(json.dumps(bad_manifest), encoding="utf-8")
    w_path.write_text(json.dumps(meters), encoding="utf-8")
    with pytest.raises(MasterDataValidationError, match="is_synthetic=true"):
        load_synthetic_water_spec(manifest_path=m_path, meters_path=w_path)

    # Case 2: consumer mistakenly included in plant total rejected
    m_path.write_text(json.dumps(manifest), encoding="utf-8")
    bad_meters = json.loads(json.dumps(meters))
    bad_meters["meters"][2]["include_in_plant_total"] = True  # SIM-WTR-M03
    w_path.write_text(json.dumps(bad_meters), encoding="utf-8")
    with pytest.raises(MasterDataValidationError, match="include_in_plant_total"):
        load_synthetic_water_spec(manifest_path=m_path, meters_path=w_path)

    # Case 3: missing M06 -> M04 parent link rejected
    bad_parent_meters = json.loads(json.dumps(meters))
    bad_parent_meters["meters"][5]["parent_meter_id"] = None
    w_path.write_text(json.dumps(bad_parent_meters), encoding="utf-8")
    with pytest.raises(MasterDataValidationError, match="parent_meter_id"):
        load_synthetic_water_spec(manifest_path=m_path, meters_path=w_path)


def test_dry_run_persist_idempotency_and_plant_2011_isolation() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_baseline(db)

            # 1. Dry-run makes zero DB writes
            dry_summary = register_synthetic_water_master_data(
                db,
                dry_run=True,
                expected_db_name=None,
            )
            assert dry_summary.dry_run is True
            assert dry_summary.plant_created == 1
            assert dry_summary.source_created == 1
            assert dry_summary.meters_created == 6
            assert dry_summary.parameters_created == 12
            assert dry_summary.mappings_created == 12
            assert db.get(Plant, SYNTHETIC_PLANT_ID) is None
            assert db.get(TelemetrySource, SYNTHETIC_SOURCE_ID) is None
            assert db.scalars(
                select(Meter).where(Meter.plant_id == SYNTHETIC_PLANT_ID)
            ).all() == []

            # 2. First persist registers all records atomically
            first_persist = register_synthetic_water_master_data(
                db,
                dry_run=False,
                expected_db_name=None,
            )
            assert first_persist.dry_run is False
            assert first_persist.plant_created == 1
            assert first_persist.source_created == 1
            assert first_persist.meters_created == 6
            assert first_persist.parameters_created == 12
            assert first_persist.mappings_created == 12
            assert first_persist.resolver_verified_count == 12
            assert first_persist.hierarchy_valid is True
            assert first_persist.plant_2011_meters_before == 1
            assert first_persist.plant_2011_meters_after == 1

            water_meters = list(
                db.scalars(
                    select(Meter)
                    .where(Meter.plant_id == SYNTHETIC_PLANT_ID)
                    .order_by(Meter.meter_id.asc())
                ).all()
            )
            assert len(water_meters) == 6
            by_id = {m.meter_id: m for m in water_meters}
            assert by_id["SIM-WTR-M06"].parent_meter_id == "SIM-WTR-M04"
            assert [m.meter_id for m in water_meters if m.include_in_plant_total] == [
                "SIM-WTR-M01",
                "SIM-WTR-M02",
            ]

            water_mps = list(
                db.scalars(
                    select(MeterParameter)
                    .join(Meter, Meter.meter_id == MeterParameter.meter_id)
                    .where(Meter.plant_id == SYNTHETIC_PLANT_ID)
                ).all()
            )
            assert len(water_mps) == 12

            # Verify CSV lookup builder recognizes all 12 mappings cleanly
            lookup = build_csv_series_lookup_from_db(
                db,
                source_id=SYNTHETIC_SOURCE_ID,
                plant_id=SYNTHETIC_PLANT_ID,
            )
            assert len(lookup.registered_meters) == 6

            # 3. Repeat persist is completely idempotent
            repeat_persist = register_synthetic_water_master_data(
                db,
                dry_run=False,
                expected_db_name=None,
            )
            assert repeat_persist.plant_created == 0
            assert repeat_persist.plant_existing == 1
            assert repeat_persist.source_created == 0
            assert repeat_persist.source_existing == 1
            assert repeat_persist.meters_created == 0
            assert repeat_persist.meters_existing == 6
            assert repeat_persist.parameters_created == 0
            assert repeat_persist.parameters_existing == 12
            assert repeat_persist.mappings_created == 0
            assert repeat_persist.mappings_existing == 12
            assert repeat_persist.resolver_verified_count == 12

            # 4. Plant 2011 remains completely untouched
            p2011_meter = db.get(Meter, "2")
            assert p2011_meter is not None
            assert p2011_meter.meter_name == "Plant_SSC_1"
            p2011_mappings = list(
                db.scalars(
                    select(MeterParameterMapping)
                    .join(MeterParameter, MeterParameter.id == MeterParameterMapping.meter_parameter_id)
                    .where(MeterParameter.meter_id == "2")
                ).all()
            )
            assert len(p2011_mappings) == 1
    finally:
        engine.dispose()


def test_conflict_handling_and_atomic_rollback() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_baseline(db)

            # Seed conflicting pre-existing SIM-WTR-M04 with mismatched name before registration
            db.add(
                Plant(
                    plant_id=SYNTHETIC_PLANT_ID,
                    plant_code="SIM-WTR-01",
                    plant_name="Synthetic Water Pilot Plant (Simulated)",
                    timezone="Asia/Kolkata",
                    location="Simulated Water Dataset (Non-Production)",
                    is_active=True,
                )
            )
            db.add(
                Meter(
                    meter_id="SIM-WTR-M04",
                    meter_code="SIM_WTR_M04",
                    meter_name="Conflicting_Cooling_Meter_Name",
                    utility_type="water",
                    scope_type="area",
                    meter_role="area_consumer",
                    plant_id=SYNTHETIC_PLANT_ID,
                    parent_meter_id=None,
                    include_in_plant_total=False,
                    is_active=True,
                )
            )
            db.commit()

            with pytest.raises(MasterDataConflictError, match="SIM-WTR-M04"):
                register_synthetic_water_master_data(
                    db,
                    dry_run=False,
                    expected_db_name=None,
                )

            # Transaction rollback guarantees M01/M02/M03 and source were NOT committed
            assert db.get(TelemetrySource, SYNTHETIC_SOURCE_ID) is None
            assert db.get(Meter, "SIM-WTR-M01") is None
            assert db.get(Meter, "SIM-WTR-M02") is None
            assert db.get(Meter, "SIM-WTR-M03") is None
    finally:
        engine.dispose()


def test_existing_mapping_drift_conflict_detected() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_baseline(db)
            register_synthetic_water_master_data(
                db,
                dry_run=False,
                expected_db_name=None,
            )

            mp = db.scalar(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "SIM-WTR-M01",
                    MeterParameter.parameter_code == "total_volume",
                )
            )
            assert mp is not None
            mapping = db.scalar(
                select(MeterParameterMapping).where(
                    MeterParameterMapping.meter_parameter_id == mp.id
                )
            )
            assert mapping is not None
            mapping.source_field = "TamperedField"
            db.commit()

            with pytest.raises(MasterDataConflictError, match="conflicts"):
                register_synthetic_water_master_data(
                    db,
                    dry_run=True,
                    expected_db_name=None,
                )
    finally:
        engine.dispose()


def test_cli_defaults_to_dry_run_and_requires_confirmation_token_for_persist() -> None:
    parser = build_arg_parser()
    args = parser.parse_args([])
    assert args.mode == "dry-run"
    assert args.confirm is None

    with pytest.raises(SystemExit) as exc_info:
        cli_main(["--mode", "persist"])
    assert exc_info.value.code == 2
