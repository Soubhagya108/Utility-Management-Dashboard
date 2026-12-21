from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter
from app.models.plant import Plant
from app.schemas.cumulative_consumption import CumulativeIntervalConsumption
from app.schemas.hierarchy_aggregation import (
    AggregationPolicy,
    MeterIntervalContribution,
)
from app.schemas.telemetry_sample import NormalizedTelemetrySample
from app.services.master_data_common import MasterDataDatabaseError
from app.services.meter_hierarchy_aggregation import (
    aggregate_cumulative_intervals,
    aggregate_meter_contributions,
    aggregate_normalized_samples_at_instant,
    aggregate_plant_cumulative_intervals,
    validate_meter_hierarchy,
)


def _utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _meter(
    meter_id: str,
    *,
    plant_id: str = "PLT-SYN-1",
    area_id: str | None = None,
    utility_type: str = "electricity",
    scope_type: str = "plant",
    meter_role: str | None = None,
    parent_meter_id: str | None = None,
    include_in_plant_total: bool = False,
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        meter_id=meter_id,
        plant_id=plant_id,
        area_id=area_id,
        utility_type=utility_type,
        scope_type=scope_type,
        meter_role=meter_role,
        parent_meter_id=parent_meter_id,
        include_in_plant_total=include_in_plant_total,
        is_active=is_active,
    )


def _contrib(
    meter_id: str,
    value: Decimal | None,
    *,
    parameter_code: str = "active_energy",
    unit_code: str = "kWh",
    start_utc: datetime = _utc(2026, 9, 1, 10, 0),
    end_utc: datetime = _utc(2026, 9, 1, 10, 15),
    is_valid: bool = True,
) -> MeterIntervalContribution:
    return MeterIntervalContribution(
        meter_id=meter_id,
        parameter_code=parameter_code,
        unit_code=unit_code,
        interval_start_utc=start_utc,
        interval_end_utc=end_utc,
        value=value,
        is_valid=is_valid,
    )


