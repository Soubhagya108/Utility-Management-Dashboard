from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import (
    require_timezone_aware,
    strip_optional_text,
    validate_iana_timezone,
    validate_non_null_fields,
)
from app.schemas.measurement_parameter import ValueSemantics


MeterScopeType = Literal[
    "plant",
    "area",
    "equipment",
    "multi_equipment",
    "virtual",
]
ResetPolicy = Literal["flag_unavailable", "rollover_wrap"]
DedupPolicy = Literal["latest_wins", "flag_conflict"]
SourceDataType = Literal["float", "integer", "decimal", "boolean", "string"]
TimestampConvention = Literal["point_in_time", "interval_start", "interval_end"]
MappingStatus = Literal["draft", "mapped", "verified"]
NUMERIC_SOURCE_DATA_TYPES = frozenset({"float", "integer", "decimal"})


def validate_cumulative_parameter_settings(
    *,
    reading_mode: ValueSemantics,
    register_max_value: Decimal | None,
    rollover_threshold_ratio: Decimal | None,
    reset_policy: ResetPolicy,
    boundary_tolerance_seconds: int | None,
) -> None:
    """Enforce cumulative and rollover configuration invariants."""
    if reading_mode != "cumulative_register":
        if (
            reset_policy == "rollover_wrap"
            or register_max_value is not None
            or rollover_threshold_ratio is not None
            or boundary_tolerance_seconds is not None
        ):
            raise ValueError(
                "Cumulative/rollover settings (register_max_value, "
                "rollover_threshold_ratio, boundary_tolerance_seconds, and "
                "reset_policy='rollover_wrap') are only allowed when "
                "reading_mode is 'cumulative_register'"
            )
    elif reset_policy == "rollover_wrap" and register_max_value is None:
        raise ValueError(
            "register_max_value is required when reset_policy is 'rollover_wrap'"
        )


def validate_mapping_completeness(
    *,
    mapping_status: MappingStatus,
    source_measurement: str | None,
    source_field: str | None,
    source_data_type: SourceDataType,
    source_unit_code: str | None,
) -> None:
    """Require complete source metadata when promoting a mapping beyond draft."""
    if mapping_status not in ("mapped", "verified"):
        return
    if source_measurement is None:
        raise ValueError(
            f"source_measurement is required when mapping_status is '{mapping_status}'"
        )
    if source_field is None:
        raise ValueError(
            f"source_field is required when mapping_status is '{mapping_status}'"
        )
    if (
        source_data_type in NUMERIC_SOURCE_DATA_TYPES
        and source_unit_code is None
    ):
        raise ValueError(
            "source_unit_code is required for numeric mappings when "
            f"mapping_status is '{mapping_status}'"
        )


def _validate_tag_filters(
    value: dict[str, str] | None,
) -> dict[str, str] | None:
    if value is None:
        return None
    cleaned: dict[str, str] = {}
    for key, tag_value in value.items():
        norm_key = key.strip()
        norm_val = tag_value.strip()
        if not norm_key or not norm_val:
            raise ValueError("source_tag_filters keys and values must not be blank")
        cleaned[norm_key] = norm_val
    return cleaned


