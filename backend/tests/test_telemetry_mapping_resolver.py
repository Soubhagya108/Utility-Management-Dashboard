from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database.base import Base
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter
from app.models.meter import Meter, MeterParameter, MeterParameterMapping
from app.models.plant import Plant
from app.models.telemetry_source import TelemetrySource
from app.services.master_data_common import MasterDataValidationError
from app.services.telemetry_mapping_resolver import (
    MappingConfigurationError,
    MappingConflictError,
    MappingDraftError,
    MappingInactiveError,
    MappingMeterInactiveError,
    MappingMeterParameterNotFoundError,
    MappingNotFoundError,
    MappingOutsideEffectivePeriodError,
    MappingParameterInactiveError,
    MappingSourceInactiveError,
    MappingSourceNotFoundError,
    ResolvedMappingInfo,
    resolve_mapping_for_timestamp,
    resolve_mappings_for_time_range,
    try_resolve_mapping_for_timestamp,
)
from app.services.telemetry_normalization import (
    RawTelemetryReading,
    normalize_telemetry_reading,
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


@pytest.fixture()
def resolver_db() -> Iterator[tuple[Session, Engine, dict[str, object]]]:
    engine = create_engine("sqlite:///:memory:", future=True)
    _enable_sqlite_fks(engine)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        unit_kwh = EngineeringUnit(
            unit_code="kWh",
            display_symbol="kWh",
            quantity_type="energy",
        )
        unit_wh = EngineeringUnit(
            unit_code="Wh",
            display_symbol="Wh",
            quantity_type="energy",
        )
        unit_bar = EngineeringUnit(
            unit_code="bar",
            display_symbol="bar",
            quantity_type="pressure",
        )
        unit_inactive = EngineeringUnit(
            unit_code="MWh_OLD",
            display_symbol="MWh",
            quantity_type="energy",
            is_active=False,
        )
        param_energy = MeasurementParameter(
            parameter_code="active_energy",
            display_name="Active Energy",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="cumulative_register",
            min_valid_value=Decimal("0"),
        )
        param_status = MeasurementParameter(
            parameter_code="breaker_status",
            display_name="Breaker Status",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="state_flag",
        )
        plant = Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant")
        src_primary = TelemetrySource(
            source_id="SRC-A",
            source_name="Synthetic Source A",
            source_type="influxdb_v2",
            influx_org="syn-org",
            influx_bucket="syn-bucket-a",
            default_timezone="Asia/Kolkata",
        )
        src_backup = TelemetrySource(
            source_id="SRC-B",
            source_name="Synthetic Source B",
            source_type="influxdb_v3",
            influx_bucket="syn-bucket-b",
            default_timezone="UTC",
        )
        src_inactive = TelemetrySource(
            source_id="SRC-OFF",
            source_name="Inactive Source",
            source_type="manual",
            is_active=False,
        )
        meter = Meter(
            meter_id="MTR-SYN-1",
            meter_name="Synthetic Meter 1",
            utility_type="electricity",
            scope_type="plant",
            plant_id="PLT-SYN-1",
        )
        db.add_all(
            [
                unit_kwh,
                unit_wh,
                unit_bar,
                unit_inactive,
                param_energy,
                param_status,
                plant,
                src_primary,
                src_backup,
                src_inactive,
                meter,
            ]
        )
        db.flush()

        mp = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
        )
        db.add(mp)
        db.commit()
        db.refresh(mp)

        yield db, engine, {
            "meter": meter,
            "meter_parameter": mp,
            "measurement_parameter": param_energy,
            "src_primary": src_primary,
            "src_backup": src_backup,
            "src_inactive": src_inactive,
        }


def _add_mapping(
    db: Session,
    *,
    meter_parameter_id: int,
    source_id: str = "SRC-A",
    priority: int = 1,
    effective_from: datetime | None = None,
    effective_to: datetime | None = None,
    source_measurement: str | None = "utility_telemetry",
    source_field: str | None = "energy_kwh",
    source_tag_filters: dict[str, str] | None = None,
    source_data_type: str = "float",
    source_unit_code: str | None = "kWh",
    conversion_factor: Decimal = Decimal("1"),
    conversion_offset: Decimal = Decimal("0"),
    timestamp_convention: str = "point_in_time",
    source_timestamp_tz: str = "UTC",
    source_value_mapping: dict[str, object] | None = None,
    sentinel_error_values: list[object] | None = None,
    mapping_status: str = "verified",
    is_active: bool = True,
) -> MeterParameterMapping:
    mapping = MeterParameterMapping(
        meter_parameter_id=meter_parameter_id,
        source_id=source_id,
        priority=priority,
        effective_from=effective_from,
        effective_to=effective_to,
        source_measurement=source_measurement,
        source_field=source_field,
        source_tag_filters=source_tag_filters,
        source_data_type=source_data_type,
        source_unit_code=source_unit_code,
        conversion_factor=conversion_factor,
        conversion_offset=conversion_offset,
        timestamp_convention=timestamp_convention,
        source_timestamp_tz=source_timestamp_tz,
        source_value_mapping=source_value_mapping,
        sentinel_error_values=sentinel_error_values,
        mapping_status=mapping_status,
        is_active=is_active,
    )
    db.add(mapping)
    db.commit()
    db.refresh(mapping)
    return mapping


def test_single_applicable_and_open_ended_mapping(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)
    param_def = ctx["measurement_parameter"]
    assert isinstance(param_def, MeasurementParameter)

    mapping = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        effective_from=_utc(2026, 1, 1),
        effective_to=None,
        source_measurement="meas_a",
        source_field="wh_total",
        source_tag_filters={"channel": "1"},
        source_unit_code="Wh",
        conversion_factor=Decimal("0.001"),
        source_timestamp_tz="Asia/Kolkata",
        mapping_status="verified",
    )

    resolved = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=datetime(2026, 5, 1, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))),
    )
    assert isinstance(resolved, ResolvedMappingInfo)
    assert resolved.mapping_id == mapping.id
    assert resolved.id == mapping.id
    assert resolved.source_id == "SRC-A"
    assert resolved.source_type == "influxdb_v2"
    assert resolved.source_measurement == "meas_a"
    assert resolved.source_field == "wh_total"
    assert resolved.source_tag_filters == {"channel": "1"}
    assert resolved.source_unit_code == "Wh"
    assert resolved.conversion_factor == Decimal("0.001")
    assert resolved.conversion_offset == Decimal("0")
    assert resolved.priority == 1
    assert resolved.effective_from == _utc(2026, 1, 1)
    assert resolved.effective_to is None
    assert resolved.mapping_status == "verified"

    # Confirm direct interoperability with Step 4A normalization without modifying Step 4A.
    sample = normalize_telemetry_reading(
        RawTelemetryReading(timestamp="2026-05-01T00:00:00Z", value=2500),
        meter_parameter=mp,
        mapping=resolved,
        measurement_parameter=param_def,
    )
    assert sample.normalized_value == Decimal("2.5")
    assert sample.quality_status == "valid"


def test_exact_half_open_boundaries_and_sequential_mappings(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    m1 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        effective_from=_utc(2026, 1, 1),
        effective_to=_utc(2026, 2, 1),
        source_field="reg_v1",
        mapping_status="mapped",
    )
    m2 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        effective_from=_utc(2026, 2, 1),
        effective_to=_utc(2026, 3, 1),
        source_field="reg_v2",
        mapping_status="verified",
    )

    # Exact effective_from of m1 is inclusive -> resolves m1.
    at_m1_start = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 1),
    )
    assert at_m1_start.mapping_id == m1.id

    # Exact effective_to of m1 equals effective_from of m2 -> half-open [from, to) switches to m2.
    at_boundary = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 2, 1),
    )
    assert at_boundary.mapping_id == m2.id
    assert at_boundary.source_field == "reg_v2"

    # Exact effective_to of m2 is exclusive -> outside effective period.
    with pytest.raises(MappingOutsideEffectivePeriodError) as exc_info:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 3, 1),
        )
    assert exc_info.value.outcome == "outside_effective_period"


