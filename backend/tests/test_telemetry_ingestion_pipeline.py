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
from app.schemas.telemetry_ingestion import (
    ProviderBatchResponse,
    ProviderRawTelemetryRecord,
    ProviderSourceError,
    TelemetryBatchRequest,
    TelemetrySeriesTarget,
)
from app.services.telemetry_ingestion_pipeline import (
    TelemetrySourceAdapter,
    fetch_and_process_telemetry_batch,
    fetch_and_process_telemetry_batches,
    process_raw_telemetry_batch,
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
def pipeline_db() -> Iterator[tuple[Session, Engine, dict[str, object]]]:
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
        unit_pf = EngineeringUnit(
            unit_code="PF",
            display_symbol="PF",
            quantity_type="power_factor",
        )
        unit_state = EngineeringUnit(
            unit_code="state",
            display_symbol="state",
            quantity_type="dimensionless",
        )
        param_energy = MeasurementParameter(
            parameter_code="active_energy",
            display_name="Active Energy",
            utility_type="electricity",
            default_unit_code="kWh",
            value_semantics="cumulative_register",
            min_valid_value=Decimal("0"),
        )
        param_pf = MeasurementParameter(
            parameter_code="power_factor",
            display_name="Power Factor",
            utility_type="electricity",
            default_unit_code="PF",
            value_semantics="instantaneous",
            min_valid_value=Decimal("-1"),
            max_valid_value=Decimal("1"),
        )
        param_breaker = MeasurementParameter(
            parameter_code="breaker_status",
            display_name="Breaker Status",
            utility_type="electricity",
            default_unit_code="state",
            value_semantics="state_flag",
        )
        plant = Plant(plant_id="PLT-SYN-1", plant_name="Synthetic Plant")
        src_a = TelemetrySource(
            source_id="SRC-A",
            source_name="Synthetic Primary",
            source_type="influxdb_v2",
            influx_org="syn-org",
            influx_bucket="syn-a",
            default_timezone="Asia/Kolkata",
        )
        src_b = TelemetrySource(
            source_id="SRC-B",
            source_name="Synthetic Backup",
            source_type="influxdb_v3",
            influx_bucket="syn-b",
            default_timezone="UTC",
        )
        src_c = TelemetrySource(
            source_id="SRC-C",
            source_name="Synthetic Tertiary",
            source_type="manual",
            default_timezone="UTC",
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
                unit_pf,
                unit_state,
                param_energy,
                param_pf,
                param_breaker,
                plant,
                src_a,
                src_b,
                src_c,
                meter,
            ]
        )
        db.flush()

        mp_energy = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="active_energy",
            target_unit_code="kWh",
            reading_mode="cumulative_register",
            dedup_policy="latest_wins",
        )
        mp_pf = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="power_factor",
            target_unit_code="PF",
            reading_mode="instantaneous",
            dedup_policy="flag_conflict",
        )
        mp_breaker = MeterParameter(
            meter_id="MTR-SYN-1",
            parameter_code="breaker_status",
            target_unit_code="state",
            reading_mode="state_flag",
            dedup_policy="latest_wins",
        )
        db.add_all([mp_energy, mp_pf, mp_breaker])
        db.commit()
        db.refresh(mp_energy)
        db.refresh(mp_pf)
        db.refresh(mp_breaker)

        yield db, engine, {
            "mp_energy": mp_energy,
            "mp_pf": mp_pf,
            "mp_breaker": mp_breaker,
        }


def _add_mapping(
    db: Session,
    *,
    meter_parameter_id: int,
    source_id: str = "SRC-A",
    priority: int = 1,
    effective_from: datetime | None = None,
    effective_to: datetime | None = None,
    source_measurement: str | None = "utility_meas",
    source_field: str | None = "value",
    source_tag_filters: dict[str, str] | None = None,
    source_data_type: str = "float",
    source_unit_code: str | None = "kWh",
    conversion_factor: Decimal = Decimal("1"),
    conversion_offset: Decimal = Decimal("0"),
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


class _SyntheticInMemoryAdapter:
    def __init__(self, handler: object) -> None:
        self._handler = handler

    def fetch_telemetry_batch(
        self,
        request: TelemetryBatchRequest,
    ) -> ProviderBatchResponse:
        return self._handler(request)  # type: ignore[operator, no-any-return]


def test_empty_batch_returns_clean_result_without_queries(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, engine, _ = pipeline_db
    queries: list[str] = []
    event.listen(
        engine,
        "before_cursor_execute",
        lambda _c, _cur, stmt, *_args: queries.append(stmt),
    )

    result = process_raw_telemetry_batch(db, [])
    assert result.total_input_records == 0
    assert result.normalized_samples == []
    assert result.record_outcomes == []
    assert result.outcome_counts == {}
    assert result.is_empty is True
    assert queries == []


def test_multiple_parameters_windows_and_exact_boundaries(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = pipeline_db
    mp_energy = ctx["mp_energy"]
    mp_pf = ctx["mp_pf"]
    mp_breaker = ctx["mp_breaker"]
    assert isinstance(mp_energy, MeterParameter)
    assert isinstance(mp_pf, MeterParameter)
    assert isinstance(mp_breaker, MeterParameter)

    # Energy switches from Wh (Jan) to kWh (Feb) at exact 2026-02-01T00:00:00Z boundary.
    m_jan = _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        effective_from=_utc(2026, 1, 1),
        effective_to=_utc(2026, 2, 1),
        source_field="wh_total",
        source_unit_code="Wh",
        conversion_factor=Decimal("0.001"),
    )
    m_feb = _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        effective_from=_utc(2026, 2, 1),
        effective_to=None,
        source_field="kwh_total",
        source_unit_code="kWh",
        conversion_factor=Decimal("1"),
    )
    m_pf = _add_mapping(
        db,
        meter_parameter_id=mp_pf.id,
        source_field="pf",
        source_unit_code="PF",
    )
    m_brk = _add_mapping(
        db,
        meter_parameter_id=mp_breaker.id,
        source_field="brk",
        source_data_type="string",
        source_unit_code="state",
        source_value_mapping={"CLOSED": 1, "OPEN": 0},
    )

    records = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_measurement="utility_meas",
            source_field="wh_total",
            timestamp=_utc(2026, 1, 31, 23, 59),
            raw_value=4500,
            raw_unit_code="Wh",
        ),
        # Exact boundary: uses m_feb (half-open [eff_from, eff_to)), not m_jan.
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_measurement="utility_meas",
            source_field="kwh_total",
            timestamp=_utc(2026, 2, 1, 0, 0),
            raw_value=Decimal("12.5"),
            raw_unit_code="kWh",
        ),
        # Valid negative signed power factor preserved cleanly.
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_field="pf",
            timestamp=_utc(2026, 2, 1, 0, 0),
            raw_value=Decimal("-0.94"),
            raw_unit_code="PF",
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_breaker.id,
            source_id="SRC-A",
            source_field="brk",
            timestamp=_utc(2026, 2, 1, 0, 0),
            raw_value="CLOSED",
        ),
    ]

    res = process_raw_telemetry_batch(db, records)
    assert res.total_input_records == 4
    assert res.outcome_counts == {"normalized": 4}
    assert len(res.normalized_samples) == 4

    energy_jan = next(
        s for s in res.normalized_samples if s.parameter_code == "active_energy" and s.mapping_id == m_jan.id
    )
    assert energy_jan.raw_value == Decimal("4500")
    assert energy_jan.normalized_value == Decimal("4.500")
    assert energy_jan.is_usable_for_official_kpi is True

    energy_feb = next(
        s for s in res.normalized_samples if s.parameter_code == "active_energy" and s.mapping_id == m_feb.id
    )
    assert energy_feb.normalized_value == Decimal("12.5")

    pf_sample = next(s for s in res.normalized_samples if s.parameter_code == "power_factor")
    assert pf_sample.mapping_id == m_pf.id
    assert pf_sample.raw_value == Decimal("-0.94")
    assert pf_sample.normalized_value == Decimal("-0.94")
    assert pf_sample.quality_status == "valid"

    brk_sample = next(s for s in res.normalized_samples if s.parameter_code == "breaker_status")
    assert brk_sample.mapping_id == m_brk.id
    assert brk_sample.normalized_value == Decimal("1")


