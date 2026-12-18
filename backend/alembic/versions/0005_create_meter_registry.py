"""Create meter registry, equipment links, parameter contracts, and source mappings.

Revision ID: 0005_meter_registry
Revises: 0004_equipment_registry
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_meter_registry"
down_revision: Union[str, None] = "0004_equipment_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "telemetry_sources",
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("source_name", sa.String(length=150), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("connection_profile_key", sa.String(length=64), nullable=True),
        sa.Column("influx_org", sa.String(length=150), nullable=True),
        sa.Column("influx_bucket", sa.String(length=150), nullable=True),
        sa.Column(
            "default_timezone",
            sa.String(length=64),
            server_default="UTC",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(source_id)) > 0",
            name=op.f("ck_telemetry_sources_source_id_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(source_name)) > 0",
            name=op.f("ck_telemetry_sources_source_name_nonempty"),
        ),
        sa.CheckConstraint(
            "source_type IN ("
            "'influxdb_v2', 'influxdb_v3', 'postgresql_measurements', 'manual'"
            ")",
            name=op.f("ck_telemetry_sources_source_type_supported"),
        ),
        sa.CheckConstraint(
            "connection_profile_key IS NULL OR length(trim(connection_profile_key)) > 0",
            name=op.f("ck_telemetry_sources_connection_profile_key_nonempty"),
        ),
        sa.CheckConstraint(
            "influx_org IS NULL OR length(trim(influx_org)) > 0",
            name=op.f("ck_telemetry_sources_influx_org_nonempty"),
        ),
        sa.CheckConstraint(
            "influx_bucket IS NULL OR length(trim(influx_bucket)) > 0",
            name=op.f("ck_telemetry_sources_influx_bucket_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(default_timezone)) > 0",
            name=op.f("ck_telemetry_sources_default_timezone_nonempty"),
        ),
        sa.CheckConstraint(
            "notes IS NULL OR length(trim(notes)) > 0",
            name=op.f("ck_telemetry_sources_notes_nonempty"),
        ),
        sa.PrimaryKeyConstraint("source_id", name=op.f("pk_telemetry_sources")),
        sa.UniqueConstraint(
            "source_name",
            name=op.f("uq_telemetry_sources_source_name"),
        ),
    )
    op.create_index(
        "ix_telemetry_sources_type_active",
        "telemetry_sources",
        ["source_type", "is_active"],
        unique=False,
    )

    op.create_table(
        "meters",
        sa.Column("meter_id", sa.String(length=100), nullable=False),
        sa.Column("meter_code", sa.String(length=32), nullable=True),
        sa.Column("meter_name", sa.String(length=150), nullable=False),
        sa.Column("utility_type", sa.String(length=32), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("meter_role", sa.String(length=64), nullable=True),
        sa.Column("plant_id", sa.String(length=100), nullable=False),
        sa.Column("area_id", sa.String(length=100), nullable=True),
        sa.Column("parent_meter_id", sa.String(length=100), nullable=True),
        sa.Column(
            "include_in_plant_total",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("communication_protocol", sa.String(length=64), nullable=True),
        sa.Column("communication_address", sa.String(length=255), nullable=True),
        sa.Column("remarks", sa.String(length=500), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(meter_id)) > 0",
            name=op.f("ck_meters_meter_id_nonempty"),
        ),
        sa.CheckConstraint(
            "meter_code IS NULL OR length(trim(meter_code)) > 0",
            name=op.f("ck_meters_meter_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(meter_name)) > 0",
            name=op.f("ck_meters_meter_name_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(utility_type)) > 0",
            name=op.f("ck_meters_utility_type_nonempty"),
        ),
        sa.CheckConstraint(
            "lower(trim(utility_type)) <> 'production'",
            name=op.f("ck_meters_utility_type_not_production"),
        ),
        sa.CheckConstraint(
            "scope_type IN ('plant', 'area', 'equipment', 'multi_equipment', 'virtual')",
            name=op.f("ck_meters_scope_type_supported"),
        ),
        sa.CheckConstraint(
            "meter_role IS NULL OR length(trim(meter_role)) > 0",
            name=op.f("ck_meters_meter_role_nonempty"),
        ),
        sa.CheckConstraint(
            "parent_meter_id IS NULL OR parent_meter_id <> meter_id",
            name=op.f("ck_meters_no_self_parent"),
        ),
        sa.CheckConstraint(
            "scope_type <> 'plant' OR area_id IS NULL",
            name=op.f("ck_meters_plant_scope_no_area"),
        ),
        sa.CheckConstraint(
            "NOT include_in_plant_total OR scope_type NOT IN ('equipment', 'multi_equipment')",
            name=op.f("ck_meters_plant_total_scope_guard"),
        ),
        sa.CheckConstraint(
            "communication_protocol IS NULL OR length(trim(communication_protocol)) > 0",
            name=op.f("ck_meters_communication_protocol_nonempty"),
        ),
        sa.CheckConstraint(
            "communication_address IS NULL OR length(trim(communication_address)) > 0",
            name=op.f("ck_meters_communication_address_nonempty"),
        ),
        sa.CheckConstraint(
            "remarks IS NULL OR length(trim(remarks)) > 0",
            name=op.f("ck_meters_remarks_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["areas.area_id"],
            name=op.f("fk_meters_area_id_areas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parent_meter_id"],
            ["meters.meter_id"],
            name=op.f("fk_meters_parent_meter_id_meters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plant_id"],
            ["plants.plant_id"],
            name=op.f("fk_meters_plant_id_plants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("meter_id", name=op.f("pk_meters")),
        sa.UniqueConstraint(
            "plant_id",
            "meter_code",
            name=op.f("uq_meters_plant_meter_code"),
        ),
    )
    op.create_index(
        "ix_meters_plant_active",
        "meters",
        ["plant_id", "is_active"],
        unique=False,
    )
    op.create_index("ix_meters_area_id", "meters", ["area_id"], unique=False)
    op.create_index(
        "ix_meters_parent_meter_id",
        "meters",
        ["parent_meter_id"],
        unique=False,
    )
    op.create_index(
        "ix_meters_utility_active",
        "meters",
        ["utility_type", "is_active"],
        unique=False,
    )

    op.create_table(
        "meter_equipment_links",
        sa.Column("meter_id", sa.String(length=100), nullable=False),
        sa.Column("equipment_id", sa.String(length=100), nullable=False),
        sa.Column(
            "relationship_role",
            sa.String(length=32),
            server_default="monitored_load",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(relationship_role)) > 0",
            name=op.f("ck_meter_equipment_links_relationship_role_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["equipment_id"],
            ["equipment.equipment_id"],
            name=op.f("fk_meter_equipment_links_equipment_id_equipment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_id"],
            ["meters.meter_id"],
            name=op.f("fk_meter_equipment_links_meter_id_meters"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "meter_id",
            "equipment_id",
            name=op.f("pk_meter_equipment_links"),
        ),
    )
    op.create_index(
        "ix_meter_equipment_links_equipment_id",
        "meter_equipment_links",
        ["equipment_id"],
        unique=False,
    )

    op.create_table(
        "meter_parameters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meter_id", sa.String(length=100), nullable=False),
        sa.Column("parameter_code", sa.String(length=100), nullable=False),
        sa.Column("target_unit_code", sa.String(length=32), nullable=False),
        sa.Column("reading_mode", sa.String(length=32), nullable=False),
        sa.Column(
            "register_max_value",
            sa.Numeric(precision=24, scale=8),
            nullable=True,
        ),
        sa.Column(
            "rollover_threshold_ratio",
            sa.Numeric(precision=5, scale=4),
            nullable=True,
        ),
        sa.Column(
            "reset_policy",
            sa.String(length=32),
            server_default="flag_unavailable",
            nullable=False,
        ),
        sa.Column("boundary_tolerance_seconds", sa.Integer(), nullable=True),
        sa.Column("expected_interval_seconds", sa.Integer(), nullable=True),
        sa.Column("freshness_stale_seconds", sa.Integer(), nullable=True),
        sa.Column("offline_timeout_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "dedup_policy",
            sa.String(length=24),
            server_default="latest_wins",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reading_mode IN ("
            "'instantaneous', 'cumulative_register', 'interval_delta', 'state_flag'"
            ")",
            name=op.f("ck_meter_parameters_reading_mode_supported"),
        ),
        sa.CheckConstraint(
            "reset_policy IN ('flag_unavailable', 'rollover_wrap')",
            name=op.f("ck_meter_parameters_reset_policy_supported"),
        ),
        sa.CheckConstraint(
            "dedup_policy IN ('latest_wins', 'flag_conflict')",
            name=op.f("ck_meter_parameters_dedup_policy_supported"),
        ),
        sa.CheckConstraint(
            "register_max_value IS NULL OR register_max_value > 0",
            name=op.f("ck_meter_parameters_register_max_value_positive"),
        ),
        sa.CheckConstraint(
            "rollover_threshold_ratio IS NULL OR "
            "(rollover_threshold_ratio > 0 AND rollover_threshold_ratio <= 1)",
            name=op.f("ck_meter_parameters_rollover_threshold_ratio_range"),
        ),
        sa.CheckConstraint(
            "boundary_tolerance_seconds IS NULL OR boundary_tolerance_seconds > 0",
            name=op.f("ck_meter_parameters_boundary_tolerance_positive"),
        ),
        sa.CheckConstraint(
            "expected_interval_seconds IS NULL OR expected_interval_seconds > 0",
            name=op.f("ck_meter_parameters_expected_interval_positive"),
        ),
        sa.CheckConstraint(
            "freshness_stale_seconds IS NULL OR freshness_stale_seconds > 0",
            name=op.f("ck_meter_parameters_freshness_stale_positive"),
        ),
        sa.CheckConstraint(
            "offline_timeout_seconds IS NULL OR offline_timeout_seconds > 0",
            name=op.f("ck_meter_parameters_offline_timeout_positive"),
        ),
        sa.CheckConstraint(
            "offline_timeout_seconds IS NULL OR freshness_stale_seconds IS NULL "
            "OR offline_timeout_seconds >= freshness_stale_seconds",
            name=op.f("ck_meter_parameters_offline_gte_stale"),
        ),
        sa.ForeignKeyConstraint(
            ["meter_id"],
            ["meters.meter_id"],
            name=op.f("fk_meter_parameters_meter_id_meters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parameter_code"],
            ["measurement_parameters.parameter_code"],
            name=op.f("fk_meter_parameters_parameter_code_measurement_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_meter_parameters_target_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meter_parameters")),
        sa.UniqueConstraint(
            "meter_id",
            "parameter_code",
            name=op.f("uq_meter_parameters_meter_param"),
        ),
    )
    op.create_index(
        "ix_meter_parameters_meter_active",
        "meter_parameters",
        ["meter_id", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_meter_parameters_parameter_code",
        "meter_parameters",
        ["parameter_code"],
        unique=False,
    )
    op.create_index(
        "ix_meter_parameters_target_unit_code",
        "meter_parameters",
        ["target_unit_code"],
        unique=False,
    )

    op.create_table(
        "meter_parameter_mappings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meter_parameter_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column(
            "priority",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_measurement", sa.String(length=150), nullable=True),
        sa.Column("source_field", sa.String(length=150), nullable=True),
        sa.Column("source_tag_filters", sa.JSON(), nullable=True),
        sa.Column(
            "source_data_type",
            sa.String(length=24),
            server_default="float",
            nullable=False,
        ),
        sa.Column("source_unit_code", sa.String(length=32), nullable=True),
        sa.Column(
            "conversion_factor",
            sa.Numeric(precision=18, scale=8),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "conversion_offset",
            sa.Numeric(precision=18, scale=8),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "timestamp_convention",
            sa.String(length=24),
            server_default="point_in_time",
            nullable=False,
        ),
        sa.Column(
            "source_timestamp_tz",
            sa.String(length=64),
            server_default="UTC",
            nullable=False,
        ),
        sa.Column("source_value_mapping", sa.JSON(), nullable=True),
        sa.Column("sentinel_error_values", sa.JSON(), nullable=True),
        sa.Column(
            "mapping_status",
            sa.String(length=24),
            server_default="draft",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "priority >= 1",
            name=op.f("ck_meter_parameter_mappings_priority_positive"),
        ),
        sa.CheckConstraint(
            "effective_from IS NULL OR effective_to IS NULL OR effective_from < effective_to",
            name=op.f("ck_meter_parameter_mappings_effective_window_ordered"),
        ),
        sa.CheckConstraint(
            "source_measurement IS NULL OR length(trim(source_measurement)) > 0",
            name=op.f("ck_meter_parameter_mappings_source_measurement_nonempty"),
        ),
        sa.CheckConstraint(
            "source_field IS NULL OR length(trim(source_field)) > 0",
            name=op.f("ck_meter_parameter_mappings_source_field_nonempty"),
        ),
        sa.CheckConstraint(
            "source_data_type IN ('float', 'integer', 'decimal', 'boolean', 'string')",
            name=op.f("ck_meter_parameter_mappings_source_data_type_supported"),
        ),
        sa.CheckConstraint(
            "conversion_factor > 0",
            name=op.f("ck_meter_parameter_mappings_conversion_factor_positive"),
        ),
        sa.CheckConstraint(
            "timestamp_convention IN ('point_in_time', 'interval_start', 'interval_end')",
            name=op.f("ck_meter_parameter_mappings_timestamp_convention_supported"),
        ),
        sa.CheckConstraint(
            "length(trim(source_timestamp_tz)) > 0",
            name=op.f("ck_meter_parameter_mappings_source_timestamp_tz_nonempty"),
        ),
        sa.CheckConstraint(
            "mapping_status IN ('draft', 'mapped', 'verified')",
            name=op.f("ck_meter_parameter_mappings_mapping_status_supported"),
        ),
        sa.ForeignKeyConstraint(
            ["meter_parameter_id"],
            ["meter_parameters.id"],
            name=op.f("fk_meter_parameter_mappings_meter_parameter_id_meter_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["telemetry_sources.source_id"],
            name=op.f("fk_meter_parameter_mappings_source_id_telemetry_sources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_meter_parameter_mappings_source_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meter_parameter_mappings")),
    )
    op.create_index(
        "uq_mpm_active_open_end",
        "meter_parameter_mappings",
        ["meter_parameter_id", "priority"],
        unique=True,
        sqlite_where=sa.text("is_active = 1 AND effective_to IS NULL"),
        postgresql_where=sa.text("is_active IS true AND effective_to IS NULL"),
    )
    op.create_index(
        "ix_mpm_param_priority_active",
        "meter_parameter_mappings",
        ["meter_parameter_id", "priority", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_mpm_source_measurement",
        "meter_parameter_mappings",
        ["source_id", "source_measurement"],
        unique=False,
    )
    op.create_index(
        "ix_mpm_source_unit_code",
        "meter_parameter_mappings",
        ["source_unit_code"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_mpm_source_unit_code", table_name="meter_parameter_mappings")
    op.drop_index("ix_mpm_source_measurement", table_name="meter_parameter_mappings")
    op.drop_index(
        "ix_mpm_param_priority_active",
        table_name="meter_parameter_mappings",
    )
    op.drop_index("uq_mpm_active_open_end", table_name="meter_parameter_mappings")
    op.drop_table("meter_parameter_mappings")

    op.drop_index(
        "ix_meter_parameters_target_unit_code",
        table_name="meter_parameters",
    )
    op.drop_index(
        "ix_meter_parameters_parameter_code",
        table_name="meter_parameters",
    )
    op.drop_index(
        "ix_meter_parameters_meter_active",
        table_name="meter_parameters",
    )
    op.drop_table("meter_parameters")

    op.drop_index(
        "ix_meter_equipment_links_equipment_id",
        table_name="meter_equipment_links",
    )
    op.drop_table("meter_equipment_links")

    op.drop_index("ix_meters_utility_active", table_name="meters")
    op.drop_index("ix_meters_parent_meter_id", table_name="meters")
    op.drop_index("ix_meters_area_id", table_name="meters")
    op.drop_index("ix_meters_plant_active", table_name="meters")
    op.drop_table("meters")

    op.drop_index(
        "ix_telemetry_sources_type_active",
        table_name="telemetry_sources",
    )
    op.drop_table("telemetry_sources")
