"""Controlled, provider-independent CSV replay adapter for telemetry ingestion.

Streams CSV telemetry exports (such as the Plant 2011 hourly-last export)
incrementally into ``ProviderRawTelemetryRecord`` batches without loading the
full file into memory unnecessarily, connecting to InfluxDB, inventing database
identifiers/units, or modifying existing master data.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.models.meter import Meter, MeterParameter
from app.models.telemetry_source import TelemetrySource
from app.schemas.telemetry_csv_replay import (
    CsvDuplicateObservation,
    CsvMissingMappingSummary,
    CsvQuarantinedRecord,
    CsvQuarantineReason,
    CsvReplayBatch,
    CsvReplayBatchSummary,
    CsvReplayExecutionReport,
    CsvSeriesMappingCandidate,
)
from app.schemas.telemetry_ingestion import (
    FallbackPolicy,
    ProviderBatchResponse,
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    TelemetryBatchRequest,
    TelemetrySeriesTarget,
)
from app.schemas.telemetry_orchestration import MAX_RAW_RECORDS_PER_RUN
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch


logger = logging.getLogger("app.services.telemetry_csv_replay")

REQUIRED_CSV_COLUMNS: tuple[str, ...] = (
    "time_utc",
    "measurement",
    "meter_id",
    "meter_name",
    "field",
    "value",
    "other_tags_json",
)

# Operator-confirmed Plant 2011 meter identity reference from Step 4C.3 clarification.
# Supplied as explicit identity guard metadata; never infers physical topology or units.
PLANT_2011_CLARIFIED_METER_IDENTITIES: dict[str, str] = {
    "1": "APFC_Slitting",
    "16": "WBL_1_Coil_Feed_Line",
}

DEFAULT_CSV_BATCH_SIZE = 2000


def _ensure_aware_utc(dt: datetime, *, localize_naive: bool, tz_name: str) -> datetime | None:
    if dt.tzinfo is None or dt.utcoffset() is None:
        if not localize_naive:
            return None
        try:
            zone = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            return None
        return dt.replace(tzinfo=zone).astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_csv_timestamp(
    raw_ts: str,
    *,
    localize_naive_timestamps: bool,
    source_timezone: str,
) -> tuple[datetime | None, str | None]:
    text = raw_ts.strip()
    if not text:
        return None, "Timestamp value is empty."
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, f"Malformed ISO-8601 timestamp: {raw_ts!r}."
    utc_dt = _ensure_aware_utc(
        parsed,
        localize_naive=localize_naive_timestamps,
        tz_name=source_timezone,
    )
    if utc_dt is None:
        return (
            None,
            f"Timestamp {raw_ts!r} lacks timezone offset and cannot be localized "
            f"with timezone '{source_timezone}'.",
        )
    return utc_dt, None


def _parse_csv_value(raw_value_text: str) -> object:
    """Parse numeric CSV values as finite Decimal, preserving 0, negatives, None, and raw non-numeric text."""
    text = raw_value_text.strip()
    if text == "":
        return None
    lowered = text.lower()
    if lowered in (
        "nan",
        "+nan",
        "-nan",
        "inf",
        "+inf",
        "-inf",
        "infinity",
        "+infinity",
        "-infinity",
    ):
        # Preserve raw non-finite string so Step 4A flags NON_FINITE_NUMERIC cleanly.
        return text
    try:
        dec = Decimal(text)
    except InvalidOperation:
        # Preserve raw text so Step 4A flags SOURCE_DATA_TYPE_MISMATCH cleanly.
        return text
    if not dec.is_finite():
        return text
    return dec


def _parse_other_tags(raw_tags_json: str) -> tuple[dict[str, str] | None, str | None]:
    text = raw_tags_json.strip()
    if not text:
        return {}, None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"Malformed other_tags_json: {exc.msg}."
    if not isinstance(parsed, dict):
        return None, "other_tags_json must decode to a JSON object."
    return {str(k): str(v) for k, v in parsed.items()}, None


def _tag_filters_match(
    filters: dict[str, str] | None,
    source_tags: dict[str, str],
) -> bool:
    if not filters:
        return True
    for key, expected_val in filters.items():
        if source_tags.get(key) != expected_val:
            return False
    return True


def _effective_window_covers(
    candidate: CsvSeriesMappingCandidate,
    ts_utc: datetime,
) -> bool:
    if candidate.effective_from is not None:
        eff_from = (
            candidate.effective_from.replace(tzinfo=timezone.utc)
            if candidate.effective_from.tzinfo is None
            else candidate.effective_from.astimezone(timezone.utc)
        )
        if ts_utc < eff_from:
            return False
    if candidate.effective_to is not None:
        eff_to = (
            candidate.effective_to.replace(tzinfo=timezone.utc)
            if candidate.effective_to.tzinfo is None
            else candidate.effective_to.astimezone(timezone.utc)
        )
        if ts_utc >= eff_to:
            return False
    return True


@dataclass(slots=True)
class CsvSeriesLookup:
    """In-memory read-only lookup index built from registered database mappings."""

    source_id: str
    source_timezone: str = "UTC"
    registered_meters: dict[str, str] = field(default_factory=dict)
    candidates_by_series: dict[tuple[str, str], list[CsvSeriesMappingCandidate]] = field(
        default_factory=lambda: defaultdict(list)
    )
    draft_candidates_by_series: dict[tuple[str, str], list[CsvSeriesMappingCandidate]] = field(
        default_factory=lambda: defaultdict(list)
    )

    @classmethod
    def from_candidates(
        cls,
        *,
        source_id: str,
        candidates: list[CsvSeriesMappingCandidate],
        registered_meters: dict[str, str] | None = None,
        source_timezone: str = "UTC",
        include_draft: bool = False,
    ) -> "CsvSeriesLookup":
        lookup = cls(
            source_id=source_id,
            source_timezone=source_timezone,
            registered_meters=dict(registered_meters or {}),
        )
        for cand in candidates:
            if cand.source_id != source_id:
                continue
            if cand.source_measurement is None or cand.source_field is None:
                continue
            key = (cand.source_measurement, cand.source_field)
            if cand.mapping_status == "draft" and not include_draft:
                lookup.draft_candidates_by_series[key].append(cand)
            else:
                lookup.candidates_by_series[key].append(cand)
            lookup.registered_meters.setdefault(cand.meter_id, cand.meter_name)
        return lookup

    def resolve_series(
        self,
        *,
        ts_utc: datetime,
        measurement: str,
        csv_meter_id: str,
        csv_meter_name: str,
        field_name: str,
        source_tags: dict[str, str],
    ) -> tuple[
        int | None,
        CsvQuarantineReason | None,
        str | None,
        dict[str, object] | None,
    ]:
        """Resolve `(measurement, field, tags, timestamp)` to a `meter_parameter_id`."""
        series_key = (measurement, field_name)
        active_candidates = self.candidates_by_series.get(series_key, [])
        draft_candidates = self.draft_candidates_by_series.get(series_key, [])

        tag_matched_active = _match_candidates_for_row(
            active_candidates,
            csv_meter_id=csv_meter_id,
            source_tags=source_tags,
        )
        tag_matched_draft = _match_candidates_for_row(
            draft_candidates,
            csv_meter_id=csv_meter_id,
            source_tags=source_tags,
        )

        if not tag_matched_active:
            if tag_matched_draft:
                return (
                    None,
                    "draft_mapping_only",
                    (
                        f"Only draft mapping(s) exist for source '{self.source_id}', "
                        f"meter '{csv_meter_id}' ({csv_meter_name}), "
                        f"measurement '{measurement}', field '{field_name}'."
                    ),
                    {
                        "source_id": self.source_id,
                        "meter_id": csv_meter_id,
                        "meter_name": csv_meter_name,
                        "measurement": measurement,
                        "field": field_name,
                        "draft_mapping_ids": [c.mapping_id for c in tag_matched_draft],
                    },
                )

            if csv_meter_id not in self.registered_meters:
                return (
                    None,
                    "unmapped_meter",
                    (
                        f"Meter '{csv_meter_id}' ({csv_meter_name}) is not registered "
                        f"with telemetry mappings for source '{self.source_id}'."
                    ),
                    {
                        "missing": ["Meter", "MeterParameter", "MeterParameterMapping"],
                        "source_id": self.source_id,
                        "meter_id": csv_meter_id,
                        "meter_name": csv_meter_name,
                        "measurement": measurement,
                        "field": field_name,
                        "source_tags": source_tags,
                    },
                )

            return (
                None,
                "unmapped_field",
                (
                    f"No active non-draft MeterParameterMapping found for "
                    f"source '{self.source_id}', meter '{csv_meter_id}' "
                    f"({csv_meter_name}), measurement '{measurement}', "
                    f"field '{field_name}'."
                ),
                {
                    "missing": ["MeterParameter", "MeterParameterMapping"],
                    "source_id": self.source_id,
                    "meter_id": csv_meter_id,
                    "meter_name": csv_meter_name,
                    "measurement": measurement,
                    "field": field_name,
                    "source_tags": source_tags,
                },
            )

        effective_matches = [
            cand
            for cand in tag_matched_active
            if _effective_window_covers(cand, ts_utc)
        ]
        if not effective_matches:
            return (
                None,
                "outside_effective_window",
                (
                    f"Candidate mapping(s) exist for meter '{csv_meter_id}' "
                    f"({csv_meter_name}) field '{field_name}', but none cover "
                    f"{ts_utc.isoformat()}."
                ),
                {
                    "source_id": self.source_id,
                    "meter_id": csv_meter_id,
                    "measurement": measurement,
                    "field": field_name,
                    "timestamp_utc": ts_utc.isoformat(),
                    "candidate_mapping_ids": [c.mapping_id for c in tag_matched_active],
                },
            )

        matched_param_ids = sorted(
            {cand.meter_parameter_id for cand in effective_matches}
        )
        if len(matched_param_ids) > 1:
            return (
                None,
                "ambiguous_series_mapping",
                (
                    f"Multiple MeterParameter targets {matched_param_ids} matched "
                    f"measurement '{measurement}', field '{field_name}', "
                    f"meter '{csv_meter_id}' at {ts_utc.isoformat()}."
                ),
                {
                    "source_id": self.source_id,
                    "meter_id": csv_meter_id,
                    "measurement": measurement,
                    "field": field_name,
                    "matched_meter_parameter_ids": matched_param_ids,
                },
            )

        return matched_param_ids[0], None, None, None


def _match_candidates_for_row(
    candidates: list[CsvSeriesMappingCandidate],
    *,
    csv_meter_id: str,
    source_tags: dict[str, str],
) -> list[CsvSeriesMappingCandidate]:
    matched: list[CsvSeriesMappingCandidate] = []
    for cand in candidates:
        if not _tag_filters_match(cand.source_tag_filters, source_tags):
            continue
        # Guard against missing meter_id inside source_tag_filters: never match across meters.
        if (
            not cand.source_tag_filters or "meter_id" not in cand.source_tag_filters
        ) and cand.meter_id != csv_meter_id:
            continue
        matched.append(cand)
    return matched


def build_csv_series_lookup_from_db(
    db: Session,
    *,
    source_id: str,
    plant_id: str | None = None,
    include_draft: bool = False,
) -> CsvSeriesLookup:
    """Build a read-only CSV series lookup index from existing database master data."""
    try:
        source = db.get(TelemetrySource, source_id)
        if source is None:
            raise MasterDataNotFoundError(
                f"TelemetrySource '{source_id}' was not found."
            )
        if not source.is_active:
            raise MasterDataValidationError(
                f"TelemetrySource '{source_id}' is inactive."
            )

        stmt = (
            select(Meter)
            .options(
                selectinload(Meter.parameters).selectinload(MeterParameter.mappings)
            )
            .where(Meter.is_active.is_(True))
            .order_by(Meter.meter_id.asc())
        )
        if plant_id is not None:
            stmt = stmt.where(Meter.plant_id == plant_id)

        meters = list(db.scalars(stmt).unique().all())
    except (MasterDataNotFoundError, MasterDataValidationError):
        raise
    except SQLAlchemyError as exc:
        logger.error("CSV series lookup DB read failed (%s).", type(exc).__name__)
        raise MasterDataDatabaseError("The database is unavailable.") from exc

    registered_meters: dict[str, str] = {}
    candidates: list[CsvSeriesMappingCandidate] = []

    for meter in meters:
        registered_meters[meter.meter_id] = meter.meter_name
        for mp in meter.parameters:
            if not mp.is_active:
                continue
            for mapping in mp.mappings:
                if not mapping.is_active or mapping.source_id != source_id:
                    continue
                if mapping.source_measurement is None or mapping.source_field is None:
                    continue
                candidates.append(
                    CsvSeriesMappingCandidate(
                        meter_parameter_id=mp.id,
                        meter_id=meter.meter_id,
                        meter_name=meter.meter_name,
                        parameter_code=mp.parameter_code,
                        source_id=mapping.source_id,
                        mapping_id=mapping.id,
                        priority=mapping.priority,
                        source_measurement=mapping.source_measurement,
                        source_field=mapping.source_field,
                        source_tag_filters=mapping.source_tag_filters,
                        effective_from=mapping.effective_from,
                        effective_to=mapping.effective_to,
                        mapping_status=mapping.mapping_status,
                        source_data_type=mapping.source_data_type,
                    )
                )

    return CsvSeriesLookup.from_candidates(
        source_id=source_id,
        candidates=candidates,
        registered_meters=registered_meters,
        source_timezone=source.default_timezone,
        include_draft=include_draft,
    )


def _check_meter_identity(
    *,
    csv_meter_id: str,
    csv_meter_name: str,
    expected_meter_names: dict[str, str],
    expected_ids_by_name: dict[str, str],
) -> tuple[CsvQuarantineReason | None, str | None]:
    if not csv_meter_id or not csv_meter_name:
        return (
            "missing_meter_identity",
            (
                f"CSV row is missing required meter identity "
                f"(meter_id={csv_meter_id!r}, meter_name={csv_meter_name!r})."
            ),
        )

    expected_name = expected_meter_names.get(csv_meter_id)
    if expected_name is not None and expected_name != csv_meter_name:
        return (
            "conflicting_meter_identity",
            (
                f"Conflicting meter identity: meter_id={csv_meter_id!r} expects "
                f"meter_name={expected_name!r}, got {csv_meter_name!r}; "
                "quarantined without reassigning."
            ),
        )

    expected_id = expected_ids_by_name.get(csv_meter_name)
    if expected_id is not None and expected_id != csv_meter_id:
        return (
            "conflicting_meter_identity",
            (
                f"Conflicting meter identity: meter_name={csv_meter_name!r} expects "
                f"meter_id={expected_id!r}, got {csv_meter_id!r}; "
                "quarantined without reassigning."
            ),
        )

    return None, None


def _matches_targets(
    *,
    targets: list[TelemetrySeriesTarget],
    meter_parameter_id: int,
    measurement: str,
    field_name: str,
    source_tags: dict[str, str],
) -> bool:
    if not targets:
        return True
    for target in targets:
        if target.meter_parameter_id != meter_parameter_id:
            continue
        if (
            target.source_measurement is not None
            and target.source_measurement != measurement
        ):
            continue
        if target.source_field is not None and target.source_field != field_name:
            continue
        if not _tag_filters_match(target.source_tag_filters, source_tags):
            continue
        return True
    return False


class CsvTelemetryReplayAdapter:
    """Streaming CSV adapter implementing ``TelemetrySourceAdapter`` cleanly."""

    def __init__(
        self,
        *,
        csv_path: Path | str,
        source_id: str,
        series_lookup: CsvSeriesLookup | None = None,
        expected_meter_names: dict[str, str] | None = None,
        default_source_timezone: str | None = None,
        localize_naive_timestamps: bool = False,
        max_batch_records: int = DEFAULT_CSV_BATCH_SIZE,
    ) -> None:
        self.csv_path = Path(csv_path)
        self.source_id = source_id.strip()
        if not self.source_id:
            raise MasterDataValidationError("source_id must not be empty.")
        if max_batch_records < 1 or max_batch_records > MAX_RAW_RECORDS_PER_RUN:
            raise MasterDataValidationError(
                f"max_batch_records must be between 1 and {MAX_RAW_RECORDS_PER_RUN}."
            )
        self.max_batch_records = max_batch_records
        self.series_lookup = series_lookup or CsvSeriesLookup(source_id=self.source_id)
        if self.series_lookup.source_id != self.source_id:
            raise MasterDataValidationError(
                f"series_lookup.source_id '{self.series_lookup.source_id}' does not "
                f"match adapter source_id '{self.source_id}'."
            )
        self.default_source_timezone = (
            default_source_timezone or self.series_lookup.source_timezone or "UTC"
        )
        self.localize_naive_timestamps = localize_naive_timestamps

        merged_expected: dict[str, str] = dict(self.series_lookup.registered_meters)
        if expected_meter_names:
            merged_expected.update(expected_meter_names)
        self.expected_meter_names = merged_expected
        self._expected_ids_by_name = self._build_unique_reverse_name_map(
            self.expected_meter_names
        )

        # Populated after fetch_telemetry_batch for optional detailed inspection.
        self.last_quarantined_records: list[CsvQuarantinedRecord] = []
        self.last_duplicate_observations: list[CsvDuplicateObservation] = []

    @staticmethod
    def _build_unique_reverse_name_map(
        expected_meter_names: dict[str, str],
    ) -> dict[str, str]:
        ids_by_name: dict[str, list[str]] = defaultdict(list)
        for mid, mname in expected_meter_names.items():
            ids_by_name[mname].append(mid)
        return {
            mname: mids[0] for mname, mids in ids_by_name.items() if len(mids) == 1
        }

    def _validate_csv_header(self, fieldnames: list[str] | None) -> None:
        if fieldnames is None:
            raise MasterDataValidationError(
                f"CSV file '{self.csv_path.name}' is empty or missing a header row."
            )
        missing_cols = [col for col in REQUIRED_CSV_COLUMNS if col not in fieldnames]
        if missing_cols:
            raise MasterDataValidationError(
                f"CSV file '{self.csv_path.name}' is missing required columns: "
                f"{missing_cols}."
            )

    def _process_csv_row(
        self,
        *,
        row_index: int,
        csv_line_number: int,
        row: dict[str, str | None],
        start_time_utc: datetime | None,
        end_time_utc: datetime | None,
        targets: list[TelemetrySeriesTarget],
        seen_keys: dict[tuple[object, ...], tuple[int, str]],
    ) -> tuple[
        ProviderRawTelemetryRecord | None,
        CsvQuarantinedRecord | None,
        CsvDuplicateObservation | None,
        bool,
    ]:
        """Classify one CSV row without mutating shared DB state."""
        raw_ts = (row.get("time_utc") or "").strip()
        measurement = (row.get("measurement") or "").strip()
        csv_meter_id = (row.get("meter_id") or "").strip()
        csv_meter_name = (row.get("meter_name") or "").strip()
        field_name = (row.get("field") or "").strip()
        raw_value_text = row.get("value") if row.get("value") is not None else ""
        other_tags_json = (row.get("other_tags_json") or "").strip()

        def quarantine(
            reason: CsvQuarantineReason,
            detail: str,
            *,
            ts_utc: datetime | None = None,
            hint: dict[str, object] | None = None,
        ) -> CsvQuarantinedRecord:
            return CsvQuarantinedRecord(
                csv_line_number=csv_line_number,
                row_index=row_index,
                source_file=self.csv_path.name,
                raw_timestamp=raw_ts,
                timestamp_utc=ts_utc,
                measurement=measurement,
                csv_meter_id=csv_meter_id,
                csv_meter_name=csv_meter_name,
                field=field_name,
                raw_value=raw_value_text,
                other_tags_json=other_tags_json,
                reason=reason,
                detail=detail,
                missing_config_hint=hint,
            )

        ts_utc, ts_err = _parse_csv_timestamp(
            raw_ts,
            localize_naive_timestamps=self.localize_naive_timestamps,
            source_timezone=self.default_source_timezone,
        )
        if ts_utc is None:
            return (
                None,
                quarantine("malformed_timestamp", ts_err or "Malformed timestamp."),
                None,
                False,
            )

        if start_time_utc is not None and ts_utc < start_time_utc:
            return None, None, None, True
        if end_time_utc is not None and ts_utc >= end_time_utc:
            return None, None, None, True

        parsed_other_tags, tags_err = _parse_other_tags(other_tags_json)
        if parsed_other_tags is None:
            return (
                None,
                quarantine(
                    "malformed_tags_json",
                    tags_err or "Malformed other_tags_json.",
                    ts_utc=ts_utc,
                ),
                None,
                False,
            )

        source_tags: dict[str, str] = dict(parsed_other_tags)
        if csv_meter_id:
            source_tags["meter_id"] = csv_meter_id
        if csv_meter_name:
            source_tags["meter_name"] = csv_meter_name

        # Duplicate detection across all in-window rows regardless of mapping status.
        canonical_other_tags = tuple(sorted(parsed_other_tags.items()))
        dedup_key = (
            ts_utc,
            measurement,
            csv_meter_id,
            csv_meter_name,
            field_name,
            canonical_other_tags,
        )
        dup_obs: CsvDuplicateObservation | None = None
        if dedup_key in seen_keys:
            first_line, first_val = seen_keys[dedup_key]
            dup_obs = CsvDuplicateObservation(
                first_csv_line_number=first_line,
                duplicate_csv_line_number=csv_line_number,
                timestamp_utc=ts_utc,
                measurement=measurement,
                csv_meter_id=csv_meter_id,
                csv_meter_name=csv_meter_name,
                field=field_name,
                canonical_tags=tuple(sorted(source_tags.items())),
                first_raw_value=first_val,
                duplicate_raw_value=raw_value_text,
            )
        else:
            seen_keys[dedup_key] = (csv_line_number, raw_value_text)

        identity_reason, identity_detail = _check_meter_identity(
            csv_meter_id=csv_meter_id,
            csv_meter_name=csv_meter_name,
            expected_meter_names=self.expected_meter_names,
            expected_ids_by_name=self._expected_ids_by_name,
        )
        if identity_reason is not None and identity_detail is not None:
            return (
                None,
                quarantine(
                    identity_reason,
                    identity_detail,
                    ts_utc=ts_utc,
                    hint={
                        "csv_meter_id": csv_meter_id,
                        "csv_meter_name": csv_meter_name,
                        "measurement": measurement,
                        "field": field_name,
                    },
                ),
                dup_obs,
                False,
            )

        mp_id, q_reason, q_detail, q_hint = self.series_lookup.resolve_series(
            ts_utc=ts_utc,
            measurement=measurement,
            csv_meter_id=csv_meter_id,
            csv_meter_name=csv_meter_name,
            field_name=field_name,
            source_tags=source_tags,
        )
        if mp_id is None:
            assert q_reason is not None and q_detail is not None
            return (
                None,
                quarantine(q_reason, q_detail, ts_utc=ts_utc, hint=q_hint),
                dup_obs,
                False,
            )

        if not _matches_targets(
            targets=targets,
            meter_parameter_id=mp_id,
            measurement=measurement,
            field_name=field_name,
            source_tags=source_tags,
        ):
            return None, None, dup_obs, False

        parsed_value = _parse_csv_value(raw_value_text)
        record = ProviderRawTelemetryRecord(
            meter_parameter_id=mp_id,
            source_id=self.source_id,
            timestamp=ts_utc,
            raw_value=parsed_value,
            source_measurement=measurement or None,
            source_field=field_name or None,
            source_tags=source_tags,
            external_record_id=f"{self.csv_path.name}:line:{csv_line_number}",
        )
        return record, None, dup_obs, False

    def iter_batches(
        self,
        *,
        start_time_utc: datetime,
        end_time_utc: datetime,
        batch_size: int | None = None,
        targets: list[TelemetrySeriesTarget] | None = None,
        outside_window_counter: list[int] | None = None,
        total_rows_counter: list[int] | None = None,
    ) -> Iterator[CsvReplayBatch]:
        """Stream bounded ``CsvReplayBatch`` chunks in a single pass over the CSV."""
        if start_time_utc.tzinfo is None or end_time_utc.tzinfo is None:
            raise MasterDataValidationError(
                "start_time_utc and end_time_utc must be timezone-aware."
            )
        start_utc = start_time_utc.astimezone(timezone.utc)
        end_utc = end_time_utc.astimezone(timezone.utc)
        if start_utc >= end_utc:
            raise MasterDataValidationError(
                "start_time_utc must precede end_time_utc."
            )

        effective_batch_size = batch_size or self.max_batch_records
        if effective_batch_size < 1 or effective_batch_size > MAX_RAW_RECORDS_PER_RUN:
            raise MasterDataValidationError(
                f"batch_size must be between 1 and {MAX_RAW_RECORDS_PER_RUN}."
            )
        if not self.csv_path.is_file():
            raise MasterDataNotFoundError(
                f"CSV replay file '{self.csv_path}' does not exist."
            )

        target_list = list(targets or [])
        seen_keys: dict[tuple[object, ...], tuple[int, str]] = {}

        batch_index = 0
        line_start = 2
        rows_in_batch = 0
        last_line = 1
        mapped_buf: list[ProviderRawTelemetryRecord] = []
        quarantine_buf: list[CsvQuarantinedRecord] = []
        dup_buf: list[CsvDuplicateObservation] = []

        def flush_batch(is_partial: bool) -> CsvReplayBatch:
            nonlocal batch_index, line_start, rows_in_batch
            errors = _summarize_quarantine_as_errors(
                source_id=self.source_id,
                quarantined=quarantine_buf,
                duplicates=dup_buf,
            )
            response = ProviderBatchResponse(
                source_id=self.source_id,
                start_time_utc=start_utc,
                end_time_utc=end_utc,
                records=list(mapped_buf),
                errors=errors,
                is_partial=is_partial,
            )
            batch = CsvReplayBatch(
                batch_index=batch_index,
                csv_line_start=line_start,
                csv_line_end=max(line_start, last_line),
                rows_scanned=rows_in_batch,
                batch_response=response,
                quarantined_records=list(quarantine_buf),
                duplicate_observations=list(dup_buf),
            )
            batch_index += 1
            line_start = last_line + 1
            rows_in_batch = 0
            mapped_buf.clear()
            quarantine_buf.clear()
            dup_buf.clear()
            return batch

        with self.csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self._validate_csv_header(
                list(reader.fieldnames) if reader.fieldnames is not None else None
            )
            for row_idx, row in enumerate(reader):
                csv_line = reader.line_num
                last_line = csv_line
                rows_in_batch += 1
                if total_rows_counter is not None:
                    total_rows_counter[0] += 1

                rec, quarantined, dup_obs, out_of_window = self._process_csv_row(
                    row_index=row_idx,
                    csv_line_number=csv_line,
                    row=row,
                    start_time_utc=start_utc,
                    end_time_utc=end_utc,
                    targets=target_list,
                    seen_keys=seen_keys,
                )
                if out_of_window and outside_window_counter is not None:
                    outside_window_counter[0] += 1
                if dup_obs is not None:
                    dup_buf.append(dup_obs)
                if quarantined is not None:
                    quarantine_buf.append(quarantined)
                if rec is not None:
                    mapped_buf.append(rec)

                # Flush whenever mapped records or quarantined rows reach batch cap.
                if (
                    len(mapped_buf) >= effective_batch_size
                    or rows_in_batch >= effective_batch_size
                ):
                    yield flush_batch(is_partial=True)

        if rows_in_batch > 0 or mapped_buf or quarantine_buf or dup_buf:
            yield flush_batch(is_partial=False)

    def fetch_telemetry_batch(
        self,
        request: TelemetryBatchRequest,
    ) -> ProviderBatchResponse:
        """Implement ``TelemetrySourceAdapter.fetch_telemetry_batch`` boundedly."""
        if request.source_id != self.source_id:
            raise MasterDataValidationError(
                f"Request source_id '{request.source_id}' does not match adapter "
                f"source_id '{self.source_id}'."
            )
        if not self.csv_path.is_file():
            return ProviderBatchResponse(
                source_id=self.source_id,
                start_time_utc=request.start_time_utc,
                end_time_utc=request.end_time_utc,
                records=[],
                errors=[
                    ProviderSourceError(
                        source_id=self.source_id,
                        error_code="csv_file_not_found",
                        message=f"CSV file '{self.csv_path}' does not exist.",
                        retryable=False,
                    )
                ],
                is_partial=False,
            )

        effective_limit = (
            min(request.limit, self.max_batch_records)
            if request.limit is not None
            else self.max_batch_records
        )
        seen_keys: dict[tuple[object, ...], tuple[int, str]] = {}
        mapped: list[ProviderRawTelemetryRecord] = []
        quarantined_all: list[CsvQuarantinedRecord] = []
        duplicates_all: list[CsvDuplicateObservation] = []
        is_partial = False

        with self.csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self._validate_csv_header(
                list(reader.fieldnames) if reader.fieldnames is not None else None
            )
            for row_idx, row in enumerate(reader):
                rec, quarantined, dup_obs, _ = self._process_csv_row(
                    row_index=row_idx,
                    csv_line_number=reader.line_num,
                    row=row,
                    start_time_utc=request.start_time_utc,
                    end_time_utc=request.end_time_utc,
                    targets=list(request.targets),
                    seen_keys=seen_keys,
                )
                if dup_obs is not None:
                    duplicates_all.append(dup_obs)
                if quarantined is not None:
                    quarantined_all.append(quarantined)
                if rec is not None:
                    if len(mapped) >= effective_limit:
                        is_partial = True
                        break
                    mapped.append(rec)

        self.last_quarantined_records = quarantined_all
        self.last_duplicate_observations = duplicates_all

        errors = _summarize_quarantine_as_errors(
            source_id=self.source_id,
            quarantined=quarantined_all,
            duplicates=duplicates_all,
        )
        return ProviderBatchResponse(
            source_id=self.source_id,
            start_time_utc=request.start_time_utc,
            end_time_utc=request.end_time_utc,
            records=mapped,
            errors=errors,
            is_partial=is_partial,
        )


def _summarize_quarantine_as_errors(
    *,
    source_id: str,
    quarantined: list[CsvQuarantinedRecord],
    duplicates: list[CsvDuplicateObservation],
) -> list[ProviderSourceError]:
    errors: list[ProviderSourceError] = []
    if quarantined:
        by_reason = Counter(item.reason for item in quarantined)
        for reason, count in sorted(by_reason.items()):
            sample = next(item for item in quarantined if item.reason == reason)
            errors.append(
                ProviderSourceError(
                    source_id=source_id,
                    error_code=f"csv_{reason}",
                    message=(
                        f"{count} CSV row(s) quarantined with '{reason}' "
                        f"(first at line {sample.csv_line_number}: {sample.detail})"
                    ),
                    retryable=False,
                    details={
                        "reason": reason,
                        "count": count,
                        "first_csv_line": sample.csv_line_number,
                    },
                )
            )
    if duplicates:
        errors.append(
            ProviderSourceError(
                source_id=source_id,
                error_code="csv_duplicate_observations_detected",
                message=(
                    f"{len(duplicates)} duplicate CSV observation(s) detected and "
                    "tracked explicitly."
                ),
                retryable=False,
                details={
                    "count": len(duplicates),
                    "first_duplicate_line": duplicates[0].duplicate_csv_line_number,
                },
            )
        )
    return errors


def replay_csv_through_ingestion_pipeline(
    db: Session,
    *,
    csv_path: Path | str,
    source_id: str,
    start_time_utc: datetime,
    end_time_utc: datetime,
    plant_id: str | None = None,
    series_lookup: CsvSeriesLookup | None = None,
    expected_meter_names: dict[str, str] | None = None,
    batch_size: int = DEFAULT_CSV_BATCH_SIZE,
    fallback_policy: FallbackPolicy = "on_missing_primary",
    localize_naive_timestamps: bool = False,
    include_draft: bool = False,
    max_quarantined_details: int = 200,
    max_duplicate_details: int = 200,
) -> CsvReplayExecutionReport:
    """Stream a telemetry CSV in bounded batches through ``process_raw_telemetry_batch``.

    Preserves quarantined unmapped/conflicting rows and duplicate diagnostics without
    fabricating mappings, inferring topology, or modifying database state.
    """
    resolved_lookup = series_lookup or build_csv_series_lookup_from_db(
        db,
        source_id=source_id,
        plant_id=plant_id,
        include_draft=include_draft,
    )
    adapter = CsvTelemetryReplayAdapter(
        csv_path=csv_path,
        source_id=source_id,
        series_lookup=resolved_lookup,
        expected_meter_names=expected_meter_names,
        default_source_timezone=resolved_lookup.source_timezone,
        localize_naive_timestamps=localize_naive_timestamps,
        max_batch_records=batch_size,
    )

    total_rows = [0]
    outside_window = [0]
    quarantine_reason_counts: Counter[str] = Counter()
    ingestion_outcome_counts: Counter[str] = Counter()
    missing_inventory: dict[tuple[object, ...], dict[str, object]] = {}
    quarantined_samples: list[CsvQuarantinedRecord] = []
    quarantined_truncated = False
    duplicate_samples: list[CsvDuplicateObservation] = []
    duplicates_truncated = False
    duplicate_keys: set[tuple[object, ...]] = set()
    duplicate_rows_count = 0
    mapped_total = 0
    quarantined_total = 0
    normalized_total = 0
    usable_total = 0
    unusable_total = 0
    batch_summaries: list[CsvReplayBatchSummary] = []

    for batch in adapter.iter_batches(
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
        batch_size=batch_size,
        outside_window_counter=outside_window,
        total_rows_counter=total_rows,
    ):
        mapped_count = len(batch.batch_response.records)
        mapped_total += mapped_count
        quarantined_total += len(batch.quarantined_records)

        for q in batch.quarantined_records:
            quarantine_reason_counts[q.reason] += 1
            if len(quarantined_samples) < max_quarantined_details:
                quarantined_samples.append(q)
            else:
                quarantined_truncated = True

            tags_dict, _ = _parse_other_tags(q.other_tags_json)
            canonical_tags = tuple(sorted((tags_dict or {}).items()))
            inv_key = (
                q.measurement,
                q.csv_meter_id,
                q.csv_meter_name,
                q.field,
                canonical_tags,
                q.reason,
            )
            entry = missing_inventory.get(inv_key)
            if entry is None:
                missing_inventory[inv_key] = {
                    "row_count": 1,
                    "sample_detail": q.detail,
                }
            else:
                entry["row_count"] = int(entry["row_count"]) + 1

        for dup in batch.duplicate_observations:
            duplicate_rows_count += 1
            duplicate_keys.add(
                (
                    dup.timestamp_utc,
                    dup.measurement,
                    dup.csv_meter_id,
                    dup.csv_meter_name,
                    dup.field,
                    dup.canonical_tags,
                )
            )
            if len(duplicate_samples) < max_duplicate_details:
                duplicate_samples.append(dup)
            else:
                duplicates_truncated = True

        batch_result = process_raw_telemetry_batch(
            db,
            batch.batch_response.records,
            fallback_policy=fallback_policy,
            localize_naive_timestamps=localize_naive_timestamps,
            provider_errors=(),
        )
        for status_key, cnt in batch_result.outcome_counts.items():
            ingestion_outcome_counts[status_key] += cnt

        norm_cnt = len(batch_result.normalized_samples)
        usable_cnt = sum(
            1 for s in batch_result.normalized_samples if s.is_usable_for_official_kpi
        )
        normalized_total += norm_cnt
        usable_total += usable_cnt
        unusable_total += norm_cnt - usable_cnt

        batch_summaries.append(
            CsvReplayBatchSummary(
                batch_index=batch.batch_index,
                csv_line_start=batch.csv_line_start,
                csv_line_end=batch.csv_line_end,
                rows_scanned=batch.rows_scanned,
                mapped_records_submitted=mapped_count,
                quarantined_in_batch=len(batch.quarantined_records),
                normalized_samples_emitted=norm_cnt,
                usable_samples_emitted=usable_cnt,
                ingestion_outcome_counts=dict(batch_result.outcome_counts),
            )
        )

    inventory_items = [
        CsvMissingMappingSummary(
            measurement=str(key[0]),
            csv_meter_id=str(key[1]),
            csv_meter_name=str(key[2]),
            field=str(key[3]),
            canonical_tags=key[4],  # type: ignore[arg-type]
            reason=key[5],  # type: ignore[arg-type]
            row_count=int(meta["row_count"]),
            sample_detail=str(meta["sample_detail"])[:500],
        )
        for key, meta in sorted(
            missing_inventory.items(),
            key=lambda item: (
                str(item[0][5]),
                str(item[0][1]),
                str(item[0][2]),
                str(item[0][3]),
            ),
        )
    ]

    return CsvReplayExecutionReport(
        source_file=adapter.csv_path.name,
        source_id=source_id,
        start_time_utc=start_time_utc.astimezone(timezone.utc),
        end_time_utc=end_time_utc.astimezone(timezone.utc),
        batch_size_limit=batch_size,
        batches_executed=len(batch_summaries),
        total_csv_rows_read=total_rows[0],
        outside_window_rows=outside_window[0],
        mapped_records_submitted=mapped_total,
        quarantined_records_count=quarantined_total,
        quarantine_reason_counts=dict(sorted(quarantine_reason_counts.items())),
        duplicate_keys_count=len(duplicate_keys),
        duplicate_rows_count=duplicate_rows_count,
        ingestion_outcome_counts=dict(sorted(ingestion_outcome_counts.items())),
        normalized_sample_count=normalized_total,
        usable_sample_count=usable_total,
        unusable_sample_count=unusable_total,
        missing_mapping_inventory=inventory_items,
        quarantined_samples=quarantined_samples,
        quarantined_samples_truncated=quarantined_truncated,
        duplicate_observations=duplicate_samples,
        duplicate_observations_truncated=duplicates_truncated,
        batch_summaries=batch_summaries,
    )
