"""Provider-independent meter hierarchy validation and plant-total aggregation.

Operates strictly on explicitly configured Meter hierarchy metadata (`parent_meter_id`,
`include_in_plant_total`, `scope_type`, `meter_role`, `utility_type`, `is_active`)
without inferring physical topology or combining incompatible intervals/units.
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Protocol, Sequence

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter
from app.schemas.cumulative_consumption import CumulativeIntervalConsumption
from app.schemas.hierarchy_aggregation import (
    AggregateQualityState,
    AggregationPolicy,
    ExcludedMeterRecord,
    HierarchyValidationIssue,
    HierarchyValidationReport,
    MeterAggregationScope,
    MeterHierarchyAggregateResult,
    MeterIntervalContribution,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataValidationError,
)


logger = logging.getLogger("app.services.meter_hierarchy_aggregation")

_DISALLOWED_PLANT_TOTAL_ROLES = frozenset(
    {"sub_feeder", "equipment_meter", "dg_incomer", "solar_incomer"}
)


class MeterHierarchyNode(Protocol):
    meter_id: str
    plant_id: str
    area_id: str | None
    utility_type: str
    scope_type: str
    meter_role: str | None
    parent_meter_id: str | None
    include_in_plant_total: bool
    is_active: bool


def _to_utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def validate_meter_hierarchy(
    meters: Sequence[MeterHierarchyNode],
    *,
    expected_plant_id: str | None = None,
) -> HierarchyValidationReport:
    """Validate explicitly configured meter relationships for hierarchy integrity."""
    by_id: dict[str, MeterHierarchyNode] = {}
    issues: list[HierarchyValidationIssue] = []

    for meter in sorted(meters, key=lambda m: (m.plant_id, m.meter_id)):
        if meter.meter_id in by_id:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="SELF_REFERENCING_METER",
                    severity="error",
                    meter_id=meter.meter_id,
                    message=f"Duplicate meter definition for '{meter.meter_id}'.",
                )
            )
            continue
        by_id[meter.meter_id] = meter

        if expected_plant_id is not None and meter.plant_id != expected_plant_id:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="CROSS_PLANT_RELATIONSHIP",
                    severity="error",
                    meter_id=meter.meter_id,
                    message=(
                        f"Meter '{meter.meter_id}' belongs to plant '{meter.plant_id}', "
                        f"expected '{expected_plant_id}'."
                    ),
                )
            )

        if meter.include_in_plant_total:
            if meter.scope_type in ("equipment", "multi_equipment") or (
                meter.meter_role is not None
                and meter.meter_role.lower() in _DISALLOWED_PLANT_TOTAL_ROLES
            ):
                issues.append(
                    HierarchyValidationIssue(
                        issue_code="UNSUPPORTED_PLANT_TOTAL_SCOPE_OR_ROLE",
                        severity="error",
                        meter_id=meter.meter_id,
                        message=(
                            f"Meter '{meter.meter_id}' (scope='{meter.scope_type}', "
                            f"role='{meter.meter_role}') is unsupported for include_in_plant_total."
                        ),
                    )
                )

    root_ids: list[str] = []
    reported_cycles: set[frozenset[str]] = set()

    for meter_id in sorted(by_id):
        meter = by_id[meter_id]
        parent_id = meter.parent_meter_id
        if parent_id is None:
            root_ids.append(meter_id)
            continue

        if parent_id == meter_id:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="SELF_REFERENCING_METER",
                    severity="error",
                    meter_id=meter_id,
                    related_meter_id=parent_id,
                    message=f"Meter '{meter_id}' references itself as parent_meter_id.",
                )
            )
            continue

        parent = by_id.get(parent_id)
        if parent is None:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="MISSING_PARENT_METER",
                    severity="error",
                    meter_id=meter_id,
                    related_meter_id=parent_id,
                    message=(
                        f"Meter '{meter_id}' references missing parent_meter_id '{parent_id}'."
                    ),
                )
            )
            continue

        if parent.plant_id != meter.plant_id:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="CROSS_PLANT_RELATIONSHIP",
                    severity="error",
                    meter_id=meter_id,
                    related_meter_id=parent_id,
                    message=(
                        f"Meter '{meter_id}' (plant '{meter.plant_id}') references "
                        f"cross-plant parent '{parent_id}' (plant '{parent.plant_id}')."
                    ),
                )
            )

        if meter.is_active and not parent.is_active:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="INACTIVE_PARENT_FOR_ACTIVE_CHILD",
                    severity="error",
                    meter_id=meter_id,
                    related_meter_id=parent_id,
                    message=(
                        f"Active meter '{meter_id}' has inactive parent '{parent_id}'."
                    ),
                )
            )

        if parent.utility_type != meter.utility_type:
            issues.append(
                HierarchyValidationIssue(
                    issue_code="DIFFERENT_UTILITY_TYPE_PARENT",
                    severity="error",
                    meter_id=meter_id,
                    related_meter_id=parent_id,
                    message=(
                        f"Meter '{meter_id}' (utility='{meter.utility_type}') has parent "
                        f"'{parent_id}' with differing utility='{parent.utility_type}'."
                    ),
                )
            )

        # Walk ancestors to detect cycles and double-count include_in_plant_total conflicts.
        path: list[str] = [meter_id]
        visited: set[str] = {meter_id}
        cursor_id: str | None = parent_id
        while cursor_id is not None:
            if cursor_id in visited:
                cycle_start = path.index(cursor_id) if cursor_id in path else 0
                cycle_nodes = frozenset(path[cycle_start:])
                if cycle_nodes not in reported_cycles:
                    reported_cycles.add(cycle_nodes)
                    issues.append(
                        HierarchyValidationIssue(
                            issue_code="CIRCULAR_HIERARCHY",
                            severity="error",
                            meter_id=meter_id,
                            related_meter_id=cursor_id,
                            message=(
                                "Circular meter hierarchy detected involving "
                                f"[{', '.join(sorted(cycle_nodes))}]."
                            ),
                        )
                    )
                break

            visited.add(cursor_id)
            path.append(cursor_id)
            ancestor = by_id.get(cursor_id)
            if ancestor is None:
                break

            if (
                meter.is_active
                and meter.include_in_plant_total
                and ancestor.is_active
                and ancestor.include_in_plant_total
            ):
                issues.append(
                    HierarchyValidationIssue(
                        issue_code="CONFLICTING_PLANT_TOTAL_HIERARCHY",
                        severity="error",
                        meter_id=meter_id,
                        related_meter_id=ancestor.meter_id,
                        message=(
                            f"Both active descendant '{meter_id}' and active ancestor "
                            f"'{ancestor.meter_id}' have include_in_plant_total=True."
                        ),
                    )
                )

            cursor_id = ancestor.parent_meter_id

    return HierarchyValidationReport(
        is_valid=not any(issue.severity == "error" for issue in issues),
        meter_count=len(by_id),
        issues=issues,
        root_meter_ids=sorted(root_ids),
    )


def _select_contributing_meters(
    meters_by_id: dict[str, MeterHierarchyNode],
    *,
    scope: MeterAggregationScope,
    plant_id: str | None,
    area_id: str | None,
    root_meter_id: str | None,
    meter_ids: Sequence[str] | None,
    utility_type: str | None,
    policy: AggregationPolicy,
) -> tuple[list[str], list[ExcludedMeterRecord], list[str]]:
    """Select non-overlapping contributing meter IDs and audit-log every exclusion."""
    excluded: list[ExcludedMeterRecord] = []
    diag_codes: list[str] = []
    candidate_ids: list[str] = []

    sorted_ids = sorted(meters_by_id)

    def _exclude(mid: str, reason_code: str, msg: str) -> None:
        excluded.append(
            ExcludedMeterRecord(meter_id=mid, reason_code=reason_code, message=msg)
        )

    if scope == "subtree":
        if root_meter_id is None or root_meter_id not in meters_by_id:
            diag_codes.append("MISSING_ROOT_METER")
            return [], excluded, diag_codes

        if policy.subtree_mode == "root_only":
            initial_set = {root_meter_id}
            for mid in sorted_ids:
                if mid != root_meter_id:
                    _exclude(
                        mid,
                        "COVERED_BY_ROOT_SUBTREE",
                        f"Excluded child/other meter '{mid}' under root_only subtree '{root_meter_id}'.",
                    )
        else:
            initial_set = {
                mid
                for mid in sorted_ids
                if meters_by_id[mid].parent_meter_id == root_meter_id
            }
            for mid in sorted_ids:
                if mid == root_meter_id:
                    _exclude(
                        mid,
                        "ROOT_EXCLUDED_IN_CHILD_SUM",
                        f"Excluded parent '{mid}' when summing direct children to avoid double counting.",
                    )
                elif mid not in initial_set:
                    _exclude(
                        mid,
                        "OUTSIDE_DIRECT_SUBTREE",
                        f"Meter '{mid}' is not a direct child of '{root_meter_id}'.",
                    )
    elif scope == "meter_set":
        requested_set = set(meter_ids or ())
        unknown_ids = sorted(requested_set - set(sorted_ids))
        for uid in unknown_ids:
            diag_codes.append("UNKNOWN_REQUESTED_METER")
            _exclude(uid, "UNKNOWN_METER", f"Requested meter '{uid}' is not in hierarchy.")
        initial_set = requested_set & set(sorted_ids)
        for mid in sorted_ids:
            if mid not in initial_set:
                _exclude(mid, "OUTSIDE_REQUESTED_SET", f"Meter '{mid}' is outside meter_set.")
    else:
        initial_set = set(sorted_ids)

    # Filter plant, area, utility_type, active status, non-additive, and plant_total flags
    remaining: list[str] = []
    for mid in sorted(initial_set):
        m = meters_by_id[mid]
        if plant_id is not None and m.plant_id != plant_id:
            _exclude(mid, "WRONG_PLANT", f"Meter '{mid}' belongs to plant '{m.plant_id}'.")
            continue
        if scope == "area" and area_id is not None and m.area_id != area_id:
            _exclude(mid, "OUTSIDE_AREA", f"Meter '{mid}' is not assigned to area '{area_id}'.")
            continue
        if utility_type is not None and m.utility_type != utility_type:
            _exclude(
                mid,
                "UTILITY_TYPE_MISMATCH",
                f"Meter '{mid}' utility '{m.utility_type}' != '{utility_type}'.",
            )
            continue
        if not m.is_active:
            _exclude(mid, "INACTIVE_METER", f"Meter '{mid}' is inactive.")
            continue
        if m.scope_type == "virtual" and not policy.allow_virtual_meters:
            _exclude(
                mid,
                "NON_ADDITIVE_VIRTUAL_METER",
                f"Virtual meter '{mid}' is excluded from additive aggregation.",
            )
            continue
        if mid in policy.non_additive_meter_ids or (
            m.meter_role is not None
            and m.meter_role.lower() in {r.lower() for r in policy.non_additive_roles}
        ):
            _exclude(
                mid,
                "NON_ADDITIVE_METER_ROLE",
                f"Meter '{mid}' (role='{m.meter_role}') is configured as non-additive.",
            )
            continue
        if scope == "plant" and not m.include_in_plant_total:
            reason = (
                "COVERED_BY_ANCESTOR_OR_EXCLUDED"
                if m.parent_meter_id is not None
                else "NOT_INCLUDED_IN_PLANT_TOTAL"
            )
            _exclude(
                mid,
                reason,
                f"Meter '{mid}' has include_in_plant_total=False.",
            )
            continue
        remaining.append(mid)

    # Ancestor deduplication safeguard across remaining set for area / meter_set / plant
    remaining_set = set(remaining)
    for mid in remaining:
        covered_by_ancestor: str | None = None
        visited = {mid}
        cursor = meters_by_id[mid].parent_meter_id
        while cursor is not None and cursor not in visited:
            visited.add(cursor)
            if cursor in remaining_set:
                covered_by_ancestor = cursor
                break
            parent_node = meters_by_id.get(cursor)
            cursor = parent_node.parent_meter_id if parent_node is not None else None

        if covered_by_ancestor is not None:
            _exclude(
                mid,
                "EXCLUDED_COVERED_BY_INCLUDED_ANCESTOR",
                f"Excluded '{mid}' because ancestor '{covered_by_ancestor}' is already in the aggregate set.",
            )
        else:
            candidate_ids.append(mid)

    return candidate_ids, excluded, diag_codes


def aggregate_meter_contributions(
    *,
    meters: Sequence[MeterHierarchyNode],
    contributions: Sequence[MeterIntervalContribution],
    scope: MeterAggregationScope,
    parameter_code: str,
    interval_start_utc: datetime,
    interval_end_utc: datetime,
    plant_id: str | None = None,
    area_id: str | None = None,
    root_meter_id: str | None = None,
    meter_ids: Sequence[str] | None = None,
    utility_type: str | None = None,
    expected_unit_code: str | None = None,
    parameter_quantity_type: str | None = None,
    parameter_value_semantics: str | None = None,
    policy: AggregationPolicy | None = None,
) -> MeterHierarchyAggregateResult:
    """Validate hierarchy, prevent double-counting, and aggregate aligned contributions."""
    start_utc = _to_utc(interval_start_utc)
    end_utc = _to_utc(interval_end_utc)
    if start_utc > end_utc:
        raise MasterDataValidationError("interval_start_utc must not exceed interval_end_utc.")

    active_policy = policy or AggregationPolicy()
    validation_report = validate_meter_hierarchy(meters, expected_plant_id=plant_id)
    meters_by_id = {m.meter_id: m for m in meters}

    unit_candidates = {
        c.unit_code for c in contributions if c.parameter_code == parameter_code
    }
    resolved_unit = expected_unit_code or (
        sorted(unit_candidates)[0] if len(unit_candidates) == 1 else "unknown"
    )

    # Reject non-additive parameter semantics or physical quantities cleanly
    if not active_policy.allow_non_additive:
        if parameter_value_semantics == "state_flag":
            return MeterHierarchyAggregateResult(
                scope=scope,
                plant_id=plant_id,
                area_id=area_id,
                root_meter_id=root_meter_id,
                utility_type=utility_type,
                parameter_code=parameter_code,
                unit_code=resolved_unit,
                interval_start_utc=start_utc,
                interval_end_utc=end_utc,
                total_value=None,
                quality_state="invalid",
                diagnostic_codes=["NON_ADDITIVE_PARAMETER"],
                expected_meter_count=0,
                valid_meter_count=0,
                completeness_ratio=Decimal("0"),
                validation_report=validation_report,
                reason=f"Parameter '{parameter_code}' has state_flag semantics and cannot be summed.",
            )
        if (
            parameter_quantity_type is not None
            and parameter_quantity_type.lower()
            in {q.lower() for q in active_policy.non_additive_quantity_types}
        ):
            return MeterHierarchyAggregateResult(
                scope=scope,
                plant_id=plant_id,
                area_id=area_id,
                root_meter_id=root_meter_id,
                utility_type=utility_type,
                parameter_code=parameter_code,
                unit_code=resolved_unit,
                interval_start_utc=start_utc,
                interval_end_utc=end_utc,
                total_value=None,
                quality_state="invalid",
                diagnostic_codes=["NON_ADDITIVE_PARAMETER"],
                expected_meter_count=0,
                valid_meter_count=0,
                completeness_ratio=Decimal("0"),
                validation_report=validation_report,
                reason=(
                    f"Parameter '{parameter_code}' quantity_type '{parameter_quantity_type}' "
                    "is non-additive across meters."
                ),
            )

    contributing_ids, excluded_meters, selection_diags = _select_contributing_meters(
        meters_by_id,
        scope=scope,
        plant_id=plant_id,
        area_id=area_id,
        root_meter_id=root_meter_id,
        meter_ids=meter_ids,
        utility_type=utility_type,
        policy=active_policy,
    )

    if not validation_report.is_valid:
        error_codes = sorted({issue.issue_code for issue in validation_report.issues if issue.severity == "error"})
        return MeterHierarchyAggregateResult(
            scope=scope,
            plant_id=plant_id,
            area_id=area_id,
            root_meter_id=root_meter_id,
            utility_type=utility_type,
            parameter_code=parameter_code,
            unit_code=resolved_unit,
            interval_start_utc=start_utc,
            interval_end_utc=end_utc,
            contributing_meter_ids=contributing_ids,
            excluded_meters=excluded_meters,
            total_value=None,
            quality_state="invalid",
            diagnostic_codes=["INVALID_METER_HIERARCHY", *error_codes],
            expected_meter_count=len(contributing_ids),
            valid_meter_count=0,
            completeness_ratio=Decimal("0"),
            validation_report=validation_report,
            reason=(
                "Hierarchy validation failed with blocking structural or "
                "double-counting conflicts; refusing to guess an aggregate."
            ),
        )

    expected_count = len(contributing_ids)
    if expected_count == 0:
        return MeterHierarchyAggregateResult(
            scope=scope,
            plant_id=plant_id,
            area_id=area_id,
            root_meter_id=root_meter_id,
            utility_type=utility_type,
            parameter_code=parameter_code,
            unit_code=resolved_unit,
            interval_start_utc=start_utc,
            interval_end_utc=end_utc,
            contributing_meter_ids=[],
            excluded_meters=excluded_meters,
            total_value=None,
            quality_state="unavailable",
            diagnostic_codes=list(dict.fromkeys(["EMPTY_AGGREGATION_SCOPE", *selection_diags])),
            expected_meter_count=0,
            valid_meter_count=0,
            completeness_ratio=Decimal("0"),
            validation_report=validation_report,
            reason="No active additive meters qualify for the requested aggregation scope.",
        )

    contributing_set = set(contributing_ids)
    aligned_by_meter: dict[str, list[MeterIntervalContribution]] = defaultdict(list)
    diagnostic_codes: list[str] = list(selection_diags)
    diagnostic_flags: list[str] = []
    has_unit_mismatch = False
    has_interval_mismatch = False

    for contrib in contributions:
        if contrib.parameter_code != parameter_code:
            continue
        if contrib.meter_id not in contributing_set:
            continue

        c_start = _to_utc(contrib.interval_start_utc)
        c_end = _to_utc(contrib.interval_end_utc)
        if c_start != start_utc or c_end != end_utc:
            # Skip non-overlapping windows cleanly (e.g. adjacent slots in a batch),
            # while flagging any partially overlapping mismatched duration.
            if start_utc < end_utc and max(c_start, start_utc) < min(c_end, end_utc):
                has_interval_mismatch = True
                if "INCOMPATIBLE_TIME_INTERVAL" not in diagnostic_codes:
                    diagnostic_codes.append("INCOMPATIBLE_TIME_INTERVAL")
            continue

        if expected_unit_code is not None and contrib.unit_code != expected_unit_code:
            has_unit_mismatch = True
            if "INCOMPATIBLE_ENGINEERING_UNITS" not in diagnostic_codes:
                diagnostic_codes.append("INCOMPATIBLE_ENGINEERING_UNITS")
        aligned_by_meter[contrib.meter_id].append(contrib)

    if len(unit_candidates) > 1 and expected_unit_code is None:
        has_unit_mismatch = True
        if "INCOMPATIBLE_ENGINEERING_UNITS" not in diagnostic_codes:
            diagnostic_codes.append("INCOMPATIBLE_ENGINEERING_UNITS")

    # Resolve per-meter contributions deterministically (never double-count duplicates)
    resolved_contributions: list[MeterIntervalContribution] = []
    missing_meter_ids: list[str] = []
    invalid_meter_ids: list[str] = []
    valid_sum = Decimal("0")
    valid_count = 0

    for mid in contributing_ids:
        items = aligned_by_meter.get(mid, [])
        if not items:
            missing_meter_ids.append(mid)
            continue

        if len(items) == 1:
            item = items[0]
        else:
            distinct_signatures = {
                (item.value, item.unit_code, item.is_valid)
                for item in items
            }
            if len(distinct_signatures) == 1:
                if "DUPLICATE_CONTRIBUTION_DEDUPLICATED" not in diagnostic_flags:
                    diagnostic_flags.append("DUPLICATE_CONTRIBUTION_DEDUPLICATED")
                item = items[0].model_copy(
                    update={
                        "diagnostic_flags": list(
                            dict.fromkeys(
                                [*items[0].diagnostic_flags, "DUPLICATE_CONTRIBUTION_DEDUPLICATED"]
                            )
                        )
                    }
                )
            else:
                if "CONFLICTING_DUPLICATE_CONTRIBUTION" not in diagnostic_codes:
                    diagnostic_codes.append("CONFLICTING_DUPLICATE_CONTRIBUTION")
                item = MeterIntervalContribution(
                    meter_id=mid,
                    parameter_code=parameter_code,
                    unit_code=items[0].unit_code,
                    interval_start_utc=start_utc,
                    interval_end_utc=end_utc,
                    value=None,
                    is_valid=False,
                    diagnostic_flags=["CONFLICTING_DUPLICATE_CONTRIBUTION"],
                    message=f"Conflicting duplicate contributions received for meter '{mid}'.",
                )

        resolved_contributions.append(item)
        if not item.is_valid or item.value is None:
            invalid_meter_ids.append(mid)
        elif expected_unit_code is not None and item.unit_code != expected_unit_code:
            invalid_meter_ids.append(mid)
        else:
            valid_sum += Decimal(item.value)
            valid_count += 1
            if Decimal(item.value) < Decimal("0") and "NEGATIVE_CONTRIBUTION_PRESERVED" not in diagnostic_flags:
                diagnostic_flags.append("NEGATIVE_CONTRIBUTION_PRESERVED")

    completeness_ratio = Decimal(valid_count) / Decimal(expected_count)

    quality_state: AggregateQualityState
    total_value: Decimal | None
    reason: str

    if has_unit_mismatch or has_interval_mismatch or invalid_meter_ids:
        quality_state = "invalid"
        total_value = None
        if invalid_meter_ids and "INVALID_METER_CONTRIBUTION" not in diagnostic_codes:
            diagnostic_codes.append("INVALID_METER_CONTRIBUTION")
        reason = (
            "Aggregation marked invalid due to unit mismatch, incompatible intervals, "
            "or invalid/conflicting meter contributions."
        )
    elif valid_count == expected_count:
        quality_state = "complete"
        total_value = valid_sum
        diagnostic_codes.append("COMPLETE_AGGREGATE")
        reason = f"All {expected_count} contributing meter(s) reported valid aligned values."
    elif valid_count > 0:
        quality_state = "partial"
        total_value = None if active_policy.require_complete_for_total else valid_sum
        if missing_meter_ids and "MISSING_METER_CONTRIBUTIONS" not in diagnostic_codes:
            diagnostic_codes.append("MISSING_METER_CONTRIBUTIONS")
        reason = (
            f"Partial aggregate across {valid_count} of {expected_count} expected meters "
            f"(missing: {', '.join(missing_meter_ids) or 'interval mismatch'})."
        )
    else:
        quality_state = "unavailable"
        total_value = None
        if "NO_USABLE_METER_CONTRIBUTIONS" not in diagnostic_codes:
            diagnostic_codes.append("NO_USABLE_METER_CONTRIBUTIONS")
        reason = (
            f"No usable readings received for any of {expected_count} expected "
            "contributing meters."
        )

    return MeterHierarchyAggregateResult(
        scope=scope,
        plant_id=plant_id,
        area_id=area_id,
        root_meter_id=root_meter_id,
        utility_type=utility_type,
        parameter_code=parameter_code,
        unit_code=resolved_unit,
        interval_start_utc=start_utc,
        interval_end_utc=end_utc,
        contributing_meter_ids=contributing_ids,
        excluded_meters=excluded_meters,
        missing_meter_ids=missing_meter_ids,
        invalid_meter_ids=invalid_meter_ids,
        contributions=resolved_contributions,
        total_value=total_value,
        quality_state=quality_state,
        diagnostic_codes=list(dict.fromkeys(diagnostic_codes)),
        diagnostic_flags=list(dict.fromkeys(diagnostic_flags)),
        expected_meter_count=expected_count,
        valid_meter_count=valid_count,
        completeness_ratio=completeness_ratio,
        validation_report=validation_report,
        reason=reason,
    )


def aggregate_cumulative_intervals(
    *,
    meters: Sequence[MeterHierarchyNode],
    intervals: Sequence[CumulativeIntervalConsumption],
    scope: MeterAggregationScope,
    parameter_code: str,
    interval_start_utc: datetime,
    interval_end_utc: datetime,
    plant_id: str | None = None,
    area_id: str | None = None,
    root_meter_id: str | None = None,
    meter_ids: Sequence[str] | None = None,
    utility_type: str | None = None,
    expected_unit_code: str | None = None,
    parameter_quantity_type: str | None = None,
    policy: AggregationPolicy | None = None,
) -> MeterHierarchyAggregateResult:
    """Aggregate Step 4C.2A-4 cumulative interval deltas across meter hierarchies."""
    contributions: list[MeterIntervalContribution] = []
    for item in intervals:
        if item.interval_start_utc is None:
            continue
        contributions.append(
            MeterIntervalContribution(
                meter_id=item.meter_id,
                parameter_code=item.parameter_code,
                unit_code=item.unit_code,
                interval_start_utc=item.interval_start_utc,
                interval_end_utc=item.interval_end_utc,
                value=item.consumption_delta,
                is_valid=item.is_usable_for_kpi,
                diagnostic_flags=[item.diagnostic_code, *item.diagnostic_flags],
                message=item.reason,
            )
        )

    return aggregate_meter_contributions(
        meters=meters,
        contributions=contributions,
        scope=scope,
        parameter_code=parameter_code,
        interval_start_utc=interval_start_utc,
        interval_end_utc=interval_end_utc,
        plant_id=plant_id,
        area_id=area_id,
        root_meter_id=root_meter_id,
        meter_ids=meter_ids,
        utility_type=utility_type,
        expected_unit_code=expected_unit_code,
        parameter_quantity_type=parameter_quantity_type,
        parameter_value_semantics="interval_delta",
        policy=policy,
    )


def aggregate_normalized_samples_at_instant(
    *,
    meters: Sequence[MeterHierarchyNode],
    samples: Sequence[NormalizedTelemetrySample],
    scope: MeterAggregationScope,
    parameter_code: str,
    timestamp_utc: datetime,
    plant_id: str | None = None,
    area_id: str | None = None,
    root_meter_id: str | None = None,
    meter_ids: Sequence[str] | None = None,
    utility_type: str | None = None,
    expected_unit_code: str | None = None,
    parameter_quantity_type: str | None = None,
    parameter_value_semantics: str | None = None,
    policy: AggregationPolicy | None = None,
) -> MeterHierarchyAggregateResult:
    """Aggregate time-aligned normalized samples (e.g. instantaneous demand) at an instant."""
    instant_utc = _to_utc(timestamp_utc)
    contributions = [
        MeterIntervalContribution(
            meter_id=sample.meter_id,
            parameter_code=sample.parameter_code,
            unit_code=sample.target_unit_code,
            interval_start_utc=sample.timestamp_utc,
            interval_end_utc=sample.timestamp_utc,
            value=sample.normalized_value,
            is_valid=sample.is_usable_for_official_kpi,
            diagnostic_flags=list(sample.validation_flags),
        )
        for sample in samples
    ]
    return aggregate_meter_contributions(
        meters=meters,
        contributions=contributions,
        scope=scope,
        parameter_code=parameter_code,
        interval_start_utc=instant_utc,
        interval_end_utc=instant_utc,
        plant_id=plant_id,
        area_id=area_id,
        root_meter_id=root_meter_id,
        meter_ids=meter_ids,
        utility_type=utility_type,
        expected_unit_code=expected_unit_code,
        parameter_quantity_type=parameter_quantity_type,
        parameter_value_semantics=parameter_value_semantics,
        policy=policy,
    )


def load_plant_meters_for_aggregation(
    db: Session,
    *,
    plant_id: str,
) -> list[Meter]:
    """Load all registered meters in one plant in a single bounded query."""
    stmt = (
        select(Meter)
        .options(
            selectinload(Meter.parameters)
            .joinedload(MeterParameter.parameter)
            .joinedload(MeasurementParameter.default_unit),
            selectinload(Meter.parameters).joinedload(MeterParameter.target_unit),
            selectinload(Meter.parameters).selectinload(MeterParameter.mappings),
        )
        .where(Meter.plant_id == plant_id)
        .order_by(Meter.meter_id.asc())
    )
    try:
        return list(db.scalars(stmt).unique().all())
    except SQLAlchemyError as exc:
        logger.error("Plant meter load failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc


def aggregate_plant_cumulative_intervals(
    db: Session,
    *,
    plant_id: str,
    parameter_code: str,
    intervals: Sequence[CumulativeIntervalConsumption],
    interval_start_utc: datetime,
    interval_end_utc: datetime,
    utility_type: str | None = None,
    policy: AggregationPolicy | None = None,
) -> MeterHierarchyAggregateResult:
    """Load plant hierarchy from DB and aggregate cumulative interval deltas."""
    meters = load_plant_meters_for_aggregation(db, plant_id=plant_id)
    try:
        param_def = db.get(MeasurementParameter, parameter_code)
        unit_obj = (
            db.get(EngineeringUnit, param_def.default_unit_code)
            if param_def is not None
            else None
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Plant aggregation parameter metadata lookup failed (%s).",
            type(exc).__name__,
        )
        raise MasterDataDatabaseError("The database is unavailable.") from exc
    return aggregate_cumulative_intervals(
        meters=meters,
        intervals=intervals,
        scope="plant",
        plant_id=plant_id,
        parameter_code=parameter_code,
        interval_start_utc=interval_start_utc,
        interval_end_utc=interval_end_utc,
        utility_type=utility_type or (param_def.utility_type if param_def else None),
        expected_unit_code=param_def.default_unit_code if param_def else None,
        parameter_quantity_type=unit_obj.quantity_type if unit_obj else None,
        policy=policy,
    )
