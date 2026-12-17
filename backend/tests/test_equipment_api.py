from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.plant import Plant


def _seed_master_prerequisites(client: TestClient) -> None:
    client.post(
        "/api/v1/units",
        json={"unit_code": "kW", "display_symbol": "kW", "quantity_type": "power"},
    )
    client.post(
        "/api/v1/units",
        json={"unit_code": "kVA", "display_symbol": "kVA", "quantity_type": "apparent_power"},
    )
    client.post(
        "/api/v1/units",
        json={
            "unit_code": "HP",
            "display_symbol": "HP",
            "quantity_type": "power",
            "is_active": False,
        },
    )
    client.post(
        "/api/v1/plants",
        json={"plant_id": "PLANT-1", "plant_name": "Synthetic Plant One"},
    )
    client.post(
        "/api/v1/plants",
        json={"plant_id": "PLANT-2", "plant_name": "Synthetic Plant Two"},
    )
    client.post(
        "/api/v1/plants",
        json={
            "plant_id": "PLANT-INACTIVE",
            "plant_name": "Inactive Plant",
            "is_active": False,
        },
    )
    client.post(
        "/api/v1/plants/PLANT-1/areas",
        json={"area_id": "P1-AREA-1", "area_name": "Utilities"},
    )
    client.post(
        "/api/v1/plants/PLANT-1/areas",
        json={"area_id": "P1-AREA-2", "area_name": "Assembly"},
    )
    client.post(
        "/api/v1/plants/PLANT-1/areas",
        json={
            "area_id": "P1-AREA-INACTIVE",
            "area_name": "Decommissioned Bay",
            "is_active": False,
        },
    )
    client.post(
        "/api/v1/plants/PLANT-2/areas",
        json={"area_id": "P2-AREA-1", "area_name": "Utilities"},
    )


def test_equipment_creation_and_validation_rules(client: TestClient) -> None:
    _seed_master_prerequisites(client)

    # Valid equipment with plant and no area.
    plant_only = client.post(
        "/api/v1/equipment",
        json={
            "equipment_id": " EQ-PLANT-1 ",
            "equipment_code": " TR-01 ",
            "equipment_name": "Main Yard Transformer",
            "plant_id": "PLANT-1",
            "equipment_type": "transformer",
            "utility_domain": "electricity",
            "rated_capacity_value": "1000.0000",
            "rated_capacity_unit": "kVA",
            "notes": "Outdoor yard unit",
        },
    )
    assert plant_only.status_code == 201
    created = plant_only.json()
    assert created["equipment_id"] == "EQ-PLANT-1"
    assert created["equipment_code"] == "TR-01"
    assert created["area_id"] is None
    assert created["rated_capacity_value"] == "1000.0000"
    assert created["created_at"].endswith(("Z", "+00:00"))

    # Valid equipment with plant and matching area + duplicate equipment_name accepted.
    with_area = client.post(
        "/api/v1/equipment",
        json={
            "equipment_id": "EQ-AREA-1",
            "equipment_name": "Main Yard Transformer",
            "plant_id": "PLANT-1",
            "area_id": "P1-AREA-1",
            "equipment_type": "compressor",
            "utility_domain": "compressed_air",
            "rated_capacity_value": "75",
            "rated_capacity_unit": "kW",
        },
    )
    assert with_area.status_code == 201

    # Duplicate equipment_id rejected (409).
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-PLANT-1",
                "equipment_name": "Another Name",
                "plant_id": "PLANT-1",
                "equipment_type": "pump",
            },
        ).status_code
        == 409
    )

    # Duplicate equipment_code in same plant rejected (409).
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-DUP-CODE",
                "equipment_code": "TR-01",
                "equipment_name": "Second Transformer",
                "plant_id": "PLANT-1",
                "equipment_type": "transformer",
            },
        ).status_code
        == 409
    )

    # Same equipment_code in different plant accepted (201).
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-P2-1",
                "equipment_code": "TR-01",
                "equipment_name": "Plant 2 Transformer",
                "plant_id": "PLANT-2",
                "area_id": "P2-AREA-1",
                "equipment_type": "transformer",
            },
        ).status_code
        == 201
    )

    # Empty name/type/code/utility_domain rejected (422).
    for bad_payload in (
        {
            "equipment_id": "EQ-BAD-1",
            "equipment_name": "  ",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
        },
        {
            "equipment_id": "EQ-BAD-2",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "  ",
        },
        {
            "equipment_id": "EQ-BAD-3",
            "equipment_code": "   ",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
        },
        {
            "equipment_id": "EQ-BAD-4",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "utility_domain": "  ",
        },
        # Invalid / missing plant
        {
            "equipment_id": "EQ-NO-PLANT",
            "equipment_name": "Pump",
            "plant_id": "NO-SUCH-PLANT",
            "equipment_type": "pump",
        },
        # Invalid / missing area
        {
            "equipment_id": "EQ-NO-AREA",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "area_id": "NO-SUCH-AREA",
            "equipment_type": "pump",
        },
        # Cross-plant area
        {
            "equipment_id": "EQ-CROSS-AREA",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "area_id": "P2-AREA-1",
            "equipment_type": "pump",
        },
        # Inactive plant
        {
            "equipment_id": "EQ-INACT-PLANT",
            "equipment_name": "Pump",
            "plant_id": "PLANT-INACTIVE",
            "equipment_type": "pump",
        },
        # Inactive area
        {
            "equipment_id": "EQ-INACT-AREA",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "area_id": "P1-AREA-INACTIVE",
            "equipment_type": "pump",
        },
        # Inactive rated_capacity_unit
        {
            "equipment_id": "EQ-INACT-UNIT",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "rated_capacity_value": "10",
            "rated_capacity_unit": "HP",
        },
        # Unpaired capacity value / unit
        {
            "equipment_id": "EQ-UNPAIRED-1",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "rated_capacity_value": "10",
        },
        {
            "equipment_id": "EQ-UNPAIRED-2",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "rated_capacity_unit": "kW",
        },
        # Zero / negative capacity
        {
            "equipment_id": "EQ-ZERO-CAP",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "rated_capacity_value": "0",
            "rated_capacity_unit": "kW",
        },
        {
            "equipment_id": "EQ-NEG-CAP",
            "equipment_name": "Pump",
            "plant_id": "PLANT-1",
            "equipment_type": "pump",
            "rated_capacity_value": "-5",
            "rated_capacity_unit": "kW",
        },
    ):
        assert client.post("/api/v1/equipment", json=bad_payload).status_code == 422


def test_equipment_retrieval_filtering_and_pagination(client: TestClient) -> None:
    _seed_master_prerequisites(client)
    records = [
        {
            "equipment_id": "EQ-1",
            "equipment_name": "Air Compressor 1",
            "plant_id": "PLANT-1",
            "area_id": "P1-AREA-1",
            "equipment_type": "compressor",
            "utility_domain": "compressed_air",
            "is_active": True,
        },
        {
            "equipment_id": "EQ-2",
            "equipment_name": "Cooling Pump 1",
            "plant_id": "PLANT-1",
            "area_id": "P1-AREA-2",
            "equipment_type": "pump",
            "utility_domain": "water",
            "is_active": False,
        },
        {
            "equipment_id": "EQ-3",
            "equipment_name": "DG Set 1",
            "plant_id": "PLANT-2",
            "area_id": "P2-AREA-1",
            "equipment_type": "dg_set",
            "utility_domain": "diesel",
            "is_active": True,
        },
    ]
    for record in records:
        assert client.post("/api/v1/equipment", json=record).status_code == 201

    assert client.get("/api/v1/equipment/EQ-1").status_code == 200
    assert client.get("/api/v1/equipment/UNKNOWN").status_code == 404
    assert client.get("/api/v1/equipment/%20%20").status_code == 422

    by_plant = client.get("/api/v1/equipment", params={"plant_id": "PLANT-1"}).json()
    assert by_plant["total"] == 2

    by_area = client.get("/api/v1/equipment", params={"area_id": "P1-AREA-1"}).json()
    assert [item["equipment_id"] for item in by_area["items"]] == ["EQ-1"]

    by_type = client.get("/api/v1/equipment", params={"equipment_type": "pump"}).json()
    assert [item["equipment_id"] for item in by_type["items"]] == ["EQ-2"]

    by_domain = client.get(
        "/api/v1/equipment", params={"utility_domain": "diesel"}
    ).json()
    assert [item["equipment_id"] for item in by_domain["items"]] == ["EQ-3"]

    by_active = client.get("/api/v1/equipment", params={"is_active": "false"}).json()
    assert [item["equipment_id"] for item in by_active["items"]] == ["EQ-2"]

    page_1 = client.get("/api/v1/equipment", params={"limit": 2, "offset": 0}).json()
    assert page_1["total"] == 3
    assert page_1["has_more"] is True
    assert len(page_1["items"]) == 2

    page_2 = client.get("/api/v1/equipment", params={"limit": 2, "offset": 2}).json()
    assert page_2["total"] == 3
    assert page_2["has_more"] is False
    assert len(page_2["items"]) == 1


