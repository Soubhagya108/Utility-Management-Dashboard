from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


QualityStatus = Literal["valid", "stale", "missing", "invalid", "offline"]
MeasurementScope = Literal["plant", "equipment", "meter"]


class _ElectricityMeasurementFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Plant identifier, when available.",
    )
    equipment_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Equipment identifier, when available.",
    )
    meter_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description=(
            "Meter identifier when mapped. It may be null for meter scope while "
            "the meter mapping is unresolved."
        ),
    )
    scope: MeasurementScope = Field(
        description=(
            "Measurement level: plant, equipment, or meter. Meter scope with no "
            "meter_id means its meter mapping is unresolved."
        ),
    )
    parameter: str = Field(
        min_length=1,
        max_length=100,
        description="Name of the independently measured electrical parameter.",
    )
    value: Decimal | None = Field(
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
        description="Finite numeric measurement, or null when unavailable.",
    )
    unit: str = Field(
        min_length=1,
        max_length=32,
        description="Engineering unit as reported; no unit conversion is performed.",
    )
    timestamp: datetime = Field(
        description="Timezone-aware timestamp of the measurement.",
    )
    quality_status: QualityStatus = Field(
        description=(
            "Statuses are retained as reported: valid means accepted by applicable "
            "checks; stale means beyond a freshness criterion; missing means "
            "unavailable; invalid means failing applicable checks; offline means "
            "the source or meter is unavailable. Thresholds and the relationship "
            "between status and nullable value are not defined by this project."
        ),
    )
    last_communication_at: datetime | None = Field(
        default=None,
        description="Timezone-aware timestamp of the last meter communication, if known.",
    )
    source: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Measurement source, if known.",
    )

    @field_validator(
        "plant_id",
        "equipment_id",
        "meter_id",
        "parameter",
        "unit",
        "source",
        mode="before",
    )
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def identifiers_match_scope(self) -> "_ElectricityMeasurementFields":
        if self.scope == "plant" and (
            self.equipment_id is not None or self.meter_id is not None
        ):
            raise ValueError(
                "plant scope cannot include equipment_id or meter_id"
            )
        if self.scope == "equipment" and self.meter_id is not None:
            raise ValueError("equipment scope cannot include meter_id")
        return self

    @field_validator("timestamp", "last_communication_at")
    @classmethod
    def timestamps_must_be_timezone_aware(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("timestamp values must be timezone-aware")
        return value


class ElectricityMeasurementCreate(_ElectricityMeasurementFields):
    """Validated input for recording an individual electrical measurement."""


class ElectricityMeasurementResponse(_ElectricityMeasurementFields):
    """Serialized representation of a stored electrical measurement."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    created_at: datetime = Field(
        description="Timezone-aware database insertion timestamp.",
    )

    @field_validator("created_at")
    @classmethod
    def created_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value


class ElectricityMeasurementListResponse(BaseModel):
    """Paginated response envelope for electrical measurement queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[ElectricityMeasurementResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool


class ElectricityMeasurementFilters(BaseModel):
    """Validated optional filters and pagination for measurement retrieval."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_id: str | None = Field(default=None, min_length=1, max_length=100)
    meter_id: str | None = Field(default=None, min_length=1, max_length=100)
    parameter: str | None = Field(default=None, min_length=1, max_length=100)
    quality_status: QualityStatus | None = None
    scope: MeasurementScope | None = None
    start_time: datetime | None = Field(
        default=None,
        description="Inclusive timezone-aware lower bound for measurement time.",
    )
    end_time: datetime | None = Field(
        default=None,
        description="Inclusive timezone-aware upper bound for measurement time.",
    )
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator(
        "plant_id",
        "equipment_id",
        "meter_id",
        "parameter",
        mode="before",
    )
    @classmethod
    def strip_filter_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("start_time", "end_time")
    @classmethod
    def timestamps_must_be_aware_and_utc(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("timestamp values must be timezone-aware")
        return value.astimezone(timezone.utc) if value is not None else None

    @model_validator(mode="after")
    def start_time_must_not_follow_end_time(self) -> "ElectricityMeasurementFilters":
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.start_time > self.end_time
        ):
            raise ValueError("start_time must be less than or equal to end_time")
        return self
