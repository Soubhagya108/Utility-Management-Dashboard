from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.plant import Plant


def test_engineering_units_crud_and_deactivation_guard(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/units",
        json={
            "unit_code": " kWh ",
            "display_symbol": "kWh",
            "quantity_type": "energy",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["unit_code"] == "kWh"
    assert created["is_active"] is True
    assert created["created_at"].endswith(("Z", "+00:00"))

    duplicate_resp = client.post(
        "/api/v1/units",
        json={
            "unit_code": "kWh",
            "display_symbol": "kWh",
            "quantity_type": "energy",
        },
    )
    assert duplicate_resp.status_code == 409

    client.post(
        "/api/v1/units",
        json={
            "unit_code": "kW",
            "display_symbol": "kW",
            "quantity_type": "power",
            "is_active": False,
        },
    )

    list_resp = client.get("/api/v1/units", params={"quantity_type": "energy"})
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    active_resp = client.get("/api/v1/units", params={"is_active": "true"})
    assert active_resp.status_code == 200
    assert [item["unit_code"] for item in active_resp.json()["items"]] == ["kWh"]

    get_resp = client.get("/api/v1/units/kWh")
    assert get_resp.status_code == 200
    assert get_resp.json()["display_symbol"] == "kWh"

    # Bind an active parameter to kWh; deactivating kWh must be blocked.
    assert (
        client.post(
            "/api/v1/parameters",
            json={
                "parameter_code": "energy_consumption",
                "display_name": "Active Energy",
                "utility_type": "electricity",
                "default_unit_code": "kWh",
                "value_semantics": "cumulative_register",
            },
        ).status_code
        == 201
    )
    blocked_unit_deactivate = client.patch(
        "/api/v1/units/kWh",
        json={"is_active": False},
    )
    assert blocked_unit_deactivate.status_code == 409

    # Deactivating the parameter allows deactivating the unit.
    assert (
        client.patch(
            "/api/v1/parameters/energy_consumption",
            json={"is_active": False},
        ).status_code
        == 200
    )
    patch_resp = client.patch(
        "/api/v1/units/kWh",
        json={"display_symbol": "kW·h", "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["display_symbol"] == "kW·h"
    assert patch_resp.json()["is_active"] is False

    # Reactivating the parameter while kWh is inactive (even omitting default_unit_code) must fail.
    blocked_param_reactivate = client.patch(
        "/api/v1/parameters/energy_consumption",
        json={"is_active": True},
    )
    assert blocked_param_reactivate.status_code == 422

    # Reactivating the unit restores parameter reactivation.
    assert client.patch("/api/v1/units/kWh", json={"is_active": True}).status_code == 200
    assert (
        client.patch(
            "/api/v1/parameters/energy_consumption",
            json={"is_active": True},
        ).status_code
        == 200
    )

    assert client.get("/api/v1/units/UNKNOWN").status_code == 404
    assert client.get("/api/v1/units/%20%20").status_code == 422


def test_measurement_parameters_crud_and_unit_validation(client: TestClient) -> None:
    missing_unit_resp = client.post(
        "/api/v1/parameters",
        json={
            "parameter_code": "power_factor",
            "display_name": "Power Factor",
            "utility_type": "electricity",
            "default_unit_code": "ratio",
            "value_semantics": "instantaneous",
        },
    )
    assert missing_unit_resp.status_code == 422

    client.post(
        "/api/v1/units",
        json={
            "unit_code": "ratio",
            "display_symbol": "ratio",
            "quantity_type": "power_factor",
            "is_active": False,
        },
    )
    inactive_unit_resp = client.post(
        "/api/v1/parameters",
        json={
            "parameter_code": "power_factor",
            "display_name": "Power Factor",
            "utility_type": "electricity",
            "default_unit_code": "ratio",
            "value_semantics": "instantaneous",
        },
    )
    assert inactive_unit_resp.status_code == 422

    client.patch("/api/v1/units/ratio", json={"is_active": True})
    create_resp = client.post(
        "/api/v1/parameters",
        json={
            "parameter_code": "power_factor",
            "display_name": "Power Factor",
            "utility_type": "electricity",
            "default_unit_code": "ratio",
            "value_semantics": "instantaneous",
            "min_valid_value": "0",
            "max_valid_value": "1",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["parameter_code"] == "power_factor"

    duplicate_resp = client.post(
        "/api/v1/parameters",
        json={
            "parameter_code": "power_factor",
            "display_name": "Power Factor",
            "utility_type": "electricity",
            "default_unit_code": "ratio",
            "value_semantics": "instantaneous",
        },
    )
    assert duplicate_resp.status_code == 409

    bad_bounds_patch = client.patch(
        "/api/v1/parameters/power_factor",
        json={"min_valid_value": "2"},
    )
    assert bad_bounds_patch.status_code == 422

    patch_resp = client.patch(
        "/api/v1/parameters/power_factor",
        json={"display_name": "Line Power Factor", "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["display_name"] == "Line Power Factor"
    assert patch_resp.json()["is_active"] is False

    list_resp = client.get(
        "/api/v1/parameters",
        params={"utility_type": "electricity", "is_active": "false"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert client.get("/api/v1/parameters/power_factor").status_code == 200
    assert client.get("/api/v1/parameters/unknown").status_code == 404


def test_plants_crud_pagination_and_deactivation_guard(client: TestClient) -> None:
    p1 = client.post(
        "/api/v1/plants",
        json={
            "plant_id": "SYN-PLANT-A",
            "plant_code": "SPA",
            "plant_name": "Synthetic Plant A",
            "timezone": "Asia/Kolkata",
            "location": "Industrial Zone A",
        },
    )
    assert p1.status_code == 201
    assert p1.json()["plant_code"] == "SPA"

    dup_id = client.post(
        "/api/v1/plants",
        json={
            "plant_id": "SYN-PLANT-A",
            "plant_code": "SPB",
            "plant_name": "Duplicate ID",
        },
    )
    assert dup_id.status_code == 409

    dup_code = client.post(
        "/api/v1/plants",
        json={
            "plant_id": "SYN-PLANT-B",
            "plant_code": "SPA",
            "plant_name": "Duplicate Code",
        },
    )
    assert dup_code.status_code == 409

    p2 = client.post(
        "/api/v1/plants",
        json={
            "plant_id": "SYN-PLANT-B",
            "plant_code": "SPB",
            "plant_name": "Synthetic Plant B",
            "is_active": False,
        },
    )
    assert p2.status_code == 201

    page_1 = client.get("/api/v1/plants", params={"limit": 1, "offset": 0})
    assert page_1.status_code == 200
    assert page_1.json()["total"] == 2
    assert page_1.json()["has_more"] is True
    assert len(page_1.json()["items"]) == 1

    active_only = client.get("/api/v1/plants", params={"is_active": "true"})
    assert active_only.status_code == 200
    assert [item["plant_id"] for item in active_only.json()["items"]] == [
        "SYN-PLANT-A"
    ]

    patch_resp = client.patch(
        "/api/v1/plants/SYN-PLANT-A",
        json={"plant_name": "Synthetic Plant Alpha", "timezone": "UTC"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["plant_name"] == "Synthetic Plant Alpha"
    assert patch_resp.json()["timezone"] == "UTC"

    conflict_patch = client.patch(
        "/api/v1/plants/SYN-PLANT-A",
        json={"plant_code": "SPB"},
    )
    assert conflict_patch.status_code == 409

    # Plant deactivation must fail while an active area exists under it.
    assert (
        client.post(
            "/api/v1/plants/SYN-PLANT-A/areas",
            json={"area_id": "SPA-AREA-1", "area_name": "Utilities"},
        ).status_code
        == 201
    )
    blocked_plant_deactivate = client.patch(
        "/api/v1/plants/SYN-PLANT-A",
        json={"is_active": False},
    )
    assert blocked_plant_deactivate.status_code == 409

    # After deactivating the area, deactivating the plant succeeds.
    assert (
        client.patch(
            "/api/v1/areas/SPA-AREA-1",
            json={"is_active": False},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/plants/SYN-PLANT-A",
            json={"is_active": False},
        ).status_code
        == 200
    )

    assert client.get("/api/v1/plants/SYN-PLANT-A").status_code == 200
    assert client.get("/api/v1/plants/MISSING").status_code == 404


def test_areas_sibling_uniqueness_hierarchy_and_strict_deactivation_rules(
    client: TestClient,
    test_engine,
) -> None:
    client.post(
        "/api/v1/plants",
        json={"plant_id": "PLANT-1", "plant_name": "Plant One"},
    )
    client.post(
        "/api/v1/plants",
        json={"plant_id": "PLANT-2", "plant_name": "Plant Two"},
    )
    client.post(
        "/api/v1/plants",
        json={
            "plant_id": "PLANT-INACTIVE",
            "plant_name": "Inactive Plant",
            "is_active": False,
        },
    )

    # Inactive plant must reject new child area registration.
    assert (
        client.post(
            "/api/v1/plants/PLANT-INACTIVE/areas",
            json={"area_id": "AREA-INACT-P", "area_name": "Blocked Area"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/plants/NO-PLANT/areas",
            json={"area_id": "AREA-X", "area_name": "Area X"},
        ).status_code
        == 404
    )

    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-BLOCK-A",
                "area_name": "Machining Block",
                "area_type": "department",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-BLOCK-B",
                "area_name": "Assembly Block",
                "area_type": "department",
            },
        ).status_code
        == 201
    )

    # Duplicate root area name in same plant is rejected (409).
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={"area_id": "P1-BLOCK-A-DUP", "area_name": "Machining Block"},
        ).status_code
        == 409
    )

    # Child areas under different parents CAN share the same area_name.
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-A-LINE1",
                "area_name": "Line 1",
                "parent_area_id": "P1-BLOCK-A",
                "area_type": "line",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-B-LINE1",
                "area_name": "Line 1",
                "parent_area_id": "P1-BLOCK-B",
                "area_type": "line",
            },
        ).status_code
        == 201
    )

    # Duplicate child area name under the SAME parent is rejected (409).
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-A-LINE1-DUP",
                "area_name": "Line 1",
                "parent_area_id": "P1-BLOCK-A",
                "area_type": "line",
            },
        ).status_code
        == 409
    )

    # Moving P1-B-LINE1 ("Line 1") under P1-BLOCK-A (which already has "Line 1") -> 409.
    assert (
        client.patch(
            "/api/v1/areas/P1-B-LINE1",
            json={"parent_area_id": "P1-BLOCK-A"},
        ).status_code
        == 409
    )

    # Duplicate names across different plants are allowed.
    assert (
        client.post(
            "/api/v1/plants/PLANT-2/areas",
            json={"area_id": "P2-ROOT", "area_name": "Machining Block"},
        ).status_code
        == 201
    )

    # Grandchild for multi-hop circular test.
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-A-CELL1",
                "area_name": "Cell 1",
                "parent_area_id": "P1-A-LINE1",
                "area_type": "line",
            },
        ).status_code
        == 201
    )

    # Cross-plant parent rejected.
    assert (
        client.post(
            "/api/v1/plants/PLANT-2/areas",
            json={
                "area_id": "P2-CROSS",
                "area_name": "Cross Plant",
                "parent_area_id": "P1-BLOCK-A",
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/areas/P2-ROOT",
            json={"parent_area_id": "P1-BLOCK-A"},
        ).status_code
        == 422
    )

    # Self-reference and circular hierarchy rejected.
    assert (
        client.patch(
            "/api/v1/areas/P1-BLOCK-A",
            json={"parent_area_id": "P1-BLOCK-A"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/areas/P1-BLOCK-A",
            json={"parent_area_id": "P1-A-CELL1"},
        ).status_code
        == 422
    )

    # Deactivating parent area while active child exists must fail (409).
    assert (
        client.patch(
            "/api/v1/areas/P1-A-LINE1",
            json={"is_active": False},
        ).status_code
        == 409
    )

    # Deactivate leaf first, then parent area.
    assert (
        client.patch("/api/v1/areas/P1-A-CELL1", json={"is_active": False}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/areas/P1-A-LINE1", json={"is_active": False}).status_code
        == 200
    )

    # Inactive parent area cannot accept new child areas or reparented active areas.
    assert (
        client.post(
            "/api/v1/plants/PLANT-1/areas",
            json={
                "area_id": "P1-BLOCKED-CHILD",
                "area_name": "Blocked Child",
                "parent_area_id": "P1-A-LINE1",
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/areas/P1-B-LINE1",
            json={"parent_area_id": "P1-A-LINE1"},
        ).status_code
        == 422
    )

    # Simulate pre-existing inactive plant via DB and verify active area edits/reparenting
    # and inactive area reactivation under it are blocked (422).
    with Session(bind=test_engine) as db:
        plant = db.get(Plant, "PLANT-1")
        assert plant is not None
        plant.is_active = False
        db.commit()

    assert (
        client.patch(
            "/api/v1/areas/P1-B-LINE1",
            json={"area_name": "Line 1 Renamed"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/areas/P1-B-LINE1",
            json={"parent_area_id": "P1-BLOCK-A"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/areas/P1-A-LINE1",
            json={"is_active": True},
        ).status_code
        == 422
    )

    list_resp = client.get(
        "/api/v1/plants/PLANT-1/areas",
        params={"parent_area_id": "P1-BLOCK-B"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert client.get("/api/v1/areas/P1-BLOCK-A").status_code == 200
    assert client.get("/api/v1/areas/UNKNOWN").status_code == 404


def test_master_data_routes_openapi_cors_and_db_error_handling(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    openapi = client.get("/openapi.json").json()
    for path in (
        "/api/v1/units",
        "/api/v1/units/{unit_code}",
        "/api/v1/parameters",
        "/api/v1/parameters/{parameter_code}",
        "/api/v1/plants",
        "/api/v1/plants/{plant_id}",
        "/api/v1/plants/{plant_id}/areas",
        "/api/v1/areas/{area_id}",
    ):
        assert path in openapi["paths"]

    cors_patch_ok = client.options(
        "/api/v1/plants/PLANT-1",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert cors_patch_ok.status_code == 200

    def failing_scalars(*args, **kwargs):
        raise SQLAlchemyError("internal host detail")

    monkeypatch.setattr(Session, "scalars", failing_scalars)
    resp = client.get("/api/v1/units")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "The database is unavailable."}
