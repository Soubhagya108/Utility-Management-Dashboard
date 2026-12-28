"""Focused tests for the Plant 2011 controlled historical ingestion runner (Milestone 4F)."""

from contextlib import contextmanager
import csv
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.models import (
    CumulativeRegisterInterval,
    EngineeringUnit,
    MeasurementParameter,
    Meter,
    MeterParameter,
    MeterParameterMapping,
    NormalizedTelemetrySample as NormalizedSampleModel,
    Plant,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.cumulative_register import compute_meter_parameter_cumulative_consumption
from scripts.run_plant_2011_historical_ingestion import (
    APPROVED_FIELD_TO_PARAMETER,
    APPROVED_METER_NAMES,
    CONFIRMATION_TOKEN,
    EXPECTED_ALEMBIC_REVISION,
    EXPECTED_MEASUREMENT,
    EXPECTED_PLANT_ID,
    EXPECTED_PLANT_NAME,
    EXPECTED_SOURCE_BUCKET,
    EXPECTED_SOURCE_ID,
    EXPECTED_SOURCE_NAME,
    PILOT_END_UTC,
    PILOT_START_UTC,
    VOLTAGE_CLEAN_METER_NAMES,
    WAVE1_METER_NAMES,
    RunnerPreflightError,
    build_arg_parser,
    compute_file_sha256,
    execute_pilot_ingestion,
    main,
    verify_database_preflight,
    verify_source_integrity,
)


_UNIT_DEFS = (
    ("kW", "kW", "power"),
    ("kVAr", "kVAr", "reactive_power"),
    ("kVA", "kVA", "apparent_power"),
    ("ratio", "ratio", "power_factor"),
    ("Hz", "Hz", "frequency"),
    ("kWh", "kWh", "energy"),
    ("A", "A", "current"),
    ("V", "V", "voltage"),
    ("unitless", "unitless", "dimensionless"),
)

_PARAM_DEFS = (
    ("active_power", "Active Power", "kW", "instantaneous", None, None),
    ("reactive_power", "Reactive Power", "kVAr", "instantaneous", None, None),
    ("apparent_power", "Apparent Power", "kVA", "instantaneous", None, None),
    ("power_factor", "Power Factor", "ratio", "instantaneous", Decimal("-1"), Decimal("1")),
    ("frequency", "Frequency", "Hz", "instantaneous", Decimal("0"), None),
    ("energy_consumption", "Energy", "kWh", "cumulative_register", None, None),
    ("current", "Current", "A", "instantaneous", Decimal("0"), None),
    ("voltage", "Voltage", "V", "instantaneous", Decimal("0"), None),
    ("voltage_p2n", "Phase-to-Neutral Voltage", "V", "instantaneous", Decimal("0"), None),
    ("voltage_p2p", "Phase-to-Phase Voltage", "V", "instantaneous", Decimal("0"), None),
    ("mdi", "MDI", "unitless", "instantaneous", None, None),
)


def _sqlite_fk_engine() -> Engine:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def _seed_pilot_master_data(
    db: Session,
    *,
    include_extra_non_pilot_mappings: bool = False,
) -> list[int]:
    for unit_code, symbol, q_type in _UNIT_DEFS:
        if db.get(EngineeringUnit, unit_code) is None:
            db.add(
                EngineeringUnit(
                    unit_code=unit_code,
                    display_symbol=symbol,
                    quantity_type=q_type,
                )
            )
    db.flush()

    for p_code, p_name, unit_code, sem, min_v, max_v in _PARAM_DEFS:
        if db.get(MeasurementParameter, p_code) is None:
            db.add(
                MeasurementParameter(
                    parameter_code=p_code,
                    display_name=p_name,
                    utility_type="electricity",
                    default_unit_code=unit_code,
                    value_semantics=sem,
                    min_valid_value=min_v,
                    max_valid_value=max_v,
                )
            )
    db.flush()

    if db.get(Plant, EXPECTED_PLANT_ID) is None:
        db.add(
            Plant(
                plant_id=EXPECTED_PLANT_ID,
                plant_code="2011",
                plant_name=EXPECTED_PLANT_NAME,
                timezone="Asia/Kolkata",
            )
        )
    if db.get(TelemetrySource, EXPECTED_SOURCE_ID) is None:
        db.add(
            TelemetrySource(
                source_id=EXPECTED_SOURCE_ID,
                source_name=EXPECTED_SOURCE_NAME,
                source_type="manual",
                influx_bucket=EXPECTED_SOURCE_BUCKET,
                default_timezone="UTC",
            )
        )
    db.flush()

    mp_ids: list[int] = []
    field_to_unit = {
        "ActivePowerAVG": ("active_power", "kW"),
        "ReactivePowerAVG": ("reactive_power", "kVAr"),
        "ApparentPowerAVG": ("apparent_power", "kVA"),
        "PowerFactorAVG": ("power_factor", "ratio"),
        "Frequency": ("frequency", "Hz"),
    }

    for mid, mname in APPROVED_METER_NAMES.items():
        if db.get(Meter, mid) is None:
            db.add(
                Meter(
                    meter_id=mid,
                    meter_name=mname,
                    utility_type="electricity",
                    scope_type="area",
                    plant_id=EXPECTED_PLANT_ID,
                    include_in_plant_total=False,
                )
            )
        db.flush()
        for src_field, (p_code, u_code) in field_to_unit.items():
            mp = MeterParameter(
                meter_id=mid,
                parameter_code=p_code,
                target_unit_code=u_code,
                reading_mode="instantaneous",
                dedup_policy="latest_wins",
            )
            db.add(mp)
            db.flush()
            mp_ids.append(mp.id)
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=mp.id,
                    source_id=EXPECTED_SOURCE_ID,
                    priority=1,
                    source_measurement=EXPECTED_MEASUREMENT,
                    source_field=src_field,
                    source_unit_code=u_code,
                    mapping_status="verified",
                )
            )

    if include_extra_non_pilot_mappings:
        # Even if extra non-pilot meter/fields exist in DB, the runner must ignore them.
        db.add(
            Meter(
                meter_id="99",
                meter_name="Out_Of_Scope_Meter",
                utility_type="electricity",
                scope_type="area",
                plant_id=EXPECTED_PLANT_ID,
                include_in_plant_total=False,
            )
        )
        db.flush()
        extra_mp_1 = MeterParameter(
            meter_id="99",
            parameter_code="active_power",
            target_unit_code="kW",
            reading_mode="instantaneous",
        )
        extra_mp_2 = MeterParameter(
            meter_id="16",
            parameter_code="current",
            target_unit_code="A",
            reading_mode="instantaneous",
        )
        extra_mp_3 = MeterParameter(
            meter_id="16",
            parameter_code="energy_consumption",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
        )
        db.add_all([extra_mp_1, extra_mp_2, extra_mp_3])
        db.flush()
        mp_ids.extend([extra_mp_1.id, extra_mp_2.id, extra_mp_3.id])
        db.add_all(
            [
                MeterParameterMapping(
                    meter_parameter_id=extra_mp_1.id,
                    source_id=EXPECTED_SOURCE_ID,
                    priority=1,
                    source_measurement=EXPECTED_MEASUREMENT,
                    source_field="ActivePowerAVG",
                    source_unit_code="kW",
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=extra_mp_2.id,
                    source_id=EXPECTED_SOURCE_ID,
                    priority=1,
                    source_measurement=EXPECTED_MEASUREMENT,
                    source_field="CurrentAVG",
                    source_unit_code="A",
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=extra_mp_3.id,
                    source_id=EXPECTED_SOURCE_ID,
                    priority=1,
                    source_measurement=EXPECTED_MEASUREMENT,
                    source_field="EnergyConsumption",
                    source_unit_code="kWh",
                    mapping_status="verified",
                ),
            ]
        )

    db.commit()
    return mp_ids


