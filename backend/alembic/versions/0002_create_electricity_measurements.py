"""Create the industrial electricity measurements table.

Revision ID: 0002_electricity_measurements
Revises: 0001_electricity_readings
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_electricity_measurements"
down_revision: Union[str, None] = "0001_electricity_readings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "electricity_measurements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plant_id", sa.String(length=100), nullable=True),
        sa.Column("equipment_id", sa.String(length=100), nullable=True),
        sa.Column("meter_id", sa.String(length=100), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("parameter", sa.String(length=100), nullable=False),
        sa.Column("value", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_status", sa.String(length=16), nullable=False),
        sa.Column(
            "last_communication_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("source", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "plant_id IS NULL OR length(trim(plant_id)) > 0",
            name=op.f("ck_electricity_measurements_plant_id_nonempty"),
        ),
        sa.CheckConstraint(
            "equipment_id IS NULL OR length(trim(equipment_id)) > 0",
            name=op.f("ck_electricity_measurements_equipment_id_nonempty"),
        ),
        sa.CheckConstraint(
            "meter_id IS NULL OR length(trim(meter_id)) > 0",
            name=op.f("ck_electricity_measurements_meter_id_nonempty"),
        ),
        sa.CheckConstraint(
            "scope IN ('plant', 'equipment', 'meter')",
            name=op.f("ck_electricity_measurements_scope_supported"),
        ),
        sa.CheckConstraint(
            "("
            "(scope = 'plant' AND equipment_id IS NULL AND meter_id IS NULL) "
            "OR (scope = 'equipment' AND meter_id IS NULL) "
            "OR scope = 'meter'"
            ")",
            name=op.f("ck_electricity_measurements_scope_identifier_consistency"),
        ),
        sa.CheckConstraint(
            "length(trim(parameter)) > 0",
            name=op.f("ck_electricity_measurements_parameter_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(unit)) > 0",
            name=op.f("ck_electricity_measurements_unit_nonempty"),
        ),
        sa.CheckConstraint(
            "quality_status IN ('valid', 'stale', 'missing', 'invalid', 'offline')",
            name=op.f("ck_electricity_measurements_quality_status_supported"),
        ),
        sa.CheckConstraint(
            "source IS NULL OR length(trim(source)) > 0",
            name=op.f("ck_electricity_measurements_source_nonempty"),
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_electricity_measurements"),
        ),
    )
    op.create_index(
        "ix_electricity_measurements_meter_timestamp",
        "electricity_measurements",
        ["meter_id", "timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_electricity_measurements_plant_timestamp",
        "electricity_measurements",
        ["plant_id", "timestamp"],
        unique=False,
    )
    if op.get_context().dialect.name == "postgresql":
        op.create_check_constraint(
            op.f("ck_electricity_measurements_value_finite"),
            "electricity_measurements",
            "value IS NULL OR value::text NOT IN ('NaN', 'Infinity', '-Infinity')",
        )


def downgrade() -> None:
    op.drop_index(
        "ix_electricity_measurements_plant_timestamp",
        table_name="electricity_measurements",
    )
    op.drop_index(
        "ix_electricity_measurements_meter_timestamp",
        table_name="electricity_measurements",
    )
    op.drop_table("electricity_measurements")
