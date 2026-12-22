"""Unified provider-independent telemetry evaluation and aggregation orchestrator.

Coordinates meter hierarchy loading/validation, raw telemetry ingestion,
normalization, parameter freshness evaluation, cumulative register processing,
and hierarchy aggregation while preserving diagnostics and avoiding N+1 access.
"""

from collections import defaultdict
from datetime import datetime, timedelta
import logging
from typing import Sequence

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.meter import Meter, MeterParameter
from app.models.plant import Plant
from app.schemas.cumulative_consumption import (
    CumulativeIntervalConsumption,
    CumulativeRegisterCalculationResult,
)
from app.schemas.hierarchy_aggregation import (
    AggregationPolicy,
    DEFAULT_NON_ADDITIVE_QUANTITY_TYPES,
    HierarchyValidationReport,
    MeterHierarchyAggregateResult,
    MeterIntervalContribution,
)
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    RecordProcessingOutcome,
    TelemetryBatchProcessingResult,
    TelemetryBatchRequest,
)
from app.schemas.telemetry_orchestration import (
    ExplicitAggregationWindow,
    MAX_ADAPTER_ACQUISITIONS_PER_RUN,
    MAX_RAW_RECORDS_PER_RUN,
    OrchestratedParameterOutcome,
    OrchestrationStatus,
    TelemetryOrchestrationRequest,
    TelemetryOrchestrationResult,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.cumulative_register import compute_cumulative_consumption
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.meter_hierarchy_aggregation import (
    aggregate_cumulative_intervals,
    aggregate_meter_contributions,
    aggregate_normalized_samples_at_instant,
    load_plant_meters_for_aggregation,
    validate_meter_hierarchy,
)
from app.services.telemetry_freshness import evaluate_meter_parameters_health
from app.services.telemetry_ingestion_pipeline import (
    TelemetrySourceAdapter,
    fetch_and_process_telemetry_batches,
    process_raw_telemetry_batch,
)


logger = logging.getLogger("app.services.telemetry_orchestrator")


def _load_plant_and_validate_scope(
    db: Session,
    *,
    request: TelemetryOrchestrationRequest,
) -> list[Meter]:
    """Validate referenced plant/area exist and load plant meters once."""
    try:
        plant = db.get(Plant, request.plant_id)
        if plant is None:
            raise MasterDataNotFoundError(
                f"Plant '{request.plant_id}' was not found."
            )
        if request.scope == "area" and request.area_id is not None:
            area = db.get(Area, request.area_id)
            if area is None:
                raise MasterDataNotFoundError(
                    f"Area '{request.area_id}' was not found."
                )
            if area.plant_id != request.plant_id:
                raise MasterDataValidationError(
                    f"Area '{request.area_id}' does not belong to plant "
                    f"'{request.plant_id}'."
                )
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("Plant/area orchestration lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    return load_plant_meters_for_aggregation(db, plant_id=request.plant_id)


def _select_scope_meters(
    plant_meters: Sequence[Meter],
    *,
    request: TelemetryOrchestrationRequest,
) -> list[Meter]:
    """Resolve candidate meters matching the requested scope without mutating DB."""
    by_id = {meter.meter_id: meter for meter in plant_meters}

    if request.scope == "plant":
        scoped = list(plant_meters)
    elif request.scope == "area":
        scoped = [m for m in plant_meters if m.area_id == request.area_id]
    elif request.scope == "subtree":
        assert request.root_meter_id is not None
        if request.root_meter_id not in by_id:
            raise MasterDataNotFoundError(
                f"Root meter '{request.root_meter_id}' was not found in plant "
                f"'{request.plant_id}'."
            )
        children_by_parent: dict[str, list[str]] = defaultdict(list)
        for meter in plant_meters:
            if meter.parent_meter_id is not None:
                children_by_parent[meter.parent_meter_id].append(meter.meter_id)

        selected_ids: list[str] = []
        visited: set[str] = set()
        queue = [request.root_meter_id]
        while queue:
            curr = queue.pop(0)
            if curr in visited:
                continue
            visited.add(curr)
            if curr in by_id:
                selected_ids.append(curr)
                queue.extend(sorted(children_by_parent.get(curr, ())))
        scoped = [by_id[mid] for mid in sorted(selected_ids)]
    else:
        missing_meters = sorted(set(request.meter_ids) - set(by_id))
        if missing_meters:
            raise MasterDataNotFoundError(
                f"Meter '{missing_meters[0]}' was not found in plant "
                f"'{request.plant_id}'."
            )
        wanted = set(request.meter_ids)
        scoped = [by_id[mid] for mid in sorted(wanted)]

    if request.utility_type is not None:
        scoped = [m for m in scoped if m.utility_type == request.utility_type]

    return scoped


def _select_target_parameters(
    scoped_meters: Sequence[Meter],
    *,
    request: TelemetryOrchestrationRequest,
) -> tuple[list[MeterParameter], dict[int, Meter]]:
    """Extract sorted target MeterParameters and validate explicit parameter filters."""
    all_params: list[MeterParameter] = []
    meter_by_param_id: dict[int, Meter] = {}
    for meter in scoped_meters:
        for mp in meter.parameters:
            all_params.append(mp)
            meter_by_param_id[mp.id] = meter

    if request.target_meter_parameter_ids:
        by_id = {mp.id: mp for mp in all_params}
        missing_ids = [
            pid for pid in request.target_meter_parameter_ids if pid not in by_id
        ]
        if missing_ids:
            raise MasterDataNotFoundError(
                f"Target meter parameter '{missing_ids[0]}' was not found in scope "
                f"for plant '{request.plant_id}'."
            )
        wanted_ids = set(request.target_meter_parameter_ids)
        filtered = [mp for mp in all_params if mp.id in wanted_ids]
    else:
        filtered = list(all_params)

    if request.parameter_codes:
        allowed_codes = set(request.parameter_codes)
        filtered = [mp for mp in filtered if mp.parameter_code in allowed_codes]

    filtered.sort(key=lambda mp: (mp.meter_id, mp.parameter_code, mp.id))
    return filtered, meter_by_param_id


def _validate_prior_baselines(
    request: TelemetryOrchestrationRequest,
    target_params: Sequence[MeterParameter],
) -> None:
    by_id = {mp.id: mp for mp in target_params}
    for pid, baseline_sample in request.prior_cumulative_baselines.items():
        mp = by_id.get(pid)
        if mp is None:
            raise MasterDataValidationError(
                f"prior_cumulative_baselines contains unknown or out-of-scope "
                f"meter_parameter_id '{pid}'."
            )
        if mp.reading_mode != "cumulative_register":
            raise MasterDataValidationError(
                f"prior_cumulative_baselines[{pid}] is only valid for "
                "reading_mode='cumulative_register'."
            )
        if (
            baseline_sample.meter_id != mp.meter_id
            or baseline_sample.parameter_code != mp.parameter_code
        ):
            raise MasterDataValidationError(
                f"prior_cumulative_baselines[{pid}] sample "
                f"({baseline_sample.meter_id}, {baseline_sample.parameter_code}) "
                f"does not match ({mp.meter_id}, {mp.parameter_code})."
            )


def _derive_interval_delta_contributions(
    mp: MeterParameter,
    samples: Sequence[NormalizedTelemetrySample],
) -> tuple[list[MeterIntervalContribution], list[str]]:
    """Convert interval_delta normalized samples into explicit boundary contributions.

    Enforces `MeterParameterMapping.timestamp_convention` and
    `MeterParameter.expected_interval_seconds`: never assumes `point_in_time`
    represents an interval start/end and never invents interval durations.
    """
    mappings_by_id = {m.id: m for m in mp.mappings}
    contributions: list[MeterIntervalContribution] = []
    extra_flags: list[str] = []
    interval_sec = mp.expected_interval_seconds

    for sample in samples:
        flags = list(sample.validation_flags)
        mapping = mappings_by_id.get(sample.mapping_id) if sample.mapping_id is not None else None
        if mapping is None:
            flags.append("MISSING_MAPPING_CONVENTION")
            extra_flags.append("MISSING_MAPPING_CONVENTION")
            contributions.append(
                MeterIntervalContribution(
                    meter_id=sample.meter_id,
                    parameter_code=sample.parameter_code,
                    unit_code=sample.target_unit_code,
                    interval_start_utc=sample.timestamp_utc,
                    interval_end_utc=sample.timestamp_utc,
                    value=sample.normalized_value,
                    is_valid=False,
                    diagnostic_flags=list(dict.fromkeys(flags)),
                    message=(
                        "Cannot establish interval boundaries for interval_delta reading "
                        "without resolved mapping metadata."
                    ),
                )
            )
            continue

        convention = mapping.timestamp_convention
        if convention == "point_in_time":
            flags.append("AMBIGUOUS_POINT_IN_TIME_CONVENTION")
            extra_flags.append("AMBIGUOUS_POINT_IN_TIME_CONVENTION")
            contributions.append(
                MeterIntervalContribution(
                    meter_id=sample.meter_id,
                    parameter_code=sample.parameter_code,
                    unit_code=sample.target_unit_code,
                    interval_start_utc=sample.timestamp_utc,
                    interval_end_utc=sample.timestamp_utc,
                    value=sample.normalized_value,
                    is_valid=False,
                    diagnostic_flags=list(dict.fromkeys(flags)),
                    message=(
                        "Mapping uses timestamp_convention='point_in_time'; refusing to "
                        "assume interval start or end boundaries for interval_delta."
                    ),
                )
            )
            continue

        if convention not in ("interval_start", "interval_end"):
            flags.append("UNKNOWN_TIMESTAMP_CONVENTION")
            extra_flags.append("UNKNOWN_TIMESTAMP_CONVENTION")
            contributions.append(
                MeterIntervalContribution(
                    meter_id=sample.meter_id,
                    parameter_code=sample.parameter_code,
                    unit_code=sample.target_unit_code,
                    interval_start_utc=sample.timestamp_utc,
                    interval_end_utc=sample.timestamp_utc,
                    value=sample.normalized_value,
                    is_valid=False,
                    diagnostic_flags=list(dict.fromkeys(flags)),
                    message=f"Unsupported timestamp_convention '{convention}'.",
                )
            )
            continue

        if interval_sec is None or interval_sec <= 0:
            flags.append("MISSING_EXPECTED_INTERVAL_SECONDS")
            extra_flags.append("MISSING_EXPECTED_INTERVAL_SECONDS")
            contributions.append(
                MeterIntervalContribution(
                    meter_id=sample.meter_id,
                    parameter_code=sample.parameter_code,
                    unit_code=sample.target_unit_code,
                    interval_start_utc=sample.timestamp_utc,
                    interval_end_utc=sample.timestamp_utc,
                    value=sample.normalized_value,
                    is_valid=False,
                    diagnostic_flags=list(dict.fromkeys(flags)),
                    message=(
                        "Cannot establish interval_delta boundaries without positive "
                        "expected_interval_seconds configured on MeterParameter."
                    ),
                )
            )
            continue

        delta = timedelta(seconds=interval_sec)
        if convention == "interval_start":
            c_start = sample.timestamp_utc
            c_end = sample.timestamp_utc + delta
            flags.append("INTERVAL_START_CONVENTION")
        else:
            c_start = sample.timestamp_utc - delta
            c_end = sample.timestamp_utc
            flags.append("INTERVAL_END_CONVENTION")

        contributions.append(
            MeterIntervalContribution(
                meter_id=sample.meter_id,
                parameter_code=sample.parameter_code,
                unit_code=sample.target_unit_code,
                interval_start_utc=c_start,
                interval_end_utc=c_end,
                value=sample.normalized_value,
                is_valid=sample.is_usable_for_official_kpi,
                diagnostic_flags=list(dict.fromkeys(flags)),
                message=(
                    None
                    if sample.is_usable_for_official_kpi
                    else f"Interval reading has non-usable quality '{sample.quality_status}'."
                ),
            )
        )

    return contributions, list(dict.fromkeys(extra_flags))


def _resolve_quantity_type_and_expected_unit(
    params: Sequence[MeterParameter],
) -> tuple[str | None, str | None, bool]:
    """Inspect quantity_type and target_unit_code consistency across meters."""
    unit_codes = {mp.target_unit_code for mp in params}
    quantity_types: set[str] = set()
    for mp in params:
        if mp.target_unit is not None:
            quantity_types.add(mp.target_unit.quantity_type)
        elif mp.parameter is not None and mp.parameter.default_unit is not None:
            quantity_types.add(mp.parameter.default_unit.quantity_type)

    expected_unit = next(iter(unit_codes)) if len(unit_codes) == 1 else None
    quantity_type = next(iter(quantity_types)) if len(quantity_types) == 1 else None
    has_unit_conflict = len(unit_codes) > 1 or len(quantity_types) > 1
    return quantity_type, expected_unit, has_unit_conflict


def _aggregate_parameter_groups(
    *,
    request: TelemetryOrchestrationRequest,
    plant_meters: Sequence[Meter],
    target_params: Sequence[MeterParameter],
    outcomes_by_mp_id: dict[int, OrchestratedParameterOutcome],
) -> tuple[list[MeterHierarchyAggregateResult], list[str]]:
    """Aggregate orchestrated parameter outputs according to reading_mode rules."""
    aggregates: list[MeterHierarchyAggregateResult] = []
    agg_diag_codes: list[str] = []
    policy = request.aggregation_policy or AggregationPolicy()

    params_by_code: dict[str, list[MeterParameter]] = defaultdict(list)
    for mp in target_params:
        params_by_code[mp.parameter_code].append(mp)

    explicitly_filtered_codes = set(request.parameter_codes) | {
        outcomes_by_mp_id[mp.id].parameter_code
        for mp in target_params
        if mp.id in set(request.target_meter_parameter_ids)
    }

    for param_code in sorted(params_by_code):
        code_params = params_by_code[param_code]
        reading_modes = {mp.reading_mode for mp in code_params}
        utility_types = {
            outcomes_by_mp_id[mp.id].utility_type for mp in code_params
        }
        resolved_utility = (
            next(iter(utility_types)) if len(utility_types) == 1 else request.utility_type
        )
        quantity_type, expected_unit, _ = _resolve_quantity_type_and_expected_unit(
            code_params
        )

        # Incompatible reading_modes for the same parameter_code across meters cannot aggregate
        if len(reading_modes) > 1:
            agg_diag_codes.append("INCOMPATIBLE_READING_MODES")
            aggregates.append(
                aggregate_meter_contributions(
                    meters=plant_meters,
                    contributions=[],
                    scope=request.scope,
                    plant_id=request.plant_id,
                    area_id=request.area_id,
                    root_meter_id=request.root_meter_id,
                    meter_ids=request.meter_ids or None,
                    utility_type=resolved_utility,
                    parameter_code=param_code,
                    interval_start_utc=request.start_time_utc,
                    interval_end_utc=request.end_time_utc,
                    expected_unit_code=expected_unit,
                    parameter_quantity_type=quantity_type,
                    policy=policy,
                ).model_copy(
                    update={
                        "quality_state": "invalid",
                        "total_value": None,
                        "diagnostic_codes": ["INCOMPATIBLE_READING_MODES"],
                        "reason": (
                            f"Parameter '{param_code}' mixes incompatible reading_modes "
                            f"{sorted(reading_modes)} across meters."
                        ),
                    }
                )
            )
            continue

        mode = next(iter(reading_modes))

        # Rule 4: state_flag never enters numeric utility totals
        if mode == "state_flag":
            if (
                param_code in explicitly_filtered_codes
                or bool(request.aggregation_windows)
            ):
                agg_diag_codes.append("NON_ADDITIVE_PARAMETER")
                aggregates.append(
                    aggregate_meter_contributions(
                        meters=plant_meters,
                        contributions=[],
                        scope=request.scope,
                        plant_id=request.plant_id,
                        area_id=request.area_id,
                        root_meter_id=request.root_meter_id,
                        meter_ids=request.meter_ids or None,
                        utility_type=resolved_utility,
                        parameter_code=param_code,
                        interval_start_utc=request.start_time_utc,
                        interval_end_utc=request.end_time_utc,
                        expected_unit_code=expected_unit,
                        parameter_quantity_type=quantity_type,
                        parameter_value_semantics="state_flag",
                        policy=policy,
                    )
                )
            else:
                agg_diag_codes.append("STATE_FLAG_EXCLUDED_FROM_AGGREGATION")
            continue

        # Rule 1: cumulative_register aggregation
        if mode == "cumulative_register":
            all_intervals: list[CumulativeIntervalConsumption] = []
            for mp in code_params:
                cum_res = outcomes_by_mp_id[mp.id].cumulative_result
                if cum_res is not None:
                    all_intervals.extend(cum_res.intervals)

            if request.aggregation_windows:
                windows = [
                    (w.start_time_utc, w.end_time_utc)
                    for w in request.aggregation_windows
                ]
            else:
                observed_windows = sorted(
                    {
                        (iv.interval_start_utc, iv.interval_end_utc)
                        for iv in all_intervals
                        if iv.interval_start_utc is not None
                    }
                )
                windows = (
                    observed_windows
                    if observed_windows
                    else [(request.start_time_utc, request.end_time_utc)]
                )

            for win_start, win_end in windows:
                aggregates.append(
                    aggregate_cumulative_intervals(
                        meters=plant_meters,
                        intervals=all_intervals,
                        scope=request.scope,
                        plant_id=request.plant_id,
                        area_id=request.area_id,
                        root_meter_id=request.root_meter_id,
                        meter_ids=request.meter_ids or None,
                        utility_type=resolved_utility,
                        parameter_code=param_code,
                        interval_start_utc=win_start,
                        interval_end_utc=win_end,
                        expected_unit_code=expected_unit,
                        parameter_quantity_type=quantity_type,
                        policy=policy,
                    )
                )
            continue

        # Rule 2: interval_delta aggregation (only when boundaries are reliably established)
        if mode == "interval_delta":
            all_contribs: list[MeterIntervalContribution] = []
            unresolved_contribs: list[MeterIntervalContribution] = []
            for mp in code_params:
                mp_contribs = outcomes_by_mp_id[mp.id].interval_delta_contributions
                for c in mp_contribs:
                    all_contribs.append(c)
                    if not c.is_valid and (
                        "AMBIGUOUS_POINT_IN_TIME_CONVENTION" in c.diagnostic_flags
                        or "MISSING_EXPECTED_INTERVAL_SECONDS" in c.diagnostic_flags
                        or "UNKNOWN_TIMESTAMP_CONVENTION" in c.diagnostic_flags
                        or "MISSING_MAPPING_CONVENTION" in c.diagnostic_flags
                    ):
                        unresolved_contribs.append(c)

            if request.aggregation_windows:
                windows = [
                    (w.start_time_utc, w.end_time_utc)
                    for w in request.aggregation_windows
                ]
            else:
                valid_boundary_windows = sorted(
                    {
                        (c.interval_start_utc, c.interval_end_utc)
                        for c in all_contribs
                        if c.interval_start_utc < c.interval_end_utc
                    }
                )
                windows = (
                    valid_boundary_windows
                    if valid_boundary_windows
                    else [(request.start_time_utc, request.end_time_utc)]
                )

            for win_start, win_end in windows:
                base_agg = aggregate_meter_contributions(
                    meters=plant_meters,
                    contributions=all_contribs,
                    scope=request.scope,
                    plant_id=request.plant_id,
                    area_id=request.area_id,
                    root_meter_id=request.root_meter_id,
                    meter_ids=request.meter_ids or None,
                    utility_type=resolved_utility,
                    parameter_code=param_code,
                    interval_start_utc=win_start,
                    interval_end_utc=win_end,
                    expected_unit_code=expected_unit,
                    parameter_quantity_type=quantity_type,
                    parameter_value_semantics="interval_delta",
                    policy=policy,
                )
                # Ensure unresolved boundary conventions belonging to contributing meters
                # inside [win_start, win_end] prevent false valid/unavailable aggregation.
                relevant_unresolved = [
                    c
                    for c in unresolved_contribs
                    if c.meter_id in set(base_agg.contributing_meter_ids)
                    and win_start <= c.interval_start_utc <= win_end
                ]
                if relevant_unresolved:
                    agg_diag_codes.append("UNRESOLVED_INTERVAL_BOUNDARY")
                    extra_bad_ids = sorted(
                        set(base_agg.invalid_meter_ids)
                        | {c.meter_id for c in relevant_unresolved}
                    )
                    missing_filtered = [
                        mid
                        for mid in base_agg.missing_meter_ids
                        if mid not in set(extra_bad_ids)
                    ]
                    base_agg = base_agg.model_copy(
                        update={
                            "quality_state": "invalid",
                            "total_value": None,
                            "invalid_meter_ids": extra_bad_ids,
                            "missing_meter_ids": missing_filtered,
                            "contributions": [*base_agg.contributions, *relevant_unresolved],
                            "diagnostic_codes": list(
                                dict.fromkeys(
                                    [
                                        *base_agg.diagnostic_codes,
                                        "UNRESOLVED_INTERVAL_BOUNDARY",
                                    ]
                                )
                            ),
                            "reason": (
                                "Interval boundaries could not be reliably established for "
                                "one or more interval_delta readings."
                            ),
                        }
                    )
                aggregates.append(base_agg)
            continue

        # Rule 3: instantaneous aggregation at aligned timestamps
        if (
            not policy.allow_non_additive
            and quantity_type is not None
            and quantity_type.lower() in {q.lower() for q in policy.non_additive_quantity_types}
            and param_code not in explicitly_filtered_codes
        ):
            agg_diag_codes.append("NON_ADDITIVE_PARAMETER")
            continue

        all_inst_samples: list[NormalizedTelemetrySample] = []
        for mp in code_params:
            all_inst_samples.extend(outcomes_by_mp_id[mp.id].normalized_samples)

        if request.instant_timestamps_utc:
            instants = sorted(set(request.instant_timestamps_utc))
        else:
            observed_instants = sorted({s.timestamp_utc for s in all_inst_samples})
            if observed_instants:
                instants = observed_instants
            elif (
                not policy.allow_non_additive
                and quantity_type is not None
                and quantity_type.lower() in {q.lower() for q in DEFAULT_NON_ADDITIVE_QUANTITY_TYPES}
            ):
                instants = [request.evaluated_at_utc]
            else:
                instants = [request.evaluated_at_utc]

        for ts_utc in instants:
            aggregates.append(
                aggregate_normalized_samples_at_instant(
                    meters=plant_meters,
                    samples=all_inst_samples,
                    scope=request.scope,
                    plant_id=request.plant_id,
                    area_id=request.area_id,
                    root_meter_id=request.root_meter_id,
                    meter_ids=request.meter_ids or None,
                    utility_type=resolved_utility,
                    parameter_code=param_code,
                    timestamp_utc=ts_utc,
                    expected_unit_code=expected_unit,
                    parameter_quantity_type=quantity_type,
                    parameter_value_semantics="instantaneous",
                    policy=policy,
                )
            )

    aggregates.sort(
        key=lambda a: (a.parameter_code, a.interval_start_utc, a.interval_end_utc)
    )
    return aggregates, list(dict.fromkeys(agg_diag_codes))


def _execute_core_orchestration(
    db: Session,
    *,
    request: TelemetryOrchestrationRequest,
    batch_result: TelemetryBatchProcessingResult,
    plant_meters: Sequence[Meter],
    target_params: Sequence[MeterParameter],
    meter_by_param_id: dict[int, Meter],
    hierarchy_validation: HierarchyValidationReport,
) -> TelemetryOrchestrationResult:
    """Partition mixed batches, evaluate health, compute deltas, and aggregate."""
    samples_by_key: dict[tuple[str, str], list[NormalizedTelemetrySample]] = defaultdict(list)
    for sample in batch_result.normalized_samples:
        samples_by_key[(sample.meter_id, sample.parameter_code)].append(sample)

    target_mp_ids = [mp.id for mp in target_params]
    freshness_list = evaluate_meter_parameters_health(
        db,
        meter_parameter_ids=target_mp_ids,
        evaluated_at=request.evaluated_at_utc,
        batch_result=batch_result,
        policy=request.freshness_policy,
    )
    freshness_by_mp_id = {f.meter_parameter_id: f for f in freshness_list}

    parameter_outcomes: list[OrchestratedParameterOutcome] = []
    outcomes_by_mp_id: dict[int, OrchestratedParameterOutcome] = {}
    diag_codes: list[str] = []

    if batch_result.provider_errors:
        diag_codes.append("PROVIDER_ERRORS_PRESENT")
    if not hierarchy_validation.is_valid:
        diag_codes.append("HIERARCHY_VALIDATION_ERRORS")

    for mp in target_params:
        meter = meter_by_param_id[mp.id]
        param_samples = list(samples_by_key.get((mp.meter_id, mp.parameter_code), ()))
        param_samples.sort(
            key=lambda s: (
                s.timestamp_utc,
                s.source_id or "",
                s.mapping_id or 0,
            )
        )

        usable_count = sum(1 for s in param_samples if s.is_usable_for_official_kpi)
        invalid_count = len(param_samples) - usable_count
        freshness_eval = freshness_by_mp_id[mp.id]

        param_flags: list[str] = []
        if invalid_count > 0:
            param_flags.append("INVALID_SAMPLES_PRESENT")
            if "INVALID_SAMPLES_PRESENT" not in diag_codes:
                diag_codes.append("INVALID_SAMPLES_PRESENT")
        if not freshness_eval.is_healthy:
            param_flags.append(f"FRESHNESS_{freshness_eval.health_status.upper()}")
            if "UNHEALTHY_PARAMETERS_PRESENT" not in diag_codes:
                diag_codes.append("UNHEALTHY_PARAMETERS_PRESENT")

        cumulative_result: CumulativeRegisterCalculationResult | None = None
        interval_delta_contributions: list[MeterIntervalContribution] = []

        if mp.reading_mode == "cumulative_register":
            cum_input = list(param_samples)
            prior_baseline = request.prior_cumulative_baselines.get(mp.id)
            if prior_baseline is not None:
                cum_input = [prior_baseline, *cum_input]
                param_flags.append("PRIOR_BASELINE_SUPPLIED")

            cumulative_result = compute_cumulative_consumption(
                cum_input,
                meter_parameter=mp,
                bounds=mp.parameter,
                policy=request.cumulative_policy,
            )
            if any(i.calculation_status == "unresolved" for i in cumulative_result.intervals):
                param_flags.append("UNRESOLVED_CUMULATIVE_INTERVALS")
                if "UNRESOLVED_CUMULATIVE_INTERVALS" not in diag_codes:
                    diag_codes.append("UNRESOLVED_CUMULATIVE_INTERVALS")
            if any(i.calculation_status == "no_baseline" for i in cumulative_result.intervals):
                param_flags.append("NO_BASELINE_INTERVAL")
                if "MISSING_BASELINE_DETECTED" not in diag_codes:
                    diag_codes.append("MISSING_BASELINE_DETECTED")
        elif mp.reading_mode == "interval_delta":
            interval_delta_contributions, id_flags = _derive_interval_delta_contributions(
                mp,
                param_samples,
            )
            param_flags.extend(id_flags)
            for flag in id_flags:
                if flag not in diag_codes:
                    diag_codes.append(flag)

        outcome = OrchestratedParameterOutcome(
            meter_parameter_id=mp.id,
            meter_id=mp.meter_id,
            parameter_code=mp.parameter_code,
            utility_type=meter.utility_type,
            reading_mode=mp.reading_mode,  # type: ignore[arg-type]
            target_unit_code=mp.target_unit_code,
            normalized_samples=param_samples,
            usable_sample_count=usable_count,
            invalid_or_unusable_sample_count=invalid_count,
            freshness=freshness_eval,
            cumulative_result=cumulative_result,
            interval_delta_contributions=interval_delta_contributions,
            diagnostic_flags=list(dict.fromkeys(param_flags)),
        )
        parameter_outcomes.append(outcome)
        outcomes_by_mp_id[mp.id] = outcome

    aggregates, agg_diag_codes = _aggregate_parameter_groups(
        request=request,
        plant_meters=plant_meters,
        target_params=target_params,
        outcomes_by_mp_id=outcomes_by_mp_id,
    )
    diag_codes.extend(agg_diag_codes)

    target_id_set = set(target_mp_ids)
    unmatched_records: list[RecordProcessingOutcome] = []
    has_out_of_scope_records = False
    for outcome in batch_result.record_outcomes:
        if outcome.meter_parameter_id not in target_id_set:
            unmatched_records.append(outcome)
            has_out_of_scope_records = True
        elif outcome.status not in ("normalized", "deduplicated"):
            unmatched_records.append(outcome)

    if any(r.meter_parameter_id in target_id_set for r in unmatched_records):
        diag_codes.append("DIAGNOSTIC_RECORDS_PRESENT")
    if has_out_of_scope_records:
        diag_codes.append("OUT_OF_SCOPE_RECORDS_PRESENT")

    target_diagnostic_records = [
        r for r in unmatched_records if r.meter_parameter_id in target_id_set
    ]

    status: OrchestrationStatus
    if not hierarchy_validation.is_valid:
        status = "invalid"
    elif (
        batch_result.provider_errors
        or any(o.invalid_or_unusable_sample_count > 0 for o in parameter_outcomes)
        or any(
            o.freshness.diagnostic_code in ("PROVIDER_FAILURE", "MAPPING_FAILURE")
            for o in parameter_outcomes
        )
        or "UNRESOLVED_CUMULATIVE_INTERVALS" in diag_codes
        or "UNRESOLVED_INTERVAL_BOUNDARY" in diag_codes
        or "INCOMPATIBLE_READING_MODES" in diag_codes
        or any(agg.quality_state == "invalid" for agg in aggregates)
        or any(
            r.status
            in (
                "conflicting_mappings",
                "invalid_mapping_configuration",
                "malformed_timestamp",
                "unsupported_source_data_type",
                "provider_error",
            )
            for r in target_diagnostic_records
        )
    ):
        status = "degraded"
    elif (
        not parameter_outcomes
        or any(
            not o.freshness.is_healthy or o.usable_sample_count == 0
            for o in parameter_outcomes
        )
        or any(agg.quality_state in ("partial", "unavailable") for agg in aggregates)
        or bool(target_diagnostic_records)
    ):
        status = "partial"
    else:
        status = "complete"

    return TelemetryOrchestrationResult(
        plant_id=request.plant_id,
        scope=request.scope,
        area_id=request.area_id,
        root_meter_id=request.root_meter_id,
        start_time_utc=request.start_time_utc,
        end_time_utc=request.end_time_utc,
        evaluated_at_utc=request.evaluated_at_utc,
        requested_aggregation_windows=list(request.aggregation_windows),
        orchestration_status=status,
        hierarchy_validation=hierarchy_validation,
        batch_result=batch_result,
        parameter_outcomes=parameter_outcomes,
        aggregates=aggregates,
        unmatched_or_diagnostic_records=unmatched_records,
        provider_errors=list(batch_result.provider_errors),
        diagnostic_codes=list(dict.fromkeys(diag_codes)),
    )


def orchestrate_telemetry_batch(
    db: Session,
    *,
    request: TelemetryOrchestrationRequest,
    raw_records: Sequence[ProviderRawTelemetryRecord],
    provider_errors: Sequence[ProviderSourceError] = (),
) -> TelemetryOrchestrationResult:
    """Orchestrate ingestion, freshness, cumulative, and hierarchy aggregation."""
    if len(raw_records) > MAX_RAW_RECORDS_PER_RUN:
        raise MasterDataValidationError(
            f"raw_records exceeds maximum batch limit of {MAX_RAW_RECORDS_PER_RUN}."
        )

    plant_meters = _load_plant_and_validate_scope(db, request=request)
    hierarchy_validation = validate_meter_hierarchy(
        plant_meters,
        expected_plant_id=request.plant_id,
    )
    scoped_meters = _select_scope_meters(plant_meters, request=request)
    target_params, meter_by_param_id = _select_target_parameters(
        scoped_meters,
        request=request,
    )
    _validate_prior_baselines(request, target_params)

    batch_result = process_raw_telemetry_batch(
        db,
        raw_records,
        fallback_policy=request.fallback_policy,
        localize_naive_timestamps=request.localize_naive_timestamps,
        provider_errors=provider_errors,
    )

    return _execute_core_orchestration(
        db,
        request=request,
        batch_result=batch_result,
        plant_meters=plant_meters,
        target_params=target_params,
        meter_by_param_id=meter_by_param_id,
        hierarchy_validation=hierarchy_validation,
    )


def fetch_and_orchestrate_telemetry(
    db: Session,
    *,
    request: TelemetryOrchestrationRequest,
    acquisitions: Sequence[tuple[TelemetrySourceAdapter, TelemetryBatchRequest]],
) -> TelemetryOrchestrationResult:
    """Acquire telemetry via provider-independent adapters and run full orchestration."""
    if len(acquisitions) > MAX_ADAPTER_ACQUISITIONS_PER_RUN:
        raise MasterDataValidationError(
            f"acquisitions exceeds maximum limit of {MAX_ADAPTER_ACQUISITIONS_PER_RUN}."
        )

    plant_meters = _load_plant_and_validate_scope(db, request=request)
    hierarchy_validation = validate_meter_hierarchy(
        plant_meters,
        expected_plant_id=request.plant_id,
    )
    scoped_meters = _select_scope_meters(plant_meters, request=request)
    target_params, meter_by_param_id = _select_target_parameters(
        scoped_meters,
        request=request,
    )
    _validate_prior_baselines(request, target_params)

    batch_result = fetch_and_process_telemetry_batches(
        db,
        acquisitions=acquisitions,
        fallback_policy=request.fallback_policy,
        localize_naive_timestamps=request.localize_naive_timestamps,
    )

    return _execute_core_orchestration(
        db,
        request=request,
        batch_result=batch_result,
        plant_meters=plant_meters,
        target_params=target_params,
        meter_by_param_id=meter_by_param_id,
        hierarchy_validation=hierarchy_validation,
    )
