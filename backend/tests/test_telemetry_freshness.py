from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.electricity_measurement import QualityStatus
from app.schemas.telemetry_health import TelemetryFreshnessPolicy
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    ProviderSourceError,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_freshness import (
    evaluate_meter_parameter_health,
    evaluate_meter_parameters_health,
    evaluate_parameter_freshness,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch


def _utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def _sample(
    *,
    meter_id: str = "MTR-SYN-1",
    parameter_code: str = "active_energy",
    ts: datetime,
    value: Decimal | None = Decimal("100"),
    quality_status: QualityStatus = "valid",
    source_id: str = "SRC-A",
    flags: list[str] | None = None,
) -> NormalizedTelemetrySample:
    return NormalizedTelemetrySample(
        meter_id=meter_id,
        parameter_code=parameter_code,
        raw_value=value,
        raw_unit_code="kWh",
        normalized_value=value,
        target_unit_code="kWh",
        timestamp_utc=ts,
        quality_status=quality_status,
        validation_flags=flags or [],
        source_id=source_id,
        mapping_id=1,
    )


def _enable_sqlite_fks(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_fk_pragma(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.fixture()
def freshness_db() -> Iterator[tuple[Session, Engine, dict[str, object]]]:
    engine = create_engine("sqlite:///:memory:", future=True)
    _enable_sqlite_fks(engine)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        unit_kwh = EngineeringUnit(
            unit_code="kWh",
            display_symbol="kWh",
            quantity_type="energy",
        )
        param_energy = MeasurementParameter(
            parameter_code="active_energy",
            display_name="Active Energy",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="cumulative_register",
            min_valid_value=Decimal("0"),
        )
        param_power = MeasurementParameter(
            parameter_code="active_power",
            display_name="Active Power",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="instantaneous",
        )
        plant = Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant")
        src_active = TelemetrySource(
            source_id="SRC-A",
            source_name="Synthetic Active",
            source_type="influxdb_v2",
            influx_org="syn-org",
            influx_bucket="syn-bucket",
        )
        src_inactive = TelemetrySource(
            source_id="SRC-OFF",
            source_name="Synthetic Inactive",
            source_type="manual",
            is_active=False,
        )
        meter_active = Meter(
            meter_id="MTR-SYN-1",
            meter_name="Synthetic Meter 1",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-1",
        )
        meter_inactive = Meter(
            meter_id="MTR-OFF",
            meter_name="Synthetic Inactive Meter",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-1",
            is_active=False,
        )
        db.add_all(
            [
                unit_kwh,
                param_energy,
                param_power,
                plant,
                src_active,
                src_inactive,
                meter_active,
                meter_inactive,
            ]
        )
        db.flush()

        mp_configured = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            expected_interval_seconds=60,
            freshness_stale_seconds=180,
            offline_timeout_seconds=600,
        )
        mp_unconfigured = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="active_power",
            target_unit_code="kWh",
            reading_mode="instantaneous",
        )
        mp_inactive_meter = MeterParameter(
            meter_id="MTR-OFF",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            expected_interval_seconds=60,
            freshness_stale_seconds=180,
            offline_timeout_seconds=600,
        )
        db.add_all([mp_configured, mp_unconfigured, mp_inactive_meter])
        db.flush()

        mapping_active = MeterParameterMapping(
            meter_parameter_id=mp_configured.id,
            source_id="SRC-A",
            priority=1,
            source_measurement="syn_meas",
            source_field="kwh",
            source_unit_code="kWh",
            mapping_status="verified",
            is_active=True,
        )
        db.add(mapping_active)
        db.commit()
        db.refresh(mp_configured)
        db.refresh(mp_unconfigured)
        db.refresh(mp_inactive_meter)

        yield db, engine, {
            "mp_configured": mp_configured,
            "mp_unconfigured": mp_unconfigured,
            "mp_inactive_meter": mp_inactive_meter,
        }


def test_fresh_delayed_stale_offline_and_exact_boundary_transitions() -> None:
    sample_ts = _utc(2026, 7, 1, 12, 0, 0)
    samples = [_sample(ts=sample_ts)]
    policy = TelemetryFreshnessPolicy(grace_period_seconds=30)

    def _eval_at_age(age_sec: int):
        return evaluate_parameter_freshness(
            meter_id="MTR-SYN-1",
            meter_parameter_id=1,
            parameter_code="active_energy",
            evaluated_at=sample_ts + timedelta(seconds=age_sec),
            samples=samples,
            expected_interval_seconds=60,
            freshness_stale_seconds=180,
            offline_timeout_seconds=600,
            policy=policy,
        )

    # Exact 0s and exact expected_interval_seconds (60s) -> fresh
    res_0 = _eval_at_age(0)
    assert res_0.health_status == "fresh"
    assert res_0.diagnostic_code == "HEALTHY_FRESH"
    assert res_0.is_healthy is True

    res_60 = _eval_at_age(60)
    assert res_60.health_status == "fresh"
    assert res_60.age_seconds == Decimal("60.0")

    # expected_interval + 1s (61s) and exact grace boundary (90s) -> delayed
    res_61 = _eval_at_age(61)
    assert res_61.health_status == "delayed"
    assert res_61.diagnostic_code == "DELAYED_WITHIN_GRACE"
    assert res_61.is_healthy is True

    res_90 = _eval_at_age(90)
    assert res_90.health_status == "delayed"
    assert res_90.thresholds.delayed_cutoff_seconds == 90

    # grace + 1s (91s) up to exact offline_timeout_seconds (600s) -> stale
    res_91 = _eval_at_age(91)
    assert res_91.health_status == "stale"
    assert res_91.diagnostic_code == "TELEMETRY_STALE"
    assert res_91.is_healthy is False

    res_600 = _eval_at_age(600)
    assert res_600.health_status == "stale"
    assert res_600.age_seconds == Decimal("600.0")

    # offline_timeout_seconds + 1s (601s) -> offline
    res_601 = _eval_at_age(601)
    assert res_601.health_status == "offline"
    assert res_601.diagnostic_code == "TELEMETRY_OFFLINE"
    assert res_601.is_healthy is False


def test_meter_parameter_grace_without_explicit_grace_override() -> None:
    sample_ts = _utc(2026, 7, 1, 12, 0, 0)
    samples = [_sample(ts=sample_ts)]

    # When grace_period_seconds is omitted, [expected, freshness_stale] is grace window.
    delayed = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=sample_ts + timedelta(seconds=120),
        samples=samples,
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert delayed.health_status == "delayed"
    assert delayed.thresholds.delayed_cutoff_seconds == 180

    stale = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=sample_ts + timedelta(seconds=181),
        samples=samples,
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert stale.health_status == "stale"


def test_only_invalid_readings_and_no_telemetry_distinction() -> None:
    now_utc = _utc(2026, 7, 2, 10, 0, 0)

    # 1. Recent invalid reading does NOT make meter appear fresh or delayed.
    invalid_only = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=now_utc,
        samples=[
            _sample(
                ts=now_utc - timedelta(seconds=10),
                value=Decimal("-15"),
                quality_status="invalid",
                flags=["BELOW_MIN_VALID_VALUE"],
            )
        ],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert invalid_only.health_status == "unknown"
    assert invalid_only.is_healthy is False
    assert invalid_only.diagnostic_code == "ONLY_INVALID_TELEMETRY"
    assert invalid_only.latest_usable_timestamp_utc is None
    assert invalid_only.latest_received_timestamp_utc == now_utc - timedelta(seconds=10)
    assert "INVALID_READINGS_PRESENT" in invalid_only.diagnostic_flags

    # 2. Old valid reading + newer invalid reading: age computed from latest USABLE reading!
    old_valid_new_invalid = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=now_utc,
        samples=[
            _sample(ts=now_utc - timedelta(seconds=700), quality_status="valid"),
            _sample(
                ts=now_utc - timedelta(seconds=5),
                value=Decimal("-999"),
                quality_status="invalid",
            ),
        ],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert old_valid_new_invalid.health_status == "offline"
    assert old_valid_new_invalid.diagnostic_code == "TELEMETRY_OFFLINE"
    assert old_valid_new_invalid.latest_usable_timestamp_utc == now_utc - timedelta(seconds=700)
    assert old_valid_new_invalid.latest_received_timestamp_utc == now_utc - timedelta(seconds=5)
    assert "INVALID_READINGS_PRESENT" in old_valid_new_invalid.diagnostic_flags

    # 3. Provider-reported offline reading preserves ONLY_INVALID_TELEMETRY + offline status.
    reported_offline = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=now_utc,
        samples=[
            _sample(ts=now_utc - timedelta(seconds=5), value=None, quality_status="offline")
        ],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert reported_offline.health_status == "offline"
    assert reported_offline.diagnostic_code == "ONLY_INVALID_TELEMETRY"
    assert "PROVIDER_REPORTED_OFFLINE" in reported_offline.diagnostic_flags

    # 4. Zero readings without bounded lookback -> unknown + NO_TELEMETRY_RECEIVED
    no_data_snapshot = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=now_utc,
        samples=[],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert no_data_snapshot.health_status == "unknown"
    assert no_data_snapshot.diagnostic_code == "NO_TELEMETRY_RECEIVED"

    # 5. Zero readings across a lookback window > offline_timeout_seconds -> offline + NO_TELEMETRY_RECEIVED
    no_data_window = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=now_utc,
        samples=[],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
        policy=TelemetryFreshnessPolicy(
            observation_window_start_utc=now_utc - timedelta(seconds=900)
        ),
    )
    assert no_data_window.health_status == "offline"
    assert no_data_window.diagnostic_code == "NO_TELEMETRY_RECEIVED"