class MeterCreate(BaseModel):
    """Validated payload for registering a utility meter."""

    model_config = ConfigDict(extra="forbid")

    meter_id: str = Field(min_length=1, max_length=100)
    meter_code: str | None = Field(default=None, min_length=1, max_length=32)
    meter_name: str = Field(min_length=1, max_length=150)
    utility_type: str = Field(min_length=1, max_length=32)
    scope_type: MeterScopeType
    meter_role: str | None = Field(default=None, min_length=1, max_length=64)
    plant_id: str = Field(min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    parent_meter_id: str | None = Field(default=None, min_length=1, max_length=100)
    include_in_plant_total: bool = False
    communication_protocol: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )
    communication_address: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )
    remarks: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool = True

    @field_validator(
        "meter_id",
        "meter_code",
        "meter_name",
        "utility_type",
        "meter_role",
        "plant_id",
        "area_id",
        "parent_meter_id",
        "communication_protocol",
        "communication_address",
        "remarks",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_meter_invariants(self) -> "MeterCreate":
        if self.utility_type.lower() == "production":
            raise ValueError(
                "production data must use the dedicated production model, not meters"
            )
        if self.parent_meter_id is not None and self.parent_meter_id == self.meter_id:
            raise ValueError("parent_meter_id must not reference the meter itself")
        if self.scope_type == "plant" and self.area_id is not None:
            raise ValueError("plant-scoped meters cannot specify area_id")
        if self.include_in_plant_total and self.scope_type in (
            "equipment",
            "multi_equipment",
        ):
            raise ValueError(
                "equipment and multi_equipment meters cannot set include_in_plant_total"
            )
        return self


class MeterUpdate(BaseModel):
    """Validated payload for partially updating a meter record."""

    model_config = ConfigDict(extra="forbid")

    meter_code: str | None = Field(default=None, min_length=1, max_length=32)
    meter_name: str | None = Field(default=None, min_length=1, max_length=150)
    utility_type: str | None = Field(default=None, min_length=1, max_length=32)
    scope_type: MeterScopeType | None = None
    meter_role: str | None = Field(default=None, min_length=1, max_length=64)
    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    parent_meter_id: str | None = Field(default=None, min_length=1, max_length=100)
    include_in_plant_total: bool | None = None
    communication_protocol: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )
    communication_address: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )
    remarks: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool | None = None

    @field_validator(
        "meter_code",
        "meter_name",
        "utility_type",
        "meter_role",
        "plant_id",
        "area_id",
        "parent_meter_id",
        "communication_protocol",
        "communication_address",
        "remarks",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "MeterUpdate":
        validate_non_null_fields(
            self,
            (
                "meter_name",
                "utility_type",
                "scope_type",
                "plant_id",
                "include_in_plant_total",
                "is_active",
            ),
        )
        if self.utility_type is not None and self.utility_type.lower() == "production":
            raise ValueError(
                "production data must use the dedicated production model, not meters"
            )
        return self


class MeterFilters(BaseModel):
    """Query filters and pagination for listing registered meters."""

    model_config = ConfigDict(extra="forbid")

    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    area_id: str | None = Field(default=None, min_length=1, max_length=100)
    equipment_id: str | None = Field(default=None, min_length=1, max_length=100)
    utility_type: str | None = Field(default=None, min_length=1, max_length=32)
    scope_type: MeterScopeType | None = None
    is_active: bool | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator(
        "plant_id",
        "area_id",
        "equipment_id",
        "utility_type",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class MeterEquipmentLinkItem(BaseModel):
    """One equipment link item attached to a meter."""

    model_config = ConfigDict(extra="forbid")

    equipment_id: str = Field(min_length=1, max_length=100)
    relationship_role: str = Field(
        default="monitored_load",
        min_length=1,
        max_length=32,
    )

    @field_validator("equipment_id", "relationship_role", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)


class MeterEquipmentLinksUpdate(BaseModel):
    """Validated payload replacing the equipment links of a meter."""

    model_config = ConfigDict(extra="forbid")

    links: list[MeterEquipmentLinkItem]


class MeterEquipmentLinkResponse(BaseModel):
    """Serialized meter-equipment association."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    meter_id: str
    equipment_id: str
    relationship_role: str
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def created_at_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "created_at")


class MeterParameterMappingCreate(BaseModel):
    """Validated payload for adding a schema-flexible source mapping (sign-preserving)."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    priority: int = Field(default=1, ge=1)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    source_measurement: str | None = Field(default=None, min_length=1, max_length=150)
    source_field: str | None = Field(default=None, min_length=1, max_length=150)
    source_tag_filters: dict[str, str] | None = None
    source_data_type: SourceDataType = "float"
    source_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    conversion_factor: Decimal = Field(
        default=Decimal("1"),
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=8,
        allow_inf_nan=False,
    )
    conversion_offset: Decimal = Field(
        default=Decimal("0"),
        max_digits=18,
        decimal_places=8,
        allow_inf_nan=False,
    )
    timestamp_convention: TimestampConvention = "point_in_time"
    source_timestamp_tz: str = Field(default="UTC", min_length=1, max_length=64)
    source_value_mapping: dict[str, object] | None = None
    sentinel_error_values: list[object] | None = None
    mapping_status: MappingStatus = "draft"
    is_active: bool = True

    @field_validator(
        "source_id",
        "source_measurement",
        "source_field",
        "source_unit_code",
        "source_timestamp_tz",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("effective_from", "effective_to")
    @classmethod
    def effective_timestamps_must_be_aware(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None:
            return require_timezone_aware(value, "effective timestamp")
        return None

    @field_validator("source_timestamp_tz")
    @classmethod
    def source_tz_must_be_valid(cls, value: str) -> str:
        validated = validate_iana_timezone(value)
        assert validated is not None
        return validated

    @field_validator("source_tag_filters")
    @classmethod
    def tag_filters_must_be_nonempty(
        cls,
        value: dict[str, str] | None,
    ) -> dict[str, str] | None:
        return _validate_tag_filters(value)

    @model_validator(mode="after")
    def validate_effective_window(self) -> "MeterParameterMappingCreate":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_from >= self.effective_to
        ):
            raise ValueError("effective_from must precede effective_to")
        validate_mapping_completeness(
            mapping_status=self.mapping_status,
            source_measurement=self.source_measurement,
            source_field=self.source_field,
            source_data_type=self.source_data_type,
            source_unit_code=self.source_unit_code,
        )
        return self


class MeterParameterMappingUpdate(BaseModel):
    """Validated payload for updating a meter parameter source mapping."""

    model_config = ConfigDict(extra="forbid")

    source_id: str | None = Field(default=None, min_length=1, max_length=100)
    priority: int | None = Field(default=None, ge=1)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    source_measurement: str | None = Field(default=None, min_length=1, max_length=150)
    source_field: str | None = Field(default=None, min_length=1, max_length=150)
    source_tag_filters: dict[str, str] | None = None
    source_data_type: SourceDataType | None = None
    source_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    conversion_factor: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=8,
        allow_inf_nan=False,
    )
    conversion_offset: Decimal | None = Field(
        default=None,
        max_digits=18,
        decimal_places=8,
        allow_inf_nan=False,
    )
    timestamp_convention: TimestampConvention | None = None
    source_timestamp_tz: str | None = Field(default=None, min_length=1, max_length=64)
    source_value_mapping: dict[str, object] | None = None
    sentinel_error_values: list[object] | None = None
    mapping_status: MappingStatus | None = None
    is_active: bool | None = None

    @field_validator(
        "source_id",
        "source_measurement",
        "source_field",
        "source_unit_code",
        "source_timestamp_tz",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("effective_from", "effective_to")
    @classmethod
    def effective_timestamps_must_be_aware(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None:
            return require_timezone_aware(value, "effective timestamp")
        return None

    @field_validator("source_timestamp_tz")
    @classmethod
    def source_tz_must_be_valid(cls, value: str | None) -> str | None:
        return validate_iana_timezone(value)

    @field_validator("source_tag_filters")
    @classmethod
    def tag_filters_must_be_nonempty(
        cls,
        value: dict[str, str] | None,
    ) -> dict[str, str] | None:
        return _validate_tag_filters(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "MeterParameterMappingUpdate":
        validate_non_null_fields(
            self,
            (
                "source_id",
                "priority",
                "source_data_type",
                "conversion_factor",
                "conversion_offset",
                "timestamp_convention",
                "source_timestamp_tz",
                "mapping_status",
                "is_active",
            ),
        )
        return self


class MeterParameterMappingResponse(BaseModel):
    """Serialized meter parameter mapping record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    meter_parameter_id: int
    source_id: str
    priority: int
    effective_from: datetime | None
    effective_to: datetime | None
    source_measurement: str | None
    source_field: str | None
    source_tag_filters: dict[str, str] | None
    source_data_type: SourceDataType
    source_unit_code: str | None
    conversion_factor: Decimal
    conversion_offset: Decimal
    timestamp_convention: TimestampConvention
    source_timestamp_tz: str
    source_value_mapping: dict[str, object] | None
    sentinel_error_values: list[object] | None
    mapping_status: MappingStatus
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("effective_from", "effective_to")
    @classmethod
    def effective_timestamps_must_be_aware(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None:
            return require_timezone_aware(value, "effective timestamp")
        return None

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class MeterParameterMappingListResponse(BaseModel):
    """Envelope for listing source mappings of a meter parameter."""

    model_config = ConfigDict(extra="forbid")

    items: list[MeterParameterMappingResponse]
    total: int = Field(ge=0)


class MeterParameterCreate(BaseModel):
    """Validated payload for binding a standard parameter contract to a meter."""

    model_config = ConfigDict(extra="forbid")

    parameter_code: str = Field(min_length=1, max_length=100)
    target_unit_code: str = Field(min_length=1, max_length=32)
    reading_mode: ValueSemantics
    register_max_value: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    rollover_threshold_ratio: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("1"),
        max_digits=5,
        decimal_places=4,
        allow_inf_nan=False,
    )
    reset_policy: ResetPolicy = "flag_unavailable"
    boundary_tolerance_seconds: int | None = Field(default=None, gt=0)
    expected_interval_seconds: int | None = Field(default=None, gt=0)
    freshness_stale_seconds: int | None = Field(default=None, gt=0)
    offline_timeout_seconds: int | None = Field(default=None, gt=0)
    dedup_policy: DedupPolicy = "latest_wins"
    is_active: bool = True

    @field_validator("parameter_code", "target_unit_code", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "MeterParameterCreate":
        if (
            self.offline_timeout_seconds is not None
            and self.freshness_stale_seconds is not None
            and self.offline_timeout_seconds < self.freshness_stale_seconds
        ):
            raise ValueError(
                "offline_timeout_seconds must be greater than or equal to "
                "freshness_stale_seconds"
            )
        validate_cumulative_parameter_settings(
            reading_mode=self.reading_mode,
            register_max_value=self.register_max_value,
            rollover_threshold_ratio=self.rollover_threshold_ratio,
            reset_policy=self.reset_policy,
            boundary_tolerance_seconds=self.boundary_tolerance_seconds,
        )
        return self


class MeterParameterUpdate(BaseModel):
    """Validated payload for updating a meter parameter contract."""

    model_config = ConfigDict(extra="forbid")

    target_unit_code: str | None = Field(default=None, min_length=1, max_length=32)
    reading_mode: ValueSemantics | None = None
    register_max_value: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=24,
        decimal_places=8,
        allow_inf_nan=False,
    )
    rollover_threshold_ratio: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("1"),
        max_digits=5,
        decimal_places=4,
        allow_inf_nan=False,
    )
    reset_policy: ResetPolicy | None = None
    boundary_tolerance_seconds: int | None = Field(default=None, gt=0)
    expected_interval_seconds: int | None = Field(default=None, gt=0)
    freshness_stale_seconds: int | None = Field(default=None, gt=0)
    offline_timeout_seconds: int | None = Field(default=None, gt=0)
    dedup_policy: DedupPolicy | None = None
    is_active: bool | None = None

    @field_validator("target_unit_code", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "MeterParameterUpdate":
        validate_non_null_fields(
            self,
            (
                "target_unit_code",
                "reading_mode",
                "reset_policy",
                "dedup_policy",
                "is_active",
            ),
        )
        return self


class MeterParameterResponse(BaseModel):
    """Serialized logical meter parameter contract."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    meter_id: str
    parameter_code: str
    target_unit_code: str
    reading_mode: ValueSemantics
    register_max_value: Decimal | None
    rollover_threshold_ratio: Decimal | None
    reset_policy: ResetPolicy
    boundary_tolerance_seconds: int | None
    expected_interval_seconds: int | None
    freshness_stale_seconds: int | None
    offline_timeout_seconds: int | None
    dedup_policy: DedupPolicy
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class MeterParameterDetailResponse(MeterParameterResponse):
    """Meter parameter contract with its source mappings."""

    mappings: list[MeterParameterMappingResponse] = Field(default_factory=list)


class MeterParameterListResponse(BaseModel):
    """Envelope for listing parameters of a registered meter."""

    model_config = ConfigDict(extra="forbid")

    items: list[MeterParameterDetailResponse]
    total: int = Field(ge=0)


class MeterResponse(BaseModel):
    """Serialized meter summary record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    meter_id: str
    meter_code: str | None
    meter_name: str
    utility_type: str
    scope_type: MeterScopeType
    meter_role: str | None
    plant_id: str
    area_id: str | None
    parent_meter_id: str | None
    include_in_plant_total: bool
    communication_protocol: str | None
    communication_address: str | None
    remarks: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def timestamps_must_be_aware(cls, value: datetime) -> datetime:
        return require_timezone_aware(value, "timestamp values")


class MeterDetailResponse(MeterResponse):
    """Detailed meter record including equipment links and configured parameters."""

    equipment_links: list[MeterEquipmentLinkResponse] = Field(default_factory=list)
    parameters: list[MeterParameterDetailResponse] = Field(default_factory=list)


class MeterListResponse(BaseModel):
    """Paginated response envelope for registered meter queries."""

    model_config = ConfigDict(extra="forbid")

    items: list[MeterResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool
