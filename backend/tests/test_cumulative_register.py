from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter
from app.models.plant import Plant
from app.schemas.cumulative_consumption import (
    CumulativeDeltaPolicy,
    MeterResetEvent,
)
from app.schemas.electricity_measurement import QualityStatus
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.cumulative_register import (
    compute_cumulative_consumption,
    compute_meter_parameter_cumulative_consumption,
)
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)


def _utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _sample(
    ts: datetime,
    value: Decimal | None,
    *,
    meter_id: str = "MTR-SYN-1",
    parameter_code: str = "active_energy",
    target_unit_code: str = "kWh",
    quality_status: QualityStatus = "valid",
    flags: list[str] | None = None,
) -> NormalizedTelemetrySample:
    return NormalizedTelemetrySample(
        meter_id=meter_id,
        parameter_code=parameter_code,
        raw_value=value,
        raw_unit_code=target_unit_code,
        normalized_value=value,
        target_unit_code=target_unit_code,
        timestamp_utc=ts,
        quality_status=quality_status,
        validation_flags=flags or [],
        source_id="SRC-A",
        mapping_id=1,
    )


def _cfg(
    *,
    reading_mode: str = "cumulative_register",
    reset_policy: str = "flag_unavailable",
    register_max_value: Decimal | None = None,
    rollover_threshold_ratio: Decimal | None = None,
    boundary_tolerance_seconds: int | None = None,
    dedup_policy: str = "latest_wins",
    target_unit_code: str = "kWh",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        meter_id="MTR-SYN-1",
        parameter_code="active_energy",
        target_unit_code=target_unit_code,
        reading_mode=reading_mode,
        register_max_value=register_max_value,
        rollover_threshold_ratio=rollover_threshold_ratio,
        reset_policy=reset_policy,
        boundary_tolerance_seconds=boundary_tolerance_seconds,
        dedup_policy=dedup_policy,
    )


def test_normal_increasing_readings_first_baseline_and_decimal_precision() -> None:
    # Out-of-order inputs + high-precision Decimal values + non-UTC offset timestamp
    t0 = _utc(2026, 8, 1, 0, 0)
    t1 = _utc(2026, 8, 1, 0, 15)
    t2_ist = datetime(2026, 8, 1, 6, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))  # 00:30Z
    t3 = _utc(2026, 8, 1, 0, 45)

    # Classic float inaccuracy (0.3 - 0.1) must remain exact Decimal("0.20000000")
    s2 = _sample(t2_ist, Decimal("0.30000001"))
    s0 = _sample(t0, Decimal("0.00000000"))
    s3 = _sample(t3, Decimal("0.30000001"))  # zero increment
    s1 = _sample(t1, Decimal("0.10000000"))

    result = compute_cumulative_consumption(
        [s2, s0, s3, s1],
        meter_parameter=_cfg(),
    )

    # Original cumulative samples preserved chronologically without overwriting with deltas
    assert [s.normalized_value for s in result.preserved_samples] == [
        Decimal("0.00000000"),
        Decimal("0.10000000"),
        Decimal("0.30000001"),
        Decimal("0.30000001"),
    ]
    assert [s.timestamp_utc for s in result.preserved_samples] == [
        t0,
        t1,
        _utc(2026, 8, 1, 0, 30),
        t3,
    ]

    assert len(result.intervals) == 4
    assert result.intervals[0].calculation_status == "no_baseline"
    assert result.intervals[0].diagnostic_code == "FIRST_READING_NO_BASELINE"
    assert result.intervals[0].consumption_delta is None
    assert result.intervals[0].previous_timestamp_utc is None

    assert result.intervals[1].calculation_status == "computed"
    assert result.intervals[1].previous_value == Decimal("0.00000000")
    assert result.intervals[1].current_value == Decimal("0.10000000")
    assert result.intervals[1].consumption_delta == Decimal("0.10000000")
    assert result.intervals[1].unit_code == "kWh"

    assert result.intervals[2].calculation_status == "computed"
    assert result.intervals[2].consumption_delta == Decimal("0.20000001")
    assert result.intervals[2].interval_start_utc == t1
    assert result.intervals[2].interval_end_utc == _utc(2026, 8, 1, 0, 30)

    assert result.intervals[3].calculation_status == "computed"
    assert result.intervals[3].diagnostic_code == "ZERO_INCREMENT"
    assert result.intervals[3].consumption_delta == Decimal("0.00000000")

    assert result.total_computed_consumption == Decimal("0.30000001")


