"""Focused tests for the Milestone 4D telemetry persistence service."""

from datetime import datetime, timezone
from decimal import Decimal
import os
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.models import (
    CumulativeRegisterInterval,
    EngineeringUnit,
    MeasurementParameter,
    Meter,
    MeterParameter,
    MeterParameterMapping,
    NormalizedTelemetrySample as NormalizedSampleModel,
    Plant,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.schemas.telemetry_csv_replay import CsvQuarantinedRecord
from app.schemas.telemetry_ingestion import (
    ProviderRawTelemetryRecord,
    ProviderSourceError,
)
from app.schemas.telemetry_persistence import TelemetryJobMetadata
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import (
    TelemetryPersistenceDatabaseError,
    TelemetryPersistenceNotFoundError,
    create_ingestion_job,
    lock_meter_parameters_for_update,
    persist_pipeline_batch_in_transaction,
    persist_telemetry_batch,
    persist_telemetry_batches,
)


def _sqlite_fk_engine() -> Engine:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def _seed_persistence_fixture(
    db: Session,
) -> dict[str, object]:
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    pf_u = EngineeringUnit(
        unit_code="unitless",
        display_symbol="PF",
        quantity_type="dimensionless",
    )
    ap = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        min_valid_value=None,
        max_valid_value=None,
    )
    pf = MeasurementParameter(
        parameter_code="power_factor",
        display_name="Power Factor",
        utility_type="electricity",
        default_unit_code="unitless",
        value_semantics="instantaneous",
        min_valid_value=Decimal("-1"),
        max_valid_value=Decimal("1"),
    )
    plant = Plant(plant_id="2011", plant_code="2011", plant_name="Plant 2011")
    src_primary = TelemetrySource(
        source_id="SRC-PRIMARY",
        source_name="Primary Source",
        source_type="manual",
        default_timezone="UTC",
    )
    src_backup = TelemetrySource(
        source_id="SRC-BACKUP",
        source_name="Backup Source",
        source_type="manual",
        default_timezone="UTC",
    )
    db.add_all([kw, pf_u, ap, pf, plant, src_primary, src_backup])
    db.flush()

    m16 = Meter(
        meter_id="16",
        meter_name="WBL_1_Coil_Feed_Line",
        utility_type="electricity",
        scope_type="plant",
        plant_id="2011",
        include_in_plant_total=False,
    )
    m2 = Meter(
        meter_id="2",
        meter_name="Plant_SSC_1",
        utility_type="electricity",
        scope_type="plant",
        plant_id="2011",
        include_in_plant_total=False,
    )
    db.add_all([m16, m2])
    db.flush()

    mp_ap_16 = MeterParameter(
        meter_id="16",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
    )
    mp_pf_16 = MeterParameter(
        meter_id="16",
        parameter_code="power_factor",
        target_unit_code="unitless",
        reading_mode="instantaneous",
        dedup_policy="flag_conflict",
    )
    mp_ap_2 = MeterParameter(
        meter_id="2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
    )
    db.add_all([mp_ap_16, mp_pf_16, mp_ap_2])
    db.flush()

    map_ap_16_p1 = MeterParameterMapping(
        meter_parameter_id=mp_ap_16.id,
        source_id="SRC-PRIMARY",
        priority=1,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        source_unit_code="kW",
        mapping_status="verified",
    )
    map_ap_16_p2 = MeterParameterMapping(
        meter_parameter_id=mp_ap_16.id,
        source_id="SRC-BACKUP",
        priority=2,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        source_unit_code="kW",
        mapping_status="verified",
    )
    map_pf_16_p1 = MeterParameterMapping(
        meter_parameter_id=mp_pf_16.id,
        source_id="SRC-PRIMARY",
        priority=1,
        source_measurement="ENERGY_DATA/2011",
        source_field="PowerFactorAVG",
        source_unit_code="unitless",
        mapping_status="verified",
    )
    map_ap_2_p1 = MeterParameterMapping(
        meter_parameter_id=mp_ap_2.id,
        source_id="SRC-PRIMARY",
        priority=1,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        source_unit_code="kW",
        mapping_status="verified",
    )
    db.add_all([map_ap_16_p1, map_ap_16_p2, map_pf_16_p1, map_ap_2_p1])
    db.commit()

    return {
        "mp_ap_16": mp_ap_16,
        "mp_pf_16": mp_pf_16,
        "mp_ap_2": mp_ap_2,
        "map_ap_16_p1": map_ap_16_p1,
        "map_ap_16_p2": map_ap_16_p2,
        "map_pf_16_p1": map_pf_16_p1,
        "map_ap_2_p1": map_ap_2_p1,
    }


