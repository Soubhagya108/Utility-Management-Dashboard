"""SQLAlchemy models and fingerprint helpers for telemetry persistence (Migration 0006)."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


_BIGINT_VARIANT = BigInteger().with_variant(Integer(), "sqlite")


def _canonical_timestamp_key(
    timestamp_utc: datetime | None,
    source_timestamp_raw: str | None,
) -> str | None:
    if timestamp_utc is not None:
        aware = (
            timestamp_utc.replace(tzinfo=timezone.utc)
            if timestamp_utc.tzinfo is None
            else timestamp_utc.astimezone(timezone.utc)
        )
        return aware.isoformat()
    if source_timestamp_raw is not None:
        return source_timestamp_raw.strip()
    return None


def compute_observation_fingerprint(
    *,
    source_id: str,
    meter_id: str | None,
    meter_parameter_id: int | None,
    mapping_id: int | None,
    source_measurement: str | None,
    source_field: str,
    timestamp_utc: datetime | None,
    source_timestamp_raw: str | None,
    raw_value_text: str | None,
    source_tags: dict[str, object] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for a source observation."""
    payload = {
        "source_id": source_id.strip(),
        "meter_id": meter_id.strip() if meter_id is not None else None,
        "meter_parameter_id": meter_parameter_id,
        "mapping_id": mapping_id,
        "source_measurement": (
            source_measurement.strip() if source_measurement is not None else None
        ),
        "source_field": source_field.strip(),
        "timestamp": _canonical_timestamp_key(timestamp_utc, source_timestamp_raw),
        "raw_value_text": raw_value_text,
        "source_tags": (
            {str(k): str(v) for k, v in sorted(source_tags.items())}
            if source_tags is not None
            else None
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_quarantine_fingerprint(
    *,
    source_id: str,
    reason_code: str,
    source_measurement: str | None,
    source_meter_id: str | None,
    source_meter_name: str | None,
    source_field: str | None,
    timestamp_utc: datetime | None,
    source_timestamp_raw: str | None,
    raw_value_text: str | None,
    source_tags: dict[str, object] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for deduplicating quarantine rows."""
    payload = {
        "source_id": source_id.strip(),
        "reason_code": reason_code.strip(),
        "source_measurement": (
            source_measurement.strip() if source_measurement is not None else None
        ),
        "source_meter_id": (
            source_meter_id.strip() if source_meter_id is not None else None
        ),
        "source_meter_name": (
            source_meter_name.strip() if source_meter_name is not None else None
        ),
        "source_field": source_field.strip() if source_field is not None else None,
        "timestamp": _canonical_timestamp_key(timestamp_utc, source_timestamp_raw),
        "raw_value_text": raw_value_text,
        "source_tags": (
            {str(k): str(v) for k, v in sorted(source_tags.items())}
            if source_tags is not None
            else None
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class TelemetryIngestionJob(Base):
    """Execution audit record for historical replay or future live ingestion runs."""

    __tablename__ = "telemetry_ingestion_jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ('csv_replay', 'manual_batch', 'influx_sync', 'reprocess')",
            name="job_type_supported",
        ),
        CheckConstraint(
            "ingestion_mode IN ('persist', 'dry_run', 'reprocess')",
            name="ingestion_mode_supported",
        ),
        CheckConstraint(
            "status IN ('running', 'completed', 'completed_with_errors', 'failed')",
            name="status_supported",
        ),
        CheckConstraint(
            "window_start_utc IS NULL OR window_end_utc IS NULL "
            "OR window_start_utc < window_end_utc",
            name="window_ordered",
        ),
        CheckConstraint("total_records_scanned >= 0", name="total_scanned_nonneg"),
        CheckConstraint("accepted_count >= 0", name="accepted_nonneg"),
        CheckConstraint("rejected_count >= 0", name="rejected_nonneg"),
        CheckConstraint("quarantined_count >= 0", name="quarantined_nonneg"),
        CheckConstraint("duplicate_count >= 0", name="duplicate_nonneg"),
        CheckConstraint("superseded_count >= 0", name="superseded_nonneg"),
        CheckConstraint("conflict_count >= 0", name="conflict_nonneg"),
        Index("ix_tij_source_started", "source_id", "started_at_utc"),
        Index("ix_tij_status", "status"),
        Index("ix_tij_plant_id", "plant_id"),
    )

    id: Mapped[int] = mapped_column(_BIGINT_VARIANT, primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT"),
        nullable=False,
    )
    plant_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("plants.plant_id", ondelete="RESTRICT"),
        nullable=True,
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ingestion_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="persist",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="running",
    )
    started_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    completed_at_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    source_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    window_start_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    window_end_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    total_records_scanned: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    accepted_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    rejected_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    quarantined_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    duplicate_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    superseded_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    conflict_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )
    error_summary: Mapped[dict[str, object] | list[object] | None] = mapped_column(
        JSON,
        nullable=True,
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

    source = relationship("TelemetrySource")
    plant = relationship("Plant")


class TelemetrySourceObservation(Base):
    """Immutable raw observation ledger preserving provenance and superseded candidates."""

    __tablename__ = "telemetry_source_observations"
    __table_args__ = (
        CheckConstraint(
            "length(trim(source_field)) > 0",
            name="source_field_nonempty",
        ),
        CheckConstraint(
            "length(trim(observation_fingerprint)) = 64",
            name="fingerprint_len_64",
        ),
        CheckConstraint(
            "mapping_priority IS NULL OR mapping_priority >= 1",
            name="mapping_priority_positive",
        ),
        CheckConstraint(
            "timestamp_convention IN ('point_in_time', 'interval_start', 'interval_end')",
            name="timestamp_convention_supported",
        ),
        CheckConstraint(
            "length(trim(source_timestamp_tz)) > 0",
            name="source_timestamp_tz_nonempty",
        ),
        CheckConstraint(
            "resolution_status IN ("
            "'selected', 'superseded_by_priority', 'superseded_by_fallback', "
            "'superseded_by_latest', 'value_conflict', 'rejected_invalid', "
            "'unmapped', 'pending'"
            ")",
            name="resolution_status_supported",
        ),
        CheckConstraint("occurrence_count >= 1", name="occurrence_count_positive"),
        UniqueConstraint(
            "observation_fingerprint",
            name="uq_tso_observation_fingerprint",
        ),
        Index("ix_tso_meter_param_timestamp", "meter_parameter_id", "timestamp_utc"),
        Index("ix_tso_ingestion_job_id", "ingestion_job_id"),
        Index("ix_tso_source_timestamp", "source_id", "timestamp_utc"),
        Index("ix_tso_meter_timestamp", "meter_id", "timestamp_utc"),
        Index("ix_tso_resolution_status", "resolution_status"),
    )

    id: Mapped[int] = mapped_column(_BIGINT_VARIANT, primary_key=True)
    ingestion_job_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    last_seen_job_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT"),
        nullable=False,
    )
    meter_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("meters.meter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    meter_parameter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("meter_parameters.id", ondelete="RESTRICT"),
        nullable=True,
    )
    mapping_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("meter_parameter_mappings.id", ondelete="RESTRICT"),
        nullable=True,
    )
    mapping_priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_measurement: Mapped[str | None] = mapped_column(String(150), nullable=True)
    source_field: Mapped[str] = mapped_column(String(150), nullable=False)
    source_timestamp_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    source_timestamp_tz: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="UTC",
    )
    timestamp_convention: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="point_in_time",
    )
    raw_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    raw_value_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_unit_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_tags: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    external_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    observation_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    resolution_status: Mapped[str] = mapped_column(String(32), nullable=False)
    resolution_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolved_at_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    superseded_by_observation_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_source_observations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    occurrence_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    first_seen_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_seen_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    ingestion_job = relationship(
        "TelemetryIngestionJob",
        foreign_keys=[ingestion_job_id],
    )
    last_seen_job = relationship(
        "TelemetryIngestionJob",
        foreign_keys=[last_seen_job_id],
    )
    source = relationship("TelemetrySource")
    meter = relationship("Meter")
    meter_parameter = relationship("MeterParameter")
    mapping = relationship("MeterParameterMapping")
    superseded_by_observation = relationship(
        "TelemetrySourceObservation",
        remote_side=[id],
    )


class NormalizedTelemetrySample(Base):
    """Canonical accepted or conflicted reading per (meter_parameter_id, timestamp_utc)."""

    __tablename__ = "normalized_telemetry_samples"
    __table_args__ = (
        CheckConstraint(
            "quality_status IN ('valid', 'stale', 'missing', 'invalid', 'offline')",
            name="quality_status_supported",
        ),
        CheckConstraint(
            "resolution_status IN ('canonical_selected', 'conflicted', 'superseded_override')",
            name="resolution_status_supported",
        ),
        CheckConstraint(
            "NOT is_usable_for_official_kpi OR "
            "(quality_status = 'valid' AND NOT is_conflicted AND normalized_value IS NOT NULL)",
            name="kpi_usable_requires_valid_unconflicted",
        ),
        UniqueConstraint(
            "meter_parameter_id",
            "timestamp_utc",
            name="uq_nts_meter_parameter_timestamp",
        ),
        Index(
            "ix_nts_param_kpi_timestamp",
            "meter_parameter_id",
            "is_usable_for_official_kpi",
            "timestamp_utc",
        ),
        Index("ix_nts_source_timestamp", "source_id", "timestamp_utc"),
        Index("ix_nts_last_job_id", "last_job_id"),
    )

    id: Mapped[int] = mapped_column(_BIGINT_VARIANT, primary_key=True)
    meter_parameter_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("meter_parameters.id", ondelete="RESTRICT"),
        nullable=False,
    )
    timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    raw_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    raw_unit_code: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=True,
    )
    normalized_value: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )
    target_unit_code: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=False,
    )
    winning_observation_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_source_observations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT"),
        nullable=False,
    )
    mapping_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("meter_parameter_mappings.id", ondelete="RESTRICT"),
        nullable=True,
    )
    last_job_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False)
    resolution_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="canonical_selected",
    )
    is_conflicted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    is_usable_for_official_kpi: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    validation_flags: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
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

    meter_parameter = relationship("MeterParameter")
    raw_unit = relationship("EngineeringUnit", foreign_keys=[raw_unit_code])
    target_unit = relationship("EngineeringUnit", foreign_keys=[target_unit_code])
    winning_observation = relationship(
        "TelemetrySourceObservation",
        foreign_keys=[winning_observation_id],
    )
    source = relationship("TelemetrySource")
    mapping = relationship("MeterParameterMapping")
    last_job = relationship("TelemetryIngestionJob")


class CumulativeRegisterInterval(Base):
    """Reserved derived interval table for future cumulative-register consumption."""

    __tablename__ = "cumulative_register_intervals"
    __table_args__ = (
        CheckConstraint(
            "interval_start_utc IS NULL OR interval_start_utc < interval_end_utc",
            name="interval_ordered",
        ),
        CheckConstraint(
            "consumption_delta IS NULL OR consumption_delta >= 0",
            name="consumption_delta_nonnegative",
        ),
        CheckConstraint(
            "calculation_status IN ("
            "'computed', 'rollover_computed', 'reset_computed', "
            "'gap_computed', 'no_baseline', 'unresolved'"
            ")",
            name="calculation_status_supported",
        ),
        CheckConstraint(
            "length(trim(diagnostic_code)) > 0",
            name="diagnostic_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(reason)) > 0",
            name="reason_nonempty",
        ),
        UniqueConstraint(
            "meter_parameter_id",
            "interval_end_utc",
            name="uq_cri_meter_param_interval_end",
        ),
        Index(
            "ix_cri_meter_param_interval",
            "meter_parameter_id",
            "interval_start_utc",
            "interval_end_utc",
        ),
        Index("ix_cri_ingestion_job_id", "ingestion_job_id"),
    )

    id: Mapped[int] = mapped_column(_BIGINT_VARIANT, primary_key=True)
    meter_parameter_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("meter_parameters.id", ondelete="RESTRICT"),
        nullable=False,
    )
    previous_observation_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_source_observations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    current_observation_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_source_observations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    previous_sample_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("normalized_telemetry_samples.id", ondelete="RESTRICT"),
        nullable=True,
    )
    current_sample_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("normalized_telemetry_samples.id", ondelete="RESTRICT"),
        nullable=True,
    )
    ingestion_job_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    interval_start_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    interval_end_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    previous_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    consumption_delta: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 8),
        nullable=True,
    )
    unit_code: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("engineering_units.unit_code", ondelete="RESTRICT"),
        nullable=False,
    )
    calculation_status: Mapped[str] = mapped_column(String(24), nullable=False)
    diagnostic_code: Mapped[str] = mapped_column(String(64), nullable=False)
    diagnostic_flags: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    reset_applied: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    rollover_applied: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    meter_parameter = relationship("MeterParameter")
    previous_observation = relationship(
        "TelemetrySourceObservation",
        foreign_keys=[previous_observation_id],
    )
    current_observation = relationship(
        "TelemetrySourceObservation",
        foreign_keys=[current_observation_id],
    )
    previous_sample = relationship(
        "NormalizedTelemetrySample",
        foreign_keys=[previous_sample_id],
    )
    current_sample = relationship(
        "NormalizedTelemetrySample",
        foreign_keys=[current_sample_id],
    )
    ingestion_job = relationship("TelemetryIngestionJob")
    unit = relationship("EngineeringUnit")


class QuarantinedTelemetryRecord(Base):
    """Preserved non-canonical, conflicting, unmapped, or malformed source records."""

    __tablename__ = "quarantined_telemetry_records"
    __table_args__ = (
        CheckConstraint(
            "length(trim(reason_code)) > 0",
            name="reason_code_nonempty",
        ),
        CheckConstraint(
            "length(trim(diagnostic_detail)) > 0",
            name="diagnostic_detail_nonempty",
        ),
        CheckConstraint(
            "length(trim(quarantine_fingerprint)) = 64",
            name="fingerprint_len_64",
        ),
        CheckConstraint("occurrence_count >= 1", name="occurrence_count_positive"),
        CheckConstraint(
            "resolution_status IN ("
            "'open', 'pending_engineering_review', 'deferred_unmapped', "
            "'open_conflict', 'resolved_reprocessed', 'ignored_by_admin'"
            ")",
            name="resolution_status_supported",
        ),
        UniqueConstraint(
            "quarantine_fingerprint",
            name="uq_qtr_quarantine_fingerprint",
        ),
        Index("ix_qtr_status_reason", "resolution_status", "reason_code"),
        Index("ix_qtr_ingestion_job_id", "ingestion_job_id"),
        Index("ix_qtr_source_timestamp", "source_id", "timestamp_utc"),
        Index("ix_qtr_meter_timestamp", "meter_id", "timestamp_utc"),
    )

    id: Mapped[int] = mapped_column(_BIGINT_VARIANT, primary_key=True)
    ingestion_job_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    last_seen_job_id: Mapped[int] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_ingestion_jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT"),
        nullable=False,
    )
    meter_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("meters.meter_id", ondelete="RESTRICT"),
        nullable=True,
    )
    meter_parameter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("meter_parameters.id", ondelete="RESTRICT"),
        nullable=True,
    )
    observation_id: Mapped[int | None] = mapped_column(
        _BIGINT_VARIANT,
        ForeignKey("telemetry_source_observations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    source_measurement: Mapped[str | None] = mapped_column(String(150), nullable=True)
    source_meter_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_meter_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    source_field: Mapped[str | None] = mapped_column(String(150), nullable=True)
    source_timestamp_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timestamp_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    raw_value_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_tags: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    external_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    diagnostic_detail: Mapped[str] = mapped_column(String(500), nullable=False)
    missing_config_hint: Mapped[dict[str, object] | None] = mapped_column(
        JSON,
        nullable=True,
    )
    quarantine_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    occurrence_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    first_seen_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_seen_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    resolution_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default="open",
    )
    resolved_at_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reprocess_eligible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )

    ingestion_job = relationship(
        "TelemetryIngestionJob",
        foreign_keys=[ingestion_job_id],
    )
    last_seen_job = relationship(
        "TelemetryIngestionJob",
        foreign_keys=[last_seen_job_id],
    )
    source = relationship("TelemetrySource")
    meter = relationship("Meter")
    meter_parameter = relationship("MeterParameter")
    observation = relationship("TelemetrySourceObservation")
