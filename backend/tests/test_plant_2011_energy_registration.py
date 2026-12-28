"""Tests for idempotent Plant 2011 cumulative energy master-data registration (Step B)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database.base import Base
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import MeterParameterCreate, MeterParameterMappingCreate
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.cumulative_register import compute_meter_parameter_cumulative_consumption
from app.services.master_data_common import MasterDataValidationError
from app.services.meters import create_meter_parameter, create_meter_parameter_mapping
from scripts.register_plant_2011_energy_parameters import (
    APPROVED_ENERGY_METER_IDS_SORTED,
    APPROVED_ENERGY_METER_NAMES,
    ENERGY_PARAMETER_CODE,
    register_plant_2011_energy_parameters,
)
from scripts.run_plant_2011_historical_ingestion import WAVE1_METER_NAMES
from scripts.seed_reference_catalogs import seed_reference_catalogs


def _sqlite_fk_engine() -> Engine:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine


def _seed_plant2011_wave1_baseline(db: Session) -> None:
    seed_reference_catalogs(db)
    db.add(
        Plant(
            plant_id="2011",
            plant_name="Plant 2011",
            timezone="Asia/Kolkata",
            is_active=True,
        )
    )
    db.add(
        TelemetrySource(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_name="Plant 2011 Historical InfluxDB Simulator",
            source_type="manual",
            default_timezone="UTC",
            is_active=True,
        )
    )
    for meter_id, meter_name in sorted(WAVE1_METER_NAMES.items(), key=lambda item: int(item[0])):
        db.add(
            Meter(
                meter_id=meter_id,
                plant_id="2011",
                meter_name=meter_name,
                utility_type="electricity",
                scope_type="area",
                include_in_plant_total=False,
                parent_meter_id=None,
                is_active=True,
            )
        )
    db.commit()

    # Seed an existing electricity parameter (active_power) on Meter 2 & Meter 22
    # to confirm existing registrations remain untouched.
    for mid in ("2", "22"):
        mp = create_meter_parameter(
            db,
            meter_id=mid,
            payload=MeterParameterCreate(
                parameter_code="active_power",
                target_unit_code="kW",
                reading_mode="instantaneous",
                reset_policy="flag_unavailable",
                dedup_policy="latest_wins",
            ),
        )
        create_meter_parameter_mapping(
            db,
            meter_id=mid,
            meter_parameter_id=mp.id,
            payload=MeterParameterMappingCreate(
                source_id="SRC-PLANT2011-INFLUX-HIST",
                source_measurement="ENERGY_DATA/2011",
                source_field="ActivePowerAVG",
                source_tag_filters={"companyId": "JBMGroup", "plantId": "2011"},
                source_data_type="float",
                source_unit_code="kW",
                mapping_status="verified",
            ),
        )


def test_register_energy_parameters_dry_run_apply_and_idempotency() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_wave1_baseline(db)

            # Dry-run creates nothing in DB
            dry_summary = register_plant_2011_energy_parameters(
                db,
                dry_run=True,
                expected_db_name=None,
            )
            assert dry_summary.approved_meter_count == 30
            assert "22" not in dry_summary.approved_meter_ids
            assert "1" not in dry_summary.approved_meter_ids
            assert dry_summary.parameters_created == 30
            assert dry_summary.mappings_created == 30
            assert (
                db.scalars(
                    select(MeterParameter).where(
                        MeterParameter.parameter_code == ENERGY_PARAMETER_CODE
                    )
                ).all()
                == []
            )

            # First apply creates 30 parameter rows and 30 verified mappings
            first_apply = register_plant_2011_energy_parameters(
                db,
                dry_run=False,
                expected_db_name=None,
            )
            assert first_apply.parameters_created == 30
            assert first_apply.parameters_existing == 0
            assert first_apply.mappings_created == 30
            assert first_apply.mappings_existing == 0
            assert first_apply.resolver_verified_count == 30

            energy_mps = list(
                db.scalars(
                    select(MeterParameter).where(
                        MeterParameter.parameter_code == ENERGY_PARAMETER_CODE
                    )
                ).all()
            )
            assert len(energy_mps) == 30
            assert {mp.meter_id for mp in energy_mps} == set(APPROVED_ENERGY_METER_NAMES)
            assert all(mp.target_unit_code == "kWh" for mp in energy_mps)
            assert all(mp.reading_mode == "cumulative_register" for mp in energy_mps)
            assert all(mp.reset_policy == "flag_unavailable" for mp in energy_mps)
            assert all(mp.register_max_value is None for mp in energy_mps)
            assert all(mp.dedup_policy == "latest_wins" for mp in energy_mps)

            # Meter 22 has zero official energy_consumption registrations
            m22_energy = db.scalars(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "22",
                    MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
                )
            ).all()
            assert m22_energy == []

            # Existing active_power rows remain untouched
            m2_ap = db.scalar(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "2",
                    MeterParameter.parameter_code == "active_power",
                )
            )
            assert m2_ap is not None
            assert m2_ap.reading_mode == "instantaneous"

            # Second apply is strictly idempotent
            second_apply = register_plant_2011_energy_parameters(
                db,
                dry_run=False,
                expected_db_name=None,
            )
            assert second_apply.parameters_created == 0
            assert second_apply.parameters_existing == 30
            assert second_apply.mappings_created == 0
            assert second_apply.mappings_existing == 30
            assert second_apply.resolver_verified_count == 30

            total_maps = list(
                db.scalars(
                    select(MeterParameterMapping).where(
                        MeterParameterMapping.source_field == "EnergyConsumption"
                    )
                ).all()
            )
            assert len(total_maps) == 30

            # Compatible with existing cumulative_register calculation service
            m2_energy = db.scalar(
                select(MeterParameter).where(
                    MeterParameter.meter_id == "2",
                    MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
                )
            )
            assert m2_energy is not None
            cum_res = compute_meter_parameter_cumulative_consumption(
                db,
                meter_parameter_id=m2_energy.id,
                samples=[
                    NormalizedTelemetrySample(
                        meter_id="2",
                        parameter_code=ENERGY_PARAMETER_CODE,
                        raw_value=Decimal("100.0"),
                        raw_unit_code="kWh",
                        normalized_value=Decimal("100.0"),
                        target_unit_code="kWh",
                        timestamp_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
                        quality_status="valid",
                        source_id="SRC-PLANT2011-INFLUX-HIST",
                        mapping_id=1,
                    ),
                    NormalizedTelemetrySample(
                        meter_id="2",
                        parameter_code=ENERGY_PARAMETER_CODE,
                        raw_value=Decimal("122.5"),
                        raw_unit_code="kWh",
                        normalized_value=Decimal("122.5"),
                        target_unit_code="kWh",
                        timestamp_utc=datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc),
                        quality_status="valid",
                        source_id="SRC-PLANT2011-INFLUX-HIST",
                        mapping_id=1,
                    ),
                ],
            )
            assert cum_res.total_computed_consumption == Decimal("22.5")
    finally:
        engine.dispose()


def test_register_energy_parameters_rejects_unexpected_meter22_registration() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_wave1_baseline(db)
            create_meter_parameter(
                db,
                meter_id="22",
                payload=MeterParameterCreate(
                    parameter_code=ENERGY_PARAMETER_CODE,
                    target_unit_code="kWh",
                    reading_mode="cumulative_register",
                    reset_policy="flag_unavailable",
                    dedup_policy="latest_wins",
                ),
            )
            with pytest.raises(MasterDataValidationError, match="non-approved"):
                register_plant_2011_energy_parameters(
                    db,
                    dry_run=True,
                    expected_db_name=None,
                )
    finally:
        engine.dispose()


def test_register_energy_parameters_detects_contract_drift() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            _seed_plant2011_wave1_baseline(db)
            create_meter_parameter(
                db,
                meter_id=APPROVED_ENERGY_METER_IDS_SORTED[0],
                payload=MeterParameterCreate(
                    parameter_code=ENERGY_PARAMETER_CODE,
                    target_unit_code="Wh",
                    reading_mode="cumulative_register",
                    reset_policy="flag_unavailable",
                    dedup_policy="latest_wins",
                ),
            )
            with pytest.raises(MasterDataValidationError, match="does not match approved"):
                register_plant_2011_energy_parameters(
                    db,
                    dry_run=True,
                    expected_db_name=None,
                )
    finally:
        engine.dispose()
