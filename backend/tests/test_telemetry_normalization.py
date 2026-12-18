from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import MeterParameter, MeterParameterMapping
from app.services.telemetry_normalization import (
    RawTelemetryReading,
    TelemetryNormalizationConfigError,
    normalize_telemetry_batch,
    normalize_telemetry_reading,
    normalize_timestamp_utc,
)


@dataclass
class _BoundsStub:
    parameter_code: str = "energy_consumption"
    default_unit_code: str = "kWh"
    min_valid_value: Decimal | None = Decimal("0")
    max_valid_value: Decimal | None = None


@dataclass
class _MeterParamStub:
    meter_id: str = "LT-MAIN-1"
    parameter_code: str = "energy_consumption"
    target_unit_code: str = "kWh"
    dedup_policy: str = "latest_wins"
    is_active: bool = True


@dataclass
class _MappingStub:
    id: int = 101
    source_id: str = "SRC-INFLUX-1"
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    source_data_type: str = "float"
    source_unit_code: str | None = "Wh"
    conversion_factor: Decimal = Decimal("0.001")
    conversion_offset: Decimal = Decimal("0")
    source_timestamp_tz: str = "Asia/Kolkata"
    source_value_mapping: dict[str, object] | None = None
    sentinel_error_values: list[object] | None = None
    mapping_status: str = "verified"
    is_active: bool = True


def test_normalize_positive_and_negative_values_and_preserve_invalid_conversions() -> None:
    bounds = _BoundsStub()
    mp = _MeterParamStub()
    mapping = _MappingStub()

    valid_sample = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp=datetime(2026, 12, 18, 10, 30, 0),
            value=12500,
        ),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert valid_sample.raw_value == Decimal("12500")
    assert valid_sample.raw_unit_code == "Wh"
    assert valid_sample.normalized_value == Decimal("12.500")
    assert valid_sample.target_unit_code == "kWh"
    assert valid_sample.timestamp_utc == datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc)
    assert valid_sample.quality_status == "valid"
    assert valid_sample.validation_flags == []
    assert valid_sample.source_id == "SRC-INFLUX-1"
    assert valid_sample.mapping_id == 101
    assert valid_sample.is_usable_for_official_kpi is True

    # Negative reading: must preserve signed raw & converted values, mark invalid, keep excluded from KPIs
    neg_sample = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp="2026-12-18T10:45:00+05:30",
            value=-15250,
        ),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert neg_sample.raw_value == Decimal("-15250")
    assert neg_sample.normalized_value == Decimal("-15.250")
    assert neg_sample.timestamp_utc == datetime(2026, 12, 18, 5, 15, tzinfo=timezone.utc)
    assert neg_sample.quality_status == "invalid"
    assert neg_sample.validation_flags == ["BELOW_MIN_VALID_VALUE"]
    assert neg_sample.is_usable_for_official_kpi is False

    # Valid negative value when parameter bounds permit signed values (e.g. signed PF)
    pf_bounds = _BoundsStub(
        parameter_code="power_factor",
        default_unit_code="ratio",
        min_valid_value=Decimal("-1"),
        max_valid_value=Decimal("1"),
    )
    pf_mp = _MeterParamStub(
        parameter_code="power_factor",
        target_unit_code="ratio",
    )
    pf_map = _MappingStub(
        source_unit_code="ratio",
        conversion_factor=Decimal("1"),
    )
    signed_pf = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=-0.92),
        meter_parameter=pf_mp,
        mapping=pf_map,
        measurement_parameter=pf_bounds,
    )
    assert signed_pf.raw_value == Decimal("-0.92")
    assert signed_pf.normalized_value == Decimal("-0.92")
    assert signed_pf.quality_status == "valid"
    assert signed_pf.is_usable_for_official_kpi is True

    above_max = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=1.08),
        meter_parameter=pf_mp,
        mapping=pf_map,
        measurement_parameter=pf_bounds,
    )
    assert above_max.raw_value == Decimal("1.08")
    assert above_max.normalized_value == Decimal("1.08")
    assert above_max.quality_status == "invalid"
    assert above_max.validation_flags == ["ABOVE_MAX_VALID_VALUE"]
    assert above_max.is_usable_for_official_kpi is False