def test_job_lifecycle_valid_signed_persistence_and_no_cumulative_writes() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            ts1 = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
            ts2 = datetime(2026, 12, 20, 16, 0, 0, tzinfo=timezone.utc)

            raw_records = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts1,
                    raw_value="-0.0329",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                    source_tags={"plantId": "2011", "meterId": "16"},
                    external_record_id="line:10",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts2,
                    raw_value="12.5000",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                    external_record_id="line:11",
                ),
            ]
            processed = process_raw_telemetry_batch(db, raw_records)
            res = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(
                    source_id="SRC-PRIMARY",
                    plant_id="2011",
                    job_type="manual_batch",
                    source_reference="synthetic-batch-1",
                ),
                processing_result=processed,
                raw_records=raw_records,
            )

            assert res.status == "completed"
            assert res.completed_at_utc is not None
            assert res.counts.accepted_count == 2
            assert res.counts.observations_inserted == 2
            assert res.counts.canonical_inserted == 2
            assert res.counts.rejected_count == 0
            assert res.counts.conflict_count == 0

            obs_rows = db.execute(
                select(TelemetrySourceObservation).order_by(TelemetrySourceObservation.timestamp_utc)
            ).scalars().all()
            assert len(obs_rows) == 2
            assert obs_rows[0].raw_value == Decimal("-0.0329")
            assert obs_rows[0].raw_value_text == "-0.0329"
            assert obs_rows[0].source_tags == {"plantId": "2011", "meterId": "16"}
            assert obs_rows[0].resolution_status == "selected"
            assert len(obs_rows[0].observation_fingerprint) == 64

            samples = db.execute(
                select(NormalizedSampleModel).order_by(NormalizedSampleModel.timestamp_utc)
            ).scalars().all()
            assert len(samples) == 2
            # Negative active power preserved verbatim without extra CT/PT scaling.
            assert samples[0].raw_value == Decimal("-0.0329")
            assert samples[0].normalized_value == Decimal("-0.0329")
            assert samples[0].quality_status == "valid"
            assert samples[0].is_usable_for_official_kpi is True
            assert samples[0].winning_observation_id == obs_rows[0].id
            assert samples[0].last_job_id == res.job_id

            # Cumulative register table remains strictly untouched in 4D.
            assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []
    finally:
        engine.dispose()


def test_job_creation_rejects_unknown_source_or_plant() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            _seed_persistence_fixture(db)
            with pytest.raises(TelemetryPersistenceNotFoundError):
                persist_telemetry_batch(
                    db,
                    metadata=TelemetryJobMetadata(source_id="SRC-MISSING", plant_id="2011"),
                    processing_result=process_raw_telemetry_batch(db, []),
                )
            assert db.execute(select(TelemetryIngestionJob)).scalars().all() == []
    finally:
        engine.dispose()


