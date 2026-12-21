from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.area import Area
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import CumulativeDeltaPolicy
from app.schemas.hierarchy_aggregation import AggregationPolicy
from app.schemas.telemetry_ingestion import (
    ProviderBatchResponse,
    ProviderRawTelemetryRecord,
    TelemetryBatchRequest,
)
from app.services.cumulative_register import (
    compute_meter_parameter_cumulative_consumption,
)
from app.services.meter_hierarchy_aggregation import (
    aggregate_cumulative_intervals,
    aggregate_plant_cumulative_intervals,
    load_plant_meters_for_aggregation,
)
from app.services.telemetry_freshness import evaluate_meter_parameters_health
from app.services.telemetry_ingestion_pipeline import (
    fetch_and_process_telemetry_batch,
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


class _SyntheticAdapter:
    def __init__(self, records_by_source: dict[str, list[ProviderRawTelemetryRecord]]) -> None:
        self._records_by_source = records_by_source

    def fetch_telemetry_batch(
        self,
        request: TelemetryBatchRequest,
    ) -> ProviderBatchResponse:
        return ProviderBatchResponse(
            source_id=request.source_id,
            start_time_utc=request.start_time_utc,
            end_time_utc=request.end_time_utc,
            records=self._records_by_source.get(request.source_id, []),
            errors=[],
        )


@pytest.fixture()
def e2e_db() -> Iterator[Session]:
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
                EngineeringUnit(unit_code="V", display_symbol="V", quantity_type="voltage"),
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
                    parameter_code="voltage_ln",
                    display_name="Voltage L-N",
                    utility_type="electricity",
                    default_unit_code="V",
                    value_semantics="instantaneous",
                    min_valid_value=Decimal("0"),
                ),
            ]
        )
        db.add(Plant(plant_id="PLT-SYN-E2E", plant_name="Synthetic E2E Plant"))
        db.add(Area(area_id="AREA-SYN-1", plant_id="PLT-SYN-E2E", area_name="Process"))
        db.add(
            TelemetrySource(
                source_id="SRC-SYN-1",
                source_name="Synthetic Provider 1",
                source_type="influxdb_v2",
                influx_org="syn-org",
                influx_bucket="syn-bucket",
                default_timezone="Asia/Kolkata",
            )
        )
        db.flush()

        # Synthetic parent incomer + two child meters (parent covers plant total)
        m_incomer = Meter(
            meter_id="MTR-SYN-INC",
            meter_name="Synthetic Incomer",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-E2E",
            include_in_plant_total=True,
        )
        m_sub1 = Meter(
            meter_id="MTR-SYN-SUB1",
            meter_name="Synthetic Sub 1",
            utility_type="electricity",
            scope_type="area",
            plant_id="PLT-SYN-E2E",
            area_id="AREA-SYN-1",
            parent_meter_id="MTR-SYN-INC",
            include_in_plant_total=False,
        )
        m_sub2 = Meter(
            meter_id="MTR-SYN-SUB2",
            meter_name="Synthetic Sub 2",
            utility_type="electricity",
            scope_type="area",
            plant_id="PLT-SYN-E2E",
            area_id="AREA-SYN-1",
            parent_meter_id="MTR-SYN-INC",
            include_in_plant_total=False,
        )
        db.add_all([m_incomer, m_sub1, m_sub2])
        db.flush()

        # Incomer: cumulative Wh -> kWh with rollover_wrap max=1000, ratio=0.9 + instantaneous kW
        mp_inc_energy = MeterParameter(
            meter_id="MTR-SYN-INC",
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
        mp_inc_power = MeterParameter(
            meter_id="MTR-SYN-INC",
            parameter_code="active_power",
            target_unit_code="kW",
            reading_mode="instantaneous",
            expected_interval_seconds=300,
            freshness_stale_seconds=600,
            offline_timeout_seconds=1800,
        )
        mp_sub1_energy = MeterParameter(
            meter_id="MTR-SYN-SUB1",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="flag_unavailable",
            expected_interval_seconds=900,
            freshness_stale_seconds=1800,
            offline_timeout_seconds=3600,
        )
        mp_sub2_energy = MeterParameter(
            meter_id="MTR-SYN-SUB2",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            reset_policy="flag_unavailable",
            expected_interval_seconds=900,
            freshness_stale_seconds=1800,
            offline_timeout_seconds=3600,
        )
        db.add_all([mp_inc_energy, mp_inc_power, mp_sub1_energy, mp_sub2_energy])
        db.flush()

        # Mappings: Incomer reports Wh (scale 0.001), Sub1 & Sub2 report kWh
        db.add_all(
            [
                MeterParameterMapping(
                    meter_parameter_id=mp_inc_energy.id,
                    source_id="SRC-SYN-1",
                    priority=1,
                    source_measurement="syn_elec",
                    source_field="wh_total",
                    source_unit_code="Wh",
                    conversion_factor=Decimal("0.001"),
                    sentinel_error_values=[-999],
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_inc_power.id,
                    source_id="SRC-SYN-1",
                    priority=1,
                    source_measurement="syn_elec",
                    source_field="kw_inst",
                    source_unit_code="kW",
                    conversion_factor=Decimal("1"),
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_sub1_energy.id,
                    source_id="SRC-SYN-1",
                    priority=1,
                    source_measurement="syn_sub",
                    source_field="kwh_sub1",
                    source_unit_code="kWh",
                    conversion_factor=Decimal("1"),
                    mapping_status="verified",
                ),
                MeterParameterMapping(
                    meter_parameter_id=mp_sub2_energy.id,
                    source_id="SRC-SYN-1",
                    priority=1,
                    source_measurement="syn_sub",
                    source_field="kwh_sub2",
                    source_unit_code="kWh",
                    conversion_factor=Decimal("1"),
                    mapping_status="verified",
                ),
            ]
        )
        db.commit()
        yield db


def test_end_to_end_pipeline_freshness_cumulative_and_hierarchy_aggregation(
    e2e_db: Session,
) -> None:
    db = e2e_db
    params = db.query(MeterParameter).order_by(MeterParameter.id.asc()).all()
    mp_by_key = {(p.meter_id, p.parameter_code): p for p in params}
    mp_inc_e = mp_by_key[("MTR-SYN-INC", "active_energy")]
    mp_inc_p = mp_by_key[("MTR-SYN-INC", "active_power")]
    mp_sub1_e = mp_by_key[("MTR-SYN-SUB1", "active_energy")]
    mp_sub2_e = mp_by_key[("MTR-SYN-SUB2", "active_energy")]

    t0 = _utc(2026, 10, 1, 10, 0)
    t1 = _utc(2026, 10, 1, 10, 15)
    t_bad = _utc(2026, 10, 1, 10, 20)
    t_power = _utc(2026, 10, 1, 10, 5)
    ist = timezone(timedelta(hours=5, minutes=30))

    raw_records = [
        # Incomer energy (Wh): 980,000 Wh -> 980 kWh at 10:00Z; wraps to 20,000 Wh -> 20 kWh at 10:15Z (IST timestamp!)
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_inc_e.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_elec",
            source_field="wh_total",
            timestamp=t0,
            raw_value=980000,
            raw_unit_code="Wh",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_inc_e.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_elec",
            source_field="wh_total",
            timestamp=t1.astimezone(ist),
            raw_value=20000,
            raw_unit_code="Wh",
        ),
        # Invalid sentinel / negative reading at 10:20Z -> must stay preserved as invalid, never KPI-usable
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_inc_e.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_elec",
            source_field="wh_total",
            timestamp=t_bad,
            raw_value=-999,
            raw_unit_code="Wh",
        ),
        # Instantaneous power parameter at different timestamp (10:05Z)
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_inc_p.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_elec",
            source_field="kw_inst",
            timestamp=t_power,
            raw_value=Decimal("160.5"),
            raw_unit_code="kW",
        ),
        # Child 1 cumulative energy (kWh): 100 -> 118 (+18 kWh)
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_sub1_e.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_sub",
            source_field="kwh_sub1",
            timestamp=t0,
            raw_value=100,
            raw_unit_code="kWh",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_sub1_e.id,
            source_id="SRC-SYN-1",
            source_measurement="syn_sub",
            source_field="kwh_sub1",
            timestamp=t1,
            raw_value=118,
            raw_unit_code="kWh",
        ),
        # Child 2 has NO telemetry received (missing meter scenario)
    ]

    # Step 1-3: Adapter -> Mapping Resolver -> Ingestion Pipeline -> Normalization
    adapter = _SyntheticAdapter({"SRC-SYN-1": raw_records})
    batch_res = fetch_and_process_telemetry_batch(
        db,
        adapter=adapter,
        request=TelemetryBatchRequest(
            source_id="SRC-SYN-1",
            start_time_utc=t0,
            end_time_utc=_utc(2026, 10, 1, 10, 30),
        ),
    )
    assert batch_res.total_input_records == 6
    assert len(batch_res.normalized_samples) == 6

    bad_samples = [s for s in batch_res.normalized_samples if not s.is_usable_for_official_kpi]
    assert len(bad_samples) == 1
    assert bad_samples[0].raw_value == Decimal("-999")
    assert bad_samples[0].quality_status == "invalid"
    assert "SENTINEL_ERROR_VALUE" in bad_samples[0].validation_flags

    # Step 4: Freshness evaluation at 10:22Z
    # Notice incomer energy's latest USABLE timestamp stays 10:15Z (age=420s -> fresh),
    # NOT 10:20Z invalid reading, and INVALID_READINGS_PRESENT diagnostic is retained.
    # Child 2 received zero readings -> unknown + NO_TELEMETRY_RECEIVED.
    eval_time = _utc(2026, 10, 1, 10, 22)
    health_evals = evaluate_meter_parameters_health(
        db,
        meter_parameter_ids=[mp_inc_e.id, mp_inc_p.id, mp_sub1_e.id, mp_sub2_e.id],
        evaluated_at=eval_time,
        batch_result=batch_res,
    )
    assert health_evals[0].health_status == "fresh"
    assert health_evals[0].latest_usable_timestamp_utc == t1
    assert health_evals[0].latest_received_timestamp_utc == t_bad
    assert "INVALID_READINGS_PRESENT" in health_evals[0].diagnostic_flags

    assert health_evals[1].health_status == "stale"  # 10:05 -> 10:22 = 1020s (>600s stale, <=1800s offline)
    assert health_evals[2].health_status == "fresh"
    assert health_evals[3].health_status == "unknown"
    assert health_evals[3].diagnostic_code == "NO_TELEMETRY_RECEIVED"

    # Step 5: Cumulative register calculation (explicit per-parameter filtering required)
    inc_cum = compute_meter_parameter_cumulative_consumption(
        db,
        meter_parameter_id=mp_inc_e.id,
        samples=[
            s for s in batch_res.normalized_samples
            if s.meter_id == "MTR-SYN-INC" and s.parameter_code == "active_energy"
        ],
        policy=CumulativeDeltaPolicy(max_gap_seconds=3600),
    )
    sub1_cum = compute_meter_parameter_cumulative_consumption(
        db,
        meter_parameter_id=mp_sub1_e.id,
        samples=[
            s for s in batch_res.normalized_samples
            if s.meter_id == "MTR-SYN-SUB1" and s.parameter_code == "active_energy"
        ],
    )
    # Incomer preserved original samples (including -0.999 invalid) without overwriting them
    assert len(inc_cum.preserved_samples) == 3
    assert inc_cum.intervals[1].rollover_applied is True
    assert inc_cum.intervals[1].consumption_delta == Decimal("40")
    assert inc_cum.intervals[2].calculation_status == "unresolved"
    assert inc_cum.intervals[2].diagnostic_code == "COUNTER_OUT_OF_BOUNDS"
    assert sub1_cum.intervals[1].consumption_delta == Decimal("18")

    all_intervals = [*inc_cum.intervals, *sub1_cum.intervals]

    # Step 6A: Plant-level total on [10:00, 10:15) uses MTR-SYN-INC (40 kWh) and prevents double counting
    plant_agg = aggregate_plant_cumulative_intervals(
        db,
        plant_id="PLT-SYN-E2E",
        parameter_code="active_energy",
        intervals=all_intervals,
        interval_start_utc=t0,
        interval_end_utc=t1,
    )
    assert plant_agg.quality_state == "complete"
    assert plant_agg.total_value == Decimal("40")
    assert plant_agg.contributing_meter_ids == ["MTR-SYN-INC"]
    assert {e.meter_id for e in plant_agg.excluded_meters} == {"MTR-SYN-SUB1", "MTR-SYN-SUB2"}

    # Step 6B: Direct-children subtree aggregation for [10:00, 10:15) excludes incomer and
    # produces a PARTIAL aggregate (completeness_ratio=0.5) because MTR-SYN-SUB2 is missing.
    plant_meters = load_plant_meters_for_aggregation(db, plant_id="PLT-SYN-E2E")
    subtree_agg = aggregate_cumulative_intervals(
        meters=plant_meters,
        intervals=all_intervals,
        scope="subtree",
        plant_id="PLT-SYN-E2E",
        root_meter_id="MTR-SYN-INC",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
        parameter_quantity_type="energy",
        policy=AggregationPolicy(subtree_mode="direct_children"),
    )
    assert subtree_agg.quality_state == "partial"
    assert subtree_agg.total_value == Decimal("18")
    assert subtree_agg.missing_meter_ids == ["MTR-SYN-SUB2"]
    assert subtree_agg.completeness_ratio == Decimal("0.5")

    # Step 6C: Window [10:15, 10:20) contains only MTR-SYN-INC's invalid reading ->
    # aggregate MUST be invalid with total_value=None (invalid data never becomes KPI output).
    invalid_agg = aggregate_plant_cumulative_intervals(
        db,
        plant_id="PLT-SYN-E2E",
        parameter_code="active_energy",
        intervals=all_intervals,
        interval_start_utc=t1,
        interval_end_utc=t_bad,
    )
    assert invalid_agg.quality_state == "invalid"
    assert invalid_agg.total_value is None
    assert invalid_agg.invalid_meter_ids == ["MTR-SYN-INC"]
