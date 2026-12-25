"""Focused unit and PostgreSQL integration tests for telemetry query service (Milestone 5B1)."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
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
from app.services.master_data_common import (
    MasterDataNotFoundError,
    MasterDataValidationError,
)
from app.services.telemetry_ingestion_pipeline import process_raw_telemetry_batch
from app.services.telemetry_persistence import persist_telemetry_batch
from app.services.telemetry_queries import (
    MAX_TELEMETRY_QUERY_LIMIT,
    get_latest_telemetry_reading,
    get_multi_meter_telemetry_series,
    get_telemetry_time_series,
)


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


def _seed_query_fixture(db: Session) -> dict[str, object]:
    kw = EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power")
    pf_u = EngineeringUnit(
        unit_code="ratio", display_symbol="ratio", quantity_type="power_factor"
    )
    ap = MeasurementParameter(
        parameter_code="active_power",
        display_name="Active Power Demand",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
        min_valid_value=None,
        max_valid_value=None,
    )
    pf = MeasurementParameter(
        parameter_code="power_factor",
        display_name="Power Factor",
        utility_type="electricity",
        default_unit_code="ratio",
        value_semantics="instantaneous",
        min_valid_value=Decimal("-1"),
        max_valid_value=Decimal("1"),
    )
    freq = MeasurementParameter(
        parameter_code="frequency",
        display_name="Supply Frequency",
        utility_type="electricity",
        default_unit_code="kW",
        value_semantics="instantaneous",
    )
    plant_a = Plant(plant_id="PLT-Q1", plant_code="Q1", plant_name="Query Plant 1")
    plant_b = Plant(plant_id="PLT-Q2", plant_code="Q2", plant_name="Query Plant 2")
    src = TelemetrySource(
        source_id="SRC-Q1",
        source_name="Query Source 1",
        source_type="manual",
        default_timezone="UTC",
    )
    db.add_all([kw, pf_u, ap, pf, freq, plant_a, plant_b, src])
    db.flush()

    m1 = Meter(
        meter_id="M-1",
        meter_name="Main Meter 1",
        utility_type="electricity",
        scope_type="area",
        plant_id="PLT-Q1",
        include_in_plant_total=False,
    )
    m2 = Meter(
        meter_id="M-2",
        meter_name="Feeder Meter 2",
        utility_type="electricity",
        scope_type="area",
        plant_id="PLT-Q1",
        include_in_plant_total=False,
    )
    m_other = Meter(
        meter_id="M-OTHER",
        meter_name="Other Plant Meter",
        utility_type="electricity",
        scope_type="area",
        plant_id="PLT-Q2",
        include_in_plant_total=False,
    )
    db.add_all([m1, m2, m_other])
    db.flush()

    mp_m1_ap = MeterParameter(
        meter_id="M-1",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
    )
    mp_m2_ap = MeterParameter(
        meter_id="M-2",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
    )
    mp_m1_pf = MeterParameter(
        meter_id="M-1",
        parameter_code="power_factor",
        target_unit_code="ratio",
        reading_mode="instantaneous",
    )
    db.add_all([mp_m1_ap, mp_m2_ap, mp_m1_pf])
    db.flush()

    job = TelemetryIngestionJob(
        source_id="SRC-Q1",
        plant_id="PLT-Q1",
        job_type="manual_batch",
        ingestion_mode="persist",
        status="completed",
    )
    db.add(job)
    db.flush()

    def _add_point(
        mp: MeterParameter,
        ts: datetime,
        raw_text: str,
        val: Decimal | None,
        *,
        quality: str = "valid",
        res_status: str = "canonical_selected",
        is_conflicted: bool = False,
        is_usable: bool = True,
        obs_res_status: str = "selected",
    ) -> NormalizedSampleModel:
        fp = compute_observation_fingerprint(
            source_id="SRC-Q1",
            meter_id=mp.meter_id,
            meter_parameter_id=mp.id,
            mapping_id=None,
            source_measurement="ENERGY_DATA/Q",
            source_field=mp.parameter_code,
            timestamp_utc=ts,
            source_timestamp_raw=ts.isoformat(),
            raw_value_text=raw_text,
        )
        obs = TelemetrySourceObservation(
            ingestion_job_id=job.id,
            last_seen_job_id=job.id,
            source_id="SRC-Q1",
            meter_id=mp.meter_id,
            meter_parameter_id=mp.id,
            source_measurement="ENERGY_DATA/Q",
            source_field=mp.parameter_code,
            timestamp_utc=ts,
            raw_value=val,
            raw_value_text=raw_text,
            raw_unit_code=mp.target_unit_code,
            observation_fingerprint=fp,
            resolution_status=obs_res_status,
        )
        db.add(obs)
        db.flush()
        sample = NormalizedSampleModel(
            meter_parameter_id=mp.id,
            timestamp_utc=ts,
            raw_value=val,
            raw_unit_code=mp.target_unit_code,
            normalized_value=val,
            target_unit_code=mp.target_unit_code,
            winning_observation_id=obs.id,
            source_id="SRC-Q1",
            last_job_id=job.id,
            quality_status=quality,
            resolution_status=res_status,
            is_conflicted=is_conflicted,
            is_usable_for_official_kpi=is_usable,
            validation_flags=[],
        )
        db.add(sample)
        db.flush()
        return sample

    t1 = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 20, 11, 0, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    t4_invalid = datetime(2026, 12, 20, 13, 0, 0, tzinfo=timezone.utc)
    t5_conflict = datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc)

    # Insert deliberately out of chronological order on M-1 active_power to test ASC ordering.
    _add_point(mp_m1_ap, t3, "18.75", Decimal("18.75"))
    _add_point(mp_m1_ap, t1, "12.50", Decimal("12.50"))
    _add_point(mp_m1_ap, t2, "-0.0329", Decimal("-0.0329"))
    # Newer invalid & conflicted rows MUST be ignored by official KPI queries!
    _add_point(
        mp_m1_ap,
        t4_invalid,
        "999.0",
        Decimal("999.0"),
        quality="invalid",
        is_usable=False,
        obs_res_status="rejected_invalid",
    )
    _add_point(
        mp_m1_ap,
        t5_conflict,
        "55.0",
        Decimal("55.0"),
        quality="valid",
        res_status="conflicted",
        is_conflicted=True,
        is_usable=False,
        obs_res_status="value_conflict",
    )
    # Extra unlinked superseded observation in ledger MUST NEVER appear in canonical results.
    sup_fp = compute_observation_fingerprint(
        source_id="SRC-Q1",
        meter_id="M-1",
        meter_parameter_id=mp_m1_ap.id,
        mapping_id=None,
        source_measurement="ENERGY_DATA/Q",
        source_field="active_power",
        timestamp_utc=t3,
        source_timestamp_raw=t3.isoformat(),
        raw_value_text="9999.99",
    )
    db.add(
        TelemetrySourceObservation(
            ingestion_job_id=job.id,
            last_seen_job_id=job.id,
            source_id="SRC-Q1",
            meter_id="M-1",
            meter_parameter_id=mp_m1_ap.id,
            source_field="active_power",
            timestamp_utc=t3,
            raw_value=Decimal("9999.99"),
            raw_value_text="9999.99",
            observation_fingerprint=sup_fp,
            resolution_status="superseded_by_priority",
        )
    )

    # M-2 active_power (2 points) & M-1 power_factor (1 point, different parameter filter check)
    _add_point(mp_m2_ap, t1, "40.0", Decimal("40.0"))
    _add_point(mp_m2_ap, t3, "44.0", Decimal("44.0"))
    _add_point(mp_m1_pf, t2, "-0.95", Decimal("-0.95"))

    db.commit()
    return {
        "t1": t1,
        "t2": t2,
        "t3": t3,
        "t4_invalid": t4_invalid,
        "t5_conflict": t5_conflict,
    }


def test_latest_reading_excludes_invalid_conflicted_and_preserves_negative() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            fx = _seed_query_fixture(db)
            # Latest on M-1 active_power must be t3 (18.75), ignoring newer t4_invalid and t5_conflict.
            latest_m1 = get_latest_telemetry_reading(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="active_power",
            )
            assert latest_m1 is not None
            assert latest_m1.timestamp_utc == fx["t3"]
            assert latest_m1.value == Decimal("18.75")
            assert latest_m1.plant_name == "Query Plant 1"
            assert latest_m1.meter_name == "Main Meter 1"
            assert latest_m1.parameter_display_name == "Active Power Demand"
            assert latest_m1.unit_code == "kW"
            assert latest_m1.unit_symbol == "kW"
            assert latest_m1.quality_status == "valid"
            assert latest_m1.is_usable_for_official_kpi is True

            # Parameter filtering isolates power_factor from active_power.
            latest_pf = get_latest_telemetry_reading(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="power_factor",
            )
            assert latest_pf is not None
            assert latest_pf.value == Decimal("-0.95")

            # Empty result returns None (never substitutes 0).
            latest_freq = get_latest_telemetry_reading(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="frequency",
            )
            assert latest_freq is None
    finally:
        engine.dispose()


def test_time_series_chronological_negative_limits_and_empty_results() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            fx = _seed_query_fixture(db)
            t1: datetime = fx["t1"]  # type: ignore[assignment]
            t2: datetime = fx["t2"]  # type: ignore[assignment]
            t3: datetime = fx["t3"]  # type: ignore[assignment]

            series = get_telemetry_time_series(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="active_power",
                start_time_utc=t1,
                end_time_utc=t3 + timedelta(hours=5),
            )
            assert series.returned_count == 3
            assert series.has_more is False
            assert [p.timestamp_utc for p in series.points] == [t1, t2, t3]
            # Negative active power preserved intact.
            assert [p.value for p in series.points] == [
                Decimal("12.50"),
                Decimal("-0.0329"),
                Decimal("18.75"),
            ]

            # Half-open upper boundary excludes t3.
            bounded = get_telemetry_time_series(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="active_power",
                start_time_utc=t1,
                end_time_utc=t3,
            )
            assert [p.timestamp_utc for p in bounded.points] == [t1, t2]

            # Limit enforcement marks has_more cleanly.
            limited = get_telemetry_time_series(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="active_power",
                start_time_utc=t1,
                end_time_utc=t3 + timedelta(hours=5),
                limit=2,
            )
            assert limited.returned_count == 2
            assert limited.has_more is True
            assert [p.timestamp_utc for p in limited.points] == [t1, t2]

            # Empty window returns empty points list (never 0-filled).
            empty = get_telemetry_time_series(
                db,
                plant_id="PLT-Q1",
                meter_id="M-1",
                parameter_code="active_power",
                start_time_utc=t1 - timedelta(days=5),
                end_time_utc=t1 - timedelta(days=4),
            )
            assert empty.returned_count == 0
            assert empty.points == []
    finally:
        engine.dispose()


def test_multi_meter_retrieval_no_n_plus_1_and_validation_guards() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine) as db:
            fx = _seed_query_fixture(db)
            t1: datetime = fx["t1"]  # type: ignore[assignment]
            t2: datetime = fx["t2"]  # type: ignore[assignment]
            t3: datetime = fx["t3"]  # type: ignore[assignment]

            query_count = 0

            def _count_queries(_conn, _cursor, statement, _params, _ctx, _many) -> None:
                nonlocal query_count
                if statement.lstrip().upper().startswith("SELECT"):
                    query_count += 1

            event.listen(engine, "before_cursor_execute", _count_queries)
            try:
                multi = get_multi_meter_telemetry_series(
                    db,
                    plant_id="PLT-Q1",
                    parameter_code="active_power",
                    meter_ids=["M-2", "M-1"],
                    start_time_utc=t1,
                    end_time_utc=t3 + timedelta(hours=5),
                )
            finally:
                event.remove(engine, "before_cursor_execute", _count_queries)

            # Bounded fixed number of SQL queries (no N+1 per meter or per point).
            assert query_count <= 5
            assert multi.total_returned == 5
            assert [m.meter_id for m in multi.meters] == ["M-1", "M-2"]
            assert [p.timestamp_utc for p in multi.meters[0].points] == [t1, t2, t3]
            assert [p.timestamp_utc for p in multi.meters[1].points] == [t1, t3]

            # Unknown plant, meter, parameter & cross-plant mismatches rejected cleanly.
            with pytest.raises(MasterDataNotFoundError, match="Plant"):
                get_latest_telemetry_reading(
                    db, plant_id="NO-SUCH-PLANT", meter_id="M-1", parameter_code="active_power"
                )
            with pytest.raises(MasterDataNotFoundError, match="Meter"):
                get_latest_telemetry_reading(
                    db, plant_id="PLT-Q1", meter_id="NO-SUCH-METER", parameter_code="active_power"
                )
            with pytest.raises(MasterDataNotFoundError, match="parameter"):
                get_latest_telemetry_reading(
                    db, plant_id="PLT-Q1", meter_id="M-1", parameter_code="no_such_param"
                )
            with pytest.raises(MasterDataValidationError, match="does not belong"):
                get_latest_telemetry_reading(
                    db, plant_id="PLT-Q1", meter_id="M-OTHER", parameter_code="active_power"
                )

            # Invalid time ranges & limits rejected.
            with pytest.raises(MasterDataValidationError, match="precede"):
                get_telemetry_time_series(
                    db,
                    plant_id="PLT-Q1",
                    meter_id="M-1",
                    parameter_code="active_power",
                    start_time_utc=t2,
                    end_time_utc=t2,
                )
            with pytest.raises(MasterDataValidationError, match="timezone"):
                get_telemetry_time_series(
                    db,
                    plant_id="PLT-Q1",
                    meter_id="M-1",
                    parameter_code="active_power",
                    start_time_utc=datetime(2026, 12, 20, 10, 0, 0),
                    end_time_utc=t2,
                )
            with pytest.raises(MasterDataValidationError, match="limit"):
                get_telemetry_time_series(
                    db,
                    plant_id="PLT-Q1",
                    meter_id="M-1",
                    parameter_code="active_power",
                    start_time_utc=t1,
                    end_time_utc=t2,
                    limit=MAX_TELEMETRY_QUERY_LIMIT + 1,
                )
    finally:
        engine.dispose()


_PG_QUERY_REASON = (
    "Isolated PostgreSQL query integration test requires TEST_POSTGRES_URL."
)


@contextmanager
def _pg_query_fixture():
    raw_url = os.environ.get("TEST_POSTGRES_URL")
    if not raw_url:
        pytest.skip(_PG_QUERY_REASON)
    parsed = make_url(raw_url)
    if parsed.get_backend_name() != "postgresql":
        pytest.fail("TEST_POSTGRES_URL must be a PostgreSQL URL.")
    if parsed.database in ("utility_dashboard", "utility_dashboard_test", "postgres"):
        pytest.fail(
            f"Refusing to run query write tests against protected database '{parsed.database}'."
        )

    pg_engine = create_engine(raw_url, pool_pre_ping=True, future=True)
    tok = uuid4().hex[:8]
    u_kw = f"kw_q_{tok}"
    p_ap = f"ap_q_{tok}"
    plant_id = f"PLT-PGQ-{tok}"
    src_a = f"SRC-PGQ-A-{tok}"
    src_b = f"SRC-PGQ-B-{tok}"
    m1_id = f"M-PGQ-1-{tok}"
    m2_id = f"M-PGQ-2-{tok}"
    mp_ids: list[int] = []

    try:
        with Session(bind=pg_engine, expire_on_commit=False) as db:
            db.add(
                EngineeringUnit(unit_code=u_kw, display_symbol="kW", quantity_type="power")
            )
            db.flush()
            db.add(
                MeasurementParameter(
                    parameter_code=p_ap,
                    display_name="PG Query Active Power",
                    utility_type="electricity",
                    default_unit_code=u_kw,
                    value_semantics="instantaneous",
                )
            )
            db.add_all(
                [
                    Plant(plant_id=plant_id, plant_code=plant_id, plant_name=f"PGQ Plant {tok}"),
                    TelemetrySource(
                        source_id=src_a,
                        source_name=f"PGQ Source A {tok}",
                        source_type="manual",
                        default_timezone="UTC",
                    ),
                    TelemetrySource(
                        source_id=src_b,
                        source_name=f"PGQ Source B {tok}",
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
                        meter_name="PGQ Meter 1",
                        utility_type="electricity",
                        scope_type="area",
                        plant_id=plant_id,
                        include_in_plant_total=False,
                    ),
                    Meter(
                        meter_id=m2_id,
                        meter_name="PGQ Meter 2",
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
                        source_measurement="ENERGY_DATA/PGQ",
                        source_field="ActivePowerAVG",
                        source_unit_code=u_kw,
                        mapping_status="verified",
                    ),
                    MeterParameterMapping(
                        meter_parameter_id=mp1.id,
                        source_id=src_b,
                        priority=2,
                        source_measurement="ENERGY_DATA/PGQ",
                        source_field="ActivePowerAVG",
                        source_unit_code=u_kw,
                        mapping_status="verified",
                    ),
                    MeterParameterMapping(
                        meter_parameter_id=mp2.id,
                        source_id=src_a,
                        priority=1,
                        source_measurement="ENERGY_DATA/PGQ",
                        source_field="ActivePowerAVG",
                        source_unit_code=u_kw,
                        mapping_status="verified",
                    ),
                ]
            )
            db.commit()

        yield {
            "engine": pg_engine,
            "plant_id": plant_id,
            "param_code": p_ap,
            "src_a": src_a,
            "src_b": src_b,
            "m1_id": m1_id,
            "m2_id": m2_id,
            "mp1_id": mp_ids[0],
            "mp2_id": mp_ids[1],
        }
    finally:
        try:
            with pg_engine.begin() as conn:
                conn.execute(
                    text("DELETE FROM cumulative_register_intervals WHERE meter_parameter_id = ANY(:mp_ids)"),
                    {"mp_ids": mp_ids},
                )
                conn.execute(
                    text("DELETE FROM quarantined_telemetry_records WHERE source_id = ANY(:sids)"),
                    {"sids": [src_a, src_b]},
                )
                conn.execute(
                    text("DELETE FROM normalized_telemetry_samples WHERE meter_parameter_id = ANY(:mp_ids)"),
                    {"mp_ids": mp_ids},
                )
                conn.execute(
                    text(
                        "UPDATE telemetry_source_observations SET superseded_by_observation_id = NULL "
                        "WHERE source_id = ANY(:sids)"
                    ),
                    {"sids": [src_a, src_b]},
                )
                conn.execute(
                    text("DELETE FROM telemetry_source_observations WHERE source_id = ANY(:sids)"),
                    {"sids": [src_a, src_b]},
                )
                conn.execute(
                    text("DELETE FROM telemetry_ingestion_jobs WHERE source_id = ANY(:sids)"),
                    {"sids": [src_a, src_b]},
                )
                conn.execute(
                    text("DELETE FROM meter_parameter_mappings WHERE meter_parameter_id = ANY(:mp_ids)"),
                    {"mp_ids": mp_ids},
                )
                conn.execute(
                    text("DELETE FROM meter_parameters WHERE id = ANY(:mp_ids)"),
                    {"mp_ids": mp_ids},
                )
                conn.execute(
                    text("DELETE FROM meters WHERE meter_id = ANY(:mids)"),
                    {"mids": [m1_id, m2_id]},
                )
                conn.execute(
                    text("DELETE FROM telemetry_sources WHERE source_id = ANY(:sids)"),
                    {"sids": [src_a, src_b]},
                )
                conn.execute(
                    text("DELETE FROM plants WHERE plant_id = :pid"),
                    {"pid": plant_id},
                )
                conn.execute(
                    text("DELETE FROM measurement_parameters WHERE parameter_code = :pc"),
                    {"pc": p_ap},
                )
                conn.execute(
                    text("DELETE FROM engineering_units WHERE unit_code = :uc"),
                    {"uc": u_kw},
                )
        finally:
            pg_engine.dispose()


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason=_PG_QUERY_REASON)
def test_postgres_query_service_canonical_filtering_negative_and_multi_meter() -> None:
    with _pg_query_fixture() as fx:
        pg_engine: Engine = fx["engine"]  # type: ignore[assignment]
        plant_id: str = fx["plant_id"]  # type: ignore[str]
        p_ap: str = fx["param_code"]  # type: ignore[str]
        src_a: str = fx["src_a"]  # type: ignore[str]
        src_b: str = fx["src_b"]  # type: ignore[str]
        m1_id: str = fx["m1_id"]  # type: ignore[str]
        m2_id: str = fx["m2_id"]  # type: ignore[str]
        mp1_id: int = fx["mp1_id"]  # type: ignore[int]
        mp2_id: int = fx["mp2_id"]  # type: ignore[int]

        t1 = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 20, 16, 0, 0, tzinfo=timezone.utc)
        t3_conf = datetime(2026, 12, 20, 17, 0, 0, tzinfo=timezone.utc)

        with Session(bind=pg_engine, expire_on_commit=False) as db:
            # Batch 1: Priority 2 provisional at t1, valid negative -0.0329 at t2, first value at t3, plus M2 at t1.
            b1 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1_id,
                    source_id=src_b,
                    timestamp=t1,
                    raw_value="99.9",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1_id,
                    source_id=src_a,
                    timestamp=t2,
                    raw_value="-0.0329",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1_id,
                    source_id=src_a,
                    timestamp=t3_conf,
                    raw_value="50.0",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                    external_record_id="c1",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp2_id,
                    source_id=src_a,
                    timestamp=t1,
                    raw_value="33.5",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=src_a, plant_id=plant_id),
                processing_result=process_raw_telemetry_batch(db, b1),
                raw_records=b1,
            )

            # Batch 2: Priority 1 supersedes t1 (15.0 replaces 99.9); conflicting value arrives at t3_conf.
            b2 = [
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1_id,
                    source_id=src_a,
                    timestamp=t1,
                    raw_value="15.0",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mp1_id,
                    source_id=src_a,
                    timestamp=t3_conf,
                    raw_value="70.0",
                    source_measurement="ENERGY_DATA/PGQ",
                    source_field="ActivePowerAVG",
                    external_record_id="c2",
                ),
            ]
            persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=src_a, plant_id=plant_id),
                processing_result=process_raw_telemetry_batch(db, b2),
                raw_records=b2,
            )

            # Latest on M1 must be t2 (-0.0329), ignoring conflicted t3_conf!
            latest = get_latest_telemetry_reading(
                db, plant_id=plant_id, meter_id=m1_id, parameter_code=p_ap
            )
            assert latest is not None
            assert latest.timestamp_utc == t2
            assert latest.value == Decimal("-0.0329")
            assert latest.is_usable_for_official_kpi is True

            # Time series returns superseded winner 15.0 at t1 and -0.0329 at t2, excluding 99.9 & t3_conf.
            ts_res = get_telemetry_time_series(
                db,
                plant_id=plant_id,
                meter_id=m1_id,
                parameter_code=p_ap,
                start_time_utc=t1,
                end_time_utc=t3_conf + timedelta(hours=1),
            )
            assert [p.value for p in ts_res.points] == [
                Decimal("15.0"),
                Decimal("-0.0329"),
            ]

            # Multi-meter retrieval returns both M1 and M2 cleanly.
            multi = get_multi_meter_telemetry_series(
                db,
                plant_id=plant_id,
                parameter_code=p_ap,
                start_time_utc=t1,
                end_time_utc=t3_conf + timedelta(hours=1),
            )
            assert multi.total_returned == 3
            by_mid = {m.meter_id: m for m in multi.meters}
            assert [p.value for p in by_mid[m1_id].points] == [
                Decimal("15.0"),
                Decimal("-0.0329"),
            ]
            assert [p.value for p in by_mid[m2_id].points] == [Decimal("33.5")]


def test_distinct_voltage_p2n_and_p2p_series_and_meter_22_invalid_exclusion() -> None:
    engine = _sqlite_fk_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as db:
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
                            conversion_factor=Decimal("1"),
                            conversion_offset=Decimal("0"),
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
                    raw_value="233.6911",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="VoltageP2NAVG",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mps[("2", "voltage_p2p")],
                    source_id=src.source_id,
                    timestamp=t1,
                    raw_value="404.7650",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="VoltageP2PAVG",
                ),
                # Meter 22 abnormal Y-phase sensing fault explicitly tagged invalid by source policy.
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mps[("22", "voltage_p2n")],
                    source_id=src.source_id,
                    timestamp=t1,
                    raw_value="154.6886",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="VoltageP2NAVG",
                    source_quality_status="invalid",
                ),
                ProviderRawTelemetryRecord(
                    meter_parameter_id=mps[("22", "voltage_p2p")],
                    source_id=src.source_id,
                    timestamp=t1,
                    raw_value="289.1763",
                    source_measurement="ENERGY_DATA/2011",
                    source_field="VoltageP2PAVG",
                    source_quality_status="invalid",
                ),
            ]
            res = persist_telemetry_batch(
                db,
                metadata=TelemetryJobMetadata(source_id=src.source_id, plant_id="2011"),
                processing_result=process_raw_telemetry_batch(db, recs),
                raw_records=recs,
            )
            assert res.counts.canonical_inserted == 4
            assert res.counts.quarantined_inserted == 2

            latest_p2n = get_latest_telemetry_reading(db, plant_id="2011", meter_id="2", parameter_code="voltage_p2n")
            latest_p2p = get_latest_telemetry_reading(db, plant_id="2011", meter_id="2", parameter_code="voltage_p2p")
            assert latest_p2n is not None and latest_p2n.value == Decimal("233.69110000")
            assert latest_p2p is not None and latest_p2p.value == Decimal("404.76500000")
            assert latest_p2n.parameter_code == "voltage_p2n" and latest_p2p.parameter_code == "voltage_p2p"

            # Abnormal Meter 22 fault readings are preserved in DB but excluded from official KPI queries.
            assert get_latest_telemetry_reading(db, plant_id="2011", meter_id="22", parameter_code="voltage_p2n") is None
            assert get_latest_telemetry_reading(db, plant_id="2011", meter_id="22", parameter_code="voltage_p2p") is None
            multi_p2n = get_multi_meter_telemetry_series(
                db,
                plant_id="2011",
                parameter_code="voltage_p2n",
                start_time_utc=t1,
                end_time_utc=t1 + timedelta(hours=1),
            )
            by_mid = {m.meter_id: m for m in multi_p2n.meters}
            assert len(by_mid["2"].points) == 1
            assert by_mid["22"].points == []
    finally:
        engine.dispose()
