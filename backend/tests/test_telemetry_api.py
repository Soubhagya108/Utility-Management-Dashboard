from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.endpoints.telemetry import get_telemetry_provider_hook
from app.core.config import settings
from app.database.session import get_db
from app.main import app
from app.models.area import Area
from app.models.electricity_measurement import ElectricityMeasurement
from app.models.equipment import Equipment
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.telemetry_ingestion import (
    ProviderBatchResponse,
    ProviderSourceError,
    TelemetryBatchRequest,
)
from app.schemas.telemetry_orchestration import TelemetryEvaluationApiRequest


def _seed_api_master_data(client: TestClient) -> dict[str, int]:
    assert (
        client.post(
            "/api/v1/units",
            json={"unit_code": "kWh", "display_symbol": "kWh", "quantity_type": "energy"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/units",
            json={"unit_code": "Wh", "display_symbol": "Wh", "quantity_type": "energy"},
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
                "min_valid_value": "0",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants",
            json={"plant_id": "PLT-API-1", "plant_name": "Synthetic API Plant 1"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants",
            json={"plant_id": "PLT-API-2", "plant_name": "Synthetic API Plant 2"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLT-API-1/areas",
            json={"area_id": "AREA-API-1", "area_name": "Process"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/plants/PLT-API-2/areas",
            json={"area_id": "AREA-API-2", "area_name": "Other"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/telemetry-sources",
            json={
                "source_id": "SRC-API-1",
                "source_name": "Synthetic API Source",
                "source_type": "influxdb_v2",
                "influx_org": "syn-org",
                "influx_bucket": "syn-bucket",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-API-MAIN",
                "meter_name": "Synthetic API Main",
                "utility_type": "electricity",
                "scope_type": "plant",
                "plant_id": "PLT-API-1",
                "include_in_plant_total": True,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/meters",
            json={
                "meter_id": "MTR-API-SUB",
                "meter_name": "Synthetic API Sub",
                "utility_type": "electricity",
                "scope_type": "area",
                "plant_id": "PLT-API-1",
                "area_id": "AREA-API-1",
                "parent_meter_id": "MTR-API-MAIN",
                "include_in_plant_total": False,
            },
        ).status_code
        == 201
    )

    mp_main_res = client.post(
        "/api/v1/meters/MTR-API-MAIN/parameters",
        json={
            "parameter_code": "active_energy",
            "target_unit_code": "kWh",
            "reading_mode": "cumulative_register",
            "reset_policy": "rollover_wrap",
            "register_max_value": "1000",
            "rollover_threshold_ratio": "0.9000",
            "expected_interval_seconds": 900,
            "freshness_stale_seconds": 1800,
            "offline_timeout_seconds": 3600,
        },
    )
    assert mp_main_res.status_code == 201
    mp_main_id = mp_main_res.json()["id"]

    assert (
        client.post(
            f"/api/v1/meters/MTR-API-MAIN/parameters/{mp_main_id}/mappings",
            json={
                "source_id": "SRC-API-1",
                "priority": 1,
                "source_measurement": "syn_meas",
                "source_field": "wh_total",
                "source_unit_code": "Wh",
                "conversion_factor": "0.001",
                "mapping_status": "verified",
            },
        ).status_code
        == 201
    )

    mp_sub_res = client.post(
        "/api/v1/meters/MTR-API-SUB/parameters",
        json={
            "parameter_code": "active_energy",
            "target_unit_code": "kWh",
            "reading_mode": "cumulative_register",
            "expected_interval_seconds": 900,
            "freshness_stale_seconds": 1800,
            "offline_timeout_seconds": 3600,
        },
    )
    assert mp_sub_res.status_code == 201
    mp_sub_id = mp_sub_res.json()["id"]

    assert (
        client.post(
            f"/api/v1/meters/MTR-API-SUB/parameters/{mp_sub_id}/mappings",
            json={
                "source_id": "SRC-API-1",
                "priority": 1,
                "source_measurement": "syn_sub",
                "source_field": "kwh_sub",
                "source_unit_code": "kWh",
                "mapping_status": "verified",
            },
        ).status_code
        == 201
    )

    return {"mp_main_id": mp_main_id, "mp_sub_id": mp_sub_id}


def _snapshot_counts(engine: Engine) -> dict[str, int]:
    with Session(bind=engine) as db:
        return {
            "plants": db.scalar(select(func.count()).select_from(Plant)) or 0,
            "areas": db.scalar(select(func.count()).select_from(Area)) or 0,
            "equipment": db.scalar(select(func.count()).select_from(Equipment)) or 0,
            "sources": db.scalar(select(func.count()).select_from(TelemetrySource)) or 0,
            "meters": db.scalar(select(func.count()).select_from(Meter)) or 0,
            "meter_parameters": db.scalar(select(func.count()).select_from(MeterParameter)) or 0,
            "mappings": db.scalar(select(func.count()).select_from(MeterParameterMapping)) or 0,
            "electricity_measurements": db.scalar(
                select(func.count()).select_from(ElectricityMeasurement)
            )
            or 0,
        }


def test_router_registration_openapi_and_provenance(client: TestClient) -> None:
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/v1/telemetry/evaluate" in paths
    assert "post" in paths["/api/v1/telemetry/evaluate"]
    assert "200" in paths["/api/v1/telemetry/evaluate"]["post"]["responses"]


def test_successful_synthetic_caller_supplied_and_read_only_sql_guarantee(
    client: TestClient,
    test_engine: Engine,
) -> None:
    ids = _seed_api_master_data(client)
    before_counts = _snapshot_counts(test_engine)

    write_statements: list[str] = []

    def _detect_writes(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        normalized = statement.lstrip().upper()
        if not normalized.startswith("SELECT"):
            write_statements.append(statement)

    t0 = "2026-12-01T10:00:00Z"
    t1 = "2026-12-01T10:15:00Z"

    base_payload = {
        "evaluation": {
            "plant_id": "PLT-API-1",
            "scope": "plant",
            "parameter_codes": ["active_energy"],
            "start_time_utc": t0,
            "end_time_utc": "2026-12-01T10:30:00Z",
            "evaluated_at_utc": t1,
            "aggregation_windows": [
                {"start_time_utc": t0, "end_time_utc": t1}
            ],
        },
        "raw_records": [
            {
                "meter_parameter_id": ids["mp_main_id"],
                "source_id": "SRC-API-1",
                "timestamp": t0,
                "raw_value": 980000,
                "raw_unit_code": "Wh",
            },
            {
                "meter_parameter_id": ids["mp_main_id"],
                "source_id": "SRC-API-1",
                "timestamp": t1,
                "raw_value": 20000,
                "raw_unit_code": "Wh",
            },
            {
                "meter_parameter_id": ids["mp_sub_id"],
                "source_id": "SRC-API-1",
                "timestamp": t0,
                "raw_value": 100,
                "raw_unit_code": "kWh",
            },
            {
                "meter_parameter_id": ids["mp_sub_id"],
                "source_id": "SRC-API-1",
                "timestamp": t1,
                "raw_value": 115,
                "raw_unit_code": "kWh",
            },
        ],
        "submission_origin": "synthetic_demo",
    }

    event.listen(test_engine, "before_cursor_execute", _detect_writes)
    try:
        resp_syn = client.post("/api/v1/telemetry/evaluate", json=base_payload)
        assert resp_syn.status_code == 200
        body_syn = resp_syn.json()
        assert body_syn["provenance"]["data_origin"] == "synthetic_demo"
        assert body_syn["provenance"]["is_live_plant_telemetry"] is False
        assert body_syn["provenance"]["persisted_to_database"] is False
        assert body_syn["provenance"]["master_data_source"] == "database_registry"
        assert "not acquire or verify live plant telemetry" in body_syn["provenance"]["notice"]
        assert body_syn["result"]["orchestration_status"] == "complete"
        assert Decimal(body_syn["result"]["aggregates"][0]["total_value"]) == Decimal("40")

        caller_payload = dict(base_payload, submission_origin="caller_supplied")
        resp_caller = client.post("/api/v1/telemetry/evaluate", json=caller_payload)
        assert resp_caller.status_code == 200
        body_caller = resp_caller.json()
        assert body_caller["provenance"]["data_origin"] == "caller_supplied"
        assert body_caller["provenance"]["is_live_plant_telemetry"] is False
        assert body_caller["provenance"]["persisted_to_database"] is False
    finally:
        event.remove(test_engine, "before_cursor_execute", _detect_writes)

    assert write_statements == []
    assert _snapshot_counts(test_engine) == before_counts


def test_http_422_404_and_503_cases_preserve_db_state(
    client: TestClient,
    test_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = _seed_api_master_data(client)
    before_counts = _snapshot_counts(test_engine)

    t0 = "2026-12-02T10:00:00Z"
    t1 = "2026-12-02T10:30:00Z"

    # 1. 422: naive timestamp
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "start_time_utc": "2026-12-02T10:00:00",
                    "end_time_utc": t1,
                    "evaluated_at_utc": t1,
                }
            },
        ).status_code
        == 422
    )

    # 2. 422: extra field / arbitrary provider_errors rejected on public payload
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "start_time_utc": t0,
                    "end_time_utc": t1,
                    "evaluated_at_utc": t1,
                },
                "provider_errors": [
                    {"source_id": "SRC-API-1", "error_code": "x", "message": "x"}
                ],
            },
        ).status_code
        == 422
    )

    # 3. 422: invalid scope combination & cross-plant area
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "scope": "area",
                    "area_id": "AREA-API-2",
                    "start_time_utc": t0,
                    "end_time_utc": t1,
                    "evaluated_at_utc": t1,
                }
            },
        ).status_code
        == 422
    )

    # 4. 404: missing plant / area / root meter / target meter_parameter_id
    for eval_body in (
        {
            "plant_id": "PLT-MISSING",
            "start_time_utc": t0,
            "end_time_utc": t1,
            "evaluated_at_utc": t1,
        },
        {
            "plant_id": "PLT-API-1",
            "scope": "subtree",
            "root_meter_id": "MTR-MISSING",
            "start_time_utc": t0,
            "end_time_utc": t1,
            "evaluated_at_utc": t1,
        },
        {
            "plant_id": "PLT-API-1",
            "target_meter_parameter_ids": [999999],
            "start_time_utc": t0,
            "end_time_utc": t1,
            "evaluated_at_utc": t1,
        },
    ):
        assert (
            client.post("/api/v1/telemetry/evaluate", json={"evaluation": eval_body}).status_code
            == 404
        )

    assert _snapshot_counts(test_engine) == before_counts

    # 5. 503: simulated SQLAlchemyError inside session
    class _FailingSession:
        def get(self, *_args: object, **_kwargs: object) -> object:
            raise SQLAlchemyError("simulated connection loss")

    prev_override = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = lambda: _FailingSession()
    try:
        resp_503 = client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "target_meter_parameter_ids": [ids["mp_main_id"]],
                    "start_time_utc": t0,
                    "end_time_utc": t1,
                    "evaluated_at_utc": t1,
                }
            },
        )
        assert resp_503.status_code == 503
    finally:
        app.dependency_overrides[get_db] = prev_override

    # 6. 503: unconfigured database_url when dependency override is absent
    saved = app.dependency_overrides.pop(get_db, None)
    monkeypatch.setattr(settings, "database_url", None)
    try:
        resp_unconfigured = client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "start_time_utc": t0,
                    "end_time_utc": t1,
                    "evaluated_at_utc": t1,
                }
            },
        )
        assert resp_unconfigured.status_code == 503
    finally:
        if saved is not None:
            app.dependency_overrides[get_db] = saved