def test_provider_and_mapping_failure_diagnostics_with_batch_result(
    freshness_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = freshness_db
    mp_configured = ctx["mp_configured"]
    mp_unconfigured = ctx["mp_unconfigured"]
    assert isinstance(mp_configured, MeterParameter)
    assert isinstance(mp_unconfigured, MeterParameter)

    now_utc = _utc(2026, 7, 3, 9, 0, 0)

    # Scenario A: Provider failure prevented retrieval for mp_configured
    batch_provider_err = process_raw_telemetry_batch(
        db,
        [],
        provider_errors=[
            ProviderSourceError(
                source_id="SRC-A",
                error_code="timeout",
                message="Timed out",
                retryable=True,
            )
        ],
    )
    eval_provider = evaluate_meter_parameter_health(
        db,
        meter_parameter_id=mp_configured.id,
        evaluated_at=now_utc,
        batch_result=batch_provider_err,
    )
    assert eval_provider.health_status == "unknown"
    assert eval_provider.diagnostic_code == "PROVIDER_FAILURE"
    assert eval_provider.provider_error_count == 1

    # Scenario B: Mapping failure (mp_unconfigured has no mapping)
    batch_mapping_err = process_raw_telemetry_batch(
        db,
        [
            ProviderRawTelemetryRecord(
                meter_parameter_id=mp_unconfigured.id,
                source_id="SRC-A",
                timestamp=now_utc - timedelta(seconds=15),
                raw_value=42,
            )
        ],
    )
    # Give mp_unconfigured temporary thresholds in pure eval or via DB update
    mp_unconfigured.expected_interval_seconds = 60
    mp_unconfigured.freshness_stale_seconds = 180
    mp_unconfigured.offline_timeout_seconds = 600
    db.commit()

    eval_mapping = evaluate_meter_parameter_health(
        db,
        meter_parameter_id=mp_unconfigured.id,
        evaluated_at=now_utc,
        batch_result=batch_mapping_err,
    )
    assert eval_mapping.health_status == "unknown"
    assert eval_mapping.diagnostic_code == "MAPPING_FAILURE"
    assert eval_mapping.mapping_failure_count == 1


def test_missing_and_invalid_configuration_handling() -> None:
    now_utc = _utc(2026, 7, 4, 8, 0, 0)
    samples = [_sample(ts=now_utc - timedelta(seconds=10))]

    missing_cfg = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_power",
        evaluated_at=now_utc,
        samples=samples,
    )
    assert missing_cfg.health_status == "unknown"
    assert missing_cfg.diagnostic_code == "MISSING_FRESHNESS_CONFIG"

    invalid_cfg = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_power",
        evaluated_at=now_utc,
        samples=samples,
        expected_interval_seconds=120,
        freshness_stale_seconds=60,  # invalid: < expected
        offline_timeout_seconds=300,
    )
    assert invalid_cfg.health_status == "unknown"
    assert invalid_cfg.diagnostic_code == "INVALID_FRESHNESS_CONFIG"