def _write_synthetic_dataset(
    directory: Path,
    *,
    extra_rows: list[list[str]] | None = None,
    include_full_470_pilot: bool = True,
    include_excluded_rows: bool = True,
) -> tuple[Path, Path, str, str, int]:
    csv_path = directory / "synthetic_plant_2011.csv"
    json_path = directory / "synthetic_plant_2011.json"

    rows: list[list[str]] = []
    if include_full_470_pilot:
        hours_by_meter = {"2": 25, "4": 25, "16": 19, "21": 25}
        base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
        for mid, count in hours_by_meter.items():
            mname = APPROVED_METER_NAMES[mid]
            for h in range(count):
                # Put the last observation of each meter right at 2026-12-21T07:08:26Z.
                ts = (
                    datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                    if h == count - 1
                    else base_ts.replace(
                        day=20 + (8 + h) // 24,
                        hour=(8 + h) % 24,
                    )
                )
                ts_str = ts.isoformat().replace("+00:00", "Z")
                for field_name in APPROVED_FIELD_TO_PARAMETER:
                    if mid == "16" and field_name == "ActivePowerAVG" and h == 0:
                        val_str = "-0.0329"
                    elif field_name == "PowerFactorAVG":
                        val_str = "-0.95"
                    elif field_name == "Frequency":
                        val_str = "50.02"
                    else:
                        val_str = f"{10 + h}.25"
                    rows.append(
                        [
                            ts_str,
                            EXPECTED_MEASUREMENT,
                            mid,
                            mname,
                            field_name,
                            val_str,
                            '{"companyId":"JBMGroup","plantId":"2011"}',
                        ]
                    )

    if include_excluded_rows:
        rows.extend(
            [
                # Conflicting identity (meter 1 with meter 16's name)
                [
                    "2026-12-20T10:00:00Z",
                    EXPECTED_MEASUREMENT,
                    "1",
                    "WBL_1_Coil_Feed_Line",
                    "MDI",
                    "240301.8",
                    "{}",
                ],
                # Missing identity
                [
                    "2026-12-20T10:00:00Z",
                    EXPECTED_MEASUREMENT,
                    "",
                    "",
                    "CurrentAVG",
                    "12.0",
                    "{}",
                ],
                # Excluded parameter on pilot meter
                [
                    "2026-12-20T10:00:00Z",
                    EXPECTED_MEASUREMENT,
                    "16",
                    "WBL_1_Coil_Feed_Line",
                    "EnergyConsumption",
                    "55555.0",
                    "{}",
                ],
                # Excluded voltage/current
                [
                    "2026-12-20T10:00:00Z",
                    EXPECTED_MEASUREMENT,
                    "2",
                    "Plant_SSC_1",
                    "VoltageP2NAVG",
                    "230.0",
                    "{}",
                ],
                # Unmapped meter
                [
                    "2026-12-20T10:00:00Z",
                    EXPECTED_MEASUREMENT,
                    "99",
                    "Out_Of_Scope_Meter",
                    "ActivePowerAVG",
                    "42.0",
                    "{}",
                ],
            ]
        )

    if extra_rows:
        rows.extend(extra_rows)

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "time_utc",
                "measurement",
                "meter_id",
                "meter_name",
                "field",
                "value",
                "other_tags_json",
            ]
        )
        writer.writerows(rows)

    manifest = {
        "plant_id": "2011",
        "bucket": EXPECTED_SOURCE_BUCKET,
        "measurement": EXPECTED_MEASUREMENT,
        "row_count": len(rows),
    }
    json_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return (
        csv_path,
        json_path,
        compute_file_sha256(csv_path),
        compute_file_sha256(json_path),
        len(rows),
    )


