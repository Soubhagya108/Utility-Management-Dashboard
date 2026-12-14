from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import Numeric
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.electricity_measurement import ElectricityMeasurement
from app.schemas.electricity_measurement import (
    ElectricityMeasurementCreate,
    ElectricityMeasurementResponse,
)


def measurement_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "parameter": "voltage",
        "value": Decimal("415.125"),
        "unit": "V",
        "scope": "meter",
        "timestamp": datetime(2026, 12, 14, 8, 30, tzinfo=timezone.utc),
        "quality_status": "valid",
        "meter_id": "TEST-METER-1",
    }
    payload.update(overrides)
    return payload


def response_payload(**overrides: object) -> dict[str, object]:
    payload = measurement_payload(
        created_at=datetime(2026, 12, 14, 8, 31, tzinfo=timezone.utc),
        id=1,
    )
    payload.update(overrides)
    return payload


def test_create_schema_accepts_a_numeric_measurement() -> None:
    measurement = ElectricityMeasurementCreate(**measurement_payload())

    assert measurement.parameter == "voltage"
    assert measurement.value == Decimal("415.125")
    assert measurement.unit == "V"


def test_create_schema_allows_a_null_measurement_value() -> None:
    measurement = ElectricityMeasurementCreate(**measurement_payload(value=None))

    assert measurement.value is None


def test_create_schema_requires_value_key_even_when_nullable() -> None:
    payload = measurement_payload()
    payload.pop("value")

    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**payload)


@pytest.mark.parametrize(
    "quality_status",
    ["valid", "stale", "missing", "invalid", "offline"],
)
def test_create_schema_accepts_supported_quality_statuses(
    quality_status: str,
) -> None:
    measurement = ElectricityMeasurementCreate(
        **measurement_payload(quality_status=quality_status)
    )

    assert measurement.quality_status == quality_status


def test_create_schema_rejects_an_unsupported_quality_status() -> None:
    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**measurement_payload(quality_status="unknown"))


def test_create_schema_rejects_unexpected_fields() -> None:
    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**measurement_payload(unexpected="value"))


def test_create_schema_requires_parameter() -> None:
    payload = measurement_payload()
    payload.pop("parameter")

    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**payload)


def test_create_schema_requires_unit() -> None:
    payload = measurement_payload()
    payload.pop("unit")

    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**payload)


@pytest.mark.parametrize("field", ["parameter", "unit"])
def test_create_schema_rejects_blank_required_text(field: str) -> None:
    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**measurement_payload(**{field: "  "}))


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_create_schema_rejects_non_finite_values(value: str) -> None:
    with pytest.raises(ValidationError, match="finite number"):
        ElectricityMeasurementCreate(**measurement_payload(value=value))


def test_create_schema_requires_timezone_aware_timestamps() -> None:
    timestamp = datetime(
        2026,
        12,
        14,
        14,
        0,
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )
    measurement = ElectricityMeasurementCreate(
        **measurement_payload(timestamp=timestamp, last_communication_at=timestamp)
    )
    assert measurement.timestamp == timestamp
    assert measurement.last_communication_at == timestamp

    with pytest.raises(ValidationError, match="timezone-aware"):
        ElectricityMeasurementCreate(
            **measurement_payload(timestamp=datetime(2026, 12, 14, 8, 30))
        )


@pytest.mark.parametrize("field", ["timestamp", "last_communication_at"])
def test_create_schema_rejects_naive_timestamps(field: str) -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        ElectricityMeasurementCreate(
            **measurement_payload(**{field: datetime(2026, 12, 14, 8, 30)})
        )


@pytest.mark.parametrize(
    ("scope", "identifiers"),
    [
        ("plant", {"plant_id": None, "equipment_id": None, "meter_id": None}),
        (
            "equipment",
            {
                "plant_id": "TEST-PLANT",
                "equipment_id": "TEST-EQUIPMENT",
                "meter_id": None,
            },
        ),
        ("meter", {"plant_id": None, "equipment_id": None, "meter_id": None}),
    ],
)
def test_create_schema_accepts_supported_scopes(
    scope: str,
    identifiers: dict[str, str | None],
) -> None:
    measurement = ElectricityMeasurementCreate(
        **measurement_payload(scope=scope, **identifiers)
    )

    assert measurement.scope == scope


def test_create_schema_rejects_an_unsupported_scope() -> None:
    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**measurement_payload(scope="unmapped"))


@pytest.mark.parametrize(
    ("scope", "identifiers"),
    [
        ("plant", {"equipment_id": "TEST-EQUIPMENT"}),
        ("plant", {"meter_id": "TEST-METER"}),
        ("equipment", {"meter_id": "TEST-METER"}),
    ],
)
def test_create_schema_rejects_identifiers_incompatible_with_scope(
    scope: str,
    identifiers: dict[str, str],
) -> None:
    with pytest.raises(ValidationError, match="scope"):
        ElectricityMeasurementCreate(
            **measurement_payload(scope=scope, **identifiers)
        )


@pytest.mark.parametrize("field", ["plant_id", "equipment_id", "meter_id"])
def test_create_schema_rejects_blank_optional_identifiers(field: str) -> None:
    with pytest.raises(ValidationError):
        ElectricityMeasurementCreate(**measurement_payload(**{field: "  "}))


@pytest.mark.parametrize("value", [Decimal("415.125"), None])
def test_measurement_is_inserted_and_retrieved_from_sqlite(
    test_engine: Engine,
    value: Decimal | None,
) -> None:
    payload = ElectricityMeasurementCreate(**measurement_payload(value=value))
    measurement = ElectricityMeasurement(**payload.model_dump())

    with Session(test_engine, expire_on_commit=False) as session:
        session.add(measurement)
        session.commit()
        measurement_id = measurement.id
        session.expire_all()
        retrieved = session.get(ElectricityMeasurement, measurement_id)

        assert retrieved is not None
        assert retrieved.parameter == "voltage"
        assert retrieved.value == value
        assert retrieved.unit == "V"
        assert retrieved.quality_status == "valid"
        assert retrieved.meter_id == "TEST-METER-1"
        assert retrieved.created_at is not None
        # SQLite drops the timezone offset on retrieval for timezone-aware columns.
        assert retrieved.timestamp == payload.timestamp.replace(tzinfo=None)


def test_sqlite_scope_constraint_rejects_conflicting_identifiers(
    test_engine: Engine,
) -> None:
    measurement = ElectricityMeasurement(
        **measurement_payload(scope="plant", equipment_id="TEST-EQUIPMENT")
    )

    with Session(test_engine) as session:
        session.add(measurement)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_response_schema_accepts_timezone_aware_timestamps() -> None:
    response = ElectricityMeasurementResponse(**response_payload())

    assert response.timestamp.tzinfo is not None
    assert response.created_at.tzinfo is not None


@pytest.mark.parametrize(
    "field",
    ["timestamp", "last_communication_at", "created_at"],
)
def test_response_schema_rejects_naive_timestamps(field: str) -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        ElectricityMeasurementResponse(
            **response_payload(**{field: datetime(2026, 12, 14, 8, 30)})
        )


def test_response_schema_rejects_naive_timestamp_retrieved_from_sqlite(
    test_engine: Engine,
) -> None:
    payload = ElectricityMeasurementCreate(**measurement_payload())
    measurement = ElectricityMeasurement(**payload.model_dump())

    with Session(test_engine, expire_on_commit=False) as session:
        session.add(measurement)
        session.commit()
        session.expire_all()
        retrieved = session.get(ElectricityMeasurement, measurement.id)

        assert retrieved is not None
        with pytest.raises(ValidationError, match="timezone-aware"):
            ElectricityMeasurementResponse.model_validate(retrieved)


def test_measurement_model_uses_timezone_numeric_and_query_indexes() -> None:
    table = ElectricityMeasurement.__table__

    assert isinstance(table.c.value.type, Numeric)
    assert table.c.value.nullable is True
    assert table.c.scope.nullable is False
    assert table.c.timestamp.type.timezone is True
    assert table.c.last_communication_at.type.timezone is True
    assert {index.name for index in table.indexes} == {
        "ix_electricity_measurements_meter_timestamp",
        "ix_electricity_measurements_plant_timestamp",
    }
    assert {
        constraint.name
        for constraint in table.constraints
        if constraint.name is not None
    } >= {
        "ck_electricity_measurements_scope_supported",
        "ck_electricity_measurements_scope_identifier_consistency",
        "ck_electricity_measurements_quality_status_supported",
        "ck_electricity_measurements_value_finite",
    }
