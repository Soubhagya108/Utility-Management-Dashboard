from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas._validators import require_timezone_aware
from app.schemas.electricity_measurement import QualityStatus


class NormalizedTelemetrySample(BaseModel):
    """Canonical telemetry normalization DTO contract preserving signed raw & scaled values.

    - Preserves original signed raw_value alongside scaled normalized_value.
    - Separates quality_status from diagnostic validation_flags so negative or
      out-of-range readings remain traceable for engineering inspection while
      being excluded from official KPI calculations.
    """

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    parameter_code: str = Field(min_length=1, max_length=100)
    raw_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    raw_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    normalized_value: Decimal | None = Field(
        default=None,
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    target_unit_code: str = Field(min_length=1, max_length=32)
    timestamp_utc: datetime
    quality_status: QualityStatus
    validation_flags: list[str] = Field(default_factory=list)
    source_id: str | None = Field(default=None, min_length=1, max_length=100)
    mapping_id: int | None = None

    @field_validator("timestamp_utc")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp_utc")

    @property
    def is_usable_for_official_kpi(self) -> bool:
        """Return True only when the reading is valid and has a numeric normalized value."""
        return (
            self.quality_status == "valid"
            and self.normalized_value is not None
        )
