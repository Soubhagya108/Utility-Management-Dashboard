from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterator

from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.telemetry_ingestion import (
    ProviderBatchResponse,
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    TelemetryBatchRequest,
)
from app.schemas.telemetry_orchestration import (
    ExplicitAggregationWindow,
    TelemetryOrchestrationRequest,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import (
    MasterDataDatabaseError,
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_orchestrator import (
    fetch_and_orchestrate_telemetry,
    orchestrate_telemetry_batch,
)


def _utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _enable_sqlite_fks(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_fk_pragma(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


class _FakeAdapter:
    def __init__(self, handler: object) -> None:
        self._handler = handler

    def fetch_telemetry_batch(
        self,
        request: TelemetryBatchRequest,
    ) -> ProviderBatchResponse:
        return self._handler(request)  # type: ignore[operator, no-any-return]


@pytest.fixture()
def orchestrator_db() -> Iterator[tuple[Session, Engine, dict[str, object]]]:
    engine = create_engine("sqlite:///:memory:", future=True)
    _enable_sqlite_fks(engine)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        db.add_all(
            [
                EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy"),
                EngineeringUnit(unit_code="Wh", display_symbol="Wh", quantity_type="energy"),
                EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power"),
                EngineeringUnit(unit_code="state", display_symbol="state", quantity_type="dimensionless"),
            ]
        )
        db.add_all(
            [
                MeasurementParameter(
                    parameter_code="active_energy",
                    display_name="Active Energy",
                    utility_type="electricity",
                    default_unit_code="kWh",
                    value_semantics="cumulative_register",
                    min_valid_value=Decimal("0"),
                ),
                MeasurementParameter(
                    parameter_code="active_power",
                    display_name="Active Power",
                    utility_type="electricity",
                    default_unit_code="kW",
                    value_semantics="instantaneous",
                    min_valid_value=Decimal("0"),
                ),
                MeasurementParameter(
                    parameter_code="breaker_status",
                    display_name="Breaker Status",
                    utility_type="electricity",
                    default_unit_code="state",
                    value_semantics="state_flag",
                ),
            ]
        )
        db.add(Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant 1"))
        db.add(Plant(plant_id="PLT-SYN-2", plant_name="Synthetic Plant 2"))
        db.add(Area(area_id="AREA-1", plant_id="PLT-SYN-1", area_name="Process"))
        db.add(Area(area_id="AREA-OTHER", plant_id="PLT-SYN-2", area_name="Other"))
        db.add_all(
            [
                TelemetrySource(
                    source_id="SRC-A",
                    source_name="Synthetic Source A",
                    source_type="influxdb_v2",
                    influx_org="syn-org",
                    influx_bucket="syn-bucket-a",
                ),
                TelemetrySource(
                    source_id="SRC-B",
                    source_name="Synthetic Source B",
                    source_type="influxdb_v3",
                    influx_bucket="syn-bucket-b",
                ),
            ]
        )
        db.flush()

        m_main = Meter(
            meter_id="MTR-MAIN",
            meter_name="Synthetic Main Meter",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-1",
            include_in_plant_total=True,
        )
        m_sub = Meter(
            meter_id="MTR-SUB",
            meter_name="Synthetic Sub Meter",
            utility_type="electricity",
            scope_type="area",
            plant_id="PLT-SYN-1",
            area_id="AREA-1",
            parent_meter_id="MTR-MAIN",
            include_in_plant_total=False,
        )
        db.add_all([m_main, m_sub])
        db.flush()

        mp_main_energy = MeterParameter(
            meter_id="MTR-MAIN",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="rollover_wrap",
            register_max_value=Decimal("1000"),
            rollover_threshold_ratio=Decimal("0.9000"),
            expected_interval_seconds=900,
            freshness_stale_seconds=1800,
            offline_timeout_seconds=3600,
        )
        mp_main_power = MeterParameter(
            meter_id="MTR-MAIN",
            parameter_code="active_power",
            target_unit_code="kW",
            reading_mode="instantaneous",
            expected_interval_seconds=300,
            freshness_stale_seconds=600,
            offline_timeout_seconds=1800,
        )
        mp_main_state = MeterParameter(
            meter_id="MTR-MAIN",
            parameter_code="breaker_status",
            target_unit_code="state",
            reading_mode="state_flag",
            expected_interval_seconds=300,
            freshness_stale_seconds=600,
            offline_timeout_seconds=1800,
        )
        mp_sub_energy = MeterParameter(
            meter_id="MTR-SUB",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="flag_unavailable",
            expected_interval_seconds=900,
            freshness_stale_seconds=1800,
            offline_timeout_seconds=3600,
        )
        db.add_all([mp_main_energy, mp_main_power, mp_main_state, mp_sub_energy])
        db.flush()

        db.add_all(
            [
                MeterParameterMapping(
                    meter_parameter_id=mp_main_energy.id,
                    source_id="SRC-A",
                    priority=1,
                    source_measurement="syn_elec",
                    source_field="wh_total",
                    source_unit_code="Wh",
                    conversion_factor=Decimal("0.001"),
                    sentinel_error_values=[-999],
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_main_energy.id,
                    source_id="SRC-B",
                    priority=2,
                    source_measurement="syn_backup",
                    source_field="kwh_backup",
                    source_unit_code="kWh",
                    conversion_factor=Decimal("1"),
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_main_power.id,
                    source_id="SRC-A",
                    priority=1,
                    source_measurement="syn_elec",
                    source_field="kw_inst",
                    source_unit_code="kW",
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_main_state.id,
                    source_id="SRC-A",
                    priority=1,
                    source_measurement="syn_elec",
                    source_field="breaker",
                    source_data_type="string",
                    source_unit_code="state",
                    source_value_mapping={"CLOSED": 1, "OPEN": 0},
                    mapping_status="verified",
                ),
                # Intentionally leave mp_sub_energy unmapped for mapping-failure test unless added
            ]
        )
        db.commit()

        yield db, engine, {
            "mp_main_energy": mp_main_energy,
            "mp_main_power": mp_main_power,
            "mp_main_state": mp_main_state,
            "mp_sub_energy": mp_sub_energy,
        }


def test_single_parameter_orchestration_with_prior_baseline_and_determinism(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_energy = ctx["mp_main_energy"]
    assert isinstance(mp_energy, MeterParameter)

    t0 = _utc(2026, 11, 1, 10, 0)
    t1 = _utc(2026, 11, 1, 10, 15)
    t_eval = _utc(2026, 11, 1, 10, 20)

    baseline = NormalizedTelemetrySample(
        meter_id="MTR-MAIN",
        parameter_code="active_energy",
        raw_value=Decimal("980000"),
        raw_unit_code="Wh",
        normalized_value=Decimal("980"),
        target_unit_code="kWh",
        timestamp_utc=t0,
        quality_status="valid",
        source_id="SRC-A",
        mapping_id=1,
    )

    req = TelemetryOrchestrationRequest(
        plant_id="PLT-SYN-1",
        scope="plant",
        target_meter_parameter_ids=[mp_energy.id],
        start_time_utc=t0,
        end_time_utc=_utc(2026, 11, 1, 10, 30),
        evaluated_at_utc=t_eval,
        aggregation_windows=[ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1)],
        prior_cumulative_baselines={mp_energy.id: baseline},
    )
    raw = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_measurement="syn_elec",
            source_field="wh_total",
            timestamp=t1,
            raw_value=20000,
            raw_unit_code="Wh",
        )
    ]

    res1 = orchestrate_telemetry_batch(db, request=req, raw_records=raw)
    res2 = orchestrate_telemetry_batch(db, request=req, raw_records=raw)

    # Identical inputs produce identical deterministic output
    assert res1.model_dump() == res2.model_dump()
    assert res1.orchestration_status == "complete"
    assert res1.hierarchy_validation.is_valid is True
    assert len(res1.parameter_outcomes) == 1

    out = res1.parameter_outcomes[0]
    assert out.freshness.health_status == "fresh"
    assert out.freshness.latest_usable_timestamp_utc == t1
    assert out.cumulative_result is not None
    assert out.cumulative_result.total_computed_consumption == Decimal("40")
    assert out.cumulative_result.intervals[1].rollover_applied is True


def test_mixed_parameter_partitioning_freshness_and_invalid_samples(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_e = ctx["mp_main_energy"]
    mp_p = ctx["mp_main_power"]
    mp_s = ctx["mp_main_state"]
    assert isinstance(mp_e, MeterParameter)
    assert isinstance(mp_p, MeterParameter)
    assert isinstance(mp_s, MeterParameter)

    t0 = _utc(2026, 11, 2, 10, 0)
    t1 = _utc(2026, 11, 2, 10, 15)
    t_inv = _utc(2026, 11, 2, 10, 20)
    t_eval = _utc(2026, 11, 2, 10, 21)

    req = TelemetryOrchestrationRequest(
        plant_id="PLT-SYN-1",
        scope="plant",
        target_meter_parameter_ids=[mp_e.id, mp_p.id, mp_s.id],
        start_time_utc=t0,
        end_time_utc=_utc(2026, 11, 2, 10, 30),
        evaluated_at_utc=t_eval,
    )
    mixed_raw = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-A",
            timestamp=t0,
            raw_value=100000,
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-A",
            timestamp=t1,
            raw_value=125000,
        ),
        # Invalid sentinel sample remains unusable and never enters official KPIs
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_e.id,
            source_id="SRC-A",
            timestamp=t_inv,
            raw_value=-999,
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_p.id,
            source_id="SRC-A",
            timestamp=t0,
            raw_value=Decimal("52.5"),
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_s.id,
            source_id="SRC-A",
            timestamp=t1,
            raw_value="CLOSED",
        ),
    ]

    res = orchestrate_telemetry_batch(db, request=req, raw_records=mixed_raw)
    assert res.orchestration_status == "degraded"
    assert "INVALID_SAMPLES_PRESENT" in res.diagnostic_codes
    assert "UNRESOLVED_CUMULATIVE_INTERVALS" in res.diagnostic_codes

    by_code = {o.parameter_code: o for o in res.parameter_outcomes}
    # Cumulative only computed for cumulative_register parameter
    e_out = by_code["active_energy"]
    assert e_out.cumulative_result is not None
    assert e_out.usable_sample_count == 2
    assert e_out.invalid_or_unusable_sample_count == 1
    assert e_out.cumulative_result.total_computed_consumption == Decimal("25")
    assert e_out.cumulative_result.intervals[2].calculation_status == "unresolved"
    # Freshness still anchors on t1 (latest valid), not t_inv
    assert e_out.freshness.health_status == "fresh"
    assert e_out.freshness.latest_usable_timestamp_utc == t1
    assert e_out.freshness.latest_received_timestamp_utc == t_inv

    # Non-cumulative parameters keep cumulative_result=None
    p_out = by_code["active_power"]
    assert p_out.cumulative_result is None
    assert p_out.freshness.health_status == "stale"  # 10:00 -> 10:21 = 1260s (>600s stale, <=1800s offline)

    s_out = by_code["breaker_status"]
    assert s_out.cumulative_result is None
    assert s_out.freshness.health_status == "delayed"  # 10:15 -> 10:21 = 360s (>300s, <=600s)


def test_provider_failure_and_mapping_failure_preservation(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_e = ctx["mp_main_energy"]
    mp_sub_e = ctx["mp_sub_energy"]
    assert isinstance(mp_e, MeterParameter)
    assert isinstance(mp_sub_e, MeterParameter)

    t0 = _utc(2026, 11, 3, 10, 0)
    t1 = _utc(2026, 11, 3, 10, 15)

    def _fail_primary(req: TelemetryBatchRequest) -> ProviderBatchResponse:
        raise TimeoutError("Simulated primary timeout")

    def _backup_ok(req: TelemetryBatchRequest) -> ProviderBatchResponse:
        return ProviderBatchResponse(
            source_id=req.source_id,
            start_time_utc=req.start_time_utc,
            end_time_utc=req.end_time_utc,
            records=[
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_e.id,
                    source_id="SRC-B",
                    timestamp=t0,
                    raw_value=10,
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_e.id,
                    source_id="SRC-B",
                    timestamp=t1,
                    raw_value=15,
                ),
                # Unmapped sub-meter parameter record
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_sub_e.id,
                    source_id="SRC-B",
                    timestamp=t1,
                    raw_value=5,
                ),
            ],
            errors=[
                ProviderSourceError(
                    source_id=req.source_id,
                    error_code="partial_window",
                    message="Simulated backup warning",
                )
            ],
            is_partial=True,
        )

    req = TelemetryOrchestrationRequest(
        plant_id="PLT-SYN-1",
        scope="plant",
        target_meter_parameter_ids=[mp_e.id, mp_sub_e.id],
        start_time_utc=t0,
        end_time_utc=_utc(2026, 11, 3, 10, 30),
        evaluated_at_utc=_utc(2026, 11, 3, 10, 20),
    )
    req_a = TelemetryBatchRequest(source_id="SRC-A", start_time_utc=t0, end_time_utc=_utc(2026, 11, 3, 10, 30))
    req_b = TelemetryBatchRequest(source_id="SRC-B", start_time_utc=t0, end_time_utc=_utc(2026, 11, 3, 10, 30))

    res = fetch_and_orchestrate_telemetry(
        db,
        request=req,
        acquisitions=[
            (_FakeAdapter(_fail_primary), req_a),
            (_FakeAdapter(_backup_ok), req_b),
        ],
    )
    assert res.orchestration_status == "degraded"
    assert len(res.provider_errors) == 2
    assert "PROVIDER_ERRORS_PRESENT" in res.diagnostic_codes

    by_id = {o.meter_parameter_id: o for o in res.parameter_outcomes}
    # Primary timeout + backup error did NOT prevent valid backup data on mp_e from working!
    assert by_id[mp_e.id].cumulative_result is not None
    assert by_id[mp_e.id].cumulative_result.total_computed_consumption == Decimal("5")
    # Unmapped mp_sub_e preserves both provider + mapping error flags when provider errors exist,
    # and classifies explicitly as MAPPING_FAILURE when evaluated without provider errors.
    assert by_id[mp_sub_e.id].freshness.diagnostic_code == "PROVIDER_FAILURE"
    assert "MAPPING_ERRORS_PRESENT" in by_id[mp_sub_e.id].freshness.diagnostic_flags
    assert "PROVIDER_ERRORS_PRESENT" in by_id[mp_sub_e.id].freshness.diagnostic_flags
    assert any(
        r.meter_parameter_id == mp_sub_e.id and r.status == "missing_mapping"
        for r in res.unmatched_or_diagnostic_records
    )

    mapping_only_res = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            target_meter_parameter_ids=[mp_sub_e.id],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 3, 10, 30),
            evaluated_at_utc=_utc(2026, 11, 3, 10, 20),
        ),
        raw_records=[
            ProviderRawTelemetryRecord(
                meter_parameter_id=mp_sub_e.id,
                source_id="SRC-B",
                timestamp=t1,
                raw_value=5,
            )
        ],
    )
    assert mapping_only_res.orchestration_status == "degraded"
    assert mapping_only_res.parameter_outcomes[0].freshness.diagnostic_code == "MAPPING_FAILURE"


