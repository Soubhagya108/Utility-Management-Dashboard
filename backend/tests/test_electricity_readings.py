from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.database.base import Base


def test_list_readings_returns_empty_list(client: TestClient) -> None:
    response = client.get("/api/v1/electricity/readings")

    assert response.status_code == 200
    assert response.json() == []


def test_create_and_list_reading(client: TestClient) -> None:
    response = client.post(
        "/api/v1/electricity/readings",
        json={
            "meter_id": " METER-1 ",
            "voltage": "230.125",
            "current": "8.500",
            "power_kw": "1.9550",
            "frequency": "50.000",
            "power_factor": "0.9500",
        },
    )

    assert response.status_code == 201
    created = response.json()
    assert created["id"] == 1
    assert created["meter_id"] == "METER-1"
    assert Decimal(created["voltage"]) == Decimal("230.125")
    assert Decimal(created["power_kw"]) == Decimal("1.9550")
    assert created["created_at"]

    readings = client.get("/api/v1/electricity/readings")
    assert readings.status_code == 200
    assert len(readings.json()) == 1
    assert readings.json()[0]["id"] == created["id"]


def test_query_failure_returns_safe_service_unavailable(
    client: TestClient,
    test_engine: Engine,
) -> None:
    Base.metadata.drop_all(test_engine)

    response = client.get("/api/v1/electricity/readings")

    assert response.status_code == 503
    assert response.json() == {"detail": "The database is unavailable."}


def test_create_reading_validates_required_and_bounded_fields(
    client: TestClient,
) -> None:
    missing_meter = client.post(
        "/api/v1/electricity/readings",
        json={"voltage": "230", "current": "2", "power_kw": "0.46"},
    )
    invalid_power_factor = client.post(
        "/api/v1/electricity/readings",
        json={
            "meter_id": "METER-1",
            "voltage": "230",
            "current": "2",
            "power_kw": "0.46",
            "power_factor": "1.1",
        },
    )

    assert missing_meter.status_code == 422
    assert invalid_power_factor.status_code == 422
