from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_non_null_fields,
)


class EquipmentCreate(BaseModel):
    """Validated payload for registering an industrial equipment asset."""

    model_config = ConfigDict(extra="forbid")

    equipment_id: str = Field(min_length=1, max_length=100)
    equipment_code: str | None = Field(default=None, min_length=1, max_length=32)
    equipment_name: str = Field(min_length=1, max_length=150)
    plant_id: str = Field(min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_type: str = Field(min_length=1, max_length=64)
    utility_domain: str | None = Field(default=None, min_length=1, max_length=32)
    rated_capacity_value: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=4,
        allow_inf_nan=False,
    )
    rated_capacity_unit: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
    )
    notes: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool = True

    @field_validator(
        "equipment_id",
        "equipment_code",
        "equipment_name",
        "plant_id",
        "area_id",
        "equipment_type",
        "utility_domain",
        "rated_capacity_unit",
        "notes",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_rated_capacity_pairing(self) -> "EquipmentCreate":
        if (self.rated_capacity_value is None) != (
            self.rated_capacity_unit is None
        ):
            raise ValueError(
                "rated_capacity_value and rated_capacity_unit must both be "
                "provided or both be null"
            )
        return self


class EquipmentUpdate(BaseModel):
    """Validated payload for partially updating an equipment record."""

    model_config = ConfigDict(extra="forbid")

    equipment_code: str | None = Field(default=None, min_length=1, max_length=32)
    equipment_name: str | None = Field(default=None, min_length=1, max_length=150)
    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_type: str | None = Field(default=None, min_length=1, max_length=64)
    utility_domain: str | None = Field(default=None, min_length=1, max_length=32)
    rated_capacity_value: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=4,
        allow_inf_nan=False,
    )
    rated_capacity_unit: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
    )
    notes: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool | None = None

    @field_validator(
        "equipment_code",
        "equipment_name",
        "plant_id",
        "area_id",
        "equipment_type",
        "utility_domain",
        "rated_capacity_unit",
        "notes",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "EquipmentUpdate":
        validate_non_null_fields(
            self,
            ("equipment_name", "plant_id", "equipment_type", "is_active"),
        )
        return self


class EquipmentFilters(BaseModel):
    """Query filters and pagination for listing equipment records."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_type: str | None = Field(default=None, min_length=1, max_length=64)
    utility_domain: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator(
        "plant_id",
        "area_id",
        "equipment_type",
        "utility_domain",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class EquipmentResponse(BaseModel):
    """Serialized equipment master record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    equipment_id: str
    equipment_code: str | None
    equipment_name: str
    plant_id: str
    area_id: str | None
    equipment_type: str
    utility_domain: str | None
    rated_capacity_value: Decimal | None
    rated_capacity_unit: str | None
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class EquipmentListResponse(BaseModel):
    """Paginated response envelope for equipment queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[EquipmentResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool
