"""Provider-independent contracts for telemetry freshness and offline health."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware
from app.schemas.electricity_measurement import QualityStatus


TelemetryHealthStatus = Literal[
    "fresh",
    "delayed",
    "stale",
    "offline",
    "unknown",
]

TelemetryHealthDiagnosticCode = Literal[
    "HEALTHY_FRESH",
    "DELAYED_WITHIN_GRACE",
    "TELEMETRY_STALE",
    "TELEMETRY_OFFLINE",
    "NO_TELEMETRY_RECEIVED",
    "ONLY_INVALID_TELEMETRY",
    "PROVIDER_FAILURE",
    "MAPPING_FAILURE",
    "MISSING_FRESHNESS_CONFIG",
    "INVALID_FRESHNESS_CONFIG",
    "FUTURE_TIMESTAMP_EXCEEDS_CLOCK_SKEW",
    "INACTIVE_METER",
    "INACTIVE_METER_PARAMETER",
    "INACTIVE_TELEMETRY_SOURCE",
]


class TelemetryFreshnessPolicy(BaseModel):
    """Explicit evaluation policy layered atop MeterParameter thresholds.

    No universal reporting intervals or timeouts are invented by default.
    """

    model_config = ConfigDict(extra="forbid")

    grace_period_seconds: int | None = Field(default=None, ge=0)
    max_clock_skew_seconds: int = Field(default=0, ge=0)
    observation_window_start_utc: datetime | None = None

    @field_validator("observation_window_start_utc")
    @classmethod
    def window_start_must_be_aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        aware = require_timezone_aware(value, "observation_window_start_utc")
        return aware.astimezone(timezone.utc)


class TelemetryThresholdSnapshot(BaseModel):
    """Configured timing thresholds used to classify health."""

    model_config = ConfigDict(extra="forbid")

    expected_interval_seconds: int | None = None
    grace_period_seconds: int | None = None
    delayed_cutoff_seconds: int | None = None
    freshness_stale_seconds: int | None = None
    offline_timeout_seconds: int | None = None
    max_clock_skew_seconds: int = Field(default=0, ge=0)


class TelemetryHealthEvaluation(BaseModel):
    """Deterministic telemetry freshness/offline evaluation result."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_parameter_id: int = Field(gt=0)
    parameter_code: str = Field(min_length=1, max_length=100)
    source_id: str | None = Field(default=None, min_length=1, max_length=100)
    evaluated_at_utc: datetime
    health_status: TelemetryHealthStatus
    diagnostic_code: TelemetryHealthDiagnosticCode
    diagnostic_flags: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1, max_length=500)

    latest_usable_timestamp_utc: datetime | None = None
    latest_received_timestamp_utc: datetime | None = None
    latest_observed_quality_status: QualityStatus | None = None
    age_seconds: Decimal | None = None
    clock_skew_seconds: Decimal | None = None

    usable_sample_count: int = Field(default=0, ge=0)
    invalid_or_unusable_sample_count: int = Field(default=0, ge=0)
    mapping_failure_count: int = Field(default=0, ge=0)
    provider_error_count: int = Field(default=0, ge=0)

    thresholds: TelemetryThresholdSnapshot

    @field_validator(
        "evaluated_at_utc",
        "latest_usable_timestamp_utc",
        "latest_received_timestamp_utc",
    )
    @classmethod
    def timestamps_must_be_aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        aware = require_timezone_aware(value, "health evaluation timestamp")
        return aware.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_healthy_requires_usable_timestamp(self) -> "TelemetryHealthEvaluation":
        if (
            self.health_status in ("fresh", "delayed")
            and self.latest_usable_timestamp_utc is None
        ):
            raise ValueError(
                "health_status 'fresh' or 'delayed' requires latest_usable_timestamp_utc"
            )
        return self

    @property
    def is_healthy(self) -> bool:
        """Return True only when status is fresh or delayed within grace."""
        return self.health_status in ("fresh", "delayed")
