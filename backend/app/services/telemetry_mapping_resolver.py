"""Provider-independent resolver for meter parameter telemetry mappings.

Selects applicable :class:`~app.models.meter.MeterParameterMapping` rules by
meter parameter, optional telemetry source, half-open UTC effective window
``[effective_from, effective_to)``, and explicit priority semantics.
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.meter import MeterParameter, MeterParameterMapping
from app.models.telemetry_source import TelemetrySource
from app.schemas._validators import require_timezone_aware, validate_iana_timezone
from app.schemas.meter import (
    MappingStatus,
    NUMERIC_SOURCE_DATA_TYPES,
    SourceDataType,
    TimestampConvention,
    validate_mapping_completeness,
)
from app.services.master_data_common import (
    MasterDataConflictError,
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataServiceError,
    MasterDataValidationError,
)


logger = logging.getLogger("app.services.telemetry_mapping_resolver")

_VALID_SOURCE_DATA_TYPES = frozenset(
    {"float", "integer", "decimal", "boolean", "string"}
)
_VALID_TIMESTAMP_CONVENTIONS = frozenset(
    {"point_in_time", "interval_start", "interval_end"}
)
_VALID_MAPPING_STATUSES = frozenset({"draft", "mapped", "verified"})

MappingResolutionOutcome = Literal[
    "resolved",
    "no_mapping_found",
    "draft_mapping",
    "inactive_mapping",
    "outside_effective_period",
    "conflicting_mappings",
    "invalid_mapping_configuration",
    "missing_telemetry_source",
    "inactive_telemetry_source",
    "inactive_meter_parameter",
    "inactive_meter",
]


class MappingMeterParameterNotFoundError(MasterDataNotFoundError):
    """Raised when the referenced MeterParameter record does not exist."""

    outcome: str = "meter_parameter_not_found"

    def __init__(self, message: str, *, meter_parameter_id: int) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id


class MappingSourceNotFoundError(MasterDataNotFoundError):
    """Raised when a requested TelemetrySource identifier does not exist."""

    outcome: MappingResolutionOutcome = "missing_telemetry_source"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        source_id: str,
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.source_id = source_id


class MappingNotFoundError(MasterDataNotFoundError):
    """Raised when no mapping exists for the parameter (or source filter)."""

    outcome: MappingResolutionOutcome = "no_mapping_found"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        source_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.source_id = source_id


class MappingOutsideEffectivePeriodError(MasterDataNotFoundError):
    """Raised when candidate mappings exist but none cover the requested time."""

    outcome: MappingResolutionOutcome = "outside_effective_period"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        timestamp_utc: datetime,
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.timestamp_utc = timestamp_utc


class MappingConflictError(MasterDataConflictError):
    """Raised when multiple valid active mappings share the same winning priority."""

    outcome: MappingResolutionOutcome = "conflicting_mappings"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        priority: int,
        conflicting_mapping_ids: tuple[int, ...],
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.priority = priority
        self.conflicting_mapping_ids = conflicting_mapping_ids


class MappingDraftError(MasterDataValidationError):
    """Raised when only unpromoted draft mapping(s) cover the target time."""

    outcome: MappingResolutionOutcome = "draft_mapping"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        draft_mapping_ids: tuple[int, ...],
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.draft_mapping_ids = draft_mapping_ids


class MappingInactiveError(MasterDataValidationError):
    """Raised when mappings exist for the parameter/source but all are inactive."""

    outcome: MappingResolutionOutcome = "inactive_mapping"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        inactive_mapping_ids: tuple[int, ...],
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.inactive_mapping_ids = inactive_mapping_ids


class MappingSourceInactiveError(MasterDataValidationError):
    """Raised when the requested or only available telemetry source is inactive."""

    outcome: MappingResolutionOutcome = "inactive_telemetry_source"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        source_ids: tuple[str, ...],
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.source_ids = source_ids


class MappingParameterInactiveError(MasterDataValidationError):
    """Raised when the target MeterParameter is inactive."""

    outcome: MappingResolutionOutcome = "inactive_meter_parameter"

    def __init__(self, message: str, *, meter_parameter_id: int) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id


class MappingMeterInactiveError(MasterDataValidationError):
    """Raised when the parent Meter is inactive."""

    outcome: MappingResolutionOutcome = "inactive_meter"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        meter_id: str,
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.meter_id = meter_id


class MappingConfigurationError(MasterDataValidationError):
    """Raised when an applicable mapping has invalid configuration metadata."""

    outcome: MappingResolutionOutcome = "invalid_mapping_configuration"

    def __init__(
        self,
        message: str,
        *,
        meter_parameter_id: int,
        mapping_id: int | None = None,
    ) -> None:
        super().__init__(message)
        self.meter_parameter_id = meter_parameter_id
        self.mapping_id = mapping_id


class ResolvedMappingInfo(BaseModel):
    """Provider-independent resolved mapping contract compatible with Step 4A."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mapping_id: int
    meter_parameter_id: int
    meter_id: str
    parameter_code: str
    target_unit_code: str
    source_id: str
    source_type: str
    source_measurement: str | None
    source_field: str | None
    source_tag_filters: dict[str, str] | None
    source_data_type: SourceDataType
    source_unit_code: str | None
    conversion_factor: Decimal
    conversion_offset: Decimal
    priority: int
    effective_from: datetime | None
    effective_to: datetime | None
    timestamp_convention: TimestampConvention
    source_timestamp_tz: str
    source_value_mapping: dict[str, object] | None
    sentinel_error_values: list[object] | None
    mapping_status: MappingStatus
    is_active: bool

    @property
    def id(self) -> int:
        """Expose `id` alias so this object satisfies Step 4A's mapping protocol."""
        return self.mapping_id


