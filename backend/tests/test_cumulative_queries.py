"""Focused service-layer tests for Step E1 single-meter cumulative consumption queries."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from uuid import uuid4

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
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.models.telemetry_persistence import compute_observation_fingerprint
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.telemetry_ingestion import ProviderRawTelemetryRecord
from app.schemas.telemetry_persistence import TelemetryJobMetadata
from app.services.cumulative_persistence import sync_cumulative_intervals_for_meter_parameter
import app.services.cumulative_queries as cumulative_queries_module
from app.services.cumulative_queries import (
    get_cumulative_intervals,
    get_meter_period_consumption,
    get_multi_meter_period_consumption,
)
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batch


def _sqlite_fk_engine() -> Engine:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def _utc(year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def _seed_cumulative_query_fixture(
    db: Session,
    *,
    expected_interval_seconds: int | None = None,
    boundary_tolerance_seconds: int | None = None,
    reset_policy: str = "flag_unavailable",
) -> dict[str, int]:
    kwh = EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy")
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    energy_param = MeasurementParameter(
        parameter_code="energy_consumption",
        display_name="Energy Consumption",
        utility_type="electricity",
        default_unit_code="kWh",
        value_semantics="cumulative_register",
        is_active=True,
    )
    ap_param = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        is_active=True,
    )
    plant_2011 = Plant(
        plant_id="2011",
        plant_code="2011",
        plant_name="Plant 2011",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    plant_9999 = Plant(
        plant_id="9999",
        plant_code="9999",
        plant_name="Other Plant",
        timezone="UTC",
        is_active=True,
    )
    src = TelemetrySource(
        source_id="SRC-PLANT2011-INFLUX-HIST",
        source_name="Plant 2011 Historical InfluxDB Simulator",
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
    m99 = Meter(
        meter_id="99",
        plant_id="9999",
        meter_name="External_Meter",
        utility_type="electricity",
        scope_type="area",
        include_in_plant_total=False,
    )
    db.add_all([kwh, kw, energy_param, ap_param, plant_2011, plant_9999, src, m2, m22, m99])
    db.flush()

    mp_energy = MeterParameter(
        meter_id="2",
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
        reset_policy=reset_policy,
        expected_interval_seconds=expected_interval_seconds,
        boundary_tolerance_seconds=boundary_tolerance_seconds,
        dedup_policy="latest_wins",
        is_active=True,
    )
    mp_ap = MeterParameter(
        meter_id="2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        is_active=True,
    )
    db.add_all([mp_energy, mp_ap])
    db.flush()

    db.add(
        MeterParameterMapping(
            meter_parameter_id=mp_energy.id,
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
    )
    db.commit()
    return {"mp_energy_id": mp_energy.id, "mp_ap_id": mp_ap.id}


def _ingest_points(
    db: Session,
    *,
    mp_id: int,
    points: list[tuple[datetime, object, str | None]],
    max_gap_seconds: int = 3600,
    source_id: str = "SRC-PLANT2011-INFLUX-HIST",
    plant_id: str = "2011",
    source_measurement: str = "ENERGY_DATA/2011",
    source_field: str = "EnergyConsumption",
    raw_unit_code: str = "kWh",
) -> int:
    raw = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_id,
            source_id=source_id,
            timestamp=ts,
            raw_value=val,
            source_measurement=source_measurement,
            source_field=source_field,
            raw_unit_code=raw_unit_code,
            source_quality_status=q_status,  # type: ignore[arg-type]
            external_record_id=f"{mp_id}-{ts.isoformat()}-{idx}",
        )
        for idx, (ts, val, q_status) in enumerate(points)
    ]
    processed = process_raw_telemetry_batch(db, raw)
    job = persist_telemetry_batch(
        db,
        metadata=TelemetryJobMetadata(
            source_id=source_id,
            plant_id=plant_id,
            job_type="manual_batch",
        ),
        processing_result=processed,
        raw_records=raw,
        persist_cumulative_intervals=True,
        cumulative_policy=CumulativeDeltaPolicy(max_gap_seconds=max_gap_seconds),
    )
    return job.job_id


def test_exact_ist_boundaries_timezone_conversion_and_zero_increments() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_id = ids["mp_energy_id"]

        # IST 2026-12-20 00:00+05:30 == 2026-12-19 18:30Z
        # IST 2026-12-21 00:00+05:30 == 2026-12-20 18:30Z
        # Use zero increment between 18:30Z Dec 19 and 18:30Z Dec 20 (all zero usage)
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 19, 18, 30), "500.0", None),
                (_utc(2026, 12, 20, 6, 30), "500.0", None),
                (_utc(2026, 12, 20, 18, 30), "500.0", None),
                (_utc(2026, 12, 21, 18, 30), "542.25", None),
            ],
            max_gap_seconds=43200,
        )

        # Strict yesterday (reference 2026-12-21 -> 2026-12-20 IST) has exact 0.00000000 consumption
        res_zero = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_zero.status == "complete"
        assert res_zero.consumption_kwh == Decimal("0.00000000")
        assert res_zero.coverage_ratio == Decimal("1.0000")
        assert res_zero.requested_start_utc == _utc(2026, 12, 19, 18, 30)
        assert res_zero.requested_end_utc == _utc(2026, 12, 20, 18, 30)
        assert res_zero.requested_start_local.isoformat() == "2026-12-20T00:00:00+05:30"
        assert res_zero.requested_end_local.isoformat() == "2026-12-21T00:00:00+05:30"
        assert res_zero.cadence_status == "configured"
        assert res_zero.is_continuous_verified is True
        assert res_zero.starting_sample_id is not None
        assert res_zero.ending_sample_id is not None
        assert res_zero.starting_observation_id is not None
        assert res_zero.ending_observation_id is not None
        assert len(res_zero.ingestion_job_ids) == 1

        # Strict today (reference 2026-12-21 -> 2026-12-21 IST) == +42.25000000 kWh
        res_today = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="today",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_today.status == "complete"
        assert res_today.consumption_kwh == Decimal("42.25000000")

        # Calendar month IST conversion (previous_month relative to 2027-01-05 -> Dec 1..Jan 1 IST)
        res_prev_month = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="previous_month",
            boundary_mode="observed_span",
            reference_date_local=date(2027, 1, 5),
        )
        assert res_prev_month.requested_start_utc == _utc(2026, 11, 30, 18, 30)
        assert res_prev_month.requested_end_utc == _utc(2026, 12, 31, 18, 30)
        assert res_prev_month.status == "partial"
        assert res_prev_month.consumption_kwh == Decimal("42.25000000")
        assert res_prev_month.coverage_ratio < Decimal("1.0000")


def test_strict_missing_boundaries_observed_span_partial_506s_and_long_gap() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=None)
        mp_id = ids["mp_energy_id"]

        # Mirrors Plant 2011 :00Z (:30 IST) data with a 5h gap + trailing 506s partial slice
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 20, 8, 0), "1000.0", None),
                (_utc(2026, 12, 20, 9, 0), "1010.0", None),
                (_utc(2026, 12, 20, 14, 0), "1060.0", None),  # 5h long gap
                (_utc(2026, 12, 20, 15, 0), "1075.0", None),
                (_utc(2026, 12, 20, 15, 8, 26), "1077.5", None),  # 506s non-uniform slice
            ],
            max_gap_seconds=3600,
        )

        # Strict mode rejects missing midnight IST boundaries
        res_strict = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_strict.status == "unavailable"
        assert res_strict.consumption_kwh is None
        assert res_strict.diagnostic_code == "MISSING_BOUNDARY_READINGS"
        assert "EXPECTED_INTERVAL_UNCONFIGURED" in res_strict.quality_warnings

        # Observed-span returns explicit partial status, long-gap warning, and 506s non-uniform warning
        res_obs = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="yesterday",
            boundary_mode="observed_span",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_obs.status == "partial"
        assert res_obs.consumption_kwh == Decimal("77.50000000")
        assert res_obs.covered_seconds == 25706
        assert res_obs.expected_seconds == 86400
        assert res_obs.coverage_ratio == Decimal("0.2975")
        assert res_obs.cadence_status == "unconfigured"
        assert res_obs.has_gap_intervals is True
        assert res_obs.gap_interval_count == 1
        assert res_obs.gap_seconds_total == 18000
        assert res_obs.is_continuous_verified is False
        assert "EXPECTED_INTERVAL_UNCONFIGURED" in res_obs.quality_warnings
        assert "NON_UNIFORM_INTERVAL_DURATION" in res_obs.quality_warnings
        assert "PARTIAL_PERIOD_COVERAGE" in res_obs.quality_warnings
        assert "PERIOD_CONTAINS_COMMUNICATION_GAPS" in res_obs.quality_warnings

        # Custom range with exact inner endpoints (08:00 -> 09:00) is complete except long-gap doesn't fall inside
        res_custom = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="strict",
            start_time_utc=_utc(2026, 12, 20, 8, 0),
            end_time_utc=_utc(2026, 12, 20, 9, 0),
        )
        assert res_custom.status == "complete"
        assert res_custom.consumption_kwh == Decimal("10.00000000")
        assert res_custom.is_continuous_verified is True

        # Custom range covering only the first reading (no_baseline only) -> insufficient observations
        res_single = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="observed_span",
            start_time_utc=_utc(2026, 12, 20, 7, 30),
            end_time_utc=_utc(2026, 12, 20, 8, 30),
        )
        assert res_single.status == "unavailable"
        assert res_single.consumption_kwh is None
        assert res_single.diagnostic_code == "INSUFFICIENT_OBSERVATIONS"


def test_negative_unknown_rollover_and_invalid_intermediate_samples() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_id = ids["mp_energy_id"]

        # 08:00 (200) -> 09:00 (invalid) -> 10:00 (230) -> 11:00 (5.0 negative unresolved drop)
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 20, 8, 0), "200.0", None),
                (_utc(2026, 12, 20, 9, 0), "215.0", "invalid"),
                (_utc(2026, 12, 20, 10, 0), "230.0", None),
                (_utc(2026, 12, 20, 11, 0), "5.0", None),
            ],
        )

        # Window [08:00, 10:00] skips invalid 09:00 -> MUST downgrade to partial (never complete!)
        res_skipped = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="strict",
            start_time_utc=_utc(2026, 12, 20, 8, 0),
            end_time_utc=_utc(2026, 12, 20, 10, 0),
        )
        assert res_skipped.status == "partial"
        assert res_skipped.consumption_kwh == Decimal("30.00000000")
        assert res_skipped.has_intermediate_invalid_skipped is True
        assert res_skipped.skipped_invalid_sample_count == 1
        assert res_skipped.unverified_skipped_seconds == 7200
        assert res_skipped.is_continuous_verified is False
        assert "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in res_skipped.quality_warnings

        # Window including 11:00 negative jump -> unavailable (fail closed!)
        res_neg = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="strict",
            start_time_utc=_utc(2026, 12, 20, 10, 0),
            end_time_utc=_utc(2026, 12, 20, 11, 0),
        )
        assert res_neg.status == "unavailable"
        assert res_neg.consumption_kwh is None
        assert res_neg.diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"

        # Inject synthetic rollover row at 12:00 to confirm Step E rejects rollovers as unavailable
        sample_12 = NormalizedSampleModel(
            meter_parameter_id=mp_id,
            timestamp_utc=_utc(2026, 12, 20, 12, 0),
            raw_value=Decimal("20.0"),
            raw_unit_code="kWh",
            normalized_value=Decimal("20.0"),
            target_unit_code="kWh",
            winning_observation_id=1,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            last_job_id=1,
            quality_status="valid",
            resolution_status="canonical_selected",
            is_conflicted=False,
            is_usable_for_official_kpi=True,
            validation_flags=[],
        )
        db.add(sample_12)
        db.flush()
        db.add(
            CumulativeRegisterInterval(
                meter_parameter_id=mp_id,
                previous_sample_id=1,
                current_sample_id=sample_12.id,
                interval_start_utc=_utc(2026, 12, 20, 11, 0),
                interval_end_utc=_utc(2026, 12, 20, 12, 0),
                previous_value=Decimal("5.0"),
                current_value=Decimal("20.0"),
                consumption_delta=Decimal("1015.0"),
                unit_code="kWh",
                calculation_status="rollover_computed",
                diagnostic_code="ROLLOVER_WRAP_APPLIED",
                diagnostic_flags=[],
                rollover_applied=True,
                reason="Synthetic rollover row.",
            )
        )
        db.commit()

        res_rollover = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="strict",
            start_time_utc=_utc(2026, 12, 20, 11, 0),
            end_time_utc=_utc(2026, 12, 20, 12, 0),
        )
        assert res_rollover.status == "unavailable"
        assert res_rollover.consumption_kwh is None
        assert res_rollover.diagnostic_code == "UNKNOWN_RESET_OR_ROLLOVER"


def test_overlapping_intervals_reference_dates_and_validation_guards() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_id = ids["mp_energy_id"]

        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 20, 8, 0), "100.0", None),
                (_utc(2026, 12, 20, 9, 0), "110.0", None),
                (_utc(2026, 12, 20, 10, 0), "125.0", None),
            ],
        )

        # Historical preset without reference_date_local MUST fail unless use_live_clock=True
        with pytest.raises(MasterDataValidationError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="today",
            )

        with pytest.raises(MasterDataValidationError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
                use_live_clock=True,
            )

        # Live clock path runs without validation error (returns unavailable on Dec 20 data)
        res_live = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="current_month",
            use_live_clock=True,
        )
        assert res_live.period_anchor_source == "live_clock"

        # Invalid combinations
        with pytest.raises(MasterDataNotFoundError):
            get_meter_period_consumption(
                db,
                plant_id="MISSING",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
            )
        with pytest.raises(MasterDataNotFoundError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="1",
                parameter_code="energy_consumption",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
            )
        # Registered Meter 22 has no energy_consumption MeterParameter
        with pytest.raises(MasterDataNotFoundError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="22",
                parameter_code="energy_consumption",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
            )
        # Cross-plant meter mismatch
        with pytest.raises(MasterDataValidationError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="99",
                parameter_code="energy_consumption",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
            )
        # Non-cumulative parameter rejected
        with pytest.raises(MasterDataValidationError):
            get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id="2",
                parameter_code="active_power",
                period_type="today",
                reference_date_local=date(2026, 12, 20),
            )

        # Corrupt 10:00 interval start to overlap [08:00, 10:00] with [08:00, 09:00]
        row_10 = db.execute(
            select(CumulativeRegisterInterval).where(
                CumulativeRegisterInterval.interval_end_utc == _utc(2026, 12, 20, 10, 0)
            )
        ).scalar_one()
        row_10.interval_start_utc = _utc(2026, 12, 20, 8, 0)
        db.commit()

        res_overlap = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            period_type="custom",
            boundary_mode="strict",
            start_time_utc=_utc(2026, 12, 20, 8, 0),
            end_time_utc=_utc(2026, 12, 20, 10, 0),
        )
        assert res_overlap.status == "unavailable"
        assert res_overlap.consumption_kwh is None
        assert res_overlap.diagnostic_code == "INTERVAL_CHAIN_INCONSISTENT"


@contextmanager
def _postgres_temp_scope():
    test_url = os.getenv("TEST_POSTGRES_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRES_URL is not configured for PostgreSQL cumulative query test.")
    url = make_url(test_url)
    if url.database == "utility_dashboard_test":
        pytest.skip("Refusing to write ephemeral fixture into utility_dashboard_test.")
    engine = create_engine(test_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


def test_postgres_cumulative_period_consumption_query_when_configured() -> None:
    with _postgres_temp_scope() as engine:
        Base.metadata.create_all(engine)
        suffix = uuid4().hex[:8]
        pid = f"P-{suffix}"
        mid = f"M-{suffix}"
        sid = f"S-{suffix}"
        created_mp_id: int | None = None
        with Session(engine) as db:
            db.merge(EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy"))
            db.merge(
                MeasurementParameter(
                    parameter_code="energy_consumption",
                    display_name="Energy Consumption",
                    utility_type="electricity",
                    default_unit_code="kWh",
                    value_semantics="cumulative_register",
                    is_active=True,
                )
            )
            db.add(Plant(plant_id=pid, plant_name="PG Test Plant", timezone="Asia/Kolkata", is_active=True))
            db.add(TelemetrySource(source_id=sid, source_name="PG Src", source_type="manual", default_timezone="UTC", is_active=True))
            db.add(Meter(meter_id=mid, plant_id=pid, meter_name="PG Meter", utility_type="electricity", scope_type="area", include_in_plant_total=False))
            db.flush()
            mp = MeterParameter(
                meter_id=mid,
                parameter_code="energy_consumption",
                target_unit_code="kWh",
                reading_mode="cumulative_register",
                reset_policy="flag_unavailable",
                expected_interval_seconds=3600,
                is_active=True,
            )
            db.add(mp)
            db.flush()
            created_mp_id = mp.id
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=mp.id,
                    source_id=sid,
                    source_measurement="ENERGY_DATA/TEST",
                    source_field="EnergyConsumption",
                    source_data_type="float",
                    source_unit_code="kWh",
                    conversion_factor=Decimal("1"),
                    conversion_offset=Decimal("0"),
                    priority=1,
                    mapping_status="verified",
                    is_active=True,
                )
            )
            db.commit()

            raw = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp.id,
                    source_id=sid,
                    timestamp=_utc(2026, 12, 19, 18, 30),
                    raw_value="100.0",
                    source_measurement="ENERGY_DATA/TEST",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp.id,
                    source_id=sid,
                    timestamp=_utc(2026, 12, 20, 18, 30),
                    raw_value="145.5",
                    source_measurement="ENERGY_DATA/TEST",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=sid, plant_id=pid, job_type="manual_batch"),
                processing_result=process_raw_telemetry_batch(db, raw),
                raw_records=raw,
                persist_cumulative_intervals=True,
            )

            try:
                res = get_meter_period_consumption(
                    db,
                    plant_id=pid,
                    meter_id=mid,
                    parameter_code="energy_consumption",
                    period_type="yesterday",
                    boundary_mode="strict",
                    reference_date_local=date(2026, 12, 21),
                )
                assert res.status == "complete"
                assert res.consumption_kwh == Decimal("45.50000000")

                multi_res = get_multi_meter_period_consumption(
                    db,
                    plant_id=pid,
                    parameter_code="energy_consumption",
                    meter_ids=[mid],
                    period_type="yesterday",
                    boundary_mode="strict",
                    reference_date_local=date(2026, 12, 21),
                )
                assert multi_res.plant_total_kwh is None
                assert multi_res.plant_total_status == "blocked_pending_sld"
                assert multi_res.selected_meters_total_status == "complete"
                assert multi_res.selected_meters_total_kwh == Decimal("45.50000000")
                assert len(multi_res.meters) == 1

                ledger_res = get_cumulative_intervals(
                    db,
                    plant_id=pid,
                    meter_id=mid,
                    parameter_code="energy_consumption",
                    start_time_utc=_utc(2026, 12, 19, 0, 0),
                    end_time_utc=_utc(2026, 12, 21, 0, 0),
                    standard_intervals_only=True,
                    limit=10,
                )
                assert ledger_res.returned_count == 0
                assert ledger_res.cadence_status == "configured"
                assert ledger_res.standard_interval_filtering_supported is True
            finally:
                if created_mp_id is not None:
                    db.execute(text("DELETE FROM cumulative_register_intervals WHERE meter_parameter_id = :mp"), {"mp": created_mp_id})
                    db.execute(text("DELETE FROM normalized_telemetry_samples WHERE meter_parameter_id = :mp"), {"mp": created_mp_id})
                    db.execute(text("DELETE FROM telemetry_source_observations WHERE meter_parameter_id = :mp"), {"mp": created_mp_id})
                    db.execute(text("DELETE FROM meter_parameter_mappings WHERE meter_parameter_id = :mp"), {"mp": created_mp_id})
                    db.execute(text("DELETE FROM meter_parameters WHERE id = :mp"), {"mp": created_mp_id})
                    db.execute(text("DELETE FROM telemetry_ingestion_jobs WHERE plant_id = :pid"), {"pid": pid})
                    db.execute(text("DELETE FROM meters WHERE meter_id = :mid"), {"mid": mid})
                    db.execute(text("DELETE FROM telemetry_sources WHERE source_id = :sid"), {"sid": sid})
                    db.execute(text("DELETE FROM plants WHERE plant_id = :pid"), {"pid": pid})
                    db.commit()


def _add_meter_with_energy(
    db: Session,
    *,
    meter_id: str,
    meter_name: str,
    plant_id: str = "2011",
    expected_interval_seconds: int | None = 3600,
    is_active: bool = True,
) -> int:
    db.add(
        Meter(
            meter_id=meter_id,
            plant_id=plant_id,
            meter_name=meter_name,
            utility_type="electricity",
            scope_type="area",
            include_in_plant_total=False,
            is_active=True,
        )
    )
    mp = MeterParameter(
        meter_id=meter_id,
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
        reset_policy="flag_unavailable",
        expected_interval_seconds=expected_interval_seconds,
        dedup_policy="latest_wins",
        is_active=is_active,
    )
    db.add(mp)
    db.flush()
    db.add(
        MeterParameterMapping(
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
    )
    return mp.id


def test_multi_meter_validation_aggregation_mixed_outcomes_and_parity() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_2 = ids["mp_energy_id"]
        # Meter 3: gap + 506s non-uniform unconfigured meter (mirrors Meter 24 behavior)
        mp_3 = _add_meter_with_energy(
            db,
            meter_id="3",
            meter_name="Gap_Meter_3",
            expected_interval_seconds=None,
        )
        # Meter 4: complete + partial/skipped-invalid meter
        mp_4 = _add_meter_with_energy(
            db,
            meter_id="4",
            meter_name="Partial_Meter_4",
            expected_interval_seconds=3600,
        )
        # Meter 5: negative unresolved failure inside window
        mp_5 = _add_meter_with_energy(
            db,
            meter_id="5",
            meter_name="Broken_Meter_5",
            expected_interval_seconds=3600,
        )
        db.commit()

        # Meter 2: strict clean IST day [Dec 19 18:30Z, Dec 20 18:30Z] -> +120 kWh
        _ingest_points(
            db,
            mp_id=mp_2,
            points=[
                (_utc(2026, 12, 19, 18, 30), "1000.0", None),
                (_utc(2026, 12, 20, 18, 30), "1120.0", None),
            ],
            max_gap_seconds=90000,
        )
        # Meter 3: full [18:30Z..18:30Z] with 10h gap + 3600s + 506s slice -> complete with gaps & mixed cadence!
        _ingest_points(
            db,
            mp_id=mp_3,
            points=[
                (_utc(2026, 12, 19, 18, 30), "200.0", None),
                (_utc(2026, 12, 20, 4, 30), "230.0", None),  # gap
                (_utc(2026, 12, 20, 17, 21, 34), "245.0", None),  # gap
                (_utc(2026, 12, 20, 18, 21, 34), "250.0", None),  # 3600s computed
                (_utc(2026, 12, 20, 18, 30), "255.0", None),  # 506s computed
            ],
            max_gap_seconds=3600,
        )
        # Meter 4: [18:30Z..18:30Z] with skipped invalid intermediate sample -> partial +60 kWh
        _ingest_points(
            db,
            mp_id=mp_4,
            points=[
                (_utc(2026, 12, 19, 18, 30), "500.0", None),
                (_utc(2026, 12, 20, 6, 30), "530.0", "invalid"),
                (_utc(2026, 12, 20, 18, 30), "560.0", None),
            ],
            max_gap_seconds=90000,
        )
        # Meter 5: negative unresolved jump -> unavailable
        _ingest_points(
            db,
            mp_id=mp_5,
            points=[
                (_utc(2026, 12, 19, 18, 30), "800.0", None),
                (_utc(2026, 12, 20, 10, 0), "10.0", None),
                (_utc(2026, 12, 20, 18, 30), "850.0", None),
            ],
            max_gap_seconds=90000,
        )

        # Request-level validation guards
        with pytest.raises(MasterDataValidationError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=None,
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        with pytest.raises(MasterDataValidationError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=[],
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        with pytest.raises(MasterDataValidationError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2", "   "],
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        with pytest.raises(MasterDataValidationError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=[f"M{i}" for i in range(201)],
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        # Unknown / excluded Meter 1 alone or mixed -> 404
        with pytest.raises(MasterDataNotFoundError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2", "1"],
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        # Cross-plant -> 422
        with pytest.raises(MasterDataValidationError):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2", "99"],
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
            )
        # Mixed unknown + cross-plant -> deterministic 404 precedence regardless of order
        for mixed in (["1", "99"], ["99", "1"]):
            with pytest.raises(MasterDataNotFoundError):
                get_multi_meter_period_consumption(
                    db,
                    plant_id="2011",
                    parameter_code="energy_consumption",
                    meter_ids=mixed,
                    period_type="yesterday",
                    reference_date_local=date(2026, 12, 21),
                )

        # 1. Duplicate trimming & dedup + pure gap-free complete meter
        res_clean = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=[" 2 ", "2"],
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_clean.requested_meter_ids == ["2"]
        assert res_clean.plant_total_kwh is None
        assert res_clean.plant_total_status == "blocked_pending_sld"
        assert res_clean.selected_meters_hierarchy_verified is False
        assert res_clean.selected_meters_total_status == "complete"
        assert res_clean.selected_meters_total_kwh == Decimal("120.00000000")
        assert res_clean.selected_meters_is_continuous_verified is True
        assert "UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION" in res_clean.selected_meters_quality_warnings

        # 2. Complete + gap meter -> complete boundary total, BUT is_continuous_verified=False + gap warning
        res_gap = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=["3", "2"],
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_gap.requested_meter_ids == ["2", "3"]
        assert res_gap.selected_meters_total_status == "complete"
        assert res_gap.selected_meters_total_kwh == Decimal("175.00000000")
        assert res_gap.selected_meters_is_continuous_verified is False
        assert res_gap.selected_meters_has_gap_intervals is True
        assert "PERIOD_CONTAINS_COMMUNICATION_GAPS" in res_gap.selected_meters_quality_warnings
        assert "NON_UNIFORM_INTERVAL_DURATION" in res_gap.selected_meters_quality_warnings
        assert "EXPECTED_INTERVAL_UNCONFIGURED" in res_gap.selected_meters_quality_warnings

        # 3. Complete + partial (invalid skipped) -> combined status MUST be partial (never complete!)
        res_partial = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=["2", "4"],
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_partial.selected_meters_total_status == "partial"
        assert res_partial.selected_meters_total_kwh == Decimal("180.00000000")
        assert res_partial.selected_meters_is_continuous_verified is False
        assert res_partial.complete_count == 1
        assert res_partial.partial_count == 1
        assert res_partial.unavailable_count == 0
        assert "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in res_partial.selected_meters_quality_warnings

        # 4. Mixed healthy + Meter 22 (unconfigured) + Meter 5 (broken) -> unavailable total, healthy items preserved
        res_mixed = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=["2", "22", "4", "5"],
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert res_mixed.plant_total_kwh is None
        assert res_mixed.plant_total_status == "blocked_pending_sld"
        assert res_mixed.selected_meters_total_kwh is None
        assert res_mixed.selected_meters_total_status == "unavailable"
        assert res_mixed.selected_meters_is_continuous_verified is False
        assert res_mixed.complete_count == 1
        assert res_mixed.partial_count == 1
        assert res_mixed.unavailable_count == 2
        by_mid = {item.meter_id: item for item in res_mixed.meters}
        assert by_mid["22"].status == "unavailable"
        assert by_mid["22"].diagnostic_code == "METER_PARAMETER_NOT_CONFIGURED"
        assert by_mid["5"].status == "unavailable"
        assert by_mid["5"].diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"

        # 5. Parity check: multi-meter items match single-meter service calls identically
        gap_by_mid = {item.meter_id: item for item in res_gap.meters}
        all_multi_items = {**by_mid, **gap_by_mid}
        for check_mid in ("2", "3", "4", "5"):
            single = get_meter_period_consumption(
                db,
                plant_id="2011",
                meter_id=check_mid,
                parameter_code="energy_consumption",
                period_type="yesterday",
                boundary_mode="strict",
                reference_date_local=date(2026, 12, 21),
            )
            multi_item = all_multi_items[check_mid]
            for field_name in type(multi_item).model_fields:
                assert getattr(multi_item, field_name) == getattr(single, field_name)


@pytest.mark.parametrize("meter_count", [1, 10, 100, 200])
def test_multi_meter_constant_query_count_across_meter_scales(meter_count: int) -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_ids = [ids["mp_energy_id"]]
        for idx in range(2, meter_count + 1):
            mid = f"M{idx:03d}"
            mp_ids.append(_add_meter_with_energy(db, meter_id=mid, meter_name=f"Meter_{idx}"))
        db.commit()

        # Persist 1 interval per meter across all seeded meters
        raw_all: list[ProviderRawTelemetryRecord] = []
        for idx, mp_id in enumerate(mp_ids):
            raw_all.append(
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    timestamp=_utc(2026, 12, 19, 18, 30),
                    raw_value=Decimal("100.0") + Decimal(idx),
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                    external_record_id=f"s-{mp_id}",
                )
            )
            raw_all.append(
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    timestamp=_utc(2026, 12, 20, 18, 30),
                    raw_value=Decimal("115.0") + Decimal(idx),
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                    external_record_id=f"e-{mp_id}",
                )
            )
        persist_telemetry_batch(
            db,
            metadata=TelemetryJobMetadata(
                source_id="SRC-PLANT2011-INFLUX-HIST",
                plant_id="2011",
                job_type="manual_batch",
            ),
            processing_result=process_raw_telemetry_batch(db, raw_all),
            raw_records=raw_all,
            persist_cumulative_intervals=True,
            cumulative_policy=CumulativeDeltaPolicy(max_gap_seconds=90000),
        )
        db.commit()

        target_ids = ["2"] + [f"M{idx:03d}" for idx in range(2, meter_count + 1)]
        sql_statements: list[str] = []

        @event.listens_for(engine, "before_cursor_execute")
        def _record_sql(_conn, _cursor, statement, _params, _context, _many) -> None:
            sql_statements.append(statement)

        # Strict mode: constant O(1) queries (<= 7 SQL SELECTs)
        res_strict = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=target_ids,
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        strict_query_count = len(sql_statements)
        assert strict_query_count <= 7
        assert res_strict.requested_meter_count == meter_count
        assert res_strict.complete_count == meter_count
        assert res_strict.selected_meters_total_kwh == Decimal("15.00000000") * meter_count

        # Observed-span mode: constant O(1) queries (<= 8 SQL SELECTs)
        sql_statements.clear()
        res_obs = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="energy_consumption",
            meter_ids=target_ids,
            period_type="yesterday",
            boundary_mode="observed_span",
            reference_date_local=date(2026, 12, 21),
        )
        obs_query_count = len(sql_statements)
        assert obs_query_count <= 8
        assert res_obs.requested_meter_count == meter_count
        assert res_obs.selected_meters_total_kwh == Decimal("15.00000000") * meter_count
        event.remove(engine, "before_cursor_execute", _record_sql)


def test_multi_meter_interval_scan_budget_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_id = ids["mp_energy_id"]
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 19, 18, 30), "100.0", None),
                (_utc(2026, 12, 20, 0, 30), "110.0", None),
                (_utc(2026, 12, 20, 6, 30), "120.0", None),
                (_utc(2026, 12, 20, 18, 30), "130.0", None),
            ],
            max_gap_seconds=90000,
        )
        monkeypatch.setattr(cumulative_queries_module, "MAX_MULTI_METER_INTERVAL_SCAN_ROWS", 2)
        with pytest.raises(MasterDataValidationError, match="maximum interval scan limit"):
            get_multi_meter_period_consumption(
                db,
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2"],
                period_type="yesterday",
                boundary_mode="strict",
                reference_date_local=date(2026, 12, 21),
            )


def test_cumulative_interval_ledger_classifications_cadence_and_traceability() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        # 1. Unconfigured cadence (NULL expected_interval_seconds): 506s + 3600s + long gap + no_baseline + unresolved
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=None)
        mp_id = ids["mp_energy_id"]
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 20, 8, 0), "1000.0", None),
                (_utc(2026, 12, 20, 9, 0), "1010.0", None),
                (_utc(2026, 12, 20, 14, 0), "1060.0", None),  # 5h gap
                (_utc(2026, 12, 20, 14, 8, 26), "1065.0", None),  # 506s non-uniform
                (_utc(2026, 12, 20, 15, 0), "5.0", None),  # negative unresolved
            ],
            max_gap_seconds=3600,
        )

        # standard_intervals_only=True MUST reject unconfigured cadence explicitly (never 0 matches!)
        with pytest.raises(MasterDataValidationError, match="EXPECTED_INTERVAL_UNCONFIGURED"):
            get_cumulative_intervals(
                db,
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                start_time_utc=_utc(2026, 12, 20, 0, 0),
                end_time_utc=_utc(2026, 12, 21, 0, 0),
                standard_intervals_only=True,
            )

        res_unconf = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
            standard_intervals_only=False,
        )
        assert res_unconf.cadence_status == "unconfigured"
        assert res_unconf.standard_interval_filtering_supported is False
        assert res_unconf.peak_standard_interval_delta is None
        assert res_unconf.observed_durations_seconds == [506, 3094, 3600, 18000]
        assert "EXPECTED_INTERVAL_UNCONFIGURED" in res_unconf.quality_warnings
        assert "NON_UNIFORM_INTERVAL_DURATION" in res_unconf.quality_warnings
        assert "PERIOD_CONTAINS_COMMUNICATION_GAPS" in res_unconf.quality_warnings
        classes = [i.interval_classification for i in res_unconf.intervals]
        assert classes == [
            "no_baseline",
            "duration_unverified",
            "long_gap",
            "duration_unverified",
            "unresolved",
        ]
        # Verify 5 FK traceability fields on computed row
        comp_item = res_unconf.intervals[1]
        assert comp_item.is_usable_for_period_total is True
        assert comp_item.is_usable_for_rate_kpi is False
        assert comp_item.previous_sample_id is not None
        assert comp_item.current_sample_id is not None
        assert comp_item.previous_observation_id is not None
        assert comp_item.current_observation_id is not None
        assert comp_item.ingestion_job_id is not None

        # 2. Configured cadence (3600s) separates standard vs partial_short vs extended_span
        mp_conf = _add_meter_with_energy(
            db,
            meter_id="10",
            meter_name="Conf_Meter",
            expected_interval_seconds=3600,
        )
        db.commit()
        _ingest_points(
            db,
            mp_id=mp_conf,
            points=[
                (_utc(2026, 12, 20, 8, 0), "100.0", None),
                (_utc(2026, 12, 20, 9, 0), "125.0", None),  # standard 3600s (+25)
                (_utc(2026, 12, 20, 9, 8, 26), "129.0", None),  # partial_short 506s (+4)
                (_utc(2026, 12, 20, 11, 8, 26), "169.0", None),  # extended_span 7200s (+40)
            ],
            max_gap_seconds=10000,
        )
        res_conf = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="10",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
        )
        assert res_conf.cadence_status == "configured"
        assert res_conf.standard_interval_filtering_supported is True
        assert [i.interval_classification for i in res_conf.intervals] == [
            "no_baseline",
            "standard",
            "partial_short",
            "extended_span",
        ]
        assert res_conf.peak_standard_interval_delta == Decimal("25.00000000")
        assert res_conf.peak_standard_interval_end_utc == _utc(2026, 12, 20, 9, 0)

        res_std_only = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="10",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
            standard_intervals_only=True,
        )
        assert res_std_only.returned_count == 1
        assert res_std_only.intervals[0].interval_classification == "standard"
        assert res_std_only.intervals[0].consumption_delta == Decimal("25.00000000")

        # Empty or invalid calculation_statuses -> 422
        with pytest.raises(MasterDataValidationError):
            get_cumulative_intervals(
                db,
                plant_id="2011",
                meter_id="10",
                parameter_code="energy_consumption",
                start_time_utc=_utc(2026, 12, 20, 0, 0),
                end_time_utc=_utc(2026, 12, 21, 0, 0),
                calculation_statuses=[],
            )


def test_cumulative_interval_ledger_keyset_pagination_and_concurrent_inserts() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        ids = _seed_cumulative_query_fixture(db, expected_interval_seconds=3600)
        mp_id = ids["mp_energy_id"]
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[
                (_utc(2026, 12, 20, 8, 0), "100.0", None),
                (_utc(2026, 12, 20, 9, 0), "110.0", None),
                (_utc(2026, 12, 20, 10, 0), "120.0", None),
                (_utc(2026, 12, 20, 11, 0), "130.0", None),
            ],
            max_gap_seconds=7200,
        )

        # Page 1 (limit=2) -> 08:00, 09:00 + has_more=True
        page1 = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
            limit=2,
        )
        assert page1.pagination_mode == "keyset_cursor"
        assert page1.returned_count == 2
        assert page1.has_more is True
        assert page1.next_cursor is not None
        assert [i.interval_end_utc for i in page1.intervals] == [
            _utc(2026, 12, 20, 8, 0),
            _utc(2026, 12, 20, 9, 0),
        ]

        # Simulate concurrent tail insert at 12:00 before Page 2 is fetched
        _ingest_points(
            db,
            mp_id=mp_id,
            points=[(_utc(2026, 12, 20, 12, 0), "145.0", None)],
            max_gap_seconds=7200,
        )

        page2 = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
            cursor=page1.next_cursor,
            limit=2,
        )
        assert page2.returned_count == 2
        assert page2.has_more is True
        assert [i.interval_end_utc for i in page2.intervals] == [
            _utc(2026, 12, 20, 10, 0),
            _utc(2026, 12, 20, 11, 0),
        ]

        # Simulate concurrent out-of-order earlier insert at 08:30 before Page 3 -> no duplicate drift
        db.add(
            CumulativeRegisterInterval(
                meter_parameter_id=mp_id,
                interval_start_utc=_utc(2026, 12, 20, 8, 0),
                interval_end_utc=_utc(2026, 12, 20, 8, 30),
                previous_value=Decimal("100.0"),
                current_value=Decimal("104.0"),
                consumption_delta=Decimal("4.0"),
                unit_code="kWh",
                calculation_status="computed",
                diagnostic_code="NORMAL_INCREMENT",
                diagnostic_flags=[],
                reason="Simulated backfill.",
            )
        )
        db.commit()

        page3 = get_cumulative_intervals(
            db,
            plant_id="2011",
            meter_id="2",
            parameter_code="energy_consumption",
            start_time_utc=_utc(2026, 12, 20, 0, 0),
            end_time_utc=_utc(2026, 12, 21, 0, 0),
            cursor=page2.next_cursor,
            limit=2,
        )
        assert page3.returned_count == 1
        assert page3.has_more is False
        assert page3.next_cursor is None
        assert page3.intervals[0].interval_end_utc == _utc(2026, 12, 20, 12, 0)
        assert page3.intervals[0].consumption_delta == Decimal("15.00000000")

        # Malformed cursor -> 422
        with pytest.raises(MasterDataValidationError):
            get_cumulative_intervals(
                db,
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                start_time_utc=_utc(2026, 12, 20, 0, 0),
                end_time_utc=_utc(2026, 12, 21, 0, 0),
                cursor="not-valid-base64!",
            )


def test_water_total_volume_kl_single_and_multi_meter_with_mixed_units_and_safeguards() -> None:
    engine = _sqlite_fk_engine()
    with Session(engine) as db:
        kl = EngineeringUnit(unit_code="KL", display_symbol="KL", quantity_type="volume")
        liters = EngineeringUnit(unit_code="L", display_symbol="L", quantity_type="volume")
        kl_hr = EngineeringUnit(
            unit_code="KL/hr", display_symbol="KL/hr", quantity_type="volume_flow_rate"
        )
        total_vol = MeasurementParameter(
            parameter_code="total_volume",
            display_name="Total Water Volume",
            utility_type="water",
            default_unit_code="KL",
            value_semantics="cumulative_register",
            min_valid_value=Decimal("0"),
            is_active=True,
        )
        flow_param = MeasurementParameter(
            parameter_code="water_flow_rate",
            display_name="Water Flow Rate",
            utility_type="water",
            default_unit_code="KL/hr",
            value_semantics="instantaneous",
            min_valid_value=Decimal("0"),
            is_active=True,
        )
        plant = Plant(
            plant_id="2011",
            plant_code="2011",
            plant_name="Plant 2011",
            timezone="Asia/Kolkata",
            is_active=True,
        )
        src = TelemetrySource(
            source_id="SRC-WATER-TEST",
            source_name="Isolated Water Test Source",
            source_type="manual",
            default_timezone="UTC",
            is_active=True,
        )
        db.add_all([kl, liters, kl_hr, total_vol, flow_param, plant, src])
        db.flush()

        def add_water_meter(
            meter_id: str,
            meter_name: str,
            *,
            unit_code: str = "KL",
            include_in_plant_total: bool = False,
            scope_type: str = "area",
        ) -> int:
            db.add(
                Meter(
                    meter_id=meter_id,
                    plant_id="2011",
                    meter_name=meter_name,
                    utility_type="water",
                    scope_type=scope_type,
                    include_in_plant_total=include_in_plant_total,
                    is_active=True,
                )
            )
            mp = MeterParameter(
                meter_id=meter_id,
                parameter_code="total_volume",
                target_unit_code=unit_code,
                reading_mode="cumulative_register",
                reset_policy="flag_unavailable",
                expected_interval_seconds=900,
                dedup_policy="latest_wins",
                is_active=True,
            )
            db.add(mp)
            db.flush()
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=mp.id,
                    source_id="SRC-WATER-TEST",
                    source_measurement="WATER_TEST",
                    source_field="TotalVolume",
                    source_data_type="float",
                    source_unit_code=unit_code,
                    conversion_factor=Decimal("1"),
                    conversion_offset=Decimal("0"),
                    priority=1,
                    mapping_status="verified",
                    is_active=True,
                )
            )
            db.flush()
            return mp.id

        mp_w1 = add_water_meter("W1", "Fresh_Intake_Test", include_in_plant_total=True, scope_type="plant")
        mp_w2 = add_water_meter("W2", "Cooling_Makeup_Test")
        mp_w3_liters = add_water_meter("W3", "Other_Liters_Meter", unit_code="L")
        mp_w4_reset = add_water_meter("W4", "Reset_Meter_Test")
        db.commit()

        # W1: Full IST day [2026-12-19T18:30Z, 2026-12-20T18:30Z] -> +85.500 KL (with 2h gap + 0 increment)
        _ingest_points(
            db,
            mp_id=mp_w1,
            source_id="SRC-WATER-TEST",
            source_measurement="WATER_TEST",
            source_field="TotalVolume",
            raw_unit_code="KL",
            max_gap_seconds=1800,
            points=[
                (_utc(2026, 12, 19, 18, 30), "1000.000", None),
                (_utc(2026, 12, 19, 18, 45), "1000.000", None),  # zero increment
                (_utc(2026, 12, 19, 21, 0), "1015.500", None),   # gap_computed
                (_utc(2026, 12, 20, 18, 30), "1085.500", None),  # gap_computed across rest of day
            ],
        )
        # W2: Partial observed span inside same day -> +40.250 KL
        _ingest_points(
            db,
            mp_id=mp_w2,
            source_id="SRC-WATER-TEST",
            source_measurement="WATER_TEST",
            source_field="TotalVolume",
            raw_unit_code="KL",
            max_gap_seconds=90000,
            points=[
                (_utc(2026, 12, 20, 0, 0), "500.000", None),
                (_utc(2026, 12, 20, 12, 0), "540.250", None),
            ],
        )
        # W3: Liters meter -> +12500 L
        _ingest_points(
            db,
            mp_id=mp_w3_liters,
            source_id="SRC-WATER-TEST",
            source_measurement="WATER_TEST",
            source_field="TotalVolume",
            raw_unit_code="L",
            max_gap_seconds=90000,
            points=[
                (_utc(2026, 12, 19, 18, 30), "10000", None),
                (_utc(2026, 12, 20, 18, 30), "22500", None),
            ],
        )
        # W4: Unannounced negative reset inside day -> unavailable
        _ingest_points(
            db,
            mp_id=mp_w4_reset,
            source_id="SRC-WATER-TEST",
            source_measurement="WATER_TEST",
            source_field="TotalVolume",
            raw_unit_code="KL",
            max_gap_seconds=90000,
            points=[
                (_utc(2026, 12, 19, 18, 30), "800.000", None),
                (_utc(2026, 12, 20, 6, 0), "10.000", None),
                (_utc(2026, 12, 20, 18, 30), "820.000", None),
            ],
        )

        # 1. Single-meter strict complete on W1 (KL) -> consumption_value populated, consumption_kwh null
        w1_single = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="W1",
            parameter_code="total_volume",
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert w1_single.status == "complete"
        assert w1_single.unit_code == "KL"
        assert w1_single.unit_symbol == "KL"
        assert w1_single.consumption_value == Decimal("85.50000000")
        assert w1_single.consumption_kwh is None
        assert w1_single.has_gap_intervals is True
        assert w1_single.is_continuous_verified is False

        # 2. Single-meter strict missing vs observed_span partial on W2 (KL)
        w2_strict = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="W2",
            parameter_code="total_volume",
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert w2_strict.status == "unavailable"
        assert w2_strict.consumption_value is None
        assert w2_strict.consumption_kwh is None
        assert w2_strict.unit_code == "KL"

        w2_obs = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="W2",
            parameter_code="total_volume",
            period_type="yesterday",
            boundary_mode="observed_span",
            reference_date_local=date(2026, 12, 21),
        )
        assert w2_obs.status == "partial"
        assert w2_obs.consumption_value == Decimal("40.25000000")
        assert w2_obs.consumption_kwh is None
        assert "PARTIAL_PERIOD_COVERAGE" in w2_obs.quality_warnings

        # 3. Single-meter unknown reset on W4 -> fail closed unavailable
        w4_res = get_meter_period_consumption(
            db,
            plant_id="2011",
            meter_id="W4",
            parameter_code="total_volume",
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert w4_res.status == "unavailable"
        assert w4_res.diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"
        assert w4_res.consumption_value is None
        assert w4_res.consumption_kwh is None

        # 4. Multi-meter uniform KL (W1 complete + W2 partial under observed_span) -> partial total
        multi_partial = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="total_volume",
            meter_ids=["W1", "W2"],
            period_type="yesterday",
            boundary_mode="observed_span",
            reference_date_local=date(2026, 12, 21),
        )
        assert multi_partial.unit_code == "KL"
        assert multi_partial.unit_symbol == "KL"
        assert multi_partial.plant_total_value is None
        assert multi_partial.plant_total_kwh is None
        assert multi_partial.plant_total_status == "blocked_pending_sld"
        assert multi_partial.selected_meters_total_status == "partial"
        assert multi_partial.selected_meters_total_value == Decimal("125.75000000")
        assert multi_partial.selected_meters_total_kwh is None

        # 5. Multi-meter unavailable (W1 + W4 reset) -> fail-closed total null
        multi_unavail = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="total_volume",
            meter_ids=["W1", "W4"],
            period_type="yesterday",
            boundary_mode="observed_span",
            reference_date_local=date(2026, 12, 21),
        )
        assert multi_unavail.unit_code == "KL"
        assert multi_unavail.selected_meters_total_status == "unavailable"
        assert multi_unavail.selected_meters_total_value is None
        assert multi_unavail.selected_meters_total_kwh is None

        # 6. Multi-meter mixed incompatible units (KL + L) -> never sums, unit_code=None, warning emitted
        multi_mixed = get_multi_meter_period_consumption(
            db,
            plant_id="2011",
            parameter_code="total_volume",
            meter_ids=["W1", "W3"],
            period_type="yesterday",
            boundary_mode="strict",
            reference_date_local=date(2026, 12, 21),
        )
        assert multi_mixed.unit_code is None
        assert multi_mixed.unit_symbol is None
        assert multi_mixed.selected_meters_total_status == "unavailable"
        assert multi_mixed.selected_meters_total_value is None
        assert multi_mixed.selected_meters_total_kwh is None
        assert "UNIT_MISMATCH_ACROSS_SELECTED_METERS" in multi_mixed.selected_meters_quality_warnings
        assert multi_mixed.meters[0].consumption_value == Decimal("85.50000000")
        assert multi_mixed.meters[0].unit_code == "KL"
        assert multi_mixed.meters[1].consumption_value == Decimal("12500.00000000")
        assert multi_mixed.meters[1].unit_code == "L"

