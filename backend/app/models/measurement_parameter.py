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
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class MeasurementParameter(Base):
    """Canonical telemetry parameter definition bound to a default engineering unit."""

    __tablename__ = "measurement_parameters"
    __table_args__ = (
        CheckConstraint(
            "length(trim(parameter_code)) > 0",
            name="parameter_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(display_name)) > 0",
            name="display_name_nonempty",
        ),
        CheckConstraint(
            "utility_type IN ("
            "'electricity', 'water', 'compressed_air', "
            "'gas', 'diesel', 'production', 'common'"
            ")",
            name="utility_type_supported",
        ),
        CheckConstraint(
            "value_semantics IN ("
            "'instantaneous', 'cumulative_register', 'interval_delta', 'state_flag'"
            ")",
            name="value_semantics_supported",
        ),
        CheckConstraint(
            "min_valid_value IS NULL OR max_valid_value IS NULL "
            "OR min_valid_value <= max_valid_value",
            name="valid_value_bounds_ordered",
        ),
        Index(
            "ix_measurement_parameters_utility_active",
            "utility_type",
            "is_active",
        ),
        Index(
            "ix_measurement_parameters_default_unit_code",
            "default_unit_code",
        ),
    )

    parameter_code: Mapped[str] = mapped_column(String(100), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    utility_type: Mapped[str] = mapped_column(String(32), nullable=False)
    default_unit_code: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=False,
    )
    value_semantics: Mapped[str] = mapped_column(String(32), nullable=False)
    min_valid_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )
    max_valid_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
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

    default_unit = relationship("EngineeringUnit")