def test_duplicate_timestamps_latest_wins_and_flag_conflict() -> None:
    t0 = _utc(2026, 8, 2, 10, 0)
    t1 = _utc(2026, 8, 2, 10, 15)
    t2 = _utc(2026, 8, 2, 10, 30)

    samples = [
        _sample(t0, Decimal("100")),
        _sample(t1, Decimal("110")),
        _sample(t1, Decimal("115")),
        _sample(t2, Decimal("130")),
    ]

    # latest_wins resolves duplicate t1 deterministically without double-counting
    res_latest = compute_cumulative_consumption(
        samples,
        meter_parameter=_cfg(dedup_policy="latest_wins"),
    )
    assert [i.calculation_status for i in res_latest.intervals] == [
        "no_baseline",
        "computed",
        "computed",
    ]
    assert res_latest.intervals[1].consumption_delta == Decimal("15")
    assert "DUPLICATE_TIMESTAMP_RESOLVED_LATEST" in res_latest.intervals[1].diagnostic_flags
    assert res_latest.intervals[2].consumption_delta == Decimal("15")
    assert res_latest.total_computed_consumption == Decimal("30")

    # flag_conflict marks conflicting duplicate at t1 unresolved and does not use it as baseline
    res_conflict = compute_cumulative_consumption(
        samples,
        meter_parameter=_cfg(dedup_policy="flag_conflict"),
    )
    assert [i.calculation_status for i in res_conflict.intervals] == [
        "no_baseline",
        "unresolved",
        "computed",
    ]
    assert res_conflict.intervals[1].diagnostic_code == "CONFLICTING_DUPLICATE_TIMESTAMP"
    assert res_conflict.intervals[1].consumption_delta is None
    assert res_conflict.intervals[2].previous_timestamp_utc == t0
    assert res_conflict.intervals[2].consumption_delta == Decimal("30")
    assert "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in res_conflict.intervals[2].diagnostic_flags


def test_configured_rollover_and_unverified_negative_changes() -> None:
    t0 = _utc(2026, 8, 3, 1, 0)
    t1 = _utc(2026, 8, 3, 1, 15)
    t2 = _utc(2026, 8, 3, 1, 30)

    # Configured rollover with threshold ratio = 0.9000 on 1000 max register
    cfg_rollover = _cfg(
        reset_policy="rollover_wrap",
        register_max_value=Decimal("1000"),
        rollover_threshold_ratio=Decimal("0.9000"),
    )

    # Exact threshold boundary: prev == 900.0000 (>= 0.9 * 1000) -> wraps cleanly
    rollover_res = compute_cumulative_consumption(
        [
            _sample(t0, Decimal("900")),
            _sample(t1, Decimal("25.5")),
        ],
        meter_parameter=cfg_rollover,
    )
    assert rollover_res.intervals[1].calculation_status == "rollover_computed"
    assert rollover_res.intervals[1].diagnostic_code == "ROLLOVER_WRAP_APPLIED"
    assert rollover_res.intervals[1].rollover_applied is True
    assert rollover_res.intervals[1].reset_applied is False
    assert rollover_res.intervals[1].consumption_delta == Decimal("125.5")

    # Mid-scale negative decrease (899 -> 25): below threshold 900 -> NOT assumed rollover!
    mid_drop_res = compute_cumulative_consumption(
        [
            _sample(t0, Decimal("899")),
            _sample(t1, Decimal("25")),
        ],
        meter_parameter=cfg_rollover,
    )
    assert mid_drop_res.intervals[1].calculation_status == "unresolved"
    assert mid_drop_res.intervals[1].diagnostic_code == "ROLLOVER_THRESHOLD_NOT_MET"
    assert mid_drop_res.intervals[1].consumption_delta is None

    # Small dip near top (990 -> 980): post value remains >= 900 -> NOT assumed rollover!
    top_dip_res = compute_cumulative_consumption(
        [
            _sample(t0, Decimal("990")),
            _sample(t1, Decimal("980")),
        ],
        meter_parameter=cfg_rollover,
    )
    assert top_dip_res.intervals[1].calculation_status == "unresolved"
    assert "ROLLOVER_POST_VALUE_TOO_HIGH" in top_dip_res.intervals[1].diagnostic_flags

    # Unconfigured rollover_threshold_ratio -> negative change remains unresolved by default
    cfg_no_ratio = _cfg(
        reset_policy="rollover_wrap",
        register_max_value=Decimal("1000"),
        rollover_threshold_ratio=None,
    )
    no_ratio_res = compute_cumulative_consumption(
        [_sample(t0, Decimal("995")), _sample(t1, Decimal("10"))],
        meter_parameter=cfg_no_ratio,
    )
    assert no_ratio_res.intervals[1].calculation_status == "unresolved"
    assert no_ratio_res.intervals[1].diagnostic_code == "MISSING_ROLLOVER_THRESHOLD_RATIO"

    # Negative change under reset_policy='flag_unavailable' with no reset event -> unresolved
    no_reset_res = compute_cumulative_consumption(
        [_sample(t0, Decimal("500")), _sample(t1, Decimal("10")), _sample(t2, Decimal("30"))],
        meter_parameter=_cfg(reset_policy="flag_unavailable"),
    )
    assert no_reset_res.intervals[1].calculation_status == "unresolved"
    assert no_reset_res.intervals[1].diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"
    assert no_reset_res.intervals[1].consumption_delta is None
    assert no_reset_res.intervals[2].calculation_status == "computed"
    assert no_reset_res.intervals[2].consumption_delta == Decimal("20")