def test_multiple_source_series_are_not_merged_when_timestamps_match(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = pipeline_db
    mp_pf = ctx["mp_pf"]
    assert isinstance(mp_pf, MeterParameter)
    # Parameter uses flag_conflict dedup_policy; distinct series at same timestamp must stay separate.
    _add_mapping(
        db,
        meter_parameter_id=mp_pf.id,
        source_field="pf",
        source_unit_code="PF",
    )

    ts = _utc(2026, 3, 1, 12, 0)
    records = [
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_measurement="utility_meas",
            source_field="pf",
            source_tags={"phase": "L1"},
            timestamp=ts,
            raw_value=Decimal("0.98"),
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_measurement="utility_meas",
            source_field="pf",
            source_tags={"phase": "L2"},
            timestamp=ts,
            raw_value=Decimal("0.91"),
        ),
    ]

    res = process_raw_telemetry_batch(db, records)
    assert len(res.normalized_samples) == 2
    assert all(s.quality_status == "valid" for s in res.normalized_samples)
    assert all("DUPLICATE_TIMESTAMP_CONFLICT" not in s.validation_flags for s in res.normalized_samples)
    assert {s.normalized_value for s in res.normalized_samples} == {
        Decimal("0.98"),
        Decimal("0.91"),
    }


def test_priority_fallback_rules_prevent_simultaneous_independent_readings(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = pipeline_db
    mp_energy = ctx["mp_energy"]
    assert isinstance(mp_energy, MeterParameter)

    m_pri1 = _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-A",
        priority=1,
        source_field="kwh_a",
        source_unit_code="kWh",
    )
    m_pri2 = _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-B",
        priority=2,
        source_field="kwh_b",
        source_unit_code="kWh",
    )

    t_both = _utc(2026, 4, 1, 10, 0)
    t_only_backup = _utc(2026, 4, 1, 10, 15)
    t_primary_bad = _utc(2026, 4, 1, 10, 30)

    records = [
        # 10:00 -> both SRC-A and SRC-B supplied; only SRC-A emits.
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh_a",
            timestamp=t_both,
            raw_value=100,
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-B",
            source_field="kwh_b",
            timestamp=t_both,
            raw_value=101,
        ),
        # 10:15 -> only SRC-B supplied (primary missing).
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-B",
            source_field="kwh_b",
            timestamp=t_only_backup,
            raw_value=200,
        ),
        # 10:30 -> SRC-A supplied negative invalid energy (-5), SRC-B supplied valid 300.
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh_a",
            timestamp=t_primary_bad,
            raw_value=-5,
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-B",
            source_field="kwh_b",
            timestamp=t_primary_bad,
            raw_value=300,
        ),
    ]

    # Mode A: on_missing_primary (default)
    res_missing_only = process_raw_telemetry_batch(
        db,
        records,
        fallback_policy="on_missing_primary",
    )
    assert len(res_missing_only.normalized_samples) == 3
    by_ts = {s.timestamp_utc: s for s in res_missing_only.normalized_samples}
    assert by_ts[t_both].mapping_id == m_pri1.id
    assert by_ts[t_both].normalized_value == Decimal("100")
    assert by_ts[t_only_backup].mapping_id == m_pri2.id
    assert by_ts[t_only_backup].normalized_value == Decimal("200")
    # Primary invalid reading is preserved (never silently dropped) while backup is suppressed.
    assert by_ts[t_primary_bad].mapping_id == m_pri1.id
    assert by_ts[t_primary_bad].normalized_value == Decimal("-5")
    assert by_ts[t_primary_bad].quality_status == "invalid"
    assert res_missing_only.record_outcomes[1].status == "suppressed_by_priority"
    assert res_missing_only.record_outcomes[2].used_fallback is True
    assert res_missing_only.record_outcomes[4].status == "suppressed_by_priority"

    # Mode B: none -> even at 10:15 backup is suppressed.
    res_none = process_raw_telemetry_batch(db, records, fallback_policy="none")
    assert [s.timestamp_utc for s in res_none.normalized_samples] == [
        t_both,
        t_primary_bad,
    ]
    assert res_none.record_outcomes[2].status == "suppressed_by_priority"

    # Mode C: on_unusable_primary -> at 10:30 usable SRC-B supersedes unusable SRC-A,
    # while SRC-A's invalid observation stays preserved in record_outcomes.
    res_unusable = process_raw_telemetry_batch(
        db,
        records,
        fallback_policy="on_unusable_primary",
    )
    assert len(res_unusable.normalized_samples) == 3
    by_ts_u = {s.timestamp_utc: s for s in res_unusable.normalized_samples}
    assert by_ts_u[t_primary_bad].mapping_id == m_pri2.id
    assert by_ts_u[t_primary_bad].normalized_value == Decimal("300")
    assert res_unusable.record_outcomes[3].status == "superseded_by_fallback"
    assert res_unusable.record_outcomes[3].original_raw_value == -5
    assert res_unusable.record_outcomes[3].normalized_sample is not None
    assert res_unusable.record_outcomes[4].used_fallback is True