def test_cli_defaults_to_dry_run_and_persist_requires_explicit_confirmation(
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    defaults = parser.parse_args([])
    assert defaults.mode == "dry-run"
    assert defaults.confirm is None
    assert defaults.start_utc == "2026-12-20T07:08:26Z"
    assert defaults.end_utc == "2026-12-21T07:08:27Z"

    engine = _sqlite_fk_engine()
    try:
        csv_path, json_path, csv_sha, json_sha, row_count = _write_synthetic_dataset(
            tmp_path
        )
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_pilot_master_data(db)

            # Persist without exact confirmation is rejected before any write.
            with pytest.raises(RunnerPreflightError, match="confirmation"):
                execute_pilot_ingestion(
                    db,
                    mode="persist",
                    confirm="WRONG-TOKEN",
                    csv_path=csv_path,
                    json_path=json_path,
                    expected_csv_sha256=csv_sha,
                    expected_json_sha256=json_sha,
                    expected_row_count=row_count,
                    expected_alembic_revision=None,
                    require_postgres=False,
                )

            # Default dry-run executes full pipeline cleanly without writing rows.
            summary = execute_pilot_ingestion(
                db,
                mode="dry-run",
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert summary.persisted_to_database is False
            assert summary.pilot_records_submitted == 470
            assert summary.pilot_usable_count == 470
            assert summary.excluded_out_of_scope_count == 5
            assert db.execute(select(TelemetryIngestionJob)).scalars().all() == []
            assert db.execute(select(NormalizedSampleModel)).scalars().all() == []
    finally:
        engine.dispose()

    # CLI exit code check when --mode persist lacks --confirm
    exit_code = main(
        [
            "--mode",
            "persist",
            "--csv-path",
            str(csv_path),
            "--json-path",
            str(json_path),
        ]
    )
    assert exit_code != 0


def test_source_integrity_and_boundary_checks(tmp_path: Path) -> None:
    csv_path, json_path, csv_sha, json_sha, row_count = _write_synthetic_dataset(
        tmp_path
    )

    with pytest.raises(RunnerPreflightError, match="CSV SHA-256"):
        verify_source_integrity(
            csv_path=csv_path,
            json_path=json_path,
            expected_csv_sha256="0" * 64,
            expected_json_sha256=json_sha,
            expected_row_count=row_count,
        )

    with pytest.raises(RunnerPreflightError, match="JSON SHA-256"):
        verify_source_integrity(
            csv_path=csv_path,
            json_path=json_path,
            expected_csv_sha256=csv_sha,
            expected_json_sha256="f" * 64,
            expected_row_count=row_count,
        )

    with pytest.raises(RunnerPreflightError, match="row count"):
        verify_source_integrity(
            csv_path=csv_path,
            json_path=json_path,
            expected_csv_sha256=csv_sha,
            expected_json_sha256=json_sha,
            expected_row_count=row_count + 1,
        )

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_pilot_master_data(db, include_extra_non_pilot_mappings=True)

            # Incorrect upper boundary 07:08:26Z excludes the 4th/last timestamp rows and MUST fail!
            with pytest.raises(RunnerPreflightError, match="Pilot record count mismatch"):
                execute_pilot_ingestion(
                    db,
                    mode="dry-run",
                    csv_path=csv_path,
                    json_path=json_path,
                    expected_csv_sha256=csv_sha,
                    expected_json_sha256=json_sha,
                    expected_row_count=row_count,
                    end_time_utc=datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc),
                    expected_alembic_revision=None,
                    require_postgres=False,
                )

            # Strict pilot filtering ignores extra DB mappings (meter 99, current, energy_consumption).
            summary = execute_pilot_ingestion(
                db,
                mode="persist",
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
                start_time_utc=PILOT_START_UTC,
                end_time_utc=PILOT_END_UTC,
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert summary.pilot_records_submitted == 470
            assert summary.per_meter_counts == {"16": 95, "2": 125, "21": 125, "4": 125}
            assert summary.per_parameter_counts == {
                "active_power": 94,
                "apparent_power": 94,
                "frequency": 94,
                "power_factor": 94,
                "reactive_power": 94,
            }
            # Out-of-scope records (5) excluded from quarantine table.
            assert db.execute(select(QuarantinedTelemetryRecord)).scalars().all() == []
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 470
    finally:
        engine.dispose()


def test_genuine_pilot_errors_quarantined_and_persistence_failure_rolls_back(
    tmp_path: Path,
) -> None:
    engine = _sqlite_fk_engine()
    try:
        # 1) Genuine pilot errors inside approved (meter_id='16', field='PowerFactorAVG' / malformed ts)
        bad_pilot_rows = [
            [
                "2026-12-20T12:00:00Z",
                EXPECTED_MEASUREMENT,
                "16",
                "WBL_1_Coil_Feed_Line",
                "PowerFactorAVG",
                "2.50",  # > +1 max_valid_value -> rejected_invalid + quarantined
                "{}",
            ],
            [
                "not-a-timestamp",
                EXPECTED_MEASUREMENT,
                "16",
                "WBL_1_Coil_Feed_Line",
                "ActivePowerAVG",
                "10.0",
                "{}",
            ],
        ]
        csv_path, json_path, csv_sha, json_sha, row_count = _write_synthetic_dataset(
            tmp_path,
            include_full_470_pilot=False,
            include_excluded_rows=True,
            extra_rows=bad_pilot_rows,
        )
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_pilot_master_data(db)
            summary = execute_pilot_ingestion(
                db,
                mode="persist",
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
                expected_alembic_revision=None,
                require_postgres=False,
                enforce_expected_pilot_counts=False,
            )
            assert summary.persistence_result is not None
            assert summary.persistence_result.status == "completed_with_errors"
            assert summary.excluded_out_of_scope_count == 5
            q_rows = db.execute(select(QuarantinedTelemetryRecord)).scalars().all()
            # Only the 2 genuine pilot errors are quarantined; 5 out-of-scope rows are excluded.
            assert len(q_rows) == 2
            assert {q.source_meter_id for q in q_rows} == {"16"}
            assert {q.reason_code for q in q_rows} == {
                "ABOVE_MAX_VALID_VALUE",
                "malformed_timestamp",
            }

        # 2) Simulated mid-batch failure before commit rolls back all partial writes.
        from app.services import telemetry_persistence as tp_mod

        real_persist_tx = tp_mod.persist_pipeline_batch_in_transaction
        engine2 = _sqlite_fk_engine()
        try:
            csv2, json2, sha2, jsha2, rc2 = _write_synthetic_dataset(tmp_path)

            def _fail_after_flushing_partial_writes(*args, **kwargs):
                real_persist_tx(*args, **kwargs)
                raise RuntimeError("simulated mid-batch crash after flush")

            with Session(bind=engine2, expire_on_commit=False) as db2:
                _seed_pilot_master_data(db2)
                with patch.object(
                    tp_mod,
                    "persist_pipeline_batch_in_transaction",
                    side_effect=_fail_after_flushing_partial_writes,
                ):
                    with pytest.raises(
                        RuntimeError, match="simulated mid-batch crash after flush"
                    ):
                        execute_pilot_ingestion(
                            db2,
                            mode="persist",
                            confirm=CONFIRMATION_TOKEN,
                            csv_path=csv2,
                            json_path=json2,
                            expected_csv_sha256=sha2,
                            expected_json_sha256=jsha2,
                            expected_row_count=rc2,
                            expected_alembic_revision=None,
                            require_postgres=False,
                        )
                assert db2.execute(select(TelemetrySourceObservation)).scalars().all() == []
                assert db2.execute(select(NormalizedSampleModel)).scalars().all() == []
                failed_job = db2.execute(select(TelemetryIngestionJob)).scalar_one()
                assert failed_job.status == "failed"
        finally:
            engine2.dispose()
    finally:
        engine.dispose()


_PG_RUNNER_REASON = (
    "Dedicated PostgreSQL runner integration tests require TEST_POSTGRES_URL."
)


def _isolated_pg_engine() -> Engine:
    raw_url = os.environ.get("TEST_POSTGRES_URL")
    if not raw_url:
        pytest.skip(_PG_RUNNER_REASON)
    parsed = make_url(raw_url)
    if parsed.get_backend_name() != "postgresql":
        pytest.fail("TEST_POSTGRES_URL must be a PostgreSQL URL.")
    if parsed.database in ("utility_dashboard", "utility_dashboard_test", "postgres"):
        pytest.fail(
            f"Safety guard blocked protected database '{parsed.database}' in runner test."
        )
    return create_engine(raw_url, pool_pre_ping=True, future=True)


@contextmanager
def _pg_runner_fixture():
    pg_engine = _isolated_pg_engine()
    mp_ids: list[int] = []
    try:
        with Session(bind=pg_engine, expire_on_commit=False) as db:
            # Ensure clean test tables before seeding synthetic Plant 2011 pilot config.
            db.execute(text("DELETE FROM cumulative_register_intervals"))
            db.execute(text("DELETE FROM quarantined_telemetry_records"))
            db.execute(text("DELETE FROM normalized_telemetry_samples"))
            db.execute(text("UPDATE telemetry_source_observations SET superseded_by_observation_id = NULL"))
            db.execute(text("DELETE FROM telemetry_source_observations"))
            db.execute(text("DELETE FROM telemetry_ingestion_jobs"))
            db.commit()
            mp_ids = _seed_pilot_master_data(db, include_extra_non_pilot_mappings=True)
            db_name = str(db.execute(text("SELECT current_database()")).scalar_one())
        yield pg_engine, db_name, mp_ids
    finally:
        try:
            with pg_engine.begin() as conn:
                conn.execute(text("DELETE FROM cumulative_register_intervals"))
                conn.execute(text("DELETE FROM quarantined_telemetry_records"))
                conn.execute(text("DELETE FROM normalized_telemetry_samples"))
                conn.execute(
                    text("UPDATE telemetry_source_observations SET superseded_by_observation_id = NULL")
                )
                conn.execute(text("DELETE FROM telemetry_source_observations"))
                conn.execute(text("DELETE FROM telemetry_ingestion_jobs"))
                conn.execute(text("DELETE FROM meter_parameter_mappings"))
                conn.execute(text("DELETE FROM meter_parameters"))
                conn.execute(text("DELETE FROM meters"))
                conn.execute(text("DELETE FROM telemetry_sources"))
                conn.execute(text("DELETE FROM plants"))
                conn.execute(text("DELETE FROM measurement_parameters"))
                conn.execute(text("DELETE FROM engineering_units"))
        finally:
            pg_engine.dispose()


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason=_PG_RUNNER_REASON)
def test_postgres_runner_wrong_db_persist_470_and_idempotent_replay(
    tmp_path: Path,
) -> None:
    csv_path, json_path, csv_sha, json_sha, row_count = _write_synthetic_dataset(
        tmp_path
    )
    with _pg_runner_fixture() as (pg_engine, db_name, _mp_ids):
        with Session(bind=pg_engine, expire_on_commit=False) as db:
            # 1) Wrong database identity must be refused.
            with pytest.raises(RunnerPreflightError, match="does not match expected target"):
                verify_database_preflight(
                    db,
                    expected_db_name="utility_dashboard_test",
                    expected_alembic_revision=EXPECTED_ALEMBIC_REVISION,
                )

            # 2) Dry-run succeeds on matching isolated test DB with 0 rows written.
            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                expected_db_name=db_name,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
            )
            assert dry.pilot_records_submitted == 470
            assert db.execute(select(TelemetryIngestionJob)).scalars().all() == []

            # 3) Controlled persist of synthetic 470 pilot records.
            first = execute_pilot_ingestion(
                db,
                mode="persist",
                confirm=CONFIRMATION_TOKEN,
                expected_db_name=db_name,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
            )
            assert first.persisted_to_database is True
            assert first.persistence_result is not None
            assert first.persistence_result.status == "completed"
            assert first.persistence_result.counts.accepted_count == 470
            assert first.persistence_result.counts.canonical_inserted == 470
            assert db.execute(select(QuarantinedTelemetryRecord)).scalars().all() == []
            assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []

            neg_sample = db.execute(
                select(NormalizedSampleModel).where(
                    NormalizedSampleModel.normalized_value == Decimal("-0.0329")
                )
            ).scalar_one()
            assert neg_sample.quality_status == "valid"
            assert neg_sample.is_usable_for_official_kpi is True

            # 4) Without allow_replay, non-empty persistence tables are refused safely.
            with pytest.raises(RunnerPreflightError, match="not empty at baseline"):
                execute_pilot_ingestion(
                    db,
                    mode="persist",
                    confirm=CONFIRMATION_TOKEN,
                    expected_db_name=db_name,
                    csv_path=csv_path,
                    json_path=json_path,
                    expected_csv_sha256=csv_sha,
                    expected_json_sha256=json_sha,
                    expected_row_count=row_count,
                    require_empty_persistence_tables=True,
                )

            # 5) Explicit replay deduplicates all 470 observations without duplicating canonicals.
            replay = execute_pilot_ingestion(
                db,
                mode="persist",
                confirm=CONFIRMATION_TOKEN,
                expected_db_name=db_name,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=row_count,
                require_empty_persistence_tables=False,
            )
            assert replay.persistence_result is not None
            assert replay.persistence_result.counts.observations_inserted == 0
            assert replay.persistence_result.counts.observations_deduplicated == 470
            assert replay.persistence_result.counts.canonical_inserted == 0
            assert replay.persistence_result.counts.canonical_updated == 0
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 470
            assert all(
                o.occurrence_count == 2
                for o in db.execute(select(TelemetrySourceObservation)).scalars().all()
            )
            assert len(db.execute(select(TelemetryIngestionJob)).scalars().all()) == 2