def test_conversion_offset_and_eight_decimal_quantization() -> None:
    mp = _MeterParamStub(parameter_code="temp_c", target_unit_code="C")
    mapping = _MappingStub(
        source_data_type="decimal",
        source_unit_code="K",
        conversion_factor=Decimal("1"),
        conversion_offset=Decimal("-273.15"),
    )
    bounds = _BoundsStub(
        parameter_code="temp_c",
        default_unit_code="C",
        min_valid_value=Decimal("-50"),
        max_valid_value=Decimal("200"),
    )
    temp = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=Decimal("300.15")),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert temp.raw_value == Decimal("300.15")
    assert temp.normalized_value == Decimal("27.00")
    assert temp.quality_status == "valid"

    # High-precision decimal > 8 places safely quantized for DTO compliance
    quantized = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value="1.1234567891"),
        meter_parameter=mp,
        mapping=_MappingStub(
            source_data_type="decimal",
            source_unit_code="C",
            conversion_factor=Decimal("0.33333333"),
            conversion_offset=Decimal("0"),
        ),
        measurement_parameter=bounds,
    )
    assert quantized.quality_status == "valid"
    assert quantized.raw_value == Decimal("1.12345679")
    assert quantized.normalized_value is not None
    assert quantized.normalized_value.as_tuple().exponent == -8


def test_sentinel_nan_infinity_and_type_validation() -> None:
    bounds = _BoundsStub()
    mp = _MeterParamStub()
    mapping = _MappingStub(
        source_data_type="integer",
        source_unit_code="kWh",
        conversion_factor=Decimal("1"),
        sentinel_error_values=[-999, "ERR", 0],
    )

    # Numeric sentinel preserves signed converted diagnostic value & invalidates
    sentinel_num = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=-999),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert sentinel_num.raw_value == Decimal("-999")
    assert sentinel_num.normalized_value == Decimal("-999")
    assert sentinel_num.quality_status == "invalid"
    assert "SENTINEL_ERROR_VALUE" in sentinel_num.validation_flags
    assert sentinel_num.is_usable_for_official_kpi is False

    # String sentinel
    sentinel_str = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value="ERR"),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert sentinel_str.raw_value is None
    assert sentinel_str.normalized_value is None
    assert sentinel_str.quality_status == "invalid"
    assert "SENTINEL_ERROR_VALUE" in sentinel_str.validation_flags

    # NaN and Infinity checks
    for bad_val in (float("nan"), float("inf"), float("-inf"), "NaN", "-Infinity", Decimal("NaN")):
        res = normalize_telemetry_reading(
            RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=bad_val),
            meter_parameter=mp,
            mapping=_MappingStub(source_data_type="float", source_unit_code="kWh", conversion_factor=Decimal("1")),
            measurement_parameter=bounds,
        )
        assert res.raw_value is None
        assert res.normalized_value is None
        assert res.quality_status == "invalid"
        assert "NON_FINITE_VALUE" in res.validation_flags

    # Float into integer mapping preserves convertible decimal while flagging type mismatch
    frac_for_int = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=12.5),
        meter_parameter=mp,
        mapping=_MappingStub(source_data_type="integer", source_unit_code="kWh", conversion_factor=Decimal("1")),
        measurement_parameter=bounds,
    )
    assert frac_for_int.raw_value == Decimal("12.5")
    assert frac_for_int.normalized_value == Decimal("12.5")
    assert frac_for_int.quality_status == "invalid"
    assert "SOURCE_DATA_TYPE_MISMATCH" in frac_for_int.validation_flags

    # Python bool must NOT pass integer/float type check or trigger numeric sentinel `0`
    bool_for_int = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=False),
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert bool_for_int.quality_status == "invalid"
    assert "SOURCE_DATA_TYPE_MISMATCH" in bool_for_int.validation_flags
    assert "SENTINEL_ERROR_VALUE" not in bool_for_int.validation_flags


