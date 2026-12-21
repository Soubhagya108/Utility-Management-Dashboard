"""Provider-independent telemetry batch acquisition and processing pipeline.

Connects the Step 4C.2A-1 mapping resolver with Step 4A telemetry normalization
through a small provider-independent adapter protocol, with zero InfluxDB or
provider SDK dependencies.
"""

from collections import defaultdict
from datetime import datetime, timezone
import logging
from typing import Protocol, Sequence, runtime_checkable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models.meter import MeterParameter
from app.models.telemetry_source import TelemetrySource
from app.schemas.electricity_measurement import QualityStatus
from app.schemas.telemetry_ingestion import (
    FallbackPolicy,
    ProviderBatchResponse,
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    RecordProcessingOutcome,
    RecordProcessingStatus,
    TelemetryBatchProcessingResult,
    TelemetryBatchRequest,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.telemetry_mapping_resolver import (
    ResolvedMappingInfo,
    preload_parameters_with_mappings,
    preload_telemetry_sources,
    resolve_loaded_parameter_at_instant,
)
from app.services.telemetry_normalization import (
    RawTelemetryReading,
    TelemetryNormalizationConfigError,
    normalize_telemetry_batch,
)


logger = logging.getLogger("app.services.telemetry_ingestion_pipeline")

_VALID_QUALITY_STATUSES = frozenset(
    {"valid", "stale", "missing", "invalid", "offline"}
)

SeriesKeyTuple = tuple[tuple[str, str], ...]


@runtime_checkable
class TelemetrySourceAdapter(Protocol):
    """Provider-independent protocol for bounded telemetry batch acquisition."""

    def fetch_telemetry_batch(
        self,
        request: TelemetryBatchRequest,
    ) -> ProviderBatchResponse:
        """Fetch raw telemetry observations for a bounded UTC interval."""
        ...


def _canonical_series_tags(
    record: ProviderRawTelemetryRecord,
    mapping: ResolvedMappingInfo | None = None,
) -> tuple[str, str, str, SeriesKeyTuple]:
    measurement = (
        record.source_measurement
        if record.source_measurement is not None
        else (mapping.source_measurement or "" if mapping is not None else "")
    )
    field = (
        record.source_field
        if record.source_field is not None
        else (mapping.source_field or "" if mapping is not None else "")
    )
    tags_tuple: SeriesKeyTuple = (
        tuple(sorted((str(k), str(v)) for k, v in record.source_tags.items()))
        if record.source_tags is not None
        else ()
    )
    return (record.source_id, measurement, field, tags_tuple)


def _display_series_key(
    record: ProviderRawTelemetryRecord,
    mapping: ResolvedMappingInfo | None = None,
) -> SeriesKeyTuple:
    source_id, measurement, field, tags_tuple = _canonical_series_tags(
        record, mapping
    )
    base: list[tuple[str, str]] = [("source_id", source_id)]
    if measurement:
        base.append(("measurement", measurement))
    if field:
        base.append(("field", field))
    base.extend((f"tag:{k}", v) for k, v in tags_tuple)
    return tuple(base)


def _mapping_matches_record_series(
    mapping: ResolvedMappingInfo,
    record: ProviderRawTelemetryRecord,
) -> tuple[bool, str | None]:
    if (
        record.source_measurement is not None
        and mapping.source_measurement is not None
        and record.source_measurement != mapping.source_measurement
    ):
        return (
            False,
            f"Record source_measurement '{record.source_measurement}' does not match "
            f"mapping '{mapping.mapping_id}' ('{mapping.source_measurement}').",
        )
    if (
        record.source_field is not None
        and mapping.source_field is not None
        and record.source_field != mapping.source_field
    ):
        return (
            False,
            f"Record source_field '{record.source_field}' does not match "
            f"mapping '{mapping.mapping_id}' ('{mapping.source_field}').",
        )
    if mapping.source_tag_filters and record.source_tags is not None:
        for tag_key, expected_val in mapping.source_tag_filters.items():
            actual_val = record.source_tags.get(tag_key)
            if actual_val != expected_val:
                return (
                    False,
                    f"Record source_tags failed filter {tag_key!r}={expected_val!r} "
                    f"on mapping '{mapping.mapping_id}' (got {actual_val!r}).",
                )
    return True, None


def _parse_timestamp_safe(
    raw_ts: object,
    *,
    localize_naive_timestamps: bool,
    fallback_tz_name: str,
) -> tuple[datetime | None, str | None]:
    if isinstance(raw_ts, bool) or raw_ts is None:
        return None, "Timestamp must be a datetime or ISO-8601 string."
    if isinstance(raw_ts, datetime):
        parsed = raw_ts
    elif isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text:
            return None, "Timestamp must not be empty."
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None, f"Malformed timestamp string: {raw_ts!r}."
    else:
        return (
            None,
            f"Unsupported timestamp type: {type(raw_ts).__name__}.",
        )

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        if not localize_naive_timestamps:
            return (
                None,
                "Timestamp must include a timezone offset or UTC 'Z' "
                "(set localize_naive_timestamps=True to use source timezone).",
            )
        try:
            zone = ZoneInfo(fallback_tz_name)
        except ZoneInfoNotFoundError:
            return (
                None,
                f"Cannot localize naive timestamp: unknown timezone '{fallback_tz_name}'.",
            )
        return parsed.replace(tzinfo=zone).astimezone(timezone.utc), None

    return parsed.astimezone(timezone.utc), None


def _parse_optional_received_at_safe(raw_received: object | None) -> datetime | None:
    if raw_received is None or isinstance(raw_received, bool):
        return None
    if isinstance(raw_received, datetime):
        dt = raw_received
    elif isinstance(raw_received, str):
        text = raw_received.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _coerce_quality_status(raw_quality: str | None) -> tuple[QualityStatus | None, str | None]:
    if raw_quality is None:
        return None, None
    if raw_quality in _VALID_QUALITY_STATUSES:
        return raw_quality, None  # type: ignore[return-value]
    return "invalid", f"Unrecognized source_quality_status {raw_quality!r}; treated as invalid."


class _CandidateEntry:
    __slots__ = (
        "record_index",
        "record",
        "meter_parameter",
        "instant_utc",
        "rank",
        "mapping",
        "series_identity",
    )

    def __init__(
        self,
        *,
        record_index: int,
        record: ProviderRawTelemetryRecord,
        meter_parameter: MeterParameter,
        instant_utc: datetime,
        rank: int,
        mapping: ResolvedMappingInfo,
        series_identity: tuple[str, str, str, SeriesKeyTuple],
    ) -> None:
        self.record_index = record_index
        self.record = record
        self.meter_parameter = meter_parameter
        self.instant_utc = instant_utc
        self.rank = rank
        self.mapping = mapping
        self.series_identity = series_identity


def _classify_sample_outcome(sample: NormalizedTelemetrySample) -> tuple[RecordProcessingStatus, str | None]:
    flags = sample.validation_flags
    if "SOURCE_DATA_TYPE_MISMATCH" in flags:
        return "unsupported_source_data_type", "SOURCE_DATA_TYPE_MISMATCH"
    if "MISSING_RAW_VALUE" in flags:
        return "missing_value", "MISSING_RAW_VALUE"
    return "normalized", ",".join(flags) if flags else None


def _run_step4a_group(
    entries: list[_CandidateEntry],
    *,
    used_fallback: bool,
) -> tuple[list[NormalizedTelemetrySample], dict[int, RecordProcessingOutcome]]:
    """Run Step 4A `normalize_telemetry_batch` for one homogeneous series+mapping group."""
    first = entries[0]
    mp = first.meter_parameter
    mapping = first.mapping

    readings: list[RawTelemetryReading] = []
    extra_notes: dict[int, str] = {}
    received_keys: list[tuple[int, datetime, int]] = []

    for pos, entry in enumerate(entries):
        rec = entry.record
        src_quality, quality_note = _coerce_quality_status(rec.source_quality_status)
        if quality_note is not None:
            extra_notes[entry.record_index] = quality_note

        parsed_received = _parse_optional_received_at_safe(rec.received_at)
        received_keys.append(
            (
                1 if parsed_received is not None else 0,
                parsed_received or datetime.min.replace(tzinfo=timezone.utc),
                pos,
            )
        )
        readings.append(
            RawTelemetryReading(
                timestamp=entry.instant_utc,
                value=rec.raw_value,
                source_quality_status=src_quality,
                received_at=parsed_received,
                raw_unit_code=rec.raw_unit_code,
            )
        )

    samples = normalize_telemetry_batch(
        readings,
        meter_parameter=mp,
        mapping=mapping,
        measurement_parameter=mp.parameter,
        allow_draft=False,
    )
    sample_by_ts: dict[datetime, NormalizedTelemetrySample] = {
        sample.timestamp_utc: sample for sample in samples
    }

    entries_by_ts: dict[datetime, list[tuple[int, _CandidateEntry]]] = defaultdict(list)
    for pos, entry in enumerate(entries):
        entries_by_ts[entry.instant_utc].append((pos, entry))

    outcomes_by_idx: dict[int, RecordProcessingOutcome] = {}
    for ts_utc, ts_entries in entries_by_ts.items():
        sample = sample_by_ts[ts_utc]
        ordered = sorted(
            ts_entries,
            key=lambda pair: received_keys[pair[0]],
        )
        winner_idx = ordered[-1][1].record_index
        winner_status, winner_detail = _classify_sample_outcome(sample)

        for _, entry in ordered:
            rec = entry.record
            note = extra_notes.get(entry.record_index)
            if entry.record_index == winner_idx:
                status = winner_status
                detail = winner_detail
                msg = note
            else:
                status = "deduplicated"
                detail = f"dedup_policy:{mp.dedup_policy}"
                msg = (
                    f"Merged with duplicate observation at {ts_utc.isoformat()} "
                    f"under policy '{mp.dedup_policy}'."
                )
            outcomes_by_idx[entry.record_index] = RecordProcessingOutcome(
                record_index=entry.record_index,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec, mapping),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=ts_utc,
                original_raw_value=rec.raw_value,
                status=status,
                diagnostic_detail=detail,
                diagnostic_message=msg,
                mapping_id=mapping.mapping_id,
                resolved_priority=mapping.priority,
                used_fallback=used_fallback,
                normalized_sample=sample,
            )

    return samples, outcomes_by_idx


def _normalize_selected_rank(
    entries: list[_CandidateEntry],
    *,
    used_fallback: bool,
) -> tuple[list[NormalizedTelemetrySample], dict[int, RecordProcessingOutcome]]:
    """Normalize selected records grouped strictly by `(mp_id, mapping_id, series_identity)`."""
    grouped: dict[
        tuple[int, int, tuple[str, str, str, SeriesKeyTuple]],
        list[_CandidateEntry],
    ] = defaultdict(list)
    for entry in entries:
        key = (
            entry.meter_parameter.id,
            entry.mapping.mapping_id,
            entry.series_identity,
        )
        grouped[key].append(entry)

    all_samples: list[NormalizedTelemetrySample] = []
    all_outcomes: dict[int, RecordProcessingOutcome] = {}

    for group_key in sorted(grouped):
        group_entries = grouped[group_key]
        try:
            group_samples, group_outcomes = _run_step4a_group(
                group_entries,
                used_fallback=used_fallback,
            )
            all_samples.extend(group_samples)
            all_outcomes.update(group_outcomes)
        except TelemetryNormalizationConfigError as exc:
            for entry in group_entries:
                rec = entry.record
                all_outcomes[entry.record_index] = RecordProcessingOutcome(
                    record_index=entry.record_index,
                    meter_parameter_id=entry.meter_parameter.id,
                    source_id=rec.source_id,
                    series_key=_display_series_key(rec, entry.mapping),
                    external_record_id=rec.external_record_id,
                    raw_timestamp=rec.timestamp,
                    timestamp_utc=entry.instant_utc,
                    original_raw_value=rec.raw_value,
                    status="invalid_mapping_configuration",
                    diagnostic_detail="normalization_config_error",
                    diagnostic_message=str(exc),
                    mapping_id=entry.mapping.mapping_id,
                    resolved_priority=entry.mapping.priority,
                    used_fallback=used_fallback,
                )

    return all_samples, all_outcomes