def _seed_wave1_master_data(db: Session) -> None:
    _seed_pilot_master_data(db, include_extra_non_pilot_mappings=False)
    field_to_unit = {
        "ActivePowerAVG": ("active_power", "kW"),
        "ReactivePowerAVG": ("reactive_power", "kVAr"),
        "ApparentPowerAVG": ("apparent_power", "kVA"),
        "PowerFactorAVG": ("power_factor", "ratio"),
        "Frequency": ("frequency", "Hz"),
    }
    for mid, mname in WAVE1_METER_NAMES.items():
        if mid in APPROVED_METER_NAMES:
            continue
        db.add(
            Meter(
                meter_id=mid,
                meter_name=mname,
                utility_type="electricity",
                scope_type="area",
                plant_id=EXPECTED_PLANT_ID,
                include_in_plant_total=False,
            )
        )
        db.flush()
        for src_field, (p_code, u_code) in field_to_unit.items():
            mp = MeterParameter(
                meter_id=mid,
                parameter_code=p_code,
                target_unit_code=u_code,
                reading_mode="instantaneous",
                dedup_policy="latest_wins",
            )
            db.add(mp)
            db.flush()
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=mp.id,
                    source_id=EXPECTED_SOURCE_ID,
                    priority=1,
                    source_measurement=EXPECTED_MEASUREMENT,
                    source_field=src_field,
                    source_unit_code=u_code,
                    mapping_status="verified",
                )
            )
    # Add an extra unapproved EnergyConsumption parameter/mapping on meter 3 to prove strict 5-param filtering.
    extra_ec = MeterParameter(
        meter_id="3",
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
    )
    db.add(extra_ec)
    db.flush()
    db.add(
        MeterParameterMapping(
            meter_parameter_id=extra_ec.id,
            source_id=EXPECTED_SOURCE_ID,
            priority=1,
            source_measurement=EXPECTED_MEASUREMENT,
            source_field="EnergyConsumption",
            source_unit_code="kWh",
            mapping_status="verified",
        )
    )
    db.commit()


