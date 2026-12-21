"""Provider-independent contracts for meter hierarchy validation and aggregation."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware


MeterAggregationScope = Literal["plant", "area", "subtree", "meter_set"]
SubtreeAggregationMode = Literal["direct_children", "root_only"]
AggregateQualityState = Literal["complete", "partial", "unavailable", "invalid"]

HierarchyIssueSeverity = Literal["error", "warning"]
HierarchyIssueCode = Literal[
    "SELF_REFERENCING_METER",
    "MISSING_PARENT_METER",
    "CIRCULAR_HIERARCHY",
    "CROSS_PLANT_RELATIONSHIP",
    "INACTIVE_PARENT_FOR_ACTIVE_CHILD",
    "DIFFERENT_UTILITY_TYPE_PARENT",
    "CONFLICTING_PLANT_TOTAL_HIERARCHY",
    "UNSUPPORTED_PLANT_TOTAL_SCOPE_OR_ROLE",
]

DEFAULT_NON_ADDITIVE_QUANTITY_TYPES = frozenset(
    {
        "voltage",
        "power_factor",
        "frequency",
        "temperature",
        "pressure",
        "dimensionless",
        "ratio",
        "percentage",
    }
)
DEFAULT_NON_ADDITIVE_ROLES = frozenset({"check_meter"})


class HierarchyValidationIssue(BaseModel):
    """One structural or policy validation issue found on configured meters."""

    model_config = ConfigDict(extra="forbid")

    issue_code: HierarchyIssueCode
    severity: HierarchyIssueSeverity
    meter_id: str = Field(min_length=1, max_length=100)
    related_meter_id: str | None = Field(default=None, min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=500)


class HierarchyValidationReport(BaseModel):
    """Structured hierarchy validation result treating links as configured only."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    meter_count: int = Field(ge=0)
    issues: list[HierarchyValidationIssue] = Field(default_factory=list)
    root_meter_ids: list[str] = Field(default_factory=list)

    @property
    def error_count(self) -> int:
        """Count blocking structural or double-count errors."""
        return sum(1 for issue in self.issues if issue.severity == "error")


class ExcludedMeterRecord(BaseModel):
    """Audit record explaining why a configured meter did not contribute to total."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    reason_code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=500)


class MeterIntervalContribution(BaseModel):
    """Traceable per-meter contribution included in (or flagged by) an aggregate."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    parameter_code: str = Field(min_length=1, max_length=100)
    unit_code: str = Field(min_length=1, max_length=32)
    interval_start_utc: datetime
    interval_end_utc: datetime
    value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    is_valid: bool
    diagnostic_flags: list[str] = Field(default_factory=list)
    message: str | None = None

    @field_validator("interval_start_utc", "interval_end_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "contribution timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_interval_order(self) -> "MeterIntervalContribution":
        if self.interval_start_utc > self.interval_end_utc:
            raise ValueError("interval_start_utc must not exceed interval_end_utc")
        return self


class AggregationPolicy(BaseModel):
    """Explicit provider-independent hierarchy aggregation rules."""

    model_config = ConfigDict(extra="forbid")

    require_complete_for_total: bool = False
    allow_virtual_meters: bool = False
    allow_non_additive: bool = False
    subtree_mode: SubtreeAggregationMode = "direct_children"
    non_additive_meter_ids: set[str] = Field(default_factory=set)
    non_additive_roles: set[str] = Field(
        default_factory=lambda: set(DEFAULT_NON_ADDITIVE_ROLES)
    )
    non_additive_quantity_types: set[str] = Field(
        default_factory=lambda: set(DEFAULT_NON_ADDITIVE_QUANTITY_TYPES)
    )


class MeterHierarchyAggregateResult(BaseModel):
    """Deterministic time-aligned aggregate across a validated meter hierarchy."""

    model_config = ConfigDict(extra="forbid")

    scope: MeterAggregationScope
    plant_id: str | None = None
    area_id: str | None = None
    root_meter_id: str | None = None
    utility_type: str | None = None
    parameter_code: str
    unit_code: str
    interval_start_utc: datetime
    interval_end_utc: datetime

    contributing_meter_ids: list[str] = Field(default_factory=list)
    excluded_meters: list[ExcludedMeterRecord] = Field(default_factory=list)
    missing_meter_ids: list[str] = Field(default_factory=list)
    invalid_meter_ids: list[str] = Field(default_factory=list)
    contributions: list[MeterIntervalContribution] = Field(default_factory=list)

    total_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    quality_state: AggregateQualityState
    diagnostic_codes: list[str] = Field(default_factory=list)
    diagnostic_flags: list[str] = Field(default_factory=list)

    expected_meter_count: int = Field(ge=0)
    valid_meter_count: int = Field(ge=0)
    completeness_ratio: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        le=Decimal("1"),
    )
    validation_report: HierarchyValidationReport
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("interval_start_utc", "interval_end_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "aggregate interval timestamp")
        return aware.astimezone(timezone.utc)
