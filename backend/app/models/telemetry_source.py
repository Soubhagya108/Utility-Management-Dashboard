from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class TelemetrySource(Base):
    """Logical telemetry source configuration (InfluxDB org/bucket, PostgreSQL, or manual)."""

    __tablename__ = "telemetry_sources"
    __table_args__ = (
        CheckConstraint(
            "length(trim(source_id)) > 0",
            name="source_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(source_name)) > 0",
            name="source_name_nonempty",
        ),
        CheckConstraint(
            "source_type IN ("
            "'influxdb_v2', 'influxdb_v3', 'postgresql_measurements', 'manual'"
            ")",
            name="source_type_supported",
        ),
        CheckConstraint(
            "connection_profile_key IS NULL OR length(trim(connection_profile_key)) > 0",
            name="connection_profile_key_nonempty",
        ),
        CheckConstraint(
            "influx_org IS NULL OR length(trim(influx_org)) > 0",
            name="influx_org_nonempty",
        ),
        CheckConstraint(
            "influx_bucket IS NULL OR length(trim(influx_bucket)) > 0",
            name="influx_bucket_nonempty",
        ),
        CheckConstraint(
            "length(trim(default_timezone)) > 0",
            name="default_timezone_nonempty",
        ),
        CheckConstraint(
            "notes IS NULL OR length(trim(notes)) > 0",
            name="notes_nonempty",
        ),
        Index("ix_telemetry_sources_type_active", "source_type", "is_active"),
    )

    source_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    source_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        unique=True,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    connection_profile_key: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    influx_org: Mapped[str | None] = mapped_column(String(150), nullable=True)
    influx_bucket: Mapped[str | None] = mapped_column(String(150), nullable=True)
    default_timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="UTC",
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
