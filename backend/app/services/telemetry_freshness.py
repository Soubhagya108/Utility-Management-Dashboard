"""Provider-independent telemetry freshness and offline evaluation service.

Evaluates whether telemetry for a logical MeterParameter is fresh, delayed,
stale, offline, or unknown using MeterParameter timing configuration,
optional explicit policy parameters, normalized telemetry observations, and
diagnostic error counts.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

from sqlalchemy.orm import Session

from app.models.meter import MeterParameter
from app.schemas._validators import require_timezone_aware
from app.schemas.electricity_measurement import QualityStatus
from app.schemas.telemetry_health import (
    TelemetryFreshnessPolicy,
    TelemetryHealthDiagnosticCode,
    TelemetryHealthEvaluation,
    TelemetryHealthStatus,
    TelemetryThresholdSnapshot,
)
from app.schemas.telemetry_ingestion import TelemetryBatchProcessingResult
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_mapping_resolver import (
    preload_parameters_with_mappings,
    preload_telemetry_sources,
)


_MAPPING_FAILURE_STATUSES = frozenset(
    {
        "missing_mapping",
        "conflicting_mappings",
        "invalid_mapping_configuration",
        "series_mismatch",
    }
)


def _coerce_aware_utc(value: datetime | str, field_name: str) -> datetime:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise MasterDataValidationError(f"{field_name} must not be empty.")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise MasterDataValidationError(
                f"{field_name} is not a valid ISO-8601 timestamp."
            ) from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise MasterDataValidationError(
            f"{field_name} must be a datetime or ISO-8601 string."
        )

    try:
        aware = require_timezone_aware(parsed, field_name)
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc
    return aware.astimezone(timezone.utc)


def _to_utc_dt(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def _validate_and_compute_cutoffs(
    *,
    expected_interval_seconds: int | None,
    grace_period_seconds: int | None,
    freshness_stale_seconds: int | None,
    offline_timeout_seconds: int | None,
    max_clock_skew_seconds: int,
) -> tuple[TelemetryThresholdSnapshot, str | None, bool]:
    """Validate timing thresholds without inventing universal constants.

    Returns `(snapshot, config_error_reason, has_missing_config)`.
    """
    if max_clock_skew_seconds < 0:
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=0,
            ),
            "max_clock_skew_seconds must be >= 0.",
            False,
        )

    for label, val in (
        ("expected_interval_seconds", expected_interval_seconds),
        ("freshness_stale_seconds", freshness_stale_seconds),
        ("offline_timeout_seconds", offline_timeout_seconds),
    ):
        if val is not None and val <= 0:
            return (
                TelemetryThresholdSnapshot(
                    expected_interval_seconds=expected_interval_seconds,
                    grace_period_seconds=grace_period_seconds,
                    freshness_stale_seconds=freshness_stale_seconds,
                    offline_timeout_seconds=offline_timeout_seconds,
                    max_clock_skew_seconds=max_clock_skew_seconds,
                ),
                f"{label} must be > 0 when configured.",
                False,
            )

    if grace_period_seconds is not None and grace_period_seconds < 0:
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            "grace_period_seconds must be >= 0.",
            False,
        )

    if (
        offline_timeout_seconds is not None
        and freshness_stale_seconds is not None
        and offline_timeout_seconds < freshness_stale_seconds
    ):
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            "offline_timeout_seconds must be >= freshness_stale_seconds.",
            False,
        )

    if (
        freshness_stale_seconds is not None
        and expected_interval_seconds is not None
        and freshness_stale_seconds < expected_interval_seconds
    ):
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            "freshness_stale_seconds must be >= expected_interval_seconds.",
            False,
        )

    if (
        offline_timeout_seconds is not None
        and expected_interval_seconds is not None
        and offline_timeout_seconds < expected_interval_seconds
    ):
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            "offline_timeout_seconds must be >= expected_interval_seconds.",
            False,
        )

    if grace_period_seconds is not None and expected_interval_seconds is None:
        return (
            TelemetryThresholdSnapshot(
                expected_interval_seconds=expected_interval_seconds,
                grace_period_seconds=grace_period_seconds,
                freshness_stale_seconds=freshness_stale_seconds,
                offline_timeout_seconds=offline_timeout_seconds,
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            "grace_period_seconds requires expected_interval_seconds to be configured.",
            False,
        )

    if (
        expected_interval_seconds is None
        and freshness_stale_seconds is None
        and offline_timeout_seconds is None
    ):
        return (
            TelemetryThresholdSnapshot(
                max_clock_skew_seconds=max_clock_skew_seconds,
            ),
            None,
            True,
        )

    delayed_cutoff_seconds: int | None = None
    if grace_period_seconds is not None and expected_interval_seconds is not None:
        explicit_grace_end = expected_interval_seconds + grace_period_seconds
        if (
            freshness_stale_seconds is not None
            and explicit_grace_end > freshness_stale_seconds
        ):
            return (
                TelemetryThresholdSnapshot(
                    expected_interval_seconds=expected_interval_seconds,
                    grace_period_seconds=grace_period_seconds,
                    freshness_stale_seconds=freshness_stale_seconds,
                    offline_timeout_seconds=offline_timeout_seconds,
                    max_clock_skew_seconds=max_clock_skew_seconds,
                ),
                "expected_interval_seconds + grace_period_seconds must not exceed "
                "freshness_stale_seconds.",
                False,
            )
        if (
            offline_timeout_seconds is not None
            and explicit_grace_end > offline_timeout_seconds
        ):
            return (
                TelemetryThresholdSnapshot(
                    expected_interval_seconds=expected_interval_seconds,
                    grace_period_seconds=grace_period_seconds,
                    freshness_stale_seconds=freshness_stale_seconds,
                    offline_timeout_seconds=offline_timeout_seconds,
                    max_clock_skew_seconds=max_clock_skew_seconds,
                ),
                "expected_interval_seconds + grace_period_seconds must not exceed "
                "offline_timeout_seconds.",
                False,
            )
        delayed_cutoff_seconds = explicit_grace_end
    elif expected_interval_seconds is not None and freshness_stale_seconds is not None:
        # Without an explicit grace_period_seconds override, the interval between
        # expected_interval_seconds and freshness_stale_seconds serves as grace.
        delayed_cutoff_seconds = freshness_stale_seconds

    snapshot = TelemetryThresholdSnapshot(
        expected_interval_seconds=expected_interval_seconds,
        grace_period_seconds=grace_period_seconds,
        delayed_cutoff_seconds=delayed_cutoff_seconds,
        freshness_stale_seconds=freshness_stale_seconds,
        offline_timeout_seconds=offline_timeout_seconds,
        max_clock_skew_seconds=max_clock_skew_seconds,
    )
    return snapshot, None, False


def evaluate_parameter_freshness(
    *,
    meter_id: str,
    meter_parameter_id: int,
    parameter_code: str,
    evaluated_at: datetime | str,
    samples: Sequence[NormalizedTelemetrySample] = (),
    expected_interval_seconds: int | None = None,
    freshness_stale_seconds: int | None = None,
    offline_timeout_seconds: int | None = None,
    policy: TelemetryFreshnessPolicy | None = None,
    source_id: str | None = None,
    meter_is_active: bool = True,
    parameter_is_active: bool = True,
    source_is_active: bool = True,
    mapping_failure_count: int = 0,
    provider_error_count: int = 0,
    extra_unusable_sample_count: int = 0,
) -> TelemetryHealthEvaluation:
    """Evaluate telemetry health deterministically for one logical meter parameter.

    Rules:
    - All timestamp comparisons run in UTC against the explicit `evaluated_at`.
    - Invalid/missing/offline/stale samples never advance `latest_usable_timestamp_utc`
      and therefore cannot make an unhealthy meter appear fresh or delayed.
    - Missing thresholds produce `health_status='unknown'` (`MISSING_FRESHNESS_CONFIG`)
      rather than inventing universal reporting intervals.
    """
    if mapping_failure_count < 0 or provider_error_count < 0 or extra_unusable_sample_count < 0:
        raise MasterDataValidationError("Diagnostic failure counts must be >= 0.")

    evaluated_at_utc = _coerce_aware_utc(evaluated_at, "evaluated_at")
    active_policy = policy or TelemetryFreshnessPolicy()

    thresholds, config_error, missing_config = _validate_and_compute_cutoffs(
        expected_interval_seconds=expected_interval_seconds,
        grace_period_seconds=active_policy.grace_period_seconds,
        freshness_stale_seconds=freshness_stale_seconds,
        offline_timeout_seconds=offline_timeout_seconds,
        max_clock_skew_seconds=active_policy.max_clock_skew_seconds,
    )

    relevant_samples = [
        sample
        for sample in samples
        if sample.meter_id == meter_id
        and sample.parameter_code == parameter_code
        and (source_id is None or sample.source_id == source_id)
    ]

    usable_samples: list[NormalizedTelemetrySample] = []
    unusable_samples: list[NormalizedTelemetrySample] = []
    for sample in relevant_samples:
        if sample.is_usable_for_official_kpi:
            usable_samples.append(sample)
        else:
            unusable_samples.append(sample)

    usable_timestamps = sorted(_to_utc_dt(s.timestamp_utc) for s in usable_samples)
    latest_usable_ts = usable_timestamps[-1] if usable_timestamps else None

    all_received_sorted = sorted(
        relevant_samples,
        key=lambda s: _to_utc_dt(s.timestamp_utc),
    )
    latest_received_sample = all_received_sorted[-1] if all_received_sorted else None
    latest_received_ts = (
        _to_utc_dt(latest_received_sample.timestamp_utc)
        if latest_received_sample is not None
        else None
    )
    latest_quality: QualityStatus | None = (
        latest_received_sample.quality_status
        if latest_received_sample is not None
        else None
    )

    usable_count = len(usable_samples)
    unusable_count = len(unusable_samples) + extra_unusable_sample_count

    flags: list[str] = []
    if unusable_count > 0:
        flags.append("INVALID_READINGS_PRESENT")
        if any(s.quality_status == "offline" for s in unusable_samples):
            flags.append("PROVIDER_REPORTED_OFFLINE")
        if any(s.quality_status == "stale" for s in unusable_samples):
            flags.append("PROVIDER_REPORTED_STALE")
    if mapping_failure_count > 0:
        flags.append("MAPPING_ERRORS_PRESENT")
    if provider_error_count > 0:
        flags.append("PROVIDER_ERRORS_PRESENT")
    if freshness_stale_seconds is None and not missing_config:
        flags.append("STALE_THRESHOLD_NOT_CONFIGURED")
    if offline_timeout_seconds is None and not missing_config:
        flags.append("OFFLINE_THRESHOLD_NOT_CONFIGURED")

    # 1. Inactive entity checks take precedence so deactivated assets are not reported healthy.
    if not meter_is_active:
        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="INACTIVE_METER",
            diagnostic_flags=flags,
            reason=f"Meter '{meter_id}' is inactive; telemetry health is not monitored.",
            latest_usable_timestamp_utc=latest_usable_ts,
            latest_received_timestamp_utc=latest_received_ts,
            latest_observed_quality_status=latest_quality,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=unusable_count,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    if not parameter_is_active:
        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="INACTIVE_METER_PARAMETER",
            diagnostic_flags=flags,
            reason=(
                f"Meter parameter '{meter_parameter_id}' ('{parameter_code}') "
                "is inactive."
            ),
            latest_usable_timestamp_utc=latest_usable_ts,
            latest_received_timestamp_utc=latest_received_ts,
            latest_observed_quality_status=latest_quality,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=unusable_count,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    if not source_is_active:
        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="INACTIVE_TELEMETRY_SOURCE",
            diagnostic_flags=flags,
            reason="Referenced telemetry source is inactive.",
            latest_usable_timestamp_utc=latest_usable_ts,
            latest_received_timestamp_utc=latest_received_ts,
            latest_observed_quality_status=latest_quality,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=unusable_count,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    # 2. Invalid or missing timing configuration cannot classify freshness reliably.
    if config_error is not None:
        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="INVALID_FRESHNESS_CONFIG",
            diagnostic_flags=flags,
            reason=config_error,
            latest_usable_timestamp_utc=latest_usable_ts,
            latest_received_timestamp_utc=latest_received_ts,
            latest_observed_quality_status=latest_quality,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=unusable_count,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    if missing_config:
        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="MISSING_FRESHNESS_CONFIG",
            diagnostic_flags=flags,
            reason=(
                "No expected_interval_seconds, freshness_stale_seconds, or "
                "offline_timeout_seconds configured on meter parameter."
            ),
            latest_usable_timestamp_utc=latest_usable_ts,
            latest_received_timestamp_utc=latest_received_ts,
            latest_observed_quality_status=latest_quality,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=unusable_count,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    # 3. Handle missing usable readings while preserving exact failure cause.
    if latest_usable_ts is None:
        if provider_error_count > 0 and unusable_count == 0:
            return TelemetryHealthEvaluation(
                meter_id=meter_id,
                meter_parameter_id=meter_parameter_id,
                parameter_code=parameter_code,
                source_id=source_id,
                evaluated_at_utc=evaluated_at_utc,
                health_status="unknown",
                diagnostic_code="PROVIDER_FAILURE",
                diagnostic_flags=flags,
                reason="Provider failure prevented telemetry retrieval.",
                latest_usable_timestamp_utc=None,
                latest_received_timestamp_utc=latest_received_ts,
                latest_observed_quality_status=latest_quality,
                usable_sample_count=0,
                invalid_or_unusable_sample_count=0,
                mapping_failure_count=mapping_failure_count,
                provider_error_count=provider_error_count,
                thresholds=thresholds,
            )

        if mapping_failure_count > 0 and unusable_count == 0:
            return TelemetryHealthEvaluation(
                meter_id=meter_id,
                meter_parameter_id=meter_parameter_id,
                parameter_code=parameter_code,
                source_id=source_id,
                evaluated_at_utc=evaluated_at_utc,
                health_status="unknown",
                diagnostic_code="MAPPING_FAILURE",
                diagnostic_flags=flags,
                reason="Mapping resolution/configuration failure prevented telemetry processing.",
                latest_usable_timestamp_utc=None,
                latest_received_timestamp_utc=latest_received_ts,
                latest_observed_quality_status=latest_quality,
                usable_sample_count=0,
                invalid_or_unusable_sample_count=0,
                mapping_failure_count=mapping_failure_count,
                provider_error_count=provider_error_count,
                thresholds=thresholds,
            )

        if unusable_count > 0:
            # Explicit provider-reported offline sample is classified offline, whereas
            # invalid/missing/stale-only readings cannot prove healthy or offline comm.
            status: TelemetryHealthStatus = (
                "offline" if latest_quality == "offline" else "unknown"
            )
            return TelemetryHealthEvaluation(
                meter_id=meter_id,
                meter_parameter_id=meter_parameter_id,
                parameter_code=parameter_code,
                source_id=source_id,
                evaluated_at_utc=evaluated_at_utc,
                health_status=status,
                diagnostic_code="ONLY_INVALID_TELEMETRY",
                diagnostic_flags=flags,
                reason=(
                    f"Received {unusable_count} unusable/invalid telemetry record(s) "
                    "and zero valid readings."
                ),
                latest_usable_timestamp_utc=None,
                latest_received_timestamp_utc=latest_received_ts,
                latest_observed_quality_status=latest_quality,
                usable_sample_count=0,
                invalid_or_unusable_sample_count=unusable_count,
                mapping_failure_count=mapping_failure_count,
                provider_error_count=provider_error_count,
                thresholds=thresholds,
            )

        # No readings received at all (and not blocked by provider/mapping failures).
        if (
            active_policy.observation_window_start_utc is not None
            and offline_timeout_seconds is not None
        ):
            window_span = Decimal(
                str(
                    (
                        evaluated_at_utc - active_policy.observation_window_start_utc
                    ).total_seconds()
                )
            )
            if window_span > Decimal(offline_timeout_seconds):
                return TelemetryHealthEvaluation(
                    meter_id=meter_id,
                    meter_parameter_id=meter_parameter_id,
                    parameter_code=parameter_code,
                    source_id=source_id,
                    evaluated_at_utc=evaluated_at_utc,
                    health_status="offline",
                    diagnostic_code="NO_TELEMETRY_RECEIVED",
                    diagnostic_flags=flags,
                    reason=(
                        "No telemetry received within the observed lookback window "
                        f"({window_span}s > offline_timeout_seconds={offline_timeout_seconds}s)."
                    ),
                    latest_usable_timestamp_utc=None,
                    latest_received_timestamp_utc=None,
                    latest_observed_quality_status=None,
                    usable_sample_count=0,
                    invalid_or_unusable_sample_count=0,
                    mapping_failure_count=mapping_failure_count,
                    provider_error_count=provider_error_count,
                    thresholds=thresholds,
                )

        return TelemetryHealthEvaluation(
            meter_id=meter_id,
            meter_parameter_id=meter_parameter_id,
            parameter_code=parameter_code,
            source_id=source_id,
            evaluated_at_utc=evaluated_at_utc,
            health_status="unknown",
            diagnostic_code="NO_TELEMETRY_RECEIVED",
            diagnostic_flags=flags,
            reason="No telemetry readings received for evaluation.",
            latest_usable_timestamp_utc=None,
            latest_received_timestamp_utc=None,
            latest_observed_quality_status=None,
            usable_sample_count=0,
            invalid_or_unusable_sample_count=0,
            mapping_failure_count=mapping_failure_count,
            provider_error_count=provider_error_count,
            thresholds=thresholds,
        )

    # 4. Evaluate age of latest valid/usable telemetry against UTC evaluation timestamp.
    raw_age = Decimal(str((evaluated_at_utc - latest_usable_ts).total_seconds()))
    clock_skew_seconds: Decimal | None = None
    effective_age = raw_age

    if raw_age < Decimal("0"):
        skew = -raw_age
        clock_skew_seconds = skew
        flags.append("CLOCK_SKEW_DETECTED")
        if skew > Decimal(active_policy.max_clock_skew_seconds):
            return TelemetryHealthEvaluation(
                meter_id=meter_id,
                meter_parameter_id=meter_parameter_id,
                parameter_code=parameter_code,
                source_id=source_id,
                evaluated_at_utc=evaluated_at_utc,
                health_status="unknown",
                diagnostic_code="FUTURE_TIMESTAMP_EXCEEDS_CLOCK_SKEW",
                diagnostic_flags=flags,
                reason=(
                    f"Latest usable timestamp {latest_usable_ts.isoformat()} is {skew}s "
                    f"ahead of evaluated_at_utc (max_clock_skew_seconds="
                    f"{active_policy.max_clock_skew_seconds}s)."
                ),
                latest_usable_timestamp_utc=latest_usable_ts,
                latest_received_timestamp_utc=latest_received_ts,
                latest_observed_quality_status=latest_quality,
                age_seconds=raw_age,
                clock_skew_seconds=skew,
                usable_sample_count=usable_count,
                invalid_or_unusable_sample_count=unusable_count,
                mapping_failure_count=mapping_failure_count,
                provider_error_count=provider_error_count,
                thresholds=thresholds,
            )
        effective_age = Decimal("0")

    # Classify strictly using configured boundaries (never invented defaults).
    delayed_cutoff = thresholds.delayed_cutoff_seconds
    health_status: TelemetryHealthStatus
    diagnostic_code: TelemetryHealthDiagnosticCode
    reason: str

    if (
        offline_timeout_seconds is not None
        and effective_age > Decimal(offline_timeout_seconds)
    ):
        health_status = "offline"
        diagnostic_code = "TELEMETRY_OFFLINE"
        reason = (
            f"Latest usable reading is {effective_age}s old, exceeding "
            f"offline_timeout_seconds ({offline_timeout_seconds}s)."
        )
    elif (
        expected_interval_seconds is not None
        and effective_age <= Decimal(expected_interval_seconds)
    ):
        health_status = "fresh"
        diagnostic_code = "HEALTHY_FRESH"
        reason = (
            f"Latest usable reading is {effective_age}s old, within "
            f"expected_interval_seconds ({expected_interval_seconds}s)."
        )
    elif (
        delayed_cutoff is not None
        and effective_age <= Decimal(delayed_cutoff)
    ):
        health_status = "delayed"
        diagnostic_code = "DELAYED_WITHIN_GRACE"
        reason = (
            f"Latest usable reading is {effective_age}s old, beyond "
            f"expected_interval_seconds ({expected_interval_seconds}s) but within "
            f"grace cutoff ({delayed_cutoff}s)."
        )
    elif (
        freshness_stale_seconds is not None
        and expected_interval_seconds is None
        and effective_age <= Decimal(freshness_stale_seconds)
    ):
        health_status = "fresh"
        diagnostic_code = "HEALTHY_FRESH"
        reason = (
            f"Latest usable reading is {effective_age}s old, within "
            f"freshness_stale_seconds ({freshness_stale_seconds}s)."
        )
    elif (
        freshness_stale_seconds is not None
        and effective_age > Decimal(freshness_stale_seconds)
    ) or (
        delayed_cutoff is not None
        and effective_age > Decimal(delayed_cutoff)
    ):
        health_status = "stale"
        diagnostic_code = "TELEMETRY_STALE"
        stale_ref = (
            delayed_cutoff
            if delayed_cutoff is not None and active_policy.grace_period_seconds is not None
            else freshness_stale_seconds
        )
        reason = (
            f"Latest usable reading is {effective_age}s old, exceeding "
            f"freshness/grace threshold ({stale_ref}s)."
        )
    elif offline_timeout_seconds is not None and effective_age <= Decimal(offline_timeout_seconds):
        # Only offline_timeout_seconds was configured (no expected/stale threshold):
        # age is not offline, but cannot positively verify freshness/staleness.
        health_status = "unknown"
        diagnostic_code = "MISSING_FRESHNESS_CONFIG"
        reason = (
            f"Latest usable reading is {effective_age}s old (<= offline_timeout_seconds "
            f"{offline_timeout_seconds}s), but no expected_interval_seconds or "
            "freshness_stale_seconds is configured."
        )
    else:
        # Only expected_interval_seconds configured and age > expected_interval_seconds
        # with neither grace nor stale/offline thresholds configured.
        health_status = "unknown"
        diagnostic_code = "MISSING_FRESHNESS_CONFIG"
        reason = (
            f"Latest usable reading is {effective_age}s old (> expected_interval_seconds "
            f"{expected_interval_seconds}s), and neither grace_period_seconds, "
            "freshness_stale_seconds, nor offline_timeout_seconds is configured."
        )

    return TelemetryHealthEvaluation(
        meter_id=meter_id,
        meter_parameter_id=meter_parameter_id,
        parameter_code=parameter_code,
        source_id=source_id,
        evaluated_at_utc=evaluated_at_utc,
        health_status=health_status,
        diagnostic_code=diagnostic_code,
        diagnostic_flags=flags,
        reason=reason,
        latest_usable_timestamp_utc=latest_usable_ts,
        latest_received_timestamp_utc=latest_received_ts,
        latest_observed_quality_status=latest_quality,
        age_seconds=effective_age,
        clock_skew_seconds=clock_skew_seconds,
        usable_sample_count=usable_count,
        invalid_or_unusable_sample_count=unusable_count,
        mapping_failure_count=mapping_failure_count,
        provider_error_count=provider_error_count,
        thresholds=thresholds,
    )


def _extract_batch_diagnostics_for_parameter(
    mp: MeterParameter,
    *,
    batch_result: TelemetryBatchProcessingResult | None,
    source_id: str | None,
) -> tuple[list[NormalizedTelemetrySample], int, int, int]:
    """Extract normalized samples and diagnostic counts for one MeterParameter."""
    if batch_result is None:
        return [], 0, 0, 0

    samples = list(batch_result.normalized_samples)
    mapping_failures = 0
    extra_unusable = 0
    mapped_sources = {m.source_id for m in mp.mappings}

    for outcome in batch_result.record_outcomes:
        if outcome.meter_parameter_id != mp.id:
            continue
        if source_id is not None and outcome.source_id != source_id:
            continue
        if outcome.status in _MAPPING_FAILURE_STATUSES:
            mapping_failures += 1
        elif outcome.status == "malformed_timestamp":
            extra_unusable += 1

    provider_errors = 0
    for err in batch_result.provider_errors:
        if source_id is not None:
            if err.source_id == source_id:
                provider_errors += 1
        elif not mapped_sources or err.source_id in mapped_sources:
            provider_errors += 1

    return samples, mapping_failures, provider_errors, extra_unusable


def _resolve_source_active_flag(
    db: Session,
    mp: MeterParameter,
    *,
    source_id: str | None,
    preloaded_sources: dict[str, object],
) -> bool:
    if source_id is not None:
        src = preloaded_sources.get(source_id)
        if src is None:
            for mapping in mp.mappings:
                if mapping.source_id == source_id and mapping.source is not None:
                    return bool(mapping.source.is_active)
            loaded = preload_telemetry_sources(db, [source_id])
            src = loaded.get(source_id)
        return bool(getattr(src, "is_active", False))

    active_mappings = [m for m in mp.mappings if m.is_active]
    if active_mappings:
        return any(m.source is not None and m.source.is_active for m in active_mappings)
    return True


def evaluate_meter_parameter_health(
    db: Session,
    *,
    meter_parameter_id: int,
    evaluated_at: datetime | str,
    samples: Sequence[NormalizedTelemetrySample] = (),
    batch_result: TelemetryBatchProcessingResult | None = None,
    source_id: str | None = None,
    policy: TelemetryFreshnessPolicy | None = None,
) -> TelemetryHealthEvaluation:
    """Load one MeterParameter from DB and evaluate its telemetry health."""
    results = evaluate_meter_parameters_health(
        db,
        meter_parameter_ids=[meter_parameter_id],
        evaluated_at=evaluated_at,
        samples=samples,
        batch_result=batch_result,
        source_id=source_id,
        policy=policy,
    )
    return results[0]


def evaluate_meter_parameters_health(
    db: Session,
    *,
    meter_parameter_ids: Sequence[int],
    evaluated_at: datetime | str,
    samples: Sequence[NormalizedTelemetrySample] = (),
    batch_result: TelemetryBatchProcessingResult | None = None,
    source_id: str | None = None,
    policy: TelemetryFreshnessPolicy | None = None,
) -> list[TelemetryHealthEvaluation]:
    """Batch-load MeterParameters (no N+1) and evaluate telemetry health for each."""
    if not meter_parameter_ids:
        return []

    evaluated_at_utc = _coerce_aware_utc(evaluated_at, "evaluated_at")
    normalized_source_id: str | None = None
    if source_id is not None:
        normalized_source_id = source_id.strip()
        if not normalized_source_id:
            raise MasterDataValidationError("source_id filter must not be blank.")

    params_by_id = preload_parameters_with_mappings(db, list(meter_parameter_ids))
    missing_ids = [pid for pid in meter_parameter_ids if pid not in params_by_id]
    if missing_ids:
        raise MasterDataNotFoundError(
            f"Meter parameter '{missing_ids[0]}' was not found."
        )

    preloaded_sources = (
        preload_telemetry_sources(db, [normalized_source_id])
        if normalized_source_id is not None
        else {}
    )
    if normalized_source_id is not None and normalized_source_id not in preloaded_sources:
        raise MasterDataNotFoundError(
            f"Telemetry source '{normalized_source_id}' was not found."
        )

    evaluations: list[TelemetryHealthEvaluation] = []
    for pid in meter_parameter_ids:
        mp = params_by_id[pid]
        meter_active = bool(mp.meter.is_active) if mp.meter is not None else True
        source_active = _resolve_source_active_flag(
            db,
            mp,
            source_id=normalized_source_id,
            preloaded_sources=preloaded_sources,
        )

        if batch_result is not None:
            (
                batch_samples,
                mapping_failures,
                provider_errors,
                extra_unusable,
            ) = _extract_batch_diagnostics_for_parameter(
                mp,
                batch_result=batch_result,
                source_id=normalized_source_id,
            )
            combined_samples = [*samples, *batch_samples]
        else:
            combined_samples = list(samples)
            mapping_failures = 0
            provider_errors = 0
            extra_unusable = 0

        evaluations.append(
            evaluate_parameter_freshness(
                meter_id=mp.meter_id,
                meter_parameter_id=mp.id,
                parameter_code=mp.parameter_code,
                evaluated_at=evaluated_at_utc,
                samples=combined_samples,
                expected_interval_seconds=mp.expected_interval_seconds,
                freshness_stale_seconds=mp.freshness_stale_seconds,
                offline_timeout_seconds=mp.offline_timeout_seconds,
                policy=policy,
                source_id=normalized_source_id,
                meter_is_active=meter_active,
                parameter_is_active=bool(mp.is_active),
                source_is_active=source_active,
                mapping_failure_count=mapping_failures,
                provider_error_count=provider_errors,
                extra_unusable_sample_count=extra_unusable,
            )
        )

    return evaluations