def test_request_timestamp_scope_validation_and_db_error_propagation(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, _, _ = orchestrator_db
    t0 = _utc(2026, 11, 4, 10, 0)
    t1 = _utc(2026, 11, 4, 10, 30)

    # Naive timestamps rejected
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            start_time_utc=datetime(2026, 11, 4, 10, 0),
            end_time_utc=t1,
            evaluated_at_utc=t1,
        )

    # start_time_utc >= end_time_utc rejected
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            start_time_utc=t1,
            end_time_utc=t0,
            evaluated_at_utc=t1,
        )

    # Excessive span > 366 days rejected
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            start_time_utc=t0,
            end_time_utc=t0 + timedelta(days=400),
            evaluated_at_utc=t1,
        )

    # Scope validation: missing area_id / root_meter_id / meter_ids / conflicting plant fields
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="area",
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
        )
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="subtree",
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
        )
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="meter_set",
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
        )
    with pytest.raises(ValidationError):
        TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            area_id="AREA-1",
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
        )

    # Unknown plant / cross-plant area / unknown subtree root
    with pytest.raises(MasterDataNotFoundError):
        orchestrate_telemetry_batch(
            db,
            request=TelemetryOrchestrationRequest(
                plant_id="PLT-UNKNOWN",
                start_time_utc=t0,
                end_time_utc=t1,
                evaluated_at_utc=t1,
            ),
            raw_records=[],
        )
    with pytest.raises(MasterDataValidationError):
        orchestrate_telemetry_batch(
            db,
            request=TelemetryOrchestrationRequest(
                plant_id="PLT-SYN-1",
                scope="area",
                area_id="AREA-OTHER",
                start_time_utc=t0,
                end_time_utc=t1,
                evaluated_at_utc=t1,
            ),
            raw_records=[],
        )
    with pytest.raises(MasterDataNotFoundError):
        orchestrate_telemetry_batch(
            db,
            request=TelemetryOrchestrationRequest(
                plant_id="PLT-SYN-1",
                scope="subtree",
                root_meter_id="MTR-UNKNOWN",
                start_time_utc=t0,
                end_time_utc=t1,
                evaluated_at_utc=t1,
            ),
            raw_records=[],
        )

    # SQLAlchemyError converts cleanly to MasterDataDatabaseError
    def _raise_db_err(*_args: object, **_kwargs: object) -> object:
        raise SQLAlchemyError("simulated outage")

    monkeypatch.setattr(db, "get", _raise_db_err)
    with pytest.raises(MasterDataDatabaseError):
        orchestrate_telemetry_batch(
            db,
            request=TelemetryOrchestrationRequest(
                plant_id="PLT-SYN-1",
                start_time_utc=t0,
                end_time_utc=t1,
                evaluated_at_utc=t1,
            ),
            raw_records=[],
        )


def test_orchestrator_avoids_n_plus_1_database_queries(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, engine, ctx = orchestrator_db
    mp_e = ctx["mp_main_energy"]
    mp_p = ctx["mp_main_power"]
    assert isinstance(mp_e, MeterParameter)
    assert isinstance(mp_p, MeterParameter)

    mp_e_id = mp_e.id
    mp_p_id = mp_p.id
    base = _utc(2026, 11, 5, 0, 0)

    def _run_and_count(sample_count: int) -> int:
        raw = []
        for idx in range(sample_count):
            raw.append(
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_e_id,
                    source_id="SRC-A",
                    timestamp=base + timedelta(minutes=15 * idx),
                    raw_value=1000 * (idx + 1),
                )
            )
            raw.append(
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_p_id,
                    source_id="SRC-A",
                    timestamp=base + timedelta(minutes=15 * idx),
                    raw_value=Decimal("25.5"),
                )
            )
        req = TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            target_meter_parameter_ids=[mp_e_id, mp_p_id],
            start_time_utc=base,
            end_time_utc=base + timedelta(days=2),
            evaluated_at_utc=base + timedelta(minutes=15 * sample_count),
        )
        db.expire_all()
        queries: list[str] = []

        def _capture(
            _conn: object,
            _cursor: object,
            statement: str,
            _parameters: object,
            _context: object,
            _executemany: bool,
        ) -> None:
            queries.append(statement)

        event.listen(engine, "before_cursor_execute", _capture)
        try:
            res = orchestrate_telemetry_batch(db, request=req, raw_records=raw)
        finally:
            event.remove(engine, "before_cursor_execute", _capture)
        assert res.batch_result.total_input_records == sample_count * 2
        return len(queries)

    small_count = _run_and_count(2)
    large_count = _run_and_count(40)
    # Bounded SQL count remains identical regardless of batch size (zero N+1 queries)
    assert small_count == large_count
    assert large_count <= 10


