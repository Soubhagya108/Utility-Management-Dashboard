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
from app.models.equipment import Equipment
from app.models.plant import Plant
from app.schemas.equipment import EquipmentCreate, EquipmentUpdate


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


def test_equipment_schema_validation_rules() -> None:
    with pytest.raises(ValidationError):
        EquipmentCreate(
            equipment_id="EQ-1",
            equipment_name="  ",
            plant_id="PLANT-1",
            equipment_type="compressor",
        )

    with pytest.raises(ValidationError):
        EquipmentCreate(
            equipment_id="EQ-1",
            equipment_name="Compressor A",
            plant_id="PLANT-1",
            equipment_type="  ",
        )

    with pytest.raises(ValidationError):
        EquipmentCreate(
            equipment_id="EQ-1",
            equipment_code="   ",
            equipment_name="Compressor A",
            plant_id="PLANT-1",
            equipment_type="compressor",
        )

    with pytest.raises(ValidationError):
        EquipmentCreate(
            equipment_id="EQ-1",
            equipment_name="Compressor A",
            plant_id="PLANT-1",
            equipment_type="compressor",
            rated_capacity_value=Decimal("50"),
            rated_capacity_unit=None,
        )

    with pytest.raises(ValidationError):
        EquipmentCreate(
            equipment_id="EQ-1",
            equipment_name="Compressor A",
            plant_id="PLANT-1",
            equipment_type="compressor",
            rated_capacity_value=Decimal("0"),
            rated_capacity_unit="kW",
        )

    with pytest.raises(ValidationError):
        EquipmentUpdate(equipment_name=None)

    with pytest.raises(ValidationError):
        EquipmentUpdate(plant_id=None)

    with pytest.raises(ValidationError):
        EquipmentUpdate(equipment_type=None)

    with pytest.raises(ValidationError):
        EquipmentUpdate(is_active=None)

    # Flexible equipment_type and utility_domain without enum lock-in are accepted.
    flexible = EquipmentCreate(
        equipment_id="EQ-FLEX-1",
        equipment_name="Custom Cooling Asset",
        plant_id="PLANT-1",
        equipment_type="custom_process_skid",
        utility_domain="chilled_water",
    )
    assert flexible.equipment_type == "custom_process_skid"
    assert flexible.utility_domain == "chilled_water"


