from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ElectricityReading(Base):
    __tablename__ = "electricity_readings"
    __table_args__ = (
        CheckConstraint(
            "length(trim(meter_id)) > 0",
            name="meter_id_nonempty",
        ),
        CheckConstraint("voltage >= 0", name="voltage_nonnegative"),
        CheckConstraint("current >= 0", name="current_nonnegative"),
        CheckConstraint("power_kw >= 0", name="power_kw_nonnegative"),
        CheckConstraint(
            "frequency IS NULL OR frequency >= 0",
            name="frequency_nonnegative",
        ),
        CheckConstraint(
            "power_factor IS NULL OR (power_factor >= 0 AND power_factor <= 1)",
            name="power_factor_range",
        ),
        Index("ix_electricity_readings_meter_created_at", "meter_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    meter_id: Mapped[str] = mapped_column(String(100), nullable=False)
    voltage: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    current: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    power_kw: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    frequency: Mapped[Decimal | None] = mapped_column(Numeric(7, 3), nullable=True)
    power_factor: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