def test_quarantine_persistence_deduplication_and_partial_error_job_status() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            ts = datetime(2026, 12, 20, 17, 0, 0, tzinfo=timezone.utc)

            raw_records = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="5.5",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=999999,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="1.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="UnknownField",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp="not-a-timestamp",
                    raw_value="2.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
            ]
            csv_quarantined = [
                CsvQuarantinedRecord(
                    csv_line_number=42,
                    row_index=40,
                    source_file="plant_export.csv",
                    raw_timestamp="2026-12-20T17:00:00Z",
                    timestamp_utc=ts,
                    measurement="ENERGY_DATA/2011",
                    csv_meter_id="1",
                    csv_meter_name="WBL_1_Coil_Feed_Line",
                    field="ActivePowerAVG",
                    raw_value="1.23",
                    other_tags_json="{}",
                    reason="conflicting_meter_identity",
                    detail="Source meterId=1 conflicts with confirmed meterId=16.",
                ),
            ]

            processed = process_raw_telemetry_batch(db, raw_records)
            res1 = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011", job_type="csv_replay"),
                processing_result=processed,
                quarantined_records=csv_quarantined,
                raw_records=raw_records,
            )
            assert res1.status == "completed_with_errors"
            assert res1.counts.accepted_count == 1
            assert res1.counts.quarantined_inserted == 3

            # Replay exact same quarantine records -> deduplicated and occurrence_count == 2
            res2 = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011", job_type="csv_replay"),
                processing_result=processed,
                quarantined_records=csv_quarantined,
                raw_records=raw_records,
            )
            assert res2.counts.observations_deduplicated == 1
            assert res2.counts.quarantined_inserted == 0
            assert res2.counts.quarantined_deduplicated == 3

            q_rows = db.execute(select(QuarantinedTelemetryRecord)).scalars().all()
            assert len(q_rows) == 3
            assert all(q.occurrence_count == 2 for q in q_rows)
            assert all(q.last_seen_job_id == res2.job_id for q in q_rows)
            identity_q = [q for q in q_rows if q.reason_code == "conflicting_meter_identity"][0]
            assert identity_q.resolution_status == "pending_engineering_review"
            assert identity_q.source_meter_id == "1"
            assert identity_q.source_meter_name == "WBL_1_Coil_Feed_Line"
    finally:
        engine.dispose()


def test_valid_supersession_higher_and_lower_priority() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            ts1 = datetime(2026, 12, 20, 18, 0, 0, tzinfo=timezone.utc)
            ts2 = datetime(2026, 12, 20, 19, 0, 0, tzinfo=timezone.utc)

            # 1) Backup (priority 2) arrives first at ts1 -> selected provisionally; Primary (priority 1) arrives at ts2.
            batch1_recs = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-BACKUP",
                    timestamp=ts1,
                    raw_value="20.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts2,
                    raw_value="30.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, batch1_recs),
                raw_records=batch1_recs,
            )

            # 2) Primary (priority 1) supersedes Backup at ts1; Backup (priority 2) arrives after Primary at ts2.
            batch2_recs = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts1,
                    raw_value="21.5",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-BACKUP",
                    timestamp=ts2,
                    raw_value="29.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                ),
            ]
            res2 = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, batch2_recs),
                raw_records=batch2_recs,
            )
            assert res2.counts.superseded_count == 2
            assert res2.counts.conflict_count == 0
            assert db.execute(select(QuarantinedTelemetryRecord)).scalars().all() == []

            sample_ts1 = db.execute(
                select(NormalizedSampleModel).where(
                    NormalizedSampleModel.meter_parameter_id == mp_ap_16.id,
                    NormalizedSampleModel.timestamp_utc == ts1,
                )
            ).scalar_one()
            assert sample_ts1.normalized_value == Decimal("21.5")
            assert sample_ts1.source_id == "SRC-PRIMARY"
            assert sample_ts1.is_conflicted is False
            assert sample_ts1.is_usable_for_official_kpi is True

            sample_ts2 = db.execute(
                select(NormalizedSampleModel).where(
                    NormalizedSampleModel.meter_parameter_id == mp_ap_16.id,
                    NormalizedSampleModel.timestamp_utc == ts2,
                )
            ).scalar_one()
            assert sample_ts2.normalized_value == Decimal("30.0")
            assert sample_ts2.source_id == "SRC-PRIMARY"

            # All 4 observations preserved; superseded observations link to their winners.
            obs_ts1 = db.execute(
                select(TelemetrySourceObservation).where(TelemetrySourceObservation.timestamp_utc == ts1)
            ).scalars().all()
            assert len(obs_ts1) == 2
            sup_ts1 = [o for o in obs_ts1 if o.source_id == "SRC-BACKUP"][0]
            win_ts1 = [o for o in obs_ts1 if o.source_id == "SRC-PRIMARY"][0]
            assert sup_ts1.resolution_status == "superseded_by_priority"
            assert sup_ts1.superseded_by_observation_id == win_ts1.id
    finally:
        engine.dispose()


