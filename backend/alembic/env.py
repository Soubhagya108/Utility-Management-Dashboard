from alembic import context
from sqlalchemy import create_engine, pool

from app.database.base import Base
from app.database.session import get_database_url
from app.models.area import Area  # noqa: F401
from app.models.electricity_measurement import ElectricityMeasurement  # noqa: F401
from app.models.electricity_reading import ElectricityReading  # noqa: F401
from app.models.engineering_unit import EngineeringUnit  # noqa: F401
from app.models.equipment import Equipment  # noqa: F401
from app.models.measurement_parameter import MeasurementParameter  # noqa: F401
from app.models.meter import (  # noqa: F401
    Meter,
    MeterEquipmentLink,
    MeterParameter,
    MeterParameterMapping,
)
from app.models.plant import Plant  # noqa: F401
from app.models.telemetry_persistence import (  # noqa: F401
    CumulativeRegisterInterval,
    NormalizedTelemetrySample,
    QuarantinedTelemetryRecord,
    TelemetryIngestionJob,
    TelemetrySourceObservation,
)
from app.models.telemetry_source import TelemetrySource  # noqa: F401


config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    database_url = get_database_url()
    context.configure(
        url=database_url.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    database_url = get_database_url()
    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,
        pool_pre_ping=True,
    )

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