def test_cumulative_plant_aggregation_unresolved_reset_and_double_count_prevention(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_main_e = ctx["mp_main_energy"]
    mp_sub_e = ctx["mp_sub_energy"]
    assert isinstance(mp_main_e, MeterParameter)
    assert isinstance(mp_sub_e, MeterParameter)

    # Enable mapping for mp_sub_energy so both parent and child receive valid telemetry;
    # plant aggregate must still only count MTR-MAIN (include_in_plant_total=True) -> no double count.
    db.add(
        MeterParameterMapping(
            meter_parameter_id=mp_sub_e.id,
            source_id="SRC-A",
            priority=1,
            source_measurement="syn_sub",
            source_field="kwh_sub",
            source_unit_code="kWh",
            mapping_status="verified",
        )
    )
    # Give mp_sub_e reset_policy="flag_unavailable" (default) and test unresolved reset on subtree.
    db.commit()

    t0 = _utc(2026, 11, 6, 10, 0)
    t1 = _utc(2026, 11, 6, 10, 15)
    t2 = _utc(2026, 11, 6, 10, 30)

    raw = [
        # MTR-MAIN: 100 kWh -> 140 kWh (+40) -> 165 kWh (+25)
        ProviderRawTelemetryRecord(meter_parameter_id=mp_main_e.id, source_id="SRC-A", timestamp=t0, raw_value=100000),
        ProviderRawTelemetryRecord(meter_parameter_id=mp_main_e.id, source_id="SRC-A", timestamp=t1, raw_value=140000),
        ProviderRawTelemetryRecord(meter_parameter_id=mp_main_e.id, source_id="SRC-A", timestamp=t2, raw_value=165000),
        # MTR-SUB: 200 -> 220 (+20) -> 10 (unverified negative reset drop under flag_unavailable)
        ProviderRawTelemetryRecord(meter_parameter_id=mp_sub_e.id, source_id="SRC-A", timestamp=t0, raw_value=200),
        ProviderRawTelemetryRecord(meter_parameter_id=mp_sub_e.id, source_id="SRC-A", timestamp=t1, raw_value=220),
        ProviderRawTelemetryRecord(meter_parameter_id=mp_sub_e.id, source_id="SRC-A", timestamp=t2, raw_value=10),
    ]

    # 1. Plant scope: only MTR-MAIN included (40, then 25), MTR-SUB excluded (no double count).
    plant_res = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            parameter_codes=["active_energy"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 6, 11, 0),
            evaluated_at_utc=t2,
            aggregation_windows=[
                ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1),
                ExplicitAggregationWindow(start_time_utc=t1, end_time_utc=t2),
            ],
        ),
        raw_records=raw,
    )
    assert len(plant_res.aggregates) == 2
    assert plant_res.aggregates[0].quality_state == "complete"
    assert plant_res.aggregates[0].total_value == Decimal("40")
    assert plant_res.aggregates[0].contributing_meter_ids == ["MTR-MAIN"]
    assert plant_res.aggregates[1].total_value == Decimal("25")

    # 2. Meter-set targeting MTR-SUB: [t0, t1) is complete (+20), while [t1, t2) has unresolved reset -> invalid!
    sub_res = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="meter_set",
            meter_ids=["MTR-SUB"],
            parameter_codes=["active_energy"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 6, 11, 0),
            evaluated_at_utc=t2,
            aggregation_windows=[
                ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1),
                ExplicitAggregationWindow(start_time_utc=t1, end_time_utc=t2),
            ],
        ),
        raw_records=raw,
    )
    assert sub_res.orchestration_status == "degraded"
    assert sub_res.aggregates[0].quality_state == "complete"
    assert sub_res.aggregates[0].total_value == Decimal("20")
    assert sub_res.aggregates[1].quality_state == "invalid"
    assert sub_res.aggregates[1].total_value is None
    assert "INVALID_METER_CONTRIBUTION" in sub_res.aggregates[1].diagnostic_codes


