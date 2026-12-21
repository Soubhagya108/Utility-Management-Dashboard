"""Provider-independent contracts for telemetry batch acquisition and processing.

No provider SDK types (e.g., InfluxDB Flux/Point objects) may appear here.
"""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware, strip_optional_text
from app.schemas.telemetry_sample import NormalizedTelemetrySample


FallbackPolicy = Literal[
    "none",
    "on_missing_primary",
    "on_unusable_primary",
]

RecordProcessingStatus = Literal[
    "normalized",
    "deduplicated",
    "suppressed_by_priority",
    "superseded_by_fallback",
    "missing_mapping",
    "conflicting_mappings",
    "invalid_mapping_configuration",
    "malformed_timestamp",
    "unsupported_source_data_type",
    "missing_value",
    "series_mismatch",
    "provider_error",
]


class ProviderRawTelemetryRecord(BaseModel):
    """Typed provider-independent raw telemetry observation.

    Mandatory fields:
    - ``meter_parameter_id``: Positive target MeterParameter primary key.
    - ``source_id``: Identifier referencing a registered TelemetrySource.
    - ``timestamp``: Observation timestamp (typically timezone-aware datetime
      or ISO-8601 string; unparseable/malformed values are isolated per record).
    - ``raw_value``: Raw payload value (``None`` represents missing observation).

    Optional fields (provider-dependent):
    - ``source_measurement`` / ``source_field`` / ``source_tags``: Series identity
      metadata supplied by schema-tagged providers.
    - ``raw_unit_code``: Source engineering unit reported by provider, if any.
    - ``source_quality_status``: Provider quality indicator, if any.
    - ``received_at``: Ingestion receipt timestamp used for duplicate tie-breaks.
    - ``external_record_id``: Opaque provider trace identifier (string only).
    """

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=False)

    meter_parameter_id: int = Field(gt=0)
    source_id: str = Field(min_length=1, max_length=100)
    timestamp: object
    raw_value: object = None
    source_measurement: str | None = Field(default=None, min_length=1, max_length=150)
    source_field: str | None = Field(default=None, min_length=1, max_length=150)
    source_tags: dict[str, str] | None = None
    raw_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    source_quality_status: str | None = Field(default=None, min_length=1, max_length=64)
    received_at: object | None = None
    external_record_id: str | None = Field(default=None, min_length=1, max_length=150)

    @field_validator(
        "source_id",
        "source_measurement",
        "source_field",
        "raw_unit_code",
        "source_quality_status",
        "external_record_id",
        mode="before",
    )
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        return strip_optional_text(value)


class TelemetrySeriesTarget(BaseModel):
    """Logical parameter/series target requested from a telemetry adapter."""

    model_config = ConfigDict(extra="forbid")

    meter_parameter_id: int = Field(gt=0)
    source_measurement: str | None = Field(default=None, min_length=1, max_length=150)
    source_field: str | None = Field(default=None, min_length=1, max_length=150)
    source_tag_filters: dict[str, str] | None = None

    @field_validator("source_measurement", "source_field", mode="before")
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        return strip_optional_text(value)


class TelemetryBatchRequest(BaseModel):
    """Bounded half-open UTC query request passed to a telemetry source adapter."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    start_time_utc: datetime
    end_time_utc: datetime
    targets: list[TelemetrySeriesTarget] = Field(default_factory=list)
    limit: int | None = Field(default=None, ge=1)

    @field_validator("source_id", mode="before")
    @classmethod
    def strip_source_id(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("start_time_utc", "end_time_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "batch request timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TelemetryBatchRequest":
        if self.start_time_utc >= self.end_time_utc:
            raise ValueError("start_time_utc must precede end_time_utc")
        return self


class ProviderSourceError(BaseModel):
    """Structured non-SDK error reported by a telemetry source adapter."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    error_code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=500)
    retryable: bool = False
    details: dict[str, object] = Field(default_factory=dict)


class ProviderBatchResponse(BaseModel):
    """Typed batch payload returned by a provider adapter."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    start_time_utc: datetime
    end_time_utc: datetime
    records: list[ProviderRawTelemetryRecord] = Field(default_factory=list)
    errors: list[ProviderSourceError] = Field(default_factory=list)
    is_partial: bool = False

    @field_validator("source_id", mode="before")
    @classmethod
    def strip_source_id(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("start_time_utc", "end_time_utc")
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime) -> datetime:
        aware = require_timezone_aware(value, "batch response timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_response(self) -> "ProviderBatchResponse":
        if self.start_time_utc >= self.end_time_utc:
            raise ValueError("start_time_utc must precede end_time_utc")
        for record in self.records:
            if record.source_id != self.source_id:
                raise ValueError(
                    f"Record source_id '{record.source_id}' does not match response "
                    f"source_id '{self.source_id}'"
                )
        return self

    @property
    def is_empty(self) -> bool:
        """Return True when neither records nor errors were returned."""
        return len(self.records) == 0 and len(self.errors) == 0

    @property
    def has_errors(self) -> bool:
        """Return True when the adapter reported one or more errors."""
        return len(self.errors) > 0


class RecordProcessingOutcome(BaseModel):
    """Deterministic per-input diagnostic outcome preserving original raw context."""

    model_config = ConfigDict(extra="forbid")

    record_index: int = Field(ge=0)
    meter_parameter_id: int
    source_id: str
    series_key: tuple[tuple[str, str], ...] = ()
    external_record_id: str | None = None
    raw_timestamp: object = None
    timestamp_utc: datetime | None = None
    original_raw_value: object = None
    status: RecordProcessingStatus
    diagnostic_detail: str | None = None
    diagnostic_message: str | None = None
    mapping_id: int | None = None
    resolved_priority: int | None = None
    used_fallback: bool = False
    normalized_sample: NormalizedTelemetrySample | None = None


class TelemetryBatchProcessingResult(BaseModel):
    """Aggregated normalized output and per-record diagnostics for one batch run."""

    model_config = ConfigDict(extra="forbid")

    total_input_records: int = Field(ge=0)
    normalized_samples: list[NormalizedTelemetrySample] = Field(default_factory=list)
    record_outcomes: list[RecordProcessingOutcome] = Field(default_factory=list)
    outcome_counts: dict[str, int] = Field(default_factory=dict)
    provider_errors: list[ProviderSourceError] = Field(default_factory=list)

    @property
    def has_provider_errors(self) -> bool:
        """Return True if any source adapter reported errors."""
        return len(self.provider_errors) > 0

    @property
    def is_empty(self) -> bool:
        """Return True when no records and no errors occurred."""
        return self.total_input_records == 0 and len(self.provider_errors) == 0
