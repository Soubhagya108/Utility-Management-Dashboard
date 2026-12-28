"""Pydantic contracts for persisted canonical telemetry query responses (Milestone 5B1)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas._validators import require_timezone_aware
from app.schemas.cumulative_consumption import (
    CumulativeCalculationStatus,
    CumulativeDiagnosticCode,
)
from app.schemas.electricity_measurement import QualityStatus


class TelemetrySamplePoint(BaseModel):
    """Canonical normalized telemetry point enriched with engineering metadata."""

    model_config = ConfigDict(extra="forbid")

    sample_id: int = Field(gt=0)
    meter_parameter_id: int = Field(gt=0)
    plant_id: str = Field(min_length=1, max_length=100)
    plant_name: str = Field(min_length=1, max_length=150)
    meter_id: str = Field(min_length=1, max_length=100)
    meter_name: str = Field(min_length=1, max_length=150)
    parameter_code: str = Field(min_length=1, max_length=100)
    parameter_display_name: str = Field(min_length=1, max_length=150)
    value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    unit_code: str = Field(min_length=1, max_length=32)
    unit_symbol: str = Field(min_length=1, max_length=32)
    timestamp_utc: datetime
    quality_status: QualityStatus
    resolution_status: str = Field(min_length=1, max_length=32)
    is_conflicted: bool
    is_usable_for_official_kpi: bool
    source_id: str = Field(min_length=1, max_length=100)
    last_job_id: int = Field(gt=0)

    @field_validator("timestamp_utc")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp_utc")


class TelemetryTimeSeriesResult(BaseModel):
    """Chronologically ordered historical telemetry series for one meter and parameter."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str
    plant_name: str
    meter_id: str
    meter_name: str
    parameter_code: str
    parameter_display_name: str
    unit_code: str | None = None
    unit_symbol: str | None = None
    start_time_utc: datetime
    end_time_utc: datetime
    limit: int = Field(ge=1)
    returned_count: int = Field(ge=0)
    has_more: bool = False
    points: list[TelemetrySamplePoint] = Field(default_factory=list)


class MeterTelemetrySeriesItem(BaseModel):
    """Per-meter chronological telemetry series inside a multi-meter response."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str
    meter_name: str
    meter_parameter_id: int | None = None
    unit_code: str | None = None
    unit_symbol: str | None = None
    returned_count: int = Field(ge=0)
    points: list[TelemetrySamplePoint] = Field(default_factory=list)


class MultiMeterTelemetrySeriesResult(BaseModel):
    """Historical telemetry series across multiple meters under one plant and parameter."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str
    plant_name: str
    parameter_code: str
    parameter_display_name: str
    start_time_utc: datetime
    end_time_utc: datetime
    limit: int = Field(ge=1)
    total_returned: int = Field(ge=0)
    has_more: bool = False
    meters: list[MeterTelemetrySeriesItem] = Field(default_factory=list)


PeriodType = Literal[
    "today",
    "yesterday",
    "current_month",
    "previous_month",
    "custom",
]

BoundaryMode = Literal["strict", "observed_span"]

PeriodAnchorSource = Literal[
    "explicit_reference_date",
    "live_clock",
    "custom_utc_bounds",
]

PeriodConsumptionStatus = Literal["complete", "partial", "unavailable"]

CadenceStatus = Literal["configured", "unconfigured"]

IntervalClassification = Literal[
    "standard",
    "partial_short",
    "extended_span",
    "duration_unverified",
    "long_gap",
    "no_baseline",
    "reset_computed",
    "rollover_computed",
    "unresolved",
]

PlantTotalStatus = Literal["blocked_pending_sld"]

LedgerPaginationMode = Literal["keyset_cursor"]


