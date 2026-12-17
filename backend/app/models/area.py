from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Area(Base):
    """Plant department, utility block, substation, or nested sub-area."""

    __tablename__ = "areas"
    __table_args__ = (
        CheckConstraint(
            "length(trim(area_id)) > 0",
            name="area_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(area_name)) > 0",
            name="area_name_nonempty",
        ),
        CheckConstraint(
            "parent_area_id IS NULL OR parent_area_id <> area_id",
            name="no_self_parent",
        ),
        CheckConstraint(
            "area_type IS NULL OR area_type IN ("
            "'department', 'substation', 'utility_block', 'line', 'storage', 'other'"
            ")",
            name="area_type_supported",
        ),
        Index(
            "uq_areas_plant_root_name",
            "plant_id",
            "area_name",
            unique=True,
            sqlite_where=text("parent_area_id IS NULL"),
            postgresql_where=text("parent_area_id IS NULL"),
        ),
        Index(
            "uq_areas_plant_parent_name",
            "plant_id",
            "parent_area_id",
            "area_name",
            unique=True,
            sqlite_where=text("parent_area_id IS NOT NULL"),
            postgresql_where=text("parent_area_id IS NOT NULL"),
        ),
        Index("ix_areas_plant_active", "plant_id", "is_active"),
        Index("ix_areas_parent_area_id", "parent_area_id"),
    )

    area_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    plant_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("plants.plant_id", ondelete="RESTRICT"),
        nullable=False,
    )
    parent_area_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("areas.area_id", ondelete="RESTRICT"),
        nullable=True,
    )
    area_name: Mapped[str] = mapped_column(String(150), nullable=False)
    area_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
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

    plant = relationship("Plant", back_populates="areas")
    parent_area = relationship("Area", remote_side=[area_id], back_populates="child_areas")
    child_areas = relationship("Area", back_populates="parent_area", passive_deletes=True)
