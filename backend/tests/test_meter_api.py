from datetime import datetime, timezone

from fastapi.testclient import TestClient


def _seed_prerequisites(client: TestClient) -> None:
    assert (
        client.post(
            "/api/v1/units",
            json={
                "unit_code": "kWh",
                "display_symbol": "kWh",
                "quantity_type": "energy",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/units",
            json={
                "unit_code": "Wh",
                "display_symbol": "Wh",
                "quantity_type": "energy",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/units",
            json={
                "unit_code": "kVAh",
                "display_symbol": "kVAh",
                "quantity_type": "apparent_energy",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/units",
            json={
                "unit_code": "Nm3/hr",
                "display_symbol": "Nm³/hr",
                "quantity_type": "normalized_flow_rate",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/units",
            json={
                "unit_code": "L/hr",
                "display_symbol": "L/hr",
                "quantity_type": "volume_flow_rate",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/parameters",
            json={
                "parameter_code": "active_energy",
                "display_name": "Active Energy",
                "utility_type": "electricity",
                "default_unit_code": "kWh",
                "value_semantics": "cumulative_register",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/parameters",
            json={
                "parameter_code": "air_flow",
                "display_name": "Compressed Air Flow",
                "utility_type": "compressed_air",
                "default_unit_code": "Nm3/hr",
                "value_semantics": "instantaneous",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants",
            json={"plant_id": "PLT-1", "plant_name": "Plant One"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants",
            json={"plant_id": "PLT-2", "plant_name": "Plant Two"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLT-1/areas",
            json={"area_id": "AREA-1", "area_name": "Utility Bay"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLT-2/areas",
            json={"area_id": "AREA-2", "area_name": "Boiler Bay"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-1",
                "equipment_name": "Air Compressor 1",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "equipment_type": "compressor",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-2",
                "equipment_name": "Air Compressor 2",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "equipment_type": "compressor",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/equipment",
            json={
                "equipment_id": "EQ-P2",
                "equipment_name": "Plant 2 Pump",
                "plant_id": "PLT-2",
                "area_id": "AREA-2",
                "equipment_type": "pump",
            },
        ).status_code
        == 201
    )


def test_telemetry_source_crud_and_deactivation_guard(client: TestClient) -> None:
    _seed_prerequisites(client)

    bad_influx = client.post(
        "/api/v1/telemetry-sources",
        json={
            "source_id": "SRC-BAD",
            "source_name": "Missing Bucket",
            "source_type": "influxdb_v2",
        },
    )
    assert bad_influx.status_code == 422

    created = client.post(
        "/api/v1/telemetry-sources",
        json={
            "source_id": "SRC-INFLUX-MAIN",
            "source_name": "Plant 1 InfluxDB",
            "source_type": "influxdb_v2",
            "influx_org": "plant-ops",
            "influx_bucket": "utility_raw",
            "default_timezone": "Asia/Kolkata",
        },
    )
    assert created.status_code == 201
    assert created.json()["source_id"] == "SRC-INFLUX-MAIN"

    listed = client.get(
        "/api/v1/telemetry-sources",
        params={"source_type": "influxdb_v2", "is_active": True},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    fetched = client.get("/api/v1/telemetry-sources/SRC-INFLUX-MAIN")
    assert fetched.status_code == 200
    assert fetched.json()["influx_bucket"] == "utility_raw"

    patched = client.patch(
        "/api/v1/telemetry-sources/SRC-INFLUX-MAIN",
        json={"notes": "Primary historian connection profile"},
    )
    assert patched.status_code == 200
    assert patched.json()["notes"] == "Primary historian connection profile"


def test_meter_lifecycle_links_hierarchy_and_plant_total_guards(
    client: TestClient,
) -> None:
    _seed_prerequisites(client)

    # Disallow production utility type
    prod_resp = client.post(
        "/api/v1/meters",
        json={
            "meter_id": "MTR-PROD",
            "meter_name": "Line Output",
            "utility_type": "production",
            "scope_type": "plant",
            "plant_id": "PLT-1",
        },
    )
    assert prod_resp.status_code == 422

    # Disallow sub_feeder / dg_incomer / solar_incomer / equipment_meter in plant total
    for bad_role in ("sub_feeder", "dg_incomer", "solar_incomer", "equipment_meter"):
        bad_total = client.post(
            "/api/v1/meters",
            json={
                "meter_id": f"MTR-BAD-{bad_role}",
                "meter_name": "Invalid Plant Total",
                "utility_type": "electricity",
                "scope_type": "area",
                "meter_role": bad_role,
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "include_in_plant_total": True,
            },
        )
        assert bad_total.status_code == 422

    # Register main plant grid incomer
    main_resp = client.post(
        "/api/v1/meters",
        json={
            "meter_id": "MTR-MAIN",
            "meter_code": "EL-MAIN",
            "meter_name": "Grid Incomer 1",
            "utility_type": "electricity",
            "scope_type": "plant",
            "meter_role": "grid_incomer",
            "plant_id": "PLT-1",
            "include_in_plant_total": True,
        },
    )
    assert main_resp.status_code == 201

    # Register equipment meter & multi-equipment meter
    eq_meter = client.post(
        "/api/v1/meters",
        json={
            "meter_id": "MTR-COMP-1",
            "meter_code": "EL-C1",
            "meter_name": "Compressor 1 Feeder",
            "utility_type": "electricity",
            "scope_type": "equipment",
            "meter_role": "equipment_meter",
            "plant_id": "PLT-1",
            "area_id": "AREA-1",
            "parent_meter_id": "MTR-MAIN",
            "include_in_plant_total": False,
        },
    )
    assert eq_meter.status_code == 201

    # Circular parent rejected on PATCH
    circ = client.patch(
        "/api/v1/meters/MTR-MAIN",
        json={"parent_meter_id": "MTR-COMP-1"},
    )
    assert circ.status_code == 422

    # scope_type='equipment' rejects > 1 linked equipment asset
    too_many = client.put(
        "/api/v1/meters/MTR-COMP-1/equipment",
        json={
            "links": [
                {"equipment_id": "EQ-1", "relationship_role": "monitored_load"},
                {"equipment_id": "EQ-2", "relationship_role": "monitored_load"},
            ]
        },
    )
    assert too_many.status_code == 422

    # Cross-plant equipment link rejected
    cross_plant = client.put(
        "/api/v1/meters/MTR-COMP-1/equipment",
        json={"links": [{"equipment_id": "EQ-P2"}]},
    )
    assert cross_plant.status_code == 422

    # Valid equipment link succeeds
    linked = client.put(
        "/api/v1/meters/MTR-COMP-1/equipment",
        json={"links": [{"equipment_id": "EQ-1", "relationship_role": "monitored_load"}]},
    )
    assert linked.status_code == 200
    assert len(linked.json()["equipment_links"]) == 1

    # Filter meters by equipment_id
    by_eq = client.get("/api/v1/meters", params={"equipment_id": "EQ-1"})
    assert by_eq.status_code == 200
    assert [item["meter_id"] for item in by_eq.json()["items"]] == ["MTR-COMP-1"]

    # Shared multi_equipment meter allows multiple links
    shared = client.post(
        "/api/v1/meters",
        json={
            "meter_id": "MTR-AIR-HDR",
            "meter_name": "Shared Compressor Header",
            "utility_type": "compressed_air",
            "scope_type": "multi_equipment",
            "plant_id": "PLT-1",
            "area_id": "AREA-1",
        },
    )
    assert shared.status_code == 201
    shared_linked = client.put(
        "/api/v1/meters/MTR-AIR-HDR/equipment",
        json={
            "links": [
                {"equipment_id": "EQ-1", "relationship_role": "monitored_supply"},
                {"equipment_id": "EQ-2", "relationship_role": "monitored_supply"},
            ]
        },
    )
    assert shared_linked.status_code == 200
    assert len(shared_linked.json()["equipment_links"]) == 2


def test_meter_parameter_mappings_overlap_units_and_deactivation_guards(
    client: TestClient,
) -> None:
    _seed_prerequisites(client)

    assert (
        client.post(
            "/api/v1/telemetry-sources",
            json={
                "source_id": "SRC-1",
                "source_name": "Primary Influx",
                "source_type": "influxdb_v2",
                "influx_org": "org1",
                "influx_bucket": "bkt1",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/telemetry-sources",
            json={
                "source_id": "SRC-2",
                "source_name": "Backup Historian",
                "source_type": "postgresql_measurements",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-EL-1",
                "meter_name": "Main Plant Incomer",
                "utility_type": "electricity",
                "scope_type": "plant",
                "meter_role": "grid_incomer",
                "plant_id": "PLT-1",
                "include_in_plant_total": True,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CA-1",
                "meter_name": "Compressed Air Header",
                "utility_type": "compressed_air",
                "scope_type": "area",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
            },
        ).status_code
        == 201
    )

    # Create cumulative register parameter on MTR-EL-1
    mp_resp = client.post(
        "/api/v1/meters/MTR-EL-1/parameters",
        json={
            "parameter_code": "active_energy",
            "target_unit_code": "kWh",
            "reading_mode": "cumulative_register",
            "register_max_value": "999999.9999",
            "rollover_threshold_ratio": "0.9000",
            "reset_policy": "rollover_wrap",
            "boundary_tolerance_seconds": 300,
            "expected_interval_seconds": 60,
            "freshness_stale_seconds": 180,
            "offline_timeout_seconds": 600,
        },
    )
    assert mp_resp.status_code == 201
    mp_id = mp_resp.json()["id"]

    # Reject sign_handling via extra='forbid'
    bad_sign = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-1",
            "sign_handling": "positive_only",
        },
    )
    assert bad_sign.status_code == 422

    # Reject incompatible quantity_type (kVAh -> kWh)
    bad_unit = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-1",
            "source_measurement": "elec",
            "source_field": "kvah",
            "source_unit_code": "kVAh",
        },
    )
    assert bad_unit.status_code == 422

    # Also verify split flow families: L/hr (volume_flow_rate) vs Nm3/hr (normalized_flow_rate)
    ca_param = client.post(
        "/api/v1/meters/MTR-CA-1/parameters",
        json={
            "parameter_code": "air_flow",
            "target_unit_code": "Nm3/hr",
            "reading_mode": "instantaneous",
        },
    )
    assert ca_param.status_code == 201
    ca_param_id = ca_param.json()["id"]
    bad_flow_unit = client.post(
        f"/api/v1/meters/MTR-CA-1/parameters/{ca_param_id}/mappings",
        json={
            "source_id": "SRC-1",
            "source_measurement": "air",
            "source_field": "flow_lph",
            "source_unit_code": "L/hr",
        },
    )
    assert bad_flow_unit.status_code == 422

    # Historical mapping [2026-01-01, 2026-06-01) at priority 1
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat()
    t1 = datetime(2026, 6, 1, tzinfo=timezone.utc).isoformat()
    t_mid = datetime(2026, 4, 1, tzinfo=timezone.utc).isoformat()

    m_hist = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-1",
            "priority": 1,
            "effective_from": t0,
            "effective_to": t1,
            "source_measurement": "elec_v1",
            "source_field": "wh_total",
            "source_tag_filters": {"meter": "M1"},
            "source_unit_code": "Wh",
            "conversion_factor": "0.001",
            "conversion_offset": "0",
            "mapping_status": "verified",
        },
    )
    assert m_hist.status_code == 201

    # Adjacent non-overlapping mapping [2026-06-01, None) at priority 1 succeeds
    m_cur = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-1",
            "priority": 1,
            "effective_from": t1,
            "source_measurement": "elec_v2",
            "source_field": "kwh_total",
            "source_unit_code": "kWh",
            "conversion_factor": "1",
            "mapping_status": "mapped",
        },
    )
    assert m_cur.status_code == 201

    # Overlapping mapping at priority 1 rejected with 409
    m_overlap = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-1",
            "priority": 1,
            "effective_from": t_mid,
            "source_measurement": "elec_overlap",
            "source_field": "kwh",
        },
    )
    assert m_overlap.status_code == 409

    # Priority 2 fallback mapping with overlapping effective window succeeds
    m_fallback = client.post(
        f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-2",
            "priority": 2,
            "effective_from": t_mid,
            "source_measurement": "legacy_pg",
            "source_field": "kwh",
            "source_unit_code": "kWh",
        },
    )
    assert m_fallback.status_code == 201

    # Deactivation guards across Plant, Area, TelemetrySource, MeasurementParameter, EngineeringUnit, MeterParameter
    assert (
        client.patch("/api/v1/plants/PLT-1", json={"is_active": False}).status_code
        == 409
    )
    assert (
        client.patch("/api/v1/areas/AREA-1", json={"is_active": False}).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/telemetry-sources/SRC-1", json={"is_active": False}
        ).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/parameters/active_energy", json={"is_active": False}
        ).status_code
        == 409
    )
    assert (
        client.patch("/api/v1/units/Wh", json={"is_active": False}).status_code == 409
    )
    assert (
        client.patch(
            f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}",
            json={"is_active": False},
        ).status_code
        == 409
    )

    # Deactivating equipment EQ-1 blocked while active MTR-COMP-1 is linked
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-COMP-LINK",
                "meter_name": "Comp Meter",
                "utility_type": "electricity",
                "scope_type": "equipment",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
            },
        ).status_code
        == 201
    )
    assert (
        client.put(
            "/api/v1/meters/MTR-COMP-LINK/equipment",
            json={"links": [{"equipment_id": "EQ-1"}]},
        ).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": False}).status_code
        == 409
    )

    # Deactivating child-holding meter parent blocked; child first then parent succeeds
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CHILD",
                "meter_name": "Child Feeder",
                "utility_type": "electricity",
                "scope_type": "area",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "parent_meter_id": "MTR-EL-1",
            },
        ).status_code
        == 201
    )
    assert (
        client.patch("/api/v1/meters/MTR-EL-1", json={"is_active": False}).status_code
        == 409
    )
    assert (
        client.patch("/api/v1/meters/MTR-CHILD", json={"is_active": False}).status_code
        == 200
    )
    # MTR-EL-1 still has active MeterParameter
    assert (
        client.patch("/api/v1/meters/MTR-EL-1", json={"is_active": False}).status_code
        == 409
    )

    # Deactivate mappings, then parameter, then Wh unit and SRC-1 succeed
    for m_id in (m_hist.json()["id"], m_cur.json()["id"], m_fallback.json()["id"]):
        assert (
            client.patch(
                f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}/mappings/{m_id}",
                json={"is_active": False},
            ).status_code
            == 200
        )
    assert (
        client.patch("/api/v1/units/Wh", json={"is_active": False}).status_code == 200
    )
    assert (
        client.patch(
            "/api/v1/telemetry-sources/SRC-1", json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/meters/MTR-EL-1/parameters/{mp_id}",
            json={"is_active": False},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/parameters/active_energy", json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.patch("/api/v1/meters/MTR-EL-1", json={"is_active": False}).status_code
        == 200
    )


def test_meter_reactivation_hierarchy_plant_totals_and_patch_rules(
    client: TestClient,
) -> None:
    _seed_prerequisites(client)

    # Active plant-total ancestor blocks active descendant with include_in_plant_total=True
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-ROOT-TOT",
                "meter_code": "M-100",
                "meter_name": "Plant Root Incomer",
                "utility_type": "electricity",
                "scope_type": "plant",
                "meter_role": "grid_incomer",
                "plant_id": "PLT-1",
                "include_in_plant_total": True,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CHILD-TOT-FAIL",
                "meter_name": "Area Incomer Under Root",
                "utility_type": "electricity",
                "scope_type": "area",
                "meter_role": "area_incomer",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "parent_meter_id": "MTR-ROOT-TOT",
                "include_in_plant_total": True,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CHILD-AREA",
                "meter_name": "Area Feeder",
                "utility_type": "electricity",
                "scope_type": "area",
                "meter_role": "area_incomer",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "parent_meter_id": "MTR-ROOT-TOT",
                "include_in_plant_total": False,
            },
        ).status_code
        == 201
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-CHILD-AREA",
            json={"include_in_plant_total": True},
        ).status_code
        == 422
    )

    # Reverse direction: parent cannot enable plant total when active child already has it
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-PARENT-OFF",
                "meter_name": "Disabled Total Parent",
                "utility_type": "water",
                "scope_type": "plant",
                "meter_role": "grid_incomer",
                "plant_id": "PLT-1",
                "include_in_plant_total": False,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CHILD-ON",
                "meter_name": "Active Area Total",
                "utility_type": "water",
                "scope_type": "area",
                "meter_role": "area_incomer",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
                "parent_meter_id": "MTR-PARENT-OFF",
                "include_in_plant_total": True,
            },
        ).status_code
        == 201
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-PARENT-OFF",
            json={"include_in_plant_total": True},
        ).status_code
        == 422
    )

    # Standalone plant-total meter cannot reparent under active plant-total ancestor
    standalone = client.post(
        "/api/v1/meters",
        json={
            "meter_id": "MTR-STANDALONE-TOT",
            "meter_name": "Standalone Area Meter",
            "utility_type": "electricity",
            "scope_type": "area",
            "meter_role": "area_incomer",
            "plant_id": "PLT-1",
            "area_id": "AREA-1",
            "include_in_plant_total": True,
        },
    )
    assert standalone.status_code == 201
    assert (
        client.patch(
            "/api/v1/meters/MTR-STANDALONE-TOT",
            json={"parent_meter_id": "MTR-ROOT-TOT"},
        ).status_code
        == 422
    )

    # meter_code uniqueness per plant & NULL coexistence
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-DUP-CODE",
                "meter_code": "M-100",
                "meter_name": "Dup Code In Plant 1",
                "utility_type": "electricity",
                "scope_type": "area",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-P2-SAME-CODE",
                "meter_code": "M-100",
                "meter_name": "Same Code In Plant 2",
                "utility_type": "electricity",
                "scope_type": "plant",
                "plant_id": "PLT-2",
            },
        ).status_code
        == 201
    )

    # Equipment link rules, clearing, PATCH scope/plant checks, and meter reactivation guard
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-EQ-MULTI",
                "meter_name": "Shared Load Meter",
                "utility_type": "electricity",
                "scope_type": "multi_equipment",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
            },
        ).status_code
        == 201
    )
    # Non-equipment meter rejects links
    assert (
        client.put(
            "/api/v1/meters/MTR-CHILD-AREA/equipment",
            json={"links": [{"equipment_id": "EQ-1"}]},
        ).status_code
        == 422
    )
    # Duplicate equipment in single PUT rejected
    assert (
        client.put(
            "/api/v1/meters/MTR-EQ-MULTI/equipment",
            json={"links": [{"equipment_id": "EQ-1"}, {"equipment_id": "EQ-1"}]},
        ).status_code
        == 422
    )
    # Link 2 equipment assets
    assert (
        client.put(
            "/api/v1/meters/MTR-EQ-MULTI/equipment",
            json={"links": [{"equipment_id": "EQ-1"}, {"equipment_id": "EQ-2"}]},
        ).status_code
        == 200
    )
    # Reject shrinking scope_type to 'equipment' while 2 links exist, or changing to 'area', or changing plant
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI",
            json={"scope_type": "equipment"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI",
            json={"scope_type": "area"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI",
            json={"plant_id": "PLT-2", "area_id": "AREA-2"},
        ).status_code
        == 422
    )

    # Deactivate meter -> deactivate EQ-1 -> reactivation of meter must be blocked (422)
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI", json={"is_active": False}
        ).status_code
        == 200
    )
    # Inactive meter cannot attach equipment links
    assert (
        client.put(
            "/api/v1/meters/MTR-EQ-MULTI/equipment",
            json={"links": [{"equipment_id": "EQ-1"}]},
        ).status_code
        == 422
    )
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": False}).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI", json={"is_active": True}
        ).status_code
        == 422
    )
    # Re-activating EQ-1 allows meter reactivation, and PUT links=[] clears links cleanly
    assert (
        client.patch("/api/v1/equipment/EQ-1", json={"is_active": True}).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/meters/MTR-EQ-MULTI", json={"is_active": True}
        ).status_code
        == 200
    )
    cleared = client.put("/api/v1/meters/MTR-EQ-MULTI/equipment", json={"links": []})
    assert cleared.status_code == 200
    assert cleared.json()["equipment_links"] == []


