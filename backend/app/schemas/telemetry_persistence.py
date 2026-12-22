"""Schemas and result contracts for provider-independent telemetry persistence."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas._validators import require_timezone_aware, strip_optional_text


IngestionJobType = Literal[
    "csv_replay",
    "manual_batch",
    "influx_sync",
    "reprocess",
]

IngestionMode = Literal[
    "persist",
    "dry_run",
    "reprocess",
]

IngestionJobStatus = Literal[
    "running",
    "completed",
    "completed_with_errors",
    "failed",
]


class TelemetryJobMetadata(BaseModel):
    """Metadata describing a telemetry persistence job execution."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    plant_id: str | None = Field(default=None, min_length=1, max_length=100)
    job_type: IngestionJobType = "manual_batch"
    ingestion_mode: IngestionMode = "persist"
    source_reference: str | None = Field(default=None, min_length=1, max_length=500)
    source_checksum_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    window_start_utc: datetime | None = None
    window_end_utc: datetime | None = None

    @field_validator(
        "source_id",
        "plant_id",
        "source_reference",
        "source_checksum_sha256",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return strip_optional_text(value)

    @field_validator("window_start_utc", "window_end_utc")
    @classmethod
    def validate_utc_window(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return require_timezone_aware(value, "window timestamp").astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_window_order(self) -> "TelemetryJobMetadata":
        if (
            self.window_start_utc is not None
            and self.window_end_utc is not None
            and self.window_start_utc >= self.window_end_utc
        ):
            raise ValueError("window_start_utc must precede window_end_utc.")
        return self


class TelemetryPersistenceBatchCounts(BaseModel):
    """Detailed outcome counters produced by one atomic persistence batch."""

    model_config = ConfigDict(extra="forbid")

    total_records_scanned: int = Field(default=0, ge=0)
    observations_inserted: int = Field(default=0, ge=0)
    observations_deduplicated: int = Field(default=0, ge=0)
    canonical_inserted: int = Field(default=0, ge=0)
    canonical_updated: int = Field(default=0, ge=0)
    canonical_conflicted: int = Field(default=0, ge=0)
    accepted_count: int = Field(default=0, ge=0)
    rejected_count: int = Field(default=0, ge=0)
    quarantined_inserted: int = Field(default=0, ge=0)
    quarantined_deduplicated: int = Field(default=0, ge=0)
    superseded_count: int = Field(default=0, ge=0)
    conflict_count: int = Field(default=0, ge=0)
    locked_meter_parameter_ids: list[int] = Field(default_factory=list)


class TelemetryPersistenceJobResult(BaseModel):
    """Summary returned after persisting telemetry through the persistence service."""

    model_config = ConfigDict(extra="forbid")

    job_id: int = Field(gt=0)
    source_id: str
    plant_id: str | None = None
    job_type: IngestionJobType
    ingestion_mode: IngestionMode
    status: IngestionJobStatus
    started_at_utc: datetime
    completed_at_utc: datetime | None = None
    retry_attempts: int = Field(default=0, ge=0)
    counts: TelemetryPersistenceBatchCounts
    error_summary: dict[str, object] | list[object] | None = None
