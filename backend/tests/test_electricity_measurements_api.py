from datetime import datetime, timedelta, timezone

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.database.base import Base


MEASUREMENTS_URL = "/api/v1/electricity/measurements"


def measurement_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "plant_id": "TEST-PLANT-1",
        "equipment_id": "TEST-EQUIPMENT-1",
        "meter_id": "TEST-METER-1",
        "scope": "meter",
        "parameter": "voltage",
        "value": "230.125",
        "unit": "V",
        "timestamp": datetime(2026, 12, 14, 8, 30, tzinfo=timezone.utc),
        "quality_status": "valid",
    }
    payload.update(overrides)
    return payload


def create_measurement(
    client: TestClient,
    **overrides: object,
) -> dict[str, object]:
    response = post_measurement(client, measurement_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def post_measurement(
    client: TestClient,
    payload: dict[str, object],
):
    return client.post(MEASUREMENTS_URL, json=jsonable_encoder(payload))


def seed_measurements(client: TestClient) -> list[dict[str, object]]:
    return [
        create_measurement(
            client,
            plant_id="TEST-PLANT-1",
            equipment_id=None,
            meter_id=None,
            scope="plant",
            parameter="voltage",
            value="230",
            quality_status="valid",
            timestamp=datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc),
        ),
        create_measurement(
            client,
            plant_id="TEST-PLANT-1",
            equipment_id="TEST-EQUIPMENT-1",
            meter_id=None,
            scope="equipment",
            parameter="current",
            value=None,
            quality_status="stale",
            timestamp=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
        ),
        create_measurement(
            client,
            plant_id="TEST-PLANT-2",
            equipment_id="TEST-EQUIPMENT-2",
            meter_id="TEST-METER-2",
            scope="meter",
            parameter="voltage",
            value=None,
            quality_status="offline",
            timestamp=datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc),
        ),
    ]


def test_post_creates_measurement_and_returns_generated_record(
    client: TestClient,
) -> None:
    timestamp = datetime(
        2026,
        12,
        14,
        14,
        0,
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )
    last_communication_at = datetime(
        2026,
        12,
        14,
        13,
        45,
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )

    response = post_measurement(
        client,
        measurement_payload(
            timestamp=timestamp,
            last_communication_at=last_communication_at,
            unit="kW",
        ),
    )

    assert response.status_code == 201
    created = response.json()
    assert created["id"] == 1
    assert created["value"] == "230.12500000"
    assert created["unit"] == "kW"
    assert datetime.fromisoformat(created["timestamp"]) == timestamp.astimezone(
        timezone.utc
    )
    assert datetime.fromisoformat(
        created["last_communication_at"]
    ) == last_communication_at.astimezone(timezone.utc)
    assert created["created_at"]


def test_post_preserves_explicitly_null_value(client: TestClient) -> None:
    response = post_measurement(client, measurement_payload(value=None))

    assert response.status_code == 201
    assert response.json()["value"] is None


@pytest.mark.parametrize(
    "missing_field",
    ["scope", "parameter", "value", "unit", "timestamp", "quality_status"],
)
def test_post_rejects_missing_required_fields(
    client: TestClient,
    missing_field: str,
) -> None:
    payload = measurement_payload()
    payload.pop(missing_field)

    response = post_measurement(client, payload)

    assert response.status_code == 422


def test_post_rejects_invalid_quality_status(client: TestClient) -> None:
    response = post_measurement(
        client,
        measurement_payload(quality_status="unknown"),
    )

    assert response.status_code == 422


def test_post_rejects_invalid_scope(client: TestClient) -> None:
    response = post_measurement(client, measurement_payload(scope="unmapped"))

    assert response.status_code == 422


def test_post_rejects_naive_timestamp(client: TestClient) -> None:
    response = post_measurement(
        client,
        measurement_payload(timestamp="2026-12-14T08:30:00"),
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "identifiers",
    [
        {"scope": "plant", "equipment_id": "TEST-EQUIPMENT-1"},
        {"scope": "plant", "meter_id": "TEST-METER-1"},
        {"scope": "equipment", "meter_id": "TEST-METER-1"},
    ],
)
def test_post_rejects_scope_identifier_conflicts(
    client: TestClient,
    identifiers: dict[str, str],
) -> None:
    response = post_measurement(
        client,
        measurement_payload(**identifiers),
    )

    assert response.status_code == 422


def test_post_rejects_unexpected_json_fields(client: TestClient) -> None:
    response = post_measurement(
        client,
        measurement_payload(unexpected_field="should-fail"),
    )

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert len(errors) == 1
    assert errors[0]["type"] == "extra_forbidden"
    assert errors[0]["loc"] == ["body", "unexpected_field"]


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "not-a-number"])
def test_post_rejects_invalid_and_non_finite_values(
    client: TestClient,
    value: str,
) -> None:
    response = post_measurement(client, measurement_payload(value=value))

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert errors[0]["loc"] == ["body", "value"]


