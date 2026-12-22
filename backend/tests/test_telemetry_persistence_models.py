"""Schema, constraint, fingerprint, and conflict-handling tests for telemetry persistence models."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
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
    NormalizedTelemetrySample,
    Plant,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.models.telemetry_persistence import (
    compute_observation_fingerprint,
    compute_quarantine_fingerprint,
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


def _seed_master_data(db: Session) -> tuple[MeterParameter, MeterParameterMapping, TelemetrySource]:
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    kwh = EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy")
    db.add_all([kw, kwh])
    db.flush()

    ap = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        min_valid_value=None,
        max_valid_value=None,
    )
    ec = MeasurementParameter(
        parameter_code="energy_consumption",
        display_name="Energy",
        utility_type="electricity",
        default_unit_code="kWh",
        value_semantics="cumulative_register",
    )
    plant = Plant(plant_id="2011", plant_code="2011", plant_name="Plant 2011")
    src = TelemetrySource(
        source_id="SRC-TEST",
        source_name="Test Source",
        source_type="manual",
        influx_bucket="NMPL_COMPLEX_EMS",
    )
    db.add_all([ap, ec, plant, src])
    db.flush()

    meter = Meter(
        meter_id="16",
        meter_name="WBL_1_Coil_Feed_Line",
        utility_type="electricity",
        scope_type="area",
        plant_id="2011",
        include_in_plant_total=False,
    )
    db.add(meter)
    db.flush()

    mp = MeterParameter(
        meter_id="16",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
    )
    db.add(mp)
    db.flush()

    mapping = MeterParameterMapping(
        meter_parameter_id=mp.id,
        source_id="SRC-TEST",
        priority=1,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        source_unit_code="kW",
        mapping_status="verified",
    )
    db.add(mapping)
    db.commit()
    return mp, mapping, src


def test_deterministic_fingerprints() -> None:
    ts = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
    fp1 = compute_observation_fingerprint(
        source_id="SRC-1",
        meter_id="16",
        meter_parameter_id=11,
        mapping_id=11,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        timestamp_utc=ts,
        source_timestamp_raw="2026-12-20T15:00:00Z",
        raw_value_text="-0.0329",
        source_tags={"plantId": "2011", "companyId": "JBMGroup"},
    )
    fp2 = compute_observation_fingerprint(
        source_id="SRC-1",
        meter_id="16",
        meter_parameter_id=11,
        mapping_id=11,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        timestamp_utc=ts,
        source_timestamp_raw="2026-12-20T15:00:00Z",
        raw_value_text="-0.0329",
        source_tags={"companyId": "JBMGroup", "plantId": "2011"},
    )
    fp_diff = compute_observation_fingerprint(
        source_id="SRC-1",
        meter_id="16",
        meter_parameter_id=11,
        mapping_id=11,
        source_measurement="ENERGY_DATA/2011",
        source_field="ActivePowerAVG",
        timestamp_utc=ts,
        source_timestamp_raw="2026-12-20T15:00:00Z",
        raw_value_text="0.0",
        source_tags={"companyId": "JBMGroup", "plantId": "2011"},
    )
    assert len(fp1) == 64
    assert fp1 == fp2
    assert fp1 != fp_diff

    qfp1 = compute_quarantine_fingerprint(
        source_id="SRC-1",
        reason_code="conflicting_meter_identity",
        source_measurement="ENERGY_DATA/2011",
        source_meter_id="1",
        source_meter_name="WBL_1_Coil_Feed_Line",
        source_field="MDI",
        timestamp_utc=ts,
        source_timestamp_raw="2026-12-20T15:00:00Z",
        raw_value_text="240301.7969",
    )
    assert len(qfp1) == 64


def test_observation_canonical_conflict_quarantine_and_restrict_fks() -> None:
    engine = _sqlite_fk_engine()
    try:
        insp = inspect(engine)
        for tbl in (
            "telemetry_ingestion_jobs",
            "telemetry_source_observations",
            "normalized_telemetry_samples",
            "cumulative_register_intervals",
            "quarantined_telemetry_records",
        ):
            assert insp.has_table(tbl)

        with Session(bind=engine) as db:
            mp, mapping, src = _seed_master_data(db)
            job = TelemetryIngestionJob(
                source_id=src.source_id,
                plant_id="2011",
                job_type="csv_replay",
                ingestion_mode="persist",
                status="running",
            )
            db.add(job)
            db.flush()

            ts = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
            fp_neg = compute_observation_fingerprint(
                source_id=src.source_id,
                meter_id="16",
                meter_parameter_id=mp.id,
                mapping_id=mapping.id,
                source_measurement="ENERGY_DATA/2011",
                source_field="ActivePowerAVG",
                timestamp_utc=ts,
                source_timestamp_raw="2026-12-20T15:00:00Z",
                raw_value_text="-0.0329",
            )
            obs1 = TelemetrySourceObservation(
                ingestion_job_id=job.id,
                last_seen_job_id=job.id,
                source_id=src.source_id,
                meter_id="16",
                meter_parameter_id=mp.id,
                mapping_id=mapping.id,
                mapping_priority=1,
                source_measurement="ENERGY_DATA/2011",
                source_field="ActivePowerAVG",
                timestamp_utc=ts,
                raw_value=Decimal("-0.0329"),
                raw_value_text="-0.0329",
                raw_unit_code="kW",
                observation_fingerprint=fp_neg,
                resolution_status="selected",
            )
            db.add(obs1)
            db.commit()

            # Fingerprint uniqueness prevents duplicate identical observation rows.
            db.add(
                TelemetrySourceObservation(
                    ingestion_job_id=job.id,
                    last_seen_job_id=job.id,
                    source_id=src.source_id,
                    meter_id="16",
                    meter_parameter_id=mp.id,
                    mapping_id=mapping.id,
                    source_field="ActivePowerAVG",
                    timestamp_utc=ts,
                    observation_fingerprint=fp_neg,
                    resolution_status="selected",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Re-fetch after rollback and test signed canonical sample + conflict guard.
            obs1 = db.query(TelemetrySourceObservation).one()
            sample = NormalizedTelemetrySample(
                meter_parameter_id=mp.id,
                timestamp_utc=ts,
                raw_value=Decimal("-0.0329"),
                raw_unit_code="kW",
                normalized_value=Decimal("-0.0329"),
                target_unit_code="kW",
                winning_observation_id=obs1.id,
                source_id=src.source_id,
                mapping_id=mapping.id,
                last_job_id=job.id,
                quality_status="valid",
                resolution_status="canonical_selected",
                is_conflicted=False,
                is_usable_for_official_kpi=True,
                validation_flags=[],
            )
            db.add(sample)
            db.commit()
            assert sample.normalized_value == Decimal("-0.0329")

            # Conflicted canonical timestamp cannot mark is_usable_for_official_kpi=True.
            db.add(
                NormalizedTelemetrySample(
                    meter_parameter_id=mp.id,
                    timestamp_utc=datetime(2026, 12, 20, 16, 0, 0, tzinfo=timezone.utc),
                    normalized_value=Decimal("10.0"),
                    target_unit_code="kW",
                    winning_observation_id=obs1.id,
                    source_id=src.source_id,
                    last_job_id=job.id,
                    quality_status="valid",
                    resolution_status="conflicted",
                    is_conflicted=True,
                    is_usable_for_official_kpi=True,
                    validation_flags=["VALUE_CONFLICT"],
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Quarantine nullable meter_id/meter_parameter_id supports identity conflicts & fingerprint uniqueness.
            qfp = compute_quarantine_fingerprint(
                source_id=src.source_id,
                reason_code="conflicting_meter_identity",
                source_measurement="ENERGY_DATA/2011",
                source_meter_id="1",
                source_meter_name="WBL_1_Coil_Feed_Line",
                source_field="MDI",
                timestamp_utc=ts,
                source_timestamp_raw="2026-12-20T15:00:00Z",
                raw_value_text="240301.7969",
            )
            q_rec = QuarantinedTelemetryRecord(
                ingestion_job_id=job.id,
                last_seen_job_id=job.id,
                source_id=src.source_id,
                meter_id=None,
                meter_parameter_id=None,
                source_measurement="ENERGY_DATA/2011",
                source_meter_id="1",
                source_meter_name="WBL_1_Coil_Feed_Line",
                source_field="MDI",
                timestamp_utc=ts,
                raw_value_text="240301.7969",
                reason_code="conflicting_meter_identity",
                diagnostic_detail="Identity mismatch quarantined.",
                quarantine_fingerprint=qfp,
                resolution_status="pending_engineering_review",
            )
            db.add(q_rec)
            db.commit()

            # Cumulative interval check constraint rejects negative delta.
            db.add(
                CumulativeRegisterInterval(
                    meter_parameter_id=mp.id,
                    interval_start_utc=ts,
                    interval_end_utc=datetime(2026, 12, 20, 16, 0, 0, tzinfo=timezone.utc),
                    previous_value=Decimal("100"),
                    current_value=Decimal("90"),
                    consumption_delta=Decimal("-10"),
                    unit_code="kWh",
                    calculation_status="unresolved",
                    diagnostic_code="NEGATIVE_DELTA_UNRESOLVED",
                    reason="Cannot be negative.",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # ON DELETE RESTRICT prevents deleting TelemetrySourceObservation referenced by canonical sample.
            obs1 = db.query(TelemetrySourceObservation).one()
            db.delete(obs1)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()