def process_raw_telemetry_batch(
    db: Session,
    records: Sequence[ProviderRawTelemetryRecord],
    *,
    fallback_policy: FallbackPolicy = "on_missing_primary",
    localize_naive_timestamps: bool = False,
    provider_errors: Sequence[ProviderSourceError] = (),
) -> TelemetryBatchProcessingResult:
    """Resolve mappings, select priority/fallback candidates, and normalize a raw batch.

    Guarantees:
    - Batched DB preloading (no N+1 per-record SQL queries).
    - Deterministic processing independent of database row order.
    - Fallback mappings are never treated as simultaneous independent readings.
    - Distinct source series are never merged solely because timestamps match.
    - Invalid/missing/malformed records produce diagnostic outcomes without silently
      discarding valid observations in the rest of the batch.
    """
    if not records:
        return TelemetryBatchProcessingResult(
            total_input_records=0,
            normalized_samples=[],
            record_outcomes=[],
            outcome_counts={},
            provider_errors=list(provider_errors),
        )

    param_ids = {rec.meter_parameter_id for rec in records}
    source_ids = {rec.source_id for rec in records}
    params_by_id = preload_parameters_with_mappings(db, param_ids)
    sources_by_id = preload_telemetry_sources(db, source_ids)

    outcomes_by_idx: dict[int, RecordProcessingOutcome] = {}
    candidates_by_param_ts: dict[tuple[int, datetime], list[_CandidateEntry]] = defaultdict(list)

    for idx, rec in enumerate(records):
        mp = params_by_id.get(rec.meter_parameter_id)
        if mp is None:
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=rec.meter_parameter_id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                original_raw_value=rec.raw_value,
                status="missing_mapping",
                diagnostic_detail="meter_parameter_not_found",
                diagnostic_message=(
                    f"Meter parameter '{rec.meter_parameter_id}' was not found."
                ),
            )
            continue

        src_obj = sources_by_id.get(rec.source_id)
        if src_obj is None:
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                original_raw_value=rec.raw_value,
                status="missing_mapping",
                diagnostic_detail="missing_telemetry_source",
                diagnostic_message=(
                    f"Telemetry source '{rec.source_id}' was not found."
                ),
            )
            continue
        if not src_obj.is_active:
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                original_raw_value=rec.raw_value,
                status="missing_mapping",
                diagnostic_detail="inactive_telemetry_source",
                diagnostic_message=(
                    f"Telemetry source '{rec.source_id}' is inactive."
                ),
            )
            continue

        instant_utc, ts_err = _parse_timestamp_safe(
            rec.timestamp,
            localize_naive_timestamps=localize_naive_timestamps,
            fallback_tz_name=src_obj.default_timezone,
        )
        if instant_utc is None:
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                original_raw_value=rec.raw_value,
                status="malformed_timestamp",
                diagnostic_detail="malformed_timestamp",
                diagnostic_message=ts_err,
            )
            continue

        overall_res = resolve_loaded_parameter_at_instant(
            meter_parameter=mp,
            instant_utc=instant_utc,
            source_id=None,
            preloaded_sources=sources_by_id,
        )
        if overall_res.outcome == "conflicting_mappings":
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=instant_utc,
                original_raw_value=rec.raw_value,
                status="conflicting_mappings",
                diagnostic_detail="conflicting_mappings",
                diagnostic_message=overall_res.diagnostic_message,
            )
            continue
        if overall_res.outcome == "invalid_mapping_configuration":
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=instant_utc,
                original_raw_value=rec.raw_value,
                status="invalid_mapping_configuration",
                diagnostic_detail="invalid_mapping_configuration",
                diagnostic_message=overall_res.diagnostic_message,
            )
            continue
        if overall_res.outcome != "resolved":
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=instant_utc,
                original_raw_value=rec.raw_value,
                status="missing_mapping",
                diagnostic_detail=overall_res.outcome,
                diagnostic_message=overall_res.diagnostic_message,
            )
            continue

        assert overall_res.selected_mapping is not None
        candidate_chain: list[ResolvedMappingInfo] = [
            overall_res.selected_mapping,
            *overall_res.fallback_mappings,
        ]
        source_ranked = [
            (rank, m)
            for rank, m in enumerate(candidate_chain)
            if m.source_id == rec.source_id
        ]
        if not source_ranked:
            scoped_res = resolve_loaded_parameter_at_instant(
                meter_parameter=mp,
                instant_utc=instant_utc,
                source_id=rec.source_id,
                preloaded_sources=sources_by_id,
            )
            mapped_status: RecordProcessingStatus = (
                "conflicting_mappings"
                if scoped_res.outcome == "conflicting_mappings"
                else (
                    "invalid_mapping_configuration"
                    if scoped_res.outcome == "invalid_mapping_configuration"
                    else "missing_mapping"
                )
            )
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=instant_utc,
                original_raw_value=rec.raw_value,
                status=mapped_status,
                diagnostic_detail=scoped_res.outcome,
                diagnostic_message=scoped_res.diagnostic_message,
            )
            continue

        matched_rank: int | None = None
        matched_mapping: ResolvedMappingInfo | None = None
        mismatch_reason: str | None = None
        for rank, candidate_mapping in source_ranked:
            is_match, reason = _mapping_matches_record_series(candidate_mapping, rec)
            if is_match:
                matched_rank = rank
                matched_mapping = candidate_mapping
                break
            mismatch_reason = reason

        if matched_mapping is None or matched_rank is None:
            outcomes_by_idx[idx] = RecordProcessingOutcome(
                record_index=idx,
                meter_parameter_id=mp.id,
                source_id=rec.source_id,
                series_key=_display_series_key(rec),
                external_record_id=rec.external_record_id,
                raw_timestamp=rec.timestamp,
                timestamp_utc=instant_utc,
                original_raw_value=rec.raw_value,
                status="series_mismatch",
                diagnostic_detail="series_mismatch",
                diagnostic_message=mismatch_reason,
            )
            continue

        candidates_by_param_ts[(mp.id, instant_utc)].append(
            _CandidateEntry(
                record_index=idx,
                record=rec,
                meter_parameter=mp,
                instant_utc=instant_utc,
                rank=matched_rank,
                mapping=matched_mapping,
                series_identity=_canonical_series_tags(rec, matched_mapping),
            )
        )

    final_samples: list[NormalizedTelemetrySample] = []

    if fallback_policy == "none":
        active_entries: list[_CandidateEntry] = []
        for (_, ts_utc), ts_entries in sorted(candidates_by_param_ts.items()):
            for entry in ts_entries:
                if entry.rank == 0:
                    active_entries.append(entry)
                else:
                    rec = entry.record
                    outcomes_by_idx[entry.record_index] = RecordProcessingOutcome(
                        record_index=entry.record_index,
                        meter_parameter_id=entry.meter_parameter.id,
                        source_id=rec.source_id,
                        series_key=_display_series_key(rec, entry.mapping),
                        external_record_id=rec.external_record_id,
                        raw_timestamp=rec.timestamp,
                        timestamp_utc=ts_utc,
                        original_raw_value=rec.raw_value,
                        status="suppressed_by_priority",
                        diagnostic_detail="fallback_disabled",
                        diagnostic_message=(
                            "Fallback mapping suppressed because fallback_policy is 'none'."
                        ),
                        mapping_id=entry.mapping.mapping_id,
                        resolved_priority=entry.mapping.priority,
                        used_fallback=False,
                    )
        if active_entries:
            norm_samples, norm_outcomes = _normalize_selected_rank(
                active_entries,
                used_fallback=False,
            )
            final_samples.extend(norm_samples)
            outcomes_by_idx.update(norm_outcomes)

    elif fallback_policy == "on_missing_primary":
        primary_entries: list[_CandidateEntry] = []
        fallback_entries: list[_CandidateEntry] = []
        for (_, ts_utc), ts_entries in sorted(candidates_by_param_ts.items()):
            min_rank = min(e.rank for e in ts_entries)
            for entry in ts_entries:
                if entry.rank == min_rank:
                    if min_rank == 0:
                        primary_entries.append(entry)
                    else:
                        fallback_entries.append(entry)
                else:
                    rec = entry.record
                    outcomes_by_idx[entry.record_index] = RecordProcessingOutcome(
                        record_index=entry.record_index,
                        meter_parameter_id=entry.meter_parameter.id,
                        source_id=rec.source_id,
                        series_key=_display_series_key(rec, entry.mapping),
                        external_record_id=rec.external_record_id,
                        raw_timestamp=rec.timestamp,
                        timestamp_utc=ts_utc,
                        original_raw_value=rec.raw_value,
                        status="suppressed_by_priority",
                        diagnostic_detail="higher_priority_present",
                        diagnostic_message=(
                            f"Suppressed priority-{entry.mapping.priority} mapping because "
                            "a higher-priority mapping supplied observations at this timestamp."
                        ),
                        mapping_id=entry.mapping.mapping_id,
                        resolved_priority=entry.mapping.priority,
                        used_fallback=False,
                    )
        if primary_entries:
            norm_samples, norm_outcomes = _normalize_selected_rank(
                primary_entries,
                used_fallback=False,
            )
            final_samples.extend(norm_samples)
            outcomes_by_idx.update(norm_outcomes)
        if fallback_entries:
            fb_samples, fb_outcomes = _normalize_selected_rank(
                fallback_entries,
                used_fallback=True,
            )
            final_samples.extend(fb_samples)
            outcomes_by_idx.update(fb_outcomes)

    else:
        # fallback_policy == "on_unusable_primary": normalize primary/min-rank first,
        # and only promote the highest-ranked usable fallback when all primary
        # observations at (meter_parameter_id, timestamp_utc) are unusable.
        for (_, ts_utc), ts_entries in sorted(candidates_by_param_ts.items()):
            by_rank: dict[int, list[_CandidateEntry]] = defaultdict(list)
            for entry in ts_entries:
                by_rank[entry.rank].append(entry)
            ordered_ranks = sorted(by_rank)
            first_rank = ordered_ranks[0]

            winning_rank = first_rank
            first_samples, first_outcomes = _normalize_selected_rank(
                by_rank[first_rank],
                used_fallback=(first_rank > 0),
            )
            attempted_outcomes: dict[int, dict[int, RecordProcessingOutcome]] = {
                first_rank: first_outcomes
            }
            best_samples = first_samples
            best_outcomes = first_outcomes

            if not any(s.is_usable_for_official_kpi for s in first_samples):
                for candidate_rank in ordered_ranks[1:]:
                    fb_samples, fb_outcomes = _normalize_selected_rank(
                        by_rank[candidate_rank],
                        used_fallback=True,
                    )
                    attempted_outcomes[candidate_rank] = fb_outcomes
                    if any(s.is_usable_for_official_kpi for s in fb_samples):
                        winning_rank = candidate_rank
                        best_samples = fb_samples
                        best_outcomes = fb_outcomes
                        # Preserve unusable higher-priority attempts as diagnostic outcomes
                        for prev_rank in ordered_ranks:
                            if prev_rank >= candidate_rank:
                                break
                            prev_outcomes = attempted_outcomes.get(prev_rank, {})
                            for suppressed in by_rank[prev_rank]:
                                prev_out = prev_outcomes.get(suppressed.record_index)
                                if prev_out is not None:
                                    outcomes_by_idx[suppressed.record_index] = (
                                        prev_out.model_copy(
                                            update={
                                                "status": "superseded_by_fallback",
                                                "diagnostic_detail": (
                                                    f"superseded_by_priority_{by_rank[candidate_rank][0].mapping.priority}"
                                                ),
                                                "diagnostic_message": (
                                                    "Higher-priority sample was unusable for KPIs "
                                                    "and was superseded by a usable fallback mapping."
                                                ),
                                            }
                                        )
                                    )
                        break

            final_samples.extend(best_samples)
            outcomes_by_idx.update(best_outcomes)

            for rank in ordered_ranks:
                if rank <= winning_rank:
                    continue
                for suppressed in by_rank[rank]:
                    rec = suppressed.record
                    outcomes_by_idx[suppressed.record_index] = RecordProcessingOutcome(
                        record_index=suppressed.record_index,
                        meter_parameter_id=suppressed.meter_parameter.id,
                        source_id=rec.source_id,
                        series_key=_display_series_key(rec, suppressed.mapping),
                        external_record_id=rec.external_record_id,
                        raw_timestamp=rec.timestamp,
                        timestamp_utc=ts_utc,
                        original_raw_value=rec.raw_value,
                        status="suppressed_by_priority",
                        diagnostic_detail="higher_priority_usable",
                        diagnostic_message=(
                            f"Suppressed priority-{suppressed.mapping.priority} mapping because "
                            "a higher-priority mapping already supplied observations."
                        ),
                        mapping_id=suppressed.mapping.mapping_id,
                        resolved_priority=suppressed.mapping.priority,
                        used_fallback=False,
                    )

    final_samples.sort(
        key=lambda s: (
            s.timestamp_utc,
            s.meter_id,
            s.parameter_code,
            s.source_id or "",
            s.mapping_id or 0,
        )
    )
    ordered_outcomes = [outcomes_by_idx[i] for i in range(len(records))]
    outcome_counts: dict[str, int] = defaultdict(int)
    for outcome in ordered_outcomes:
        outcome_counts[outcome.status] += 1

    return TelemetryBatchProcessingResult(
        total_input_records=len(records),
        normalized_samples=final_samples,
        record_outcomes=ordered_outcomes,
        outcome_counts=dict(outcome_counts),
        provider_errors=list(provider_errors),
    )