class TimestampMappingResolution(BaseModel):
    """Structured point-in-time resolution outcome without discarding diagnostics."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    meter_parameter_id: int
    timestamp_utc: datetime
    source_id: str | None
    outcome: MappingResolutionOutcome
    selected_mapping: ResolvedMappingInfo | None = None
    fallback_mappings: list[ResolvedMappingInfo] = []
    conflicting_mappings: list[ResolvedMappingInfo] = []
    diagnostic_reasons: list[MappingResolutionOutcome] = []
    diagnostic_message: str | None = None


class TimeRangeMappingSlice(BaseModel):
    """One partitioned half-open sub-interval `[window_start_utc, window_end_utc)`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    window_start_utc: datetime
    window_end_utc: datetime
    outcome: MappingResolutionOutcome
    selected_mapping: ResolvedMappingInfo | None = None
    fallback_mappings: list[ResolvedMappingInfo] = []
    conflicting_mappings: list[ResolvedMappingInfo] = []
    diagnostic_reasons: list[MappingResolutionOutcome] = []
    diagnostic_message: str | None = None


class TimeRangeMappingResolution(BaseModel):
    """Partitioned mapping plan across a requested UTC time range `[start, end)`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    meter_parameter_id: int
    meter_id: str
    parameter_code: str
    target_unit_code: str
    start_time_utc: datetime
    end_time_utc: datetime
    source_id: str | None
    slices: list[TimeRangeMappingSlice]
    has_gaps: bool
    has_conflicts: bool
    is_fully_covered: bool


def _coerce_query_timestamp_utc(value: datetime | str, field_name: str) -> datetime:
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
            f"{field_name} must be a datetime or ISO-8601 timestamp string."
        )

    try:
        aware = require_timezone_aware(parsed, field_name)
    except ValueError as exc:
        raise MasterDataValidationError(str(exc)) from exc
    return aware.astimezone(timezone.utc)


def _normalize_db_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _normalize_source_id(source_id: str | None) -> str | None:
    if source_id is None:
        return None
    trimmed = source_id.strip()
    if not trimmed:
        raise MasterDataValidationError("source_id filter must not be blank.")
    return trimmed


def _window_contains_instant(
    ts_utc: datetime,
    eff_from_utc: datetime | None,
    eff_to_utc: datetime | None,
) -> bool:
    if eff_from_utc is not None and ts_utc < eff_from_utc:
        return False
    if eff_to_utc is not None and ts_utc >= eff_to_utc:
        return False
    return True


def _validate_mapping_configuration(
    mapping: MeterParameterMapping,
    *,
    meter_parameter: MeterParameter,
) -> str | None:
    """Return a validation error reason string if an active mapping is malformed."""
    eff_from = _normalize_db_utc(mapping.effective_from)
    eff_to = _normalize_db_utc(mapping.effective_to)
    if eff_from is not None and eff_to is not None and eff_from >= eff_to:
        return (
            f"Mapping '{mapping.id}' has invalid effective window: "
            "effective_from must precede effective_to."
        )

    if mapping.priority is None or mapping.priority < 1:
        return f"Mapping '{mapping.id}' must have priority >= 1."

    if mapping.source_data_type not in _VALID_SOURCE_DATA_TYPES:
        return (
            f"Mapping '{mapping.id}' has unsupported source_data_type "
            f"'{mapping.source_data_type}'."
        )

    if mapping.timestamp_convention not in _VALID_TIMESTAMP_CONVENTIONS:
        return (
            f"Mapping '{mapping.id}' has unsupported timestamp_convention "
            f"'{mapping.timestamp_convention}'."
        )

    if mapping.mapping_status not in _VALID_MAPPING_STATUSES:
        return (
            f"Mapping '{mapping.id}' has unsupported mapping_status "
            f"'{mapping.mapping_status}'."
        )

    if (
        mapping.conversion_factor is None
        or not mapping.conversion_factor.is_finite()
        or mapping.conversion_factor <= Decimal("0")
    ):
        return f"Mapping '{mapping.id}' must have finite conversion_factor > 0."

    if mapping.conversion_offset is None or not mapping.conversion_offset.is_finite():
        return f"Mapping '{mapping.id}' must have finite conversion_offset."

    try:
        tz_validated = validate_iana_timezone(mapping.source_timestamp_tz)
    except ValueError as exc:
        return f"Mapping '{mapping.id}' has invalid source_timestamp_tz: {exc}"
    if not tz_validated:
        return f"Mapping '{mapping.id}' must define source_timestamp_tz."

    if mapping.mapping_status != "draft":
        try:
            validate_mapping_completeness(
                mapping_status=mapping.mapping_status,  # type: ignore[arg-type]
                source_measurement=(
                    mapping.source_measurement.strip()
                    if isinstance(mapping.source_measurement, str)
                    and mapping.source_measurement.strip()
                    else None
                ),
                source_field=(
                    mapping.source_field.strip()
                    if isinstance(mapping.source_field, str)
                    and mapping.source_field.strip()
                    else None
                ),
                source_data_type=mapping.source_data_type,  # type: ignore[arg-type]
                source_unit_code=(
                    mapping.source_unit_code.strip()
                    if isinstance(mapping.source_unit_code, str)
                    and mapping.source_unit_code.strip()
                    else None
                ),
            )
        except ValueError as exc:
            return f"Mapping '{mapping.id}' is incomplete: {exc}"

        if mapping.source_unit_code is not None:
            src_unit = mapping.source_unit
            tgt_unit = meter_parameter.target_unit
            if src_unit is None:
                return (
                    f"Mapping '{mapping.id}' references missing source_unit_code "
                    f"'{mapping.source_unit_code}'."
                )
            if not src_unit.is_active:
                return (
                    f"Mapping '{mapping.id}' references inactive source_unit_code "
                    f"'{mapping.source_unit_code}'."
                )
            if (
                tgt_unit is not None
                and src_unit.quantity_type != tgt_unit.quantity_type
            ):
                return (
                    f"Mapping '{mapping.id}' has incompatible unit conversion from "
                    f"'{src_unit.unit_code}' ({src_unit.quantity_type}) to "
                    f"'{tgt_unit.unit_code}' ({tgt_unit.quantity_type})."
                )

    return None


def _to_resolved_mapping_info(
    mapping: MeterParameterMapping,
    *,
    meter_parameter: MeterParameter,
) -> ResolvedMappingInfo:
    source = mapping.source
    source_type = source.source_type if source is not None else "unknown"
    return ResolvedMappingInfo(
        mapping_id=mapping.id,
        meter_parameter_id=meter_parameter.id,
        meter_id=meter_parameter.meter_id,
        parameter_code=meter_parameter.parameter_code,
        target_unit_code=meter_parameter.target_unit_code,
        source_id=mapping.source_id,
        source_type=source_type,
        source_measurement=mapping.source_measurement,
        source_field=mapping.source_field,
        source_tag_filters=mapping.source_tag_filters,
        source_data_type=mapping.source_data_type,  # type: ignore[arg-type]
        source_unit_code=mapping.source_unit_code,
        conversion_factor=mapping.conversion_factor,
        conversion_offset=mapping.conversion_offset,
        priority=mapping.priority,
        effective_from=_normalize_db_utc(mapping.effective_from),
        effective_to=_normalize_db_utc(mapping.effective_to),
        timestamp_convention=mapping.timestamp_convention,  # type: ignore[arg-type]
        source_timestamp_tz=mapping.source_timestamp_tz,
        source_value_mapping=mapping.source_value_mapping,
        sentinel_error_values=mapping.sentinel_error_values,
        mapping_status=mapping.mapping_status,  # type: ignore[arg-type]
        is_active=mapping.is_active,
    )


def _load_parameter_with_mappings(
    db: Session,
    meter_parameter_id: int,
) -> MeterParameter:
    stmt = (
        select(MeterParameter)
        .options(
            joinedload(MeterParameter.meter),
            joinedload(MeterParameter.parameter),
            joinedload(MeterParameter.target_unit),
            selectinload(MeterParameter.mappings).joinedload(
                MeterParameterMapping.source
            ),
            selectinload(MeterParameter.mappings).joinedload(
                MeterParameterMapping.source_unit
            ),
        )
        .where(MeterParameter.id == meter_parameter_id)
    )
    try:
        meter_param = db.scalars(stmt).unique().one_or_none()
    except SQLAlchemyError as exc:
        logger.error(
            "Meter parameter mapping load failed (%s).",
            type(exc).__name__,
        )
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if meter_param is None:
        raise MappingMeterParameterNotFoundError(
            f"Meter parameter '{meter_parameter_id}' was not found.",
            meter_parameter_id=meter_parameter_id,
        )
    return meter_param


def _check_requested_source(
    db: Session,
    *,
    meter_parameter: MeterParameter,
    source_id: str | None,
) -> tuple[bool, MappingResolutionOutcome | None, str | None]:
    """Validate optional source_id without extra DB queries when already loaded."""
    if source_id is None:
        return True, None, None

    for mapping in meter_parameter.mappings:
        if mapping.source_id == source_id and mapping.source is not None:
            if not mapping.source.is_active:
                return (
                    False,
                    "inactive_telemetry_source",
                    f"Telemetry source '{source_id}' is inactive.",
                )
            return True, None, None

    try:
        source = db.get(TelemetrySource, source_id)
    except SQLAlchemyError as exc:
        logger.error("Telemetry source lookup failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    if source is None:
        return (
            False,
            "missing_telemetry_source",
            f"Telemetry source '{source_id}' was not found.",
        )
    if not source.is_active:
        return (
            False,
            "inactive_telemetry_source",
            f"Telemetry source '{source_id}' is inactive.",
        )
    return True, None, None


def _evaluate_mappings_at_instant(
    *,
    meter_parameter: MeterParameter,
    scoped_mappings: list[MeterParameterMapping],
    instant_utc: datetime,
    source_id: str | None,
) -> TimestampMappingResolution:
    if not scoped_mappings:
        scope_desc = (
            f"meter parameter '{meter_parameter.id}' and source '{source_id}'"
            if source_id is not None
            else f"meter parameter '{meter_parameter.id}'"
        )
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="no_mapping_found",
            diagnostic_reasons=["no_mapping_found"],
            diagnostic_message=f"No mappings configured for {scope_desc}.",
        )

    active_window_errors: list[tuple[MeterParameterMapping, str]] = []
    covering_mappings: list[MeterParameterMapping] = []
    for mapping in scoped_mappings:
        eff_from = _normalize_db_utc(mapping.effective_from)
        eff_to = _normalize_db_utc(mapping.effective_to)
        if eff_from is not None and eff_to is not None and eff_from >= eff_to:
            if mapping.is_active:
                active_window_errors.append(
                    (
                        mapping,
                        f"Mapping '{mapping.id}' has invalid effective window: "
                        "effective_from must precede effective_to.",
                    )
                )
            continue
        if _window_contains_instant(instant_utc, eff_from, eff_to):
            covering_mappings.append(mapping)

    if active_window_errors:
        _, bad_msg = sorted(
            active_window_errors, key=lambda pair: (pair[0].priority, pair[0].id)
        )[0]
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="invalid_mapping_configuration",
            selected_mapping=None,
            diagnostic_reasons=["invalid_mapping_configuration"],
            diagnostic_message=bad_msg,
        )

    if not covering_mappings:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="outside_effective_period",
            diagnostic_reasons=["outside_effective_period"],
            diagnostic_message=(
                f"No configured mapping on meter parameter '{meter_parameter.id}' covers "
                f"{instant_utc.isoformat()}."
            ),
        )

    active_mappings = [m for m in covering_mappings if m.is_active]
    if not active_mappings:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="inactive_mapping",
            diagnostic_reasons=["inactive_mapping"],
            diagnostic_message=(
                f"Covering mapping(s) for meter parameter '{meter_parameter.id}' at "
                f"{instant_utc.isoformat()} are inactive."
            ),
        )

    in_window_mappings = [
        m for m in active_mappings if m.source is not None and m.source.is_active
    ]
    if not in_window_mappings:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="inactive_telemetry_source",
            diagnostic_reasons=["inactive_telemetry_source"],
            diagnostic_message=(
                f"Telemetry source(s) for active mappings on meter parameter "
                f"'{meter_parameter.id}' at {instant_utc.isoformat()} are inactive."
            ),
        )

    draft_mappings = [m for m in in_window_mappings if m.mapping_status == "draft"]
    promoted_mappings = [m for m in in_window_mappings if m.mapping_status != "draft"]

    if not promoted_mappings:
        draft_ids = ", ".join(str(m.id) for m in sorted(draft_mappings, key=lambda m: m.id))
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=instant_utc,
            source_id=source_id,
            outcome="draft_mapping",
            diagnostic_reasons=["draft_mapping"],
            diagnostic_message=(
                f"Only draft mapping(s) [{draft_ids}] cover meter parameter "
                f"'{meter_parameter.id}' at {instant_utc.isoformat()}."
            ),
        )

    valid_mappings: list[MeterParameterMapping] = []
    for mapping in sorted(promoted_mappings, key=lambda m: (m.priority, m.id)):
        err_msg = _validate_mapping_configuration(
            mapping,
            meter_parameter=meter_parameter,
        )
        if err_msg is not None:
            return TimestampMappingResolution(
                meter_parameter_id=meter_parameter.id,
                timestamp_utc=instant_utc,
                source_id=source_id,
                outcome="invalid_mapping_configuration",
                diagnostic_reasons=["invalid_mapping_configuration"],
                diagnostic_message=err_msg,
            )
        valid_mappings.append(mapping)

    by_priority: dict[int, list[MeterParameterMapping]] = defaultdict(list)
    for mapping in valid_mappings:
        by_priority[mapping.priority].append(mapping)

    for priority in sorted(by_priority):
        group = by_priority[priority]
        if len(group) > 1:
            conflicts = [
                _to_resolved_mapping_info(m, meter_parameter=meter_parameter)
                for m in sorted(group, key=lambda m: m.id)
            ]
            conflict_ids = ", ".join(str(c.mapping_id) for c in conflicts)
            return TimestampMappingResolution(
                meter_parameter_id=meter_parameter.id,
                timestamp_utc=instant_utc,
                source_id=source_id,
                outcome="conflicting_mappings",
                conflicting_mappings=conflicts,
                diagnostic_reasons=["conflicting_mappings"],
                diagnostic_message=(
                    f"Conflicting active mappings [{conflict_ids}] share priority "
                    f"{priority} on meter parameter '{meter_parameter.id}' at "
                    f"{instant_utc.isoformat()}."
                ),
            )

    ordered = [
        _to_resolved_mapping_info(by_priority[p][0], meter_parameter=meter_parameter)
        for p in sorted(by_priority)
    ]
    diagnostic_reasons: list[MappingResolutionOutcome] = (
        ["draft_mapping"] if draft_mappings else []
    )
    return TimestampMappingResolution(
        meter_parameter_id=meter_parameter.id,
        timestamp_utc=instant_utc,
        source_id=source_id,
        outcome="resolved",
        selected_mapping=ordered[0],
        fallback_mappings=ordered[1:],
        diagnostic_reasons=diagnostic_reasons,
        diagnostic_message=None,
    )


def _raise_for_resolution(
    result: TimestampMappingResolution,
    *,
    meter_parameter: MeterParameter,
    scoped_mappings: list[MeterParameterMapping],
) -> ResolvedMappingInfo:
    if result.outcome == "resolved":
        assert result.selected_mapping is not None
        return result.selected_mapping

    msg = result.diagnostic_message or (
        f"Failed to resolve mapping for meter parameter '{result.meter_parameter_id}'."
    )
    if result.outcome == "missing_telemetry_source":
        assert result.source_id is not None
        raise MappingSourceNotFoundError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            source_id=result.source_id,
        )
    if result.outcome == "inactive_telemetry_source":
        inactive_src_ids = tuple(
            sorted(
                {m.source_id for m in scoped_mappings if m.source is None or not m.source.is_active}
                | ({result.source_id} if result.source_id else set())
            )
        )
        raise MappingSourceInactiveError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            source_ids=inactive_src_ids,
        )
    if result.outcome == "inactive_meter_parameter":
        raise MappingParameterInactiveError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
        )
    if result.outcome == "inactive_meter":
        raise MappingMeterInactiveError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            meter_id=meter_parameter.meter_id,
        )
    if result.outcome == "no_mapping_found":
        raise MappingNotFoundError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            source_id=result.source_id,
        )
    if result.outcome == "inactive_mapping":
        inactive_ids = tuple(
            sorted(m.id for m in scoped_mappings if not m.is_active)
        )
        raise MappingInactiveError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            inactive_mapping_ids=inactive_ids,
        )
    if result.outcome == "outside_effective_period":
        raise MappingOutsideEffectivePeriodError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            timestamp_utc=result.timestamp_utc,
        )
    if result.outcome == "draft_mapping":
        draft_ids = tuple(
            sorted(
                m.id
                for m in scoped_mappings
                if m.is_active and m.mapping_status == "draft"
            )
        )
        raise MappingDraftError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            draft_mapping_ids=draft_ids,
        )
    if result.outcome == "conflicting_mappings":
        conflict_ids = tuple(c.mapping_id for c in result.conflicting_mappings)
        priority = (
            result.conflicting_mappings[0].priority
            if result.conflicting_mappings
            else 1
        )
        raise MappingConflictError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            priority=priority,
            conflicting_mapping_ids=conflict_ids,
        )
    if result.outcome == "invalid_mapping_configuration":
        bad_id = None
        for m in sorted(scoped_mappings, key=lambda item: (item.priority, item.id)):
            if m.is_active and _validate_mapping_configuration(
                m, meter_parameter=meter_parameter
            ) is not None:
                bad_id = m.id
                break
        raise MappingConfigurationError(
            msg,
            meter_parameter_id=result.meter_parameter_id,
            mapping_id=bad_id,
        )
    raise MasterDataValidationError(msg)


def try_resolve_mapping_for_timestamp(
    db: Session,
    *,
    meter_parameter_id: int,
    timestamp: datetime | str,
    source_id: str | None = None,
) -> TimestampMappingResolution:
    """Resolve the winning and fallback mappings for a single UTC timestamp.

    Returns a structured :class:`TimestampMappingResolution` describing both
    successful resolutions (including ordered fallback priorities) and explicit
    failure outcomes (`no_mapping_found`, `draft_mapping`, `inactive_mapping`,
    `outside_effective_period`, `conflicting_mappings`,
    `invalid_mapping_configuration`, `missing_telemetry_source`, etc.).

    Raises `MappingMeterParameterNotFoundError` when `meter_parameter_id` does
    not exist, `MasterDataValidationError` for malformed timestamp/source inputs,
    or `MasterDataDatabaseError` on database failures.
    """
    instant_utc = _coerce_query_timestamp_utc(timestamp, "timestamp")
    normalized_source_id = _normalize_source_id(source_id)

    meter_param = _load_parameter_with_mappings(db, meter_parameter_id)

    if meter_param.meter is not None and not meter_param.meter.is_active:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter_id,
            timestamp_utc=instant_utc,
            source_id=normalized_source_id,
            outcome="inactive_meter",
            diagnostic_reasons=["inactive_meter"],
            diagnostic_message=f"Meter '{meter_param.meter_id}' is inactive.",
        )

    if not meter_param.is_active:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter_id,
            timestamp_utc=instant_utc,
            source_id=normalized_source_id,
            outcome="inactive_meter_parameter",
            diagnostic_reasons=["inactive_meter_parameter"],
            diagnostic_message=(
                f"Meter parameter '{meter_parameter_id}' is inactive."
            ),
        )

    ok_source, source_outcome, source_msg = _check_requested_source(
        db,
        meter_parameter=meter_param,
        source_id=normalized_source_id,
    )
    if not ok_source and source_outcome is not None:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter_id,
            timestamp_utc=instant_utc,
            source_id=normalized_source_id,
            outcome=source_outcome,
            diagnostic_reasons=[source_outcome],
            diagnostic_message=source_msg,
        )

    scoped_mappings = [
        mapping
        for mapping in meter_param.mappings
        if normalized_source_id is None or mapping.source_id == normalized_source_id
    ]
    return _evaluate_mappings_at_instant(
        meter_parameter=meter_param,
        scoped_mappings=scoped_mappings,
        instant_utc=instant_utc,
        source_id=normalized_source_id,
    )


def resolve_mapping_for_timestamp(
    db: Session,
    *,
    meter_parameter_id: int,
    timestamp: datetime | str,
    source_id: str | None = None,
) -> ResolvedMappingInfo:
    """Resolve and return the highest-priority valid mapping at `timestamp`.

    Enforces half-open effective intervals `[effective_from, effective_to)`,
    prefers the smallest positive `priority` integer when multiple distinct
    priorities overlap, and raises explicit typed `MasterDataServiceError`
    subclasses for conflicts, drafts, inactive entities, gaps, invalid
    configuration, or missing records.
    """
    instant_utc = _coerce_query_timestamp_utc(timestamp, "timestamp")
    normalized_source_id = _normalize_source_id(source_id)
    meter_param = _load_parameter_with_mappings(db, meter_parameter_id)

    scoped_mappings = [
        mapping
        for mapping in meter_param.mappings
        if normalized_source_id is None or mapping.source_id == normalized_source_id
    ]

    if meter_param.meter is not None and not meter_param.meter.is_active:
        raise MappingMeterInactiveError(
            f"Meter '{meter_param.meter_id}' is inactive.",
            meter_parameter_id=meter_parameter_id,
            meter_id=meter_param.meter_id,
        )
    if not meter_param.is_active:
        raise MappingParameterInactiveError(
            f"Meter parameter '{meter_parameter_id}' is inactive.",
            meter_parameter_id=meter_parameter_id,
        )

    ok_source, source_outcome, source_msg = _check_requested_source(
        db,
        meter_parameter=meter_param,
        source_id=normalized_source_id,
    )
    if not ok_source and source_outcome is not None:
        return _raise_for_resolution(
            TimestampMappingResolution(
                meter_parameter_id=meter_parameter_id,
                timestamp_utc=instant_utc,
                source_id=normalized_source_id,
                outcome=source_outcome,
                diagnostic_reasons=[source_outcome],
                diagnostic_message=source_msg,
            ),
            meter_parameter=meter_param,
            scoped_mappings=scoped_mappings,
        )

    result = _evaluate_mappings_at_instant(
        meter_parameter=meter_param,
        scoped_mappings=scoped_mappings,
        instant_utc=instant_utc,
        source_id=normalized_source_id,
    )
    return _raise_for_resolution(
        result,
        meter_parameter=meter_param,
        scoped_mappings=scoped_mappings,
    )


def _slices_can_coalesce(
    prev: TimeRangeMappingSlice,
    curr: TimeRangeMappingSlice,
) -> bool:
    if prev.window_end_utc != curr.window_start_utc:
        return False
    if prev.outcome != curr.outcome:
        return False
    prev_id = prev.selected_mapping.mapping_id if prev.selected_mapping else None
    curr_id = curr.selected_mapping.mapping_id if curr.selected_mapping else None
    if prev_id != curr_id:
        return False
    prev_fb = [m.mapping_id for m in prev.fallback_mappings]
    curr_fb = [m.mapping_id for m in curr.fallback_mappings]
    if prev_fb != curr_fb:
        return False
    prev_conflicts = [m.mapping_id for m in prev.conflicting_mappings]
    curr_conflicts = [m.mapping_id for m in curr.conflicting_mappings]
    if prev_conflicts != curr_conflicts:
        return False
    if prev.diagnostic_reasons != curr.diagnostic_reasons:
        return False
    return True


def resolve_mappings_for_time_range(
    db: Session,
    *,
    meter_parameter_id: int,
    start_time: datetime | str,
    end_time: datetime | str,
    source_id: str | None = None,
    raise_on_conflict: bool = True,
    raise_on_gap: bool = False,
) -> TimeRangeMappingResolution:
    """Partition `[start_time, end_time)` across sequential and fallback mappings.

    Collects mapping boundary timestamps within `(start_time_utc, end_time_utc)`,
    evaluates each elementary half-open sub-interval cleanly without extra SQL
    queries, coalesces adjacent identical slices, and reports coverage, gaps,
    or equal-priority conflicts.
    """
    start_utc = _coerce_query_timestamp_utc(start_time, "start_time")
    end_utc = _coerce_query_timestamp_utc(end_time, "end_time")
    if start_utc >= end_utc:
        raise MasterDataValidationError("start_time must precede end_time.")

    normalized_source_id = _normalize_source_id(source_id)
    meter_param = _load_parameter_with_mappings(db, meter_parameter_id)

    if meter_param.meter is not None and not meter_param.meter.is_active:
        raise MappingMeterInactiveError(
            f"Meter '{meter_param.meter_id}' is inactive.",
            meter_parameter_id=meter_parameter_id,
            meter_id=meter_param.meter_id,
        )
    if not meter_param.is_active:
        raise MappingParameterInactiveError(
            f"Meter parameter '{meter_parameter_id}' is inactive.",
            meter_parameter_id=meter_parameter_id,
        )

    scoped_mappings = [
        mapping
        for mapping in meter_param.mappings
        if normalized_source_id is None or mapping.source_id == normalized_source_id
    ]

    ok_source, source_outcome, source_msg = _check_requested_source(
        db,
        meter_parameter=meter_param,
        source_id=normalized_source_id,
    )
    if not ok_source and source_outcome is not None:
        _raise_for_resolution(
            TimestampMappingResolution(
                meter_parameter_id=meter_parameter_id,
                timestamp_utc=start_utc,
                source_id=normalized_source_id,
                outcome=source_outcome,
                diagnostic_reasons=[source_outcome],
                diagnostic_message=source_msg,
            ),
            meter_parameter=meter_param,
            scoped_mappings=scoped_mappings,
        )

    boundaries: set[datetime] = {start_utc, end_utc}
    for mapping in scoped_mappings:
        eff_from = _normalize_db_utc(mapping.effective_from)
        eff_to = _normalize_db_utc(mapping.effective_to)
        if eff_from is not None and eff_to is not None and eff_from >= eff_to:
            if mapping.is_active:
                raise MappingConfigurationError(
                    f"Mapping '{mapping.id}' has invalid effective window: "
                    "effective_from must precede effective_to.",
                    meter_parameter_id=meter_parameter_id,
                    mapping_id=mapping.id,
                )
            continue
        if eff_from is not None and start_utc < eff_from < end_utc:
            boundaries.add(eff_from)
        if eff_to is not None and start_utc < eff_to < end_utc:
            boundaries.add(eff_to)

    ordered_points = sorted(boundaries)
    raw_slices: list[TimeRangeMappingSlice] = []
    for idx in range(len(ordered_points) - 1):
        slice_start = ordered_points[idx]
        slice_end = ordered_points[idx + 1]
        point_res = _evaluate_mappings_at_instant(
            meter_parameter=meter_param,
            scoped_mappings=scoped_mappings,
            instant_utc=slice_start,
            source_id=normalized_source_id,
        )
        if point_res.outcome == "invalid_mapping_configuration":
            _raise_for_resolution(
                point_res,
                meter_parameter=meter_param,
                scoped_mappings=scoped_mappings,
            )
        if point_res.outcome == "conflicting_mappings" and raise_on_conflict:
            _raise_for_resolution(
                point_res,
                meter_parameter=meter_param,
                scoped_mappings=scoped_mappings,
            )
        if point_res.outcome != "resolved" and point_res.outcome != "conflicting_mappings" and raise_on_gap:
            _raise_for_resolution(
                point_res,
                meter_parameter=meter_param,
                scoped_mappings=scoped_mappings,
            )

        raw_slices.append(
            TimeRangeMappingSlice(
                window_start_utc=slice_start,
                window_end_utc=slice_end,
                outcome=point_res.outcome,
                selected_mapping=point_res.selected_mapping,
                fallback_mappings=point_res.fallback_mappings,
                conflicting_mappings=point_res.conflicting_mappings,
                diagnostic_reasons=point_res.diagnostic_reasons,
                diagnostic_message=point_res.diagnostic_message,
            )
        )

    coalesced: list[TimeRangeMappingSlice] = []
    for current in raw_slices:
        if coalesced and _slices_can_coalesce(coalesced[-1], current):
            prev = coalesced[-1]
            coalesced[-1] = TimeRangeMappingSlice(
                window_start_utc=prev.window_start_utc,
                window_end_utc=current.window_end_utc,
                outcome=prev.outcome,
                selected_mapping=prev.selected_mapping,
                fallback_mappings=prev.fallback_mappings,
                conflicting_mappings=prev.conflicting_mappings,
                diagnostic_reasons=prev.diagnostic_reasons,
                diagnostic_message=prev.diagnostic_message,
            )
        else:
            coalesced.append(current)

    has_conflicts = any(s.outcome == "conflicting_mappings" for s in coalesced)
    has_gaps = any(
        s.outcome not in ("resolved", "conflicting_mappings") for s in coalesced
    )
    return TimeRangeMappingResolution(
        meter_parameter_id=meter_parameter_id,
        meter_id=meter_param.meter_id,
        parameter_code=meter_param.parameter_code,
        target_unit_code=meter_param.target_unit_code,
        start_time_utc=start_utc,
        end_time_utc=end_utc,
        source_id=normalized_source_id,
        slices=coalesced,
        has_gaps=has_gaps,
        has_conflicts=has_conflicts,
        is_fully_covered=bool(coalesced) and not has_gaps and not has_conflicts,
    )


def preload_parameters_with_mappings(
    db: Session,
    meter_parameter_ids: set[int] | list[int] | tuple[int, ...],
) -> dict[int, MeterParameter]:
    """Batch-load MeterParameter graphs without N+1 per-record queries."""
    unique_ids = sorted({pid for pid in meter_parameter_ids if pid > 0})
    if not unique_ids:
        return {}

    stmt = (
        select(MeterParameter)
        .options(
            joinedload(MeterParameter.meter),
            joinedload(MeterParameter.parameter),
            joinedload(MeterParameter.target_unit),
            selectinload(MeterParameter.mappings).joinedload(
                MeterParameterMapping.source
            ),
            selectinload(MeterParameter.mappings).joinedload(
                MeterParameterMapping.source_unit
            ),
        )
        .where(MeterParameter.id.in_(unique_ids))
    )
    try:
        rows = list(db.scalars(stmt).unique().all())
    except SQLAlchemyError as exc:
        logger.error(
            "Batch meter parameter mapping load failed (%s).",
            type(exc).__name__,
        )
        raise MasterDataDatabaseError("The database is unavailable.") from exc
    return {row.id: row for row in rows}


def preload_telemetry_sources(
    db: Session,
    source_ids: set[str] | list[str] | tuple[str, ...],
) -> dict[str, TelemetrySource]:
    """Batch-load TelemetrySource records by source_id."""
    unique_ids = sorted({sid.strip() for sid in source_ids if sid and sid.strip()})
    if not unique_ids:
        return {}

    stmt = select(TelemetrySource).where(TelemetrySource.source_id.in_(unique_ids))
    try:
        rows = list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        logger.error("Batch telemetry source load failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc
    return {row.source_id: row for row in rows}


def resolve_loaded_parameter_at_instant(
    *,
    meter_parameter: MeterParameter,
    instant_utc: datetime,
    source_id: str | None = None,
    preloaded_sources: dict[str, TelemetrySource] | None = None,
) -> TimestampMappingResolution:
    """Resolve mappings in-memory for an already-loaded MeterParameter."""
    utc_dt = (
        instant_utc.replace(tzinfo=timezone.utc)
        if instant_utc.utcoffset() is None
        else instant_utc.astimezone(timezone.utc)
    )
    normalized_source_id = _normalize_source_id(source_id)

    if meter_parameter.meter is not None and not meter_parameter.meter.is_active:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=utc_dt,
            source_id=normalized_source_id,
            outcome="inactive_meter",
            diagnostic_reasons=["inactive_meter"],
            diagnostic_message=f"Meter '{meter_parameter.meter_id}' is inactive.",
        )

    if not meter_parameter.is_active:
        return TimestampMappingResolution(
            meter_parameter_id=meter_parameter.id,
            timestamp_utc=utc_dt,
            source_id=normalized_source_id,
            outcome="inactive_meter_parameter",
            diagnostic_reasons=["inactive_meter_parameter"],
            diagnostic_message=(
                f"Meter parameter '{meter_parameter.id}' is inactive."
            ),
        )

    if normalized_source_id is not None and preloaded_sources is not None:
        source_obj = preloaded_sources.get(normalized_source_id)
        if source_obj is None:
            return TimestampMappingResolution(
                meter_parameter_id=meter_parameter.id,
                timestamp_utc=utc_dt,
                source_id=normalized_source_id,
                outcome="missing_telemetry_source",
                diagnostic_reasons=["missing_telemetry_source"],
                diagnostic_message=(
                    f"Telemetry source '{normalized_source_id}' was not found."
                ),
            )
        if not source_obj.is_active:
            return TimestampMappingResolution(
                meter_parameter_id=meter_parameter.id,
                timestamp_utc=utc_dt,
                source_id=normalized_source_id,
                outcome="inactive_telemetry_source",
                diagnostic_reasons=["inactive_telemetry_source"],
                diagnostic_message=(
                    f"Telemetry source '{normalized_source_id}' is inactive."
                ),
            )

    scoped_mappings = [
        mapping
        for mapping in meter_parameter.mappings
        if normalized_source_id is None or mapping.source_id == normalized_source_id
    ]
    return _evaluate_mappings_at_instant(
        meter_parameter=meter_parameter,
        scoped_mappings=scoped_mappings,
        instant_utc=utc_dt,
        source_id=normalized_source_id,
    )
