"""Comprehensive unit & DB tests for Step D cumulative interval persistence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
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
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.models.telemetry_persistence import compute_observation_fingerprint
from app.schemas.cumulative_consumption import (
    CumulativeDeltaPolicy,
    MeterResetEvent,
)
from app.schemas.telemetry_ingestion import ProviderRawTelemetryRecord
from app.schemas.telemetry_persistence import TelemetryJobMetadata
from app.services.cumulative_persistence import (
    sync_cumulative_intervals_for_meter_parameter,
    sync_cumulative_intervals_for_meter_parameters,
)
from app.services.master_data_common import MasterDataValidationError
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batch
from scripts.derive_plant_2011_cumulative_intervals import (
    APPROVED_ENERGY_METER_IDS,
    CONFIRMATION_TOKEN,
    CumulativeDerivationPreflightError,
    execute_plant_2011_cumulative_derivation,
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


def _utc(hour: int, day: int = 20) -> datetime:
    return datetime(2026, 12, day, hour, 0, 0, tzinfo=timezone.utc)


def _seed_cumulative_fixture(
    db: Session,
    *,
    reset_policy: str = "flag_unavailable",
    register_max_value: Decimal | None = None,
    rollover_threshold_ratio: Decimal | None = None,
) -> dict[str, object]:
    kwh = EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy")
    param = MeasurementParameter(
        parameter_code="energy_consumption",
        display_name="Energy Consumption",
        utility_type="electricity",
        default_unit_code="kWh",
        value_semantics="cumulative_register",
        min_valid_value=None,
        max_valid_value=None,
        is_active=True,
    )
    plant = Plant(
        plant_id="2011",
        plant_code="2011",
        plant_name="Plant 2011",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    source = TelemetrySource(
        source_id="SRC-PLANT2011-INFLUX-HIST",
        source_name="Plant 2011 Historical InfluxDB Simulator",
        source_type="manual",
        default_timezone="UTC",
        is_active=True,
    )
    other_source = TelemetrySource(
        source_id="SRC-BACKUP",
        source_name="Secondary Source",
        source_type="manual",
        default_timezone="UTC",
        is_active=True,
    )
    m2 = Meter(
        meter_id="2",
        plant_id="2011",
        meter_name="Plant_SSC_1",
        utility_type="electricity",
        scope_type="area",
        include_in_plant_total=False,
    )
    m22 = Meter(
        meter_id="22",
        plant_id="2011",
        meter_name="Shade_Light",
        utility_type="electricity",
        scope_type="area",
        include_in_plant_total=False,
    )
    db.add_all([kwh, param, plant, source, other_source, m2, m22])
    db.flush()

    mp = MeterParameter(
        meter_id="2",
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
        reset_policy=reset_policy,
        register_max_value=register_max_value,
        rollover_threshold_ratio=rollover_threshold_ratio,
        dedup_policy="latest_wins",
        is_active=True,
    )
    db.add(mp)
    db.flush()

    mapping_primary = MeterParameterMapping(
        meter_parameter_id=mp.id,
        source_id="SRC-PLANT2011-INFLUX-HIST",
        source_measurement="ENERGY_DATA/2011",
        source_field="EnergyConsumption",
        source_data_type="float",
        source_unit_code="kWh",
        conversion_factor=Decimal("1"),
        conversion_offset=Decimal("0"),
        priority=1,
        mapping_status="verified",
        is_active=True,
    )
    db.add(mapping_primary)
    db.commit()
    return {"mp_id": mp.id}


def _raw_energy_record(
    *,
    meter_parameter_id: int,
    ts: datetime,
    value: object,
    source_id: str = "SRC-PLANT2011-INFLUX-HIST",
    source_quality_status: str | None = None,
    external_record_id: str | None = None,
) -> ProviderRawTelemetryRecord:
    return ProviderRawTelemetryRecord(
        meter_parameter_id=meter_parameter_id,
        source_id=source_id,
        timestamp=ts,
        raw_value=value,
        source_measurement="ENERGY_DATA/2011",
        source_field="EnergyConsumption",
        raw_unit_code="kWh",
        source_quality_status=source_quality_status,  # type: ignore[arg-type]
        external_record_id=external_record_id,
    )


def _ingest_energy_batch(
    db: Session,
    records: list[ProviderRawTelemetryRecord],
    *,
    persist_intervals: bool = False,
    policy: CumulativeDeltaPolicy | None = None,
) -> int:
    source_id = records[0].source_id
    processing_res = process_raw_telemetry_batch(db, records)
    job_res = persist_telemetry_batch(
        db,
        metadata=TelemetryJobMetadata(
            source_id=source_id,
            plant_id="2011",
            job_type="manual_batch",
            ingestion_mode="persist",
        ),
        processing_result=processing_res,
        raw_records=records,
        persist_cumulative_intervals=persist_intervals,
        cumulative_policy=policy,
    )
    return job_res.job_id


def test_normal_zero_first_baseline_gap_and_fk_traceability() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        meta = _seed_cumulative_fixture(db)
        mp_id = int(meta["mp_id"])

        # t=08:00 (first baseline), t=09:00 (+12.5 kWh), t=10:00 (0 kWh zero delta),
        # t=16:00 (6h gap, +25.0 kWh) -> must NOT interpolate hours 11..15
        job_id = _ingest_energy_batch(
            db,
            [
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(8), value="100.0"),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(9), value="112.5"),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(10), value="112.5"),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(16), value="137.5"),
            ],
            persist_intervals=False,
        )

        dry_res = sync_cumulative_intervals_for_meter_parameter(
            db, meter_parameter_id=mp_id, dry_run=True
        )
        assert dry_res.intervals_evaluated == 4
        assert dry_res.intervals_inserted == 4
        assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []

        persist_res = sync_cumulative_intervals_for_meter_parameter(
            db, meter_parameter_id=mp_id, dry_run=False
        )
        assert persist_res.intervals_inserted == 4
        assert persist_res.intervals_updated == 0
        assert persist_res.intervals_unchanged == 0
        assert persist_res.status_counts == {
            "computed": 2,
            "gap_computed": 1,
            "no_baseline": 1,
        }
        assert persist_res.diagnostic_counts == {
            "FIRST_READING_NO_BASELINE": 1,
            "LONG_DATA_GAP_SPAN": 1,
            "NORMAL_INCREMENT": 1,
            "ZERO_INCREMENT": 1,
        }

        rows = (
            db.execute(
                select(CumulativeRegisterInterval)
                .where(CumulativeRegisterInterval.meter_parameter_id == mp_id)
                .order_by(CumulativeRegisterInterval.interval_end_utc.asc())
            )
            .scalars()
            .all()
        )
        assert len(rows) == 4

        samples_by_end = {
            row.timestamp_utc.replace(tzinfo=timezone.utc): row
            for row in db.execute(select(NormalizedSampleModel)).scalars().all()
        }

        r0, r1, r2, r3 = rows
        assert r0.calculation_status == "no_baseline"
        assert r0.diagnostic_code == "FIRST_READING_NO_BASELINE"
        assert r0.previous_sample_id is None
        assert r0.previous_observation_id is None
        assert r0.current_sample_id == samples_by_end[_utc(8)].id
        assert r0.current_observation_id == samples_by_end[_utc(8)].winning_observation_id
        assert r0.consumption_delta is None
        assert r0.ingestion_job_id == job_id

        assert r1.calculation_status == "computed"
        assert r1.diagnostic_code == "NORMAL_INCREMENT"
        assert r1.consumption_delta == Decimal("12.50000000")
        assert r1.previous_sample_id == samples_by_end[_utc(8)].id
        assert r1.current_sample_id == samples_by_end[_utc(9)].id
        assert r1.previous_observation_id == samples_by_end[_utc(8)].winning_observation_id
        assert r1.current_observation_id == samples_by_end[_utc(9)].winning_observation_id

        assert r2.calculation_status == "computed"
        assert r2.diagnostic_code == "ZERO_INCREMENT"
        assert r2.consumption_delta == Decimal("0.00000000")

        assert r3.calculation_status == "gap_computed"
        assert r3.diagnostic_code == "LONG_DATA_GAP_SPAN"
        assert r3.diagnostic_flags == ["LONG_DATA_GAP"]
        assert r3.interval_start_utc.replace(tzinfo=timezone.utc) == _utc(10)
        assert r3.interval_end_utc.replace(tzinfo=timezone.utc) == _utc(16)
        assert r3.consumption_delta == Decimal("25.00000000")

        # Replay idempotency: repeated sync must touch 0 rows.
        replay_res = sync_cumulative_intervals_for_meter_parameter(
            db, meter_parameter_id=mp_id, dry_run=False
        )
        assert replay_res.intervals_inserted == 0
        assert replay_res.intervals_updated == 0
        assert replay_res.intervals_unchanged == 4


def test_negative_unresolved_and_explicit_reset_event() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        meta = _seed_cumulative_fixture(db)
        mp_id = int(meta["mp_id"])

        _ingest_energy_batch(
            db,
            [
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(8), value="500.0"),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(9), value="12.0"),
            ],
            persist_intervals=True,
        )

        rows = (
            db.execute(
                select(CumulativeRegisterInterval).order_by(
                    CumulativeRegisterInterval.interval_end_utc.asc()
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 2
        assert rows[1].calculation_status == "unresolved"
        assert rows[1].diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"
        assert rows[1].consumption_delta is None
        assert rows[1].reset_applied is False

        # Re-evaluating with an explicit authorized MeterResetEvent updates row cleanly.
        reset_policy = CumulativeDeltaPolicy(
            max_gap_seconds=3600,
            reset_events=[
                MeterResetEvent(
                    reset_at_utc=datetime(2026, 12, 20, 8, 30, 0, tzinfo=timezone.utc),
                    pre_reset_final_value=Decimal("510.0"),
                    post_reset_baseline=Decimal("0"),
                    note="Verified meter replacement",
                )
            ],
        )
        reset_res = sync_cumulative_intervals_for_meter_parameter(
            db, meter_parameter_id=mp_id, policy=reset_policy
        )
        assert reset_res.intervals_updated == 1
        assert reset_res.intervals_unchanged == 1

        updated_row = db.execute(
            select(CumulativeRegisterInterval).where(
                CumulativeRegisterInterval.interval_end_utc == _utc(9)
            )
        ).scalar_one()
        assert updated_row.calculation_status == "reset_computed"
        assert updated_row.diagnostic_code == "CONFIGURED_RESET_APPLIED"
        assert updated_row.reset_applied is True
        assert updated_row.consumption_delta == Decimal("22.00000000")


def test_invalid_intermediate_and_conflicted_samples_never_become_baselines() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        meta = _seed_cumulative_fixture(db)
        mp_id = int(meta["mp_id"])

        # Step 1: ingest initial valid 08:00, invalid 09:00, and negative invalid 10:00
        _ingest_energy_batch(
            db,
            [
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(8), value="200.0"),
                _raw_energy_record(
                    meter_parameter_id=mp_id,
                    ts=_utc(9),
                    value="50.0",
                    source_quality_status="invalid",
                ),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(10), value="-10.0"),
            ],
            persist_intervals=True,
        )

        # Step 2: cross-batch conflicted sample at 11:00 (two equal-priority differing values)
        _ingest_energy_batch(
            db,
            [
                _raw_energy_record(
                    meter_parameter_id=mp_id,
                    ts=_utc(11),
                    value="210.0",
                    external_record_id="msg-a",
                )
            ],
            persist_intervals=True,
        )
        _ingest_energy_batch(
            db,
            [
                _raw_energy_record(
                    meter_parameter_id=mp_id,
                    ts=_utc(11),
                    value="999.0",
                    external_record_id="msg-b",
                )
            ],
            persist_intervals=True,
        )

        # Step 3: next valid sample at 12:00 must anchor back to 08:00 (200.0), skipping 09:00/10:00/11:00!
        _ingest_energy_batch(
            db,
            [_raw_energy_record(meter_parameter_id=mp_id, ts=_utc(12), value="240.0")],
            persist_intervals=True,
        )

        rows = (
            db.execute(
                select(CumulativeRegisterInterval)
                .where(CumulativeRegisterInterval.meter_parameter_id == mp_id)
                .order_by(CumulativeRegisterInterval.interval_end_utc.asc())
            )
            .scalars()
            .all()
        )
        assert len(rows) == 5
        samples = {
            row.timestamp_utc.replace(tzinfo=timezone.utc): row
            for row in db.execute(select(NormalizedSampleModel)).scalars().all()
        }

        assert [r.calculation_status for r in rows] == [
            "no_baseline",
            "unresolved",
            "unresolved",
            "unresolved",
            "gap_computed",
        ]
        assert rows[1].diagnostic_code == "INVALID_INPUT_SAMPLE"
        assert rows[2].diagnostic_code == "COUNTER_OUT_OF_BOUNDS"
        assert "NEGATIVE_COUNTER_VALUE" in rows[2].diagnostic_flags
        assert rows[3].diagnostic_code == "CONFLICTING_DUPLICATE_TIMESTAMP"

        final_row = rows[4]
        assert final_row.previous_sample_id == samples[_utc(8)].id
        assert final_row.previous_value == Decimal("200.00000000")
        assert final_row.current_sample_id == samples[_utc(12)].id
        assert final_row.current_value == Decimal("240.00000000")
        assert final_row.consumption_delta == Decimal("40.00000000")
        assert "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in final_row.diagnostic_flags
        assert "LONG_DATA_GAP" in final_row.diagnostic_flags


def test_cross_batch_baseline_late_backfill_and_atomic_replay_idempotency() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        meta = _seed_cumulative_fixture(db)
        mp_id = int(meta["mp_id"])

        # Batch A: 08:00 and 12:00 (4h gap -> gap_computed)
        job_a = _ingest_energy_batch(
            db,
            [
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(8), value="1000.0"),
                _raw_energy_record(meter_parameter_id=mp_id, ts=_utc(12), value="1040.0"),
            ],
            persist_intervals=True,
        )
        # Batch B: cross-batch contiguous 13:00 must use Batch A's 12:00 baseline (NO false no_baseline!)
        job_b = _ingest_energy_batch(
            db,
            [_raw_energy_record(meter_parameter_id=mp_id, ts=_utc(13), value="1052.0")],
            persist_intervals=True,
        )

        # Verify cross-batch 12:00 -> 13:00 computed delta cleanly
        r_13 = db.execute(
            select(CumulativeRegisterInterval).where(
                CumulativeRegisterInterval.interval_end_utc == _utc(13)
            )
        ).scalar_one()
        assert r_13.calculation_status == "computed"
        assert r_13.consumption_delta == Decimal("12.00000000")
        assert r_13.previous_value == Decimal("1040.00000000")
        assert r_13.ingestion_job_id == job_b

        # Exact replay of Batch B must remain completely idempotent without changing job IDs
        _ingest_energy_batch(
            db,
            [_raw_energy_record(meter_parameter_id=mp_id, ts=_utc(13), value="1052.0")],
            persist_intervals=True,
        )
        r_13_after_replay = db.execute(
            select(CumulativeRegisterInterval).where(
                CumulativeRegisterInterval.interval_end_utc == _utc(13)
            )
        ).scalar_one()
        assert r_13_after_replay.ingestion_job_id == job_b

        # Batch C: late backfill inside gap (10:00 = 1020.0, max_gap_seconds=7200) splits gap in-place
        policy_2h = CumulativeDeltaPolicy(max_gap_seconds=7200)
        # First re-baseline under 2h gap threshold so 08->12 was gap_computed, then backfill 10:00
        job_c = _ingest_energy_batch(
            db,
            [_raw_energy_record(meter_parameter_id=mp_id, ts=_utc(10), value="1020.0")],
            persist_intervals=True,
            policy=policy_2h,
        )
        rows = (
            db.execute(
                select(CumulativeRegisterInterval).order_by(
                    CumulativeRegisterInterval.interval_end_utc.asc()
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 4
        r_08, r_10, r_12, r_13_final = rows
        assert r_08.ingestion_job_id == job_a
        assert r_10.calculation_status == "computed"
        assert r_10.consumption_delta == Decimal("20.00000000")
        assert r_10.ingestion_job_id == job_c
        assert r_12.calculation_status == "computed"
        assert r_12.previous_value == Decimal("1020.00000000")
        assert r_12.consumption_delta == Decimal("20.00000000")
        assert r_12.ingestion_job_id == job_c
        assert r_13_final.consumption_delta == Decimal("12.00000000")

        # Non-cumulative parameter guard
        inst_param = MeasurementParameter(
            parameter_code="active_power_check",
            display_name="Active Power Check",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="instantaneous",
            is_active=True,
        )
        db.add(inst_param)
        db.flush()
        inst_mp = MeterParameter(
            meter_id="2",
            parameter_code="active_power_check",
            target_unit_code="kWh",
            reading_mode="instantaneous",
            is_active=True,
        )
        db.add(inst_mp)
        db.commit()
        with pytest.raises(MasterDataValidationError):
            sync_cumulative_intervals_for_meter_parameter(
                db, meter_parameter_id=inst_mp.id
            )


def test_derive_plant_2011_runner_dry_run_persist_idempotency_and_m22_exclusion() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        kwh = EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy")
        param = MeasurementParameter(
            parameter_code="energy_consumption",
            display_name="Energy Consumption",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="cumulative_register",
            is_active=True,
        )
        plant = Plant(
            plant_id="2011",
            plant_code="2011",
            plant_name="Plant 2011",
            timezone="Asia/Kolkata",
            is_active=True,
        )
        source = TelemetrySource(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_name="Plant 2011 Historical InfluxDB Simulator",
            source_type="manual",
            default_timezone="UTC",
            is_active=True,
        )
        job = TelemetryIngestionJob(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            plant_id="2011",
            job_type="csv_replay",
            ingestion_mode="persist",
            status="completed",
        )
        db.add_all([kwh, param, plant, source, job])
        db.flush()

        # Register Meter 22 WITHOUT energy parameter, and all 30 clean meters with 639 total samples
        db.add(
            Meter(
                meter_id="22",
                plant_id="2011",
                meter_name="Shade_Light",
                utility_type="electricity",
                scope_type="area",
                include_in_plant_total=False,
            )
        )
        sample_budget = 639
        base_ts = _utc(8)
        for idx, mid in enumerate(APPROVED_ENERGY_METER_IDS):
            db.add(
                Meter(
                    meter_id=mid,
                    plant_id="2011",
                    meter_name=f"Meter_{mid}",
                    utility_type="electricity",
                    scope_type="area",
                    include_in_plant_total=False,
                )
            )
            db.flush()
            mp = MeterParameter(
                meter_id=mid,
                parameter_code="energy_consumption",
                target_unit_code="kWh",
                reading_mode="cumulative_register",
                reset_policy="flag_unavailable",
                dedup_policy="latest_wins",
                is_active=True,
            )
            db.add(mp)
            db.flush()
            count_for_meter = 21 if idx < 29 else sample_budget
            sample_budget -= count_for_meter
            for step in range(count_for_meter):
                ts = base_ts + timedelta(hours=step)
                val = Decimal("100") + Decimal(step)
                fp = compute_observation_fingerprint(
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    meter_id=mid,
                    meter_parameter_id=mp.id,
                    mapping_id=None,
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    timestamp_utc=ts,
                    source_timestamp_raw=ts.isoformat(),
                    raw_value_text=str(val),
                )
                obs = TelemetrySourceObservation(
                    ingestion_job_id=job.id,
                    last_seen_job_id=job.id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    meter_id=mid,
                    meter_parameter_id=mp.id,
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    timestamp_utc=ts,
                    raw_value=val,
                    raw_value_text=str(val),
                    raw_unit_code="kWh",
                    observation_fingerprint=fp,
                    resolution_status="selected",
                )
                db.add(obs)
                db.flush()
                db.add(
                    NormalizedSampleModel(
                        meter_parameter_id=mp.id,
                        timestamp_utc=ts,
                        raw_value=val,
                        raw_unit_code="kWh",
                        normalized_value=val,
                        target_unit_code="kWh",
                        winning_observation_id=obs.id,
                        source_id="SRC-PLANT2011-INFLUX-HIST",
                        last_job_id=job.id,
                        quality_status="valid",
                        resolution_status="canonical_selected",
                        is_conflicted=False,
                        is_usable_for_official_kpi=True,
                        validation_flags=[],
                    )
                )
        db.commit()

        with pytest.raises(CumulativeDerivationPreflightError):
            execute_plant_2011_cumulative_derivation(
                db, mode="persist", confirm="WRONG-TOKEN", require_postgres=False
            )

        dry = execute_plant_2011_cumulative_derivation(
            db, mode="dry-run", require_postgres=False
        )
        assert dry.persisted_to_database is False
        assert dry.persistence_result.intervals_inserted == 639
        assert dry.cumulative_intervals_total_after == 0

        persisted = execute_plant_2011_cumulative_derivation(
            db, mode="persist", confirm=CONFIRMATION_TOKEN, require_postgres=False
        )
        assert persisted.persisted_to_database is True
        assert persisted.persistence_result.intervals_inserted == 639
        assert persisted.cumulative_intervals_total_after == 639
        assert persisted.traceable_fk_intervals_after == 639
        assert persisted.excluded_meter_intervals_after == 0

        # Idempotent second run writes 0 rows
        rerun = execute_plant_2011_cumulative_derivation(
            db, mode="persist", confirm=CONFIRMATION_TOKEN, require_postgres=False
        )
        assert rerun.persistence_result.intervals_inserted == 0
        assert rerun.persistence_result.intervals_updated == 0
        assert rerun.persistence_result.intervals_unchanged == 639
