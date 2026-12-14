from contextlib import redirect_stdout
from collections.abc import Generator
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import Numeric, create_engine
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
    assert "secret" not in rendered_sql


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
