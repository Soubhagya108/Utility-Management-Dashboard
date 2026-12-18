from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.schemas.electricity_measurement import QualityStatus
from app.schemas.telemetry_sample import NormalizedTelemetrySample


_EIGHT_DECIMAL_PLACES = Decimal("0.00000001")
_MAX_DTO_DIGITS = 24
_NUMERIC_DATA_TYPES = frozenset({"float", "integer", "decimal"})

_QUALITY_SEVERITY: dict[QualityStatus, int] = {
    "valid": 0,
    "stale": 1,
    "missing": 2,
    "offline": 3,
    "invalid": 4,
}


class TelemetryNormalizationConfigError(ValueError):
    """Raised when meter parameter or mapping configuration cannot normalize readings."""


class MeasurementParameterBounds(Protocol):
    parameter_code: str
    default_unit_code: str
    min_valid_value: Decimal | None
    max_valid_value: Decimal | None


class MeterParameterContract(Protocol):
    meter_id: str
    parameter_code: str
    target_unit_code: str
    dedup_policy: str
    is_active: bool


class MeterParameterMappingRule(Protocol):
    id: int
    source_id: str
    effective_from: datetime | None
    effective_to: datetime | None
    source_data_type: str
    source_unit_code: str | None
    conversion_factor: Decimal
    conversion_offset: Decimal
    source_timestamp_tz: str
    source_value_mapping: dict[str, object] | None
    sentinel_error_values: list[object] | None
    mapping_status: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class RawTelemetryReading:
    """Raw single-point telemetry observation prior to mapping and normalization."""

    timestamp: datetime | str
    value: object
    source_quality_status: QualityStatus | None = None
    received_at: datetime | str | None = None
    raw_unit_code: str | None = None


def _parse_datetime(raw_value: datetime | str, field_name: str) -> datetime:
    if isinstance(raw_value, datetime):
        return raw_value
    if isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            raise ValueError(f"{field_name} must not be empty.")
        try:
            return datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"Invalid {field_name} timestamp: {raw_value!r}") from exc
    raise ValueError(f"Unsupported {field_name} timestamp type: {type(raw_value).__name__}")


def _load_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise TelemetryNormalizationConfigError(
            f"Unknown IANA timezone '{tz_name}' in mapping configuration."
        ) from exc


def normalize_timestamp_utc(
    raw_timestamp: datetime | str,
    *,
    source_timestamp_tz: str,
) -> tuple[datetime, list[str]]:
    """Normalize an aware or naive reading timestamp into UTC.

    Naive timestamps are localized using `source_timestamp_tz` before UTC conversion.
    """
    flags: list[str] = []
    dt = _parse_datetime(raw_timestamp, "timestamp")
    if dt.tzinfo is None or dt.utcoffset() is None:
        zone = _load_zoneinfo(source_timestamp_tz)
        localized = dt.replace(tzinfo=zone)
        utc_dt = localized.astimezone(timezone.utc)
        if utc_dt.astimezone(zone).replace(tzinfo=None) != dt:
            flags.append("DST_NONEXISTENT_WALL_TIME_ADJUSTED")
        return utc_dt, flags
    return dt.astimezone(timezone.utc), flags


def _elevate_quality(current: QualityStatus, candidate: QualityStatus) -> QualityStatus:
    if _QUALITY_SEVERITY[candidate] > _QUALITY_SEVERITY[current]:
        return candidate
    return current