def test_mapping_gap_before_between_and_after_windows(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    _add_mapping(
        db,
        meter_parameter_id=mp.id,
        effective_from=_utc(2026, 1, 5),
        effective_to=_utc(2026, 1, 10),
        source_field="win1",
    )
    _add_mapping(
        db,
        meter_parameter_id=mp.id,
        effective_from=_utc(2026, 1, 15),
        effective_to=_utc(2026, 1, 20),
        source_field="win2",
    )

    before = try_resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 4),
    )
    assert before.outcome == "outside_effective_period"
    assert before.selected_mapping is None

    in_gap = try_resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 12),
    )
    assert in_gap.outcome == "outside_effective_period"
    assert in_gap.selected_mapping is None


def test_priority_selection_and_multiple_sources(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    m_primary = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        effective_from=_utc(2026, 1, 1),
        effective_to=_utc(2026, 1, 15),
        source_field="primary_field",
    )
    m_fallback = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-B",
        priority=2,
        effective_from=_utc(2026, 1, 1),
        effective_to=None,
        source_field="backup_field",
    )

    # Without source filter on Jan 10: priority 1 wins, priority 2 returned as fallback.
    res = try_resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 10),
    )
    assert res.outcome == "resolved"
    assert res.selected_mapping is not None
    assert res.selected_mapping.mapping_id == m_primary.id
    assert [f.mapping_id for f in res.fallback_mappings] == [m_fallback.id]

    # Filtering explicitly to SRC-B resolves backup_field even while SRC-A covers Jan 10.
    filtered = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 10),
        source_id="SRC-B",
    )
    assert filtered.mapping_id == m_fallback.id
    assert filtered.source_id == "SRC-B"

    # After m_primary expires on Jan 15, m_fallback becomes selected without source filter.
    after_expiry = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 16),
    )
    assert after_expiry.mapping_id == m_fallback.id


def test_equal_priority_conflict_is_never_silently_resolved(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    # Bypass API overlap guard directly in DB (bounded intervals can overlap without triggering uq_mpm_active_open_end).
    m1 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        effective_from=_utc(2026, 1, 1),
        effective_to=_utc(2026, 1, 10),
        source_field="f1",
    )
    m2 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-B",
        priority=1,
        effective_from=_utc(2026, 1, 5),
        effective_to=_utc(2026, 1, 15),
        source_field="f2",
    )

    with pytest.raises(MappingConflictError) as exc_info:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 7),
        )
    assert exc_info.value.outcome == "conflicting_mappings"
    assert exc_info.value.priority == 1
    assert exc_info.value.conflicting_mapping_ids == (m1.id, m2.id)

    # Scoping to a specific source disambiguates cleanly when needed.
    scoped = resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 7),
        source_id="SRC-B",
    )
    assert scoped.mapping_id == m2.id


def test_draft_inactive_and_missing_mapping_and_source_outcomes(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    meter = ctx["meter"]
    assert isinstance(mp, MeterParameter)
    assert isinstance(meter, Meter)

    # 1. Missing meter parameter
    with pytest.raises(MappingMeterParameterNotFoundError):
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=999999,
            timestamp=_utc(2026, 1, 1),
        )

    # 2. Nonexistent source_id
    with pytest.raises(MappingSourceNotFoundError) as src_err:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
            source_id="SRC-UNKNOWN",
        )
    assert src_err.value.outcome == "missing_telemetry_source"

    # 3. Inactive source_id requested explicitly
    with pytest.raises(MappingSourceInactiveError) as src_inactive_err:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
            source_id="SRC-OFF",
        )
    assert src_inactive_err.value.outcome == "inactive_telemetry_source"

    # 4. No mapping configured on parameter
    with pytest.raises(MappingNotFoundError) as not_found_err:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
        )
    assert not_found_err.value.outcome == "no_mapping_found"

    # 5. Inactive mapping only
    m_inactive = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        is_active=False,
    )
    with pytest.raises(MappingInactiveError) as inactive_err:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
        )
    assert inactive_err.value.outcome == "inactive_mapping"
    assert inactive_err.value.inactive_mapping_ids == (m_inactive.id,)

    # 6. Draft mapping only -> rejected as draft
    m_draft = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        source_measurement=None,
        source_field=None,
        source_unit_code=None,
        mapping_status="draft",
        is_active=True,
    )
    with pytest.raises(MappingDraftError) as draft_err:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
        )
    assert draft_err.value.outcome == "draft_mapping"
    assert draft_err.value.draft_mapping_ids == (m_draft.id,)

    # 7. Adding a verified priority-2 mapping succeeds while recording draft skipped diagnostic
    m_verified = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-B",
        priority=2,
        source_field="energy_kwh",
        mapping_status="verified",
        is_active=True,
    )
    structured = try_resolve_mapping_for_timestamp(
        db,
        meter_parameter_id=mp.id,
        timestamp=_utc(2026, 1, 1),
    )
    assert structured.outcome == "resolved"
    assert structured.selected_mapping is not None
    assert structured.selected_mapping.mapping_id == m_verified.id
    assert structured.diagnostic_reasons == ["draft_mapping"]

    # 8. Inactive MeterParameter and inactive Meter guards
    mp.is_active = False
    db.commit()
    with pytest.raises(MappingParameterInactiveError):
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
        )

    mp.is_active = True
    meter.is_active = False
    db.commit()
    with pytest.raises(MappingMeterInactiveError):
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 1),
        )


