"""Pydantic contracts for persisted canonical telemetry query responses (Milestone 5B1)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas._validators import require_timezone_aware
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