def _to_finite_decimal(value: object) -> tuple[Decimal | None, bool]:
    """Convert numeric input to finite Decimal.

    Returns (decimal_value, is_non_finite). Booleans are rejected as numeric.
    """
    if isinstance(value, bool) or value is None:
        return None, False
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None, True
        return value, False
    if isinstance(value, int):
        return Decimal(value), False
    if isinstance(value, float):
        if not math.isfinite(value):
            return None, True
        return Decimal(str(value)), False
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, False
        lowered = text.lower()
        if lowered in ("nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
            return None, True
        try:
            dec = Decimal(text)
        except InvalidOperation:
            return None, False
        if not dec.is_finite():
            return None, True
        return dec, False
    return None, False


def _fit_dto_decimal(value: Decimal) -> tuple[Decimal | None, bool]:
    """Quantize decimals >8 fractional digits and enforce Decimal(24,8) digit limit."""
    if not value.is_finite():
        return None, False
    exponent = value.as_tuple().exponent
    candidate = value
    if isinstance(exponent, int) and exponent < -8:
        candidate = value.quantize(_EIGHT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    dec_tuple = candidate.as_tuple()
    total_digits = len(dec_tuple.digits)
    exp_val = dec_tuple.exponent if isinstance(dec_tuple.exponent, int) else 0
    integer_digits = max(total_digits + exp_val, 0) if exp_val < 0 else total_digits + exp_val
    fractional_digits = max(-exp_val, 0)
    if integer_digits > (_MAX_DTO_DIGITS - 8) or (integer_digits + fractional_digits) > _MAX_DTO_DIGITS:
        return None, True
    return candidate, False


def _matches_sentinel(value: object, sentinels: list[object] | None) -> bool:
    if not sentinels:
        return False

    val_dec, _ = _to_finite_decimal(value)
    for sentinel in sentinels:
        if sentinel is None and value is None:
            return True
        if isinstance(value, bool) or isinstance(sentinel, bool):
            if isinstance(value, bool) and isinstance(sentinel, bool) and value is sentinel:
                return True
            continue
        if isinstance(value, str) and isinstance(sentinel, str):
            if value.strip() == sentinel.strip():
                return True
        sen_dec, _ = _to_finite_decimal(sentinel)
        if val_dec is not None and sen_dec is not None and val_dec == sen_dec:
            return True
    return False


def _lookup_discrete_mapping(
    value: object,
    value_mapping: dict[str, object],
) -> tuple[bool, object]:
    """Look up a discrete raw value against a JSON string-keyed source_value_mapping."""
    if isinstance(value, bool):
        candidates = ("true", "True", "TRUE") if value else ("false", "False", "FALSE")
        for key in candidates:
            if key in value_mapping:
                return True, value_mapping[key]
        return False, value

    if isinstance(value, str):
        stripped = value.strip()
        for key in (value, stripped, stripped.lower(), stripped.upper()):
            if key in value_mapping:
                return True, value_mapping[key]
        for map_key, map_val in value_mapping.items():
            if map_key.strip().lower() == stripped.lower():
                return True, map_val
        return False, value

    str_key = str(value)
    if str_key in value_mapping:
        return True, value_mapping[str_key]
    return False, value


def _check_source_data_type(value: object, source_data_type: str) -> bool:
    if source_data_type == "boolean":
        if isinstance(value, bool):
            return True
        if isinstance(value, str):
            return value.strip().lower() in ("true", "false", "0", "1")
        if isinstance(value, int):
            return value in (0, 1)
        return False

    if source_data_type == "string":
        return isinstance(value, (str, int, float, Decimal, bool))

    if isinstance(value, bool):
        return False

    dec, is_non_finite = _to_finite_decimal(value)
    if is_non_finite or dec is None:
        return False

    if source_data_type == "integer":
        return dec == dec.to_integral_value()

    return source_data_type in ("float", "decimal")


def _validate_configs(
    *,
    meter_parameter: MeterParameterContract,
    mapping: MeterParameterMappingRule,
    measurement_parameter: MeasurementParameterBounds | None,
    allow_draft: bool,
) -> None:
    if not meter_parameter.is_active:
        raise TelemetryNormalizationConfigError(
            f"MeterParameter '{meter_parameter.parameter_code}' on meter "
            f"'{meter_parameter.meter_id}' is inactive."
        )
    if not mapping.is_active:
        raise TelemetryNormalizationConfigError(
            f"MeterParameterMapping '{mapping.id}' is inactive."
        )
    if not allow_draft and mapping.mapping_status == "draft":
        raise TelemetryNormalizationConfigError(
            f"MeterParameterMapping '{mapping.id}' is in 'draft' status and cannot "
            "be used for telemetry normalization."
        )
    if mapping.conversion_factor <= 0:
        raise TelemetryNormalizationConfigError(
            f"MeterParameterMapping '{mapping.id}' must have conversion_factor > 0."
        )
    if (
        measurement_parameter is not None
        and measurement_parameter.parameter_code != meter_parameter.parameter_code
    ):
        raise TelemetryNormalizationConfigError(
            "MeasurementParameter parameter_code does not match MeterParameter."
        )
    _load_zoneinfo(mapping.source_timestamp_tz)


def normalize_telemetry_reading(
    reading: RawTelemetryReading,
    *,
    meter_parameter: MeterParameterContract,
    mapping: MeterParameterMappingRule,
    measurement_parameter: MeasurementParameterBounds | None = None,
    allow_draft: bool = False,
) -> NormalizedTelemetrySample:
    """Normalize one raw telemetry point into a signed `NormalizedTelemetrySample`."""
    _validate_configs(
        meter_parameter=meter_parameter,
        mapping=mapping,
        measurement_parameter=measurement_parameter,
        allow_draft=allow_draft,
    )

    timestamp_utc, flags = normalize_timestamp_utc(
        reading.timestamp,
        source_timestamp_tz=mapping.source_timestamp_tz,
    )
    raw_unit_code = reading.raw_unit_code or mapping.source_unit_code
    quality: QualityStatus = "valid"

    if reading.source_quality_status == "stale":
        quality = _elevate_quality(quality, "stale")
        flags.append("SOURCE_MARKED_STALE")
    elif reading.source_quality_status == "invalid":
        quality = _elevate_quality(quality, "invalid")
        flags.append("SOURCE_MARKED_INVALID")

    if (
        reading.raw_unit_code is not None
        and mapping.source_unit_code is not None
        and reading.raw_unit_code.strip() != mapping.source_unit_code
    ):
        quality = _elevate_quality(quality, "invalid")
        flags.append("SOURCE_UNIT_MISMATCH")

    if mapping.effective_from is not None:
        eff_from = (
            mapping.effective_from.replace(tzinfo=timezone.utc)
            if mapping.effective_from.tzinfo is None
            else mapping.effective_from.astimezone(timezone.utc)
        )
        if timestamp_utc < eff_from:
            quality = _elevate_quality(quality, "invalid")
            flags.append("OUTSIDE_MAPPING_EFFECTIVE_WINDOW")
    if mapping.effective_to is not None:
        eff_to = (
            mapping.effective_to.replace(tzinfo=timezone.utc)
            if mapping.effective_to.tzinfo is None
            else mapping.effective_to.astimezone(timezone.utc)
        )
        if timestamp_utc >= eff_to and "OUTSIDE_MAPPING_EFFECTIVE_WINDOW" not in flags:
            quality = _elevate_quality(quality, "invalid")
            flags.append("OUTSIDE_MAPPING_EFFECTIVE_WINDOW")

    raw_input = reading.value
    if raw_input is None or (isinstance(raw_input, str) and not raw_input.strip()):
        if _matches_sentinel(raw_input, mapping.sentinel_error_values):
            quality = _elevate_quality(quality, "invalid")
            flags.append("SENTINEL_ERROR_VALUE")
        elif reading.source_quality_status == "offline":
            quality = _elevate_quality(quality, "offline")
            flags.append("SOURCE_OFFLINE")
        else:
            quality = _elevate_quality(quality, "missing")
            flags.append("MISSING_RAW_VALUE")
        return NormalizedTelemetrySample(
            meter_id=meter_parameter.meter_id,
            parameter_code=meter_parameter.parameter_code,
            raw_value=None,
            raw_unit_code=raw_unit_code,
            normalized_value=None,
            target_unit_code=meter_parameter.target_unit_code,
            timestamp_utc=timestamp_utc,
            quality_status=quality,
            validation_flags=flags,
            source_id=mapping.source_id,
            mapping_id=mapping.id,
        )

    if _matches_sentinel(raw_input, mapping.sentinel_error_values):
        quality = _elevate_quality(quality, "invalid")
        flags.append("SENTINEL_ERROR_VALUE")

    if not _check_source_data_type(raw_input, mapping.source_data_type):
        quality = _elevate_quality(quality, "invalid")
        flags.append("SOURCE_DATA_TYPE_MISMATCH")

    effective_value = raw_input
    if mapping.source_value_mapping:
        found, mapped_val = _lookup_discrete_mapping(
            raw_input, mapping.source_value_mapping
        )
        if found:
            effective_value = mapped_val
        elif mapping.source_data_type in ("boolean", "string"):
            quality = _elevate_quality(quality, "invalid")
            flags.append("UNMAPPED_DISCRETE_VALUE")
            return NormalizedTelemetrySample(
                meter_id=meter_parameter.meter_id,
                parameter_code=meter_parameter.parameter_code,
                raw_value=None,
                raw_unit_code=raw_unit_code,
                normalized_value=None,
                target_unit_code=meter_parameter.target_unit_code,
                timestamp_utc=timestamp_utc,
                quality_status=quality,
                validation_flags=flags,
                source_id=mapping.source_id,
                mapping_id=mapping.id,
            )

    if isinstance(effective_value, bool) and (
        mapping.source_data_type == "boolean" or mapping.source_value_mapping
    ):
        raw_dec: Decimal | None = Decimal("1") if effective_value else Decimal("0")
        is_non_finite = False
    elif (
        mapping.source_data_type == "boolean"
        and isinstance(effective_value, str)
        and effective_value.strip().lower() in ("true", "false")
    ):
        raw_dec = (
            Decimal("1")
            if effective_value.strip().lower() == "true"
            else Decimal("0")
        )
        is_non_finite = False
    else:
        raw_dec, is_non_finite = _to_finite_decimal(effective_value)

    if is_non_finite:
        quality = _elevate_quality(quality, "invalid")
        flags.append("NON_FINITE_VALUE")
        return NormalizedTelemetrySample(
            meter_id=meter_parameter.meter_id,
            parameter_code=meter_parameter.parameter_code,
            raw_value=None,
            raw_unit_code=raw_unit_code,
            normalized_value=None,
            target_unit_code=meter_parameter.target_unit_code,
            timestamp_utc=timestamp_utc,
            quality_status=quality,
            validation_flags=flags,
            source_id=mapping.source_id,
            mapping_id=mapping.id,
        )

    if raw_dec is None:
        quality = _elevate_quality(quality, "invalid")
        flags.append("NON_NUMERIC_RAW_VALUE")
        return NormalizedTelemetrySample(
            meter_id=meter_parameter.meter_id,
            parameter_code=meter_parameter.parameter_code,
            raw_value=None,
            raw_unit_code=raw_unit_code,
            normalized_value=None,
            target_unit_code=meter_parameter.target_unit_code,
            timestamp_utc=timestamp_utc,
            quality_status=quality,
            validation_flags=flags,
            source_id=mapping.source_id,
            mapping_id=mapping.id,
        )

    # Preserve sign faithfully: conversion_factor (>0) and conversion_offset only.
    converted = raw_dec * Decimal(mapping.conversion_factor) + Decimal(
        mapping.conversion_offset
    )

    fitted_raw, raw_overflow = _fit_dto_decimal(raw_dec)
    fitted_norm, norm_overflow = _fit_dto_decimal(converted)
    if raw_overflow or norm_overflow or fitted_raw is None or fitted_norm is None:
        quality = _elevate_quality(quality, "invalid")
        flags.append("NUMERIC_OVERFLOW")
        return NormalizedTelemetrySample(
            meter_id=meter_parameter.meter_id,
            parameter_code=meter_parameter.parameter_code,
            raw_value=None if raw_overflow else fitted_raw,
            raw_unit_code=raw_unit_code,
            normalized_value=None if norm_overflow else fitted_norm,
            target_unit_code=meter_parameter.target_unit_code,
            timestamp_utc=timestamp_utc,
            quality_status=quality,
            validation_flags=flags,
            source_id=mapping.source_id,
            mapping_id=mapping.id,
        )

    if (
        reading.source_quality_status == "offline"
        and "SOURCE_OFFLINE" not in flags
    ):
        quality = _elevate_quality(quality, "offline")
        flags.append("SOURCE_OFFLINE")
    elif (
        reading.source_quality_status == "missing"
        and "MISSING_RAW_VALUE" not in flags
    ):
        quality = _elevate_quality(quality, "missing")
        flags.append("MISSING_RAW_VALUE")

    if measurement_parameter is not None:
        if (
            measurement_parameter.min_valid_value is not None
            and fitted_norm < measurement_parameter.min_valid_value
        ):
            quality = _elevate_quality(quality, "invalid")
            flags.append("BELOW_MIN_VALID_VALUE")
        if (
            measurement_parameter.max_valid_value is not None
            and fitted_norm > measurement_parameter.max_valid_value
        ):
            quality = _elevate_quality(quality, "invalid")
            flags.append("ABOVE_MAX_VALID_VALUE")

    return NormalizedTelemetrySample(
        meter_id=meter_parameter.meter_id,
        parameter_code=meter_parameter.parameter_code,
        raw_value=fitted_raw,
        raw_unit_code=raw_unit_code,
        normalized_value=fitted_norm,
        target_unit_code=meter_parameter.target_unit_code,
        timestamp_utc=timestamp_utc,
        quality_status=quality,
        validation_flags=flags,
        source_id=mapping.source_id,
        mapping_id=mapping.id,
    )


def _arrival_sort_key(
    item: tuple[int, RawTelemetryReading, NormalizedTelemetrySample],
) -> tuple[int, datetime, int]:
    idx, reading, _ = item
    if reading.received_at is None:
        return (0, datetime.min.replace(tzinfo=timezone.utc), idx)
    parsed = _parse_datetime(reading.received_at, "received_at")
    utc_received = (
        parsed.replace(tzinfo=timezone.utc)
        if parsed.tzinfo is None
        else parsed.astimezone(timezone.utc)
    )
    return (1, utc_received, idx)


def normalize_telemetry_batch(
    readings: list[RawTelemetryReading],
    *,
    meter_parameter: MeterParameterContract,
    mapping: MeterParameterMappingRule,
    measurement_parameter: MeasurementParameterBounds | None = None,
    allow_draft: bool = False,
) -> list[NormalizedTelemetrySample]:
    """Normalize a batch of readings and resolve duplicate timestamps via `dedup_policy`.

    Supported `dedup_policy` values on `MeterParameter`:
    - `latest_wins`: selects the sample with the latest `received_at` (or last input index)
      and appends `DUPLICATE_TIMESTAMP_RESOLVED_LATEST` without invalidating valid points.
    - `flag_conflict`: identical retries emit one sample flagged `DUPLICATE_TIMESTAMP_IDENTICAL`;
      conflicting duplicates with differing raw/normalized values or qualities emit an
      `invalid` sample flagged `DUPLICATE_TIMESTAMP_CONFLICT` while preserving values.
    """
    _validate_configs(
        meter_parameter=meter_parameter,
        mapping=mapping,
        measurement_parameter=measurement_parameter,
        allow_draft=allow_draft,
    )
    if meter_parameter.dedup_policy not in ("latest_wins", "flag_conflict"):
        raise TelemetryNormalizationConfigError(
            f"Unsupported dedup_policy '{meter_parameter.dedup_policy}'."
        )

    grouped: dict[
        datetime,
        list[tuple[int, RawTelemetryReading, NormalizedTelemetrySample]],
    ] = defaultdict(list)

    for idx, reading in enumerate(readings):
        sample = normalize_telemetry_reading(
            reading,
            meter_parameter=meter_parameter,
            mapping=mapping,
            measurement_parameter=measurement_parameter,
            allow_draft=allow_draft,
        )
        grouped[sample.timestamp_utc].append((idx, reading, sample))

    resolved: list[NormalizedTelemetrySample] = []
    for timestamp_utc in sorted(grouped):
        candidates = grouped[timestamp_utc]
        if len(candidates) == 1:
            resolved.append(candidates[0][2])
            continue

        ordered = sorted(candidates, key=_arrival_sort_key)
        winner = ordered[-1][2]

        if meter_parameter.dedup_policy == "latest_wins":
            flags = list(winner.validation_flags)
            if "DUPLICATE_TIMESTAMP_RESOLVED_LATEST" not in flags:
                flags.append("DUPLICATE_TIMESTAMP_RESOLVED_LATEST")
            resolved.append(winner.model_copy(update={"validation_flags": flags}))
            continue

        distinct_outcomes = {
            (c[2].raw_value, c[2].normalized_value, c[2].quality_status)
            for c in ordered
        }
        flags = list(winner.validation_flags)
        if len(distinct_outcomes) == 1:
            if "DUPLICATE_TIMESTAMP_IDENTICAL" not in flags:
                flags.append("DUPLICATE_TIMESTAMP_IDENTICAL")
            resolved.append(winner.model_copy(update={"validation_flags": flags}))
        else:
            if "DUPLICATE_TIMESTAMP_CONFLICT" not in flags:
                flags.append("DUPLICATE_TIMESTAMP_CONFLICT")
            resolved.append(
                winner.model_copy(
                    update={
                        "quality_status": "invalid",
                        "validation_flags": flags,
                    }
                )
            )

    return resolved
