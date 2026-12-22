"""Provider-independent contracts for controlled CSV telemetry replay and diagnostics."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.telemetry_ingestion import ProviderBatchResponse


CsvQuarantineReason = Literal[
    "missing_meter_identity",
    "conflicting_meter_identity",
    "malformed_timestamp",
    "malformed_tags_json",
    "unmapped_meter",
    "unmapped_field",
    "outside_effective_window",
    "draft_mapping_only",
    "ambiguous_series_mapping",
]


class CsvSeriesMappingCandidate(BaseModel):
    """Snapshot of a MeterParameterMapping candidate used for CSV series matching."""

    model_config = ConfigDict(extra="forbid")

    meter_parameter_id: int = Field(gt=0)
    meter_id: str = Field(min_length=1, max_length=100)
    meter_name: str = Field(min_length=1, max_length=150)
    parameter_code: str = Field(min_length=1, max_length=100)
    source_id: str = Field(min_length=1, max_length=100)
    mapping_id: int = Field(gt=0)
    priority: int = Field(ge=1)
    source_measurement: str | None = None
    source_field: str | None = None
    source_tag_filters: dict[str, str] | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    mapping_status: str = Field(min_length=1, max_length=24)
    source_data_type: str = Field(min_length=1, max_length=24)


class CsvQuarantinedRecord(BaseModel):
    """Preserved CSV row that could not be unambiguously bound to a DB parameter."""

    model_config = ConfigDict(extra="forbid")

    csv_line_number: int = Field(ge=1)
    row_index: int = Field(ge=0)
    source_file: str = Field(min_length=1, max_length=255)
    raw_timestamp: str
    timestamp_utc: datetime | None = None
    measurement: str
    csv_meter_id: str
    csv_meter_name: str
    field: str
    raw_value: str
    other_tags_json: str
    reason: CsvQuarantineReason
    detail: str = Field(min_length=1, max_length=500)
    missing_config_hint: dict[str, object] | None = None


class CsvDuplicateObservation(BaseModel):
    """Explicit diagnostic record for duplicate CSV series observations."""

    model_config = ConfigDict(extra="forbid")

    first_csv_line_number: int = Field(ge=1)
    duplicate_csv_line_number: int = Field(ge=1)
    timestamp_utc: datetime
    measurement: str
    csv_meter_id: str
    csv_meter_name: str
    field: str
    canonical_tags: tuple[tuple[str, str], ...] = ()
    first_raw_value: str
    duplicate_raw_value: str


class CsvMissingMappingSummary(BaseModel):
    """Distinct unmapped CSV series observed during replay without fabricating IDs."""

    model_config = ConfigDict(extra="forbid")

    measurement: str
    csv_meter_id: str
    csv_meter_name: str
    field: str
    canonical_tags: tuple[tuple[str, str], ...] = ()
    reason: CsvQuarantineReason
    row_count: int = Field(ge=1)
    sample_detail: str = Field(min_length=1, max_length=500)


class CsvReplayBatch(BaseModel):
    """One bounded streaming batch produced from a CSV replay pass."""

    model_config = ConfigDict(extra="forbid")

    batch_index: int = Field(ge=0)
    csv_line_start: int = Field(ge=1)
    csv_line_end: int = Field(ge=1)
    rows_scanned: int = Field(ge=0)
    batch_response: ProviderBatchResponse
    quarantined_records: list[CsvQuarantinedRecord] = Field(default_factory=list)
    duplicate_observations: list[CsvDuplicateObservation] = Field(default_factory=list)


class CsvReplayBatchSummary(BaseModel):
    """Compact summary for one replayed batch processed through ingestion."""

    model_config = ConfigDict(extra="forbid")

    batch_index: int = Field(ge=0)
    csv_line_start: int = Field(ge=1)
    csv_line_end: int = Field(ge=1)
    rows_scanned: int = Field(ge=0)
    mapped_records_submitted: int = Field(ge=0)
    quarantined_in_batch: int = Field(ge=0)
    normalized_samples_emitted: int = Field(ge=0)
    usable_samples_emitted: int = Field(ge=0)
    ingestion_outcome_counts: dict[str, int] = Field(default_factory=dict)


class CsvReplayExecutionReport(BaseModel):
    """Aggregated deterministic report for bounded multi-batch CSV telemetry replay."""

    model_config = ConfigDict(extra="forbid")

    source_file: str = Field(min_length=1, max_length=255)
    source_id: str = Field(min_length=1, max_length=100)
    start_time_utc: datetime
    end_time_utc: datetime
    batch_size_limit: int = Field(ge=1)
    batches_executed: int = Field(ge=0)
    total_csv_rows_read: int = Field(ge=0)
    outside_window_rows: int = Field(ge=0)
    mapped_records_submitted: int = Field(ge=0)
    quarantined_records_count: int = Field(ge=0)
    quarantine_reason_counts: dict[str, int] = Field(default_factory=dict)
    duplicate_keys_count: int = Field(ge=0)
    duplicate_rows_count: int = Field(ge=0)
    ingestion_outcome_counts: dict[str, int] = Field(default_factory=dict)
    normalized_sample_count: int = Field(ge=0)
    usable_sample_count: int = Field(ge=0)
    unusable_sample_count: int = Field(ge=0)
    missing_mapping_inventory: list[CsvMissingMappingSummary] = Field(
        default_factory=list
    )
    quarantined_samples: list[CsvQuarantinedRecord] = Field(default_factory=list)
    quarantined_samples_truncated: bool = False
    duplicate_observations: list[CsvDuplicateObservation] = Field(default_factory=list)
    duplicate_observations_truncated: bool = False
    batch_summaries: list[CsvReplayBatchSummary] = Field(default_factory=list)
