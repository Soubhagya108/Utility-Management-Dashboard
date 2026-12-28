"""Synchronous FastAPI route & contract tests for Step E1 consumption endpoint.

Invokes the mounted FastAPI `APIRoute` handler (`read_meter_period_consumption`),
OpenAPI route metadata, and Pydantic response serialization directly in-process
without opening loopback sockets, avoiding sandbox `TestClient`/`asyncio` hangs
while executing the real database query service and validation stack.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from fastapi.routing import APIRoute
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.main import app
from app.models import (
    EngineeringUnit,
    MeasurementParameter,
    Meter,
    MeterParameter,
    MeterParameterMapping,
    Plant,
    TelemetrySource,
)
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.telemetry_ingestion import ProviderRawTelemetryRecord
from app.schemas.telemetry_persistence import TelemetryJobMetadata
from app.schemas.telemetry_query import (
    CumulativeIntervalLedgerResult,
    MeterPeriodConsumptionResult,
    MultiMeterPeriodConsumptionResult,
)
from app.api.v1.endpoints.telemetry import (
    read_cumulative_intervals,
    read_meter_period_consumption,
    read_multi_meter_period_consumption,
    router as telemetry_router,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batch


def _sqlite_fk_engine() -> Engine:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_fks(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def _seed_api_fixture(db: Session) -> None:
    kwh = EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy")
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    e_param = MeasurementParameter(
        parameter_code="energy_consumption",
        display_name="Energy Consumption",
        utility_type="electricity",
        default_unit_code="kWh",
        value_semantics="cumulative_register",
        is_active=True,
    )
    ap_param = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        is_active=True,
    )
    plant = Plant(
        plant_id="2011",
        plant_code="2011",
        plant_name="Plant 2011",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    src = TelemetrySource(
        source_id="SRC-PLANT2011-INFLUX-HIST",
        source_name="Plant 2011 Historical InfluxDB Simulator",
        source_type="manual",
        default_timezone="UTC",
        is_active=True,
    )
    m2 = Meter(
        meter_id="2",
        plant_id="2011",
        meter_name="Plant_SSC_1",
        utility_type="electricity",
        scope_type="area",
        include_in_plant_total=False,
    )
    m22 = Meter(
        meter_id="22",
        plant_id="2011",
        meter_name="Shade_Light",
        utility_type="electricity",
        scope_type="area",
        include_in_plant_total=False,
    )
    db.add_all([kwh, kw, e_param, ap_param, plant, src, m2, m22])
    db.flush()

    mp_e = MeterParameter(
        meter_id="2",
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
        reset_policy="flag_unavailable",
        dedup_policy="latest_wins",
        is_active=True,
    )
    mp_ap = MeterParameter(
        meter_id="2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        is_active=True,
    )
    db.add_all([mp_e, mp_ap])
    db.flush()
    db.add(
        MeterParameterMapping(
            meter_parameter_id=mp_e.id,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            source_data_type="float",
            source_unit_code="kWh",
            conversion_factor=Decimal("1"),
            conversion_offset=Decimal("0"),
            priority=1,
            mapping_status="verified",
            is_active=True,
        )
    )
    db.flush()

    raw = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            timestamp=datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc),
            raw_value="5273382.0",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            raw_unit_code="kWh",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            timestamp=datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc),
            raw_value="5274010.0",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            raw_unit_code="kWh",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            timestamp=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
            raw_value="5274110.0",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            raw_unit_code="kWh",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-PLANT2011-INFLUX-HIST",
            timestamp=datetime(2026, 12, 20, 15, 8, 26, tzinfo=timezone.utc),
            raw_value="5274125.0",
            source_measurement="ENERGY_DATA/2011",
            source_field="EnergyConsumption",
            raw_unit_code="kWh",
        ),
    ]
    persist_telemetry_batch(
        db,
        metadata=TelemetryJobMetadata(
            source_id="SRC-PLANT2011-INFLUX-HIST",
            plant_id="2011",
            job_type="csv_replay",
        ),
        processing_result=process_raw_telemetry_batch(db, raw),
        raw_records=raw,
        persist_cumulative_intervals=True,
        cumulative_policy=CumulativeDeltaPolicy(max_gap_seconds=3600),
    )
    db.commit()


def test_single_meter_consumption_route_registration_and_openapi_contract() -> None:
    single_meter_path = (
        "/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}"
        "/parameters/{parameter_code}/consumption"
    )
    multi_meter_path = (
        "/api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption"
    )
    intervals_path = (
        "/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}"
        "/parameters/{parameter_code}/intervals"
    )
    telemetry_routes = {
        route.path: route
        for route in telemetry_router.routes
        if isinstance(route, APIRoute)
    }
    single_sub = "/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption"
    multi_sub = "/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption"
    intervals_sub = "/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals"

    assert single_sub in telemetry_routes
    assert multi_sub in telemetry_routes
    assert intervals_sub in telemetry_routes

    assert "GET" in telemetry_routes[single_sub].methods
    assert telemetry_routes[single_sub].endpoint is read_meter_period_consumption
    assert telemetry_routes[single_sub].response_model is MeterPeriodConsumptionResult

    assert "GET" in telemetry_routes[multi_sub].methods
    assert telemetry_routes[multi_sub].endpoint is read_multi_meter_period_consumption
    assert telemetry_routes[multi_sub].response_model is MultiMeterPeriodConsumptionResult

    assert "GET" in telemetry_routes[intervals_sub].methods
    assert telemetry_routes[intervals_sub].endpoint is read_cumulative_intervals
    assert telemetry_routes[intervals_sub].response_model is CumulativeIntervalLedgerResult

    openapi = app.openapi()
    assert single_meter_path in openapi["paths"]
    assert multi_meter_path in openapi["paths"]
    assert intervals_path in openapi["paths"]

    single_spec = openapi["paths"][single_meter_path]["get"]
    assert {p["name"] for p in single_spec["parameters"] if p["in"] == "query"} == {
        "period_type",
        "boundary_mode",
        "reference_date_local",
        "use_live_clock",
        "start_time_utc",
        "end_time_utc",
    }
    assert {"200", "404", "422", "503"}.issubset(single_spec["responses"].keys())

    multi_spec = openapi["paths"][multi_meter_path]["get"]
    multi_query_params = {
        p["name"]: p for p in multi_spec["parameters"] if p["in"] == "query"
    }
    assert set(multi_query_params.keys()) == {
        "meter_ids",
        "period_type",
        "boundary_mode",
        "reference_date_local",
        "use_live_clock",
        "start_time_utc",
        "end_time_utc",
    }
    assert multi_query_params["meter_ids"]["required"] is True
    assert {"200", "404", "422", "503"}.issubset(multi_spec["responses"].keys())

    intervals_spec = openapi["paths"][intervals_path]["get"]
    assert {p["name"] for p in intervals_spec["parameters"] if p["in"] == "query"} == {
        "start_time_utc",
        "end_time_utc",
        "calculation_statuses",
        "standard_intervals_only",
        "cursor",
        "limit",
    }
    assert {"200", "404", "422", "503"}.issubset(intervals_spec["responses"].keys())


def test_single_meter_consumption_endpoint_strict_observed_custom_and_errors() -> None:
    engine = _sqlite_fk_engine()
    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )
    try:
        with SessionLocal() as db:
            _seed_api_fixture(db)

        with SessionLocal() as db:
            # 1. Strict yesterday (missing IST midnight -> unavailable, null kWh)
            res_strict = read_meter_period_consumption(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="yesterday",
                reference_date_local=date(2026, 12, 21),
                db=db,
            )
            b_strict = res_strict.model_dump(mode="json")
            assert b_strict["status"] == "unavailable"
            assert b_strict["consumption_kwh"] is None
            assert b_strict["diagnostic_code"] == "MISSING_BOUNDARY_READINGS"
            assert b_strict["timezone"] == "Asia/Kolkata"
            assert b_strict["requested_start_local"] == "2026-12-20T00:00:00+05:30"
            assert b_strict["requested_end_local"] == "2026-12-21T00:00:00+05:30"

            # 2. Observed span yesterday -> partial coverage + gap warning + unconfigured cadence
            res_obs = read_meter_period_consumption(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="yesterday",
                boundary_mode="observed_span",
                reference_date_local=date(2026, 12, 21),
                db=db,
            )
            b_obs = res_obs.model_dump(mode="json")
            assert b_obs["status"] == "partial"
            assert Decimal(b_obs["consumption_value"]) == Decimal("743.00000000")
            assert Decimal(b_obs["consumption_kwh"]) == Decimal("743.00000000")
            assert b_obs["has_gap_intervals"] is True
            assert b_obs["gap_seconds_total"] == 21600
            assert "PERIOD_CONTAINS_COMMUNICATION_GAPS" in b_obs["quality_warnings"]
            assert "EXPECTED_INTERVAL_UNCONFIGURED" in b_obs["quality_warnings"]
            assert "NON_UNIFORM_INTERVAL_DURATION" in b_obs["quality_warnings"]

            # 3. Custom exact span [14:00Z, 15:00Z] -> complete 100.00000000 kWh
            res_custom = read_meter_period_consumption(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
                db=db,
            )
            b_custom = res_custom.model_dump(mode="json")
            assert b_custom["status"] == "complete"
            assert Decimal(b_custom["consumption_value"]) == Decimal("100.00000000")
            assert Decimal(b_custom["consumption_kwh"]) == Decimal("100.00000000")
            assert Decimal(b_custom["coverage_ratio"]) == Decimal("1.0000")
            assert b_custom["starting_sample_id"] is not None
            assert b_custom["ending_sample_id"] is not None
            assert b_custom["starting_observation_id"] is not None
            assert b_custom["ending_observation_id"] is not None

            # 4. Omitting reference_date_local on preset without use_live_clock=True -> HTTP 422
            with pytest.raises(HTTPException) as exc_missing_ref:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="energy_consumption",
                    period_type="today",
                    db=db,
                )
            assert exc_missing_ref.value.status_code == 422

            # 5. Conflicting custom bounds with preset -> HTTP 422
            with pytest.raises(HTTPException) as exc_bad_bounds:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="energy_consumption",
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    start_time_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
                    db=db,
                )
            assert exc_bad_bounds.value.status_code == 422

            # 6. Non-cumulative parameter -> HTTP 422
            with pytest.raises(HTTPException) as exc_non_cum:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="active_power",
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_non_cum.value.status_code == 422

            # 7. Blank path ID -> HTTP 422
            with pytest.raises(HTTPException) as exc_blank_id:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="   ",
                    parameter_code="energy_consumption",
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_blank_id.value.status_code == 422

            # 8. Excluded Meter 22 (no energy_consumption registration) & Meter 1 (unregistered) -> HTTP 404
            with pytest.raises(HTTPException) as exc_m22:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="22",
                    parameter_code="energy_consumption",
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_m22.value.status_code == 404

            with pytest.raises(HTTPException) as exc_m1:
                read_meter_period_consumption(
                    plant_id="2011",
                    meter_id="1",
                    parameter_code="energy_consumption",
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_m1.value.status_code == 404
    finally:
        engine.dispose()


def test_multi_meter_consumption_endpoint_handler_and_errors() -> None:
    engine = _sqlite_fk_engine()
    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )
    try:
        with SessionLocal() as db:
            _seed_api_fixture(db)
            # Add Meter 3 with configured 3600s clean hourly interval & Plant 9999 meter
            db.add(
                Plant(
                    plant_id="9999",
                    plant_code="9999",
                    plant_name="Other Plant",
                    timezone="UTC",
                    is_active=True,
                )
            )
            db.add(
                Meter(
                    meter_id="3",
                    plant_id="2011",
                    meter_name="Clean_Meter_3",
                    utility_type="electricity",
                    scope_type="area",
                    include_in_plant_total=False,
                )
            )
            db.add(
                Meter(
                    meter_id="99",
                    plant_id="9999",
                    meter_name="Other_Plant_Meter",
                    utility_type="electricity",
                    scope_type="area",
                    include_in_plant_total=False,
                )
            )
            mp3 = MeterParameter(
                meter_id="3",
                parameter_code="energy_consumption",
                target_unit_code="kWh",
                reading_mode="cumulative_register",
                reset_policy="flag_unavailable",
                expected_interval_seconds=3600,
                dedup_policy="latest_wins",
                is_active=True,
            )
            db.add(mp3)
            db.flush()
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=mp3.id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    source_data_type="float",
                    source_unit_code="kWh",
                    conversion_factor=Decimal("1"),
                    conversion_offset=Decimal("0"),
                    priority=1,
                    mapping_status="verified",
                    is_active=True,
                )
            )
            db.flush()
            raw3 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp3.id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    timestamp=datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc),
                    raw_value="200.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp3.id,
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    timestamp=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
                    raw_value="225.0",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="EnergyConsumption",
                    raw_unit_code="kWh",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(
                    source_id="SRC-PLANT2011-INFLUX-HIST",
                    plant_id="2011",
                    job_type="csv_replay",
                ),
                processing_result=process_raw_telemetry_batch(db, raw3),
                raw_records=raw3,
                persist_cumulative_intervals=True,
                cumulative_policy=CumulativeDeltaPolicy(max_gap_seconds=3600),
            )
            db.commit()

        with SessionLocal() as db:
            # 1. Explicit meters 2 & 3 on [14:00Z, 15:00Z] -> complete selected sum (125 kWh) & blocked plant total
            res_ok = read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=[" 3 ", "2", "3"],
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
                db=db,
            )
            b_ok = res_ok.model_dump(mode="json")
            assert b_ok["requested_meter_ids"] == ["2", "3"]
            assert b_ok["unit_code"] == "kWh"
            assert b_ok["unit_symbol"] == "kWh"
            assert b_ok["plant_total_value"] is None
            assert b_ok["plant_total_kwh"] is None
            assert b_ok["plant_total_status"] == "blocked_pending_sld"
            assert b_ok["selected_meters_total_status"] == "complete"
            assert Decimal(b_ok["selected_meters_total_value"]) == Decimal("125.00000000")
            assert Decimal(b_ok["selected_meters_total_kwh"]) == Decimal("125.00000000")
            assert b_ok["selected_meters_hierarchy_verified"] is False
            assert "UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION" in b_ok["selected_meters_quality_warnings"]

            # 2. observed_span with Meter 2 (gap + 506s + partial) & Meter 3 -> partial total & gap warning
            res_obs = read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2", "3"],
                period_type="yesterday",
                boundary_mode="observed_span",
                reference_date_local=date(2026, 12, 21),
                db=db,
            )
            b_obs = res_obs.model_dump(mode="json")
            assert b_obs["selected_meters_total_status"] == "partial"
            assert Decimal(b_obs["selected_meters_total_kwh"]) == Decimal("768.00000000")
            assert b_obs["selected_meters_is_continuous_verified"] is False
            assert b_obs["selected_meters_has_gap_intervals"] is True
            assert "PERIOD_CONTAINS_COMMUNICATION_GAPS" in b_obs["selected_meters_quality_warnings"]

            # 3. Mixing Meter 22 (unconfigured) -> HTTP 200 with unavailable item & null selected total
            res_m22 = read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2", "22"],
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
                db=db,
            )
            b_m22 = res_m22.model_dump(mode="json")
            assert b_m22["selected_meters_total_kwh"] is None
            assert b_m22["selected_meters_total_status"] == "unavailable"
            assert b_m22["unavailable_count"] == 1
            assert b_m22["meters"][1]["diagnostic_code"] == "METER_PARAMETER_NOT_CONFIGURED"

            # 4. Excluded Meter 1 -> 404; Cross-plant Meter 99 -> 422; Empty meter_ids -> 422
            with pytest.raises(HTTPException) as exc_m1:
                read_multi_meter_period_consumption(
                    plant_id="2011",
                    parameter_code="energy_consumption",
                    meter_ids=["2", "1"],
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_m1.value.status_code == 404

            with pytest.raises(HTTPException) as exc_xp:
                read_multi_meter_period_consumption(
                    plant_id="2011",
                    parameter_code="energy_consumption",
                    meter_ids=["2", "99"],
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_xp.value.status_code == 422

            with pytest.raises(HTTPException) as exc_empty:
                read_multi_meter_period_consumption(
                    plant_id="2011",
                    parameter_code="energy_consumption",
                    meter_ids=[],
                    period_type="today",
                    reference_date_local=date(2026, 12, 20),
                    db=db,
                )
            assert exc_empty.value.status_code == 422

        class _BrokenDb:
            def get(self, *_args, **_kwargs):
                raise OperationalError("SELECT 1", {}, Exception("db down"))

        with pytest.raises(HTTPException) as exc_503:
            read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="energy_consumption",
                meter_ids=["2"],
                period_type="today",
                reference_date_local=date(2026, 12, 20),
                db=_BrokenDb(),  # type: ignore[arg-type]
            )
        assert exc_503.value.status_code == 503
    finally:
        engine.dispose()


def test_cumulative_interval_ledger_endpoint_handler_and_errors() -> None:
    engine = _sqlite_fk_engine()
    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )
    try:
        with SessionLocal() as db:
            _seed_api_fixture(db)

        with SessionLocal() as db:
            # 1. Keyset pagination page 1 (limit=2) on Meter 2 (4 persisted intervals total)
            page1 = read_cumulative_intervals(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                limit=2,
                db=db,
            )
            b1 = page1.model_dump(mode="json")
            assert b1["pagination_mode"] == "keyset_cursor"
            assert b1["returned_count"] == 2
            assert b1["has_more"] is True
            assert b1["next_cursor"] is not None
            assert b1["cadence_status"] == "unconfigured"
            assert b1["standard_interval_filtering_supported"] is False
            assert b1["intervals"][0]["interval_classification"] == "no_baseline"
            assert b1["intervals"][1]["interval_classification"] == "long_gap"

            # 2. Page 2 using next_cursor
            page2 = read_cumulative_intervals(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                cursor=b1["next_cursor"],
                limit=2,
                db=db,
            )
            b2 = page2.model_dump(mode="json")
            assert b2["returned_count"] == 2
            assert b2["has_more"] is False
            assert b2["next_cursor"] is None
            assert "NON_UNIFORM_INTERVAL_DURATION" in b2["quality_warnings"]
            assert [r["interval_classification"] for r in b2["intervals"]] == [
                "duration_unverified",
                "duration_unverified",
            ]

            # 3. standard_intervals_only=True with NULL expected cadence -> 422 EXPECTED_INTERVAL_UNCONFIGURED
            with pytest.raises(HTTPException) as exc_std_unconf:
                read_cumulative_intervals(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="energy_consumption",
                    start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                    end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                    standard_intervals_only=True,
                    db=db,
                )
            assert exc_std_unconf.value.status_code == 422
            assert "EXPECTED_INTERVAL_UNCONFIGURED" in str(exc_std_unconf.value.detail)

            # 4. Invalid cursor / blank ID / non-cumulative -> 422; Meter 1 / Meter 22 -> 404
            with pytest.raises(HTTPException) as exc_bad_cursor:
                read_cumulative_intervals(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="energy_consumption",
                    start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                    end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                    cursor="bad-cursor",
                    db=db,
                )
            assert exc_bad_cursor.value.status_code == 422

            with pytest.raises(HTTPException) as exc_ap:
                read_cumulative_intervals(
                    plant_id="2011",
                    meter_id="2",
                    parameter_code="active_power",
                    start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                    end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                    db=db,
                )
            assert exc_ap.value.status_code == 422

            for missing_mid in ("1", "22"):
                with pytest.raises(HTTPException) as exc_404:
                    read_cumulative_intervals(
                        plant_id="2011",
                        meter_id=missing_mid,
                        parameter_code="energy_consumption",
                        start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                        end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                        db=db,
                    )
                assert exc_404.value.status_code == 404

        class _BrokenDb:
            def get(self, *_args, **_kwargs):
                raise OperationalError("SELECT 1", {}, Exception("db down"))

        with pytest.raises(HTTPException) as exc_503:
            read_cumulative_intervals(
                plant_id="2011",
                meter_id="2",
                parameter_code="energy_consumption",
                start_time_utc=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc),
                db=_BrokenDb(),  # type: ignore[arg-type]
            )
        assert exc_503.value.status_code == 503
    finally:
        engine.dispose()


def test_water_total_volume_kl_endpoints_and_mixed_unit_serialization() -> None:
    engine = _sqlite_fk_engine()
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        with SessionLocal() as db:
            kl = EngineeringUnit(unit_code="KL", display_symbol="KL", quantity_type="volume")
            liters = EngineeringUnit(unit_code="L", display_symbol="L", quantity_type="volume")
            total_vol = MeasurementParameter(
                parameter_code="total_volume",
                display_name="Total Water Volume",
                utility_type="water",
                default_unit_code="KL",
                value_semantics="cumulative_register",
                min_valid_value=Decimal("0"),
                is_active=True,
            )
            plant = Plant(
                plant_id="2011",
                plant_code="2011",
                plant_name="Plant 2011",
                timezone="Asia/Kolkata",
                is_active=True,
            )
            src = TelemetrySource(
                source_id="SRC-WATER-API-TEST",
                source_name="Water API Test Source",
                source_type="manual",
                default_timezone="UTC",
                is_active=True,
            )
            db.add_all([kl, liters, total_vol, plant, src])
            db.flush()

            for meter_id, meter_name, unit_code, vals in (
                ("W1", "Fresh_Intake_API", "KL", [("100.0", "112.5")]),
                ("W2", "Cooling_API", "KL", [("200.0", "207.5")]),
                ("W3", "Liters_API", "L", [("5000", "6500")]),
            ):
                db.add(
                    Meter(
                        meter_id=meter_id,
                        plant_id="2011",
                        meter_name=meter_name,
                        utility_type="water",
                        scope_type="area",
                        include_in_plant_total=False,
                        is_active=True,
                    )
                )
                mp = MeterParameter(
                    meter_id=meter_id,
                    parameter_code="total_volume",
                    target_unit_code=unit_code,
                    reading_mode="cumulative_register",
                    reset_policy="flag_unavailable",
                    expected_interval_seconds=900,
                    dedup_policy="latest_wins",
                    is_active=True,
                )
                db.add(mp)
                db.flush()
                db.add(
                    MeterParameterMapping(
                        meter_parameter_id=mp.id,
                        source_id="SRC-WATER-API-TEST",
                        source_measurement="WATER_API",
                        source_field="TotalVolume",
                        source_data_type="float",
                        source_unit_code=unit_code,
                        conversion_factor=Decimal("1"),
                        conversion_offset=Decimal("0"),
                        priority=1,
                        mapping_status="verified",
                        is_active=True,
                    )
                )
                db.flush()
                v0, v1 = vals[0]
                raw = [
                    ProviderRawTelemetryRecord(
                        meter_parameter_id=mp.id,
                        source_id="SRC-WATER-API-TEST",
                        timestamp=datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc),
                        raw_value=v0,
                        source_measurement="WATER_API",
                        source_field="TotalVolume",
                        raw_unit_code=unit_code,
                    ),
                    ProviderRawTelemetryRecord(
                        meter_parameter_id=mp.id,
                        source_id="SRC-WATER-API-TEST",
                        timestamp=datetime(2026, 12, 20, 8, 15, 0, tzinfo=timezone.utc),
                        raw_value=v1,
                        source_measurement="WATER_API",
                        source_field="TotalVolume",
                        raw_unit_code=unit_code,
                    ),
                ]
                persist_telemetry_batch(
                    db,
                    metadata=TelemetryJobMetadata(
                        source_id="SRC-WATER-API-TEST",
                        plant_id="2011",
                        job_type="manual_batch",
                    ),
                    processing_result=process_raw_telemetry_batch(db, raw),
                    raw_records=raw,
                    persist_cumulative_intervals=True,
                    cumulative_policy=CumulativeDeltaPolicy(max_gap_seconds=1800),
                )
            db.commit()

        with SessionLocal() as db:
            # 1. Single-meter complete KL response
            single = read_meter_period_consumption(
                plant_id="2011",
                meter_id="W1",
                parameter_code="total_volume",
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 8, 15, 0, tzinfo=timezone.utc),
                db=db,
            ).model_dump(mode="json")
            assert single["status"] == "complete"
            assert single["unit_code"] == "KL"
            assert single["unit_symbol"] == "KL"
            assert Decimal(single["consumption_value"]) == Decimal("12.50000000")
            assert single["consumption_kwh"] is None

            # 2. Multi-meter uniform KL complete response
            multi = read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="total_volume",
                meter_ids=["W1", "W2"],
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 8, 15, 0, tzinfo=timezone.utc),
                db=db,
            ).model_dump(mode="json")
            assert multi["unit_code"] == "KL"
            assert multi["unit_symbol"] == "KL"
            assert multi["plant_total_value"] is None
            assert multi["plant_total_kwh"] is None
            assert multi["plant_total_status"] == "blocked_pending_sld"
            assert multi["selected_meters_total_status"] == "complete"
            assert Decimal(multi["selected_meters_total_value"]) == Decimal("20.00000000")
            assert multi["selected_meters_total_kwh"] is None

            # 3. Multi-meter mixed KL + L -> unavailable & never sums across units
            mixed = read_multi_meter_period_consumption(
                plant_id="2011",
                parameter_code="total_volume",
                meter_ids=["W1", "W3"],
                period_type="custom",
                start_time_utc=datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 20, 8, 15, 0, tzinfo=timezone.utc),
                db=db,
            ).model_dump(mode="json")
            assert mixed["unit_code"] is None
            assert mixed["unit_symbol"] is None
            assert mixed["selected_meters_total_status"] == "unavailable"
            assert mixed["selected_meters_total_value"] is None
            assert mixed["selected_meters_total_kwh"] is None
            assert "UNIT_MISMATCH_ACROSS_SELECTED_METERS" in mixed["selected_meters_quality_warnings"]

            # 4. Ledger returns unit_code=KL cleanly
            ledger = read_cumulative_intervals(
                plant_id="2011",
                meter_id="W1",
                parameter_code="total_volume",
                start_time_utc=datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc),
                end_time_utc=datetime(2026, 12, 21, 0, 0, 0, tzinfo=timezone.utc),
                db=db,
            ).model_dump(mode="json")
            assert ledger["unit_code"] == "KL"
            assert ledger["returned_count"] == 2
            assert Decimal(ledger["intervals"][1]["consumption_delta"]) == Decimal("12.50000000")
    finally:
        engine.dispose()