class _MeterPeriodConsumptionBodyBase(BaseModel):
    """Shared per-meter period consumption metrics, diagnostics, and traceability."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_name: str = Field(min_length=1, max_length=150)

    status: PeriodConsumptionStatus
    consumption_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    consumption_kwh: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    actual_start_utc: datetime | None = None
    actual_end_utc: datetime | None = None
    actual_start_local: datetime | None = None
    actual_end_local: datetime | None = None
    covered_seconds: int = Field(default=0, ge=0)
    coverage_ratio: Decimal = Field(
        default=Decimal("0.0000"),
        max_digits=10,
        decimal_places=4,
        allow_inf_nan=False,
    )
    latest_available_sample_utc: datetime | None = None

    expected_interval_seconds: int | None = None
    cadence_status: CadenceStatus
    is_continuous_verified: bool = False
    has_gap_intervals: bool = False
    gap_interval_count: int = Field(default=0, ge=0)
    gap_seconds_total: int = Field(default=0, ge=0)
    has_intermediate_invalid_skipped: bool = False
    skipped_invalid_sample_count: int = Field(default=0, ge=0)
    unverified_skipped_seconds: int = Field(default=0, ge=0)
    unresolved_interval_count: int = Field(default=0, ge=0)
    computed_interval_count: int = Field(default=0, ge=0)
    interval_count: int = Field(default=0, ge=0)
    quality_warnings: list[str] = Field(default_factory=list)
    diagnostic_code: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=500)

    starting_sample_id: int | None = None
    ending_sample_id: int | None = None
    starting_observation_id: int | None = None
    ending_observation_id: int | None = None
    starting_reading_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    ending_reading_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    ingestion_job_ids: list[int] = Field(default_factory=list)

    @field_validator(
        "actual_start_utc",
        "actual_end_utc",
        "actual_start_local",
        "actual_end_local",
        "latest_available_sample_utc",
    )
    @classmethod
    def consumption_body_timestamps_must_be_aware(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        return require_timezone_aware(value, "consumption timestamp")


class MeterPeriodConsumptionResult(_MeterPeriodConsumptionBodyBase):
    """Single-meter cumulative consumption over an Asia/Kolkata calendar or custom window."""

    plant_id: str = Field(min_length=1, max_length=100)
    plant_name: str = Field(min_length=1, max_length=150)
    timezone: str = Field(min_length=1, max_length=64)
    parameter_code: str = Field(min_length=1, max_length=100)
    parameter_display_name: str = Field(min_length=1, max_length=150)
    unit_code: str = Field(min_length=1, max_length=32)
    unit_symbol: str = Field(min_length=1, max_length=32)
    meter_parameter_id: int = Field(gt=0)

    period_type: PeriodType
    boundary_mode: BoundaryMode
    period_anchor_source: PeriodAnchorSource
    reference_date_local: date | None = None
    requested_start_utc: datetime
    requested_end_utc: datetime
    requested_start_local: datetime
    requested_end_local: datetime
    expected_seconds: int = Field(ge=1)

    @field_validator(
        "requested_start_utc",
        "requested_end_utc",
        "requested_start_local",
        "requested_end_local",
    )
    @classmethod
    def consumption_timestamps_must_be_aware(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        return require_timezone_aware(value, "consumption timestamp")


class MultiMeterPeriodConsumptionItem(_MeterPeriodConsumptionBodyBase):
    """Per-meter period consumption result inside an explicit multi-meter response."""

    meter_parameter_id: int | None = Field(default=None, gt=0)
    unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    unit_symbol: str | None = Field(default=None, min_length=1, max_length=32)


class MultiMeterPeriodConsumptionResult(BaseModel):
    """Explicit multi-meter period consumption response with SLD-blocked plant totals."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str = Field(min_length=1, max_length=100)
    plant_name: str = Field(min_length=1, max_length=150)
    timezone: str = Field(min_length=1, max_length=64)
    parameter_code: str = Field(min_length=1, max_length=100)
    parameter_display_name: str = Field(min_length=1, max_length=150)
    unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    unit_symbol: str | None = Field(default=None, min_length=1, max_length=32)

    period_type: PeriodType
    boundary_mode: BoundaryMode
    period_anchor_source: PeriodAnchorSource
    reference_date_local: date | None = None
    requested_start_utc: datetime
    requested_end_utc: datetime
    requested_start_local: datetime
    requested_end_local: datetime
    expected_seconds: int = Field(ge=1)

    requested_meter_ids: list[str] = Field(default_factory=list)
    plant_total_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    plant_total_kwh: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    plant_total_status: PlantTotalStatus = "blocked_pending_sld"
    plant_total_reason: str = Field(min_length=1, max_length=500)

    selected_meters_total_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    selected_meters_total_kwh: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    selected_meters_total_status: PeriodConsumptionStatus
    selected_meters_is_continuous_verified: bool = False
    selected_meters_has_gap_intervals: bool = False
    selected_meters_hierarchy_verified: bool = False
    selected_meters_quality_warnings: list[str] = Field(default_factory=list)
    selected_meters_total_note: str = Field(min_length=1, max_length=500)

    requested_meter_count: int = Field(ge=1)
    complete_count: int = Field(ge=0)
    partial_count: int = Field(ge=0)
    unavailable_count: int = Field(ge=0)
    meters: list[MultiMeterPeriodConsumptionItem] = Field(default_factory=list)

    @field_validator(
        "requested_start_utc",
        "requested_end_utc",
        "requested_start_local",
        "requested_end_local",
    )
    @classmethod
    def multi_meter_window_timestamps_must_be_aware(
        cls, value: datetime
    ) -> datetime:
        return require_timezone_aware(value, "multi-meter window timestamp")


