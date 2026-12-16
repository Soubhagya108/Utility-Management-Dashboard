from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.electricity_measurement import QualityStatus


def _require_timezone_aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


class ElectricityMeterFilters(BaseModel):
    """Validated query parameters for electricity meter discovery."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("plant_id", mode="before")
    @classmethod
    def strip_plant_id(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class ElectricityMeterLatestFilters(BaseModel):
    """Validated query parameters for retrieving a meter's latest readings."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_id: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("plant_id", "equipment_id", mode="before")
    @classmethod
    def strip_filter_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class ElectricityMeterSummary(BaseModel):
    """Summary of an electricity meter discovered from stored measurements."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    plant_id: str | None = None
    equipment_id: str | None = None
    parameters: list[str]
    latest_timestamp: datetime
    last_communication_at: datetime | None = None
    quality_status: QualityStatus

    @field_validator("latest_timestamp", "last_communication_at")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        return _require_timezone_aware(value, "timestamp values")


class ElectricityMeterDiscoveryResponse(BaseModel):
    """Response envelope for electricity meter discovery."""

    model_config = ConfigDict(extra="forbid")

    items: list[ElectricityMeterSummary]
    total: int = Field(ge=0)
    unresolved_measurements: int = Field(ge=0)


class ElectricityLatestParameterReading(BaseModel):
    """Latest recorded measurement for one electrical parameter of a meter."""

    model_config = ConfigDict(extra="forbid")

    id: int
    parameter: str = Field(min_length=1, max_length=100)
    value: Decimal | None = Field(
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    unit: str = Field(min_length=1, max_length=32)
    timestamp: datetime
    quality_status: QualityStatus
    last_communication_at: datetime | None = None
    source: str | None = None
    created_at: datetime

    @field_validator("timestamp", "last_communication_at", "created_at")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        return _require_timezone_aware(value, "timestamp values")


class ElectricityMeterLatestResponse(BaseModel):
    """Latest available readings per parameter for a single electricity meter."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    plant_id: str | None = None
    equipment_id: str | None = None
    latest_timestamp: datetime
    last_communication_at: datetime | None = None
    quality_status: QualityStatus
    readings: list[ElectricityLatestParameterReading]

    @field_validator("latest_timestamp", "last_communication_at")
    @classmethod
    def timestamps_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        return _require_timezone_aware(value, "timestamp values")
