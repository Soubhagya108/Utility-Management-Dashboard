from datetime import datetime, timezone
from decimal import Decimal
import importlib.util
from pathlib import Path
from types import ModuleType

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.database.session import get_database_url
from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.equipment import Equipment
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import (
    Meter,
    MeterEquipmentLink,
    MeterParameter,
    MeterParameterMapping,
)
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.meter import MeterCreate, MeterParameterMappingCreate
from app.schemas.telemetry_sample import NormalizedTelemetrySample


def _load_migration(filename: str) -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location(f"mig_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_normalized_telemetry_sample_preserves_signed_values_and_flags() -> None:
    suspect_negative = NormalizedTelemetrySample(
        meter_id="MTR-1",
        parameter_code="active_energy",
        raw_value=Decimal("-15.25"),
        raw_unit_code="Wh",
        normalized_value=Decimal("-0.01525"),
        target_unit_code="kWh",
        timestamp_utc=datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc),
        quality_status="invalid",
        validation_flags=["NEGATIVE_COUNTER_READING_SUSPECT"],
        source_id="SRC-1",
        mapping_id=10,
    )
    assert suspect_negative.raw_value == Decimal("-15.25")
    assert suspect_negative.normalized_value == Decimal("-0.01525")
    assert suspect_negative.quality_status == "invalid"
    assert suspect_negative.validation_flags == ["NEGATIVE_COUNTER_READING_SUSPECT"]
    assert suspect_negative.is_usable_for_official_kpi is False

    valid_signed = NormalizedTelemetrySample(
        meter_id="MTR-1",
        parameter_code="power_factor",
        raw_value=Decimal("-0.92"),
        raw_unit_code="PF",
        normalized_value=Decimal("-0.92"),
        target_unit_code="PF",
        timestamp_utc=datetime(2026, 1, 1, 0, 15, tzinfo=timezone.utc),
        quality_status="valid",
        validation_flags=[],
    )
    assert valid_signed.raw_value == Decimal("-0.92")
    assert valid_signed.normalized_value == Decimal("-0.92")
    assert valid_signed.is_usable_for_official_kpi is True

    with pytest.raises(ValidationError):
        NormalizedTelemetrySample(
            meter_id="MTR-1",
            parameter_code="active_power",
            raw_value=Decimal("10"),
            normalized_value=Decimal("10"),
            target_unit_code="kW",
            timestamp_utc=datetime(2026, 1, 1, 0, 0),
            quality_status="valid",
        )