def test_configured_meter_reset_with_and_without_pre_reset_final_value() -> None:
    t0 = _utc(2026, 8, 4, 9, 0)
    t_reset = _utc(2026, 8, 4, 9, 10)
    t1 = _utc(2026, 8, 4, 9, 15)

    # Without pre_reset_final_value: uses post-reset increment from baseline 0 and flags tail
    res_post_only = compute_cumulative_consumption(
        [_sample(t0, Decimal("500")), _sample(t1, Decimal("18.25"))],
        meter_parameter=_cfg(reset_policy="flag_unavailable"),
        policy=CumulativeDeltaPolicy(
            reset_events=[MeterResetEvent(reset_at_utc=t_reset)]
        ),
    )
    iv = res_post_only.intervals[1]
    assert iv.calculation_status == "reset_computed"
    assert iv.diagnostic_code == "CONFIGURED_RESET_APPLIED"
    assert iv.reset_applied is True
    assert iv.rollover_applied is False
    assert iv.consumption_delta == Decimal("18.25")
    assert "PRE_RESET_CONSUMPTION_UNCAPTURED" in iv.diagnostic_flags

    # With pre_reset_final_value: sums (512 - 500) + (18.25 - 0) = 30.25
    res_full = compute_cumulative_consumption(
        [_sample(t0, Decimal("500")), _sample(t1, Decimal("18.25"))],
        meter_parameter=_cfg(reset_policy="flag_unavailable"),
        policy=CumulativeDeltaPolicy(
            reset_events=[
                MeterResetEvent(
                    reset_at_utc=t_reset,
                    pre_reset_final_value=Decimal("512"),
                    post_reset_baseline=Decimal("0"),
                )
            ]
        ),
    )
    iv_full = res_full.intervals[1]
    assert iv_full.calculation_status == "reset_computed"
    assert iv_full.consumption_delta == Decimal("30.25")
    assert "RESET_WITH_PRE_RESET_FINAL_VALUE" in iv_full.diagnostic_flags