def test_duplicate_timestamps_resolved_deterministically_per_series(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = pipeline_db
    mp_energy = ctx["mp_energy"]  # dedup_policy='latest_wins'
    mp_pf = ctx["mp_pf"]  # dedup_policy='flag_conflict'
    assert isinstance(mp_energy, MeterParameter)
    assert isinstance(mp_pf, MeterParameter)

    _add_mapping(db, meter_parameter_id=mp_energy.id, source_field="kwh", source_unit_code="kWh")
    _add_mapping(db, meter_parameter_id=mp_pf.id, source_field="pf", source_unit_code="PF")

    t1 = _utc(2026, 4, 2, 8, 0)
    records = [
        # Energy duplicates -> latest_wins picks raw=150 (latest received_at)
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=t1,
            raw_value=140,
            received_at=_utc(2026, 4, 2, 8, 0) + timedelta(seconds=1),
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=t1,
            raw_value=150,
            received_at=_utc(2026, 4, 2, 8, 0) + timedelta(seconds=5),
        ),
        # PF duplicates with differing values -> flag_conflict emits invalid sample
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_field="pf",
            timestamp=t1,
            raw_value=Decimal("0.95"),
        ),
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_field="pf",
            timestamp=t1,
            raw_value=Decimal("0.88"),
        ),
    ]

    res = process_raw_telemetry_batch(db, records)
    assert len(res.normalized_samples) == 2
    energy_sample = next(s for s in res.normalized_samples if s.parameter_code == "active_energy")
    assert energy_sample.normalized_value == Decimal("150")
    assert "DUPLICATE_TIMESTAMP_RESOLVED_LATEST" in energy_sample.validation_flags

    pf_sample = next(s for s in res.normalized_samples if s.parameter_code == "power_factor")
    assert pf_sample.quality_status == "invalid"
    assert "DUPLICATE_TIMESTAMP_CONFLICT" in pf_sample.validation_flags

    assert res.outcome_counts["deduplicated"] == 2
    assert res.outcome_counts["normalized"] == 2


