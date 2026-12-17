"""Create core master-data tables for units, parameters, plants, and areas.

Revision ID: 0003_master_data_core
Revises: 0002_electricity_measurements
Create Date: 2026-12-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_master_data_core"
down_revision: Union[str, None] = "0002_electricity_measurements"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "engineering_units",
        sa.Column("unit_code", sa.String(length=32), nullable=False),
        sa.Column("display_symbol", sa.String(length=32), nullable=False),
        sa.Column("quantity_type", sa.String(length=32), nullable=False),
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
        sa.CheckConstraint(
            "length(trim(unit_code)) > 0",
            name=op.f("ck_engineering_units_unit_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(display_symbol)) > 0",
            name=op.f("ck_engineering_units_display_symbol_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(quantity_type)) > 0",
            name=op.f("ck_engineering_units_quantity_type_nonempty"),
        ),
        sa.PrimaryKeyConstraint(
            "unit_code",
            name=op.f("pk_engineering_units"),
        ),
    )
    op.create_index(
        "ix_engineering_units_quantity_active",
        "engineering_units",
        ["quantity_type", "is_active"],
        unique=False,
    )

    op.create_table(
        "measurement_parameters",
        sa.Column("parameter_code", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=150), nullable=False),
        sa.Column("utility_type", sa.String(length=32), nullable=False),
        sa.Column("default_unit_code", sa.String(length=32), nullable=False),
        sa.Column("value_semantics", sa.String(length=32), nullable=False),
        sa.Column(
            "min_valid_value",
            sa.Numeric(precision=24, scale=8),
            nullable=True,
        ),
        sa.Column(
            "max_valid_value",
            sa.Numeric(precision=24, scale=8),
            nullable=True,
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
            "length(trim(parameter_code)) > 0",
            name=op.f("ck_measurement_parameters_parameter_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(display_name)) > 0",
            name=op.f("ck_measurement_parameters_display_name_nonempty"),
        ),
        sa.CheckConstraint(
            "utility_type IN ("
            "'electricity', 'water', 'compressed_air', "
            "'gas', 'diesel', 'production', 'common'"
            ")",
            name=op.f("ck_measurement_parameters_utility_type_supported"),
        ),
        sa.CheckConstraint(
            "value_semantics IN ("
            "'instantaneous', 'cumulative_register', 'interval_delta', 'state_flag'"
            ")",
            name=op.f("ck_measurement_parameters_value_semantics_supported"),
        ),
        sa.CheckConstraint(
            "min_valid_value IS NULL OR max_valid_value IS NULL "
            "OR min_valid_value <= max_valid_value",
            name=op.f("ck_measurement_parameters_valid_value_bounds_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["default_unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_measurement_parameters_default_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "parameter_code",
            name=op.f("pk_measurement_parameters"),
        ),
    )
    op.create_index(
        "ix_measurement_parameters_utility_active",
        "measurement_parameters",
        ["utility_type", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_measurement_parameters_default_unit_code",
        "measurement_parameters",
        ["default_unit_code"],
        unique=False,
    )

    op.create_table(
        "plants",
        sa.Column("plant_id", sa.String(length=100), nullable=False),
        sa.Column("plant_code", sa.String(length=32), nullable=True),
        sa.Column("plant_name", sa.String(length=150), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="Asia/Kolkata",
            nullable=False,
        ),
        sa.Column("location", sa.String(length=255), nullable=True),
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
            "length(trim(plant_id)) > 0",
            name=op.f("ck_plants_plant_id_nonempty"),
        ),
        sa.CheckConstraint(
            "plant_code IS NULL OR length(trim(plant_code)) > 0",
            name=op.f("ck_plants_plant_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(plant_name)) > 0",
            name=op.f("ck_plants_plant_name_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(timezone)) > 0",
            name=op.f("ck_plants_timezone_nonempty"),
        ),
        sa.CheckConstraint(
            "location IS NULL OR length(trim(location)) > 0",
            name=op.f("ck_plants_location_nonempty"),
        ),
        sa.PrimaryKeyConstraint("plant_id", name=op.f("pk_plants")),
        sa.UniqueConstraint("plant_code", name=op.f("uq_plants_plant_code")),
    )
    op.create_index(
        "ix_plants_is_active",
        "plants",
        ["is_active"],
        unique=False,
    )

    op.create_table(
        "areas",
        sa.Column("area_id", sa.String(length=100), nullable=False),
        sa.Column("plant_id", sa.String(length=100), nullable=False),
        sa.Column("parent_area_id", sa.String(length=100), nullable=True),
        sa.Column("area_name", sa.String(length=150), nullable=False),
        sa.Column("area_type", sa.String(length=32), nullable=True),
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
            "length(trim(area_id)) > 0",
            name=op.f("ck_areas_area_id_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(area_name)) > 0",
            name=op.f("ck_areas_area_name_nonempty"),
        ),
        sa.CheckConstraint(
            "parent_area_id IS NULL OR parent_area_id <> area_id",
            name=op.f("ck_areas_no_self_parent"),
        ),
        sa.CheckConstraint(
            "area_type IS NULL OR area_type IN ("
            "'department', 'substation', 'utility_block', 'line', 'storage', 'other'"
            ")",
            name=op.f("ck_areas_area_type_supported"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_area_id"],
            ["areas.area_id"],
            name=op.f("fk_areas_parent_area_id_areas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plant_id"],
            ["plants.plant_id"],
            name=op.f("fk_areas_plant_id_plants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("area_id", name=op.f("pk_areas")),
    )
    op.create_index(
        "uq_areas_plant_root_name",
        "areas",
        ["plant_id", "area_name"],
        unique=True,
        sqlite_where=sa.text("parent_area_id IS NULL"),
        postgresql_where=sa.text("parent_area_id IS NULL"),
    )
    op.create_index(
        "uq_areas_plant_parent_name",
        "areas",
        ["plant_id", "parent_area_id", "area_name"],
        unique=True,
        sqlite_where=sa.text("parent_area_id IS NOT NULL"),
        postgresql_where=sa.text("parent_area_id IS NOT NULL"),
    )
    op.create_index(
        "ix_areas_plant_active",
        "areas",
        ["plant_id", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_areas_parent_area_id",
        "areas",
        ["parent_area_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_areas_parent_area_id", table_name="areas")
    op.drop_index("ix_areas_plant_active", table_name="areas")
    op.drop_index("uq_areas_plant_parent_name", table_name="areas")
    op.drop_index("uq_areas_plant_root_name", table_name="areas")
    op.drop_table("areas")

    op.drop_index("ix_plants_is_active", table_name="plants")
    op.drop_table("plants")

    op.drop_index(
        "ix_measurement_parameters_default_unit_code",
        table_name="measurement_parameters",
    )
    op.drop_index(
        "ix_measurement_parameters_utility_active",
        table_name="measurement_parameters",
    )
    op.drop_table("measurement_parameters")

    op.drop_index(
        "ix_engineering_units_quantity_active",
        table_name="engineering_units",
    )
    op.drop_table("engineering_units")