def test_long_gaps_invalid_samples_unit_mismatch_and_out_of_bounds() -> None:
    t0 = _utc(2026, 8, 5, 0, 0)
    t_inv = _utc(2026, 8, 5, 0, 15)
    t_miss = _utc(2026, 8, 5, 0, 30)
    t_bad_unit = _utc(2026, 8, 5, 0, 45)
    t_above_max = _utc(2026, 8, 5, 1, 0)
    t_gap_ok = _utc(2026, 8, 5, 2, 0)
    t_gap_drop = _utc(2026, 8, 5, 4, 0)

    cfg = _cfg(
        reset_policy="rollover_wrap",
        register_max_value=Decimal("1000"),
        rollover_threshold_ratio=Decimal("0.9000"),
    )
    policy = CumulativeDeltaPolicy(max_gap_seconds=3600)

    samples = [
        _sample(t0, Decimal("950")),
        _sample(t_inv, Decimal("-5"), quality_status="invalid"),
        _sample(t_miss, None, quality_status="missing"),
        _sample(t_bad_unit, Decimal("960"), target_unit_code="Wh"),
        _sample(t_above_max, Decimal("1005")),  # exceeds register_max_value
        _sample(t_gap_ok, Decimal("995")),  # 7200s > 3600s long gap, valid increasing
        _sample(t_gap_drop, Decimal("10")),  # 7200s > 3600s long gap + negative drop
    ]

    res = compute_cumulative_consumption(
        samples,
        meter_parameter=cfg,
        policy=policy,
    )
    assert [i.calculation_status for i in res.intervals] == [
        "no_baseline",
        "unresolved",
        "unresolved",
        "unresolved",
        "unresolved",
        "gap_computed",
        "unresolved",
    ]
    assert res.intervals[1].diagnostic_code == "COUNTER_OUT_OF_BOUNDS"
    assert res.intervals[2].diagnostic_code == "MISSING_INPUT_VALUE"
    assert res.intervals[3].diagnostic_code == "UNIT_MISMATCH"
    assert res.intervals[4].diagnostic_code == "COUNTER_ABOVE_REGISTER_MAX"

    gap_ok = res.intervals[5]
    assert gap_ok.diagnostic_code == "LONG_DATA_GAP_SPAN"
    assert gap_ok.previous_timestamp_utc == t0
    assert gap_ok.previous_value == Decimal("950")
    assert gap_ok.consumption_delta == Decimal("45")
    assert "LONG_DATA_GAP" in gap_ok.diagnostic_flags
    assert "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" in gap_ok.diagnostic_flags

    # Negative delta across a long gap must remain unresolved rather than assuming 1 wrap.
    gap_drop = res.intervals[6]
    assert gap_drop.diagnostic_code == "NEGATIVE_DELTA_ACROSS_LONG_GAP"
    assert gap_drop.consumption_delta is None


def test_db_backed_cumulative_calculation_and_validation_guards() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _set_fk_pragma(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        db.add(EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy"))
        db.add(
            MeasurementParameter(
                parameter_code="active_energy",
                display_name="Active Energy",
                utility_type="electricity",
                default_unit_code="kWh",
                value_semantics="cumulative_register",
                min_valid_value=Decimal("0"),
            )
        )
        db.add(
            MeasurementParameter(
                parameter_code="power_kw",
                display_name="Active Power",
                utility_type="electricity",
                default_unit_code="kWh",
                value_semantics="instantaneous",
            )
        )
        db.add(Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant"))
        db.add(
            Meter(
                meter_id="MTR-SYN-1",
                meter_name="Synthetic Meter 1",
                utility_type="electricity",
                scope_type="plant",
                plant_id="PLT-SYN-1",
            )
        )
        db.flush()

        mp_cum = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="rollover_wrap",
            register_max_value=Decimal("1000"),
            rollover_threshold_ratio=Decimal("0.9000"),
        )
        mp_inst = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="power_kw",
            target_unit_code="kWh",
            reading_mode="instantaneous",
        )
        db.add_all([mp_cum, mp_inst])
        db.commit()
        db.refresh(mp_cum)
        db.refresh(mp_inst)

        t0 = _utc(2026, 8, 6, 0, 0)
        t1 = _utc(2026, 8, 6, 0, 15)
        res = compute_meter_parameter_cumulative_consumption(
            db,
            meter_parameter_id=mp_cum.id,
            samples=[_sample(t0, Decimal("980")), _sample(t1, Decimal("20"))],
        )
        assert res.total_computed_consumption == Decimal("40")
        assert res.intervals[1].rollover_applied is True

        with pytest.raises(MasterDataNotFoundError):
            compute_meter_parameter_cumulative_consumption(
                db,
                meter_parameter_id=999999,
                samples=[],
            )

        with pytest.raises(MasterDataValidationError):
            compute_meter_parameter_cumulative_consumption(
                db,
                meter_parameter_id=mp_inst.id,
                samples=[],
            )