def test_interval_delta_conventions_start_end_and_point_in_time(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, _ = orchestrator_db

    db.add(
        MeasurementParameter(
            parameter_code="interval_energy",
            display_name="Interval Energy",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="interval_delta",
            min_valid_value=Decimal("0"),
        )
    )
    m_start = Meter(
        meter_id="MTR-ID-START",
        meter_name="Interval Start Meter",
        utility_type="electricity",
        scope_type="plant",
        plant_id="PLT-SYN-2",
        include_in_plant_total=True,
    )
    m_end = Meter(
        meter_id="MTR-ID-END",
        meter_name="Interval End Meter",
        utility_type="electricity",
        scope_type="plant",
        plant_id="PLT-SYN-2",
        include_in_plant_total=True,
    )
    m_pit = Meter(
        meter_id="MTR-ID-PIT",
        meter_name="Point In Time Ambiguous Meter",
        utility_type="electricity",
        scope_type="plant",
        plant_id="PLT-SYN-2",
        include_in_plant_total=True,
    )
    db.add_all([m_start, m_end, m_pit])
    db.flush()

    mp_start = MeterParameter(
        meter_id="MTR-ID-START",
        parameter_code="interval_energy",
        target_unit_code="kWh",
        reading_mode="interval_delta",
        expected_interval_seconds=900,
        freshness_stale_seconds=1800,
        offline_timeout_seconds=3600,
    )
    mp_end = MeterParameter(
        meter_id="MTR-ID-END",
        parameter_code="interval_energy",
        target_unit_code="kWh",
        reading_mode="interval_delta",
        expected_interval_seconds=900,
        freshness_stale_seconds=1800,
        offline_timeout_seconds=3600,
    )
    mp_pit = MeterParameter(
        meter_id="MTR-ID-PIT",
        parameter_code="interval_energy",
        target_unit_code="kWh",
        reading_mode="interval_delta",
        expected_interval_seconds=900,
        freshness_stale_seconds=1800,
        offline_timeout_seconds=3600,
    )
    db.add_all([mp_start, mp_end, mp_pit])
    db.flush()

    db.add_all(
        [
            MeterParameterMapping(
                meter_parameter_id=mp_start.id,
                source_id="SRC-A",
                priority=1,
                source_measurement="m_id",
                source_field="f_start",
                source_unit_code="kWh",
                timestamp_convention="interval_start",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp_end.id,
                source_id="SRC-A",
                priority=1,
                source_measurement="m_id",
                source_field="f_end",
                source_unit_code="kWh",
                timestamp_convention="interval_end",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp_pit.id,
                source_id="SRC-A",
                priority=1,
                source_measurement="m_id",
                source_field="f_pit",
                source_unit_code="kWh",
                timestamp_convention="point_in_time",
                mapping_status="verified",
            ),
        ]
    )
    db.commit()

    t0 = _utc(2026, 11, 7, 10, 0)
    t1 = _utc(2026, 11, 7, 10, 15)

    # 1. Separate evaluation of interval_start (ts=10:00) + interval_end (ts=10:15) -> both resolve to [10:00, 10:15)!
    res_aligned = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-2",
            scope="meter_set",
            meter_ids=["MTR-ID-START", "MTR-ID-END"],
            parameter_codes=["interval_energy"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 7, 10, 30),
            evaluated_at_utc=t1,
            aggregation_windows=[ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1)],
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_start.id, source_id="SRC-A", timestamp=t0, raw_value=30),
            ProviderRawTelemetryRecord(meter_parameter_id=mp_end.id, source_id="SRC-A", timestamp=t1, raw_value=45),
        ],
    )
    assert res_aligned.orchestration_status == "complete"
    assert len(res_aligned.aggregates) == 1
    assert res_aligned.aggregates[0].quality_state == "complete"
    assert res_aligned.aggregates[0].total_value == Decimal("75")
    assert set(res_aligned.aggregates[0].contributing_meter_ids) == {"MTR-ID-START", "MTR-ID-END"}

    # 2. point_in_time convention must NOT assume interval start or end -> invalid aggregate with diagnostic!
    res_pit = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-2",
            scope="meter_set",
            meter_ids=["MTR-ID-PIT"],
            parameter_codes=["interval_energy"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 7, 10, 30),
            evaluated_at_utc=t1,
            aggregation_windows=[ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1)],
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_pit.id, source_id="SRC-A", timestamp=t1, raw_value=22),
        ],
    )
    assert res_pit.orchestration_status == "degraded"
    assert "AMBIGUOUS_POINT_IN_TIME_CONVENTION" in res_pit.diagnostic_codes
    assert res_pit.aggregates[0].quality_state == "invalid"
    assert res_pit.aggregates[0].total_value is None
    assert "UNRESOLVED_INTERVAL_BOUNDARY" in res_pit.aggregates[0].diagnostic_codes


def test_instantaneous_additive_non_additive_rejection_and_state_flag_diagnostic(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_main_p = ctx["mp_main_power"]
    mp_main_s = ctx["mp_main_state"]
    assert isinstance(mp_main_p, MeterParameter)
    assert isinstance(mp_main_s, MeterParameter)

    db.add(EngineeringUnit(unit_code="V", display_symbol="V", quantity_type="voltage"))
    db.add(
        MeasurementParameter(
            parameter_code="voltage_ln",
            display_name="Voltage L-N",
            utility_type="electricity",
            default_unit_code="V",
            value_semantics="instantaneous",
            min_valid_value=Decimal("0"),
        )
    )
    m_b1 = Meter(
        meter_id="MTR-BR-1",
        meter_name="Branch 1",
        utility_type="electricity",
        scope_type="plant",
        plant_id="PLT-SYN-2",
        include_in_plant_total=True,
    )
    m_b2 = Meter(
        meter_id="MTR-BR-2",
        meter_name="Branch 2",
        utility_type="electricity",
        scope_type="plant",
        plant_id="PLT-SYN-2",
        include_in_plant_total=True,
    )
    db.add_all([m_b1, m_b2])
    db.flush()

    mp_p1 = MeterParameter(
        meter_id="MTR-BR-1",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        expected_interval_seconds=300,
        freshness_stale_seconds=600,
        offline_timeout_seconds=1800,
    )
    mp_p2 = MeterParameter(
        meter_id="MTR-BR-2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        expected_interval_seconds=300,
        freshness_stale_seconds=600,
        offline_timeout_seconds=1800,
    )
    mp_v1 = MeterParameter(
        meter_id="MTR-BR-1",
        parameter_code="voltage_ln",
        target_unit_code="V",
        reading_mode="instantaneous",
        expected_interval_seconds=300,
        freshness_stale_seconds=600,
        offline_timeout_seconds=1800,
    )
    mp_v2 = MeterParameter(
        meter_id="MTR-BR-2",
        parameter_code="voltage_ln",
        target_unit_code="V",
        reading_mode="instantaneous",
        expected_interval_seconds=300,
        freshness_stale_seconds=600,
        offline_timeout_seconds=1800,
    )
    db.add_all([mp_p1, mp_p2, mp_v1, mp_v2])
    db.flush()

    for mp_inst, fld, unit in (
        (mp_p1, "kw1", "kW"),
        (mp_p2, "kw2", "kW"),
        (mp_v1, "v1", "V"),
        (mp_v2, "v2", "V"),
    ):
        db.add(
            MeterParameterMapping(
                meter_parameter_id=mp_inst.id,
                source_id="SRC-A",
                priority=1,
                source_measurement="m_inst",
                source_field=fld,
                source_unit_code=unit,
                mapping_status="verified",
            )
        )
    db.commit()

    t0 = _utc(2026, 11, 8, 12, 0)
    t1 = _utc(2026, 11, 8, 12, 5)

    # 1. Compatible additive power at aligned t0 sums 40 + 25 = 65 kW; reading at t1 stays separate!
    res_power = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-2",
            scope="meter_set",
            meter_ids=["MTR-BR-1", "MTR-BR-2"],
            parameter_codes=["active_power"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 8, 12, 15),
            evaluated_at_utc=t1,
            instant_timestamps_utc=[t0, t1],
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_p1.id, source_id="SRC-A", timestamp=t0, raw_value=40),
            ProviderRawTelemetryRecord(meter_parameter_id=mp_p2.id, source_id="SRC-A", timestamp=t0, raw_value=25),
            # Only mp_p1 reported at t1 -> t1 must be partial (40), never merged into t0!
            ProviderRawTelemetryRecord(meter_parameter_id=mp_p1.id, source_id="SRC-A", timestamp=t1, raw_value=42),
        ],
    )
    assert len(res_power.aggregates) == 2
    assert res_power.aggregates[0].interval_start_utc == t0
    assert res_power.aggregates[0].quality_state == "complete"
    assert res_power.aggregates[0].total_value == Decimal("65")
    assert res_power.aggregates[1].interval_start_utc == t1
    assert res_power.aggregates[1].quality_state == "partial"
    assert res_power.aggregates[1].total_value == Decimal("42")
    assert res_power.aggregates[1].missing_meter_ids == ["MTR-BR-2"]

    # 2. Explicit non-additive instantaneous voltage rejected with NON_ADDITIVE_PARAMETER
    res_voltage = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-2",
            scope="meter_set",
            meter_ids=["MTR-BR-1", "MTR-BR-2"],
            parameter_codes=["voltage_ln"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 8, 12, 15),
            evaluated_at_utc=t0,
            instant_timestamps_utc=[t0],
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_v1.id, source_id="SRC-A", timestamp=t0, raw_value=230),
            ProviderRawTelemetryRecord(meter_parameter_id=mp_v2.id, source_id="SRC-A", timestamp=t0, raw_value=231),
        ],
    )
    assert res_voltage.aggregates[0].quality_state == "invalid"
    assert res_voltage.aggregates[0].total_value is None
    assert "NON_ADDITIVE_PARAMETER" in res_voltage.aggregates[0].diagnostic_codes

    # 3. Explicit state_flag aggregation request emits NON_ADDITIVE_PARAMETER diagnostic while keeping sample/freshness
    res_state = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            parameter_codes=["breaker_status"],
            start_time_utc=t0,
            end_time_utc=_utc(2026, 11, 8, 12, 15),
            evaluated_at_utc=t0,
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_main_s.id, source_id="SRC-A", timestamp=t0, raw_value="CLOSED"),
        ],
    )
    assert res_state.parameter_outcomes[0].freshness.health_status == "fresh"
    assert res_state.parameter_outcomes[0].normalized_samples[0].normalized_value == Decimal("1")
    assert res_state.aggregates[0].quality_state == "invalid"
    assert res_state.aggregates[0].total_value is None
    assert "NON_ADDITIVE_PARAMETER" in res_state.aggregates[0].diagnostic_codes


