from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Plant(Base):
    """Manufacturing facility master record."""

    __tablename__ = "plants"
    __table_args__ = (
        CheckConstraint(
            "length(trim(plant_id)) > 0",
            name="plant_id_nonempty",
        ),
        CheckConstraint(
            "plant_code IS NULL OR length(trim(plant_code)) > 0",
            name="plant_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(plant_name)) > 0",
            name="plant_name_nonempty",
        ),
        CheckConstraint(
            "length(trim(timezone)) > 0",
            name="timezone_nonempty",
        ),
        CheckConstraint(
            "location IS NULL OR length(trim(location)) > 0",
            name="location_nonempty",
        ),
        Index("ix_plants_is_active", "is_active"),
    )

    plant_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    plant_code: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        unique=True,
    )
    plant_name: Mapped[str] = mapped_column(String(150), nullable=False)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="Asia/Kolkata",
    )
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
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

    areas = relationship("Area", back_populates="plant", passive_deletes=True)