def test_wave1_dry_run_supports_31_meters_preserves_pilot_and_never_persists(
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(["--scope", "wave1"])
    assert args.scope == "wave1"
    assert args.mode == "dry-run"

    # Build a synthetic dataset covering all 31 clean meters + excluded APFC/WBL conflict, Energy, invalid PF, duplicate.
    rows: list[list[str]] = []
    # 4 pilot meters (470 total) + 27 Wave 1 meters (105 each * 27 = 2835; total 3305 -> let's use exact 2850 mix!)
    # Use 25h for 14 meters, 21h for 2, 19h for 5, 17h for 8, 16h for 1 = 3320 exact when 4 pilot + 27 wave1!
    hours_by_meter = {
        "2": 25, "3": 25, "4": 25, "5": 21, "6": 25, "7": 25,
        "8": 17, "9": 17, "10": 17, "11": 17, "12": 17, "13": 17, "14": 17, "15": 17,
        "16": 19, "17": 19, "18": 19, "19": 19, "20": 19,
        "21": 25, "22": 25, "23": 25, "24": 16, "25": 25, "26": 25, "27": 25,
        "28": 21, "29": 25, "30": 25, "95": 25, "98": 25,
    }
    base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    for mid, count in hours_by_meter.items():
        mname = WAVE1_METER_NAMES[mid]
        for h in range(count):
            ts = (
                datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                if h == count - 1
                else base_ts.replace(day=20 + (8 + h) // 24, hour=(8 + h) % 24)
            )
            ts_str = ts.isoformat().replace("+00:00", "Z")
            for field_name in APPROVED_FIELD_TO_PARAMETER:
                if mid == "16" and field_name == "ActivePowerAVG" and h == 0:
                    val_str = "-0.0329"
                elif mid == "29" and field_name == "ActivePowerAVG" and h == 0:
                    val_str = "-0.0010"
                elif mid == "30" and field_name == "ActivePowerAVG" and h == 0:
                    val_str = "-0.0014"
                elif field_name == "PowerFactorAVG":
                    val_str = "-0.95"
                elif field_name == "Frequency":
                    val_str = "50.01"
                else:
                    val_str = f"{10 + h}.25"
                rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, field_name, val_str, "{}"])

    # Add unapproved fields, conflicts, duplicate observation, and an out-of-range Wave 1 value on meter 3
    rows.extend(
        [
            ["2026-12-20T10:00:00Z", EXPECTED_MEASUREMENT, "1", "APFC_Slitting", "ActivePowerAVG", "0.0", "{}"],
            ["2026-12-20T10:00:00Z", EXPECTED_MEASUREMENT, "1", "WBL_1_Coil_Feed_Line", "MDI", "240301.8", "{}"],
            ["2026-12-20T10:00:00Z", EXPECTED_MEASUREMENT, "", "", "value", "", "{}"],
            ["2026-12-20T10:00:00Z", EXPECTED_MEASUREMENT, "3", "Slitting_Line", "EnergyConsumption", "1552890.0", "{}"],
            # Duplicate of meter 3 ActivePowerAVG at 08:00Z
            ["2026-12-20T08:00:00Z", EXPECTED_MEASUREMENT, "3", "Slitting_Line", "ActivePowerAVG", "99.9", "{}"],
            # Out-of-range PowerFactorAVG on meter 22 (kept out of CSV primary window timestamp -> non-colliding timestamp)
            ["2026-12-20T07:30:00Z", EXPECTED_MEASUREMENT, "22", "Shade_Light", "PowerFactorAVG", "2.50", "{}"],
        ]
    )

    csv_path = tmp_path / "wave1.csv"
    json_path = tmp_path / "wave1.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)

            # First simulate existing 470 pilot persisted baseline using scope="pilot".
            pilot_csv, pilot_json, p_sha, pj_sha, p_cnt = _write_synthetic_dataset(tmp_path)
            pilot_res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="pilot",
                confirm=CONFIRMATION_TOKEN,
                csv_path=pilot_csv,
                json_path=pilot_json,
                expected_csv_sha256=p_sha,
                expected_json_sha256=pj_sha,
                expected_row_count=p_cnt,
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert pilot_res.persistence_result is not None
            assert pilot_res.persistence_result.counts.canonical_inserted == 470

            # Now execute Wave 1 dry-run against DB that ALREADY has the 470 pilot rows!
            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1",
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry.persisted_to_database is False
            assert dry.scope == "wave1"
            # 3320 valid + 1 duplicate (forwarded for pipeline dedup_policy) + 1 out-of-range PF = 3322 submitted
            assert dry.pilot_records_submitted == 3322
            assert dry.pilot_usable_count == 3321
            assert dry.pilot_unusable_count == 1
            assert dry.pilot_duplicate_rows == 1
            assert dry.negative_active_power_count == 3
            assert dry.already_persisted_sample_count == 470
            assert dry.new_eligible_sample_count == 2851
            assert len(dry.per_meter_counts) == 31
            assert dry.excluded_out_of_scope_count == 4
            assert dry.mapping_resolution_failures == 0

            # Confirm persistence tables remain untouched at exact 470 pilot baseline!
            assert len(db.execute(select(TelemetryIngestionJob)).scalars().all()) == 1
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 470
            assert db.execute(select(QuarantinedTelemetryRecord)).scalars().all() == []
            assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []
    finally:
        engine.dispose()


def test_wave1_net_new_only_persists_2850_without_touching_470_pilot(
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(
        ["--scope", "wave1", "--net-new-only", "--expected-net-new-count", "2850"]
    )
    assert args.scope == "wave1"
    assert args.net_new_only is True
    assert args.expected_net_new_count == 2850

    hours_by_meter = {
        "2": 25, "3": 25, "4": 25, "5": 21, "6": 25, "7": 25,
        "8": 17, "9": 17, "10": 17, "11": 17, "12": 17, "13": 17, "14": 17, "15": 17,
        "16": 19, "17": 19, "18": 19, "19": 19, "20": 19,
        "21": 25, "22": 25, "23": 25, "24": 16, "25": 25, "26": 25, "27": 25,
        "28": 21, "29": 25, "30": 25, "95": 25, "98": 25,
    }
    base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[list[str]] = []
    for mid, count in hours_by_meter.items():
        mname = WAVE1_METER_NAMES[mid]
        for h in range(count):
            ts = (
                datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                if h == count - 1
                else base_ts.replace(day=20 + (8 + h) // 24, hour=(8 + h) % 24)
            )
            ts_str = ts.isoformat().replace("+00:00", "Z")
            for field_name in APPROVED_FIELD_TO_PARAMETER:
                if mid in ("16", "29", "30") and field_name == "ActivePowerAVG" and h == 0:
                    val_str = "-0.0329" if mid == "16" else "-0.0010"
                elif field_name == "PowerFactorAVG":
                    val_str = "-0.95"
                elif field_name == "Frequency":
                    val_str = "50.01"
                else:
                    val_str = f"{10 + h}.25"
                rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, field_name, val_str, "{}"])

    csv_path = tmp_path / "wave1_net_new.csv"
    json_path = tmp_path / "wave1_net_new.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)

            # Persist initial 470 pilot rows (job #1)
            pilot_res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="pilot",
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert pilot_res.persistence_result is not None
            pilot_job_id = pilot_res.persistence_result.job_id

            # Net-new dry-run selects exact 2850 candidates with zero collisions
            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1",
                net_new_only=True,
                expected_net_new_count=2850,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry.pilot_records_submitted == 2850
            assert dry.excluded_existing_count == 470
            assert dry.fingerprint_collisions == 0
            assert dry.canonical_key_collisions == 0
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 470

            # Net-new persist inserts exact 2850 new observations/samples without replaying original 470
            res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="wave1",
                net_new_only=True,
                expected_net_new_count=2850,
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert res.persisted_to_database is True
            assert res.persistence_result is not None
            assert res.persistence_result.counts.observations_inserted == 2850
            assert res.persistence_result.counts.observations_deduplicated == 0
            assert res.persistence_result.counts.canonical_inserted == 2850
            assert len(db.execute(select(TelemetryIngestionJob)).scalars().all()) == 2
            assert len(db.execute(select(TelemetrySourceObservation)).scalars().all()) == 3320
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 3320
            # Original pilot observations retain job #1 and occurrence_count == 1
            orig_obs = db.execute(
                select(TelemetrySourceObservation).where(
                    TelemetrySourceObservation.ingestion_job_id == pilot_job_id
                )
            ).scalars().all()
            assert len(orig_obs) == 470
            assert all(o.occurrence_count == 1 for o in orig_obs)

            # Re-running net-new-only against already-populated 3320 DB when expecting 2850 must block cleanly.
            with pytest.raises(RunnerPreflightError, match="Net-new candidate count mismatch"):
                execute_pilot_ingestion(
                    db,
                    mode="persist",
                    scope="wave1",
                    net_new_only=True,
                    expected_net_new_count=2850,
                    confirm=CONFIRMATION_TOKEN,
                    csv_path=csv_path,
                    json_path=json_path,
                    expected_csv_sha256=csv_sha,
                    expected_json_sha256=json_sha,
                    expected_row_count=len(rows),
                    expected_alembic_revision=None,
                    require_postgres=False,
                )
    finally:
        engine.dispose()


