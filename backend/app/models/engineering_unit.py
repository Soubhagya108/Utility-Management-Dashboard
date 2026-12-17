from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class EngineeringUnit(Base):
    """Canonical engineering unit definition used across utility parameters."""

    __tablename__ = "engineering_units"
    __table_args__ = (
        CheckConstraint(
            "length(trim(unit_code)) > 0",
            name="unit_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(display_symbol)) > 0",
            name="display_symbol_nonempty",
        ),
        CheckConstraint(
            "length(trim(quantity_type)) > 0",
            name="quantity_type_nonempty",
        ),
        Index(
            "ix_engineering_units_quantity_active",
            "quantity_type",
            "is_active",
        ),
    )

    unit_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity_type: Mapped[str] = mapped_column(String(32), nullable=False)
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