def test_equal_priority_conflict_handling_excludes_from_kpi() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            ts = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone.utc)

            # First valid observation at priority 1
            rec1 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="45.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                    external_record_id="msg-a",
                )
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, rec1),
                raw_records=rec1,
            )

            # Second observation at equal priority 1 with different value -> conflict!
            rec2 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="52.5",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                    external_record_id="msg-b",
                )
            ]
            res2 = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, rec2),
                raw_records=rec2,
            )
            assert res2.status == "completed_with_errors"
            assert res2.counts.conflict_count == 1
            assert res2.counts.canonical_conflicted == 1

            obs_all = db.execute(select(TelemetrySourceObservation)).scalars().all()
            assert len(obs_all) == 2
            assert all(o.resolution_status == "value_conflict" for o in obs_all)

            canon = db.execute(select(NormalizedSampleModel)).scalar_one()
            assert canon.is_conflicted is True
            assert canon.resolution_status == "conflicted"
            assert canon.is_usable_for_official_kpi is False
            assert "VALUE_CONFLICT" in canon.validation_flags

            q_conflict = db.execute(select(QuarantinedTelemetryRecord)).scalar_one()
            assert q_conflict.reason_code == "value_conflict"
            assert q_conflict.resolution_status == "open_conflict"

            # Also verify within-batch flag_conflict produces conflicted canonical + open_conflict quarantine.
            mp_pf_16: MeterParameter = fx["mp_pf_16"]  # type: ignore[assignment]
            ts_batch = datetime(2026, 12, 20, 20, 30, 0, tzinfo=timezone.utc)
            in_batch_conflict = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_pf_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts_batch,
                    raw_value="0.91",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="PowerFactorAVG",
                    external_record_id="pf-1",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_pf_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts_batch,
                    raw_value="0.82",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="PowerFactorAVG",
                    external_record_id="pf-2",
                ),
            ]
            res_pf = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, in_batch_conflict),
                raw_records=in_batch_conflict,
            )
            assert res_pf.status == "completed_with_errors"
            assert res_pf.counts.conflict_count == 2
            pf_canon = db.execute(
                select(NormalizedSampleModel).where(
                    NormalizedSampleModel.meter_parameter_id == mp_pf_16.id,
                    NormalizedSampleModel.timestamp_utc == ts_batch,
                )
            ).scalar_one()
            assert pf_canon.is_conflicted is True
            assert pf_canon.is_usable_for_official_kpi is False
            assert "DUPLICATE_TIMESTAMP_CONFLICT" in pf_canon.validation_flags
            assert "VALUE_CONFLICT" in pf_canon.validation_flags
    finally:
        engine.dispose()


def test_invalid_observation_never_replaces_valid_canonical_sample() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_pf_16: MeterParameter = fx["mp_pf_16"]  # type: ignore[assignment]
            ts = datetime(2026, 12, 20, 21, 0, 0, tzinfo=timezone.utc)

            valid_rec = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_pf_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="0.98",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="PowerFactorAVG",
                )
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, valid_rec),
                raw_records=valid_rec,
            )

            # Out-of-range Power Factor 1.85 (> max 1.0) produces quality_status='invalid'
            invalid_rec = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_pf_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="1.85",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="PowerFactorAVG",
                )
            ]
            res2 = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, invalid_rec),
                raw_records=invalid_rec,
            )
            assert res2.counts.rejected_count == 1
            assert res2.counts.canonical_updated == 0

            canon = db.execute(select(NormalizedSampleModel)).scalar_one()
            assert canon.normalized_value == Decimal("0.98")
            assert canon.quality_status == "valid"
            assert canon.is_usable_for_official_kpi is True

            obs_invalid = db.execute(
                select(TelemetrySourceObservation).where(
                    TelemetrySourceObservation.resolution_status == "rejected_invalid"
                )
            ).scalar_one()
            assert obs_invalid.raw_value == Decimal("1.85")
            assert obs_invalid.superseded_by_observation_id == canon.winning_observation_id
    finally:
        engine.dispose()