class CumulativeIntervalLedgerItem(BaseModel):
    """Persisted cumulative interval ledger entry with classification and traceability."""

    model_config = ConfigDict(extra="forbid")

    interval_id: int = Field(gt=0)
    meter_id: str = Field(min_length=1, max_length=100)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    interval_start_utc: datetime | None = None
    interval_end_utc: datetime
    duration_seconds: int | None = Field(default=None, ge=1)
    previous_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    current_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    consumption_delta: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    unit_code: str = Field(min_length=1, max_length=32)
    unit_symbol: str = Field(min_length=1, max_length=32)
    calculation_status: CumulativeCalculationStatus
    interval_classification: IntervalClassification
    diagnostic_code: CumulativeDiagnosticCode
    diagnostic_flags: list[str] = Field(default_factory=list)
    reset_applied: bool = False
    rollover_applied: bool = False
    is_usable_for_period_total: bool = False
    is_usable_for_rate_kpi: bool = False
    previous_sample_id: int | None = None
    current_sample_id: int | None = None
    previous_observation_id: int | None = None
    current_observation_id: int | None = None
    ingestion_job_id: int | None = None
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("interval_start_utc", "interval_end_utc")
    @classmethod
    def ledger_interval_timestamps_must_be_aware(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        return require_timezone_aware(value, "interval timestamp")


class CumulativeIntervalLedgerResult(BaseModel):
    """Single-meter keyset-paginated cumulative interval ledger response."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str = Field(min_length=1, max_length=100)
    plant_name: str = Field(min_length=1, max_length=150)
    timezone: str = Field(min_length=1, max_length=64)
    meter_id: str = Field(min_length=1, max_length=100)
    meter_name: str = Field(min_length=1, max_length=150)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    parameter_display_name: str = Field(min_length=1, max_length=150)
    unit_code: str = Field(min_length=1, max_length=32)
    unit_symbol: str = Field(min_length=1, max_length=32)
    start_time_utc: datetime
    end_time_utc: datetime
    expected_interval_seconds: int | None = None
    cadence_status: CadenceStatus
    standard_interval_filtering_supported: bool = False
    observed_durations_seconds: list[int] = Field(default_factory=list)
    standard_intervals_only: bool = False
    calculation_statuses: list[CumulativeCalculationStatus] | None = None
    pagination_mode: LedgerPaginationMode = "keyset_cursor"
    limit: int = Field(ge=1)
    returned_count: int = Field(ge=0)
    has_more: bool = False
    next_cursor: str | None = None
    quality_warnings: list[str] = Field(default_factory=list)
    peak_standard_interval_delta: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    peak_standard_interval_end_utc: datetime | None = None
    intervals: list[CumulativeIntervalLedgerItem] = Field(default_factory=list)

    @field_validator("start_time_utc", "end_time_utc", "peak_standard_interval_end_utc")
    @classmethod
    def ledger_envelope_timestamps_must_be_aware(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        return require_timezone_aware(value, "ledger timestamp")