def test_cumulative_parameter_and_mapping_completeness_patch_validation(
    client: TestClient,
) -> None:
    from datetime import datetime, timezone

    _seed_prerequisites(client)
    assert (
        client.post(
            "/api/v1/units",
            json={"unit_code": "state", "display_symbol": "state", "quantity_type": "state"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/parameters",
            json={
                "parameter_code": "run_state",
                "display_name": "Run State",
                "utility_type": "compressed_air",
                "default_unit_code": "state",
                "value_semantics": "state_flag",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/telemetry-sources",
            json={
                "source_id": "SRC-A",
                "source_name": "Influx A",
                "source_type": "influxdb_v2",
                "influx_org": "org-a",
                "influx_bucket": "bkt-a",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/telemetry-sources",
            json={
                "source_id": "SRC-B",
                "source_name": "Manual Source",
                "source_type": "manual",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-E1",
                "meter_name": "Incomer E1",
                "utility_type": "electricity",
                "scope_type": "plant",
                "plant_id": "PLT-1",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-CA1",
                "meter_name": "Compressor Air Meter",
                "utility_type": "compressed_air",
                "scope_type": "area",
                "plant_id": "PLT-1",
                "area_id": "AREA-1",
            },
        ).status_code
        == 201
    )

    # rollover_wrap without register_max_value rejected
    assert (
        client.post(
            "/api/v1/meters/MTR-E1/parameters",
            json={
                "parameter_code": "active_energy",
                "target_unit_code": "kWh",
                "reading_mode": "cumulative_register",
                "reset_policy": "rollover_wrap",
            },
        ).status_code
        == 422
    )
    # Cumulative settings on interval_delta or instantaneous rejected
    assert (
        client.post(
            "/api/v1/meters/MTR-E1/parameters",
            json={
                "parameter_code": "active_energy",
                "target_unit_code": "kWh",
                "reading_mode": "interval_delta",
                "register_max_value": "1000",
            },
        ).status_code
        == 422
    )
    # Incompatible value_semantics vs reading_mode rejected
    assert (
        client.post(
            "/api/v1/meters/MTR-E1/parameters",
            json={
                "parameter_code": "active_energy",
                "target_unit_code": "kWh",
                "reading_mode": "instantaneous",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/meters/MTR-CA1/parameters",
            json={
                "parameter_code": "air_flow",
                "target_unit_code": "Nm3/hr",
                "reading_mode": "cumulative_register",
                "register_max_value": "5000",
            },
        ).status_code
        == 422
    )

    # Valid cumulative parameter created; PATCH cross-field checks
    mp = client.post(
        "/api/v1/meters/MTR-E1/parameters",
        json={
            "parameter_code": "active_energy",
            "target_unit_code": "kWh",
            "reading_mode": "cumulative_register",
            "register_max_value": "99999",
            "rollover_threshold_ratio": "0.9",
            "reset_policy": "rollover_wrap",
            "freshness_stale_seconds": 300,
            "offline_timeout_seconds": 600,
        },
    )
    assert mp.status_code == 201
    mp_id = mp.json()["id"]

    # Clearing register_max_value while reset_policy remains rollover_wrap rejected
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}",
            json={"register_max_value": None},
        ).status_code
        == 422
    )
    # Switching reading_mode to interval_delta without clearing cumulative settings rejected
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}",
            json={"reading_mode": "interval_delta"},
        ).status_code
        == 422
    )
    # Merged offline < stale rejected
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}",
            json={"offline_timeout_seconds": 120},
        ).status_code
        == 422
    )

    # Mapping completeness: draft can be incomplete; mapped/verified requires fields + numeric unit
    draft = client.post(
        f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings",
        json={"source_id": "SRC-A", "priority": 1, "mapping_status": "draft"},
    )
    assert draft.status_code == 201
    draft_id = draft.json()["id"]

    assert (
        client.post(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings",
            json={
                "source_id": "SRC-A",
                "priority": 2,
                "mapping_status": "mapped",
                "source_measurement": "elec",
                "source_field": "kwh",
                "source_data_type": "float",
            },
        ).status_code
        == 422
    )
    # Promoting incomplete draft to verified rejected
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{draft_id}",
            json={"mapping_status": "verified"},
        ).status_code
        == 422
    )
    # Setting full metadata and promoting succeeds
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat()
    t1 = datetime(2026, 6, 1, tzinfo=timezone.utc).isoformat()
    t2 = datetime(2026, 3, 1, tzinfo=timezone.utc).isoformat()
    t_bad = datetime(2025, 12, 1, tzinfo=timezone.utc).isoformat()
    promoted = client.patch(
        f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{draft_id}",
        json={
            "source_measurement": "elec_main",
            "source_field": "wh_import",
            "source_unit_code": "Wh",
            "conversion_factor": "0.001",
            "effective_from": t0,
            "effective_to": t1,
            "mapping_status": "verified",
        },
    )
    assert promoted.status_code == 200
    assert promoted.json()["mapping_status"] == "verified"

    # Non-numeric boolean verified mapping does not require source_unit_code
    state_mp = client.post(
        f"/api/v1/meters/MTR-CA1/parameters",
        json={
            "parameter_code": "run_state",
            "target_unit_code": "state",
            "reading_mode": "state_flag",
        },
    )
    assert state_mp.status_code == 201
    state_map = client.post(
        f"/api/v1/meters/MTR-CA1/parameters/{state_mp.json()['id']}/mappings",
        json={
            "source_id": "SRC-A",
            "source_measurement": "comp_state",
            "source_field": "is_running",
            "source_data_type": "boolean",
            "mapping_status": "verified",
        },
    )
    assert state_map.status_code == 201

    # Merged-state PATCH checks on mapping: effective_from >= effective_to rejected,
    # unit family incompatibility on target_unit_code/source_unit_code rejected,
    # priority overlap rejected (409), and reactivation against inactive source rejected
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{draft_id}",
            json={"effective_to": t_bad},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{draft_id}",
            json={"source_unit_code": "kVAh"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}",
            json={"target_unit_code": "kVAh"},
        ).status_code
        == 422
    )

    p2_map = client.post(
        f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings",
        json={
            "source_id": "SRC-B",
            "priority": 2,
            "effective_from": t2,
            "source_measurement": "manual_log",
            "source_field": "kwh",
            "source_unit_code": "kWh",
            "mapping_status": "mapped",
        },
    )
    assert p2_map.status_code == 201
    p2_id = p2_map.json()["id"]
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{p2_id}",
            json={"priority": 1},
        ).status_code
        == 409
    )

    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{p2_id}",
            json={"is_active": False},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/telemetry-sources/SRC-B", json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/meters/MTR-E1/parameters/{mp_id}/mappings/{p2_id}",
            json={"is_active": True},
        ).status_code
        == 422
    )


def test_step3_telemetry_source_patch_pagination_not_found_and_db_errors(
    client: TestClient,
    monkeypatch,
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    _seed_prerequisites(client)

    for idx in range(1, 4):
        assert (
            client.post(
                "/api/v1/telemetry-sources",
                json={
                    "source_id": f"SRC-{idx}",
                    "source_name": f"Source {idx}",
                    "source_type": "manual",
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/meters",
                json={
                    "meter_id": f"MTR-{idx}",
                    "meter_name": f"Meter {idx}",
                    "utility_type": "electricity",
                    "scope_type": "plant",
                    "plant_id": "PLT-1",
                },
            ).status_code
            == 201
        )

    # TelemetrySource PATCH: duplicate name (409), switching to influxdb_v2 without org/bucket (422)
    assert (
        client.patch(
            "/api/v1/telemetry-sources/SRC-1",
            json={"source_name": "Source 2"},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/telemetry-sources/SRC-1",
            json={"source_type": "influxdb_v2"},
        ).status_code
        == 422
    )

    # Pagination checks
    src_page = client.get(
        "/api/v1/telemetry-sources", params={"limit": 2, "offset": 0}
    )
    assert src_page.status_code == 200
    assert src_page.json()["total"] == 3
    assert len(src_page.json()["items"]) == 2
    assert src_page.json()["has_more"] is True

    mtr_page = client.get("/api/v1/meters", params={"limit": 2, "offset": 2})
    assert mtr_page.status_code == 200
    assert mtr_page.json()["total"] == 3
    assert len(mtr_page.json()["items"]) == 1
    assert mtr_page.json()["has_more"] is False

    # 404 & 422 blank path-ID checks
    assert client.get("/api/v1/telemetry-sources/MISSING").status_code == 404
    assert client.get("/api/v1/telemetry-sources/%20%20").status_code == 422
    assert client.get("/api/v1/meters/MISSING").status_code == 404
    assert client.get("/api/v1/meters/%20%20").status_code == 422
    assert client.get("/api/v1/meters/MISSING/parameters").status_code == 404
    assert (
        client.get("/api/v1/meters/MTR-1/parameters/9999/mappings").status_code == 404
    )

    # Nested read DB error maps cleanly to 503 via _db_read_guard
    def _boom(*args, **kwargs):
        raise SQLAlchemyError("simulated read failure")

    monkeypatch.setattr("sqlalchemy.orm.Session.get", _boom)
    assert client.get("/api/v1/meters/MTR-1/parameters").status_code == 503

