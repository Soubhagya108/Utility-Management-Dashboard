from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Meter(Base):
    """Master record for a physical or virtual utility meter across utilities."""

    __tablename__ = "meters"
    __table_args__ = (
        CheckConstraint(
            "length(trim(meter_id)) > 0",
            name="meter_id_nonempty",
        ),
        CheckConstraint(
            "meter_code IS NULL OR length(trim(meter_code)) > 0",
            name="meter_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(meter_name)) > 0",
            name="meter_name_nonempty",
        ),
        CheckConstraint(
            "length(trim(utility_type)) > 0",
            name="utility_type_nonempty",
        ),
        CheckConstraint(
            "lower(trim(utility_type)) <> 'production'",
            name="utility_type_not_production",
        ),
        CheckConstraint(
            "scope_type IN ('plant', 'area', 'equipment', 'multi_equipment', 'virtual')",
            name="scope_type_supported",
        ),
        CheckConstraint(
            "meter_role IS NULL OR length(trim(meter_role)) > 0",
            name="meter_role_nonempty",
        ),
        CheckConstraint(
            "parent_meter_id IS NULL OR parent_meter_id <> meter_id",
            name="no_self_parent",
        ),
        CheckConstraint(
            "scope_type <> 'plant' OR area_id IS NULL",
            name="plant_scope_no_area",
        ),
        CheckConstraint(
            "NOT include_in_plant_total OR scope_type NOT IN ('equipment', 'multi_equipment')",
            name="plant_total_scope_guard",
        ),
        CheckConstraint(
            "communication_protocol IS NULL OR length(trim(communication_protocol)) > 0",
            name="communication_protocol_nonempty",
        ),
        CheckConstraint(
            "communication_address IS NULL OR length(trim(communication_address)) > 0",
            name="communication_address_nonempty",
        ),
        CheckConstraint(
            "remarks IS NULL OR length(trim(remarks)) > 0",
            name="remarks_nonempty",
        ),
        UniqueConstraint(
            "plant_id",
            "meter_code",
            name="uq_meters_plant_meter_code",
        ),
        Index("ix_meters_plant_active", "plant_id", "is_active"),
        Index("ix_meters_area_id", "area_id"),
        Index("ix_meters_parent_meter_id", "parent_meter_id"),
        Index("ix_meters_utility_active", "utility_type", "is_active"),
    )

    meter_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    meter_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    meter_name: Mapped[str] = mapped_column(String(150), nullable=False)
    utility_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    meter_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    plant_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("plants.plant_id", ondelete="RESTRICT"),
        nullable=False,
    )
    area_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("areas.area_id", ondelete="RESTRICT"),
        nullable=True,
    )
    parent_meter_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("meters.meter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    include_in_plant_total: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    communication_protocol: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    communication_address: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    remarks: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    plant = relationship("Plant")
    area = relationship("Area")
    parent_meter = relationship(
        "Meter",
        remote_side=[meter_id],
        back_populates="child_meters",
    )
    child_meters = relationship(
        "Meter",
        back_populates="parent_meter",
        passive_deletes=True,
    )
    equipment_links = relationship(
        "MeterEquipmentLink",
        back_populates="meter",
        passive_deletes=True,
    )
    parameters = relationship(
        "MeterParameter",
        back_populates="meter",
        passive_deletes=True,
    )


class MeterEquipmentLink(Base):
    """Association between a registered meter and one or more equipment assets."""

    __tablename__ = "meter_equipment_links"
    __table_args__ = (
        CheckConstraint(
            "length(trim(relationship_role)) > 0",
            name="relationship_role_nonempty",
        ),
        Index("ix_meter_equipment_links_equipment_id", "equipment_id"),
    )

    meter_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("meters.meter_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    equipment_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("equipment.equipment_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    relationship_role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="monitored_load",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    meter = relationship("Meter", back_populates="equipment_links")
    equipment = relationship("Equipment")


class MeterParameter(Base):
    """Logical standardized parameter contract configured for a specific meter."""

    __tablename__ = "meter_parameters"
    __table_args__ = (
        CheckConstraint(
            "reading_mode IN ("
            "'instantaneous', 'cumulative_register', 'interval_delta', 'state_flag'"
            ")",
            name="reading_mode_supported",
        ),
        CheckConstraint(
            "reset_policy IN ('flag_unavailable', 'rollover_wrap')",
            name="reset_policy_supported",
        ),
        CheckConstraint(
            "dedup_policy IN ('latest_wins', 'flag_conflict')",
            name="dedup_policy_supported",
        ),
        CheckConstraint(
            "register_max_value IS NULL OR register_max_value > 0",
            name="register_max_value_positive",
        ),
        CheckConstraint(
            "rollover_threshold_ratio IS NULL OR "
            "(rollover_threshold_ratio > 0 AND rollover_threshold_ratio <= 1)",
            name="rollover_threshold_ratio_range",
        ),
        CheckConstraint(
            "boundary_tolerance_seconds IS NULL OR boundary_tolerance_seconds > 0",
            name="boundary_tolerance_positive",
        ),
        CheckConstraint(
            "expected_interval_seconds IS NULL OR expected_interval_seconds > 0",
            name="expected_interval_positive",
        ),
        CheckConstraint(
            "freshness_stale_seconds IS NULL OR freshness_stale_seconds > 0",
            name="freshness_stale_positive",
        ),
        CheckConstraint(
            "offline_timeout_seconds IS NULL OR offline_timeout_seconds > 0",
            name="offline_timeout_positive",
        ),
        CheckConstraint(
            "offline_timeout_seconds IS NULL OR freshness_stale_seconds IS NULL "
            "OR offline_timeout_seconds >= freshness_stale_seconds",
            name="offline_gte_stale",
        ),
        UniqueConstraint(
            "meter_id",
            "parameter_code",
            name="uq_meter_parameters_meter_param",
        ),
        Index("ix_meter_parameters_meter_active", "meter_id", "is_active"),
        Index("ix_meter_parameters_parameter_code", "parameter_code"),
        Index("ix_meter_parameters_target_unit_code", "target_unit_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("meters.meter_id", ondelete="RESTRICT"),
        nullable=False,
    )
    parameter_code: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("measurement_parameters.parameter_code", ondelete="RESTRICT"),
        nullable=False,
    )
    target_unit_code: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=False,
    )
    reading_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    register_max_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )
    rollover_threshold_ratio: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
    )
    reset_policy: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="flag_unavailable",
    )
    boundary_tolerance_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    expected_interval_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    freshness_stale_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    offline_timeout_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    dedup_policy: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="latest_wins",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    meter = relationship("Meter", back_populates="parameters")
    parameter = relationship("MeasurementParameter")
    target_unit = relationship("EngineeringUnit")
    mappings = relationship(
        "MeterParameterMapping",
        back_populates="meter_parameter",
        passive_deletes=True,
    )