@pytest.mark.parametrize(
    "value",
    [
        "12345678901234567.12345678",  # 25 total digits (max_digits=24)
        "1.123456789",  # 9 decimal places (decimal_places=8)
    ],
)
def test_post_rejects_decimal_precision_overflow(
    client: TestClient,
    value: str,
) -> None:
    response = post_measurement(client, measurement_payload(value=value))

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert errors[0]["loc"] == ["body", "value"]


def test_get_returns_all_measurements_in_stable_order(client: TestClient) -> None:
    created = seed_measurements(client)

    response = client.get(MEASUREMENTS_URL)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 100
    assert body["offset"] == 0
    assert body["has_more"] is False
    assert [row["id"] for row in body["items"]] == [
        created[2]["id"],
        created[1]["id"],
        created[0]["id"],
    ]


@pytest.mark.parametrize(
    ("filter_name", "filter_value", "expected_parameter"),
    [
        ("plant_id", "TEST-PLANT-1", None),
        ("equipment_id", "TEST-EQUIPMENT-1", "current"),
        ("meter_id", "TEST-METER-2", "voltage"),
        ("parameter", "current", "current"),
        ("quality_status", "stale", "current"),
        ("scope", "equipment", "current"),
    ],
)
def test_get_filters_measurements(
    client: TestClient,
    filter_name: str,
    filter_value: str,
    expected_parameter: str | None,
) -> None:
    seed_measurements(client)

    response = client.get(
        MEASUREMENTS_URL,
        params={filter_name: filter_value},
    )

    assert response.status_code == 200
    items = response.json()["items"]
    parameters = {row["parameter"] for row in items}
    if expected_parameter is None:
        assert parameters == {"voltage", "current"}
        assert response.json()["total"] == 2
    else:
        assert parameters == {expected_parameter}
        assert response.json()["total"] == 1


def test_get_applies_multiple_filters_together(client: TestClient) -> None:
    seed_measurements(client)

    response = client.get(
        MEASUREMENTS_URL,
        params={
            "plant_id": "TEST-PLANT-1",
            "scope": "equipment",
            "parameter": "current",
            "quality_status": "stale",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["has_more"] is False
    assert len(body["items"]) == 1
    assert body["items"][0]["parameter"] == "current"


def test_get_filters_by_inclusive_time_range(client: TestClient) -> None:
    seed_measurements(client)

    response = client.get(
        MEASUREMENTS_URL,
        params={
            "start_time": "2026-12-14T14:00:00+05:30",
            "end_time": "2026-12-14T15:30:00+05:30",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert {row["parameter"] for row in body["items"]} == {"current", "voltage"}
    assert len(body["items"]) == 2


def test_get_returns_empty_envelope_when_no_measurements_match(
    client: TestClient,
) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={"plant_id": "TEST-PLANT-DOES-NOT-EXIST"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 100,
        "offset": 0,
        "has_more": False,
    }


def test_get_paginates_across_multiple_pages_and_final_page(
    client: TestClient,
) -> None:
    created = seed_measurements(client)

    first_page = client.get(MEASUREMENTS_URL, params={"limit": 1, "offset": 0})
    second_page = client.get(MEASUREMENTS_URL, params={"limit": 1, "offset": 1})
    final_single_page = client.get(MEASUREMENTS_URL, params={"limit": 1, "offset": 2})
    partial_final_page = client.get(MEASUREMENTS_URL, params={"limit": 2, "offset": 2})

    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["limit"] == 1
    assert first_page.json()["offset"] == 0
    assert first_page.json()["has_more"] is True
    assert [row["id"] for row in first_page.json()["items"]] == [created[2]["id"]]

    assert second_page.status_code == 200
    assert second_page.json()["total"] == 3
    assert second_page.json()["limit"] == 1
    assert second_page.json()["offset"] == 1
    assert second_page.json()["has_more"] is True
    assert [row["id"] for row in second_page.json()["items"]] == [created[1]["id"]]

    assert final_single_page.status_code == 200
    assert final_single_page.json()["total"] == 3
    assert final_single_page.json()["limit"] == 1
    assert final_single_page.json()["offset"] == 2
    assert final_single_page.json()["has_more"] is False
    assert [row["id"] for row in final_single_page.json()["items"]] == [
        created[0]["id"]
    ]

    assert partial_final_page.status_code == 200
    assert partial_final_page.json()["total"] == 3
    assert partial_final_page.json()["limit"] == 2
    assert partial_final_page.json()["offset"] == 2
    assert partial_final_page.json()["has_more"] is False
    assert [row["id"] for row in partial_final_page.json()["items"]] == [
        created[0]["id"]
    ]


def test_get_pagination_computes_filtered_total_across_pages(
    client: TestClient,
) -> None:
    created = seed_measurements(client)

    first_page = client.get(
        MEASUREMENTS_URL,
        params={"plant_id": "TEST-PLANT-1", "limit": 1, "offset": 0},
    )
    second_page = client.get(
        MEASUREMENTS_URL,
        params={"plant_id": "TEST-PLANT-1", "limit": 1, "offset": 1},
    )

    assert first_page.status_code == 200
    assert first_page.json()["total"] == 2
    assert first_page.json()["has_more"] is True
    assert [row["id"] for row in first_page.json()["items"]] == [created[1]["id"]]

    assert second_page.status_code == 200
    assert second_page.json()["total"] == 2
    assert second_page.json()["has_more"] is False
    assert [row["id"] for row in second_page.json()["items"]] == [created[0]["id"]]


def test_get_pagination_handles_offset_beyond_available_records(
    client: TestClient,
) -> None:
    seed_measurements(client)

    response = client.get(
        MEASUREMENTS_URL,
        params={"limit": 50, "offset": 10},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 3,
        "limit": 50,
        "offset": 10,
        "has_more": False,
    }


def test_get_uses_id_as_tiebreaker_for_equal_timestamps(
    client: TestClient,
) -> None:
    timestamp = datetime(2026, 12, 14, 8, 30, tzinfo=timezone.utc)
    first = create_measurement(client, timestamp=timestamp)
    second = create_measurement(client, timestamp=timestamp)

    response = client.get(MEASUREMENTS_URL)

    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert [row["id"] for row in response.json()["items"]] == [
        second["id"],
        first["id"],
    ]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
def test_get_rejects_invalid_pagination(
    client: TestClient,
    params: dict[str, int],
) -> None:
    response = client.get(MEASUREMENTS_URL, params=params)

    assert response.status_code == 422


def test_get_rejects_naive_time_filters(client: TestClient) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={"start_time": "2026-12-14T08:30:00"},
    )

    assert response.status_code == 422


def test_get_rejects_start_time_after_end_time(client: TestClient) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={
            "start_time": "2026-12-14T10:00:00+00:00",
            "end_time": "2026-12-14T08:00:00+00:00",
        },
    )

    assert response.status_code == 422


def test_get_rejects_unknown_query_parameters(client: TestClient) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={"unknown_filter": "value"},
    )

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert len(errors) == 1
    assert errors[0]["type"] == "extra_forbidden"
    assert errors[0]["loc"] == ["query", "unknown_filter"]


@pytest.mark.parametrize(
    ("filter_name", "filter_value"),
    [
        ("scope", "unmapped"),
        ("quality_status", "unknown"),
    ],
)
def test_get_rejects_invalid_enum_filters(
    client: TestClient,
    filter_name: str,
    filter_value: str,
) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={filter_name: filter_value},
    )

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert errors[0]["loc"] == ["query", filter_name]