def test_partial_degraded_and_invalid_hierarchy_api_responses(
    client: TestClient,
    test_engine: Engine,
) -> None:
    ids = _seed_api_master_data(client)
    t0 = "2026-12-03T10:00:00Z"
    t1 = "2026-12-03T10:15:00Z"
    t2 = "2026-12-03T10:30:00Z"

    # 1. Partial evaluation when target window has no usable telemetry
    partial_resp = client.post(
        "/api/v1/telemetry/evaluate",
        json={
            "evaluation": {
                "plant_id": "PLT-API-1",
                "scope": "plant",
                "parameter_codes": ["active_energy"],
                "start_time_utc": t0,
                "end_time_utc": t2,
                "evaluated_at_utc": t1,
                "aggregation_windows": [{"start_time_utc": t0, "end_time_utc": t1}],
            }
        },
    )
    assert partial_resp.status_code == 200
    assert partial_resp.json()["result"]["orchestration_status"] == "partial"
    assert partial_resp.json()["result"]["aggregates"][0]["quality_state"] == "unavailable"
    assert partial_resp.json()["result"]["aggregates"][0]["total_value"] is None

    # 2. Controlled internal provider hook simulates degraded provider errors cleanly -> 200 OK degraded
    class _FailingAdapter:
        def fetch_telemetry_batch(self, req: TelemetryBatchRequest) -> ProviderBatchResponse:
            return ProviderBatchResponse(
                source_id=req.source_id,
                start_time_utc=req.start_time_utc,
                end_time_utc=req.end_time_utc,
                records=[],
                errors=[
                    ProviderSourceError(
                        source_id=req.source_id,
                        error_code="timeout",
                        message="Simulated internal provider error",
                    )
                ],
                is_partial=True,
            )

    class _MockHook:
        def build_acquisitions(self, payload: TelemetryEvaluationApiRequest):
            return [
                (
                    _FailingAdapter(),
                    TelemetryBatchRequest(
                        source_id="SRC-API-1",
                        start_time_utc=payload.evaluation.start_time_utc,
                        end_time_utc=payload.evaluation.end_time_utc,
                    ),
                )
            ]

    app.dependency_overrides[get_telemetry_provider_hook] = lambda: _MockHook()
    try:
        degraded_resp = client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    "plant_id": "PLT-API-1",
                    "scope": "plant",
                    "target_meter_parameter_ids": [ids["mp_main_id"]],
                    "start_time_utc": t0,
                    "end_time_utc": t2,
                    "evaluated_at_utc": t1,
                }
            },
        )
        assert degraded_resp.status_code == 200
        degraded_body = degraded_resp.json()["result"]
        assert degraded_body["orchestration_status"] == "degraded"
        assert len(degraded_body["provider_errors"]) == 1
        assert degraded_body["provider_errors"][0]["error_code"] == "timeout"
    finally:
        app.dependency_overrides.pop(get_telemetry_provider_hook, None)

    # 3. Invalid hierarchy blocks official aggregate totals -> 200 OK with quality_state="invalid", total=None
    with Session(bind=test_engine) as db:
        m_sub = db.get(Meter, "MTR-API-SUB")
        assert m_sub is not None
        m_sub.include_in_plant_total = True
        db.commit()

    before_counts = _snapshot_counts(test_engine)
    invalid_hier_resp = client.post(
        "/api/v1/telemetry/evaluate",
        json={
            "evaluation": {
                "plant_id": "PLT-API-1",
                "scope": "plant",
                "parameter_codes": ["active_energy"],
                "start_time_utc": t0,
                "end_time_utc": t2,
                "evaluated_at_utc": t1,
                "aggregation_windows": [{"start_time_utc": t0, "end_time_utc": t1}],
            },
            "raw_records": [
                {"meter_parameter_id": ids["mp_main_id"], "source_id": "SRC-API-1", "timestamp": t0, "raw_value": 100000},
                {"meter_parameter_id": ids["mp_main_id"], "source_id": "SRC-API-1", "timestamp": t1, "raw_value": 120000},
            ],
        },
    )
    assert invalid_hier_resp.status_code == 200
    invalid_body = invalid_hier_resp.json()["result"]
    assert invalid_body["hierarchy_validation"]["is_valid"] is False
    assert invalid_body["orchestration_status"] == "invalid"
    assert invalid_body["aggregates"][0]["quality_state"] == "invalid"
    assert invalid_body["aggregates"][0]["total_value"] is None
    assert _snapshot_counts(test_engine) == before_counts


def test_api_limit_boundaries_and_configurable_overrides(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = _seed_api_master_data(client)
    t0 = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)

    # 1. Default max span (31 days): exactly 31 days succeeds, 31d + 1s returns 422
    exact_span_resp = client.post(
        "/api/v1/telemetry/evaluate",
        json={
            "evaluation": {
                "plant_id": "PLT-API-1",
                "start_time_utc": t0.isoformat(),
                "end_time_utc": (t0 + timedelta(days=31)).isoformat(),
                "evaluated_at_utc": (t0 + timedelta(days=31)).isoformat(),
            }
        },
    )
    assert exact_span_resp.status_code == 200

    over_span_resp = client.post(
        "/api/v1/telemetry/evaluate",
        json={
            "evaluation": {
                "plant_id": "PLT-API-1",
                "start_time_utc": t0.isoformat(),
                "end_time_utc": (t0 + timedelta(days=31, seconds=1)).isoformat(),
                "evaluated_at_utc": (t0 + timedelta(days=31)).isoformat(),
            }
        },
    )
    assert over_span_resp.status_code == 422

    # 2. Boundary checks via configurable settings for raw_records, meter_ids,
    #    parameter_ids, aggregation_windows, and instant_timestamps.
    monkeypatch.setattr(settings, "telemetry_api_max_raw_records", 2)
    monkeypatch.setattr(settings, "telemetry_api_max_meter_ids", 1)
    monkeypatch.setattr(settings, "telemetry_api_max_parameter_ids", 1)
    monkeypatch.setattr(settings, "telemetry_api_max_aggregation_windows", 2)
    monkeypatch.setattr(settings, "telemetry_api_max_instant_timestamps", 2)

    # Exact boundaries allowed (meter_ids=1, parameter_codes=1, raw=2, windows=2, instants=2)
    exact_limits_resp = client.post(
        "/api/v1/telemetry/evaluate",
        json={
            "evaluation": {
                "plant_id": "PLT-API-1",
                "scope": "meter_set",
                "meter_ids": ["MTR-API-MAIN"],
                "parameter_codes": ["active_energy"],
                "target_meter_parameter_ids": [ids["mp_main_id"]],
                "start_time_utc": t0.isoformat(),
                "end_time_utc": (t0 + timedelta(hours=2)).isoformat(),
                "evaluated_at_utc": (t0 + timedelta(hours=1)).isoformat(),
                "aggregation_windows": [
                    {
                        "start_time_utc": t0.isoformat(),
                        "end_time_utc": (t0 + timedelta(minutes=15)).isoformat(),
                    },
                    {
                        "start_time_utc": (t0 + timedelta(minutes=15)).isoformat(),
                        "end_time_utc": (t0 + timedelta(minutes=30)).isoformat(),
                    },
                ],
                "instant_timestamps_utc": [
                    t0.isoformat(),
                    (t0 + timedelta(minutes=15)).isoformat(),
                ],
            },
            "raw_records": [
                {"meter_parameter_id": ids["mp_main_id"], "source_id": "SRC-API-1", "timestamp": t0.isoformat(), "raw_value": 1000},
                {"meter_parameter_id": ids["mp_main_id"], "source_id": "SRC-API-1", "timestamp": (t0 + timedelta(minutes=15)).isoformat(), "raw_value": 2000},
            ],
        },
    )
    assert exact_limits_resp.status_code == 200

    # Exceeding each configured limit by +1 returns HTTP 422
    base_ok = {
        "evaluation": {
            "plant_id": "PLT-API-1",
            "start_time_utc": t0.isoformat(),
            "end_time_utc": (t0 + timedelta(hours=2)).isoformat(),
            "evaluated_at_utc": (t0 + timedelta(hours=1)).isoformat(),
        },
        "raw_records": [],
    }

    # raw_records = 3 > 2
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                **base_ok,
                "raw_records": [
                    {"meter_parameter_id": ids["mp_main_id"], "source_id": "SRC-API-1", "timestamp": (t0 + timedelta(minutes=i)).isoformat(), "raw_value": i}
                    for i in range(3)
                ],
            },
        ).status_code
        == 422
    )

    # meter_ids = 2 > 1
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    **base_ok["evaluation"],
                    "scope": "meter_set",
                    "meter_ids": ["MTR-API-MAIN", "MTR-API-SUB"],
                }
            },
        ).status_code
        == 422
    )

    # target_meter_parameter_ids = 2 > 1
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    **base_ok["evaluation"],
                    "target_meter_parameter_ids": [ids["mp_main_id"], ids["mp_sub_id"]],
                }
            },
        ).status_code
        == 422
    )

    # aggregation_windows = 3 > 2
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    **base_ok["evaluation"],
                    "aggregation_windows": [
                        {
                            "start_time_utc": (t0 + timedelta(minutes=15 * i)).isoformat(),
                            "end_time_utc": (t0 + timedelta(minutes=15 * (i + 1))).isoformat(),
                        }
                        for i in range(3)
                    ],
                }
            },
        ).status_code
        == 422
    )

    # instant_timestamps_utc = 3 > 2
    assert (
        client.post(
            "/api/v1/telemetry/evaluate",
            json={
                "evaluation": {
                    **base_ok["evaluation"],
                    "instant_timestamps_utc": [
                        (t0 + timedelta(minutes=5 * i)).isoformat() for i in range(3)
                    ],
                }
            },
        ).status_code
        == 422
    )