def test_simple_parent_child_branches_and_double_count_prevention() -> None:
    t0 = _utc(2026, 9, 1, 10, 0)
    t1 = _utc(2026, 9, 1, 10, 15)

    # Plant 1 has MAIN (included) with SUB_A, SUB_B (not included) -> only MAIN sums (100, not 195).
    meters_root_included = [
        _meter("M-MAIN", scope_type="plant", include_in_plant_total=True),
        _meter("M-SUB-A", scope_type="area", area_id="A1", parent_meter_id="M-MAIN", include_in_plant_total=False),
        _meter("M-SUB-B", scope_type="area", area_id="A2", parent_meter_id="M-MAIN", include_in_plant_total=False),
        _meter("M-VIRT", scope_type="virtual", include_in_plant_total=False),
    ]
    contribs = [
        _contrib("M-SUB-B", Decimal("45")),
        _contrib("M-MAIN", Decimal("100")),
        _contrib("M-SUB-A", Decimal("50")),
        _contrib("M-VIRT", Decimal("100")),
    ]

    plant_res = aggregate_meter_contributions(
        meters=meters_root_included,
        contributions=contribs,
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert plant_res.quality_state == "complete"
    assert plant_res.total_value == Decimal("100")
    assert plant_res.contributing_meter_ids == ["M-MAIN"]
    assert {e.meter_id for e in plant_res.excluded_meters} == {"M-SUB-A", "M-SUB-B", "M-VIRT"}

    # Subtree aggregation on direct children of M-MAIN sums 50 + 45 = 95, excluding M-MAIN itself.
    subtree_res = aggregate_meter_contributions(
        meters=meters_root_included,
        contributions=contribs,
        scope="subtree",
        plant_id="PLT-SYN-1",
        root_meter_id="M-MAIN",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
        policy=AggregationPolicy(subtree_mode="direct_children"),
    )
    assert subtree_res.quality_state == "complete"
    assert subtree_res.contributing_meter_ids == ["M-SUB-A", "M-SUB-B"]
    assert subtree_res.total_value == Decimal("95")

    # Multiple independent branches with include_in_plant_total=True while parent=False
    meters_branches = [
        _meter("M-HEADER", scope_type="plant", include_in_plant_total=False),
        _meter("M-BR-2", scope_type="area", area_id="A2", parent_meter_id="M-HEADER", include_in_plant_total=True),
        _meter("M-BR-1", scope_type="area", area_id="A1", parent_meter_id="M-HEADER", include_in_plant_total=True),
    ]
    branch_res = aggregate_meter_contributions(
        meters=meters_branches,
        contributions=[
            _contrib("M-BR-2", Decimal("60.5")),
            _contrib("M-HEADER", Decimal("150")),
            _contrib("M-BR-1", Decimal("89.5")),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert branch_res.quality_state == "complete"
    # Deterministic sorted order of contributing_meter_ids & contributions
    assert branch_res.contributing_meter_ids == ["M-BR-1", "M-BR-2"]
    assert [c.meter_id for c in branch_res.contributions] == ["M-BR-1", "M-BR-2"]
    assert branch_res.total_value == Decimal("150.0")


def test_ancestor_descendant_include_conflict_is_rejected_without_guessing() -> None:
    t0 = _utc(2026, 9, 2, 10, 0)
    t1 = _utc(2026, 9, 2, 10, 15)

    # Both parent and child assert include_in_plant_total=True -> invalid conflict!
    meters = [
        _meter("M-TOP", scope_type="plant", include_in_plant_total=True),
        _meter("M-CHILD", scope_type="area", area_id="A1", parent_meter_id="M-TOP", include_in_plant_total=True),
    ]
    res = aggregate_meter_contributions(
        meters=meters,
        contributions=[_contrib("M-TOP", Decimal("100"), start_utc=t0, end_utc=t1), _contrib("M-CHILD", Decimal("40"), start_utc=t0, end_utc=t1)],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert res.validation_report.is_valid is False
    assert res.quality_state == "invalid"
    assert res.total_value is None
    assert "CONFLICTING_PLANT_TOTAL_HIERARCHY" in res.diagnostic_codes


def test_inactive_missing_invalid_partial_and_negative_quality_states() -> None:
    t0 = _utc(2026, 9, 3, 10, 0)
    t1 = _utc(2026, 9, 3, 10, 15)

    meters = [
        _meter("M-1", scope_type="plant", include_in_plant_total=True),
        _meter("M-2", scope_type="plant", include_in_plant_total=True),
        _meter("M-OFF", scope_type="plant", include_in_plant_total=True, is_active=False),
    ]

    # 1. Inactive meter excluded; 1 of 2 active missing -> partial (not converted to 0)
    partial = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("75"), start_utc=t0, end_utc=t1),
            _contrib("M-OFF", Decimal("999"), start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert partial.quality_state == "partial"
    assert partial.total_value == Decimal("75")
    assert partial.missing_meter_ids == ["M-2"]
    assert partial.expected_meter_count == 2
    assert partial.valid_meter_count == 1
    assert partial.completeness_ratio == Decimal("0.5")
    assert any(e.meter_id == "M-OFF" and e.reason_code == "INACTIVE_METER" for e in partial.excluded_meters)

    # Strict mode withholds total on partial
    partial_strict = aggregate_meter_contributions(
        meters=meters,
        contributions=[_contrib("M-1", Decimal("75"), start_utc=t0, end_utc=t1)],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
        policy=AggregationPolicy(require_complete_for_total=True),
    )
    assert partial_strict.quality_state == "partial"
    assert partial_strict.total_value is None

    # 2. All active meters missing -> unavailable (never 0)
    unavailable = aggregate_meter_contributions(
        meters=meters,
        contributions=[],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert unavailable.quality_state == "unavailable"
    assert unavailable.total_value is None
    assert unavailable.missing_meter_ids == ["M-1", "M-2"]

    # 3. Invalid contribution -> entire aggregate invalid with None total
    invalid = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("75"), start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("-10"), start_utc=t0, end_utc=t1, is_valid=False),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert invalid.quality_state == "invalid"
    assert invalid.total_value is None
    assert invalid.invalid_meter_ids == ["M-2"]

    # 4. Valid signed negative value (e.g. valid net power reading) preserved accurately
    t_pt = _utc(2026, 9, 3, 10, 0)
    signed_res = aggregate_normalized_samples_at_instant(
        meters=meters[:2],
        samples=[
            NormalizedTelemetrySample(
                meter_id="M-1",
                parameter_code="net_power",
                raw_value=Decimal("100"),
                raw_unit_code="kW",
                normalized_value=Decimal("100"),
                target_unit_code="kW",
                timestamp_utc=t_pt,
                quality_status="valid",
            ),
            NormalizedTelemetrySample(
                meter_id="M-2",
                parameter_code="net_power",
                raw_value=Decimal("-25"),
                raw_unit_code="kW",
                normalized_value=Decimal("-25"),
                target_unit_code="kW",
                timestamp_utc=t_pt,
                quality_status="valid",
            ),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="net_power",
        timestamp_utc=t_pt,
        expected_unit_code="kW",
        parameter_quantity_type="power",
    )
    assert signed_res.quality_state == "complete"
    assert signed_res.total_value == Decimal("75")
    assert "NEGATIVE_CONTRIBUTION_PRESERVED" in signed_res.diagnostic_flags


def test_incompatible_units_intervals_non_additive_and_duplicate_contributions() -> None:
    t0 = _utc(2026, 9, 4, 10, 0)
    t1 = _utc(2026, 9, 4, 10, 15)
    t2 = _utc(2026, 9, 4, 10, 30)
    t_prev = _utc(2026, 9, 4, 9, 45)

    meters = [
        _meter("M-1", scope_type="plant", include_in_plant_total=True),
        _meter("M-2", scope_type="plant", include_in_plant_total=True),
    ]

    # 1. Different engineering units -> rejected as invalid
    unit_mismatch = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("10"), unit_code="kWh", start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("500"), unit_code="Wh", start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
    )
    assert unit_mismatch.quality_state == "invalid"
    assert unit_mismatch.total_value is None
    assert "INCOMPATIBLE_ENGINEERING_UNITS" in unit_mismatch.diagnostic_codes

    # 2. Overlapping mismatched interval ([10:00, 10:30) inside [10:00, 10:15) sum) -> invalid,
    #    whereas non-overlapping [09:45, 10:00) is ignored cleanly.
    interval_mismatch = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("10"), start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("40"), start_utc=t0, end_utc=t2),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert interval_mismatch.quality_state == "invalid"
    assert "INCOMPATIBLE_TIME_INTERVAL" in interval_mismatch.diagnostic_codes

    non_overlapping_ignored = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("10"), start_utc=t0, end_utc=t1),
            _contrib("M-1", Decimal("8"), start_utc=t_prev, end_utc=t0),
            _contrib("M-2", Decimal("20"), start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert non_overlapping_ignored.quality_state == "complete"
    assert non_overlapping_ignored.total_value == Decimal("30")

    # 3. Duplicate identical contributions are deduplicated (not 10 + 10 = 20)
    dup_identical = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("10"), start_utc=t0, end_utc=t1),
            _contrib("M-1", Decimal("10"), start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("20"), start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert dup_identical.quality_state == "complete"
    assert dup_identical.total_value == Decimal("30")
    assert "DUPLICATE_CONTRIBUTION_DEDUPLICATED" in dup_identical.diagnostic_flags

    # Conflicting duplicate contributions -> invalid
    dup_conflict = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("10"), start_utc=t0, end_utc=t1),
            _contrib("M-1", Decimal("15"), start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("20"), start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="kWh",
    )
    assert dup_conflict.quality_state == "invalid"
    assert dup_conflict.total_value is None
    assert "CONFLICTING_DUPLICATE_CONTRIBUTION" in dup_conflict.diagnostic_codes

    # 4. Non-additive quantity type (voltage) rejected cleanly
    non_additive = aggregate_meter_contributions(
        meters=meters,
        contributions=[
            _contrib("M-1", Decimal("415"), parameter_code="voltage_ll", unit_code="V", start_utc=t0, end_utc=t1),
            _contrib("M-2", Decimal("412"), parameter_code="voltage_ll", unit_code="V", start_utc=t0, end_utc=t1),
        ],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="voltage_ll",
        interval_start_utc=t0,
        interval_end_utc=t1,
        expected_unit_code="V",
        parameter_quantity_type="voltage",
    )
    assert non_additive.quality_state == "invalid"
    assert "NON_ADDITIVE_PARAMETER" in non_additive.diagnostic_codes


def test_hierarchy_validation_circular_cross_plant_missing_and_empty() -> None:
    # 1. Empty hierarchy -> unavailable (never 0)
    empty_res = aggregate_meter_contributions(
        meters=[],
        contributions=[],
        scope="plant",
        plant_id="PLT-SYN-1",
        parameter_code="active_energy",
        interval_start_utc=_utc(2026, 9, 5, 10, 0),
        interval_end_utc=_utc(2026, 9, 5, 10, 15),
        expected_unit_code="kWh",
    )
    assert empty_res.quality_state == "unavailable"
    assert empty_res.total_value is None
    assert "EMPTY_AGGREGATION_SCOPE" in empty_res.diagnostic_codes

    # 2. Circular relationship
    circ = validate_meter_hierarchy(
        [
            _meter("M-A", parent_meter_id="M-B"),
            _meter("M-B", parent_meter_id="M-A"),
        ]
    )
    assert circ.is_valid is False
    assert any(i.issue_code == "CIRCULAR_HIERARCHY" for i in circ.issues)

    # 3. Cross-plant parent-child + missing parent + self-reference + inactive parent
    mixed = validate_meter_hierarchy(
        [
            _meter("M-CROSS-P", plant_id="PLT-OTHER"),
            _meter("M-CROSS-C", plant_id="PLT-SYN-1", parent_meter_id="M-CROSS-P"),
            _meter("M-SELF", parent_meter_id="M-SELF"),
            _meter("M-ORPHAN", parent_meter_id="M-NONE"),
            _meter("M-INACT-P", is_active=False),
            _meter("M-ACT-C", parent_meter_id="M-INACT-P", is_active=True),
        ],
        expected_plant_id="PLT-SYN-1",
    )
    codes = {i.issue_code for i in mixed.issues}
    assert "CROSS_PLANT_RELATIONSHIP" in codes
    assert "SELF_REFERENCING_METER" in codes
    assert "MISSING_PARENT_METER" in codes
    assert "INACTIVE_PARENT_FOR_ACTIVE_CHILD" in codes


def test_db_backed_plant_aggregation_with_cumulative_intervals() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _set_fk_pragma(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        db.add(EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy"))
        db.add(
            MeasurementParameter(
                parameter_code="active_energy",
                display_name="Active Energy",
                utility_type="electricity",
                default_unit_code="kWh",
                value_semantics="cumulative_register",
            )
        )
        db.add(Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant"))
        db.flush()

        m_incomer = Meter(
            meter_id="MTR-INC",
            meter_name="Main Incomer",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-1",
            include_in_plant_total=True,
        )
        m_sub = Meter(
            meter_id="MTR-SUB",
            meter_name="Sub Feeder",
            utility_type="electricity",
            scope_type="area",
            plant_id="PLT-SYN-1",
            parent_meter_id="MTR-INC",
            include_in_plant_total=False,
        )
        db.add_all([m_incomer, m_sub])
        db.commit()

        t0 = _utc(2026, 9, 6, 10, 0)
        t1 = _utc(2026, 9, 6, 10, 15)
        intervals = [
            CumulativeIntervalConsumption(
                meter_id="MTR-INC",
                meter_parameter_id=1,
                parameter_code="active_energy",
                unit_code="kWh",
                previous_timestamp_utc=t0,
                previous_value=Decimal("1000"),
                current_timestamp_utc=t1,
                current_value=Decimal("1120"),
                interval_start_utc=t0,
                interval_end_utc=t1,
                consumption_delta=Decimal("120"),
                calculation_status="computed",
                diagnostic_code="NORMAL_INCREMENT",
                reason="Increment computed",
            ),
            CumulativeIntervalConsumption(
                meter_id="MTR-SUB",
                meter_parameter_id=2,
                parameter_code="active_energy",
                unit_code="kWh",
                previous_timestamp_utc=t0,
                previous_value=Decimal("200"),
                current_timestamp_utc=t1,
                current_value=Decimal("250"),
                interval_start_utc=t0,
                interval_end_utc=t1,
                consumption_delta=Decimal("50"),
                calculation_status="computed",
                diagnostic_code="NORMAL_INCREMENT",
                reason="Increment computed",
            ),
        ]

        res = aggregate_plant_cumulative_intervals(
            db,
            plant_id="PLT-SYN-1",
            parameter_code="active_energy",
            intervals=intervals,
            interval_start_utc=t0,
            interval_end_utc=t1,
        )
        assert res.quality_state == "complete"
        assert res.total_value == Decimal("120")
        assert res.contributing_meter_ids == ["MTR-INC"]
        assert [e.meter_id for e in res.excluded_meters] == ["MTR-SUB"]

        # Verify direct cumulative adapter keeps area aggregation clean too
        area_res = aggregate_cumulative_intervals(
            meters=[m_incomer, m_sub],
            intervals=intervals,
            scope="meter_set",
            meter_ids=["MTR-SUB"],
            plant_id="PLT-SYN-1",
            parameter_code="active_energy",
            interval_start_utc=t0,
            interval_end_utc=t1,
            expected_unit_code="kWh",
        )
        assert area_res.quality_state == "complete"
        assert area_res.total_value == Decimal("50")


def test_db_backed_plant_aggregation_wraps_metadata_db_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        def _raise_on_get(*_args: object, **_kwargs: object) -> object:
            raise SQLAlchemyError("simulated metadata read failure")

        monkeypatch.setattr(db, "get", _raise_on_get)
        with pytest.raises(MasterDataDatabaseError):
            aggregate_plant_cumulative_intervals(
                db,
                plant_id="PLT-SYN-1",
                parameter_code="active_energy",
                intervals=[],
                interval_start_utc=_utc(2026, 9, 6, 10, 0),
                interval_end_utc=_utc(2026, 9, 6, 10, 15),
            )
