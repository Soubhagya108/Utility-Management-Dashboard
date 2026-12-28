"""Provider-independent cumulative register delta and rollover calculation engine.

Converts chronologically ordered cumulative register samples into non-negative
interval consumption values using Decimal arithmetic, reusing MeterParameter
rollover/reset/dedup configuration while preserving original normalized samples.
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol, Sequence

from sqlalchemy.orm import Session

from app.schemas.cumulative_consumption import (
    CumulativeCalculationStatus,
    CumulativeDeltaPolicy,
    CumulativeDiagnosticCode,
    CumulativeIntervalConsumption,
    CumulativeRegisterCalculationResult,
    MeterResetEvent,
)
from app.schemas.meter import DedupPolicy, ResetPolicy, validate_cumulative_parameter_settings
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_mapping_resolver import preload_parameters_with_mappings


class CumulativeMeterParameterConfig(Protocol):
    id: int
    meter_id: str
    parameter_code: str
    target_unit_code: str
    reading_mode: str
    register_max_value: Decimal | None
    rollover_threshold_ratio: Decimal | None
    reset_policy: ResetPolicy
    boundary_tolerance_seconds: int | None
    dedup_policy: DedupPolicy


class CumulativeBoundsConfig(Protocol):
    min_valid_value: Decimal | None
    max_valid_value: Decimal | None


def _to_utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def _check_counter_validity(
    sample: NormalizedTelemetrySample,
    *,
    expected_unit_code: str,
    register_max_value: Decimal | None,
    min_valid_value: Decimal | None,
    max_valid_value: Decimal | None,
) -> tuple[bool, CumulativeDiagnosticCode | None, list[str], str | None]:
    """Validate whether a normalized sample can serve as a cumulative register point."""
    extra_flags: list[str] = []

    if "CONFLICTED_CANONICAL_SAMPLE" in sample.validation_flags:
        return (
            False,
            "CONFLICTING_DUPLICATE_TIMESTAMP",
            [f for f in sample.validation_flags if f != "CONFLICTED_CANONICAL_SAMPLE"]
            or ["VALUE_CONFLICT"],
            f"Canonical sample at {sample.timestamp_utc.isoformat()} is conflicted and "
            "cannot serve as a cumulative baseline.",
        )

    if "NON_KPI_USABLE_SAMPLE" in sample.validation_flags:
        return (
            False,
            "INVALID_INPUT_SAMPLE",
            [f for f in sample.validation_flags if f != "NON_KPI_USABLE_SAMPLE"],
            f"Sample at {sample.timestamp_utc.isoformat()} is marked non-usable for official KPIs.",
        )

    if sample.target_unit_code != expected_unit_code:
        return (
            False,
            "UNIT_MISMATCH",
            ["UNIT_MISMATCH"],
            f"Sample unit '{sample.target_unit_code}' does not match expected "
            f"target unit '{expected_unit_code}'.",
        )

    if sample.quality_status == "missing" or sample.normalized_value is None:
        return (
            False,
            "MISSING_INPUT_VALUE",
            list(sample.validation_flags),
            "Sample is missing a numeric cumulative register value.",
        )

    val = Decimal(sample.normalized_value)

    if register_max_value is not None and val > Decimal(register_max_value):
        return (
            False,
            "COUNTER_ABOVE_REGISTER_MAX",
            [*sample.validation_flags, "COUNTER_ABOVE_REGISTER_MAX"],
            f"Counter value {val} exceeds register_max_value ({register_max_value}).",
        )

    if min_valid_value is not None and val < Decimal(min_valid_value):
        return (
            False,
            "COUNTER_OUT_OF_BOUNDS",
            [*sample.validation_flags, "COUNTER_OUT_OF_BOUNDS"],
            f"Counter value {val} is below min_valid_value ({min_valid_value}).",
        )
    if val < Decimal("0"):
        return (
            False,
            "COUNTER_OUT_OF_BOUNDS",
            [*sample.validation_flags, "NEGATIVE_COUNTER_VALUE"],
            f"Cumulative register value {val} cannot be negative.",
        )
    if max_valid_value is not None and val > Decimal(max_valid_value):
        return (
            False,
            "COUNTER_OUT_OF_BOUNDS",
            [*sample.validation_flags, "COUNTER_OUT_OF_BOUNDS"],
            f"Counter value {val} exceeds max_valid_value ({max_valid_value}).",
        )

    if not sample.is_usable_for_official_kpi:
        return (
            False,
            "INVALID_INPUT_SAMPLE",
            list(sample.validation_flags),
            f"Sample at {sample.timestamp_utc.isoformat()} has non-usable quality "
            f"'{sample.quality_status}'.",
        )

    return True, None, extra_flags, None


def _deduplicate_chronological_samples(
    samples: Sequence[NormalizedTelemetrySample],
    *,
    meter_id: str,
    parameter_code: str,
    dedup_policy: DedupPolicy,
) -> tuple[
    list[NormalizedTelemetrySample],
    list[tuple[datetime, NormalizedTelemetrySample | None, list[str], bool]],
]:
    """Validate ownership, preserve original samples sorted, and collapse exact duplicates.

    Returns `(sorted_preserved_samples, deduplicated_timeline_entries)` where each
    timeline entry is `(ts_utc, winning_sample_or_None_if_conflict, extra_flags, has_conflict)`.
    """
    indexed: list[tuple[datetime, int, NormalizedTelemetrySample]] = []
    for idx, sample in enumerate(samples):
        if sample.meter_id != meter_id or sample.parameter_code != parameter_code:
            raise MasterDataValidationError(
                f"Sample ({sample.meter_id}, {sample.parameter_code}) does not match "
                f"meter parameter ({meter_id}, {parameter_code})."
            )
        ts_utc = _to_utc(sample.timestamp_utc)
        indexed.append((ts_utc, idx, sample.model_copy(update={"timestamp_utc": ts_utc})))

    indexed.sort(key=lambda item: (item[0], item[1]))
    preserved_sorted = [item[2] for item in indexed]

    by_ts: dict[datetime, list[NormalizedTelemetrySample]] = defaultdict(list)
    for ts_utc, _, sample in indexed:
        by_ts[ts_utc].append(sample)

    timeline: list[tuple[datetime, NormalizedTelemetrySample | None, list[str], bool]] = []
    for ts_utc in sorted(by_ts):
        group = by_ts[ts_utc]
        if len(group) == 1:
            timeline.append((ts_utc, group[0], [], False))
            continue

        if dedup_policy == "latest_wins":
            winner = group[-1]
            flags = ["DUPLICATE_TIMESTAMP_RESOLVED_LATEST"]
            timeline.append((ts_utc, winner, flags, False))
            continue

        # dedup_policy == "flag_conflict"
        distinct_values = {
            (
                s.normalized_value,
                s.target_unit_code,
                s.quality_status,
            )
            for s in group
        }
        if len(distinct_values) == 1:
            timeline.append((ts_utc, group[-1], ["DUPLICATE_TIMESTAMP_IDENTICAL"], False))
        else:
            timeline.append((ts_utc, None, ["DUPLICATE_TIMESTAMP_CONFLICT"], True))

    return preserved_sorted, timeline


def _find_matching_reset_events(
    reset_events: Sequence[MeterResetEvent],
    *,
    prev_ts_utc: datetime,
    curr_ts_utc: datetime,
) -> list[MeterResetEvent]:
    return [
        ev
        for ev in reset_events
        if prev_ts_utc < ev.reset_at_utc <= curr_ts_utc
    ]


def compute_cumulative_consumption(
    samples: Sequence[NormalizedTelemetrySample],
    *,
    meter_parameter: CumulativeMeterParameterConfig,
    bounds: CumulativeBoundsConfig | None = None,
    policy: CumulativeDeltaPolicy | None = None,
) -> CumulativeRegisterCalculationResult:
    """Calculate interval consumption deltas from cumulative register samples.

    Enforces Decimal arithmetic, preserves original cumulative samples untouched,
    never assumes every negative delta is a reset or rollover, and rejects
    ambiguous or unconfigured resets/rollovers with explicit `unresolved` results.
    """
    if meter_parameter.reading_mode != "cumulative_register":
        raise MasterDataValidationError(
            f"Cumulative register calculation requires reading_mode='cumulative_register', "
            f"got '{meter_parameter.reading_mode}'."
        )

    try:
        validate_cumulative_parameter_settings(
            reading_mode="cumulative_register",
            register_max_value=meter_parameter.register_max_value,
            rollover_threshold_ratio=meter_parameter.rollover_threshold_ratio,
            reset_policy=meter_parameter.reset_policy,
            boundary_tolerance_seconds=meter_parameter.boundary_tolerance_seconds,
        )
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc

    active_policy = policy or CumulativeDeltaPolicy()
    min_valid = bounds.min_valid_value if bounds is not None else None
    max_valid = bounds.max_valid_value if bounds is not None else None
    expected_unit = meter_parameter.target_unit_code

    preserved_sorted, timeline = _deduplicate_chronological_samples(
        samples,
        meter_id=meter_parameter.meter_id,
        parameter_code=meter_parameter.parameter_code,
        dedup_policy=meter_parameter.dedup_policy,
    )

    intervals: list[CumulativeIntervalConsumption] = []
    prev_valid_ts: datetime | None = None
    prev_valid_val: Decimal | None = None
    skipped_invalid_since_baseline = False

    for ts_utc, sample_or_none, dedup_flags, has_dup_conflict in timeline:
        if has_dup_conflict or sample_or_none is None:
            skipped_invalid_since_baseline = True
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=None,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code="CONFLICTING_DUPLICATE_TIMESTAMP",
                    diagnostic_flags=dedup_flags,
                    reason=(
                        f"Conflicting duplicate register observations at {ts_utc.isoformat()} "
                        "prevented unambiguous baseline or delta evaluation."
                    ),
                )
            )
            continue

        sample = sample_or_none
        is_valid, diag_code, val_flags, val_err = _check_counter_validity(
            sample,
            expected_unit_code=expected_unit,
            register_max_value=meter_parameter.register_max_value,
            min_valid_value=min_valid,
            max_valid_value=max_valid,
        )
        combined_flags = list(dict.fromkeys([*dedup_flags, *val_flags]))

        if not is_valid:
            skipped_invalid_since_baseline = True
            assert diag_code is not None
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=sample.target_unit_code,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=sample.normalized_value,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code=diag_code,
                    diagnostic_flags=combined_flags,
                    reason=val_err or "Invalid cumulative sample skipped.",
                )
            )
            continue

        curr_val = Decimal(sample.normalized_value)  # type: ignore[arg-type]

        if prev_valid_ts is None or prev_valid_val is None:
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=None,
                    previous_value=None,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=None,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="no_baseline",
                    diagnostic_code="FIRST_READING_NO_BASELINE",
                    diagnostic_flags=combined_flags,
                    reason="First valid cumulative reading recorded as baseline; no prior baseline exists.",
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        if skipped_invalid_since_baseline and "INTERMEDIATE_INVALID_SAMPLES_SKIPPED" not in combined_flags:
            combined_flags.append("INTERMEDIATE_INVALID_SAMPLES_SKIPPED")

        gap_seconds = Decimal(str((ts_utc - prev_valid_ts).total_seconds()))
        is_long_gap = (
            active_policy.max_gap_seconds is not None
            and gap_seconds > Decimal(active_policy.max_gap_seconds)
        )
        if is_long_gap and "LONG_DATA_GAP" not in combined_flags:
            combined_flags.append("LONG_DATA_GAP")

        matching_resets = _find_matching_reset_events(
            active_policy.reset_events,
            prev_ts_utc=prev_valid_ts,
            curr_ts_utc=ts_utc,
        )

        # Case 1: Explicit authorized reset event occurred in (prev_valid_ts, ts_utc].
        if len(matching_resets) > 1:
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                    diagnostic_flags=[*combined_flags, "MULTIPLE_RESET_EVENTS_IN_INTERVAL"],
                    reason=(
                        "Multiple reset events fell inside one cumulative interval; "
                        "cannot reconstruct intermediate consumption safely."
                    ),
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        if len(matching_resets) == 1:
            reset_ev = matching_resets[0]
            post_reset = Decimal(reset_ev.post_reset_baseline)
            if curr_val < post_reset:
                intervals.append(
                    CumulativeIntervalConsumption(
                        meter_id=meter_parameter.meter_id,
                        meter_parameter_id=meter_parameter.id,
                        parameter_code=meter_parameter.parameter_code,
                        unit_code=expected_unit,
                        previous_timestamp_utc=prev_valid_ts,
                        previous_value=prev_valid_val,
                        current_timestamp_utc=ts_utc,
                        current_value=curr_val,
                        interval_start_utc=prev_valid_ts,
                        interval_end_utc=ts_utc,
                        consumption_delta=None,
                        calculation_status="unresolved",
                        diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                        diagnostic_flags=[*combined_flags, "CURRENT_BELOW_POST_RESET_BASELINE"],
                        reason=(
                            f"Current reading ({curr_val}) is below post_reset_baseline "
                            f"({post_reset}) after reset at {reset_ev.reset_at_utc.isoformat()}."
                        ),
                    )
                )
            else:
                post_delta = curr_val - post_reset
                if reset_ev.pre_reset_final_value is not None:
                    pre_final = Decimal(reset_ev.pre_reset_final_value)
                    if pre_final < prev_valid_val:
                        intervals.append(
                            CumulativeIntervalConsumption(
                                meter_id=meter_parameter.meter_id,
                                meter_parameter_id=meter_parameter.id,
                                parameter_code=meter_parameter.parameter_code,
                                unit_code=expected_unit,
                                previous_timestamp_utc=prev_valid_ts,
                                previous_value=prev_valid_val,
                                current_timestamp_utc=ts_utc,
                                current_value=curr_val,
                                interval_start_utc=prev_valid_ts,
                                interval_end_utc=ts_utc,
                                consumption_delta=None,
                                calculation_status="unresolved",
                                diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                                diagnostic_flags=[*combined_flags, "PRE_RESET_FINAL_BELOW_PREVIOUS"],
                                reason=(
                                    f"pre_reset_final_value ({pre_final}) is below previous "
                                    f"reading ({prev_valid_val})."
                                ),
                            )
                        )
                        prev_valid_ts = ts_utc
                        prev_valid_val = curr_val
                        skipped_invalid_since_baseline = False
                        continue
                    total_delta = (pre_final - prev_valid_val) + post_delta
                    reset_flags = [*combined_flags, "RESET_WITH_PRE_RESET_FINAL_VALUE"]
                else:
                    total_delta = post_delta
                    reset_flags = [*combined_flags, "PRE_RESET_CONSUMPTION_UNCAPTURED"]

                intervals.append(
                    CumulativeIntervalConsumption(
                        meter_id=meter_parameter.meter_id,
                        meter_parameter_id=meter_parameter.id,
                        parameter_code=meter_parameter.parameter_code,
                        unit_code=expected_unit,
                        previous_timestamp_utc=prev_valid_ts,
                        previous_value=prev_valid_val,
                        current_timestamp_utc=ts_utc,
                        current_value=curr_val,
                        interval_start_utc=prev_valid_ts,
                        interval_end_utc=ts_utc,
                        consumption_delta=total_delta,
                        calculation_status="reset_computed",
                        diagnostic_code="CONFIGURED_RESET_APPLIED",
                        diagnostic_flags=reset_flags,
                        reset_applied=True,
                        rollover_applied=False,
                        reason=(
                            f"Authorized meter reset applied at "
                            f"{reset_ev.reset_at_utc.isoformat()}; calculated delta={total_delta}."
                        ),
                    )
                )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        # Case 2: Non-decreasing cumulative register (normal progression or long gap).
        raw_delta = curr_val - prev_valid_val
        if raw_delta >= Decimal("0"):
            status: CumulativeCalculationStatus = (
                "gap_computed" if is_long_gap else "computed"
            )
            diag: CumulativeDiagnosticCode = (
                "LONG_DATA_GAP_SPAN"
                if is_long_gap
                else ("ZERO_INCREMENT" if raw_delta == Decimal("0") else "NORMAL_INCREMENT")
            )
            msg = (
                f"Cumulative consumption {raw_delta} {expected_unit} computed across long "
                f"data gap ({gap_seconds}s > max_gap_seconds={active_policy.max_gap_seconds}s)."
                if is_long_gap
                else f"Cumulative interval consumption computed as {raw_delta} {expected_unit}."
            )
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=raw_delta,
                    calculation_status=status,
                    diagnostic_code=diag,
                    diagnostic_flags=combined_flags,
                    reason=msg,
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        # Case 3: Negative register change (curr_val < prev_valid_val) without a reset event.
        if meter_parameter.reset_policy != "rollover_wrap":
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                    diagnostic_flags=combined_flags,
                    reason=(
                        f"Register decreased from {prev_valid_val} to {curr_val} under "
                        "reset_policy='flag_unavailable' with no authorized reset event."
                    ),
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        if is_long_gap:
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code="NEGATIVE_DELTA_ACROSS_LONG_GAP",
                    diagnostic_flags=combined_flags,
                    reason=(
                        f"Register decreased from {prev_valid_val} to {curr_val} across a "
                        f"long data gap ({gap_seconds}s > {active_policy.max_gap_seconds}s); "
                        "cannot exclude multiple rollovers or intermediate reset."
                    ),
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        assert meter_parameter.register_max_value is not None
        reg_max = Decimal(meter_parameter.register_max_value)
        ratio = meter_parameter.rollover_threshold_ratio

        if ratio is None and active_policy.require_rollover_threshold_ratio:
            intervals.append(
                CumulativeIntervalConsumption(
                    meter_id=meter_parameter.meter_id,
                    meter_parameter_id=meter_parameter.id,
                    parameter_code=meter_parameter.parameter_code,
                    unit_code=expected_unit,
                    previous_timestamp_utc=prev_valid_ts,
                    previous_value=prev_valid_val,
                    current_timestamp_utc=ts_utc,
                    current_value=curr_val,
                    interval_start_utc=prev_valid_ts,
                    interval_end_utc=ts_utc,
                    consumption_delta=None,
                    calculation_status="unresolved",
                    diagnostic_code="MISSING_ROLLOVER_THRESHOLD_RATIO",
                    diagnostic_flags=combined_flags,
                    reason=(
                        f"Register decreased from {prev_valid_val} to {curr_val}, but "
                        "rollover_threshold_ratio is unset so rollover cannot be verified."
                    ),
                )
            )
            prev_valid_ts = ts_utc
            prev_valid_val = curr_val
            skipped_invalid_since_baseline = False
            continue

        if ratio is not None:
            min_pre_rollover = reg_max * Decimal(ratio)
            if prev_valid_val < min_pre_rollover:
                intervals.append(
                    CumulativeIntervalConsumption(
                        meter_id=meter_parameter.meter_id,
                        meter_parameter_id=meter_parameter.id,
                        parameter_code=meter_parameter.parameter_code,
                        unit_code=expected_unit,
                        previous_timestamp_utc=prev_valid_ts,
                        previous_value=prev_valid_val,
                        current_timestamp_utc=ts_utc,
                        current_value=curr_val,
                        interval_start_utc=prev_valid_ts,
                        interval_end_utc=ts_utc,
                        consumption_delta=None,
                        calculation_status="unresolved",
                        diagnostic_code="ROLLOVER_THRESHOLD_NOT_MET",
                        diagnostic_flags=combined_flags,
                        reason=(
                            f"Previous reading {prev_valid_val} is below rollover threshold "
                            f"{min_pre_rollover} ({ratio} * {reg_max}); decrease to "
                            f"{curr_val} cannot be assumed to be a rollover."
                        ),
                    )
                )
                prev_valid_ts = ts_utc
                prev_valid_val = curr_val
                skipped_invalid_since_baseline = False
                continue
            if curr_val >= min_pre_rollover:
                intervals.append(
                    CumulativeIntervalConsumption(
                        meter_id=meter_parameter.meter_id,
                        meter_parameter_id=meter_parameter.id,
                        parameter_code=meter_parameter.parameter_code,
                        unit_code=expected_unit,
                        previous_timestamp_utc=prev_valid_ts,
                        previous_value=prev_valid_val,
                        current_timestamp_utc=ts_utc,
                        current_value=curr_val,
                        interval_start_utc=prev_valid_ts,
                        interval_end_utc=ts_utc,
                        consumption_delta=None,
                        calculation_status="unresolved",
                        diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                        diagnostic_flags=[*combined_flags, "ROLLOVER_POST_VALUE_TOO_HIGH"],
                        reason=(
                            f"Decrease from {prev_valid_val} to {curr_val} stayed at/above "
                            f"rollover threshold {min_pre_rollover}; cannot confirm rollover wrap."
                        ),
                    )
                )
                prev_valid_ts = ts_utc
                prev_valid_val = curr_val
                skipped_invalid_since_baseline = False
                continue

        wrapped_delta = (reg_max - prev_valid_val) + curr_val
        intervals.append(
            CumulativeIntervalConsumption(
                meter_id=meter_parameter.meter_id,
                meter_parameter_id=meter_parameter.id,
                parameter_code=meter_parameter.parameter_code,
                unit_code=expected_unit,
                previous_timestamp_utc=prev_valid_ts,
                previous_value=prev_valid_val,
                current_timestamp_utc=ts_utc,
                current_value=curr_val,
                interval_start_utc=prev_valid_ts,
                interval_end_utc=ts_utc,
                consumption_delta=wrapped_delta,
                calculation_status="rollover_computed",
                diagnostic_code="ROLLOVER_WRAP_APPLIED",
                diagnostic_flags=combined_flags,
                reset_applied=False,
                rollover_applied=True,
                reason=(
                    f"Configured rollover wrap applied across register_max_value={reg_max} "
                    f"({prev_valid_val} -> {curr_val} = {wrapped_delta} {expected_unit})."
                ),
            )
        )
        prev_valid_ts = ts_utc
        prev_valid_val = curr_val
        skipped_invalid_since_baseline = False

    status_counts: dict[str, int] = defaultdict(int)
    total_consumption = Decimal("0")
    for interval in intervals:
        status_counts[interval.calculation_status] += 1
        if interval.is_usable_for_kpi and interval.consumption_delta is not None:
            total_consumption += interval.consumption_delta

    return CumulativeRegisterCalculationResult(
        meter_id=meter_parameter.meter_id,
        meter_parameter_id=meter_parameter.id,
        parameter_code=meter_parameter.parameter_code,
        unit_code=expected_unit,
        preserved_samples=preserved_sorted,
        intervals=intervals,
        status_counts=dict(status_counts),
        total_computed_consumption=total_consumption,
    )


def compute_meter_parameter_cumulative_consumption(
    db: Session,
    *,
    meter_parameter_id: int,
    samples: Sequence[NormalizedTelemetrySample],
    policy: CumulativeDeltaPolicy | None = None,
) -> CumulativeRegisterCalculationResult:
    """Load one MeterParameter (with MeasurementParameter bounds) and compute deltas."""
    loaded = preload_parameters_with_mappings(db, [meter_parameter_id])
    mp = loaded.get(meter_parameter_id)
    if mp is None:
        raise MasterDataNotFoundError(
            f"Meter parameter '{meter_parameter_id}' was not found."
        )
    return compute_cumulative_consumption(
        samples,
        meter_parameter=mp,
        bounds=mp.parameter,
        policy=policy,
    )
