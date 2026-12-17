from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Equipment(Base):
    """Master record for an industrial asset associated with a plant and optional area."""

    __tablename__ = "equipment"
    __table_args__ = (
        CheckConstraint(
            "length(trim(equipment_id)) > 0",
            name="equipment_id_nonempty",
        ),
        CheckConstraint(
            "equipment_code IS NULL OR length(trim(equipment_code)) > 0",
            name="equipment_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(equipment_name)) > 0",
            name="equipment_name_nonempty",
        ),
        CheckConstraint(
            "length(trim(equipment_type)) > 0",
            name="equipment_type_nonempty",
        ),
        CheckConstraint(
            "utility_domain IS NULL OR length(trim(utility_domain)) > 0",
            name="utility_domain_nonempty",
        ),
        CheckConstraint(
            "notes IS NULL OR length(trim(notes)) > 0",
            name="notes_nonempty",
        ),
        CheckConstraint(
            "rated_capacity_value IS NULL OR rated_capacity_value > 0",
            name="rated_capacity_positive",
        ),
        CheckConstraint(
            "("
            "(rated_capacity_value IS NULL AND rated_capacity_unit IS NULL) "
            "OR (rated_capacity_value IS NOT NULL AND rated_capacity_unit IS NOT NULL)"
            ")",
            name="rated_capacity_paired",
        ),
        UniqueConstraint(
            "plant_id",
            "equipment_code",
            name="uq_equipment_plant_equipment_code",
        ),
        Index("ix_equipment_plant_active", "plant_id", "is_active"),
        Index("ix_equipment_area_id", "area_id"),
        Index("ix_equipment_type", "equipment_type"),
        Index("ix_equipment_utility_domain", "utility_domain"),
        Index("ix_equipment_is_active", "is_active"),
        Index("ix_equipment_rated_capacity_unit", "rated_capacity_unit"),
    )

    equipment_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    equipment_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    equipment_name: Mapped[str] = mapped_column(String(150), nullable=False)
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
    equipment_type: Mapped[str] = mapped_column(String(64), nullable=False)
    utility_domain: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rated_capacity_value: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    rated_capacity_unit: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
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
    capacity_unit = relationship("EngineeringUnit")