def test_transaction_rollback_and_sorted_parameter_locking_order() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            mp_pf_16: MeterParameter = fx["mp_pf_16"]  # type: ignore[assignment]
            mp_ap_2: MeterParameter = fx["mp_ap_2"]  # type: ignore[assignment]

            # 1) Sorted locking returns ascending meter_parameter_ids regardless of input order.
            captured_sql: list[str] = []

            @event.listens_for(engine, "before_cursor_execute")
            def capture_sql(_conn, _cursor, statement, parameters, _context, _executemany):
                if "FROM meter_parameters" in statement and "ORDER BY" in statement:
                    captured_sql.append(statement)

            locked = lock_meter_parameters_for_update(
                db, [mp_ap_2.id, mp_ap_16.id, mp_pf_16.id, mp_ap_16.id]
            )
            assert list(locked.keys()) == sorted([mp_ap_16.id, mp_pf_16.id, mp_ap_2.id])
            assert any("ORDER BY meter_parameters.id ASC" in sql for sql in captured_sql)
            db.rollback()

            # 2) Caller-owned helper does not commit; rollback leaves 0 persisted rows.
            ts = datetime(2026, 12, 20, 22, 0, 0, tzinfo=timezone.utc)
            recs = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="9.9",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                )
            ]
            job = create_ingestion_job(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
            )
            counts, _ = persist_pipeline_batch_in_transaction(
                db,
                job=job,
                processing_result=process_raw_telemetry_batch(db, recs),
                raw_records=recs,
            )
            assert counts.canonical_inserted == 1
            db.rollback()

            assert db.execute(select(TelemetryIngestionJob)).scalars().all() == []
            assert db.execute(select(TelemetrySourceObservation)).scalars().all() == []
            assert db.execute(select(NormalizedSampleModel)).scalars().all() == []

            # 3) Mid-batch error in persist_telemetry_batch rolls back all observations/samples
            # while recording failed job status safely.
            processed = process_raw_telemetry_batch(db, recs)
            with patch(
                "app.services.telemetry_persistence.finalize_ingestion_job",
                side_effect=RuntimeError("simulated mid-transaction failure"),
            ):
                with pytest.raises(RuntimeError, match="simulated mid-transaction failure"):
                    persist_telemetry_batch(
                        db,
                        metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                        processing_result=processed,
                        raw_records=recs,
                    )

            assert db.execute(select(TelemetrySourceObservation)).scalars().all() == []
            assert db.execute(select(NormalizedSampleModel)).scalars().all() == []
            failed_job = db.execute(select(TelemetryIngestionJob)).scalar_one()
            assert failed_job.status == "failed"
            assert failed_job.completed_at_utc is not None
    finally:
        engine.dispose()


class _FakePgOrigError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(f"PG error {sqlstate}")
        self.sqlstate = sqlstate


def test_bounded_retry_on_postgres_deadlock_and_no_retry_on_other_errors() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            ts = datetime(2026, 12, 20, 23, 0, 0, tzinfo=timezone.utc)
            recs = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts,
                    raw_value="7.25",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                )
            ]
            processed = process_raw_telemetry_batch(db, recs)

            # 1) Transient 40P01 deadlock twice, then succeeds on 3rd attempt (retry_attempts=2)
            from app.services import telemetry_persistence as tp_mod

            real_finalize = tp_mod.finalize_ingestion_job
            attempts = 0
            sleeps: list[float] = []

            def flaky_deadlock(*args, **kwargs):
                nonlocal attempts
                if attempts < 2:
                    attempts += 1
                    raise OperationalError("COMMIT", {}, _FakePgOrigError("40P01"))
                return real_finalize(*args, **kwargs)

            with patch.object(tp_mod, "finalize_ingestion_job", side_effect=flaky_deadlock):
                res = persist_telemetry_batch(
                    db,
                    metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                    processing_result=processed,
                    raw_records=recs,
                    max_retries=3,
                    backoff_base_seconds=0.0,
                    sleep_fn=sleeps.append,
                )
            assert res.status == "completed"
            assert res.retry_attempts == 2
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 1

            # 2) Exhausting retries on 40001 serialization_failure raises TelemetryPersistenceDatabaseError.
            ser_calls = 0

            def persistent_serialization_error(*args, **kwargs):
                nonlocal ser_calls
                ser_calls += 1
                raise OperationalError("COMMIT", {}, _FakePgOrigError("40001"))

            with patch.object(
                tp_mod, "finalize_ingestion_job", side_effect=persistent_serialization_error
            ):
                with pytest.raises(TelemetryPersistenceDatabaseError):
                    persist_telemetry_batch(
                        db,
                        metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                        processing_result=processed,
                        raw_records=recs,
                        max_retries=2,
                        backoff_base_seconds=0.0,
                        sleep_fn=sleeps.append,
                    )
            assert ser_calls == 3  # initial attempt + 2 retries

            # 3) Unrelated SQLSTATE (e.g. 08006 connection exception) MUST NOT retry.
            unretried_calls = 0

            def non_retryable(*args, **kwargs):
                nonlocal unretried_calls
                unretried_calls += 1
                raise DBAPIError("COMMIT", {}, _FakePgOrigError("08006"))

            with patch.object(tp_mod, "finalize_ingestion_job", side_effect=non_retryable):
                with pytest.raises(TelemetryPersistenceDatabaseError):
                    persist_telemetry_batch(
                        db,
                        metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                        processing_result=processed,
                        raw_records=recs,
                        max_retries=3,
                        backoff_base_seconds=0.0,
                        sleep_fn=sleeps.append,
                    )
            assert unretried_calls == 1
    finally:
        engine.dispose()


