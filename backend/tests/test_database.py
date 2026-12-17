from contextlib import redirect_stdout
from collections.abc import Generator
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import Numeric, create_engine, inspect, text
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.database.base import Base
from app.database.session import (
    DatabaseConfigurationError,
    DatabaseNotConfiguredError,
    get_database_url,
    get_db,
)
from app.models.electricity_reading import ElectricityReading


def test_database_url_is_optional_but_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(DatabaseNotConfiguredError):
        get_database_url(Settings(_env_file=None))

    database_url = get_database_url(
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://user:password@localhost:5432/utility",
        )
    )

    assert database_url.drivername == "postgresql+psycopg"
    assert database_url.database == "utility"


def test_offline_migration_sql_masks_password_and_does_not_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr("postgresql+psycopg://user:secret@localhost:5432/testdb"),
    )

    def fail_if_engine_is_created(*args: object, **kwargs: object) -> None:
        pytest.fail("Offline SQL generation must not create a database engine.")

    monkeypatch.setattr("sqlalchemy.create_engine", fail_if_engine_is_created)

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))
    output = StringIO()
    with redirect_stdout(output):
        command.upgrade(alembic_config, "head", sql=True)

    rendered_sql = output.getvalue()
    assert "CREATE TABLE electricity_readings" in rendered_sql
    assert "CREATE TABLE electricity_measurements" in rendered_sql
    assert "scope VARCHAR(16) NOT NULL" in rendered_sql
    assert "quality_status IN ('valid', 'stale', 'missing', 'invalid', 'offline')" in rendered_sql
    assert "value::text NOT IN ('NaN', 'Infinity', '-Infinity')" in rendered_sql
    assert "ix_electricity_measurements_meter_timestamp" in rendered_sql
    assert "ix_electricity_measurements_plant_timestamp" in rendered_sql
    assert "secret" not in rendered_sql

    downgrade_output = StringIO()
    with redirect_stdout(downgrade_output):
        command.downgrade(
            alembic_config,
            "0002_electricity_measurements:0001_electricity_readings",
            sql=True,
        )

    downgrade_sql = downgrade_output.getvalue()
    assert "DROP TABLE electricity_measurements" in downgrade_sql
    assert "DROP TABLE electricity_readings" not in downgrade_sql
    assert "ix_electricity_measurements_meter_timestamp" in downgrade_sql
    assert "ix_electricity_measurements_plant_timestamp" in downgrade_sql


def test_measurement_migration_upgrades_and_downgrades_on_sqlite() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))
    migration = ScriptDirectory.from_config(alembic_config).get_revision(
        "0002_electricity_measurements"
    )
    assert migration is not None

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE electricity_readings "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO electricity_readings (id, marker) "
                    "VALUES (1, 'keep')"
                )
            )

            migration_context = MigrationContext.configure(connection)
            with Operations.context(migration_context):
                migration.module.upgrade()

            inspector = inspect(connection)
            assert inspector.has_table("electricity_measurements")
            assert inspector.has_table("electricity_readings")
            sqlite_table_sql = connection.execute(
                text(
                    "SELECT sql FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'electricity_measurements'"
                )
            ).scalar_one()
            assert "::text" not in sqlite_table_sql
            assert not any(
                constraint["name"] == "ck_electricity_measurements_value_finite"
                for constraint in inspector.get_check_constraints(
                    "electricity_measurements"
                )
            )

            with Operations.context(migration_context):
                migration.module.downgrade()

            inspector = inspect(connection)
            assert not inspector.has_table("electricity_measurements")
            assert inspector.has_table("electricity_readings")
            assert connection.execute(
                text("SELECT marker FROM electricity_readings WHERE id = 1")
            ).scalar_one() == "keep"
    finally:
        engine.dispose()


def test_database_url_rejects_other_drivers() -> None:
    with pytest.raises(DatabaseConfigurationError):
        get_database_url(
            Settings(_env_file=None, database_url="sqlite:///not_allowed.db")
        )


def test_get_db_returns_safe_error_when_database_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "database_url", None)

    with pytest.raises(HTTPException) as error:
        next(get_db())

    assert error.value.status_code == 503
    assert "DATABASE_URL" in error.value.detail


