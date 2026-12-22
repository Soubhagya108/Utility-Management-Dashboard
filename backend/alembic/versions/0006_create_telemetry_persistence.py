"""Create telemetry persistence tables for ingestion jobs, observations, normalized samples, cumulative intervals, and quarantine records.

Revision ID: 0006_telemetry_persistence
Revises: 0005_meter_registry
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_telemetry_persistence"
down_revision: Union[str, None] = "0005_meter_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BIGINT_VARIANT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "telemetry_ingestion_jobs",
        sa.Column("id", _BIGINT_VARIANT, nullable=False),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("plant_id", sa.String(length=100), nullable=True),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column(
            "ingestion_mode",
            sa.String(length=32),
            server_default="persist",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="running",
            nullable=False,
        ),
        sa.Column(
            "started_at_utc",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_reference", sa.String(length=500), nullable=True),
        sa.Column("source_checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("window_start_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "total_records_scanned",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "accepted_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "rejected_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "quarantined_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "duplicate_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "superseded_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "conflict_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("error_summary", sa.JSON(), nullable=True),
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
            "job_type IN ('csv_replay', 'manual_batch', 'influx_sync', 'reprocess')",
            name=op.f("ck_telemetry_ingestion_jobs_job_type_supported"),
        ),
        sa.CheckConstraint(
            "ingestion_mode IN ('persist', 'dry_run', 'reprocess')",
            name=op.f("ck_telemetry_ingestion_jobs_ingestion_mode_supported"),
        ),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'completed_with_errors', 'failed')",
            name=op.f("ck_telemetry_ingestion_jobs_status_supported"),
        ),
        sa.CheckConstraint(
            "window_start_utc IS NULL OR window_end_utc IS NULL "
            "OR window_start_utc < window_end_utc",
            name=op.f("ck_telemetry_ingestion_jobs_window_ordered"),
        ),
        sa.CheckConstraint(
            "total_records_scanned >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_total_scanned_nonneg"),
        ),
        sa.CheckConstraint(
            "accepted_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_accepted_nonneg"),
        ),
        sa.CheckConstraint(
            "rejected_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_rejected_nonneg"),
        ),
        sa.CheckConstraint(
            "quarantined_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_quarantined_nonneg"),
        ),
        sa.CheckConstraint(
            "duplicate_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_duplicate_nonneg"),
        ),
        sa.CheckConstraint(
            "superseded_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_superseded_nonneg"),
        ),
        sa.CheckConstraint(
            "conflict_count >= 0",
            name=op.f("ck_telemetry_ingestion_jobs_conflict_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["plant_id"],
            ["plants.plant_id"],
            name=op.f("fk_telemetry_ingestion_jobs_plant_id_plants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["telemetry_sources.source_id"],
            name=op.f("fk_telemetry_ingestion_jobs_source_id_telemetry_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telemetry_ingestion_jobs")),
    )
    op.create_index(
        "ix_tij_source_started",
        "telemetry_ingestion_jobs",
        ["source_id", "started_at_utc"],
        unique=False,
    )
    op.create_index(
        "ix_tij_status",
        "telemetry_ingestion_jobs",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_tij_plant_id",
        "telemetry_ingestion_jobs",
        ["plant_id"],
        unique=False,
    )

    op.create_table(
        "telemetry_source_observations",
        sa.Column("id", _BIGINT_VARIANT, nullable=False),
        sa.Column("ingestion_job_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("last_seen_job_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("meter_id", sa.String(length=100), nullable=True),
        sa.Column("meter_parameter_id", sa.Integer(), nullable=True),
        sa.Column("mapping_id", sa.Integer(), nullable=True),
        sa.Column("mapping_priority", sa.Integer(), nullable=True),
        sa.Column("source_measurement", sa.String(length=150), nullable=True),
        sa.Column("source_field", sa.String(length=150), nullable=False),
        sa.Column("source_timestamp_raw", sa.String(length=64), nullable=True),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "source_timestamp_tz",
            sa.String(length=64),
            server_default="UTC",
            nullable=False,
        ),
        sa.Column(
            "timestamp_convention",
            sa.String(length=24),
            server_default="point_in_time",
            nullable=False,
        ),
        sa.Column("raw_value", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column("raw_value_text", sa.String(length=255), nullable=True),
        sa.Column("raw_unit_code", sa.String(length=32), nullable=True),
        sa.Column("source_tags", sa.JSON(), nullable=True),
        sa.Column("external_record_id", sa.String(length=255), nullable=True),
        sa.Column("observation_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("resolution_status", sa.String(length=32), nullable=False),
        sa.Column("resolution_reason", sa.String(length=500), nullable=True),
        sa.Column("resolved_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_by_observation_id", _BIGINT_VARIANT, nullable=True),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "first_seen_at_utc",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at_utc",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(source_field)) > 0",
            name=op.f("ck_telemetry_source_observations_source_field_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(observation_fingerprint)) = 64",
            name=op.f("ck_telemetry_source_observations_fingerprint_len_64"),
        ),
        sa.CheckConstraint(
            "mapping_priority IS NULL OR mapping_priority >= 1",
            name=op.f("ck_telemetry_source_observations_mapping_priority_positive"),
        ),
        sa.CheckConstraint(
            "timestamp_convention IN ('point_in_time', 'interval_start', 'interval_end')",
            name=op.f("ck_telemetry_source_observations_timestamp_convention_supported"),
        ),
        sa.CheckConstraint(
            "length(trim(source_timestamp_tz)) > 0",
            name=op.f("ck_telemetry_source_observations_source_timestamp_tz_nonempty"),
        ),
        sa.CheckConstraint(
            "resolution_status IN ("
            "'selected', 'superseded_by_priority', 'superseded_by_fallback', "
            "'superseded_by_latest', 'value_conflict', 'rejected_invalid', "
            "'unmapped', 'pending'"
            ")",
            name=op.f("ck_telemetry_source_observations_resolution_status_supported"),
        ),
        sa.CheckConstraint(
            "occurrence_count >= 1",
            name=op.f("ck_telemetry_source_observations_occurrence_count_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_telemetry_source_observations_ingestion_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["last_seen_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_telemetry_source_observations_last_seen_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["mapping_id"],
            ["meter_parameter_mappings.id"],
            name=op.f("fk_telemetry_source_observations_mapping_id_meter_parameter_mappings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_id"],
            ["meters.meter_id"],
            name=op.f("fk_telemetry_source_observations_meter_id_meters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_parameter_id"],
            ["meter_parameters.id"],
            name=op.f("fk_telemetry_source_observations_meter_parameter_id_meter_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["telemetry_sources.source_id"],
            name=op.f("fk_telemetry_source_observations_source_id_telemetry_sources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_observation_id"],
            ["telemetry_source_observations.id"],
            name=op.f("fk_telemetry_source_observations_superseded_by_observation_id_telemetry_source_observations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telemetry_source_observations")),
        sa.UniqueConstraint(
            "observation_fingerprint",
            name="uq_tso_observation_fingerprint",
        ),
    )
    op.create_index(
        "ix_tso_meter_param_timestamp",
        "telemetry_source_observations",
        ["meter_parameter_id", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_tso_ingestion_job_id",
        "telemetry_source_observations",
        ["ingestion_job_id"],
        unique=False,
    )
    op.create_index(
        "ix_tso_source_timestamp",
        "telemetry_source_observations",
        ["source_id", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_tso_meter_timestamp",
        "telemetry_source_observations",
        ["meter_id", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_tso_resolution_status",
        "telemetry_source_observations",
        ["resolution_status"],
        unique=False,
    )

    op.create_table(
        "normalized_telemetry_samples",
        sa.Column("id", _BIGINT_VARIANT, nullable=False),
        sa.Column("meter_parameter_id", sa.Integer(), nullable=False),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_value", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column("raw_unit_code", sa.String(length=32), nullable=True),
        sa.Column(
            "normalized_value",
            sa.Numeric(precision=24, scale=8),
            nullable=True,
        ),
        sa.Column("target_unit_code", sa.String(length=32), nullable=False),
        sa.Column("winning_observation_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("mapping_id", sa.Integer(), nullable=True),
        sa.Column("last_job_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("quality_status", sa.String(length=16), nullable=False),
        sa.Column(
            "resolution_status",
            sa.String(length=32),
            server_default="canonical_selected",
            nullable=False,
        ),
        sa.Column(
            "is_conflicted",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column(
            "is_usable_for_official_kpi",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("validation_flags", sa.JSON(), nullable=False),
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
            "quality_status IN ('valid', 'stale', 'missing', 'invalid', 'offline')",
            name=op.f("ck_normalized_telemetry_samples_quality_status_supported"),
        ),
        sa.CheckConstraint(
            "resolution_status IN ('canonical_selected', 'conflicted', 'superseded_override')",
            name=op.f("ck_normalized_telemetry_samples_resolution_status_supported"),
        ),
        sa.CheckConstraint(
            "NOT is_usable_for_official_kpi OR "
            "(quality_status = 'valid' AND NOT is_conflicted AND normalized_value IS NOT NULL)",
            name=op.f("ck_normalized_telemetry_samples_kpi_usable_requires_valid_unconflicted"),
        ),
        sa.ForeignKeyConstraint(
            ["last_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_normalized_telemetry_samples_last_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["mapping_id"],
            ["meter_parameter_mappings.id"],
            name=op.f("fk_normalized_telemetry_samples_mapping_id_meter_parameter_mappings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_parameter_id"],
            ["meter_parameters.id"],
            name=op.f("fk_normalized_telemetry_samples_meter_parameter_id_meter_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["raw_unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_normalized_telemetry_samples_raw_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["telemetry_sources.source_id"],
            name=op.f("fk_normalized_telemetry_samples_source_id_telemetry_sources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_normalized_telemetry_samples_target_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["winning_observation_id"],
            ["telemetry_source_observations.id"],
            name=op.f("fk_normalized_telemetry_samples_winning_observation_id_telemetry_source_observations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_normalized_telemetry_samples")),
        sa.UniqueConstraint(
            "meter_parameter_id",
            "timestamp_utc",
            name="uq_nts_meter_parameter_timestamp",
        ),
    )
    op.create_index(
        "ix_nts_param_kpi_timestamp",
        "normalized_telemetry_samples",
        ["meter_parameter_id", "is_usable_for_official_kpi", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_nts_source_timestamp",
        "normalized_telemetry_samples",
        ["source_id", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_nts_last_job_id",
        "normalized_telemetry_samples",
        ["last_job_id"],
        unique=False,
    )

    op.create_table(
        "cumulative_register_intervals",
        sa.Column("id", _BIGINT_VARIANT, nullable=False),
        sa.Column("meter_parameter_id", sa.Integer(), nullable=False),
        sa.Column("previous_observation_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("current_observation_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("previous_sample_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("current_sample_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("ingestion_job_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("interval_start_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("interval_end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_value", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column("current_value", sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column(
            "consumption_delta",
            sa.Numeric(precision=24, scale=8),
            nullable=True,
        ),
        sa.Column("unit_code", sa.String(length=32), nullable=False),
        sa.Column("calculation_status", sa.String(length=24), nullable=False),
        sa.Column("diagnostic_code", sa.String(length=64), nullable=False),
        sa.Column("diagnostic_flags", sa.JSON(), nullable=False),
        sa.Column(
            "reset_applied",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column(
            "rollover_applied",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "interval_start_utc IS NULL OR interval_start_utc < interval_end_utc",
            name=op.f("ck_cumulative_register_intervals_interval_ordered"),
        ),
        sa.CheckConstraint(
            "consumption_delta IS NULL OR consumption_delta >= 0",
            name=op.f("ck_cumulative_register_intervals_consumption_delta_nonnegative"),
        ),
        sa.CheckConstraint(
            "calculation_status IN ("
            "'computed', 'rollover_computed', 'reset_computed', "
            "'gap_computed', 'no_baseline', 'unresolved'"
            ")",
            name=op.f("ck_cumulative_register_intervals_calculation_status_supported"),
        ),
        sa.CheckConstraint(
            "length(trim(diagnostic_code)) > 0",
            name=op.f("ck_cumulative_register_intervals_diagnostic_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(reason)) > 0",
            name=op.f("ck_cumulative_register_intervals_reason_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["current_observation_id"],
            ["telemetry_source_observations.id"],
            name=op.f("fk_cumulative_register_intervals_current_observation_id_telemetry_source_observations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["current_sample_id"],
            ["normalized_telemetry_samples.id"],
            name=op.f("fk_cumulative_register_intervals_current_sample_id_normalized_telemetry_samples"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_cumulative_register_intervals_ingestion_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_parameter_id"],
            ["meter_parameters.id"],
            name=op.f("fk_cumulative_register_intervals_meter_parameter_id_meter_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_observation_id"],
            ["telemetry_source_observations.id"],
            name=op.f("fk_cumulative_register_intervals_previous_observation_id_telemetry_source_observations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_sample_id"],
            ["normalized_telemetry_samples.id"],
            name=op.f("fk_cumulative_register_intervals_previous_sample_id_normalized_telemetry_samples"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_code"],
            ["engineering_units.unit_code"],
            name=op.f("fk_cumulative_register_intervals_unit_code_engineering_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cumulative_register_intervals")),
        sa.UniqueConstraint(
            "meter_parameter_id",
            "interval_end_utc",
            name="uq_cri_meter_param_interval_end",
        ),
    )
    op.create_index(
        "ix_cri_meter_param_interval",
        "cumulative_register_intervals",
        ["meter_parameter_id", "interval_start_utc", "interval_end_utc"],
        unique=False,
    )
    op.create_index(
        "ix_cri_ingestion_job_id",
        "cumulative_register_intervals",
        ["ingestion_job_id"],
        unique=False,
    )

    op.create_table(
        "quarantined_telemetry_records",
        sa.Column("id", _BIGINT_VARIANT, nullable=False),
        sa.Column("ingestion_job_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("last_seen_job_id", _BIGINT_VARIANT, nullable=False),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("meter_id", sa.String(length=100), nullable=True),
        sa.Column("meter_parameter_id", sa.Integer(), nullable=True),
        sa.Column("observation_id", _BIGINT_VARIANT, nullable=True),
        sa.Column("source_measurement", sa.String(length=150), nullable=True),
        sa.Column("source_meter_id", sa.String(length=100), nullable=True),
        sa.Column("source_meter_name", sa.String(length=150), nullable=True),
        sa.Column("source_field", sa.String(length=150), nullable=True),
        sa.Column("source_timestamp_raw", sa.String(length=64), nullable=True),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_value_text", sa.String(length=500), nullable=True),
        sa.Column("source_tags", sa.JSON(), nullable=True),
        sa.Column("external_record_id", sa.String(length=255), nullable=True),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("diagnostic_detail", sa.String(length=500), nullable=False),
        sa.Column("missing_config_hint", sa.JSON(), nullable=True),
        sa.Column("quarantine_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "first_seen_at_utc",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at_utc",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "resolution_status",
            sa.String(length=32),
            server_default="open",
            nullable=False,
        ),
        sa.Column("resolved_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reprocess_eligible",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(reason_code)) > 0",
            name=op.f("ck_quarantined_telemetry_records_reason_code_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(diagnostic_detail)) > 0",
            name=op.f("ck_quarantined_telemetry_records_diagnostic_detail_nonempty"),
        ),
        sa.CheckConstraint(
            "length(trim(quarantine_fingerprint)) = 64",
            name=op.f("ck_quarantined_telemetry_records_fingerprint_len_64"),
        ),
        sa.CheckConstraint(
            "occurrence_count >= 1",
            name=op.f("ck_quarantined_telemetry_records_occurrence_count_positive"),
        ),
        sa.CheckConstraint(
            "resolution_status IN ("
            "'open', 'pending_engineering_review', 'deferred_unmapped', "
            "'open_conflict', 'resolved_reprocessed', 'ignored_by_admin'"
            ")",
            name=op.f("ck_quarantined_telemetry_records_resolution_status_supported"),
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_quarantined_telemetry_records_ingestion_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["last_seen_job_id"],
            ["telemetry_ingestion_jobs.id"],
            name=op.f("fk_quarantined_telemetry_records_last_seen_job_id_telemetry_ingestion_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_id"],
            ["meters.meter_id"],
            name=op.f("fk_quarantined_telemetry_records_meter_id_meters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["meter_parameter_id"],
            ["meter_parameters.id"],
            name=op.f("fk_quarantined_telemetry_records_meter_parameter_id_meter_parameters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["observation_id"],
            ["telemetry_source_observations.id"],
            name=op.f("fk_quarantined_telemetry_records_observation_id_telemetry_source_observations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["telemetry_sources.source_id"],
            name=op.f("fk_quarantined_telemetry_records_source_id_telemetry_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quarantined_telemetry_records")),
        sa.UniqueConstraint(
            "quarantine_fingerprint",
            name="uq_qtr_quarantine_fingerprint",
        ),
    )
    op.create_index(
        "ix_qtr_status_reason",
        "quarantined_telemetry_records",
        ["resolution_status", "reason_code"],
        unique=False,
    )
    op.create_index(
        "ix_qtr_ingestion_job_id",
        "quarantined_telemetry_records",
        ["ingestion_job_id"],
        unique=False,
    )
    op.create_index(
        "ix_qtr_source_timestamp",
        "quarantined_telemetry_records",
        ["source_id", "timestamp_utc"],
        unique=False,
    )
    op.create_index(
        "ix_qtr_meter_timestamp",
        "quarantined_telemetry_records",
        ["meter_id", "timestamp_utc"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_qtr_meter_timestamp", table_name="quarantined_telemetry_records")
    op.drop_index("ix_qtr_source_timestamp", table_name="quarantined_telemetry_records")
    op.drop_index("ix_qtr_ingestion_job_id", table_name="quarantined_telemetry_records")
    op.drop_index("ix_qtr_status_reason", table_name="quarantined_telemetry_records")
    op.drop_table("quarantined_telemetry_records")

    op.drop_index("ix_cri_ingestion_job_id", table_name="cumulative_register_intervals")
    op.drop_index(
        "ix_cri_meter_param_interval",
        table_name="cumulative_register_intervals",
    )
    op.drop_table("cumulative_register_intervals")

    op.drop_index("ix_nts_last_job_id", table_name="normalized_telemetry_samples")
    op.drop_index("ix_nts_source_timestamp", table_name="normalized_telemetry_samples")
    op.drop_index(
        "ix_nts_param_kpi_timestamp",
        table_name="normalized_telemetry_samples",
    )
    op.drop_table("normalized_telemetry_samples")

    op.drop_index("ix_tso_resolution_status", table_name="telemetry_source_observations")
    op.drop_index("ix_tso_meter_timestamp", table_name="telemetry_source_observations")
    op.drop_index("ix_tso_source_timestamp", table_name="telemetry_source_observations")
    op.drop_index("ix_tso_ingestion_job_id", table_name="telemetry_source_observations")
    op.drop_index(
        "ix_tso_meter_param_timestamp",
        table_name="telemetry_source_observations",
    )
    op.drop_table("telemetry_source_observations")

    op.drop_index("ix_tij_plant_id", table_name="telemetry_ingestion_jobs")
    op.drop_index("ix_tij_status", table_name="telemetry_ingestion_jobs")
    op.drop_index("ix_tij_source_started", table_name="telemetry_ingestion_jobs")
    op.drop_table("telemetry_ingestion_jobs")