def test_time_range_partitioning_sequential_gap_open_end_and_conflict(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    # Window 1: [Jan 1, Jan 10)
    m1 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        effective_from=_utc(2026, 1, 1),
        effective_to=_utc(2026, 1, 10),
        source_field="w1",
    )
    # Gap: [Jan 10, Jan 15)
    # Window 2 (open-ended): [Jan 15, +inf) with fallback on [Jan 20, Jan 25)
    m2 = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-A",
        priority=1,
        effective_from=_utc(2026, 1, 15),
        effective_to=None,
        source_field="w2",
    )
    m2_fb = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-B",
        priority=2,
        effective_from=_utc(2026, 1, 20),
        effective_to=_utc(2026, 1, 25),
        source_field="w2_backup",
    )

    plan = resolve_mappings_for_time_range(
        db,
        meter_parameter_id=mp.id,
        start_time=_utc(2026, 1, 1),
        end_time=_utc(2026, 2, 1),
    )
    assert plan.has_gaps is True
    assert plan.has_conflicts is False
    assert plan.is_fully_covered is False
    assert len(plan.slices) == 5

    assert (plan.slices[0].window_start_utc, plan.slices[0].window_end_utc) == (
        _utc(2026, 1, 1),
        _utc(2026, 1, 10),
    )
    assert plan.slices[0].outcome == "resolved"
    assert plan.slices[0].selected_mapping is not None
    assert plan.slices[0].selected_mapping.mapping_id == m1.id

    assert (plan.slices[1].window_start_utc, plan.slices[1].window_end_utc) == (
        _utc(2026, 1, 10),
        _utc(2026, 1, 15),
    )
    assert plan.slices[1].outcome == "outside_effective_period"
    assert plan.slices[1].selected_mapping is None

    assert (plan.slices[2].window_start_utc, plan.slices[2].window_end_utc) == (
        _utc(2026, 1, 15),
        _utc(2026, 1, 20),
    )
    assert plan.slices[2].selected_mapping is not None
    assert plan.slices[2].selected_mapping.mapping_id == m2.id
    assert plan.slices[2].fallback_mappings == []

    assert (plan.slices[3].window_start_utc, plan.slices[3].window_end_utc) == (
        _utc(2026, 1, 20),
        _utc(2026, 1, 25),
    )
    assert [f.mapping_id for f in plan.slices[3].fallback_mappings] == [m2_fb.id]

    assert (plan.slices[4].window_start_utc, plan.slices[4].window_end_utc) == (
        _utc(2026, 1, 25),
        _utc(2026, 2, 1),
    )
    assert plan.slices[4].selected_mapping is not None
    assert plan.slices[4].selected_mapping.mapping_id == m2.id
    assert plan.slices[4].fallback_mappings == []

    with pytest.raises(MappingOutsideEffectivePeriodError):
        resolve_mappings_for_time_range(
            db,
            meter_parameter_id=mp.id,
            start_time=_utc(2026, 1, 1),
            end_time=_utc(2026, 2, 1),
            raise_on_gap=True,
        )

    # Inject a priority-1 conflict overlapping [Jan 18, Jan 22)
    m_conflict = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_id="SRC-B",
        priority=1,
        effective_from=_utc(2026, 1, 18),
        effective_to=_utc(2026, 1, 22),
        source_field="conflict_field",
    )
    with pytest.raises(MappingConflictError) as conflict_err:
        resolve_mappings_for_time_range(
            db,
            meter_parameter_id=mp.id,
            start_time=_utc(2026, 1, 15),
            end_time=_utc(2026, 1, 25),
        )
    assert conflict_err.value.conflicting_mapping_ids == (m2.id, m_conflict.id)

    non_raising = resolve_mappings_for_time_range(
        db,
        meter_parameter_id=mp.id,
        start_time=_utc(2026, 1, 15),
        end_time=_utc(2026, 1, 25),
        raise_on_conflict=False,
    )
    assert non_raising.has_conflicts is True
    assert non_raising.slices[1].outcome == "conflicting_mappings"
    assert [c.mapping_id for c in non_raising.slices[1].conflicting_mappings] == [
        m2.id,
        m_conflict.id,
    ]


