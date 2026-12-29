"""Tests for controlled synthetic Water telemetry ingestion runner (Milestone W2B)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database.base import Base
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_persistence import (
    CumulativeRegisterInterval,
    NormalizedTelemetrySample,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySourceObservation,
)
from app.models.telemetry_source import TelemetrySource
from scripts.register_synthetic_water_master_data import (
    register_synthetic_water_master_data,
)
from scripts.run_synthetic_water_ingestion import (
    DEFAULT_ANOMALY_CSV_PATH,
    DEFAULT_JSON_PATH,
    DEFAULT_METERS_JSON_PATH,
    EXPECTED_PLANT_ID,
    EXPECTED_SOURCE_ID,
    WaterIngestionPreflightError,
    build_arg_parser,
    execute_synthetic_water_ingestion,
    main as cli_main,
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


def _seed_registered_water_sqlite(db: Session) -> None:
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

    register_synthetic_water_master_data(
        db,
        dry_run=False,
        expected_db_name=None,
    )


def _write_mini_clean_fixture(
    tmp_path: Path,
    *,
    rows: list[str] | None = None,
    tamper_manifest_sha: str | None = None,
) -> tuple[Path, Path, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    meters_doc = json.loads(DEFAULT_METERS_JSON_PATH.read_text(encoding="utf-8"))
    manifest_doc = json.loads(DEFAULT_JSON_PATH.read_text(encoding="utf-8"))

    header = "time_utc,measurement,meter_id,meter_name,field,value,other_tags_json"
    default_tags = (
        '"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", '
        '""plant_id"": ""SIM-PLANT-WATER-01"", ""utility_type"": ""water""}"'
    )
    if rows is None:
        rows = [
            f"2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,WaterFlowRate,3.103,{default_tags}",
            f"2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,TotalVolume,12450.000,{default_tags}",
            f"2026-11-24T18:45:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,WaterFlowRate,3.200,{default_tags}",
            f"2026-11-24T18:45:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,TotalVolume,12450.788,{default_tags}",
        ]

    csv_path = tmp_path / "water_telemetry.csv"
    csv_path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    actual_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    manifest_doc["clean_dataset"]["file"] = csv_path.name
    manifest_doc["clean_dataset"]["row_count"] = len(rows)
    manifest_doc["clean_dataset"]["sha256"] = tamper_manifest_sha or actual_sha

    json_path = tmp_path / "water_manifest.json"
    json_path.write_text(json.dumps(manifest_doc, indent=2), encoding="utf-8")
    meters_path = tmp_path / "water_meters.json"
    meters_path.write_text(json.dumps(meters_doc, indent=2), encoding="utf-8")
    return csv_path, json_path, meters_path


def test_checksum_mismatch_rejected(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)
            csv_path, json_path, meters_path = _write_mini_clean_fixture(
                tmp_path,
                tamper_manifest_sha="0" * 64,
            )

            with pytest.raises(WaterIngestionPreflightError, match="SHA-256 mismatch"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    meters_json_path=meters_path,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )
    finally:
        engine.dispose()


def test_missing_and_unexpected_meter_rejected(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)
            tags = (
                '"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", '
                '""plant_id"": ""SIM-PLANT-WATER-01"", ""utility_type"": ""water""}"'
            )
            csv_path, json_path, meters_path = _write_mini_clean_fixture(
                tmp_path,
                rows=[
                    f"2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M99,Unexpected_Meter,WaterFlowRate,1.0,{tags}"
                ],
            )

            with pytest.raises(WaterIngestionPreflightError, match="Quarantined row"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    meters_json_path=meters_path,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )

            # Now test missing registered meter in DB
            db.add(
                Meter(
                    meter_id="SIM-WTR-EXTRA",
                    meter_code="SIM_WTR_EXTRA",
                    meter_name="Extra_Unapproved_Meter",
                    utility_type="water",
                    scope_type="area",
                    meter_role="area_consumer",
                    plant_id=EXPECTED_PLANT_ID,
                    include_in_plant_total=False,
                    is_active=True,
                )
            )
            db.commit()

            clean_csv, clean_json, clean_meters = _write_mini_clean_fixture(tmp_path / "sub")
            with pytest.raises(WaterIngestionPreflightError, match="do not match expected"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=clean_csv,
                    json_path=clean_json,
                    meters_json_path=clean_meters,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )
    finally:
        engine.dispose()


def test_invalid_parameter_or_unit_rejected(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)
            mp = db.scalar(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "SIM-WTR-M01",
                    MeterParameter.parameter_code == "water_flow_rate",
                )
            )
            assert mp is not None
            mp.target_unit_code = "L/hr"
            db.commit()

            csv_path, json_path, meters_path = _write_mini_clean_fixture(tmp_path)
            with pytest.raises(WaterIngestionPreflightError, match="unit/active mismatch"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    meters_json_path=meters_path,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )
    finally:
        engine.dispose()


def test_duplicate_csv_rows_rejected(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)
            tags = (
                '"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", '
                '""plant_id"": ""SIM-PLANT-WATER-01"", ""utility_type"": ""water""}"'
            )
            dup_row = f"2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,WaterFlowRate,3.103,{tags}"
            csv_path, json_path, meters_path = _write_mini_clean_fixture(
                tmp_path,
                rows=[dup_row, dup_row],
            )

            with pytest.raises(WaterIngestionPreflightError, match="duplicate observation"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    meters_json_path=meters_path,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )
    finally:
        engine.dispose()


def test_anomaly_csv_explicitly_excluded(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)

            # 1. Direct anomaly CSV path rejected immediately
            with pytest.raises(WaterIngestionPreflightError, match="anomaly dataset"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=DEFAULT_ANOMALY_CSV_PATH,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )

            # 2. Disguised CSV containing synthetic_scenario tag also rejected
            anomaly_tags = (
                '"{""dataset"": ""synthetic_water_pilot_v1_anomalies"", ""is_synthetic"": ""true"", '
                '""plant_id"": ""SIM-PLANT-WATER-01"", ""synthetic_scenario"": ""comm_outage"", ""utility_type"": ""water""}"'
            )
            csv_path, json_path, meters_path = _write_mini_clean_fixture(
                tmp_path,
                rows=[
                    f"2026-12-03T03:45:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M03,Sim_Process_Water_Consumer,WaterFlowRate,16.139,{anomaly_tags}"
                ],
            )
            with pytest.raises(WaterIngestionPreflightError, match="Quarantined row"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    meters_json_path=meters_path,
                    require_postgres=False,
                    expected_alembic_revision=None,
                    enforce_expected_dataset_counts=False,
                )
    finally:
        engine.dispose()


def test_dry_run_writes_zero_rows_and_persist_is_idempotent(tmp_path: Path) -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_registered_water_sqlite(db)
            csv_path, json_path, meters_path = _write_mini_clean_fixture(tmp_path)

            # 1. Dry-run writes zero telemetry rows
            dry_summary = execute_synthetic_water_ingestion(
                db,
                mode="dry-run",
                csv_path=csv_path,
                json_path=json_path,
                meters_json_path=meters_path,
                batch_size=2,
                require_postgres=False,
                expected_alembic_revision=None,
                enforce_expected_dataset_counts=False,
            )
            assert dry_summary.persisted_to_database is False
            assert dry_summary.batches_executed == 2
            assert dry_summary.records_mapped == 4
            assert dry_summary.normalized_count == 4
            assert dry_summary.usable_count == 4
            assert dry_summary.new_eligible_sample_count == 4
            assert dry_summary.already_persisted_sample_count == 0
            assert dry_summary.anomaly_rows_detected == 0
            assert dry_summary.per_unit_counts == {"KL": 2, "KL/hr": 2}
            assert dry_summary.window_local_ist == [
                "2026-11-25T00:00:00+05:30",
                "2026-12-25T00:00:00+05:30",
            ]
            assert dry_summary.cumulative_preview_status_counts == {
                "computed": 1,
                "no_baseline": 1,
            }

            assert db.scalar(select(func.count()).select_from(TelemetryIngestionJob)) == 0
            assert db.scalar(select(func.count()).select_from(TelemetrySourceObservation)) == 0
            assert db.scalar(select(func.count()).select_from(NormalizedTelemetrySample)) == 0
            assert db.scalar(select(func.count()).select_from(CumulativeRegisterInterval)) == 0
            assert db.scalar(select(func.count()).select_from(QuarantinedTelemetryRecord)) == 0

            # 2. Persist writes expected 4 observations and 4 normalized samples (no intervals yet)
            first_persist = execute_synthetic_water_ingestion(
                db,
                mode="persist",
                confirm="INGEST-SYNTHETIC-WATER-PILOT",
                csv_path=csv_path,
                json_path=json_path,
                meters_json_path=meters_path,
                batch_size=2,
                require_postgres=False,
                expected_alembic_revision=None,
                enforce_expected_dataset_counts=False,
            )
            assert first_persist.persisted_to_database is True
            assert first_persist.persistence_job is not None
            assert first_persist.persistence_job["counts"]["observations_inserted"] == 4
            assert first_persist.persistence_job["counts"]["canonical_inserted"] == 4
            assert first_persist.persistence_job["counts"]["quarantined_inserted"] == 0
            assert db.scalar(select(func.count()).select_from(NormalizedTelemetrySample)) == 4
            assert db.scalar(select(func.count()).select_from(CumulativeRegisterInterval)) == 0

            # 3. Repeat persist is strictly idempotent (zero new samples/observations)
            repeat_persist = execute_synthetic_water_ingestion(
                db,
                mode="persist",
                confirm="INGEST-SYNTHETIC-WATER-PILOT",
                csv_path=csv_path,
                json_path=json_path,
                meters_json_path=meters_path,
                batch_size=2,
                require_postgres=False,
                expected_alembic_revision=None,
                enforce_expected_dataset_counts=False,
            )
            assert repeat_persist.persisted_to_database is True
            assert repeat_persist.persistence_job is not None
            assert repeat_persist.persistence_job["counts"]["observations_inserted"] == 0
            assert repeat_persist.persistence_job["counts"]["observations_deduplicated"] == 4
            assert repeat_persist.persistence_job["counts"]["canonical_inserted"] == 0
            assert repeat_persist.persistence_job["counts"]["canonical_updated"] == 0
            assert db.scalar(select(func.count()).select_from(TelemetrySourceObservation)) == 4
            assert db.scalar(select(func.count()).select_from(NormalizedTelemetrySample)) == 4
            assert first_persist.plant_2011_samples_after == 0
            assert repeat_persist.plant_2011_samples_after == 0
    finally:
        engine.dispose()


def test_cli_guards_dry_run_default_confirmation_and_batch_limit() -> None:
    parser = build_arg_parser()
    args = parser.parse_args([])
    assert args.mode == "dry-run"
    assert args.batch_size == 2000

    with pytest.raises(SystemExit) as exc_info:
        cli_main(["--mode", "persist"])
    assert exc_info.value.code == 2

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            with pytest.raises(WaterIngestionPreflightError, match="batch_size must be between 1 and 2000"):
                execute_synthetic_water_ingestion(
                    db,
                    mode="dry-run",
                    batch_size=2001,
                    require_postgres=False,
                )
    finally:
        engine.dispose()
