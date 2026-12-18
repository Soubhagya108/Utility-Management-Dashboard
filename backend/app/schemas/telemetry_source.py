from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_iana_timezone,
    validate_non_null_fields,
)


TelemetrySourceType = Literal[
    "influxdb_v2",
    "influxdb_v3",
    "postgresql_measurements",
    "manual",
]


class TelemetrySourceCreate(BaseModel):
    """Validated payload for registering a logical telemetry data source."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    source_name: str = Field(min_length=1, max_length=150)
    source_type: TelemetrySourceType
    connection_profile_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )
    influx_org: str | None = Field(default=None, min_length=1, max_length=150)
    influx_bucket: str | None = Field(default=None, min_length=1, max_length=150)
    default_timezone: str = Field(default="UTC", min_length=1, max_length=64)
    notes: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool = True

    @field_validator(
        "source_id",
        "source_name",
        "connection_profile_key",
        "influx_org",
        "influx_bucket",
        "default_timezone",
        "notes",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("default_timezone")
    @classmethod
    def timezone_must_be_valid(cls, value: str) -> str:
        validated = validate_iana_timezone(value)
        assert validated is not None
        return validated

    @model_validator(mode="after")
    def validate_influx_metadata(self) -> "TelemetrySourceCreate":
        if self.source_type in ("influxdb_v2", "influxdb_v3") and not self.influx_bucket:
            raise ValueError(
                "influx_bucket is required for InfluxDB telemetry sources"
            )
        if self.source_type == "influxdb_v2" and not self.influx_org:
            raise ValueError(
                "influx_org is required for influxdb_v2 telemetry sources"
            )
        return self


class TelemetrySourceUpdate(BaseModel):
    """Validated payload for updating mutable telemetry source metadata."""

    model_config = ConfigDict(extra="forbid")

    source_name: str | None = Field(default=None, min_length=1, max_length=150)
    source_type: TelemetrySourceType | None = None
    connection_profile_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )
    influx_org: str | None = Field(default=None, min_length=1, max_length=150)
    influx_bucket: str | None = Field(default=None, min_length=1, max_length=150)
    default_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    notes: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool | None = None

    @field_validator(
        "source_name",
        "connection_profile_key",
        "influx_org",
        "influx_bucket",
        "default_timezone",
        "notes",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("default_timezone")
    @classmethod
    def timezone_must_be_valid(cls, value: str | None) -> str | None:
        return validate_iana_timezone(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "TelemetrySourceUpdate":
        validate_non_null_fields(
            self,
            ("source_name", "source_type", "default_timezone", "is_active"),
        )
        return self


class TelemetrySourceFilters(BaseModel):
    """Query filters and pagination for listing telemetry sources."""

    model_config = ConfigDict(extra="forbid")

    source_type: TelemetrySourceType | None = None
    is_active: bool | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class TelemetrySourceResponse(BaseModel):
    """Serialized telemetry source master record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    source_id: str
    source_name: str
    source_type: TelemetrySourceType
    connection_profile_key: str | None
    influx_org: str | None
    influx_bucket: str | None
    default_timezone: str
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class TelemetrySourceListResponse(BaseModel):
    """Paginated response envelope for telemetry source queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[TelemetrySourceResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool
