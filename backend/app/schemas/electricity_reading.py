from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ElectricityReadingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    voltage: Decimal = Field(ge=Decimal("0"), max_digits=10, decimal_places=3)
    current: Decimal = Field(ge=Decimal("0"), max_digits=10, decimal_places=3)
    power_kw: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=4)
    frequency: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=7,
        decimal_places=3,
    )
    power_factor: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("1"),
        max_digits=5,
        decimal_places=4,
    )

    @field_validator("meter_id", mode="before")
    @classmethod
    def strip_meter_id(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class ElectricityReadingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    meter_id: str
    voltage: Decimal
    current: Decimal
    power_kw: Decimal
    frequency: Decimal | None
    power_factor: Decimal | None
    created_at: datetime