def test_diagnostics_for_conflicts_missing_invalid_negative_and_malformed_timestamps(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, _, ctx = pipeline_db
    mp_energy = ctx["mp_energy"]
    mp_pf = ctx["mp_pf"]
    assert isinstance(mp_energy, MeterParameter)
    assert isinstance(mp_pf, MeterParameter)

    # Energy: [May 1, May 10) mapped; [May 5, May 8) conflicted at priority 1; after May 10 gap.
    _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-A",
        priority=1,
        effective_from=_utc(2026, 5, 1),
        effective_to=_utc(2026, 5, 10),
        source_field="kwh",
        sentinel_error_values=[-999],
    )
    _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-B",
        priority=1,
        effective_from=_utc(2026, 5, 5),
        effective_to=_utc(2026, 5, 8),
        source_field="kwh_dup",
    )

    records = [
        # 0: Valid record
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 2, 0, 0),
            raw_value=50,
        ),
        # 1: Suspect negative energy reading -> invalid preserved in normalized_samples
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 2, 1, 0),
            raw_value=-12,
        ),
        # 2: Unsupported data type string for float -> diagnostic + preserved sample
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 2, 2, 0),
            raw_value="not_a_number",
        ),
        # 3: Missing raw_value -> diagnostic + preserved sample
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 2, 3, 0),
            raw_value=None,
        ),
        # 4: Sentinel invalid value -> invalid preserved
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 2, 4, 0),
            raw_value=-999,
        ),
        # 5: Equal-priority conflict at May 6
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 6, 0, 0),
            raw_value=60,
        ),
        # 6: Gap outside effective period at May 15
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp=_utc(2026, 5, 15, 0, 0),
            raw_value=70,
        ),
        # 7: No mapping at all on mp_pf
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_pf.id,
            source_id="SRC-A",
            source_field="pf",
            timestamp=_utc(2026, 5, 2, 0, 0),
            raw_value=0.9,
        ),
        # 8: Series mismatch (wrong field on SRC-A)
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="wrong_field",
            timestamp=_utc(2026, 5, 2, 5, 0),
            raw_value=10,
        ),
        # 9: Malformed unparseable timestamp -> does not abort rest of batch
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp="not-a-timestamp",
            raw_value=80,
        ),
        # 10: Naive timestamp rejected by default when localize_naive_timestamps=False
        ProviderRawTelemetryRecord(
            meter_parameter_id=mp_energy.id,
            source_id="SRC-A",
            source_field="kwh",
            timestamp="2026-05-02T06:00:00",
            raw_value=90,
        ),
    ]

    res = process_raw_telemetry_batch(db, records, localize_naive_timestamps=False)
    assert res.total_input_records == 11
    # Records 0..4 normalize (invalid/missing readings preserved); 5..10 fail pre-normalization diagnostics.
    assert len(res.normalized_samples) == 5

    assert res.record_outcomes[0].status == "normalized"
    assert res.record_outcomes[1].status == "normalized"
    assert res.record_outcomes[1].normalized_sample is not None
    assert res.record_outcomes[1].normalized_sample.raw_value == Decimal("-12")
    assert res.record_outcomes[1].normalized_sample.quality_status == "invalid"

    assert res.record_outcomes[2].status == "unsupported_source_data_type"
    assert res.record_outcomes[2].original_raw_value == "not_a_number"

    assert res.record_outcomes[3].status == "missing_value"
    assert res.record_outcomes[3].normalized_sample is not None
    assert res.record_outcomes[3].normalized_sample.quality_status == "missing"

    assert res.record_outcomes[4].status == "normalized"
    assert res.record_outcomes[4].normalized_sample is not None
    assert "SENTINEL_ERROR_VALUE" in res.record_outcomes[4].normalized_sample.validation_flags

    assert res.record_outcomes[5].status == "conflicting_mappings"
    assert res.record_outcomes[6].status == "missing_mapping"
    assert res.record_outcomes[6].diagnostic_detail == "outside_effective_period"
    assert res.record_outcomes[7].status == "missing_mapping"
    assert res.record_outcomes[7].diagnostic_detail == "no_mapping_found"
    assert res.record_outcomes[8].status == "series_mismatch"
    assert res.record_outcomes[9].status == "malformed_timestamp"
    assert res.record_outcomes[9].original_raw_value == 80
    assert res.record_outcomes[10].status == "malformed_timestamp"

    # Naive timestamp localized via SRC-A default_timezone (Asia/Kolkata = +05:30) when opted in.
    localized = process_raw_telemetry_batch(
        db,
        [records[10]],
        localize_naive_timestamps=True,
    )
    assert len(localized.normalized_samples) == 1
    assert localized.normalized_samples[0].timestamp_utc == _utc(2026, 5, 2, 0, 30)