def test_wave1_current_dry_run_and_net_new_persist_preserves_wave1(
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(
        ["--scope", "wave1_current", "--net-new-only", "--expected-net-new-count", "664"]
    )
    assert args.scope == "wave1_current"
    assert args.net_new_only is True
    assert args.expected_net_new_count == 664

    hours_by_meter = {
        "2": 25, "3": 25, "4": 25, "5": 21, "6": 25, "7": 25,
        "8": 17, "9": 17, "10": 17, "11": 17, "12": 17, "13": 17, "14": 17, "15": 17,
        "16": 19, "17": 19, "18": 19, "19": 19, "20": 19,
        "21": 25, "22": 25, "23": 25, "24": 16, "25": 25, "26": 25, "27": 25,
        "28": 21, "29": 25, "30": 25, "95": 25, "98": 25,
    }
    base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[list[str]] = []
    for mid, count in hours_by_meter.items():
        mname = WAVE1_METER_NAMES[mid]
        for h in range(count):
            ts = (
                datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                if h == count - 1
                else base_ts.replace(day=20 + (8 + h) // 24, hour=(8 + h) % 24)
            )
            ts_str = ts.isoformat().replace("+00:00", "Z")
            for field_name in APPROVED_FIELD_TO_PARAMETER:
                val_str = "50.01" if field_name == "Frequency" else f"{10 + h}.25"
                rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, field_name, val_str, "{}"])
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "CurrentAVG", f"{5 + h}.50", "{}"])

    # Include out-of-scope M1 CurrentAVG + blank identity to verify quarantine exclusion
    rows.extend(
        [
            ["2026-12-20T08:00:00Z", EXPECTED_MEASUREMENT, "1", "APFC_Slitting", "CurrentAVG", "0.0", "{}"],
            ["2026-12-20T08:00:00Z", EXPECTED_MEASUREMENT, "", "", "value", "", "{}"],
        ]
    )

    csv_path = tmp_path / "wave1_with_current.csv"
    json_path = tmp_path / "wave1_with_current.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)
            for mid in WAVE1_METER_NAMES:
                cur_mp = MeterParameter(
                    meter_id=mid,
                    parameter_code="current",
                    target_unit_code="A",
                    reading_mode="instantaneous",
                    dedup_policy="latest_wins",
                )
                db.add(cur_mp)
                db.flush()
                db.add(
                    MeterParameterMapping(
                        meter_parameter_id=cur_mp.id,
                        source_id=EXPECTED_SOURCE_ID,
                        priority=1,
                        source_measurement=EXPECTED_MEASUREMENT,
                        source_field="CurrentAVG",
                        source_unit_code="A",
                        mapping_status="verified",
                    )
                )
            db.commit()

            # Persist existing Wave 1 baseline (3320 rows); must ignore CurrentAVG mappings.
            wave1_res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="wave1",
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert wave1_res.persistence_result is not None
            assert wave1_res.persistence_result.counts.canonical_inserted == 3320
            wave1_job_id = wave1_res.persistence_result.job_id

            # Dry-run wave1_current selects exact 664 net-new CurrentAVG observations
            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1_current",
                net_new_only=True,
                expected_net_new_count=664,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry.pilot_records_submitted == 664
            assert dry.per_parameter_counts == {"current": 664}
            assert len(dry.per_meter_counts) == 31
            assert dry.mapping_resolution_failures == 0
            assert dry.fingerprint_collisions == 0
            assert dry.canonical_key_collisions == 0

            # Persist exact 664 net-new CurrentAVG observations
            res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="wave1_current",
                net_new_only=True,
                expected_net_new_count=664,
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert res.persisted_to_database is True
            assert res.persistence_result is not None
            assert res.persistence_result.counts.observations_inserted == 664
            assert res.persistence_result.counts.canonical_inserted == 664
            assert len(db.execute(select(TelemetrySourceObservation)).scalars().all()) == 3984
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 3984
            wave1_obs = db.execute(
                select(TelemetrySourceObservation).where(
                    TelemetrySourceObservation.ingestion_job_id == wave1_job_id
                )
            ).scalars().all()
            assert len(wave1_obs) == 3320
            assert all(o.occurrence_count == 1 for o in wave1_obs)
    finally:
        engine.dispose()


def test_wave1_voltage_scope_preserves_distinct_p2n_p2p_and_excludes_meter_22(
    tmp_path: Path,
) -> None:
    from sqlalchemy.exc import IntegrityError
    from scripts.run_plant_2011_historical_ingestion import VOLTAGE_CLEAN_METER_NAMES

    assert "22" not in VOLTAGE_CLEAN_METER_NAMES
    assert len(VOLTAGE_CLEAN_METER_NAMES) == 30

    parser = build_arg_parser()
    args = parser.parse_args(
        ["--scope", "wave1_voltage", "--net-new-only", "--expected-net-new-count", "1278"]
    )
    assert args.scope == "wave1_voltage"
    assert args.net_new_only is True
    assert args.expected_net_new_count == 1278

    hours_by_meter = {
        "2": 25, "3": 25, "4": 25, "5": 21, "6": 25, "7": 25,
        "8": 17, "9": 17, "10": 17, "11": 17, "12": 17, "13": 17, "14": 17, "15": 17,
        "16": 19, "17": 19, "18": 19, "19": 19, "20": 19,
        "21": 25, "22": 25, "23": 25, "24": 16, "25": 25, "26": 25, "27": 25,
        "28": 21, "29": 25, "30": 25, "95": 25, "98": 25,
    }
    base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[list[str]] = []
    for mid, count in hours_by_meter.items():
        mname = WAVE1_METER_NAMES[mid]
        for h in range(count):
            ts = (
                datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                if h == count - 1
                else base_ts.replace(day=20 + (8 + h) // 24, hour=(8 + h) % 24)
            )
            ts_str = ts.isoformat().replace("+00:00", "Z")
            for field_name in APPROVED_FIELD_TO_PARAMETER:
                val_str = "50.01" if field_name == "Frequency" else f"{10 + h}.25"
                rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, field_name, val_str, "{}"])
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "CurrentAVG", f"{5 + h}.50", "{}"])
            # Meter 22 exhibits abnormal ~155V / ~289V from Y-phase sensing loss.
            vp2n = "154.6886" if mid == "22" else f"{230 + (h % 5)}.1250"
            vp2p = "289.1763" if mid == "22" else f"{400 + (h % 5)}.4500"
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "VoltageP2NAVG", vp2n, "{}"])
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "VoltageP2PAVG", vp2p, "{}"])

    csv_path = tmp_path / "wave1_with_voltage.csv"
    json_path = tmp_path / "wave1_with_voltage.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)
            for mid in WAVE1_METER_NAMES:
                cur_mp = MeterParameter(
                    meter_id=mid,
                    parameter_code="current",
                    target_unit_code="A",
                    reading_mode="instantaneous",
                    dedup_policy="latest_wins",
                )
                db.add(cur_mp)
                db.flush()
                db.add(
                    MeterParameterMapping(
                        meter_parameter_id=cur_mp.id,
                        source_id=EXPECTED_SOURCE_ID,
                        priority=1,
                        source_measurement=EXPECTED_MEASUREMENT,
                        source_field="CurrentAVG",
                        source_unit_code="A",
                        mapping_status="verified",
                    )
                )
            for mid in VOLTAGE_CLEAN_METER_NAMES:
                for src_field, p_code in (("VoltageP2NAVG", "voltage_p2n"), ("VoltageP2PAVG", "voltage_p2p")):
                    v_mp = MeterParameter(
                        meter_id=mid,
                        parameter_code=p_code,
                        target_unit_code="V",
                        reading_mode="instantaneous",
                        dedup_policy="latest_wins",
                    )
                    db.add(v_mp)
                    db.flush()
                    db.add(
                        MeterParameterMapping(
                            meter_parameter_id=v_mp.id,
                            source_id=EXPECTED_SOURCE_ID,
                            priority=1,
                            source_measurement=EXPECTED_MEASUREMENT,
                            source_field=src_field,
                            source_unit_code="V",
                            mapping_status="verified",
                        )
                    )
            # Keep Meter 22 abnormal voltage mappings in draft status so it cannot pass verified normalization.
            for src_field, p_code in (("VoltageP2NAVG", "voltage_p2n"), ("VoltageP2PAVG", "voltage_p2p")):
                m22_mp = MeterParameter(
                    meter_id="22",
                    parameter_code=p_code,
                    target_unit_code="V",
                    reading_mode="instantaneous",
                    dedup_policy="latest_wins",
                )
                db.add(m22_mp)
                db.flush()
                db.add(
                    MeterParameterMapping(
                        meter_parameter_id=m22_mp.id,
                        source_id=EXPECTED_SOURCE_ID,
                        priority=1,
                        source_measurement=EXPECTED_MEASUREMENT,
                        source_field=src_field,
                        source_unit_code="V",
                        mapping_status="draft",
                    )
                )
            db.commit()

            # Generic legacy 'voltage' constraint proof: two 'voltage' entries on one meter collide.
            db.add(MeterParameter(meter_id="2", parameter_code="voltage", target_unit_code="V", reading_mode="instantaneous"))
            db.flush()
            db.add(MeterParameter(meter_id="2", parameter_code="voltage", target_unit_code="V", reading_mode="instantaneous"))
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Existing Wave 1 and Current scopes must continue to ignore voltage_p2n/voltage_p2p cleanly.
            w1 = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="wave1",
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert w1.persistence_result is not None
            assert w1.persistence_result.counts.canonical_inserted == 3320

            # Clean voltage dry-run selects 1,278 observations (639 P2N + 639 P2P) across 30 clean meters; excludes M22.
            dry_v = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1_voltage",
                net_new_only=True,
                expected_net_new_count=1278,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry_v.pilot_records_submitted == 1278
            assert dry_v.per_parameter_counts == {"voltage_p2n": 639, "voltage_p2p": 639}
            assert "22" not in dry_v.per_meter_counts
            assert len(dry_v.per_meter_counts) == 30
            # Meter 22 has 25 timestamps x 8 CSV fields = 200 rows; all are excluded as unmapped_meter in wave1_voltage.
            assert dry_v.excluded_reason_counts.get("unmapped_meter", 0) == 200
            assert dry_v.mapping_resolution_failures == 0
    finally:
        engine.dispose()