def test_equipment_model_constraints_and_restrict_fks() -> None:
    assert Equipment.__table__.c.equipment_id.type.length == 100
    assert Equipment.__table__.c.plant_id.type.length == 100
    assert Equipment.__table__.c.area_id.type.length == 100
    assert Equipment.__table__.c.rated_capacity_unit.type.length == 32

    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            db.add(
                EngineeringUnit(
                    unit_code="kW",
                    display_symbol="kW",
                    quantity_type="power",
                )
            )
            db.add_all(
                [
                    Plant(plant_id="P1", plant_name="Plant 1"),
                    Plant(plant_id="P2", plant_name="Plant 2"),
                ]
            )
            db.flush()
            db.add(Area(area_id="A1", plant_id="P1", area_name="Utilities"))
            db.flush()

            # Duplicate names and NULL equipment_code in same plant are permitted.
            db.add_all(
                [
                    Equipment(
                        equipment_id="EQ-1",
                        equipment_code="COMP-01",
                        equipment_name="Main Compressor",
                        plant_id="P1",
                        area_id="A1",
                        equipment_type="compressor",
                        rated_capacity_value=Decimal("75.0000"),
                        rated_capacity_unit="kW",
                    ),
                    Equipment(
                        equipment_id="EQ-2",
                        equipment_code=None,
                        equipment_name="Main Compressor",
                        plant_id="P1",
                        equipment_type="compressor",
                    ),
                    Equipment(
                        equipment_id="EQ-3",
                        equipment_code=None,
                        equipment_name="Main Compressor",
                        plant_id="P1",
                        equipment_type="compressor",
                    ),
                    # Same equipment_code in a different plant is allowed.
                    Equipment(
                        equipment_id="EQ-4",
                        equipment_code="COMP-01",
                        equipment_name="Main Compressor",
                        plant_id="P2",
                        equipment_type="compressor",
                    ),
                ]
            )
            db.commit()

            # Duplicate non-null equipment_code within same plant fails.
            db.add(
                Equipment(
                    equipment_id="EQ-DUP-CODE",
                    equipment_code="COMP-01",
                    equipment_name="Other Compressor",
                    plant_id="P1",
                    equipment_type="compressor",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Deleting referenced Plant, Area, or EngineeringUnit fails (RESTRICT).
            for target in (
                db.get(Plant, "P1"),
                db.get(Area, "A1"),
                db.get(EngineeringUnit, "kW"),
            ):
                assert target is not None
                db.delete(target)
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()
    finally:
        engine.dispose()


def test_postgresql_equipment_migration_and_constraints_when_configured() -> None:
    configured = Settings().database_url
    if configured is None:
        pytest.skip("DATABASE_URL is not configured for PostgreSQL integration test.")

    pg_engine = create_engine(configured.get_secret_value(), pool_pre_ping=True)
    schema_name = "test_step2_equipment_tmp"
    try:
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        pg_engine.dispose()
        pytest.skip(f"PostgreSQL server unreachable: {type(exc).__name__}")

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))
    script_dir = ScriptDirectory.from_config(alembic_config)
    migration_0003 = script_dir.get_revision("0003_master_data_core")
    migration_0004 = script_dir.get_revision("0004_equipment_registry")
    assert migration_0003 is not None
    assert migration_0004 is not None

    try:
        with pg_engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
            conn.execute(text(f"CREATE SCHEMA {schema_name}"))
            conn.execute(text(f"SET LOCAL search_path TO {schema_name}"))

            # Sentinel electricity tables to verify 0004 leaves existing telemetry untouched.
            conn.execute(
                text(
                    "CREATE TABLE electricity_readings "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE electricity_measurements "
                    "(id INTEGER PRIMARY KEY, equipment_id VARCHAR(100), marker TEXT NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO electricity_measurements (id, equipment_id, marker) "
                    "VALUES (1, 'UNREGISTERED-EQ-1', 'preserve-pg-eq')"
                )
            )

            migration_context = MigrationContext.configure(conn)
            with Operations.context(migration_context):
                migration_0003.module.upgrade()
                migration_0004.module.upgrade()

            inspector = inspect(conn)
            assert inspector.has_table("equipment", schema=schema_name)
            assert inspector.get_pk_constraint("equipment", schema=schema_name)[
                "constrained_columns"
            ] == ["equipment_id"]

            eq_fks = inspector.get_foreign_keys("equipment", schema=schema_name)
            assert {
                (
                    fk["referred_table"],
                    tuple(fk["constrained_columns"]),
                    fk["options"].get("ondelete"),
                )
                for fk in eq_fks
            } == {
                ("plants", ("plant_id",), "RESTRICT"),
                ("areas", ("area_id",), "RESTRICT"),
                ("engineering_units", ("rated_capacity_unit",), "RESTRICT"),
            }

            eq_uniques = {
                uq["name"]: tuple(uq["column_names"])
                for uq in inspector.get_unique_constraints(
                    "equipment", schema=schema_name
                )
            }
            assert eq_uniques["uq_equipment_plant_equipment_code"] == (
                "plant_id",
                "equipment_code",
            )

            eq_indexes = {
                idx["name"]
                for idx in inspector.get_indexes("equipment", schema=schema_name)
            }
            assert {
                "ix_equipment_plant_active",
                "ix_equipment_area_id",
                "ix_equipment_type",
                "ix_equipment_utility_domain",
                "ix_equipment_is_active",
                "ix_equipment_rated_capacity_unit",
            }.issubset(eq_indexes)

            eq_checks = {
                ck["name"]
                for ck in inspector.get_check_constraints(
                    "equipment", schema=schema_name
                )
            }
            assert {
                "ck_equipment_equipment_id_nonempty",
                "ck_equipment_equipment_code_nonempty",
                "ck_equipment_equipment_name_nonempty",
                "ck_equipment_equipment_type_nonempty",
                "ck_equipment_utility_domain_nonempty",
                "ck_equipment_notes_nonempty",
                "ck_equipment_rated_capacity_positive",
                "ck_equipment_rated_capacity_paired",
            }.issubset(eq_checks)

            # Confirm electricity_measurements has NO FK to equipment.
            assert (
                inspector.get_foreign_keys(
                    "electricity_measurements", schema=schema_name
                )
                == []
            )

            with Session(bind=conn) as db:
                db.add(
                    EngineeringUnit(
                        unit_code="kW",
                        display_symbol="kW",
                        quantity_type="power",
                    )
                )
                db.add_all(
                    [
                        Plant(plant_id="PG-P1", plant_name="PG Plant 1"),
                        Plant(plant_id="PG-P2", plant_name="PG Plant 2"),
                    ]
                )
                db.flush()
                db.add(Area(area_id="PG-A1", plant_id="PG-P1", area_name="Utilities"))
                db.flush()
                db.add_all(
                    [
                        Equipment(
                            equipment_id="PG-EQ-1",
                            equipment_code="ASSET-01",
                            equipment_name="Shared Name",
                            plant_id="PG-P1",
                            area_id="PG-A1",
                            equipment_type="compressor",
                            utility_domain="compressed_air",
                            rated_capacity_value=Decimal("55.5000"),
                            rated_capacity_unit="kW",
                        ),
                        Equipment(
                            equipment_id="PG-EQ-2",
                            equipment_code=None,
                            equipment_name="Shared Name",
                            plant_id="PG-P1",
                            equipment_type="pump",
                        ),
                        Equipment(
                            equipment_id="PG-EQ-3",
                            equipment_code="ASSET-01",
                            equipment_name="Shared Name",
                            plant_id="PG-P2",
                            equipment_type="compressor",
                        ),
                    ]
                )
                db.flush()

                created_eq = db.get(Equipment, "PG-EQ-1")
                assert created_eq is not None
                assert created_eq.created_at.tzinfo is not None
                assert created_eq.updated_at.tzinfo is not None

            negative_statements = [
                # Duplicate non-null equipment_code in same plant
                "INSERT INTO equipment (equipment_id, equipment_code, equipment_name, plant_id, equipment_type) VALUES ('PG-EQ-DUP', 'ASSET-01', 'Dup', 'PG-P1', 'pump')",
                # Blank equipment_name check constraint
                "INSERT INTO equipment (equipment_id, equipment_name, plant_id, equipment_type) VALUES ('PG-EQ-BLANK', '   ', 'PG-P1', 'pump')",
                # Blank utility_domain check constraint
                "INSERT INTO equipment (equipment_id, equipment_name, plant_id, equipment_type, utility_domain) VALUES ('PG-EQ-BAD-DOM', 'Pump', 'PG-P1', 'pump', '   ')",
                # Zero rated_capacity_value check constraint
                "INSERT INTO equipment (equipment_id, equipment_name, plant_id, equipment_type, rated_capacity_value, rated_capacity_unit) VALUES ('PG-EQ-ZERO', 'Pump', 'PG-P1', 'pump', 0, 'kW')",
                # Unpaired rated_capacity_value/unit check constraint
                "INSERT INTO equipment (equipment_id, equipment_name, plant_id, equipment_type, rated_capacity_value) VALUES ('PG-EQ-UNPAIRED', 'Pump', 'PG-P1', 'pump', 10)",
                # Invalid plant FK
                "INSERT INTO equipment (equipment_id, equipment_name, plant_id, equipment_type) VALUES ('PG-EQ-NOPLANT', 'Pump', 'NO-PLANT', 'pump')",
                # RESTRICT delete on referenced Plant
                "DELETE FROM plants WHERE plant_id = 'PG-P1'",
                # RESTRICT delete on referenced Area
                "DELETE FROM areas WHERE area_id = 'PG-A1'",
                # RESTRICT delete on referenced EngineeringUnit
                "DELETE FROM engineering_units WHERE unit_code = 'kW'",
            ]
            for sql in negative_statements:
                with pytest.raises(IntegrityError):
                    with conn.begin_nested():
                        conn.execute(text(sql))

            with Operations.context(migration_context):
                migration_0004.module.downgrade()

            inspector = inspect(conn)
            assert not inspector.has_table("equipment", schema=schema_name)
            assert inspector.has_table("plants", schema=schema_name)
            assert inspector.has_table("areas", schema=schema_name)
            assert inspector.has_table("electricity_measurements", schema=schema_name)
            assert inspector.has_table("electricity_readings", schema=schema_name)
            assert (
                conn.execute(
                    text("SELECT marker FROM electricity_measurements WHERE id = 1")
                ).scalar_one()
                == "preserve-pg-eq"
            )
    finally:
        with pg_engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))
        pg_engine.dispose()