@pytest.mark.parametrize(
    "filter_name",
    ["plant_id", "equipment_id", "meter_id", "parameter"],
)
@pytest.mark.parametrize("blank_value", ["", "   "])
def test_get_rejects_blank_identifier_filters(
    client: TestClient,
    filter_name: str,
    blank_value: str,
) -> None:
    response = client.get(
        MEASUREMENTS_URL,
        params={filter_name: blank_value},
    )

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert errors[0]["loc"] == ["query", filter_name]


def test_post_returns_bad_request_and_rolls_back_on_integrity_error(
    client: TestClient,
    test_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with test_engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TRIGGER reject_measurement_insert "
                "BEFORE INSERT ON electricity_measurements "
                "BEGIN "
                "SELECT RAISE(ABORT, 'internal constraint detail should never leak'); "
                "END;"
            )
        )

    rollback_calls = 0
    original_rollback = Session.rollback

    def tracked_rollback(session: Session) -> None:
        nonlocal rollback_calls
        rollback_calls += 1
        original_rollback(session)

    monkeypatch.setattr(Session, "rollback", tracked_rollback)

    response = post_measurement(client, measurement_payload())

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Measurement violates a database integrity constraint."
    }
    assert "internal constraint detail" not in response.text
    assert rollback_calls == 1

    with Session(test_engine) as session:
        assert session.execute(
            text("SELECT COUNT(*) FROM electricity_measurements")
        ).scalar_one() == 0


@pytest.mark.parametrize("method", ["get", "post"])
def test_endpoints_return_service_unavailable_when_database_table_is_missing(
    client: TestClient,
    test_engine: Engine,
    method: str,
) -> None:
    Base.metadata.drop_all(test_engine)

    if method == "get":
        response = client.get(MEASUREMENTS_URL)
    else:
        response = post_measurement(client, measurement_payload())

    assert response.status_code == 503
    assert response.json() == {"detail": "The database is unavailable."}


def test_measurement_and_legacy_routes_are_registered_in_openapi(
    client: TestClient,
) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]

    assert "get" in paths[MEASUREMENTS_URL]
    assert "post" in paths[MEASUREMENTS_URL]
    assert "get" in paths["/api/v1/electricity/readings"]
    assert "post" in paths["/api/v1/electricity/readings"]
    query_parameters = {
        parameter["name"]
        for parameter in paths[MEASUREMENTS_URL]["get"]["parameters"]
        if parameter["in"] == "query"
    }
    assert query_parameters == {
        "plant_id",
        "equipment_id",
        "meter_id",
        "parameter",
        "quality_status",
        "scope",
        "start_time",
        "end_time",
        "limit",
        "offset",
    }
