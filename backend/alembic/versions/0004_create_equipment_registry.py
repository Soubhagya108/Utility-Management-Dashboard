"""Create the equipment registry table.

Revision ID: 0004_equipment_registry
Revises: 0003_master_data_core
Create Date: 2026-12-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_equipment_registry"
down_revision: Union[str, None] = "0003_master_data_core"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "equipment",
        sa.Column("equipment_id", sa.String(length=100), nullable=False),
        sa.Column("equipment_code", sa.String(length=32), nullable=True),
        sa.Column("equipment_name", sa.String(length=150), nullable=False),
        sa.Column("plant_id", sa.String(length=100), nullable=False),
        sa.Column("area_id", sa.String(length=100), nullable=True),
        sa.Column("equipment_type", sa.String(length=64), nullable=False),
        sa.Column("utility_domain", sa.String(length=32), nullable=True),
        sa.Column(
            "rated_capacity_value",
            sa.Numeric(precision=18, scale=4),
            nullable=True,
        ),
        sa.Column("rated_capacity_unit", sa.String(length=32), nullable=True),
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
            "length(trim(equipment_id)) > 0",
            name=op.f("ck_equipment_equipment_id_nonempty"),
        ),
        sa.CheckConstraint(
            "equipment_code IS NULL OR length(trim(equipment_code)) > 0",
            name=op.f("ck_equipment_equipment_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(equipment_name)) > 0",
            name=op.f("ck_equipment_equipment_name_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(equipment_type)) > 0",
            name=op.f("ck_equipment_equipment_type_nonempty"),
        ),
        sa.CheckConstraint(
            "utility_domain IS NULL OR length(trim(utility_domain)) > 0",
            name=op.f("ck_equipment_utility_domain_nonempty"),
        ),
        sa.CheckConstraint(
            "notes IS NULL OR length(trim(notes)) > 0",
            name=op.f("ck_equipment_notes_nonempty"),
        ),
        sa.CheckConstraint(
            "rated_capacity_value IS NULL OR rated_capacity_value > 0",
            name=op.f("ck_equipment_rated_capacity_positive"),
        ),
        sa.CheckConstraint(
            "("
            "(rated_capacity_value IS NULL AND rated_capacity_unit IS NULL) "
            "OR (rated_capacity_value IS NOT NULL AND rated_capacity_unit IS NOT NULL)"
            ")",
            name=op.f("ck_equipment_rated_capacity_paired"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["areas.area_id"],
            name=op.f("fk_equipment_area_id_areas"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plant_id"],
            ["plants.plant_id"],
            name=op.f("fk_equipment_plant_id_plants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rated_capacity_unit"],
            ["engineering_units.unit_code"],
            name=op.f("fk_equipment_rated_capacity_unit_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("equipment_id", name=op.f("pk_equipment")),
        sa.UniqueConstraint(
            "plant_id",
            "equipment_code",
            name=op.f("uq_equipment_plant_equipment_code"),
        ),
    )
    op.create_index(
        "ix_equipment_plant_active",
        "equipment",
        ["plant_id", "is_active"],
        unique=False,
    )
    op.create_index(
        "ix_equipment_area_id",
        "equipment",
        ["area_id"],
        unique=False,
    )
    op.create_index(
        "ix_equipment_type",
        "equipment",
        ["equipment_type"],
        unique=False,
    )
    op.create_index(
        "ix_equipment_utility_domain",
        "equipment",
        ["utility_domain"],
        unique=False,
    )
    op.create_index(
        "ix_equipment_is_active",
        "equipment",
        ["is_active"],
        unique=False,
    )
    op.create_index(
        "ix_equipment_rated_capacity_unit",
        "equipment",
        ["rated_capacity_unit"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_equipment_rated_capacity_unit", table_name="equipment")
    op.drop_index("ix_equipment_is_active", table_name="equipment")
    op.drop_index("ix_equipment_utility_domain", table_name="equipment")
    op.drop_index("ix_equipment_type", table_name="equipment")
    op.drop_index("ix_equipment_area_id", table_name="equipment")
    op.drop_index("ix_equipment_plant_active", table_name="equipment")
    op.drop_table("equipment")