def test_adapter_protocol_fetch_errors_empty_ordering_and_no_n_plus_1(
    pipeline_db: tuple[Session, Engine, dict[str, object]],
) -> None:
    db, engine, ctx = pipeline_db
    mp_energy = ctx["mp_energy"]
    assert isinstance(mp_energy, MeterParameter)

    _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-A",
        priority=1,
        source_field="kwh",
    )
    _add_mapping(
        db,
        meter_parameter_id=mp_energy.id,
        source_id="SRC-B",
        priority=2,
        source_field="kwh_b",
    )

    empty_adapter = _SyntheticInMemoryAdapter(
        lambda req: ProviderBatchResponse(
            source_id=req.source_id,
            start_time_utc=req.start_time_utc,
            end_time_utc=req.end_time_utc,
            records=[],
            errors=[],
        )
    )
    assert isinstance(empty_adapter, TelemetrySourceAdapter)

    req_a = TelemetryBatchRequest(
        source_id="SRC-A",
        start_time_utc=_utc(2026, 6, 1),
        end_time_utc=_utc(2026, 6, 2),
        targets=[TelemetrySeriesTarget(meter_parameter_id=mp_energy.id)],
    )
    empty_res = fetch_and_process_telemetry_batch(
        db,
        adapter=empty_adapter,
        request=req_a,
    )
    assert empty_res.is_empty is True

    # Failing adapter + healthy fallback adapter: error captured cleanly without losing SRC-B data.
    def _failing_handler(req: TelemetryBatchRequest) -> ProviderBatchResponse:
        raise RuntimeError("Simulated provider timeout")

    mp_energy_id = mp_energy.id

    def _backup_handler(req: TelemetryBatchRequest) -> ProviderBatchResponse:
        # Deliberately return out-of-order timestamps to verify deterministic pipeline sorting.
        return ProviderBatchResponse(
            source_id=req.source_id,
            start_time_utc=req.start_time_utc,
            end_time_utc=req.end_time_utc,
            records=[
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_energy_id,
                    source_id="SRC-B",
                    source_field="kwh_b",
                    timestamp=_utc(2026, 6, 1, 2, 0),
                    raw_value=20,
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp_energy_id,
                    source_id="SRC-B",
                    source_field="kwh_b",
                    timestamp=_utc(2026, 6, 1, 1, 0),
                    raw_value=10,
                ),
            ],
            errors=[
                ProviderSourceError(
                    source_id=req.source_id,
                    error_code="partial_gap",
                    message="Synthetic warning",
                    retryable=False,
                )
            ],
            is_partial=True,
        )

    req_b = TelemetryBatchRequest(
        source_id="SRC-B",
        start_time_utc=_utc(2026, 6, 1),
        end_time_utc=_utc(2026, 6, 2),
    )

    db.expire_all()
    executed_queries: list[str] = []

    def _capture(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        executed_queries.append(statement)

    event.listen(engine, "before_cursor_execute", _capture)
    try:
        multi_res = fetch_and_process_telemetry_batches(
            db,
            acquisitions=[
                (_SyntheticInMemoryAdapter(_failing_handler), req_a),
                (_SyntheticInMemoryAdapter(_backup_handler), req_b),
            ],
        )
    finally:
        event.remove(engine, "before_cursor_execute", _capture)

    assert multi_res.has_provider_errors is True
    assert len(multi_res.provider_errors) == 2
    assert multi_res.provider_errors[0].error_code == "adapter_exception"
    assert multi_res.provider_errors[1].error_code == "partial_gap"
    assert [s.timestamp_utc for s in multi_res.normalized_samples] == [
        _utc(2026, 6, 1, 1, 0),
        _utc(2026, 6, 1, 2, 0),
    ]
    assert [s.normalized_value for s in multi_res.normalized_samples] == [
        Decimal("10"),
        Decimal("20"),
    ]
    # Bounded DB preloading avoids per-record/N+1 queries (1 param batch + 1 selectinload + 1 source batch = 3).
    assert len(executed_queries) <= 3
