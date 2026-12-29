"""Tests for W2C cumulative synthetic Water interval derivation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib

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
    NormalizedTelemetrySample as NormalizedSampleModel,
    TelemetryIngestionJob,
    TelemetrySourceObservation,
)
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.meter import MeterParameterCreate, MeterParameterMappingCreate
from app.services.meters import create_meter_parameter, create_meter_parameter_mapping
from scripts.derive_synthetic_water_cumulative_intervals import (
    EXPECTED_CADENCE_SECONDS,
    EXPECTED_PLANT_ID,
    EXPECTED_SOURCE_ID,
    WATER_CUMULATIVE_PARAMETER_CODE,
    WaterCumulativeDerivationPreflightError,
    build_arg_parser,
    execute_synthetic_water_cumulative_derivation,
    main as cli_main,
)
from scripts.register_synthetic_water_master_data import (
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


def _seed_sample_with_observation(
    db: Session,
    *,
    job_id: int,
    source_id: str,
    mp: MeterParameter,
    ts_utc: datetime,
    value: Decimal,
    fingerprint: str,
) -> NormalizedSampleModel:
    obs = TelemetrySourceObservation(
        ingestion_job_id=job_id,
        last_seen_job_id=job_id,
        source_id=source_id,
        meter_id=mp.meter_id,
        meter_parameter_id=mp.id,
        mapping_id=None,
        mapping_priority=1,
        source_measurement="SYNTHETIC_WATER_DATA/SIM",
        source_field="TotalVolume" if mp.parameter_code == "total_volume" else "WaterFlowRate",
        source_timestamp_raw=ts_utc.isoformat(),
        timestamp_utc=ts_utc,
        raw_value_text=str(value),
        raw_value=value,
        raw_unit_code=mp.target_unit_code,
        source_tags={"dataset": "synthetic_water_pilot_v1", "is_synthetic": "true"},
        observation_fingerprint=hashlib.sha256(fingerprint.encode("utf-8")).hexdigest(),
        resolution_status="selected",
    )
    db.add(obs)
    db.flush()

    sample = NormalizedSampleModel(
        meter_parameter_id=mp.id,
        timestamp_utc=ts_utc,
        raw_value=value,
        raw_unit_code=mp.target_unit_code,
        normalized_value=value,
        target_unit_code=mp.target_unit_code,
        winning_observation_id=obs.id,
        source_id=source_id,
        mapping_id=None,
        last_job_id=job_id,
        quality_status="valid",
        resolution_status="canonical_selected",
        is_conflicted=False,
        is_usable_for_official_kpi=True,
        validation_flags=[],
    )
    db.add(sample)
    db.flush()
    return sample


def _seed_plant2011_and_registered_water(db: Session) -> tuple[dict[str, MeterParameter], int]:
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

    p2011_mp_dto = create_meter_parameter(
        db,
        meter_id="2",
        payload=MeterParameterCreate(
            parameter_code="energy_consumption",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="flag_unavailable",
            dedup_policy="latest_wins",
        ),
    )
    create_meter_parameter_mapping(
        db,
        meter_id="2",
        meter_parameter_id=p2011_mp_dto.id,
        payload=MeterParameterMappingCreate(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            source_tag_filters={"companyId": "JBMGroup", "plantId": "2011"},
            source_data_type="float",
            source_unit_code="kWh",
            mapping_status="verified",
        ),
    )

    register_synthetic_water_master_data(db, dry_run=False, expected_db_name=None)

    p2011_job = TelemetryIngestionJob(
        source_id="SRC-PLANT2011-INFLUX-HIST",
        plant_id="2011",
        job_type="csv_replay",
        ingestion_mode="persist",
        status="completed",
    )
    water_job = TelemetryIngestionJob(
        source_id=EXPECTED_SOURCE_ID,
        plant_id=EXPECTED_PLANT_ID,
        job_type="csv_replay",
        ingestion_mode="persist",
        status="completed",
    )
    db.add_all([p2011_job, water_job])
    db.flush()

    p2011_mp = db.get(MeterParameter, p2011_mp_dto.id)
    assert p2011_mp is not None
    p2011_s = _seed_sample_with_observation(
        db,
        job_id=p2011_job.id,
        source_id="SRC-PLANT2011-INFLUX-HIST",
        mp=p2011_mp,
        ts_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
        value=Decimal("500.000"),
        fingerprint="p2011-sentinel-1",
    )
    db.add(
        CumulativeRegisterInterval(
            meter_parameter_id=p2011_mp.id,
            previous_observation_id=None,
            current_observation_id=p2011_s.winning_observation_id,
            previous_sample_id=None,
            current_sample_id=p2011_s.id,
            ingestion_job_id=p2011_job.id,
            interval_start_utc=None,
            interval_end_utc=p2011_s.timestamp_utc,
            previous_value=None,
            current_value=Decimal("500.000"),
            consumption_delta=None,
            unit_code="kWh",
            calculation_status="no_baseline",
            diagnostic_code="FIRST_READING_NO_BASELINE",
            diagnostic_flags=["FIRST_READING_NO_BASELINE"],
            reset_applied=False,
            rollover_applied=False,
            reason="Plant 2011 baseline sentinel.",
        )
    )
    db.commit()

    water_mps = {
        mp.meter_id: mp
        for mp in db.scalars(
            select(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                MeterParameter.parameter_code == WATER_CUMULATIVE_PARAMETER_CODE,
            )
        ).all()
    }
    return water_mps, water_job.id


def test_normal_zero_baseline_gap_reset_unit_idempotency_and_plant2011_isolation() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            water_mps, water_job_id = _seed_plant2011_and_registered_water(db)
            base_ts = datetime(2026, 11, 24, 18, 30, tzinfo=timezone.utc)

            # Seed water_flow_rate samples on M01 as well to confirm it is NEVER derived into intervals
            flow_m01 = db.scalar(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "SIM-WTR-M01",
                    MeterParameter.parameter_code == "water_flow_rate",
                )
            )
            assert flow_m01 is not None
            for step in range(2):
                _seed_sample_with_observation(
                    db,
                    job_id=water_job_id,
                    source_id=EXPECTED_SOURCE_ID,
                    mp=flow_m01,
                    ts_utc=base_ts + timedelta(minutes=15 * step),
                    value=Decimal("4.000"),
                    fingerprint=f"flow-m01-{step}",
                )

            # M01: normal increments + zero increment + 1800s gap (>900s!) + reset + post-reset increment
            m01_points = [
                (0, Decimal("100.000")),     # no_baseline
                (15, Decimal("102.500")),    # computed +2.500 (900s)
                (30, Decimal("102.500")),    # computed 0.000 ZERO_INCREMENT (900s)
                (60, Decimal("108.000")),    # gap_computed +5.500 LONG_DATA_GAP (1800s > 900s; not masked by 3600s!)
                (75, Decimal("12.000")),     # unresolved NEGATIVE_DELTA_UNRESOLVED (meter reset)
                (90, Decimal("15.250")),     # computed +3.250 post-reset recovery
            ]
            for offset_min, val in m01_points:
                _seed_sample_with_observation(
                    db,
                    job_id=water_job_id,
                    source_id=EXPECTED_SOURCE_ID,
                    mp=water_mps["SIM-WTR-M01"],
                    ts_utc=base_ts + timedelta(minutes=offset_min),
                    value=val,
                    fingerprint=f"m01-{offset_min}",
                )

            # Seed 2 readings on each of M02..M06 (no_baseline + normal 900s increment)
            for mid in ("SIM-WTR-M02", "SIM-WTR-M03", "SIM-WTR-M04", "SIM-WTR-M05", "SIM-WTR-M06"):
                for step, val in ((0, Decimal("50.000")), (15, Decimal("51.250"))):
                    _seed_sample_with_observation(
                        db,
                        job_id=water_job_id,
                        source_id=EXPECTED_SOURCE_ID,
                        mp=water_mps[mid],
                        ts_utc=base_ts + timedelta(minutes=step),
                        value=val,
                        fingerprint=f"{mid}-{step}",
                    )
            db.commit()

            # 1. Dry-run evaluates all 16 intervals with max_gap_seconds=900 and writes zero rows
            dry = execute_synthetic_water_cumulative_derivation(
                db,
                mode="dry-run",
                require_postgres=False,
            )
            assert dry.max_gap_seconds == 900
            assert dry.unit_code == "KL"
            assert dry.water_intervals_total_before == 0
            assert dry.water_intervals_total_after == 0
            assert dry.flow_rate_intervals_after == 0
            assert dry.plant_2011_intervals_before == 1
            assert dry.plant_2011_intervals_after == 1
            assert dry.persistence_result.intervals_evaluated == 16
            assert dry.persistence_result.intervals_inserted == 16
            assert dry.persistence_result.status_counts == {
                "computed": 8,       # 3 on M01 + 5 across M02..M06
                "gap_computed": 1,   # 1800s gap on M01 flagged because 1800 > 900
                "no_baseline": 6,    # 1 per meter
                "unresolved": 1,     # meter reset on M01
            }

            # 2. Persist stores all 16 Water intervals atomically with KL units
            first = execute_synthetic_water_cumulative_derivation(
                db,
                mode="persist",
                confirm="DERIVE-SYNTHETIC-WATER-CUMULATIVE",
                require_postgres=False,
            )
            assert first.persisted_to_database is True
            assert first.water_intervals_total_after == 16
            assert first.traceable_fk_intervals_after == 16
            assert first.flow_rate_intervals_after == 0
            assert first.plant_2011_intervals_after == 1

            m01_intervals = list(
                db.scalars(
                    select(CumulativeRegisterInterval)
                    .where(CumulativeRegisterInterval.meter_parameter_id == water_mps["SIM-WTR-M01"].id)
                    .order_by(CumulativeRegisterInterval.interval_end_utc.asc())
                ).all()
            )
            assert [row.calculation_status for row in m01_intervals] == [
                "no_baseline",
                "computed",
                "computed",
                "gap_computed",
                "unresolved",
                "computed",
            ]
            assert m01_intervals[0].consumption_delta is None
            assert m01_intervals[1].consumption_delta == Decimal("2.50000000")
            assert m01_intervals[2].consumption_delta == Decimal("0.00000000")
            assert m01_intervals[2].diagnostic_code == "ZERO_INCREMENT"
            assert m01_intervals[3].consumption_delta == Decimal("5.50000000")
            assert m01_intervals[3].diagnostic_code == "LONG_DATA_GAP_SPAN"
            assert m01_intervals[4].consumption_delta is None
            assert m01_intervals[4].diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"
            assert m01_intervals[5].consumption_delta == Decimal("3.25000000")
            assert all(row.unit_code == "KL" for row in m01_intervals)

            # 3. Repeat persist is strictly idempotent
            before_ids = [row.id for row in m01_intervals]
            repeat = execute_synthetic_water_cumulative_derivation(
                db,
                mode="persist",
                confirm="DERIVE-SYNTHETIC-WATER-CUMULATIVE",
                require_postgres=False,
            )
            assert repeat.persistence_result.intervals_inserted == 0
            assert repeat.persistence_result.intervals_updated == 0
            assert repeat.persistence_result.intervals_unchanged == 16
            assert repeat.water_intervals_total_after == 16
            assert repeat.plant_2011_intervals_after == 1
            after_ids = [
                row.id
                for row in db.scalars(
                    select(CumulativeRegisterInterval)
                    .where(CumulativeRegisterInterval.meter_parameter_id == water_mps["SIM-WTR-M01"].id)
                    .order_by(CumulativeRegisterInterval.interval_end_utc.asc())
                ).all()
            ]
            assert after_ids == before_ids
    finally:
        engine.dispose()


def test_rejects_non_900_gap_policy_and_cli_confirm_guard() -> None:
    parser = build_arg_parser()
    args = parser.parse_args([])
    assert args.mode == "dry-run"
    assert args.confirm is None

    with pytest.raises(SystemExit) as exc_info:
        cli_main(["--mode", "persist"])
    assert exc_info.value.code == 2

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            with pytest.raises(
                WaterCumulativeDerivationPreflightError,
                match=f"max_gap_seconds={EXPECTED_CADENCE_SECONDS}",
            ):
                execute_synthetic_water_cumulative_derivation(
                    db,
                    mode="dry-run",
                    policy=CumulativeDeltaPolicy(max_gap_seconds=3600),
                    require_postgres=False,
                )
    finally:
        engine.dispose()