def test_discrete_source_value_mapping_and_boolean_support() -> None:
    bounds = _BoundsStub(
        parameter_code="operating_state",
        default_unit_code="%",
        min_valid_value=Decimal("0"),
        max_valid_value=Decimal("100"),
    )
    mp = _MeterParamStub(
        parameter_code="operating_state",
        target_unit_code="%",
    )
    str_map = _MappingStub(
        source_data_type="string",
        source_unit_code=None,
        conversion_factor=Decimal("100"),
        source_value_mapping={"ON": 1, "OFF": 0, "FAULT": -1},
    )

    on_sample = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value="ON"),
        meter_parameter=mp,
        mapping=str_map,
        measurement_parameter=bounds,
    )
    assert on_sample.raw_value == Decimal("1")
    assert on_sample.normalized_value == Decimal("100")
    assert on_sample.quality_status == "valid"

    fault_sample = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value="FAULT"),
        meter_parameter=mp,
        mapping=str_map,
        measurement_parameter=bounds,
    )
    assert fault_sample.raw_value == Decimal("-1")
    assert fault_sample.normalized_value == Decimal("-100")
    assert fault_sample.quality_status == "invalid"
    assert fault_sample.validation_flags == ["BELOW_MIN_VALID_VALUE"]

    unmapped = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value="TRIP"),
        meter_parameter=mp,
        mapping=str_map,
        measurement_parameter=bounds,
    )
    assert unmapped.raw_value is None
    assert unmapped.normalized_value is None
    assert unmapped.quality_status == "invalid"
    assert "UNMAPPED_DISCRETE_VALUE" in unmapped.validation_flags

    # Boolean without explicit mapping
    bool_map = _MappingStub(
        source_data_type="boolean",
        source_unit_code=None,
        conversion_factor=Decimal("1"),
        source_value_mapping=None,
    )
    bool_sample = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=True),
        meter_parameter=mp,
        mapping=bool_map,
        measurement_parameter=bounds,
    )
    assert bool_sample.raw_value == Decimal("1")
    assert bool_sample.normalized_value == Decimal("1")
    assert bool_sample.quality_status == "valid"