def test_wave1_voltage_all_persists_1278_valid_and_50_m22_invalid_diagnostics_idempotently(
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(
        ["--scope", "wave1_voltage_all", "--net-new-only", "--expected-net-new-count", "1328"]
    )
    assert args.scope == "wave1_voltage_all"
    assert args.expected_net_new_count == 1328

    hours_by_meter = {
        "2": 25, "3": 25, "4": 25, "5": 21, "6": 25, "7": 25,
        "8": 17, "9": 17, "10": 17, "11": 17, "12": 17, "13": 17, "14": 17, "15": 17,
        "16": 19, "17": 19, "18": 19, "19": 19, "20": 19,
        "21": 25, "22": 25, "23": 25, "24": 16, "25": 25, "26": 25, "27": 25,
        "28": 21, "29": 25, "30": 25, "95": 25, "98": 25,
    }
    base_ts = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    rows: list[list[str]] = []
    for mid, count in hours_by_meter.items():
        mname = WAVE1_METER_NAMES[mid]
        for h in range(count):
            ts = (
                datetime(2026, 12, 21, 7, 8, 26, tzinfo=timezone.utc)
                if h == count - 1
                else base_ts.replace(day=20 + (8 + h) // 24, hour=(8 + h) % 24)
            )
            ts_str = ts.isoformat().replace("+00:00", "Z")
            for field_name in APPROVED_FIELD_TO_PARAMETER:
                val_str = "50.01" if field_name == "Frequency" else f"{10 + h}.25"
                rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, field_name, val_str, "{}"])
            vp2n = "154.6886" if mid == "22" else f"{230 + (h % 5)}.1250"
            vp2p = "289.1763" if mid == "22" else f"{400 + (h % 5)}.4500"
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "VoltageP2NAVG", vp2n, "{}"])
            rows.append([ts_str, EXPECTED_MEASUREMENT, mid, mname, "VoltageP2PAVG", vp2p, "{}"])

    csv_path = tmp_path / "wave1_voltage_all.csv"
    json_path = tmp_path / "wave1_voltage_all.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)
            for mid in WAVE1_METER_NAMES:
                for src_field, p_code in (("VoltageP2NAVG", "voltage_p2n"), ("VoltageP2PAVG", "voltage_p2p")):
                    v_mp = MeterParameter(
                        meter_id=mid,
                        parameter_code=p_code,
                        target_unit_code="V",
                        reading_mode="instantaneous",
                        dedup_policy="latest_wins",
                    )
                    db.add(v_mp)
                    db.flush()
                    db.add(
                        MeterParameterMapping(
                            meter_parameter_id=v_mp.id,
                            source_id=EXPECTED_SOURCE_ID,
                            priority=1,
                            source_measurement=EXPECTED_MEASUREMENT,
                            source_field=src_field,
                            source_unit_code="V",
                            mapping_status="verified",
                        )
                    )
            db.commit()

            # Dry-run selects 1328 = 1278 valid clean + 50 invalid M22 diagnostics
            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1_voltage_all",
                net_new_only=True,
                expected_net_new_count=1328,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry.pilot_records_submitted == 1328
            assert dry.pilot_usable_count == 1278
            assert dry.pilot_unusable_count == 50
            assert dry.per_meter_counts["22"] == 50
            assert dry.per_parameter_counts == {"voltage_p2n": 664, "voltage_p2p": 664}
            assert dry.fingerprint_collisions == 0
            assert dry.canonical_key_collisions == 0

            # Persist 1328 rows: 1278 valid + 50 M22 rejected_invalid / quarantined diagnostics
            res = execute_pilot_ingestion(
                db,
                mode="persist",
                scope="wave1_voltage_all",
                net_new_only=True,
                expected_net_new_count=1328,
                confirm=CONFIRMATION_TOKEN,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert res.persisted_to_database is True
            assert res.persistence_result is not None
            assert res.persistence_result.counts.observations_inserted == 1328
            assert res.persistence_result.counts.canonical_inserted == 1328
            assert res.persistence_result.counts.accepted_count == 1278
            assert res.persistence_result.counts.rejected_count == 50
            assert res.persistence_result.counts.quarantined_inserted == 50

            m22_samples = db.execute(
                select(NormalizedSampleModel)
                .join(MeterParameter, MeterParameter.id == NormalizedSampleModel.meter_parameter_id)
                .where(
                    MeterParameter.meter_id == "22",
                    MeterParameter.parameter_code.in_(("voltage_p2n", "voltage_p2p")),
                )
            ).scalars().all()
            assert len(m22_samples) == 50
            assert all(s.quality_status == "invalid" for s in m22_samples)
            assert all(s.is_usable_for_official_kpi is False for s in m22_samples)
            assert all("SOURCE_MARKED_INVALID" in (s.validation_flags or []) for s in m22_samples)

            # Second net-new dry-run finds 0 new candidates across all 1328 rows (full idempotency)
            dry2 = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1_voltage_all",
                net_new_only=True,
                expected_net_new_count=0,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry2.pilot_records_submitted == 0
            assert dry2.excluded_existing_count == 1328
    finally:
        engine.dispose()


def test_wave1_energy_dry_run_validates_639_excludes_m22_and_rejects_negative_baselines(
    tmp_path: Path,
) -> None:
    timestamps = [
        "2026-12-20T08:00:00Z",
        "2026-12-20T09:00:00Z",
        "2026-12-20T10:00:00Z",
    ]
    tags_json = json.dumps({"companyId": "JBMGroup", "plantId": "2011"})
    rows: list[list[str]] = []

    # Approved 30-meter energy cohort (include zero-delta step and 1 gap on meter 24)
    for idx, (mid, mname) in enumerate(
        sorted(VOLTAGE_CLEAN_METER_NAMES.items(), key=lambda x: int(x[0]))
    ):
        for t_idx, ts in enumerate(timestamps):
            if mid == "24" and t_idx == 1:
                continue
            val = Decimal("1000") + Decimal(idx * 10) + (Decimal("0") if t_idx == 1 else Decimal(t_idx * 5))
            rows.append([ts, EXPECTED_MEASUREMENT, mid, mname, "EnergyConsumption", str(val), tags_json])

    # Excluded Meter 22 (Shade_Light), Meter 1 conflicting identities, and unrelated field
    for ts in timestamps:
        rows.append([ts, EXPECTED_MEASUREMENT, "22", "Shade_Light", "EnergyConsumption", "550120.19", tags_json])
        rows.append([ts, EXPECTED_MEASUREMENT, "1", "APFC_Slitting", "EnergyConsumption", "199517.8", tags_json])
        rows.append([ts, EXPECTED_MEASUREMENT, "1", "WBL_1_Coil_Feed_Line", "MDI", "240301.7969", tags_json])
        rows.append([ts, EXPECTED_MEASUREMENT, "2", "Plant_SSC_1", "CurrentAVG", "100.5", tags_json])

    csv_path = tmp_path / "wave1_energy.csv"
    json_path = tmp_path / "wave1_energy.json"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_utc", "measurement", "meter_id", "meter_name", "field", "value", "other_tags_json"])
        writer.writerows(rows)
    json_path.write_text(
        json.dumps({"plant_id": "2011", "bucket": EXPECTED_SOURCE_BUCKET, "measurement": EXPECTED_MEASUREMENT}),
        encoding="utf-8",
    )
    csv_sha = compute_file_sha256(csv_path)
    json_sha = compute_file_sha256(json_path)

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_wave1_master_data(db)
            m2_energy_mp_id: int | None = None
            for mid in VOLTAGE_CLEAN_METER_NAMES:
                existing_ec = db.scalar(
                    select(MeterParameter).where(
                        MeterParameter.meter_id == mid,
                        MeterParameter.parameter_code == "energy_consumption",
                    )
                )
                if existing_ec is not None:
                    mp = existing_ec
                else:
                    mp = MeterParameter(
                        meter_id=mid,
                        parameter_code="energy_consumption",
                        target_unit_code="kWh",
                        reading_mode="cumulative_register",
                        reset_policy="flag_unavailable",
                        dedup_policy="latest_wins",
                    )
                    db.add(mp)
                    db.flush()
                    db.add(
                        MeterParameterMapping(
                            meter_parameter_id=mp.id,
                            source_id=EXPECTED_SOURCE_ID,
                            priority=1,
                            source_measurement=EXPECTED_MEASUREMENT,
                            source_field="EnergyConsumption",
                            source_unit_code="kWh",
                            source_tag_filters={"companyId": "JBMGroup", "plantId": "2011"},
                            mapping_status="verified",
                        )
                    )
                if mid == "2":
                    m2_energy_mp_id = mp.id
            db.commit()

            dry = execute_pilot_ingestion(
                db,
                mode="dry-run",
                scope="wave1_energy",
                net_new_only=True,
                expected_net_new_count=89,
                csv_path=csv_path,
                json_path=json_path,
                expected_csv_sha256=csv_sha,
                expected_json_sha256=json_sha,
                expected_row_count=len(rows),
                expected_alembic_revision=None,
                require_postgres=False,
            )
            assert dry.persisted_to_database is False
            assert dry.pilot_records_submitted == 89
            assert dry.pilot_normalized_count == 89
            assert dry.pilot_usable_count == 89
            assert "22" not in dry.per_meter_counts
            assert "1" not in dry.per_meter_counts
            assert dry.per_parameter_counts == {"energy_consumption": 89}
            assert dry.cumulative_validation_status_counts == {
                "no_baseline": 30,
                "computed": 58,
                "gap_computed": 1,
            }
            assert dry.cumulative_validation_diagnostic_counts["ZERO_INCREMENT"] == 29
            assert dry.cumulative_validation_diagnostic_counts["NORMAL_INCREMENT"] == 29
            assert dry.cumulative_validation_diagnostic_counts["LONG_DATA_GAP_SPAN"] == 1

            # Zero database persistence on dry-run
            assert db.execute(select(TelemetrySourceObservation)).scalars().all() == []
            assert db.execute(select(NormalizedSampleModel)).scalars().all() == []
            assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []
            assert db.execute(select(TelemetryIngestionJob)).scalars().all() == []

            # Negative reading is rejected by cumulative-register validation and cannot become baseline
            assert m2_energy_mp_id is not None
            neg_res = compute_meter_parameter_cumulative_consumption(
                db,
                meter_parameter_id=m2_energy_mp_id,
                samples=[
                    NormalizedTelemetrySample(
                        meter_id="2",
                        parameter_code="energy_consumption",
                        raw_value=Decimal("-5.0"),
                        raw_unit_code="kWh",
                        normalized_value=Decimal("-5.0"),
                        target_unit_code="kWh",
                        timestamp_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
                        quality_status="valid",
                        source_id=EXPECTED_SOURCE_ID,
                        mapping_id=1,
                    ),
                    NormalizedTelemetrySample(
                        meter_id="2",
                        parameter_code="energy_consumption",
                        raw_value=Decimal("100.0"),
                        raw_unit_code="kWh",
                        normalized_value=Decimal("100.0"),
                        target_unit_code="kWh",
                        timestamp_utc=datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc),
                        quality_status="valid",
                        source_id=EXPECTED_SOURCE_ID,
                        mapping_id=1,
                    ),
                ],
            )
            assert neg_res.intervals[0].calculation_status == "unresolved"
            assert neg_res.intervals[0].diagnostic_code == "COUNTER_OUT_OF_BOUNDS"
            assert "NEGATIVE_COUNTER_VALUE" in neg_res.intervals[0].diagnostic_flags
            assert neg_res.intervals[1].calculation_status == "no_baseline"
            assert neg_res.total_computed_consumption == Decimal("0")
    finally:
        engine.dispose()
