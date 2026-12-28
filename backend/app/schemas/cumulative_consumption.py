"""Provider-independent contracts for cumulative register interval consumption."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware
from app.schemas.telemetry_sample import NormalizedTelemetrySample


CumulativeCalculationStatus = Literal[
    "computed",
    "rollover_computed",
    "reset_computed",
    "gap_computed",
    "no_baseline",
    "unresolved",
]

CumulativeDiagnosticCode = Literal[
    "NORMAL_INCREMENT",
    "ZERO_INCREMENT",
    "ROLLOVER_WRAP_APPLIED",
    "CONFIGURED_RESET_APPLIED",
    "LONG_DATA_GAP_SPAN",
    "FIRST_READING_NO_BASELINE",
    "NEGATIVE_DELTA_UNRESOLVED",
    "ROLLOVER_THRESHOLD_NOT_MET",
    "MISSING_ROLLOVER_THRESHOLD_RATIO",
    "NEGATIVE_DELTA_ACROSS_LONG_GAP",
    "CONFLICTING_DUPLICATE_TIMESTAMP",
    "INVALID_INPUT_SAMPLE",
    "MISSING_INPUT_VALUE",
    "UNIT_MISMATCH",
    "COUNTER_ABOVE_REGISTER_MAX",
    "COUNTER_OUT_OF_BOUNDS",
]


class MeterResetEvent(BaseModel):
    """Explicit authorized meter reset metadata for an interval."""

    model_config = ConfigDict(extra="forbid")

    reset_at_utc: datetime
    post_reset_baseline: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    pre_reset_final_value: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    note: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("reset_at_utc")
    @classmethod
    def reset_at_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "reset_at_utc")
        return aware.astimezone(timezone.utc)


class CumulativeDeltaPolicy(BaseModel):
    """Explicit processing rules for cumulative register interval extraction."""

    model_config = ConfigDict(extra="forbid")

    max_gap_seconds: int | None = Field(default=None, gt=0)
    require_rollover_threshold_ratio: bool = True
    reset_events: list[MeterResetEvent] = Field(default_factory=list)


class CumulativeIntervalConsumption(BaseModel):
    """Derived interval consumption record distinct from raw/cumulative samples."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    unit_code: str = Field(min_length=1, max_length=32)

    previous_timestamp_utc: datetime | None = None
    previous_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    current_timestamp_utc: datetime
    current_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )

    interval_start_utc: datetime | None = None
    interval_end_utc: datetime

    consumption_delta: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    calculation_status: CumulativeCalculationStatus
    diagnostic_code: CumulativeDiagnosticCode
    diagnostic_flags: list[str] = Field(default_factory=list)
    reset_applied: bool = False
    rollover_applied: bool = False
    reason: str = Field(min_length=1, max_length=500)

    @field_validator(
        "previous_timestamp_utc",
        "current_timestamp_utc",
        "interval_start_utc",
        "interval_end_utc",
    )
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        aware = require_timezone_aware(value, "cumulative interval timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_invariants(self) -> "CumulativeIntervalConsumption":
        if (
            self.interval_start_utc is not None
            and self.interval_start_utc >= self.interval_end_utc
        ):
            raise ValueError("interval_start_utc must precede interval_end_utc")
        if self.consumption_delta is not None and self.consumption_delta < Decimal("0"):
            raise ValueError("consumption_delta must be non-negative")
        return self

    @property
    def is_usable_for_kpi(self) -> bool:
        """Return True only when consumption_delta was validly resolved."""
        return (
            self.calculation_status
            in ("computed", "rollover_computed", "reset_computed", "gap_computed")
            and self.consumption_delta is not None
        )


class CumulativeRegisterCalculationResult(BaseModel):
    """Complete output containing preserved cumulative samples and interval deltas."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    unit_code: str = Field(min_length=1, max_length=32)
    preserved_samples: list[NormalizedTelemetrySample] = Field(default_factory=list)
    intervals: list[CumulativeIntervalConsumption] = Field(default_factory=list)
    status_counts: dict[str, int] = Field(default_factory=dict)
    total_computed_consumption: Decimal = Decimal("0")


class CumulativeIntervalPersistenceResult(BaseModel):
    """Summary returned after calculating and persisting intervals for one meter parameter."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    unit_code: str = Field(min_length=1, max_length=32)
    dry_run: bool = False
    intervals_evaluated: int = Field(default=0, ge=0)
    intervals_inserted: int = Field(default=0, ge=0)
    intervals_updated: int = Field(default=0, ge=0)
    intervals_unchanged: int = Field(default=0, ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)
    diagnostic_counts: dict[str, int] = Field(default_factory=dict)
    total_computed_consumption: Decimal = Decimal("0")


class MultiMeterCumulativePersistenceResult(BaseModel):
    """Aggregate summary across multiple cumulative meter parameters."""

    model_config = ConfigDict(extra="forbid")

    dry_run: bool = False
    meter_parameters_processed: int = Field(default=0, ge=0)
    intervals_evaluated: int = Field(default=0, ge=0)
    intervals_inserted: int = Field(default=0, ge=0)
    intervals_updated: int = Field(default=0, ge=0)
    intervals_unchanged: int = Field(default=0, ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)
    diagnostic_counts: dict[str, int] = Field(default_factory=dict)
    locked_meter_parameter_ids: list[int] = Field(default_factory=list)
    per_meter_parameter: list[CumulativeIntervalPersistenceResult] = Field(
        default_factory=list
    )
