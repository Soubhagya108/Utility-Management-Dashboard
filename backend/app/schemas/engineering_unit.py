from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_non_null_fields,
)


class EngineeringUnitCreate(BaseModel):
    """Validated payload for registering a canonical engineering unit."""

    model_config = ConfigDict(extra="forbid")

    unit_code: str = Field(min_length=1, max_length=32)
    display_symbol: str = Field(min_length=1, max_length=32)
    quantity_type: str = Field(min_length=1, max_length=32)
    is_active: bool = True

    @field_validator("unit_code", "display_symbol", "quantity_type", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class EngineeringUnitUpdate(BaseModel):
    """Validated payload for updating mutable engineering unit metadata."""

    model_config = ConfigDict(extra="forbid")

    display_symbol: str | None = Field(default=None, min_length=1, max_length=32)
    quantity_type: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = None

    @field_validator("display_symbol", "quantity_type", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "EngineeringUnitUpdate":
        validate_non_null_fields(self, ("display_symbol", "quantity_type", "is_active"))
        return self


class EngineeringUnitFilters(BaseModel):
    """Query filters for engineering unit catalog listing."""

    model_config = ConfigDict(extra="forbid")

    quantity_type: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = None

    @field_validator("quantity_type", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class EngineeringUnitResponse(BaseModel):
    """Serialized engineering unit response."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    unit_code: str
    display_symbol: str
    quantity_type: str
    is_active: bool
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def created_at_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "created_at")


class EngineeringUnitListResponse(BaseModel):
    """Envelope for engineering unit list queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[EngineeringUnitResponse]
    total: int = Field(ge=0)
