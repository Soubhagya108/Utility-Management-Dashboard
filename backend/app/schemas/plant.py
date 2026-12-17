from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_iana_timezone,
    validate_non_null_fields,
)


class PlantCreate(BaseModel):
    """Validated payload for creating a manufacturing plant."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str = Field(min_length=1, max_length=100)
    plant_code: str | None = Field(default=None, min_length=1, max_length=32)
    plant_name: str = Field(min_length=1, max_length=150)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    location: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool = True

    @field_validator(
        "plant_id",
        "plant_code",
        "plant_name",
        "timezone",
        "location",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_valid(cls, value: str) -> str:
        validated = validate_iana_timezone(value)
        assert validated is not None
        return validated


class PlantUpdate(BaseModel):
    """Validated payload for updating mutable plant attributes."""

    model_config = ConfigDict(extra="forbid")

    plant_code: str | None = Field(default=None, min_length=1, max_length=32)
    plant_name: str | None = Field(default=None, min_length=1, max_length=150)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    location: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None

    @field_validator(
        "plant_code",
        "plant_name",
        "timezone",
        "location",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_valid(cls, value: str | None) -> str | None:
        return validate_iana_timezone(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "PlantUpdate":
        validate_non_null_fields(self, ("plant_name", "timezone", "is_active"))
        return self


class PlantFilters(BaseModel):
    """Query filters and pagination for listing plants."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class PlantResponse(BaseModel):
    """Serialized plant master record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    plant_id: str
    plant_code: str | None
    plant_name: str
    timezone: str
    location: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class PlantListResponse(BaseModel):
    """Paginated response envelope for plant queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[PlantResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool
