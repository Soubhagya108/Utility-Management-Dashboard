from datetime import datetime, timedelta, timezone

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.database.base import Base


MEASUREMENTS_URL = "/api/v1/electricity/measurements"
METERS_URL = "/api/v1/electricity/meters"


def post_measurement(client: TestClient, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "plant_id": "TEST-PLANT-1",
        "equipment_id": "TEST-EQUIPMENT-1",
        "meter_id": "TEST-METER-1",
        "scope": "meter",
        "parameter": "voltage",
        "value": "230.125",
        "unit": "V",
        "timestamp": datetime(2026, 12, 15, 8, 30, tzinfo=timezone.utc),
        "quality_status": "valid",
    }
    payload.update(overrides)
    response = client.post(MEASUREMENTS_URL, json=jsonable_encoder(payload))
    assert response.status_code == 201, response.text
    return response.json()


def test_discover_meters_returns_empty_result_on_empty_database(
    client: TestClient,
) -> None:
    response = client.get(METERS_URL)

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "unresolved_measurements": 0,
    }


def test_discover_meters_aggregates_multiple_meters_parameters_and_quality_statuses(
    client: TestClient,
) -> None:
    # Meter 1: historical offline reading superseded by newer valid/missing readings
    post_measurement(
        client,
        plant_id="TEST-PLANT-1",
        equipment_id="TEST-EQ-1",
        meter_id="TEST-METER-A",
        parameter="voltage",
        value=None,
        unit="V",
        quality_status="offline",
        timestamp=datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc),
    )
    post_measurement(
        client,
        plant_id="TEST-PLANT-1",
        equipment_id="TEST-EQ-1",
        meter_id="TEST-METER-A",
        parameter="voltage",
        value="231.500",
        unit="V",
        quality_status="valid",
        timestamp=datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc),
        last_communication_at=datetime(2026, 12, 15, 7, 59, tzinfo=timezone.utc),
    )
    post_measurement(
        client,
        plant_id="TEST-PLANT-1",
        equipment_id="TEST-EQ-1",
        meter_id="TEST-METER-A",
        parameter="current",
        value=None,
        unit="A",
        quality_status="missing",
        timestamp=datetime(2026, 12, 15, 8, 5, tzinfo=timezone.utc),
    )

    # Meter 2: offline meter in Plant 2
    post_measurement(
        client,
        plant_id="TEST-PLANT-2",
        equipment_id="TEST-EQ-2",
        meter_id="TEST-METER-B",
        parameter="voltage",
        value=None,
        unit="V",
        quality_status="offline",
        timestamp=datetime(2026, 12, 15, 8, 10, tzinfo=timezone.utc),
    )

    # Plant-scoped and unresolved meter-scoped rows (must not fabricate meters)
    post_measurement(
        client,
        plant_id="TEST-PLANT-1",
        equipment_id=None,
        meter_id=None,
        scope="plant",
        parameter="active_power",
        value="120.0",
        unit="kW",
        quality_status="valid",
        timestamp=datetime(2026, 12, 15, 8, 15, tzinfo=timezone.utc),
    )
    post_measurement(
        client,
        plant_id="TEST-PLANT-1",
        equipment_id=None,
        meter_id=None,
        scope="meter",
        parameter="voltage",
        value="229.0",
        unit="V",
        quality_status="stale",
        timestamp=datetime(2026, 12, 15, 8, 20, tzinfo=timezone.utc),
    )

    response = client.get(METERS_URL)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["unresolved_measurements"] == 1
    assert [item["meter_id"] for item in body["items"]] == [
        "TEST-METER-A",
        "TEST-METER-B",
    ]

    meter_a, meter_b = body["items"]
    # Meter A has a missing parameter (not offline) and valid voltage
    assert meter_a["plant_id"] == "TEST-PLANT-1"
    assert meter_a["equipment_id"] == "TEST-EQ-1"
    assert meter_a["parameters"] == ["current", "voltage"]
    assert meter_a["quality_status"] == "missing"
    assert datetime.fromisoformat(meter_a["latest_timestamp"]) == datetime(
        2026, 12, 15, 8, 5, tzinfo=timezone.utc
    )
    assert datetime.fromisoformat(meter_a["last_communication_at"]) == datetime(
        2026, 12, 15, 7, 59, tzinfo=timezone.utc
    )

    # Meter B clearly reports offline
    assert meter_b["plant_id"] == "TEST-PLANT-2"
    assert meter_b["quality_status"] == "offline"
    assert meter_b["last_communication_at"] is None


def test_discover_meters_filters_by_plant_id(client: TestClient) -> None:
    post_measurement(client, plant_id="PLANT-1", meter_id="METER-1")
    post_measurement(client, plant_id="PLANT-2", meter_id="METER-2")
    post_measurement(
        client,
        plant_id="PLANT-2",
        equipment_id=None,
        meter_id=None,
        scope="meter",
    )

    response = client.get(METERS_URL, params={"plant_id": "PLANT-1"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["unresolved_measurements"] == 0
    assert body["items"][0]["meter_id"] == "METER-1"


def test_latest_meter_readings_selects_newest_per_parameter_and_preserves_null_and_utc(
    client: TestClient,
) -> None:
    ist = timezone(timedelta(hours=5, minutes=30))

    # Older voltage reading
    post_measurement(
        client,
        meter_id="METER-X",
        parameter="voltage",
        value="228.0",
        unit="V",
        quality_status="valid",
        timestamp=datetime(2026, 12, 15, 13, 0, tzinfo=ist),
    )
    # Two voltage readings at the exact same timestamp -> higher ID must win deterministically
    post_measurement(
        client,
        meter_id="METER-X",
        parameter="voltage",
        value="230.0",
        unit="V",
        quality_status="valid",
        timestamp=datetime(2026, 12, 15, 14, 0, tzinfo=ist),
    )
    newest_voltage = post_measurement(
        client,
        meter_id="METER-X",
        parameter="voltage",
        value="231.25",
        unit="V",
        quality_status="stale",
        timestamp=datetime(2026, 12, 15, 14, 0, tzinfo=ist),
        last_communication_at=datetime(2026, 12, 15, 13, 55, tzinfo=ist),
    )

    # Current reading with explicit null value (must not become 0)
    post_measurement(
        client,
        meter_id="METER-X",
        parameter="current",
        value=None,
        unit="A",
        quality_status="missing",
        timestamp=datetime(2026, 12, 15, 14, 15, tzinfo=ist),
    )

    # Power factor reading
    post_measurement(
        client,
        meter_id="METER-X",
        parameter="power_factor",
        value="0.96",
        unit="ratio",
        quality_status="valid",
        timestamp=datetime(2026, 12, 15, 14, 10, tzinfo=ist),
    )

    response = client.get(f"{METERS_URL}/METER-X/latest")

    assert response.status_code == 200
    body = response.json()
    assert body["meter_id"] == "METER-X"
    assert body["plant_id"] == "TEST-PLANT-1"
    assert body["equipment_id"] == "TEST-EQUIPMENT-1"
    assert body["quality_status"] == "missing"
    assert datetime.fromisoformat(body["latest_timestamp"]) == datetime(
        2026, 12, 15, 8, 45, tzinfo=timezone.utc
    )

    by_param = {item["parameter"]: item for item in body["readings"]}
    assert list(by_param) == ["current", "power_factor", "voltage"]

    assert by_param["current"]["value"] is None
    assert by_param["current"]["quality_status"] == "missing"
    assert by_param["current"]["unit"] == "A"

    assert by_param["power_factor"]["value"] == "0.96000000"
    assert by_param["power_factor"]["unit"] == "ratio"

    assert by_param["voltage"]["id"] == newest_voltage["id"]
    assert by_param["voltage"]["value"] == "231.25000000"
    assert by_param["voltage"]["quality_status"] == "stale"
    assert datetime.fromisoformat(by_param["voltage"]["timestamp"]) == datetime(
        2026, 12, 15, 8, 30, tzinfo=timezone.utc
    )


def test_latest_meter_readings_supports_plant_and_equipment_filters(
    client: TestClient,
) -> None:
    post_measurement(
        client,
        plant_id="PLANT-1",
        equipment_id="EQ-1",
        meter_id="METER-SHARED",
        parameter="voltage",
        value="230",
    )

    matching = client.get(
        f"{METERS_URL}/METER-SHARED/latest",
        params={"plant_id": "PLANT-1", "equipment_id": "EQ-1"},
    )
    non_matching = client.get(
        f"{METERS_URL}/METER-SHARED/latest",
        params={"plant_id": "PLANT-OTHER"},
    )

    assert matching.status_code == 200
    assert matching.json()["meter_id"] == "METER-SHARED"
    assert non_matching.status_code == 404


def test_latest_meter_readings_returns_not_found_for_unknown_meter_or_empty_db(
    client: TestClient,
) -> None:
    response = client.get(f"{METERS_URL}/UNKNOWN-METER/latest")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "No measurements found for the specified meter."
    }


@pytest.mark.parametrize(
    ("url", "params"),
    [
        (METERS_URL, {"unknown": "1"}),
        (METERS_URL, {"plant_id": "   "}),
        (f"{METERS_URL}/%20%20/latest", {}),
        (f"{METERS_URL}/METER-1/latest", {"unknown": "1"}),
        (f"{METERS_URL}/METER-1/latest", {"plant_id": ""}),
        (f"{METERS_URL}/METER-1/latest", {"equipment_id": "  "}),
    ],
)
def test_meter_endpoints_reject_invalid_requests(
    client: TestClient,
    url: str,
    params: dict[str, str],
) -> None:
    response = client.get(url, params=params)

    assert response.status_code == 422


@pytest.mark.parametrize("url", [METERS_URL, f"{METERS_URL}/METER-1/latest"])
def test_meter_endpoints_return_service_unavailable_when_table_is_missing(
    client: TestClient,
    test_engine: Engine,
    url: str,
) -> None:
    Base.metadata.drop_all(test_engine)

    response = client.get(url)

    assert response.status_code == 503
    assert response.json() == {"detail": "The database is unavailable."}


def test_meter_discovery_and_latest_routes_are_registered_in_openapi(
    client: TestClient,
) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]

    assert "get" in paths[METERS_URL]
    assert "get" in paths[f"{METERS_URL}/{{meter_id}}/latest"]