def test_equipment_patch_merged_state_and_deactivation_guards(
    client: TestClient,
    test_engine,
) -> None:
    _seed_master_prerequisites(client)

    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-1",
                "equipment_code": "ASSET-1",
                "equipment_name": "Line Pump",
                "plant_id": "PLANT-1",
                "area_id": "P1-AREA-1",
                "equipment_type": "pump",
                "utility_domain": "water",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-P2",
                "equipment_code": "ASSET-1",
                "equipment_name": "Plant 2 Pump",
                "plant_id": "PLANT-2",
                "area_id": "P2-AREA-1",
                "equipment_type": "pump",
            },
        ).status_code
        == 201
    )

    # Reject explicit NULL for non-nullable fields.
    for field_name in ("equipment_name", "plant_id", "equipment_type", "is_active"):
        assert (
            client.patch(
                "/api/v1/equipment/EQ-1",
                json={field_name: None},
            ).status_code
            == 422
        )

    # Setting rated_capacity_value alone without existing rated_capacity_unit fails (422).
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"rated_capacity_value": "25"},
        ).status_code
        == 422
    )

    # Providing both rated_capacity_value and active unit succeeds, then updating value alone succeeds.
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"rated_capacity_value": "25", "rated_capacity_unit": "kW"},
        ).status_code
        == 200
    )
    updated_val = client.patch(
        "/api/v1/equipment/EQ-1",
        json={"rated_capacity_value": "30"},
    )
    assert updated_val.status_code == 200
    assert updated_val.json()["rated_capacity_value"] == "30.0000"
    assert updated_val.json()["rated_capacity_unit"] == "kW"

    # Changing to inactive unit fails (422).
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"rated_capacity_unit": "HP"},
        ).status_code
        == 422
    )

    # Changing plant_id while retaining area_id from old plant fails (422).
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"plant_id": "PLANT-2"},
        ).status_code
        == 422
    )

    # Changing plant_id + matching area_id checks equipment_code uniqueness in target plant (409).
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"plant_id": "PLANT-2", "area_id": "P2-AREA-1"},
        ).status_code
        == 409
    )

    # Changing plant_id + matching area_id + distinct code succeeds (200).
    moved = client.patch(
        "/api/v1/equipment/EQ-1",
        json={
            "plant_id": "PLANT-2",
            "area_id": "P2-AREA-1",
            "equipment_code": "ASSET-2",
        },
    )
    assert moved.status_code == 200
    assert moved.json()["plant_id"] == "PLANT-2"

    # Move back to PLANT-1 / P1-AREA-1 for deactivation guard tests.
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"plant_id": "PLANT-1", "area_id": "P1-AREA-1"},
        ).status_code
        == 200
    )

    # Moving under inactive plant or inactive area fails (422).
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"area_id": "P1-AREA-INACTIVE"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"plant_id": "PLANT-INACTIVE", "area_id": None},
        ).status_code
        == 422
    )

    # Deactivation protection: Plant, Area, and EngineeringUnit deactivation blocked (409).
    assert (
        client.patch("/api/v1/plants/PLANT-1", json={"is_active": False}).status_code
        == 409
    )
    assert (
        client.patch("/api/v1/areas/P1-AREA-1", json={"is_active": False}).status_code
        == 409
    )
    assert client.patch("/api/v1/units/kW", json={"is_active": False}).status_code == 409

    # Deactivate dependent equipment -> Area and Unit deactivation now succeed.
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": False}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/areas/P1-AREA-1", json={"is_active": False}).status_code
        == 200
    )
    assert client.patch("/api/v1/units/kW", json={"is_active": False}).status_code == 200

    # Reactivating EQ-1 fails while area or unit is inactive (422).
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": True}).status_code
        == 422
    )
    assert (
        client.patch("/api/v1/areas/P1-AREA-1", json={"is_active": True}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": True}).status_code
        == 422
    )
    assert client.patch("/api/v1/units/kW", json={"is_active": True}).status_code == 200
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": True}).status_code
        == 200
    )

    # Deactivate P2-AREA-1 while EQ-P2 is still active -> Area blocked (409).
    assert (
        client.patch("/api/v1/areas/P2-AREA-1", json={"is_active": False}).status_code
        == 409
    )
    # Move EQ-P2 to plant-level (area_id: null) so only equipment blocks PLANT-2.
    assert (
        client.patch("/api/v1/equipment/EQ-P2", json={"area_id": None}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/areas/P2-AREA-1", json={"is_active": False}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/plants/PLANT-2", json={"is_active": False}).status_code
        == 409
    )
    assert (
        client.patch("/api/v1/equipment/EQ-P2", json={"is_active": False}).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/plants/PLANT-2", json={"is_active": False}).status_code
        == 200
    )

    # Simulate inactive plant/area in DB and verify editing active equipment under it fails (422).
    with Session(bind=test_engine) as db:
        area = db.get(Area, "P1-AREA-1")
        assert area is not None
        area.is_active = False
        db.commit()

    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"equipment_name": "Updated While Area Inactive"},
        ).status_code
        == 422
    )

    with Session(bind=test_engine) as db:
        area = db.get(Area, "P1-AREA-1")
        plant = db.get(Plant, "PLANT-1")
        unit = db.get(EngineeringUnit, "kW")
        assert area is not None and plant is not None and unit is not None
        area.is_active = True
        plant.is_active = False
        db.commit()

    assert (
        client.patch(
            "/api/v1/equipment/EQ-1",
            json={"equipment_name": "Updated While Plant Inactive"},
        ).status_code
        == 422
    )


def test_equipment_routes_openapi_and_db_error_handling(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    openapi = client.get("/openapi.json").json()
    assert "/api/v1/equipment" in openapi["paths"]
    assert "/api/v1/equipment/{equipment_id}" in openapi["paths"]
    assert "delete" not in openapi["paths"]["/api/v1/equipment/{equipment_id}"]

    def failing_scalars(*args, **kwargs):
        raise SQLAlchemyError("internal host detail")

    monkeypatch.setattr(Session, "scalars", failing_scalars)
    resp = client.get("/api/v1/equipment")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "The database is unavailable."}