def test_duplicate_timestamp_policies_latest_wins_and_flag_conflict() -> None:
    bounds = _BoundsStub()
    mapping = _MappingStub(
        source_unit_code="kWh",
        conversion_factor=Decimal("1"),
    )

    t1 = datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 18, 5, 15, tzinfo=timezone.utc)

    # latest_wins picks highest received_at even if arriving earlier in batch list
    latest_batch = normalize_telemetry_batch(
        [
            RawTelemetryReading(
                timestamp=t2,
                value=300,
                received_at=datetime(2026, 12, 18, 5, 16, 0, tzinfo=timezone.utc),
            ),
            RawTelemetryReading(
                timestamp=t1,
                value=100,
                received_at=datetime(2026, 12, 18, 5, 1, 0, tzinfo=timezone.utc),
            ),
            RawTelemetryReading(
                timestamp=t1,
                value=120,
                received_at=datetime(2026, 12, 18, 5, 2, 0, tzinfo=timezone.utc),
            ),
            RawTelemetryReading(
                timestamp=t1,
                value=115,
                received_at=datetime(2026, 12, 18, 5, 1, 30, tzinfo=timezone.utc),
            ),
        ],
        meter_parameter=_MeterParamStub(dedup_policy="latest_wins"),
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert [s.timestamp_utc for s in latest_batch] == [t1, t2]
    assert latest_batch[0].normalized_value == Decimal("120")
    assert latest_batch[0].quality_status == "valid"
    assert latest_batch[0].is_usable_for_official_kpi is True
    assert "DUPLICATE_TIMESTAMP_RESOLVED_LATEST" in latest_batch[0].validation_flags

    # flag_conflict: conflicting values invalidates; identical retry stays valid
    conflict_batch = normalize_telemetry_batch(
        [
            RawTelemetryReading(timestamp=t1, value=100),
            RawTelemetryReading(timestamp=t1, value=120),
            RawTelemetryReading(timestamp=t2, value=200),
            RawTelemetryReading(timestamp=t2, value=200),
        ],
        meter_parameter=_MeterParamStub(dedup_policy="flag_conflict"),
        mapping=mapping,
        measurement_parameter=bounds,
    )
    assert conflict_batch[0].quality_status == "invalid"
    assert conflict_batch[0].normalized_value == Decimal("120")
    assert conflict_batch[0].is_usable_for_official_kpi is False
    assert "DUPLICATE_TIMESTAMP_CONFLICT" in conflict_batch[0].validation_flags

    assert conflict_batch[1].quality_status == "valid"
    assert conflict_batch[1].normalized_value == Decimal("200")
    assert conflict_batch[1].is_usable_for_official_kpi is True
    assert "DUPLICATE_TIMESTAMP_IDENTICAL" in conflict_batch[1].validation_flags


def test_timezones_effective_windows_missing_offline_and_orm_compatibility() -> None:
    utc_dt, flags = normalize_timestamp_utc(
        datetime(2026, 3, 8, 2, 30, 0),
        source_timestamp_tz="America/New_York",
    )
    assert utc_dt.tzinfo == timezone.utc
    assert "DST_NONEXISTENT_WALL_TIME_ADJUSTED" in flags

    # Verify compatibility with actual SQLAlchemy ORM objects
    orm_bounds = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        min_valid_value=Decimal("0"),
    )
    orm_mp = MeterParameter(
        meter_id="LT-1",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
        is_active=True,
    )
    orm_map = MeterParameterMapping(
        id=55,
        meter_parameter_id=1,
        source_id="SRC-PG",
        priority=1,
        effective_from=datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
        effective_to=datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
        source_measurement="lt_panel",
        source_field="Active Power",
        source_data_type="float",
        source_unit_code="W",
        conversion_factor=Decimal("0.001"),
        conversion_offset=Decimal("0"),
        source_timestamp_tz="Asia/Kolkata",
        mapping_status="mapped",
        is_active=True,
    )

    missing_res = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T10:00:00Z", value=None),
        meter_parameter=orm_mp,
        mapping=orm_map,
        measurement_parameter=orm_bounds,
    )
    assert missing_res.quality_status == "missing"
    assert missing_res.validation_flags == ["MISSING_RAW_VALUE"]
    assert missing_res.is_usable_for_official_kpi is False

    offline_res = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp="2026-12-18T10:00:00Z",
            value=None,
            source_quality_status="offline",
        ),
        meter_parameter=orm_mp,
        mapping=orm_map,
        measurement_parameter=orm_bounds,
    )
    assert offline_res.quality_status == "offline"
    assert offline_res.validation_flags == ["SOURCE_OFFLINE"]

    stale_res = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp="2026-12-18T10:00:00Z",
            value=5000,
            source_quality_status="stale",
        ),
        meter_parameter=orm_mp,
        mapping=orm_map,
        measurement_parameter=orm_bounds,
    )
    assert stale_res.quality_status == "stale"
    assert stale_res.normalized_value == Decimal("5.000")
    assert stale_res.is_usable_for_official_kpi is False

    outside_window = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-11-30T23:59:00Z", value=5000),
        meter_parameter=orm_mp,
        mapping=orm_map,
        measurement_parameter=orm_bounds,
    )
    assert outside_window.quality_status == "invalid"
    assert "OUTSIDE_MAPPING_EFFECTIVE_WINDOW" in outside_window.validation_flags

    unit_mismatch = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp="2026-12-18T10:00:00Z",
            value=50,
            raw_unit_code="kW",
        ),
        meter_parameter=orm_mp,
        mapping=orm_map,
        measurement_parameter=orm_bounds,
    )
    assert unit_mismatch.quality_status == "invalid"
    assert "SOURCE_UNIT_MISMATCH" in unit_mismatch.validation_flags


def test_normalization_configuration_and_overflow_guards() -> None:
    mp = _MeterParamStub()

    with pytest.raises(TelemetryNormalizationConfigError):
        normalize_telemetry_reading(
            RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=10),
            meter_parameter=mp,
            mapping=_MappingStub(mapping_status="draft"),
        )

    draft_ok = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=1000),
        meter_parameter=mp,
        mapping=_MappingStub(mapping_status="draft"),
        allow_draft=True,
    )
    assert draft_ok.normalized_value == Decimal("1.000")

    with pytest.raises(TelemetryNormalizationConfigError):
        normalize_telemetry_reading(
            RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=10),
            meter_parameter=_MeterParamStub(is_active=False),
            mapping=_MappingStub(),
        )

    with pytest.raises(TelemetryNormalizationConfigError):
        normalize_telemetry_reading(
            RawTelemetryReading(timestamp="2026-12-18T05:00:00Z", value=10),
            meter_parameter=mp,
            mapping=_MappingStub(source_timestamp_tz="Invalid/Zone"),
        )

    overflow = normalize_telemetry_reading(
        RawTelemetryReading(
            timestamp="2026-12-18T05:00:00Z",
            value="999999999999999999",
        ),
        meter_parameter=mp,
        mapping=_MappingStub(conversion_factor=Decimal("1")),
    )
    assert overflow.quality_status == "invalid"
    assert "NUMERIC_OVERFLOW" in overflow.validation_flags