def test_idempotent_multi_batch_and_repeated_submission() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
            fx = _seed_persistence_fixture(db)
            mp_ap_16: MeterParameter = fx["mp_ap_16"]  # type: ignore[assignment]
            mp_ap_2: MeterParameter = fx["mp_ap_2"]  # type: ignore[assignment]
            ts1 = datetime(2026, 12, 21, 0, 0, 0, tzinfo=timezone.utc)
            ts2 = datetime(2026, 12, 21, 1, 0, 0, tzinfo=timezone.utc)

            b1 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_16.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts1,
                    raw_value="10.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                )
            ]
            b2 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_ap_2.id,
                    source_id="SRC-PRIMARY",
                    timestamp=ts2,
                    raw_value="20.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="ActivePowerAVG",
                )
            ]
            p1 = process_raw_telemetry_batch(db, b1)
            p2 = process_raw_telemetry_batch(
                db,
                b2,
                provider_errors=[
                    ProviderSourceError(
                        source_id="SRC-PRIMARY",
                        error_code="partial_timeout",
                        message="Transient partial note",
                    )
                ],
            )

            res_first = persist_telemetry_batches(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                batches=[(p1, (), b1), (p2, (), b2)],
            )
            assert res_first.status == "completed_with_errors"
            assert res_first.counts.canonical_inserted == 2
            assert res_first.counts.accepted_count == 2

            # Repeat identical submission -> 0 new observations or canonical rows.
            res_second = persist_telemetry_batches(
                db,
                metadata=TelemetryJobMetadata(source_id="SRC-PRIMARY", plant_id="2011"),
                batches=[(p1, (), b1), (p2, (), b2)],
            )
            assert res_second.counts.observations_inserted == 0
            assert res_second.counts.observations_deduplicated == 2
            assert res_second.counts.canonical_inserted == 0
            assert res_second.counts.canonical_updated == 0
            assert len(db.execute(select(NormalizedSampleModel)).scalars().all()) == 2
            assert all(
                o.occurrence_count == 2
                for o in db.execute(select(TelemetrySourceObservation)).scalars().all()
            )
            assert db.execute(select(CumulativeRegisterInterval)).scalars().all() == []
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="PostgreSQL row-locking concurrency test requires an isolated TEST_POSTGRES_URL database.",
)
def test_postgresql_for_update_locking_sql_when_configured() -> None:
    from sqlalchemy import create_engine as pg_create_engine

    pg_engine = pg_create_engine(os.environ["TEST_POSTGRES_URL"])
    try:
        with Session(bind=pg_engine) as db:
            locked = lock_meter_parameters_for_update(db, [20, 10])
            assert list(locked.keys()) == sorted(locked.keys())
            db.rollback()
    finally:
        pg_engine.dispose()
