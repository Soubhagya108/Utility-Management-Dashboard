from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_non_null_fields,
)


UtilityType = Literal[
    "electricity",
    "water",
    "compressed_air",
    "gas",
    "diesel",
    "production",
    "common",
]
ValueSemantics = Literal[
    "instantaneous",
    "cumulative_register",
    "interval_delta",
    "state_flag",
]


class MeasurementParameterCreate(BaseModel):
    """Validated payload for registering a canonical measurement parameter."""

    model_config = ConfigDict(extra="forbid")

    parameter_code: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=150)
    utility_type: UtilityType
    default_unit_code: str = Field(min_length=1, max_length=32)
    value_semantics: ValueSemantics
    min_valid_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    max_valid_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    is_active: bool = True

    @field_validator(
        "parameter_code",
        "display_name",
        "default_unit_code",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_bounds(self) -> "MeasurementParameterCreate":
        if (
            self.min_valid_value is not None
            and self.max_valid_value is not None
            and self.min_valid_value > self.max_valid_value
        ):
            raise ValueError("min_valid_value must not exceed max_valid_value")
        return self


class MeasurementParameterUpdate(BaseModel):
    """Validated payload for updating mutable measurement parameter fields."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=150)
    utility_type: UtilityType | None = None
    default_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    value_semantics: ValueSemantics | None = None
    min_valid_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    max_valid_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    is_active: bool | None = None

    @field_validator("display_name", "default_unit_code", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_fields(self) -> "MeasurementParameterUpdate":
        validate_non_null_fields(
            self,
            (
                "display_name",
                "utility_type",
                "default_unit_code",
                "value_semantics",
                "is_active",
            ),
        )
        if (
            self.min_valid_value is not None
            and self.max_valid_value is not None
            and self.min_valid_value > self.max_valid_value
        ):
            raise ValueError("min_valid_value must not exceed max_valid_value")
        return self


class MeasurementParameterFilters(BaseModel):
    """Query filters for listing canonical measurement parameters."""

    model_config = ConfigDict(extra="forbid")

    utility_type: UtilityType | None = None
    is_active: bool | None = None


class MeasurementParameterResponse(BaseModel):
    """Serialized measurement parameter response."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    parameter_code: str
    display_name: str
    utility_type: UtilityType
    default_unit_code: str
    value_semantics: ValueSemantics
    min_valid_value: Decimal | None
    max_valid_value: Decimal | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class MeasurementParameterListResponse(BaseModel):
    """Envelope for measurement parameter list queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[MeasurementParameterResponse]
    total: int = Field(ge=0)