def fetch_and_process_telemetry_batch(
    db: Session,
    *,
    adapter: TelemetrySourceAdapter,
    request: TelemetryBatchRequest,
    fallback_policy: FallbackPolicy = "on_missing_primary",
    localize_naive_timestamps: bool = False,
) -> TelemetryBatchProcessingResult:
    """Acquire raw telemetry through an adapter protocol and process the batch."""
    return fetch_and_process_telemetry_batches(
        db,
        acquisitions=[(adapter, request)],
        fallback_policy=fallback_policy,
        localize_naive_timestamps=localize_naive_timestamps,
    )


def fetch_and_process_telemetry_batches(
    db: Session,
    *,
    acquisitions: Sequence[tuple[TelemetrySourceAdapter, TelemetryBatchRequest]],
    fallback_policy: FallbackPolicy = "on_missing_primary",
    localize_naive_timestamps: bool = False,
) -> TelemetryBatchProcessingResult:
    """Fetch batches from one or more provider adapters and process them together.

    Allows multi-source fallback coordination across primary and backup sources
    while isolating adapter failures into structured `provider_errors`.
    """
    combined_records: list[ProviderRawTelemetryRecord] = []
    combined_errors: list[ProviderSourceError] = []

    for adapter, request in acquisitions:
        try:
            response = adapter.fetch_telemetry_batch(request)
        except Exception as exc:  # pragma: no cover - defensive adapter isolation
            logger.error(
                "Telemetry adapter failed for source '%s' (%s).",
                request.source_id,
                type(exc).__name__,
            )
            combined_errors.append(
                ProviderSourceError(
                    source_id=request.source_id,
                    error_code="adapter_exception",
                    message=str(exc) or type(exc).__name__,
                    retryable=True,
                )
            )
            continue

        if response.source_id != request.source_id:
            combined_errors.append(
                ProviderSourceError(
                    source_id=request.source_id,
                    error_code="source_id_mismatch",
                    message=(
                        f"Adapter returned source_id '{response.source_id}' for "
                        f"request '{request.source_id}'."
                    ),
                    retryable=False,
                )
            )
            continue

        combined_errors.extend(response.errors)
        combined_records.extend(response.records)

    result = process_raw_telemetry_batch(
        db,
        combined_records,
        fallback_policy=fallback_policy,
        localize_naive_timestamps=localize_naive_timestamps,
        provider_errors=combined_errors,
    )
    if combined_errors and not combined_records:
        counts = dict(result.outcome_counts)
        counts["provider_error"] = len(combined_errors)
        return result.model_copy(update={"outcome_counts": counts})
    if combined_errors:
        counts = dict(result.outcome_counts)
        counts["provider_error"] = counts.get("provider_error", 0) + len(
            combined_errors
        )
        return result.model_copy(update={"outcome_counts": counts})
    return result
