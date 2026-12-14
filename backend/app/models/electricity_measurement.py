from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ElectricityMeasurement(Base):
    """One parameter measured from a meter or plant source at a point in time."""

    __tablename__ = "electricity_measurements"
    __table_args__ = (
        CheckConstraint(
            "plant_id IS NULL OR length(trim(plant_id)) > 0",
            name="plant_id_nonempty",
        ),
        CheckConstraint(
            "equipment_id IS NULL OR length(trim(equipment_id)) > 0",
            name="equipment_id_nonempty",
        ),
        CheckConstraint(
            "meter_id IS NULL OR length(trim(meter_id)) > 0",
            name="meter_id_nonempty",
        ),
        CheckConstraint(
            "scope IN ('plant', 'equipment', 'meter')",
            name="scope_supported",
        ),
        CheckConstraint(
            "("
            "(scope = 'plant' AND equipment_id IS NULL AND meter_id IS NULL) "
            "OR (scope = 'equipment' AND meter_id IS NULL) "
            "OR scope = 'meter'"
            ")",
            name="scope_identifier_consistency",
        ),
        CheckConstraint(
            "length(trim(parameter)) > 0",
            name="parameter_nonempty",
        ),
        CheckConstraint(
            "length(trim(unit)) > 0",
            name="unit_nonempty",
        ),
        CheckConstraint(
            "quality_status IN ('valid', 'stale', 'missing', 'invalid', 'offline')",
            name="quality_status_supported",
        ),
        CheckConstraint(
            "source IS NULL OR length(trim(source)) > 0",
            name="source_nonempty",
        ),
        CheckConstraint(
            "value IS NULL OR value::text NOT IN ('NaN', 'Infinity', '-Infinity')",
            name="value_finite",
        ).ddl_if(dialect="postgresql"),
        Index(
            "ix_electricity_measurements_meter_timestamp",
            "meter_id",
            "timestamp",
        ),
        Index(
            "ix_electricity_measurements_plant_timestamp",
            "plant_id",
            "timestamp",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    equipment_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    meter_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    parameter: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False)
    last_communication_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