def test_invalid_mapping_configuration_and_input_validation(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    # Naive timestamp and invalid time ranges are rejected cleanly
    with pytest.raises(MasterDataValidationError):
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=datetime(2026, 1, 1, 0, 0),
        )
    with pytest.raises(MasterDataValidationError):
        resolve_mappings_for_time_range(
            db,
            meter_parameter_id=mp.id,
            start_time=_utc(2026, 1, 5),
            end_time=_utc(2026, 1, 5),
        )

    # Promoted mapping missing required source_measurement
    m_missing_field = _add_mapping(
        db,
        meter_parameter_id=mp.id,
        source_field=None,
        mapping_status="mapped",
    )
    with pytest.raises(MappingConfigurationError) as err1:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 5),
        )
    assert err1.value.mapping_id == m_missing_field.id

    # Fix source_field, break incompatible unit (bar pressure -> kWh energy)
    m_missing_field.source_field = "kw_total"
    m_missing_field.source_unit_code = "bar"
    db.commit()
    with pytest.raises(MappingConfigurationError) as err2:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 5),
        )
    assert "incompatible unit conversion" in str(err2.value)

    # Inactive source unit
    m_missing_field.source_unit_code = "MWh_OLD"
    db.commit()
    with pytest.raises(MappingConfigurationError) as err3:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 5),
        )
    assert "inactive source_unit_code" in str(err3.value)

    # Invalid timezone string
    m_missing_field.source_unit_code = "kWh"
    m_missing_field.source_timestamp_tz = "Invalid/Timezone_Name"
    db.commit()
    with pytest.raises(MappingConfigurationError) as err4:
        resolve_mapping_for_timestamp(
            db,
            meter_parameter_id=mp.id,
            timestamp=_utc(2026, 1, 5),
        )
    assert "source_timestamp_tz" in str(err4.value)


def test_resolver_avoids_n_plus_1_queries(
    resolver_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, engine, ctx = resolver_db
    mp = ctx["meter_parameter"]
    assert isinstance(mp, MeterParameter)

    # Create 15 sequential mappings across 15 days
    base_day = _utc(2026, 1, 1)
    for idx in range(15):
        _add_mapping(
            db,
            meter_parameter_id=mp.id,
            source_id="SRC-A" if idx % 2 == 0 else "SRC-B",
            priority=1,
            effective_from=base_day + timedelta(days=idx),
            effective_to=base_day + timedelta(days=idx + 1),
            source_field=f"field_{idx}",
            mapping_status="verified",
        )

    mp_id = mp.id
    db.expire_all()
    executed_queries: list[str] = []

    def _capture_sql(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        executed_queries.append(statement)

    event.listen(engine, "before_cursor_execute", _capture_sql)
    try:
        plan = resolve_mappings_for_time_range(
            db,
            meter_parameter_id=mp_id,
            start_time=base_day,
            end_time=base_day + timedelta(days=15),
        )
    finally:
        event.remove(engine, "before_cursor_execute", _capture_sql)

    assert len(plan.slices) == 15
    assert plan.is_fully_covered is True
    # Eager load runs at most 2 SQL statements regardless of mapping count (no N+1).
    assert len(executed_queries) <= 2