class MeterParameterMapping(Base):
    """Schema-flexible source mapping, fallback priority, and unit-scaling rule."""

    __tablename__ = "meter_parameter_mappings"
    __table_args__ = (
        CheckConstraint("priority >= 1", name="priority_positive"),
        CheckConstraint(
            "effective_from IS NULL OR effective_to IS NULL OR effective_from < effective_to",
            name="effective_window_ordered",
        ),
        CheckConstraint(
            "source_measurement IS NULL OR length(trim(source_measurement)) > 0",
            name="source_measurement_nonempty",
        ),
        CheckConstraint(
            "source_field IS NULL OR length(trim(source_field)) > 0",
            name="source_field_nonempty",
        ),
        CheckConstraint(
            "source_data_type IN ('float', 'integer', 'decimal', 'boolean', 'string')",
            name="source_data_type_supported",
        ),
        CheckConstraint(
            "conversion_factor > 0",
            name="conversion_factor_positive",
        ),
        CheckConstraint(
            "timestamp_convention IN ('point_in_time', 'interval_start', 'interval_end')",
            name="timestamp_convention_supported",
        ),
        CheckConstraint(
            "length(trim(source_timestamp_tz)) > 0",
            name="source_timestamp_tz_nonempty",
        ),
        CheckConstraint(
            "mapping_status IN ('draft', 'mapped', 'verified')",
            name="mapping_status_supported",
        ),
        Index(
            "uq_mpm_active_open_end",
            "meter_parameter_id",
            "priority",
            unique=True,
            sqlite_where=text("is_active = 1 AND effective_to IS NULL"),
            postgresql_where=text("is_active IS true AND effective_to IS NULL"),
        ),
        Index(
            "ix_mpm_param_priority_active",
            "meter_parameter_id",
            "priority",
            "is_active",
        ),
        Index(
            "ix_mpm_source_measurement",
            "source_id",
            "source_measurement",
        ),
        Index("ix_mpm_source_unit_code", "source_unit_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_parameter_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("meter_parameters.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT"),
        nullable=False,
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    effective_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    source_measurement: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    source_field: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )
    source_tag_filters: Mapped[dict[str, str] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    source_data_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="float",
    )
    source_unit_code: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=True,
    )
    conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
        server_default=text("1"),
    )
    conversion_offset: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
        server_default=text("0"),
    )
    timestamp_convention: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="point_in_time",
    )
    source_timestamp_tz: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="UTC",
    )
    source_value_mapping: Mapped[dict[str, object] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    sentinel_error_values: Mapped[list[object] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    mapping_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="draft",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    meter_parameter = relationship("MeterParameter", back_populates="mappings")
    source = relationship("TelemetrySource")
    source_unit = relationship("EngineeringUnit")
