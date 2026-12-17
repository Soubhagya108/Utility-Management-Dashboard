from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_non_null_fields,
)


AreaType = Literal[
    "department",
    "substation",
    "utility_block",
    "line",
    "storage",
    "other",
]


class AreaCreate(BaseModel):
    """Validated payload for registering an area/department within a plant."""

    model_config = ConfigDict(extra="forbid")

    area_id: str = Field(min_length=1, max_length=100)
    area_name: str = Field(min_length=1, max_length=150)
    parent_area_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_type: AreaType | None = None
    is_active: bool = True

    @field_validator("area_id", "area_name", "parent_area_id", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_not_self_parent(self) -> "AreaCreate":
        if self.parent_area_id is not None and self.parent_area_id == self.area_id:
            raise ValueError("parent_area_id must not reference the area itself")
        return self


class AreaUpdate(BaseModel):
    """Validated payload for updating mutable area attributes."""

    model_config = ConfigDict(extra="forbid")

    area_name: str | None = Field(default=None, min_length=1, max_length=150)
    parent_area_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_type: AreaType | None = None
    is_active: bool | None = None

    @field_validator("area_name", "parent_area_id", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "AreaUpdate":
        validate_non_null_fields(self, ("area_name", "is_active"))
        return self


class AreaFilters(BaseModel):
    """Query filters for listing areas belonging to a plant."""

    model_config = ConfigDict(extra="forbid")

    parent_area_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_type: AreaType | None = None
    is_active: bool | None = None

    @field_validator("parent_area_id", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class AreaResponse(BaseModel):
    """Serialized area/department record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    area_id: str
    plant_id: str
    parent_area_id: str | None
    area_name: str
    area_type: AreaType | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class AreaListResponse(BaseModel):
    """Envelope for area list queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[AreaResponse]
    total: int = Field(ge=0)