def test_get_db_closes_the_session(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    monkeypatch.setattr("app.database.session.get_engine", lambda: engine)
    closed_sessions: list[Session] = []
    original_close = Session.close

    def tracked_close(session: Session) -> None:
        closed_sessions.append(session)
        original_close(session)

    monkeypatch.setattr(Session, "close", tracked_close)
    dependency: Generator[Session, None, None] = get_db()
    session = next(dependency)
    dependency.close()

    assert closed_sessions == [session]
    engine.dispose()


def test_electricity_model_uses_decimal_columns_and_indexes() -> None:
    table = ElectricityReading.__table__

    assert isinstance(table.c.voltage.type, Numeric)
    assert isinstance(table.c.current.type, Numeric)
    assert isinstance(table.c.power_kw.type, Numeric)
    assert isinstance(table.c.frequency.type, Numeric)
    assert isinstance(table.c.power_factor.type, Numeric)
    assert table.c.meter_id.nullable is False
    assert table.c.frequency.nullable is True
    assert table.c.power_factor.nullable is True
    assert {index.name for index in table.indexes} == {
        "ix_electricity_readings_created_at",
        "ix_electricity_readings_meter_created_at",
    }

    reading = ElectricityReading(
        meter_id="METER-1",
        voltage=Decimal("230.125"),
        current=Decimal("8.500"),
        power_kw=Decimal("1.9550"),
    )
    assert reading.voltage == Decimal("230.125")


def test_master_data_migration_offline_sql_and_sqlite_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr("postgresql+psycopg://user:secret@localhost:5432/testdb"),
    )
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))

    upgrade_output = StringIO()
    with redirect_stdout(upgrade_output):
        command.upgrade(
            alembic_config,
            "0002_electricity_measurements:0003_master_data_core",
            sql=True,
        )

    upgrade_sql = upgrade_output.getvalue()
    assert "CREATE TABLE engineering_units" in upgrade_sql
    assert "CREATE TABLE measurement_parameters" in upgrade_sql
    assert "CREATE TABLE plants" in upgrade_sql
    assert "CREATE TABLE areas" in upgrade_sql
    assert "uq_areas_plant_root_name" in upgrade_sql
    assert "uq_areas_plant_parent_name" in upgrade_sql
    assert "INSERT INTO engineering_units" not in upgrade_sql
    assert "INSERT INTO measurement_parameters" not in upgrade_sql

    downgrade_output = StringIO()
    with redirect_stdout(downgrade_output):
        command.downgrade(
            alembic_config,
            "0003_master_data_core:0002_electricity_measurements",
            sql=True,
        )

    downgrade_sql = downgrade_output.getvalue()
    assert "DROP INDEX uq_areas_plant_parent_name" in downgrade_sql
    assert "DROP INDEX uq_areas_plant_root_name" in downgrade_sql
    assert "DROP TABLE areas" in downgrade_sql
    assert "DROP TABLE plants" in downgrade_sql
    assert "DROP TABLE measurement_parameters" in downgrade_sql
    assert "DROP TABLE engineering_units" in downgrade_sql

    migration = ScriptDirectory.from_config(alembic_config).get_revision(
        "0003_master_data_core"
    )
    assert migration is not None

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE electricity_measurements "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO electricity_measurements (id, marker) "
                    "VALUES (1, 'preserve')"
                )
            )

            migration_context = MigrationContext.configure(connection)
            with Operations.context(migration_context):
                migration.module.upgrade()

            inspector = inspect(connection)
            for table_name in (
                "engineering_units",
                "measurement_parameters",
                "plants",
                "areas",
                "electricity_measurements",
            ):
                assert inspector.has_table(table_name)

            with Operations.context(migration_context):
                migration.module.downgrade()

            inspector = inspect(connection)
            assert not inspector.has_table("areas")
            assert not inspector.has_table("plants")
            assert not inspector.has_table("measurement_parameters")
            assert not inspector.has_table("engineering_units")
            assert inspector.has_table("electricity_measurements")
            assert (
                connection.execute(
                    text("SELECT marker FROM electricity_measurements WHERE id = 1")
                ).scalar_one()
                == "preserve"
            )
    finally:
        engine.dispose()


def test_equipment_migration_offline_sql_and_sqlite_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr("postgresql+psycopg://user:secret@localhost:5432/testdb"),
    )
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))

    upgrade_output = StringIO()
    with redirect_stdout(upgrade_output):
        command.upgrade(
            alembic_config,
            "0003_master_data_core:0004_equipment_registry",
            sql=True,
        )

    upgrade_sql = upgrade_output.getvalue()
    assert "CREATE TABLE equipment" in upgrade_sql
    assert "uq_equipment_plant_equipment_code" in upgrade_sql
    assert "ix_equipment_plant_active" in upgrade_sql
    assert "ix_equipment_area_id" in upgrade_sql

    downgrade_output = StringIO()
    with redirect_stdout(downgrade_output):
        command.downgrade(
            alembic_config,
            "0004_equipment_registry:0003_master_data_core",
            sql=True,
        )

    downgrade_sql = downgrade_output.getvalue()
    assert "DROP INDEX ix_equipment_plant_active" in downgrade_sql
    assert "DROP TABLE equipment" in downgrade_sql

    script_dir = ScriptDirectory.from_config(alembic_config)
    migration_0003 = script_dir.get_revision("0003_master_data_core")
    migration_0004 = script_dir.get_revision("0004_equipment_registry")
    assert migration_0003 is not None
    assert migration_0004 is not None

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE electricity_measurements "
                    "(id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO electricity_measurements (id, marker) "
                    "VALUES (1, 'preserve-eq')"
                )
            )

            migration_context = MigrationContext.configure(connection)
            with Operations.context(migration_context):
                migration_0003.module.upgrade()
                migration_0004.module.upgrade()

            inspector = inspect(connection)
            assert inspector.has_table("equipment")
            assert inspector.has_table("electricity_measurements")

            with Operations.context(migration_context):
                migration_0004.module.downgrade()

            inspector = inspect(connection)
            assert not inspector.has_table("equipment")
            assert inspector.has_table("plants")
            assert inspector.has_table("areas")
            assert inspector.has_table("electricity_measurements")
            assert (
                connection.execute(
                    text("SELECT marker FROM electricity_measurements WHERE id = 1")
                ).scalar_one()
                == "preserve-eq"
            )
    finally:
        engine.dispose()
