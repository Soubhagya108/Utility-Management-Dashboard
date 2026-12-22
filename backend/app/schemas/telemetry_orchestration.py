"""Provider-independent request and response contracts for unified telemetry orchestration."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware, strip_optional_text
from app.schemas.cumulative_consumption import (
    CumulativeDeltaPolicy,
    CumulativeRegisterCalculationResult,
)
from app.schemas.hierarchy_aggregation import (
    AggregationPolicy,
    HierarchyValidationReport,
    MeterAggregationScope,
    MeterHierarchyAggregateResult,
    MeterIntervalContribution,
)
from app.schemas.measurement_parameter import ValueSemantics
from app.schemas.telemetry_health import (
    TelemetryFreshnessPolicy,
    TelemetryHealthEvaluation,
)
from app.schemas.telemetry_ingestion import (
    FallbackPolicy,
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    RecordProcessingOutcome,
    TelemetryBatchProcessingResult,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample


MAX_ORCHESTRATION_SPAN_DAYS = 366
MAX_TARGET_PARAMETERS = 1000
MAX_AGGREGATION_WINDOWS = 1000
MAX_RAW_RECORDS_PER_RUN = 10000
MAX_ADAPTER_ACQUISITIONS_PER_RUN = 100


class ExplicitAggregationWindow(BaseModel):
    """Explicit bounded half-open UTC aggregation interval `[start_time_utc, end_time_utc)`."""

    model_config = ConfigDict(extra="forbid")

    start_time_utc: datetime
    end_time_utc: datetime

    @field_validator("start_time_utc", "end_time_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "aggregation window timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_bounds(self) -> "ExplicitAggregationWindow":
        if self.start_time_utc >= self.end_time_utc:
            raise ValueError("start_time_utc must precede end_time_utc")
        if (self.end_time_utc - self.start_time_utc) > timedelta(
            days=MAX_ORCHESTRATION_SPAN_DAYS
        ):
            raise ValueError(
                f"Aggregation window span cannot exceed {MAX_ORCHESTRATION_SPAN_DAYS} days"
            )
        return self


class TelemetryOrchestrationRequest(BaseModel):
    """Validated request coordinating ingestion, freshness, and cumulative processing."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str = Field(min_length=1, max_length=100)
    scope: MeterAggregationScope = "plant"
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    root_meter_id: str | None = Field(default=None, min_length=1, max_length=100)
    meter_ids: list[str] = Field(default_factory=list, max_length=500)
    utility_type: str | None = Field(default=None, min_length=1, max_length=32)

    target_meter_parameter_ids: list[int] = Field(
        default_factory=list,
        max_length=MAX_TARGET_PARAMETERS,
    )
    parameter_codes: list[str] = Field(default_factory=list, max_length=200)

    start_time_utc: datetime
    end_time_utc: datetime
    evaluated_at_utc: datetime

    fallback_policy: FallbackPolicy = "on_missing_primary"
    localize_naive_timestamps: bool = False
    freshness_policy: TelemetryFreshnessPolicy | None = None
    cumulative_policy: CumulativeDeltaPolicy | None = None
    aggregation_policy: AggregationPolicy | None = None

    aggregation_windows: list[ExplicitAggregationWindow] = Field(
        default_factory=list,
        max_length=MAX_AGGREGATION_WINDOWS,
    )
    instant_timestamps_utc: list[datetime] = Field(
        default_factory=list,
        max_length=MAX_AGGREGATION_WINDOWS,
    )
    prior_cumulative_baselines: dict[int, NormalizedTelemetrySample] = Field(
        default_factory=dict
    )

    @field_validator(
        "plant_id",
        "area_id",
        "root_meter_id",
        "utility_type",
        mode="before",
    )
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("meter_ids", "parameter_codes", mode="before")
    @classmethod
    def strip_string_lists(cls, value: object) -> object:
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        cleaned: list[str] = []
        for item in value:
            stripped = strip_optional_text(item)
            if not isinstance(stripped, str) or not stripped:
                raise ValueError("Identifier list items must be non-empty strings")
            cleaned.append(stripped)
        return cleaned

    @field_validator("target_meter_parameter_ids")
    @classmethod
    def validate_positive_parameter_ids(cls, value: list[int]) -> list[int]:
        for pid in value:
            if pid <= 0:
                raise ValueError("target_meter_parameter_ids entries must be > 0")
        return value

    @field_validator("prior_cumulative_baselines")
    @classmethod
    def validate_baseline_map(
        cls,
        value: dict[int, NormalizedTelemetrySample],
    ) -> dict[int, NormalizedTelemetrySample]:
        if len(value) > MAX_TARGET_PARAMETERS:
            raise ValueError(
                f"prior_cumulative_baselines cannot exceed {MAX_TARGET_PARAMETERS} entries"
            )
        for pid in value:
            if pid <= 0:
                raise ValueError("prior_cumulative_baselines keys must be > 0")
        return value

    @field_validator("start_time_utc", "end_time_utc", "evaluated_at_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "orchestration timestamp")
        return aware.astimezone(timezone.utc)

    @field_validator("instant_timestamps_utc")
    @classmethod
    def instant_timestamps_must_be_aware_utc(
        cls,
        value: list[datetime],
    ) -> list[datetime]:
        return [
            require_timezone_aware(ts, "instant_timestamps_utc").astimezone(timezone.utc)
            for ts in value
        ]

    @model_validator(mode="after")
    def validate_request_invariants(self) -> "TelemetryOrchestrationRequest":
        if self.start_time_utc >= self.end_time_utc:
            raise ValueError("start_time_utc must precede end_time_utc")
        if (self.end_time_utc - self.start_time_utc) > timedelta(
            days=MAX_ORCHESTRATION_SPAN_DAYS
        ):
            raise ValueError(
                f"Orchestration time span cannot exceed {MAX_ORCHESTRATION_SPAN_DAYS} days"
            )

        if self.scope == "area" and self.area_id is None:
            raise ValueError("area_id is required when scope is 'area'")
        if self.scope == "subtree" and self.root_meter_id is None:
            raise ValueError("root_meter_id is required when scope is 'subtree'")
        if self.scope == "meter_set" and not self.meter_ids:
            raise ValueError("meter_ids must be non-empty when scope is 'meter_set'")
        if self.scope == "plant" and (
            self.area_id is not None
            or self.root_meter_id is not None
            or self.meter_ids
        ):
            raise ValueError(
                "area_id, root_meter_id, and meter_ids cannot be set when scope is 'plant'"
            )
        return self


OrchestrationStatus = Literal[
    "complete",
    "partial",
    "degraded",
    "invalid",
]


class OrchestratedParameterOutcome(BaseModel):
    """Per-parameter combined normalization, freshness, and cumulative result."""

    model_config = ConfigDict(extra="forbid")

    meter_parameter_id: int = Field(gt=0)
    meter_id: str = Field(min_length=1, max_length=100)
    parameter_code: str = Field(min_length=1, max_length=100)
    utility_type: str = Field(min_length=1, max_length=32)
    reading_mode: ValueSemantics
    target_unit_code: str = Field(min_length=1, max_length=32)

    normalized_samples: list[NormalizedTelemetrySample] = Field(default_factory=list)
    usable_sample_count: int = Field(default=0, ge=0)
    invalid_or_unusable_sample_count: int = Field(default=0, ge=0)

    freshness: TelemetryHealthEvaluation
    cumulative_result: CumulativeRegisterCalculationResult | None = None
    interval_delta_contributions: list[MeterIntervalContribution] = Field(
        default_factory=list
    )
    diagnostic_flags: list[str] = Field(default_factory=list)


class TelemetryOrchestrationResult(BaseModel):
    """Unified output of one bounded provider-independent telemetry orchestration run."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str = Field(min_length=1, max_length=100)
    scope: MeterAggregationScope
    area_id: str | None = None
    root_meter_id: str | None = None
    start_time_utc: datetime
    end_time_utc: datetime
    evaluated_at_utc: datetime
    requested_aggregation_windows: list[ExplicitAggregationWindow] = Field(
        default_factory=list
    )

    orchestration_status: OrchestrationStatus
    hierarchy_validation: HierarchyValidationReport
    batch_result: TelemetryBatchProcessingResult
    parameter_outcomes: list[OrchestratedParameterOutcome] = Field(
        default_factory=list
    )
    aggregates: list[MeterHierarchyAggregateResult] = Field(default_factory=list)
    unmatched_or_diagnostic_records: list[RecordProcessingOutcome] = Field(
        default_factory=list
    )
    provider_errors: list[ProviderSourceError] = Field(default_factory=list)
    diagnostic_codes: list[str] = Field(default_factory=list)

    @field_validator("start_time_utc", "end_time_utc", "evaluated_at_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "orchestration result timestamp")
        return aware.astimezone(timezone.utc)


SubmissionOrigin = Literal["synthetic_demo", "caller_supplied"]


class TelemetryEvaluationApiRequest(BaseModel):
    """Read-only HTTP request wrapping bounded telemetry evaluation parameters."""

    model_config = ConfigDict(extra="forbid")

    evaluation: TelemetryOrchestrationRequest
    raw_records: list[ProviderRawTelemetryRecord] = Field(default_factory=list)
    submission_origin: SubmissionOrigin = "caller_supplied"


class TelemetryEvaluationProvenance(BaseModel):
    """Explicit non-live-telemetry and non-persistence attestation for API callers."""

    model_config = ConfigDict(extra="forbid")

    data_origin: SubmissionOrigin
    is_live_plant_telemetry: Literal[False] = False
    persisted_to_database: Literal[False] = False
    master_data_source: Literal["database_registry"] = "database_registry"
    notice: str = Field(min_length=1, max_length=500)


class TelemetryEvaluationApiResponse(BaseModel):
    """Read-only HTTP response combining provenance attestation and orchestration result."""

    model_config = ConfigDict(extra="forbid")

    provenance: TelemetryEvaluationProvenance
    result: TelemetryOrchestrationResult
