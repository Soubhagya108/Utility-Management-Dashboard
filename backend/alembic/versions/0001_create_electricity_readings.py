"""Create the initial electricity readings table.

Revision ID: 0001_electricity_readings
Revises:
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_electricity_readings"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "electricity_readings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meter_id", sa.String(length=100), nullable=False),
        sa.Column("voltage", sa.Numeric(precision=10, scale=3), nullable=False),
        sa.Column("current", sa.Numeric(precision=10, scale=3), nullable=False),
        sa.Column("power_kw", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("frequency", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column(
            "power_factor",
            sa.Numeric(precision=5, scale=4),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(meter_id)) > 0",
            name=op.f("ck_electricity_readings_meter_id_nonempty"),
        ),
        sa.CheckConstraint(
            "voltage >= 0",
            name=op.f("ck_electricity_readings_voltage_nonnegative"),
        ),
        sa.CheckConstraint(
            "current >= 0",
            name=op.f("ck_electricity_readings_current_nonnegative"),
        ),
        sa.CheckConstraint(
            "power_kw >= 0",
            name=op.f("ck_electricity_readings_power_kw_nonnegative"),
        ),
        sa.CheckConstraint(
            "frequency IS NULL OR frequency >= 0",
            name=op.f("ck_electricity_readings_frequency_nonnegative"),
        ),
        sa.CheckConstraint(
            "power_factor IS NULL OR (power_factor >= 0 AND power_factor <= 1)",
            name=op.f("ck_electricity_readings_power_factor_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_electricity_readings")),
    )
    op.create_index(
        "ix_electricity_readings_created_at",
        "electricity_readings",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_electricity_readings_meter_created_at",
        "electricity_readings",
        ["meter_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_electricity_readings_meter_created_at",
        table_name="electricity_readings",
    )
    op.drop_index(
        "ix_electricity_readings_created_at",
        table_name="electricity_readings",
    )
    op.drop_table("electricity_readings")
