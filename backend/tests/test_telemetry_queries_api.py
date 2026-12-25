"""Focused HTTP API and PostgreSQL integration tests for telemetry GET endpoints (Milestone 5B2)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import (
    EngineeringUnit,
    MeasurementParameter,
    Meter,
    MeterParameter,
    MeterParameterMapping,
    NormalizedTelemetrySample as NormalizedSampleModel,
    Plant,
    TelemetryIngestionJob,
    TelemetrySource,
    TelemetrySourceObservation,
)
from app.models.telemetry_persistence import compute_observation_fingerprint
from app.schemas.telemetry_ingestion import ProviderRawTelemetryRecord
from app.schemas.telemetry_persistence import TelemetryJobMetadata
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batch
from app.services.telemetry_queries import MAX_TELEMETRY_QUERY_LIMIT


def _sqlite_fk_engine() -> Engine:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


@contextmanager
def _test_client_for_engine(engine: Engine) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )

    def override_get_db() -> Iterator[Session]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_database_url = settings.database_url
    previous_overrides = dict(app.dependency_overrides)
    settings.database_url = None
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        settings.database_url = previous_database_url


def _seed_api_fixture(db: Session) -> dict[str, object]:
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    hz = EngineeringUnit(unit_code="Hz", display_symbol="Hz", quantity_type="frequency")
    ap = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        min_valid_value=None,
        max_valid_value=None,
    )
    freq = MeasurementParameter(
        parameter_code="frequency",
        display_name="Supply Frequency",
        utility_type="electricity",
        default_unit_code="Hz",
        value_semantics="instantaneous",
        min_valid_value=Decimal("45"),
        max_valid_value=Decimal("55"),
    )
    plant = Plant(
        plant_id="2011",
        plant_code="2011",
        plant_name="Plant 2011",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    other_plant = Plant(
        plant_id="9999",
        plant_code="9999",
        plant_name="Other Plant",
        timezone="UTC",
        is_active=True,
    )
    source = TelemetrySource(
        source_id="SRC-PLANT2011-INFLUX-HIST",
        source_name="Plant 2011 Historical InfluxDB Simulator",
        source_type="manual",
        default_timezone="UTC",
        is_active=True,
    )
    db.add_all([kw, hz, ap, freq, plant, other_plant, source])
    db.flush()

    m2 = Meter(
        meter_id="2",
        meter_name="Plant_SSC_1",
        utility_type="electricity",
        scope_type="area",
        plant_id="2011",
        include_in_plant_total=False,
        is_active=True,
    )
    m16 = Meter(
        meter_id="16",
        meter_name="WBL_1_Coil_Feed_Line",
        utility_type="electricity",
        scope_type="area",
        plant_id="2011",
        include_in_plant_total=False,
        is_active=True,
    )
    m_other = Meter(
        meter_id="901",
        meter_name="Other_Plant_Meter",
        utility_type="electricity",
        scope_type="area",
        plant_id="9999",
        include_in_plant_total=False,
        is_active=True,
    )
    db.add_all([m2, m16, m_other])
    db.flush()

    mp_2_ap = MeterParameter(
        meter_id="2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        is_active=True,
    )
    mp_16_ap = MeterParameter(
        meter_id="16",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        is_active=True,
    )
    mp_2_freq = MeterParameter(
        meter_id="2",
        parameter_code="frequency",
        target_unit_code="Hz",
        reading_mode="instantaneous",
        is_active=True,
    )
    db.add_all([mp_2_ap, mp_16_ap, mp_2_freq])
    db.flush()

    job = TelemetryIngestionJob(
        source_id=source.source_id,
        plant_id="2011",
        job_type="manual_batch",
        ingestion_mode="persist",
        status="completed",
    )
    db.add(job)
    db.flush()

    t1 = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    t4_conflict = datetime(2026, 12, 20, 11, 0, 0, tzinfo=timezone.utc)

    meter_by_mp_id = {
        mp_2_ap.id: "2",
        mp_16_ap.id: "16",
    }

    samples_specs = [
        # Insert t3 before t1 to verify endpoints sort chronologically, not by sample_id.
        ("m2-t3", mp_2_ap.id, t3, Decimal("-0.0329"), "valid", "canonical_selected", False, True, "selected"),
        ("m2-t1", mp_2_ap.id, t1, Decimal("45.2500"), "valid", "canonical_selected", False, True, "selected"),
        ("m2-t2", mp_2_ap.id, t2, Decimal("50.1000"), "valid", "superseded_override", False, True, "selected"),
        # Conflicted newer observation at t4 must NOT be returned as official KPI data.
        ("m2-t4c", mp_2_ap.id, t4_conflict, Decimal("999.0000"), "valid", "conflicted", True, False, "value_conflict"),
        # Meter 16 samples
        ("m16-t1", mp_16_ap.id, t1, Decimal("12.5000"), "valid", "canonical_selected", False, True, "selected"),
        ("m16-t3", mp_16_ap.id, t3, Decimal("18.7500"), "valid", "canonical_selected", False, True, "selected"),
    ]

    for ext_id, mp_id, ts, val, q_status, res_status, conflicted, kpi_ok, obs_res in samples_specs:
        meter_id = meter_by_mp_id[mp_id]
        fp = compute_observation_fingerprint(
            source_id=source.source_id,
            meter_id=meter_id,
            meter_parameter_id=mp_id,
            mapping_id=None,
            source_measurement="ENERGY_DATA/2011",
            source_field="ActivePowerAVG",
            timestamp_utc=ts,
            source_timestamp_raw=ts.isoformat(),
            raw_value_text=f"{ext_id}:{val}",
        )
        obs = TelemetrySourceObservation(
            ingestion_job_id=job.id,
            last_seen_job_id=job.id,
            source_id=source.source_id,
            meter_id=meter_id,
            meter_parameter_id=mp_id,
            source_measurement="ENERGY_DATA/2011",
            source_field="ActivePowerAVG",
            timestamp_utc=ts,
            source_timestamp_raw=ts.isoformat(),
            raw_value=val,
            raw_value_text=str(val),
            raw_unit_code="kW",
            observation_fingerprint=fp,
            resolution_status=obs_res,
        )
        db.add(obs)
        db.flush()

        sample = NormalizedSampleModel(
            meter_parameter_id=mp_id,
            timestamp_utc=ts,
            raw_value=val,
            raw_unit_code="kW",
            normalized_value=val,
            target_unit_code="kW",
            winning_observation_id=obs.id,
            source_id=source.source_id,
            last_job_id=job.id,
            quality_status=q_status,
            resolution_status=res_status,
            is_conflicted=conflicted,
            is_usable_for_official_kpi=kpi_ok,
            validation_flags=[],
        )
        db.add(sample)

    db.commit()
    return {
        "job_id": job.id,
        "t1": t1,
        "t2": t2,
        "t3": t3,
        "t4_conflict": t4_conflict,
        "mp_2_ap_id": mp_2_ap.id,
        "mp_16_ap_id": mp_16_ap.id,
    }


def test_latest_reading_endpoint_returns_latest_eligible_negative_sample_and_metadata() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            meta = _seed_api_fixture(db)

        response = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/latest"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["plant_id"] == "2011"
        assert body["plant_name"] == "Plant 2011"
        assert body["meter_id"] == "2"
        assert body["meter_name"] == "Plant_SSC_1"
        assert body["meter_parameter_id"] == meta["mp_2_ap_id"]
        assert body["parameter_code"] == "active_power"
        assert body["parameter_display_name"] == "Active Power Demand"
        assert body["unit_code"] == "kW"
        assert body["unit_symbol"] == "kW"
        assert body["value"] == "-0.03290000" or Decimal(body["value"]) == Decimal("-0.0329")
        assert Decimal(body["value"]) == Decimal("-0.0329")
        assert datetime.fromisoformat(body["timestamp_utc"]) == meta["t3"]
        assert body["quality_status"] == "valid"
        assert body["resolution_status"] == "canonical_selected"
        assert body["is_conflicted"] is False
        assert body["is_usable_for_official_kpi"] is True
        assert body["source_id"] == "SRC-PLANT2011-INFLUX-HIST"
        assert body["last_job_id"] == meta["job_id"]


def test_time_series_endpoint_orders_chronologically_preserves_negative_and_honors_limit() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            meta = _seed_api_fixture(db)

        t1 = meta["t1"]
        t4_conflict = meta["t4_conflict"]
        assert isinstance(t1, datetime)
        assert isinstance(t4_conflict, datetime)

        full_resp = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
            params={
                "start_time_utc": t1.isoformat(),
                "end_time_utc": (t4_conflict + timedelta(hours=1)).isoformat(),
            },
        )
        assert full_resp.status_code == 200
        full_body = full_resp.json()
        assert full_body["plant_id"] == "2011"
        assert full_body["plant_name"] == "Plant 2011"
        assert full_body["meter_id"] == "2"
        assert full_body["meter_name"] == "Plant_SSC_1"
        assert full_body["parameter_code"] == "active_power"
        assert full_body["parameter_display_name"] == "Active Power Demand"
        assert full_body["unit_code"] == "kW"
        assert full_body["unit_symbol"] == "kW"
        assert full_body["returned_count"] == 3
        assert full_body["has_more"] is False
        points = full_body["points"]
        assert [datetime.fromisoformat(p["timestamp_utc"]) for p in points] == [
            meta["t1"],
            meta["t2"],
            meta["t3"],
        ]
        assert [Decimal(p["value"]) for p in points] == [
            Decimal("45.25"),
            Decimal("50.10"),
            Decimal("-0.0329"),
        ]
        assert points[1]["resolution_status"] == "superseded_override"

        # Half-open bound + limit=2 triggers has_more=True cleanly.
        paged_resp = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
            params={
                "start_time_utc": t1.isoformat(),
                "end_time_utc": (t4_conflict + timedelta(hours=1)).isoformat(),
                "limit": 2,
            },
        )
        assert paged_resp.status_code == 200
        paged_body = paged_resp.json()
        assert paged_body["limit"] == 2
        assert paged_body["returned_count"] == 2
        assert paged_body["has_more"] is True
        assert [Decimal(p["value"]) for p in paged_body["points"]] == [
            Decimal("45.25"),
            Decimal("50.10"),
        ]


def test_multi_meter_endpoint_supports_repeated_meter_ids_and_omitted_all_meters() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            meta = _seed_api_fixture(db)

        t1 = meta["t1"]
        t4_conflict = meta["t4_conflict"]
        assert isinstance(t1, datetime)
        assert isinstance(t4_conflict, datetime)

        # Explicit repeated meter_ids query parameters
        selected_resp = client.get(
            "/api/v1/telemetry/plants/2011/parameters/active_power/series",
            params=[
                ("meter_ids", "16"),
                ("meter_ids", "2"),
                ("start_time_utc", t1.isoformat()),
                ("end_time_utc", (t4_conflict + timedelta(hours=1)).isoformat()),
            ],
        )
        assert selected_resp.status_code == 200
        selected_body = selected_resp.json()
        assert selected_body["plant_id"] == "2011"
        assert selected_body["parameter_code"] == "active_power"
        assert selected_body["total_returned"] == 5
        assert selected_body["has_more"] is False
        by_meter = {item["meter_id"]: item for item in selected_body["meters"]}
        assert list(by_meter.keys()) == ["16", "2"]
        assert by_meter["2"]["meter_name"] == "Plant_SSC_1"
        assert by_meter["2"]["unit_symbol"] == "kW"
        assert [Decimal(p["value"]) for p in by_meter["2"]["points"]] == [
            Decimal("45.25"),
            Decimal("50.10"),
            Decimal("-0.0329"),
        ]
        assert [Decimal(p["value"]) for p in by_meter["16"]["points"]] == [
            Decimal("12.5"),
            Decimal("18.75"),
        ]

        # Omitted meter_ids returns all active plant meters configured for active_power
        all_resp = client.get(
            "/api/v1/telemetry/plants/2011/parameters/active_power/series",
            params={
                "start_time_utc": t1.isoformat(),
                "end_time_utc": (t4_conflict + timedelta(hours=1)).isoformat(),
            },
        )
        assert all_resp.status_code == 200
        all_body = all_resp.json()
        assert all_body["total_returned"] == 5
        assert {item["meter_id"] for item in all_body["meters"]} == {"2", "16"}


def test_empty_series_window_returns_200_with_empty_points_no_zero_substitution() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            _seed_api_fixture(db)

        future_start = datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        future_end = datetime(2027, 1, 2, 0, 0, 0, tzinfo=timezone.utc)

        single_resp = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
            params={
                "start_time_utc": future_start.isoformat(),
                "end_time_utc": future_end.isoformat(),
            },
        )
        assert single_resp.status_code == 200
        single_body = single_resp.json()
        assert single_body["returned_count"] == 0
        assert single_body["has_more"] is False
        assert single_body["points"] == []

        multi_resp = client.get(
            "/api/v1/telemetry/plants/2011/parameters/active_power/series",
            params={
                "start_time_utc": future_start.isoformat(),
                "end_time_utc": future_end.isoformat(),
            },
        )
        assert multi_resp.status_code == 200
        multi_body = multi_resp.json()
        assert multi_body["total_returned"] == 0
        assert multi_body["has_more"] is False
        assert all(item["points"] == [] and item["returned_count"] == 0 for item in multi_body["meters"])


def test_not_found_and_no_latest_reading_return_404() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            _seed_api_fixture(db)

        t1 = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc).isoformat()
        t2 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=timezone.utc).isoformat()

        # Unknown plant
        r1 = client.get(
            "/api/v1/telemetry/plants/NOPE/meters/2/parameters/active_power/latest"
        )
        assert r1.status_code == 404

        # Unknown meter
        r2 = client.get(
            "/api/v1/telemetry/plants/2011/meters/NOPE/parameters/active_power/series",
            params={"start_time_utc": t1, "end_time_utc": t2},
        )
        assert r2.status_code == 404

        # Unknown parameter
        r3 = client.get(
            "/api/v1/telemetry/plants/2011/parameters/unknown_param/series",
            params={"start_time_utc": t1, "end_time_utc": t2},
        )
        assert r3.status_code == 404

        # Registered meter+parameter (frequency on meter 2) with zero telemetry samples -> 404 on /latest
        r4 = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/frequency/latest"
        )
        assert r4.status_code == 404


def test_wrong_plant_meter_invalid_timestamps_and_invalid_limits_return_422() -> None:
    engine = _sqlite_fk_engine()
    with _test_client_for_engine(engine) as (client, SessionLocal):
        with SessionLocal() as db:
            _seed_api_fixture(db)

        t1 = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=timezone.utc)

        # Meter 901 belongs to plant 9999, not 2011 -> 422
        r_wrong_plant = client.get(
            "/api/v1/telemetry/plants/2011/meters/901/parameters/active_power/latest"
        )
        assert r_wrong_plant.status_code == 422

        # Blank whitespace identifier -> 422
        r_blank = client.get(
            "/api/v1/telemetry/plants/%20/meters/2/parameters/active_power/latest"
        )
        assert r_blank.status_code == 422

        # start_time_utc >= end_time_utc -> 422
        r_reversed = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
            params={
                "start_time_utc": t2.isoformat(),
                "end_time_utc": t1.isoformat(),
            },
        )
        assert r_reversed.status_code == 422

        # Naive timestamp -> 422
        r_naive = client.get(
            "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
            params={
                "start_time_utc": "2026-12-20T08:00:00",
                "end_time_utc": t2.isoformat(),
            },
        )
        assert r_naive.status_code == 422

        # Unparseable timestamp -> 422
        r_bad_iso = client.get(
            "/api/v1/telemetry/plants/2011/parameters/active_power/series",
            params={
                "start_time_utc": "not-a-timestamp",
                "end_time_utc": t2.isoformat(),
            },
        )
        assert r_bad_iso.status_code == 422

        # Span > 366 days -> 422
        r_span = client.get(
            "/api/v1/telemetry/plants/2011/parameters/active_power/series",
            params={
                "start_time_utc": t1.isoformat(),
                "end_time_utc": (t1 + timedelta(days=400)).isoformat(),
            },
        )
        assert r_span.status_code == 422

        # Invalid limits (0, -1, > MAX) -> 422
        for bad_limit in (0, -5, MAX_TELEMETRY_QUERY_LIMIT + 1, "abc"):
            r_lim = client.get(
                "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/series",
                params={
                    "start_time_utc": t1.isoformat(),
                    "end_time_utc": t2.isoformat(),
                    "limit": bad_limit,
                },
            )
            assert r_lim.status_code == 422


def test_database_error_returns_503_and_closes_session() -> None:
    session_events: dict[str, int] = {"closed": 0}

    class FailingSession:
        def get(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

        def scalar(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

        def scalars(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

        def close(self) -> None:
            session_events["closed"] += 1

    def broken_get_db() -> Iterator[Session]:
        db = FailingSession()
        try:
            yield db  # type: ignore[misc]
        finally:
            db.close()

    previous_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = broken_get_db
    try:
        with TestClient(app) as client:
            resp = client.get(
                "/api/v1/telemetry/plants/2011/meters/2/parameters/active_power/latest"
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert resp.status_code == 503
    assert session_events["closed"] == 1


def test_openapi_schema_includes_new_telemetry_get_routes_and_preserves_existing_routes() -> None:
    schema = app.openapi()
    paths = schema["paths"]

    latest_path = "/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest"
    series_path = "/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series"
    multi_path = "/api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series"

    assert "get" in paths[latest_path]
    assert "get" in paths[series_path]
    assert "get" in paths[multi_path]

    # Existing telemetry evaluation endpoint and legacy electricity routes remain intact
    assert "post" in paths["/api/v1/telemetry/evaluate"]
    assert "/api/v1/electricity/measurements" in paths
    assert "/api/v1/electricity/meters" in paths

    multi_params = {p["name"]: p for p in paths[multi_path]["get"]["parameters"]}
    assert "meter_ids" in multi_params
    assert "start_time_utc" in multi_params
    assert "end_time_utc" in multi_params
    assert "limit" in multi_params


def test_postgresql_telemetry_api_end_to_end_isolated() -> None:
    """Isolated PostgreSQL verification against utility_dashboard_telemetry_test."""
    raw_url = os.environ.get("TEST_POSTGRES_URL")
    if not raw_url:
        pytest.skip("TEST_POSTGRES_URL not configured")

    parsed = make_url(raw_url)
    if parsed.get_backend_name() != "postgresql":
        pytest.fail("TEST_POSTGRES_URL must be a PostgreSQL URL.")
    if parsed.database in ("utility_dashboard", "utility_dashboard_test", "postgres"):
        pytest.fail(
            f"Refusing to run API write test against protected database '{parsed.database}'."
        )

    pg_engine = create_engine(raw_url, pool_pre_ping=True, future=True)
    tok = uuid4().hex[:8]
    u_kw = f"kw_api_{tok}"
    p_ap = f"ap_api_{tok}"
    plant_id = f"PLT-API-{tok}"
    src_a = f"SRC-API-A-{tok}"
    m1_id = f"M-API-1-{tok}"
    m2_id = f"M-API-2-{tok}"
    mp_ids: list[int] = []

    try:
        with Session(bind=pg_engine, expire_on_commit=False) as db:
            db.add(EngineeringUnit(unit_code=u_kw, display_symbol="kW", quantity_type="power"))
            db.flush()
            db.add(
                MeasurementParameter(
                    parameter_code=p_ap,
                    display_name="PG API Active Power",
                    utility_type="electricity",
                    default_unit_code=u_kw,
                    value_semantics="instantaneous",
                )
            )
            db.add_all(
                [
                    Plant(plant_id=plant_id, plant_code=plant_id, plant_name=f"API Plant {tok}"),
                    TelemetrySource(
                        source_id=src_a,
                        source_name=f"API Source {tok}",
                        source_type="manual",
                        default_timezone="UTC",
                    ),
                ]
            )
            db.flush()
            db.add_all(
                [
                    Meter(
                        meter_id=m1_id,
                        meter_name="API Meter 1",
                        utility_type="electricity",
                        scope_type="area",
                        plant_id=plant_id,
                        include_in_plant_total=False,
                    ),
                    Meter(
                        meter_id=m2_id,
                        meter_name="API Meter 2",
                        utility_type="electricity",
                        scope_type="area",
                        plant_id=plant_id,
                        include_in_plant_total=False,
                    ),
                ]
            )
            db.flush()
            mp1 = MeterParameter(
                meter_id=m1_id,
                parameter_code=p_ap,
                target_unit_code=u_kw,
                reading_mode="instantaneous",
            )
            mp2 = MeterParameter(
                meter_id=m2_id,
                parameter_code=p_ap,
                target_unit_code=u_kw,
                reading_mode="instantaneous",
            )
            db.add_all([mp1, mp2])
            db.flush()
            mp_ids = [mp1.id, mp2.id]
            db.add_all(
                [
                    MeterParameterMapping(
                        meter_parameter_id=mp1.id,
                        source_id=src_a,
                        priority=1,
                        source_measurement="ENERGY_DATA/API",
                        source_field="ActivePowerAVG",
                        source_unit_code=u_kw,
                        mapping_status="verified",
                    ),
                    MeterParameterMapping(
                        meter_parameter_id=mp2.id,
                        source_id=src_a,
                        priority=1,
                        source_measurement="ENERGY_DATA/API",
                        source_field="ActivePowerAVG",
                        source_unit_code=u_kw,
                        mapping_status="verified",
                    ),
                ]
            )
            db.commit()

            t1 = datetime(2026, 12, 20, 7, 0, tzinfo=timezone.utc)
            t2 = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)
            t3_conf = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)

            raw_batch_1 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1.id,
                    source_id=src_a,
                    timestamp=t1,
                    raw_value="24.5",
                    source_measurement="ENERGY_DATA/API",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1.id,
                    source_id=src_a,
                    timestamp=t2,
                    raw_value="-0.0329",
                    source_measurement="ENERGY_DATA/API",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1.id,
                    source_id=src_a,
                    timestamp=t3_conf,
                    raw_value="50.0",
                    source_measurement="ENERGY_DATA/API",
                    source_field="ActivePowerAVG",
                    external_record_id="api-c1",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp2.id,
                    source_id=src_a,
                    timestamp=t1,
                    raw_value="33.5",
                    source_measurement="ENERGY_DATA/API",
                    source_field="ActivePowerAVG",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=src_a, plant_id=plant_id),
                processing_result=process_raw_telemetry_batch(db, raw_batch_1),
                raw_records=raw_batch_1,
            )
            raw_batch_2 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1.id,
                    source_id=src_a,
                    timestamp=t3_conf,
                    raw_value="70.0",
                    source_measurement="ENERGY_DATA/API",
                    source_field="ActivePowerAVG",
                    external_record_id="api-c2",
                )
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=src_a, plant_id=plant_id),
                processing_result=process_raw_telemetry_batch(db, raw_batch_2),
                raw_records=raw_batch_2,
            )
            db.commit()

        with _test_client_for_engine(pg_engine) as (client, _SessionLocal):
            r_latest = client.get(
                f"/api/v1/telemetry/plants/{plant_id}/meters/{m1_id}/parameters/{p_ap}/latest"
            )
            assert r_latest.status_code == 200
            latest_body = r_latest.json()
            assert Decimal(latest_body["value"]) == Decimal("-0.0329")
            assert datetime.fromisoformat(latest_body["timestamp_utc"]) == t2

            r_series = client.get(
                f"/api/v1/telemetry/plants/{plant_id}/meters/{m1_id}/parameters/{p_ap}/series",
                params={
                    "start_time_utc": t1.isoformat(),
                    "end_time_utc": (t3_conf + timedelta(hours=1)).isoformat(),
                },
            )
            assert r_series.status_code == 200
            series_body = r_series.json()
            assert [Decimal(p["value"]) for p in series_body["points"]] == [
                Decimal("24.5"),
                Decimal("-0.0329"),
            ]

            r_multi = client.get(
                f"/api/v1/telemetry/plants/{plant_id}/parameters/{p_ap}/series",
                params=[
                    ("meter_ids", m1_id),
                    ("meter_ids", m2_id),
                    ("start_time_utc", t1.isoformat()),
                    ("end_time_utc", (t3_conf + timedelta(hours=1)).isoformat()),
                ],
            )
            assert r_multi.status_code == 200
            multi_body = r_multi.json()
            assert multi_body["total_returned"] == 3
            by_mid = {m["meter_id"]: m for m in multi_body["meters"]}
            assert [Decimal(p["value"]) for p in by_mid[m1_id]["points"]] == [
                Decimal("24.5"),
                Decimal("-0.0329"),
            ]
            assert [Decimal(p["value"]) for p in by_mid[m2_id]["points"]] == [
                Decimal("33.5")
            ]
    finally:
        with Session(bind=pg_engine) as clean:
            if mp_ids:
                clean.execute(
                    text(
                        "DELETE FROM cumulative_register_intervals WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text(
                        "DELETE FROM quarantined_telemetry_records WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text(
                        "DELETE FROM normalized_telemetry_samples WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text(
                        "UPDATE telemetry_source_observations SET superseded_by_observation_id = NULL "
                        "WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text(
                        "DELETE FROM telemetry_source_observations WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text(
                        "DELETE FROM meter_parameter_mappings WHERE meter_parameter_id = ANY(:mp_ids)"
                    ),
                    {"mp_ids": mp_ids},
                )
                clean.execute(
                    text("DELETE FROM meter_parameters WHERE id = ANY(:mp_ids)"),
                    {"mp_ids": mp_ids},
                )
            clean.execute(
                text("DELETE FROM telemetry_ingestion_jobs WHERE plant_id = :pid"),
                {"pid": plant_id},
            )
            clean.execute(
                text("DELETE FROM meters WHERE plant_id = :pid"), {"pid": plant_id}
            )
            clean.execute(
                text("DELETE FROM telemetry_sources WHERE source_id = :sid"),
                {"sid": src_a},
            )
            clean.execute(
                text("DELETE FROM plants WHERE plant_id = :pid"), {"pid": plant_id}
            )
            clean.execute(
                text("DELETE FROM measurement_parameters WHERE parameter_code = :pc"),
                {"pc": p_ap},
            )
            clean.execute(
                text("DELETE FROM engineering_units WHERE unit_code = :uc"), {"uc": u_kw}
            )
            clean.commit()
        pg_engine.dispose()


def test_distinct_voltage_p2n_and_p2p_endpoints_preserve_identity_and_exclude_meter_22() -> None:
    engine = _sqlite_fk_engine()
    try:
        with _test_client_for_engine(engine) as (client, SessionLocal):
            with SessionLocal() as db:
                unit_v = EngineeringUnit(unit_code="V", display_symbol="V", quantity_type="voltage")
                p_p2n = MeasurementParameter(
                    parameter_code="voltage_p2n",
                    display_name="Phase-to-Neutral Voltage",
                    utility_type="electricity",
                    default_unit_code="V",
                    value_semantics="instantaneous",
                    min_valid_value=Decimal("0"),
                )
                p_p2p = MeasurementParameter(
                    parameter_code="voltage_p2p",
                    display_name="Phase-to-Phase Voltage",
                    utility_type="electricity",
                    default_unit_code="V",
                    value_semantics="instantaneous",
                    min_valid_value=Decimal("0"),
                )
                plant = Plant(plant_id="2011", plant_code="2011", plant_name="Plant 2011")
                src = TelemetrySource(
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    source_name="Plant 2011 Historical InfluxDB Simulator",
                    source_type="manual",
                    default_timezone="UTC",
                )
                m2 = Meter(meter_id="2", meter_name="Plant_SSC_1", utility_type="electricity", scope_type="area", plant_id="2011", include_in_plant_total=False)
                m22 = Meter(meter_id="22", meter_name="Shade_Light", utility_type="electricity", scope_type="area", plant_id="2011", include_in_plant_total=False)
                db.add_all([unit_v, p_p2n, p_p2p, plant, src, m2, m22])
                db.flush()

                mps = {}
                for mid in ("2", "22"):
                    for fld, code in (("VoltageP2NAVG", "voltage_p2n"), ("VoltageP2PAVG", "voltage_p2p")):
                        mp = MeterParameter(meter_id=mid, parameter_code=code, target_unit_code="V", reading_mode="instantaneous")
                        db.add(mp)
                        db.flush()
                        db.add(
                            MeterParameterMapping(
                                meter_parameter_id=mp.id,
                                source_id=src.source_id,
                                priority=1,
                                source_measurement="ENERGY_DATA/2011",
                                source_field=fld,
                                source_data_type="float",
                                source_unit_code="V",
                                mapping_status="verified",
                            )
                        )
                        mps[(mid, code)] = mp.id
                db.commit()

                t1 = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc)
                recs = [
                    ProviderRawTelemetryRecord(
                        meter_parameter_id=mps[("2", "voltage_p2n")],
                        source_id=src.source_id,
                        timestamp=t1,
                        raw_value="235.1200",
                        source_measurement="ENERGY_DATA/2011",
                        source_field="VoltageP2NAVG",
                    ),
                    ProviderRawTelemetryRecord(
                        meter_parameter_id=mps[("2", "voltage_p2p")],
                        source_id=src.source_id,
                        timestamp=t1,
                        raw_value="407.2400",
                        source_measurement="ENERGY_DATA/2011",
                        source_field="VoltageP2PAVG",
                    ),
                    ProviderRawTelemetryRecord(
                        meter_parameter_id=mps[("22", "voltage_p2n")],
                        source_id=src.source_id,
                        timestamp=t1,
                        raw_value="154.6886",
                        source_measurement="ENERGY_DATA/2011",
                        source_field="VoltageP2NAVG",
                        source_quality_status="invalid",
                    ),
                ]
                persist_telemetry_batch(
                    db,
                    metadata=TelemetryJobMetadata(source_id=src.source_id, plant_id="2011"),
                    processing_result=process_raw_telemetry_batch(db, recs),
                    raw_records=recs,
                )

            r_p2n = client.get("/api/v1/telemetry/plants/2011/meters/2/parameters/voltage_p2n/latest")
            r_p2p = client.get("/api/v1/telemetry/plants/2011/meters/2/parameters/voltage_p2p/latest")
            assert r_p2n.status_code == 200 and r_p2p.status_code == 200
            assert r_p2n.json()["parameter_code"] == "voltage_p2n"
            assert Decimal(r_p2n.json()["value"]) == Decimal("235.12000000")
            assert r_p2n.json()["unit_code"] == "V"
            assert r_p2p.json()["parameter_code"] == "voltage_p2p"
            assert Decimal(r_p2p.json()["value"]) == Decimal("407.24000000")
            assert r_p2p.json()["unit_code"] == "V"

            # Abnormal Meter 22 invalid fault reading returns 404 for official KPI latest and empty series.
            r_m22_latest = client.get("/api/v1/telemetry/plants/2011/meters/22/parameters/voltage_p2n/latest")
            assert r_m22_latest.status_code == 404
            r_m22_series = client.get(
                "/api/v1/telemetry/plants/2011/meters/22/parameters/voltage_p2n/series",
                params={"start_time_utc": t1.isoformat(), "end_time_utc": (t1 + timedelta(hours=1)).isoformat()},
            )
            assert r_m22_series.status_code == 200
            assert r_m22_series.json()["points"] == []
    finally:
        engine.dispose()
