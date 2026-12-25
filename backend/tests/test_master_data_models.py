from decimal import Decimal
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database.base import Base
from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.plant import Plant
from app.schemas.area import AreaCreate, AreaUpdate
from app.schemas.engineering_unit import EngineeringUnitCreate, EngineeringUnitUpdate
from app.schemas.measurement_parameter import (
    MeasurementParameterCreate,
    MeasurementParameterUpdate,
)
from app.schemas.plant import PlantCreate, PlantUpdate
from scripts.seed_reference_catalogs import (
    STANDARD_PARAMETERS,
    STANDARD_UNITS,
    seed_reference_catalogs,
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


def test_schema_validation_rejects_invalid_master_data_inputs() -> None:
    with pytest.raises(ValidationError):
        EngineeringUnitCreate(
            unit_code="  ",
            display_symbol="kWh",
            quantity_type="energy",
        )

    with pytest.raises(ValidationError):
        EngineeringUnitUpdate(display_symbol=None)

    with pytest.raises(ValidationError):
        MeasurementParameterCreate(
            parameter_code="power_factor",
            display_name="Power Factor",
            utility_type="electricity",
            default_unit_code="ratio",
            value_semantics="instantaneous",
            min_valid_value=Decimal("2"),
            max_valid_value=Decimal("1"),
        )

    with pytest.raises(ValidationError):
        MeasurementParameterUpdate(utility_type=None)

    with pytest.raises(ValidationError):
        PlantCreate(
            plant_id="PLANT-1",
            plant_name="Plant One",
            timezone="Invalid/Timezone",
        )

    with pytest.raises(ValidationError):
        PlantUpdate(timezone="Not/AZone")

    with pytest.raises(ValidationError):
        AreaCreate(
            area_id="AREA-1",
            area_name="Substation",
            parent_area_id="AREA-1",
        )

    with pytest.raises(ValidationError):
        AreaUpdate(area_name=None)


def test_models_enforce_restrict_fks_and_partial_area_indexes() -> None:
    assert Plant.__table__.c.plant_id.type.length == 100
    assert Area.__table__.c.area_id.type.length == 100
    assert MeasurementParameter.__table__.c.parameter_code.type.length == 100
    assert EngineeringUnit.__table__.c.unit_code.type.length == 32

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            db.add(
                EngineeringUnit(
                    unit_code="kWh",
                    display_symbol="kWh",
                    quantity_type="energy",
                )
            )
            db.add(
                MeasurementParameter(
                    parameter_code="energy_consumption",
                    display_name="Energy Consumption",
                    utility_type="electricity",
                    default_unit_code="kWh",
                    value_semantics="cumulative_register",
                )
            )
            db.add(
                Plant(
                    plant_id="PLANT-01",
                    plant_code="P01",
                    plant_name="Synthetic Plant One",
                )
            )
            db.flush()
            db.add_all(
                [
                    Area(
                        area_id="AREA-ROOT-A",
                        plant_id="PLANT-01",
                        area_name="Block A",
                        area_type="department",
                    ),
                    Area(
                        area_id="AREA-ROOT-B",
                        plant_id="PLANT-01",
                        area_name="Block B",
                        area_type="department",
                    ),
                    Area(
                        area_id="AREA-CHILD-A1",
                        plant_id="PLANT-01",
                        parent_area_id="AREA-ROOT-A",
                        area_name="Line 1",
                        area_type="line",
                    ),
                    # Identical child name under a DIFFERENT parent is allowed.
                    Area(
                        area_id="AREA-CHILD-B1",
                        plant_id="PLANT-01",
                        parent_area_id="AREA-ROOT-B",
                        area_name="Line 1",
                        area_type="line",
                    ),
                ]
            )
            db.commit()

            # Duplicate root area name in same plant must fail at DB index level.
            db.add(
                Area(
                    area_id="AREA-ROOT-DUP",
                    plant_id="PLANT-01",
                    area_name="Block A",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Duplicate child area name under same parent must fail at DB index level.
            db.add(
                Area(
                    area_id="AREA-CHILD-DUP",
                    plant_id="PLANT-01",
                    parent_area_id="AREA-ROOT-A",
                    area_name="Line 1",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Deleting referenced Plant or EngineeringUnit must fail due to RESTRICT FK.
            plant = db.get(Plant, "PLANT-01")
            assert plant is not None
            db.delete(plant)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            unit = db.get(EngineeringUnit, "kWh")
            assert unit is not None
            db.delete(unit)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()


def test_seed_reference_catalogs_is_idempotent_and_supports_dry_run() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            dry_run_result = seed_reference_catalogs(db, dry_run=True)
            assert dry_run_result == {
                "units_inserted": len(STANDARD_UNITS),
                "parameters_inserted": len(STANDARD_PARAMETERS),
            }
            assert db.get(EngineeringUnit, "kWh") is None

            first_run = seed_reference_catalogs(db)
            assert first_run == {
                "units_inserted": len(STANDARD_UNITS),
                "parameters_inserted": len(STANDARD_PARAMETERS),
            }

            kwh = db.get(EngineeringUnit, "kWh")
            assert kwh is not None
            kwh.display_symbol = "kWh (custom)"
            db.commit()

            second_run = seed_reference_catalogs(db)
            assert second_run == {"units_inserted": 0, "parameters_inserted": 0}
            db.refresh(kwh)
            assert kwh.display_symbol == "kWh (custom)"
    finally:
        engine.dispose()


def test_seed_catalogs_cover_electricity_pilot_units_and_bounds() -> None:
    units_by_code = {item["unit_code"]: item for item in STANDARD_UNITS}
    params_by_code = {item["parameter_code"]: item for item in STANDARD_PARAMETERS}

    assert {"kWh", "kW", "kVAr", "kVA", "ratio", "Hz", "unitless"}.issubset(units_by_code)
    assert units_by_code["kVAr"]["quantity_type"] == "reactive_power"
    assert units_by_code["unitless"]["quantity_type"] == "dimensionless"

    assert params_by_code["energy_consumption"]["default_unit_code"] == "kWh"
    assert params_by_code["energy_consumption"]["min_valid_value"] is None
    assert params_by_code["active_power"]["default_unit_code"] == "kW"
    assert params_by_code["active_power"]["min_valid_value"] is None
    assert params_by_code["reactive_power"]["default_unit_code"] == "kVAr"
    assert params_by_code["reactive_power"]["min_valid_value"] is None
    assert params_by_code["apparent_power"]["default_unit_code"] == "kVA"
    assert params_by_code["apparent_power"]["min_valid_value"] is None
    assert params_by_code["power_factor"]["default_unit_code"] == "ratio"
    assert params_by_code["power_factor"]["min_valid_value"] == Decimal("-1")
    assert params_by_code["power_factor"]["max_valid_value"] == Decimal("1")
    assert params_by_code["frequency"]["default_unit_code"] == "Hz"
    assert params_by_code["frequency"]["min_valid_value"] == Decimal("0")
    assert params_by_code["mdi"]["default_unit_code"] == "unitless"
    assert params_by_code["mdi"]["min_valid_value"] is None
    assert params_by_code["voltage"]["default_unit_code"] == "V"
    assert params_by_code["voltage"]["value_semantics"] == "instantaneous"
    assert params_by_code["voltage"]["min_valid_value"] == Decimal("0")
    assert params_by_code["voltage_p2n"]["default_unit_code"] == "V"
    assert params_by_code["voltage_p2n"]["value_semantics"] == "instantaneous"
    assert params_by_code["voltage_p2n"]["min_valid_value"] == Decimal("0")
    assert params_by_code["voltage_p2p"]["default_unit_code"] == "V"
    assert params_by_code["voltage_p2p"]["value_semantics"] == "instantaneous"
    assert params_by_code["voltage_p2p"]["min_valid_value"] == Decimal("0")


def test_postgresql_master_data_schema_and_constraints_when_configured() -> None:
    configured = Settings().database_url
    if configured is None:
        pytest.skip("DATABASE_URL is not configured for PostgreSQL integration test.")

    pg_engine = create_engine(configured.get_secret_value(), pool_pre_ping=True)
    schema_name = "test_step1_master_data_tmp"
    try:
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        pg_engine.dispose()
        pytest.skip(f"PostgreSQL server unreachable: {type(exc).__name__}")

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))
    migration = ScriptDirectory.from_config(alembic_config).get_revision(
        "0003_master_data_core"
    )
    assert migration is not None

    try:
        with pg_engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
            conn.execute(text(f"CREATE SCHEMA {schema_name}"))
            conn.execute(text(f"SET LOCAL search_path TO {schema_name}"))

            # Create sentinel electricity tables in the isolated schema to verify
            # 0003 upgrade/downgrade leaves existing electricity tables untouched.
            conn.execute(
                text(
                    "CREATE TABLE electricity_readings "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE electricity_measurements "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO electricity_measurements (id, marker) "
                    "VALUES (1, 'preserve-pg')"
                )
            )

            migration_context = MigrationContext.configure(conn)
            with Operations.context(migration_context):
                migration.module.upgrade()

            inspector = inspect(conn)
            for table_name in (
                "engineering_units",
                "measurement_parameters",
                "plants",
                "areas",
                "electricity_measurements",
                "electricity_readings",
            ):
                assert inspector.has_table(table_name, schema=schema_name)

            # Verify PKs, FKs, indexes, partial unique indexes, and check constraints.
            assert inspector.get_pk_constraint("engineering_units", schema=schema_name)[
                "constrained_columns"
            ] == ["unit_code"]
            assert inspector.get_pk_constraint(
                "measurement_parameters", schema=schema_name
            )["constrained_columns"] == ["parameter_code"]
            assert inspector.get_pk_constraint("plants", schema=schema_name)[
                "constrained_columns"
            ] == ["plant_id"]
            assert inspector.get_pk_constraint("areas", schema=schema_name)[
                "constrained_columns"
            ] == ["area_id"]

            area_fks = inspector.get_foreign_keys("areas", schema=schema_name)
            assert {
                (fk["referred_table"], tuple(fk["constrained_columns"]), fk["options"].get("ondelete"))
                for fk in area_fks
            } == {
                ("plants", ("plant_id",), "RESTRICT"),
                ("areas", ("parent_area_id",), "RESTRICT"),
            }
            param_fks = inspector.get_foreign_keys(
                "measurement_parameters", schema=schema_name
            )
            assert {
                (fk["referred_table"], tuple(fk["constrained_columns"]), fk["options"].get("ondelete"))
                for fk in param_fks
            } == {("engineering_units", ("default_unit_code",), "RESTRICT")}

            area_indexes = {
                idx["name"]: idx
                for idx in inspector.get_indexes("areas", schema=schema_name)
            }
            assert area_indexes["uq_areas_plant_root_name"]["unique"] is True
            assert area_indexes["uq_areas_plant_parent_name"]["unique"] is True
            assert "ix_areas_plant_active" in area_indexes
            assert "ix_areas_parent_area_id" in area_indexes

            area_checks = {
                ck["name"]
                for ck in inspector.get_check_constraints("areas", schema=schema_name)
            }
            assert {
                "ck_areas_area_id_nonempty",
                "ck_areas_area_name_nonempty",
                "ck_areas_no_self_parent",
                "ck_areas_area_type_supported",
            }.issubset(area_checks)

            param_checks = {
                ck["name"]
                for ck in inspector.get_check_constraints(
                    "measurement_parameters", schema=schema_name
                )
            }
            assert "ck_measurement_parameters_valid_value_bounds_ordered" in param_checks

            # Seed catalogs & verify TIMESTAMPTZ and valid hierarchy in PostgreSQL.
            with Session(bind=conn) as db:
                seeded = seed_reference_catalogs(db)
                assert seeded["units_inserted"] == len(STANDARD_UNITS)
                assert seeded["parameters_inserted"] == len(STANDARD_PARAMETERS)

                kwh = db.get(EngineeringUnit, "kWh")
                assert kwh is not None
                assert kwh.created_at.tzinfo is not None

                db.add(Plant(plant_id="PG-P1", plant_code="PG1", plant_name="PG Plant"))
                db.flush()
                db.add_all(
                    [
                        Area(area_id="PG-R1", plant_id="PG-P1", area_name="Block 1"),
                        Area(area_id="PG-R2", plant_id="PG-P1", area_name="Block 2"),
                        Area(
                            area_id="PG-C1",
                            plant_id="PG-P1",
                            parent_area_id="PG-R1",
                            area_name="Shared Line",
                        ),
                        # Same child name under different parent must succeed on PostgreSQL.
                        Area(
                            area_id="PG-C2",
                            plant_id="PG-P1",
                            parent_area_id="PG-R2",
                            area_name="Shared Line",
                        ),
                    ]
                )
                db.flush()

            # Negative PostgreSQL constraint checks via SAVEPOINTs.
            negative_statements = [
                # Duplicate root area name in same plant (uq_areas_plant_root_name)
                "INSERT INTO areas (area_id, plant_id, area_name) VALUES ('PG-R-DUP', 'PG-P1', 'Block 1')",
                # Duplicate child area name under same parent (uq_areas_plant_parent_name)
                "INSERT INTO areas (area_id, plant_id, parent_area_id, area_name) VALUES ('PG-C-DUP', 'PG-P1', 'PG-R1', 'Shared Line')",
                # Self-parent check constraint
                "INSERT INTO areas (area_id, plant_id, parent_area_id, area_name) VALUES ('PG-SELF', 'PG-P1', 'PG-SELF', 'Self Loop')",
                # Unsupported area_type check constraint
                "INSERT INTO areas (area_id, plant_id, area_name, area_type) VALUES ('PG-BAD-TYPE', 'PG-P1', 'Bad', 'invalid_type')",
                # Ordered min/max check constraint
                "INSERT INTO measurement_parameters (parameter_code, display_name, utility_type, default_unit_code, value_semantics, min_valid_value, max_valid_value) VALUES ('bad_bounds', 'Bad', 'electricity', 'kWh', 'instantaneous', 10, 5)",
                # Unknown FK default_unit_code
                "INSERT INTO measurement_parameters (parameter_code, display_name, utility_type, default_unit_code, value_semantics) VALUES ('bad_fk', 'Bad FK', 'electricity', 'NO_SUCH_UNIT', 'instantaneous')",
                # RESTRICT delete on referenced Plant
                "DELETE FROM plants WHERE plant_id = 'PG-P1'",
                # RESTRICT delete on referenced EngineeringUnit
                "DELETE FROM engineering_units WHERE unit_code = 'kWh'",
            ]
            for sql in negative_statements:
                with pytest.raises(IntegrityError):
                    with conn.begin_nested():
                        conn.execute(text(sql))

            # Execute actual Alembic 0003 downgrade against PostgreSQL.
            with Operations.context(migration_context):
                migration.module.downgrade()

            inspector = inspect(conn)
            for removed_table in (
                "areas",
                "plants",
                "measurement_parameters",
                "engineering_units",
            ):
                assert not inspector.has_table(removed_table, schema=schema_name)

            assert inspector.has_table("electricity_measurements", schema=schema_name)
            assert inspector.has_table("electricity_readings", schema=schema_name)
            assert (
                conn.execute(
                    text("SELECT marker FROM electricity_measurements WHERE id = 1")
                ).scalar_one()
                == "preserve-pg"
            )
    finally:
        with pg_engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
        pg_engine.dispose()