def test_partial_unavailable_and_invalid_hierarchy_blocks_official_totals(
    orchestrator_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = orchestrator_db
    mp_main_e = ctx["mp_main_energy"]
    mp_sub_e = ctx["mp_sub_energy"]
    assert isinstance(mp_main_e, MeterParameter)
    assert isinstance(mp_sub_e, MeterParameter)

    t0 = _utc(2026, 11, 9, 10, 0)
    t1 = _utc(2026, 11, 9, 10, 15)

    # 1. All-meter-unavailable aggregation when no usable intervals exist for [t0, t1)
    unavail_res = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            parameter_codes=["active_energy"],
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
            aggregation_windows=[ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1)],
        ),
        raw_records=[],
    )
    assert unavail_res.orchestration_status == "partial"
    assert unavail_res.aggregates[0].quality_state == "unavailable"
    assert unavail_res.aggregates[0].total_value is None

    # 2. Corrupt hierarchy: flip MTR-SUB include_in_plant_total=True while parent MTR-MAIN is also True ->
    #    official plant aggregate MUST reject with quality_state="invalid" and total_value=None.
    m_sub = db.get(Meter, "MTR-SUB")
    assert m_sub is not None
    m_sub.include_in_plant_total = True
    db.commit()

    bad_hier_res = orchestrate_telemetry_batch(
        db,
        request=TelemetryOrchestrationRequest(
            plant_id="PLT-SYN-1",
            scope="plant",
            parameter_codes=["active_energy"],
            start_time_utc=t0,
            end_time_utc=t1,
            evaluated_at_utc=t1,
            aggregation_windows=[ExplicitAggregationWindow(start_time_utc=t0, end_time_utc=t1)],
        ),
        raw_records=[
            ProviderRawTelemetryRecord(meter_parameter_id=mp_main_e.id, source_id="SRC-A", timestamp=t0, raw_value=100000),
            ProviderRawTelemetryRecord(meter_parameter_id=mp_main_e.id, source_id="SRC-A", timestamp=t1, raw_value=140000),
        ],
    )
    assert bad_hier_res.hierarchy_validation.is_valid is False
    assert bad_hier_res.orchestration_status == "invalid"
    assert bad_hier_res.aggregates[0].quality_state == "invalid"
    assert bad_hier_res.aggregates[0].total_value is None
    assert "CONFLICTING_PLANT_TOTAL_HIERARCHY" in bad_hier_res.aggregates[0].diagnostic_codes