def test_inactive_entities_timezone_conversion_clock_skew_and_no_n_plus_1(
    freshness_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, engine, ctx = freshness_db
    mp_configured = ctx["mp_configured"]
    mp_unconfigured = ctx["mp_unconfigured"]
    mp_inactive_meter = ctx["mp_inactive_meter"]
    assert isinstance(mp_configured, MeterParameter)
    assert isinstance(mp_unconfigured, MeterParameter)
    assert isinstance(mp_inactive_meter, MeterParameter)

    # Non-UTC offset timestamp (+05:30) evaluated deterministically in UTC:
    # 17:30:30+05:30 == 12:00:30Z -> age 30s -> fresh!
    sample_utc = _utc(2026, 7, 5, 12, 0, 0)
    eval_ist = datetime(2026, 7, 5, 17, 30, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))

    fresh_ist = evaluate_meter_parameter_health(
        db,
        meter_parameter_id=mp_configured.id,
        evaluated_at=eval_ist,
        samples=[_sample(ts=sample_utc)],
    )
    assert fresh_ist.health_status == "fresh"
    assert fresh_ist.age_seconds == Decimal("30.0")
    assert fresh_ist.evaluated_at_utc == _utc(2026, 7, 5, 12, 0, 30)

    # Naive evaluated_at is rejected cleanly
    with pytest.raises(MasterDataValidationError):
        evaluate_parameter_freshness(
            meter_id="MTR-SYN-1",
            meter_parameter_id=1,
            parameter_code="active_energy",
            evaluated_at=datetime(2026, 7, 5, 12, 0, 0),
            expected_interval_seconds=60,
        )

    # Future timestamp exceeds default max_clock_skew_seconds (0) -> unknown
    future_exceeds = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=sample_utc,
        samples=[_sample(ts=sample_utc + timedelta(seconds=20))],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
    )
    assert future_exceeds.health_status == "unknown"
    assert future_exceeds.diagnostic_code == "FUTURE_TIMESTAMP_EXCEEDS_CLOCK_SKEW"
    assert future_exceeds.clock_skew_seconds == Decimal("20.0")
    assert "CLOCK_SKEW_DETECTED" in future_exceeds.diagnostic_flags

    # Future timestamp within configured max_clock_skew_seconds (30s) -> fresh + CLOCK_SKEW_DETECTED
    future_tolerated = evaluate_parameter_freshness(
        meter_id="MTR-SYN-1",
        meter_parameter_id=1,
        parameter_code="active_energy",
        evaluated_at=sample_utc,
        samples=[_sample(ts=sample_utc + timedelta(seconds=20))],
        expected_interval_seconds=60,
        freshness_stale_seconds=180,
        offline_timeout_seconds=600,
        policy=TelemetryFreshnessPolicy(max_clock_skew_seconds=30),
    )
    assert future_tolerated.health_status == "fresh"
    assert future_tolerated.age_seconds == Decimal("0")
    assert future_tolerated.clock_skew_seconds == Decimal("20.0")
    assert "CLOCK_SKEW_DETECTED" in future_tolerated.diagnostic_flags

    # Inactive source guard
    inactive_src_eval = evaluate_meter_parameter_health(
        db,
        meter_parameter_id=mp_configured.id,
        evaluated_at=_utc(2026, 7, 5, 12, 0, 10),
        samples=[_sample(ts=sample_utc, source_id="SRC-OFF")],
        source_id="SRC-OFF",
    )
    assert inactive_src_eval.health_status == "unknown"
    assert inactive_src_eval.diagnostic_code == "INACTIVE_TELEMETRY_SOURCE"

    # Missing source_id raises NotFound
    with pytest.raises(MasterDataNotFoundError):
        evaluate_meter_parameter_health(
            db,
            meter_parameter_id=mp_configured.id,
            evaluated_at=sample_utc,
            source_id="SRC-MISSING",
        )

    # Batch DB evaluation across multiple parameters uses bounded preload queries (<= 2 queries, no N+1)
    ids = [mp_configured.id, mp_unconfigured.id, mp_inactive_meter.id]
    db.expire_all()
    executed_queries: list[str] = []

    def _capture(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        executed_queries.append(statement)

    event.listen(engine, "before_cursor_execute", _capture)
    try:
        batch_evals = evaluate_meter_parameters_health(
            db,
            meter_parameter_ids=ids,
            evaluated_at=_utc(2026, 7, 5, 12, 0, 10),
            samples=[_sample(ts=sample_utc)],
        )
    finally:
        event.remove(engine, "before_cursor_execute", _capture)

    assert len(batch_evals) == 3
    assert batch_evals[0].health_status == "fresh"
    assert batch_evals[1].diagnostic_code == "MISSING_FRESHNESS_CONFIG"
    assert batch_evals[2].diagnostic_code == "INACTIVE_METER"
    assert len(executed_queries) <= 2