def test_meter_and_mapping_schema_invariants() -> None:
    with pytest.raises(ValidationError):
        MeterCreate(
            meter_id="MTR-PROD",
            meter_name="Production Counter",
            utility_type="Production",
            scope_type="plant",
            plant_id="PLT-1",
        )

    with pytest.raises(ValidationError):
        MeterCreate(
            meter_id="MTR-PLT-AREA",
            meter_name="Plant Meter With Area",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-1",
            area_id="AREA-1",
        )

    with pytest.raises(ValidationError):
        MeterCreate(
            meter_id="MTR-EQ-TOT",
            meter_name="Equipment Included In Plant Total",
            utility_type="electricity",
            scope_type="equipment",
            plant_id="PLT-1",
            include_in_plant_total=True,
        )

    with pytest.raises(ValidationError):
        MeterParameterMappingCreate(
            source_id="SRC-1",
            source_measurement="power",
            source_field="kw",
            sign_handling="abs",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        MeterParameterMappingCreate(
            source_id="SRC-1",
            conversion_factor=Decimal("0"),
        )

    with pytest.raises(ValidationError):
        MeterParameterMappingCreate(
            source_id="SRC-1",
            effective_from=datetime(2026, 2, 1, tzinfo=timezone.utc),
            effective_to=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

    with pytest.raises(ValidationError):
        MeterParameterMappingCreate(
            source_id="SRC-1",
            source_tag_filters={"meter": "   "},
        )


def test_sqlite_meter_partial_unique_index_and_restrict_fks() -> None:
    from sqlalchemy import event
    from app.database.base import Base

    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)
    try:
        with SessionLocal() as db:
            unit_kwh = EngineeringUnit(
                unit_code="kWh",
                display_symbol="kWh",
                quantity_type="energy",
            )
            unit_wh = EngineeringUnit(
                unit_code="Wh",
                display_symbol="Wh",
                quantity_type="energy",
            )
            param = MeasurementParameter(
                parameter_code="active_energy",
                display_name="Active Energy",
                utility_type="electricity",
                default_unit_code="kWh",
                value_semantics="cumulative_register",
            )
            plant = Plant(plant_id="PLT-1", plant_name="Plant One")
            area = Area(area_id="AREA-1", plant_id="PLT-1", area_name="Utilities")
            eq = Equipment(
                equipment_id="EQ-1",
                equipment_name="Main Compressor",
                plant_id="PLT-1",
                area_id="AREA-1",
                equipment_type="compressor",
            )
            src = TelemetrySource(
                source_id="SRC-1",
                source_name="Influx Main",
                source_type="influxdb_v2",
                influx_org="ind-org",
                influx_bucket="telemetry",
            )
            meter = Meter(
                meter_id="MTR-1",
                meter_code="EL-01",
                meter_name="Main Incomer",
                utility_type="electricity",
                scope_type="equipment",
                meter_role="equipment_meter",
                plant_id="PLT-1",
                area_id="AREA-1",
                include_in_plant_total=False,
            )
            db.add_all([unit_kwh, unit_wh, param, plant, area, eq, src, meter])
            db.flush()

            db.add(
                MeterEquipmentLink(
                    meter_id="MTR-1",
                    equipment_id="EQ-1",
                    relationship_role="monitored_load",
                )
            )
            mp = MeterParameter(
                meter_id="MTR-1",
                parameter_code="active_energy",
                target_unit_code="kWh",
                reading_mode="cumulative_register",
                register_max_value=Decimal("999999.99"),
                rollover_threshold_ratio=Decimal("0.9000"),
                reset_policy="rollover_wrap",
            )
            db.add(mp)
            db.flush()

            # Priority 1 open-ended active mapping + Priority 2 fallback open-ended active mapping: allowed
            m1 = MeterParameterMapping(
                meter_parameter_id=mp.id,
                source_id="SRC-1",
                priority=1,
                source_measurement="elec_meters",
                source_field="kwh_total",
                source_unit_code="Wh",
                conversion_factor=Decimal("0.001"),
                conversion_offset=Decimal("0"),
                is_active=True,
            )
            m2 = MeterParameterMapping(
                meter_parameter_id=mp.id,
                source_id="SRC-1",
                priority=2,
                source_measurement="elec_backup",
                source_field="kwh_total",
                source_unit_code="kWh",
                conversion_factor=Decimal("1"),
                conversion_offset=Decimal("0"),
                is_active=True,
            )
            # Historical closed window at priority 1: allowed alongside open-ended priority 1
            m3 = MeterParameterMapping(
                meter_parameter_id=mp.id,
                source_id="SRC-1",
                priority=1,
                effective_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
                effective_to=datetime(2026, 1, 1, tzinfo=timezone.utc),
                source_measurement="elec_legacy",
                source_field="wh_total",
                source_unit_code="Wh",
                conversion_factor=Decimal("0.001"),
                is_active=True,
            )
            db.add_all([m1, m2, m3])
            db.commit()

            # Second active open-ended mapping at priority 1 violates uq_mpm_active_open_end
            with pytest.raises(IntegrityError):
                db.add(
                    MeterParameterMapping(
                        meter_parameter_id=mp.id,
                        source_id="SRC-1",
                        priority=1,
                        source_measurement="elec_dup",
                        source_field="kwh",
                        is_active=True,
                    )
                )
                db.commit()
            db.rollback()

            # RESTRICT foreign key blocks direct delete of referenced source
            with pytest.raises(IntegrityError):
                db.execute(
                    text("DELETE FROM telemetry_sources WHERE source_id = 'SRC-1'")
                )
                db.commit()
            db.rollback()
    finally:
        engine.dispose()


def test_postgresql_meter_registry_migration_and_constraints_when_configured() -> None:
    db_url = get_database_url()
    if db_url.get_backend_name() != "postgresql":
        pytest.skip("PostgreSQL backend is not configured.")

    schema_name = "test_step3_meter_registry_tmp"
    engine = create_engine(db_url, future=True)

    try:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except OperationalError:
            pytest.skip("Configured PostgreSQL server is not reachable.")

        mod_0002 = _load_migration("0002_create_electricity_measurements.py")
        mod_0003 = _load_migration("0003_create_master_data_core.py")
        mod_0004 = _load_migration("0004_create_equipment_registry.py")
        mod_0005 = _load_migration("0005_create_meter_registry.py")

        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
            conn.execute(text(f"CREATE SCHEMA {schema_name}"))

        with engine.connect() as conn:
            conn.execute(text(f"SET search_path TO {schema_name}"))
            mc = MigrationContext.configure(conn)
            with Operations.context(mc):
                mod_0002.upgrade()
                mod_0003.upgrade()
                mod_0004.upgrade()
                mod_0005.upgrade()
            conn.commit()

            inspector = inspect(conn)
            expected_tables = (
                "telemetry_sources",
                "meters",
                "meter_equipment_links",
                "meter_parameters",
                "meter_parameter_mappings",
            )
            for tbl in expected_tables:
                assert inspector.has_table(tbl, schema=schema_name)

            mapping_cols = {
                col["name"]
                for col in inspector.get_columns(
                    "meter_parameter_mappings", schema=schema_name
                )
            }
            assert "sign_handling" not in mapping_cols
            assert "conversion_factor" in mapping_cols
            assert "conversion_offset" in mapping_cols

            meter_fks = inspector.get_foreign_keys("meters", schema=schema_name)
            assert len(meter_fks) == 3
            assert all(fk["options"].get("ondelete") == "RESTRICT" for fk in meter_fks)

            mpm_indexes = {
                idx["name"]: idx
                for idx in inspector.get_indexes(
                    "meter_parameter_mappings", schema=schema_name
                )
            }
            assert "uq_mpm_active_open_end" in mpm_indexes
            assert mpm_indexes["uq_mpm_active_open_end"]["unique"] is True

            em_fks = inspector.get_foreign_keys(
                "electricity_measurements", schema=schema_name
            )
            assert not any(
                fk["referred_table"] in ("meters", "equipment") for fk in em_fks
            )

            # Seed prerequisite rows in isolated schema
            conn.execute(
                text(
                    """
                    INSERT INTO engineering_units (unit_code, display_symbol, quantity_type)
                    VALUES ('kWh', 'kWh', 'energy'),
                           ('Wh', 'Wh', 'energy');
                    INSERT INTO measurement_parameters (
                        parameter_code, display_name, utility_type,
                        default_unit_code, value_semantics
                    )
                    VALUES (
                        'active_energy', 'Active Energy', 'electricity',
                        'kWh', 'cumulative_register'
                    );
                    INSERT INTO plants (plant_id, plant_name)
                    VALUES ('PLT-PG', 'PG Plant');
                    INSERT INTO areas (area_id, plant_id, area_name)
                    VALUES ('AREA-PG', 'PLT-PG', 'Boiler House');
                    INSERT INTO equipment (
                        equipment_id, equipment_name, plant_id, area_id, equipment_type
                    )
                    VALUES ('EQ-PG', 'Compressor PG', 'PLT-PG', 'AREA-PG', 'compressor');
                    INSERT INTO telemetry_sources (
                        source_id, source_name, source_type, influx_org, influx_bucket
                    )
                    VALUES ('SRC-PG', 'Influx PG', 'influxdb_v2', 'org-pg', 'bucket-pg');
                    INSERT INTO meters (
                        meter_id, meter_code, meter_name, utility_type,
                        scope_type, meter_role, plant_id, include_in_plant_total
                    )
                    VALUES (
                        'MTR-PG-1', 'EL-PG-1', 'Main Incomer PG', 'electricity',
                        'plant', 'grid_incomer', 'PLT-PG', true
                    );
                    INSERT INTO meter_parameters (
                        meter_id, parameter_code, target_unit_code,
                        reading_mode, freshness_stale_seconds, offline_timeout_seconds
                    )
                    VALUES (
                        'MTR-PG-1', 'active_energy', 'kWh',
                        'cumulative_register', 300, 900
                    );
                    INSERT INTO meter_parameter_mappings (
                        meter_parameter_id, source_id, priority,
                        source_measurement, source_field, source_unit_code,
                        conversion_factor, conversion_offset, is_active
                    )
                    VALUES (
                        1, 'SRC-PG', 1, 'power', 'wh', 'Wh', 0.001, 0, true
                    );
                    """
                )
            )
            conn.commit()

            negative_statements = [
                # production rejected on meters
                """
                INSERT INTO meters (
                    meter_id, meter_name, utility_type, scope_type, plant_id
                ) VALUES ('MTR-BAD-PROD', 'Prod', 'production', 'plant', 'PLT-PG')
                """,
                # equipment scope with include_in_plant_total = true
                """
                INSERT INTO meters (
                    meter_id, meter_name, utility_type, scope_type,
                    plant_id, include_in_plant_total
                ) VALUES ('MTR-BAD-TOT', 'EqTot', 'electricity', 'equipment', 'PLT-PG', true)
                """,
                # plant scope with area_id set
                """
                INSERT INTO meters (
                    meter_id, meter_name, utility_type, scope_type,
                    plant_id, area_id
                ) VALUES ('MTR-BAD-AREA', 'PltArea', 'electricity', 'plant', 'PLT-PG', 'AREA-PG')
                """,
                # offline < stale
                """
                INSERT INTO meter_parameters (
                    meter_id, parameter_code, target_unit_code,
                    reading_mode, freshness_stale_seconds, offline_timeout_seconds
                ) VALUES ('MTR-PG-1', 'active_energy', 'kWh', 'instantaneous', 600, 300)
                """,
                # conversion_factor <= 0
                """
                INSERT INTO meter_parameter_mappings (
                    meter_parameter_id, source_id, priority, conversion_factor
                ) VALUES (1, 'SRC-PG', 2, 0)
                """,
                # duplicate active open-ended mapping at priority 1 (uq_mpm_active_open_end)
                """
                INSERT INTO meter_parameter_mappings (
                    meter_parameter_id, source_id, priority, is_active
                ) VALUES (1, 'SRC-PG', 1, true)
                """,
                # RESTRICT delete on telemetry_source
                "DELETE FROM telemetry_sources WHERE source_id = 'SRC-PG'",
                # RESTRICT delete on meter
                "DELETE FROM meters WHERE meter_id = 'MTR-PG-1'",
            ]
            for stmt in negative_statements:
                sp = conn.begin_nested()
                with pytest.raises(IntegrityError):
                    conn.execute(text(stmt))
                sp.rollback()
            conn.commit()

            mc_down = MigrationContext.configure(conn)
            with Operations.context(mc_down):
                mod_0005.downgrade()
            conn.commit()

            inspector_after = inspect(conn)
            for tbl in expected_tables:
                assert not inspector_after.has_table(tbl, schema=schema_name)
            for preserved in (
                "plants",
                "areas",
                "equipment",
                "electricity_measurements",
            ):
                assert inspector_after.has_table(preserved, schema=schema_name)
    finally:
        try:
            with engine.connect() as conn:
                conn = conn.execution_options(isolation_level="AUTOCOMMIT")
                conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
        except SQLAlchemyError:
            pass
        engine.dispose()
