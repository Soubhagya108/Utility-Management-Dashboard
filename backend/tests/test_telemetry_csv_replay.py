from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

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
from app.schemas.telemetry_ingestion import TelemetryBatchRequest, TelemetrySeriesTarget
from app.schemas.telemetry_orchestration import TelemetryOrchestrationRequest
from app.services.master_data_common import MasterDataValidationError
from app.services.telemetry_csv_replay import (
    CsvTelemetryReplayAdapter,
    PLANT_2011_CLARIFIED_METER_IDENTITIES,
    build_csv_series_lookup_from_db,
    replay_csv_through_ingestion_pipeline,
)
from app.services.telemetry_ingestion_pipeline import (
    TelemetrySourceAdapter,
    fetch_and_process_telemetry_batches,
)
from app.services.telemetry_orchestrator import orchestrate_telemetry_batch


REAL_PLANT_2011_CSV = (
    Path(__file__).resolve().parents[2]
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z"
    / "plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv"
)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _make_sqlite_session() -> tuple[Engine, sessionmaker[Session]]:
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _write_csv(path: Path, rows: list[str]) -> Path:
    header = "time_utc,measurement,meter_id,meter_name,field,value,other_tags_json"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def _seed_synthetic_master_data(db: Session) -> dict[str, int]:
    db.add_all(
        [
            EngineeringUnit(unit_code="kW", display_symbol="kW", quantity_type="power"),
            EngineeringUnit(unit_code="A", display_symbol="A", quantity_type="current"),
            EngineeringUnit(unit_code="V", display_symbol="V", quantity_type="voltage"),
            EngineeringUnit(unit_code="Hz", display_symbol="Hz", quantity_type="frequency"),
            EngineeringUnit(unit_code="ratio", display_symbol="ratio", quantity_type="power_factor"),
            EngineeringUnit(unit_code="kWh", display_symbol="kWh", quantity_type="energy"),
        ]
    )
    db.flush()

    db.add_all(
        [
            MeasurementParameter(
                parameter_code="active_power",
                display_name="Active Power",
                utility_type="electricity",
                default_unit_code="kW",
                value_semantics="instantaneous",
                min_valid_value=Decimal("0"),
            ),
            MeasurementParameter(
                parameter_code="power_factor",
                display_name="Power Factor",
                utility_type="electricity",
                default_unit_code="ratio",
                value_semantics="instantaneous",
                min_valid_value=Decimal("0"),
                max_valid_value=Decimal("1"),
            ),
            MeasurementParameter(
                parameter_code="current",
                display_name="Current",
                utility_type="electricity",
                default_unit_code="A",
                value_semantics="instantaneous",
                min_valid_value=Decimal("0"),
            ),
            MeasurementParameter(
                parameter_code="energy_consumption",
                display_name="Energy Reading",
                utility_type="electricity",
                default_unit_code="kWh",
                value_semantics="cumulative_register",
                min_valid_value=Decimal("0"),
            ),
        ]
    )
    db.add(Plant(plant_id="SYN-PLANT", plant_name="Synthetic Replay Plant"))
    db.add(
        TelemetrySource(
            source_id="SRC-SYN-CSV",
            source_name="Synthetic CSV Source",
            source_type="influxdb_v2",
            influx_org="syn-org",
            influx_bucket="SYN_BUCKET",
            default_timezone="UTC",
        )
    )
    db.flush()

    m1 = Meter(
        meter_id="1",
        meter_name="APFC_Slitting",
        utility_type="electricity",
        scope_type="equipment",
        plant_id="SYN-PLANT",
        include_in_plant_total=False,
    )
    m16 = Meter(
        meter_id="16",
        meter_name="WBL_1_Coil_Feed_Line",
        utility_type="electricity",
        scope_type="equipment",
        plant_id="SYN-PLANT",
        include_in_plant_total=False,
    )
    m2 = Meter(
        meter_id="2",
        meter_name="SYN_MAIN_FEEDER",
        utility_type="electricity",
        scope_type="equipment",
        plant_id="SYN-PLANT",
        include_in_plant_total=False,
    )
    db.add_all([m1, m16, m2])
    db.flush()

    mp1_ap = MeterParameter(
        meter_id="1",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
    )
    mp16_ap = MeterParameter(
        meter_id="16",
        parameter_code="active_power",
        target_unit_code="kW",
        reading_mode="instantaneous",
        dedup_policy="flag_conflict",
    )
    mp16_pf = MeterParameter(
        meter_id="16",
        parameter_code="power_factor",
        target_unit_code="ratio",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
    )
    mp2_cur = MeterParameter(
        meter_id="2",
        parameter_code="current",
        target_unit_code="A",
        reading_mode="instantaneous",
        dedup_policy="latest_wins",
    )
    mp2_ec_draft = MeterParameter(
        meter_id="2",
        parameter_code="energy_consumption",
        target_unit_code="kWh",
        reading_mode="cumulative_register",
    )
    db.add_all([mp1_ap, mp16_ap, mp16_pf, mp2_cur, mp2_ec_draft])
    db.flush()

    tags = {"companyId": "SynCo", "plantId": "SYN"}
    db.add_all(
        [
            MeterParameterMapping(
                meter_parameter_id=mp1_ap.id,
                source_id="SRC-SYN-CSV",
                priority=1,
                source_measurement="ENERGY_DATA/SYN",
                source_field="ActivePowerAVG",
                source_tag_filters={"meter_id": "1", **tags},
                source_data_type="float",
                source_unit_code="kW",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp16_ap.id,
                source_id="SRC-SYN-CSV",
                priority=1,
                effective_from=_utc(2026, 12, 20, 8),
                effective_to=_utc(2026, 12, 21, 8),
                source_measurement="ENERGY_DATA/SYN",
                source_field="ActivePowerAVG",
                source_tag_filters={"meter_id": "16", **tags},
                source_data_type="float",
                source_unit_code="kW",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp16_pf.id,
                source_id="SRC-SYN-CSV",
                priority=1,
                source_measurement="ENERGY_DATA/SYN",
                source_field="PowerFactorAVG",
                source_tag_filters={"meter_id": "16", **tags},
                source_data_type="float",
                source_unit_code="ratio",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp2_cur.id,
                source_id="SRC-SYN-CSV",
                priority=1,
                source_measurement="ENERGY_DATA/SYN",
                source_field="CurrentAVG",
                source_tag_filters={"meter_id": "2", **tags},
                source_data_type="float",
                source_unit_code="A",
                mapping_status="verified",
            ),
            MeterParameterMapping(
                meter_parameter_id=mp2_ec_draft.id,
                source_id="SRC-SYN-CSV",
                priority=1,
                source_measurement="ENERGY_DATA/SYN",
                source_field="EnergyConsumption",
                source_tag_filters={"meter_id": "2", **tags},
                source_data_type="float",
                source_unit_code="kWh",
                mapping_status="draft",
            ),
        ]
    )
    db.commit()
    return {
        "mp1_ap": mp1_ap.id,
        "mp16_ap": mp16_ap.id,
        "mp16_pf": mp16_pf.id,
        "mp2_cur": mp2_cur.id,
        "mp2_ec_draft": mp2_ec_draft.id,
    }


def test_csv_parsing_decimal_zero_negative_and_adapter_compatibility(
    tmp_path: Path,
) -> None:
    engine, session_local = _make_sqlite_session()
    try:
        with session_local() as db:
            ids = _seed_synthetic_master_data(db)
            csv_file = _write_csv(
                tmp_path / "syn.csv",
                [
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,0.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T09:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,-0.0329,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T09:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,PowerFactorAVG,-0.912,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T10:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,CurrentAVG,,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T11:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,CurrentAVG,BAD_TEXT,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                ],
            )

            lookup = build_csv_series_lookup_from_db(db, source_id="SRC-SYN-CSV")
            adapter = CsvTelemetryReplayAdapter(
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                series_lookup=lookup,
                expected_meter_names=PLANT_2011_CLARIFIED_METER_IDENTITIES,
            )
            assert isinstance(adapter, TelemetrySourceAdapter)

            req = TelemetryBatchRequest(
                source_id="SRC-SYN-CSV",
                start_time_utc=_utc(2026, 12, 20, 8),
                end_time_utc=_utc(2026, 12, 20, 12),
            )
            batch_resp = adapter.fetch_telemetry_batch(req)
            assert len(batch_resp.records) == 5
            assert batch_resp.errors == []

            rec_zero, rec_neg_ap, rec_neg_pf, rec_empty, rec_bad = batch_resp.records
            assert rec_zero.raw_value == Decimal("0.0")
            assert rec_zero.external_record_id == "syn.csv:line:2"
            assert rec_zero.source_tags == {
                "companyId": "SynCo",
                "plantId": "SYN",
                "meter_id": "1",
                "meter_name": "APFC_Slitting",
            }
            assert rec_neg_ap.raw_value == Decimal("-0.0329")
            assert rec_neg_ap.meter_parameter_id == ids["mp16_ap"]
            assert rec_neg_pf.raw_value == Decimal("-0.912")
            assert rec_empty.raw_value is None
            assert rec_bad.raw_value == "BAD_TEXT"

            result = fetch_and_process_telemetry_batches(
                db,
                acquisitions=[(adapter, req)],
            )
            assert result.total_input_records == 5
            assert result.outcome_counts["normalized"] == 3
            assert result.outcome_counts["missing_value"] == 1
            assert result.outcome_counts["unsupported_source_data_type"] == 1

            by_param = {
                (s.meter_id, s.parameter_code): s for s in result.normalized_samples
            }
            assert by_param[("1", "active_power")].raw_value == Decimal("0.0")
            assert by_param[("1", "active_power")].is_usable_for_official_kpi is True
            # Signed negative readings preserved raw & normalized without auto-correction:
            assert by_param[("16", "active_power")].raw_value == Decimal("-0.0329")
            assert by_param[("16", "active_power")].normalized_value == Decimal("-0.0329")
            assert by_param[("16", "active_power")].quality_status == "invalid"
            assert by_param[("16", "power_factor")].raw_value == Decimal("-0.912")
            assert by_param[("16", "power_factor")].quality_status == "invalid"
    finally:
        engine.dispose()


def test_missing_identity_and_conflicting_meter_id_name_are_quarantined(
    tmp_path: Path,
) -> None:
    engine, session_local = _make_sqlite_session()
    try:
        with session_local() as db:
            _seed_synthetic_master_data(db)
            csv_file = _write_csv(
                tmp_path / "identity.csv",
                [
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,,,value,,{}',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,1,WBL_1_Coil_Feed_Line,MDI,240301.7969,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,0.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,12.5,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                ],
            )
            report = replay_csv_through_ingestion_pipeline(
                db,
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                start_time_utc=_utc(2026, 12, 20, 8),
                end_time_utc=_utc(2026, 12, 20, 9),
                expected_meter_names=PLANT_2011_CLARIFIED_METER_IDENTITIES,
            )
            assert report.total_csv_rows_read == 4
            assert report.mapped_records_submitted == 2
            assert report.quarantined_records_count == 2
            assert report.quarantine_reason_counts == {
                "conflicting_meter_identity": 1,
                "missing_meter_identity": 1,
            }
            by_reason = {q.reason: q for q in report.quarantined_samples}
            assert by_reason["missing_meter_identity"].field == "value"
            assert by_reason["missing_meter_identity"].csv_meter_id == ""
            # Preserved verbatim under meter_id=1 / WBL_1_Coil_Feed_Line; never reassigned to 16:
            conflict = by_reason["conflicting_meter_identity"]
            assert conflict.csv_meter_id == "1"
            assert conflict.csv_meter_name == "WBL_1_Coil_Feed_Line"
            assert conflict.field == "MDI"
            assert conflict.raw_value == "240301.7969"
    finally:
        engine.dispose()


def test_timestamps_windows_unknown_fields_draft_and_ambiguous_mappings(
    tmp_path: Path,
) -> None:
    engine, session_local = _make_sqlite_session()
    try:
        with session_local() as db:
            ids = _seed_synthetic_master_data(db)
            # Add a second MeterParameter claiming the same source_field on Meter 2 to test ambiguity
            dup_mp = MeterParameter(
                meter_id="2",
                parameter_code="active_power",
                target_unit_code="kW",
                reading_mode="instantaneous",
            )
            db.add(dup_mp)
            db.flush()
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=dup_mp.id,
                    source_id="SRC-SYN-CSV",
                    priority=1,
                    source_measurement="ENERGY_DATA/SYN",
                    source_field="SharedConflictField",
                    source_tag_filters={"meter_id": "2"},
                    source_data_type="float",
                    source_unit_code="kW",
                    mapping_status="verified",
                )
            )
            other_mp = MeterParameter(
                meter_id="2",
                parameter_code="power_factor",
                target_unit_code="ratio",
                reading_mode="instantaneous",
            )
            db.add(other_mp)
            db.flush()
            db.add(
                MeterParameterMapping(
                    meter_parameter_id=other_mp.id,
                    source_id="SRC-SYN-CSV",
                    priority=1,
                    source_measurement="ENERGY_DATA/SYN",
                    source_field="SharedConflictField",
                    source_tag_filters={"meter_id": "2"},
                    source_data_type="float",
                    source_unit_code="ratio",
                    mapping_status="verified",
                )
            )
            db.commit()

            csv_file = _write_csv(
                tmp_path / "edge.csv",
                [
                    'bad-ts,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,{}',
                    '2026-12-20T08:00:00,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T07:59:59Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-21T09:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,not-json',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,99,UNKNOWN_METER,ActivePowerAVG,5.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,THD_CurrentB,12.3,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,EnergyConsumption,100.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-21T08:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,4.2,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,SharedConflictField,9.9,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T13:30:00+05:30,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,CurrentAVG,15.5,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                ],
            )

            report = replay_csv_through_ingestion_pipeline(
                db,
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                start_time_utc=_utc(2026, 12, 20, 8),
                end_time_utc=_utc(2026, 12, 21, 9),
                localize_naive_timestamps=False,
            )
            assert report.total_csv_rows_read == 11
            # 07:59:59Z (< start) and 2026-12-21T09:00:00Z (== end, half-open) are out of window.
            # Line 10 (2026-12-21T08:00:00Z) equals effective_to of mp16_ap -> outside_effective_window.
            assert report.outside_window_rows == 2
            assert report.mapped_records_submitted == 1  # only the +05:30 CurrentAVG row!
            assert report.normalized_sample_count == 1
            assert report.quarantine_reason_counts == {
                "ambiguous_series_mapping": 1,
                "draft_mapping_only": 1,
                "malformed_tags_json": 1,
                "malformed_timestamp": 2,
                "outside_effective_window": 1,
                "unmapped_field": 1,
                "unmapped_meter": 1,
            }
            # Also verify localize_naive_timestamps=True converts naive Asia/Kolkata timestamps to UTC
            localized_adapter = CsvTelemetryReplayAdapter(
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                series_lookup=build_csv_series_lookup_from_db(db, source_id="SRC-SYN-CSV"),
                default_source_timezone="Asia/Kolkata",
                localize_naive_timestamps=True,
            )
            loc_resp = localized_adapter.fetch_telemetry_batch(
                TelemetryBatchRequest(
                    source_id="SRC-SYN-CSV",
                    start_time_utc=_utc(2026, 12, 20, 2),
                    end_time_utc=_utc(2026, 12, 20, 3),
                )
            )
            # 2026-12-20T08:00:00 Asia/Kolkata == 2026-12-20T02:30:00Z
            assert len(loc_resp.records) == 1
            assert loc_resp.records[0].timestamp == _utc(2026, 12, 20, 2, 30)
            # Target filtering check
            lookup = build_csv_series_lookup_from_db(db, source_id="SRC-SYN-CSV")
            adapter = CsvTelemetryReplayAdapter(
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                series_lookup=lookup,
            )
            resp = adapter.fetch_telemetry_batch(
                TelemetryBatchRequest(
                    source_id="SRC-SYN-CSV",
                    start_time_utc=_utc(2026, 12, 20, 8),
                    end_time_utc=_utc(2026, 12, 21, 9),
                    targets=[TelemetrySeriesTarget(meter_parameter_id=ids["mp2_cur"])],
                )
            )
            assert len(resp.records) == 1
            assert resp.records[0].raw_value == Decimal("15.5")
    finally:
        engine.dispose()


def test_duplicate_csv_records_batch_boundaries_and_orchestrator_compatibility(
    tmp_path: Path,
) -> None:
    engine, session_local = _make_sqlite_session()
    try:
        with session_local() as db:
            ids = _seed_synthetic_master_data(db)
            csv_file = _write_csv(
                tmp_path / "dups_batches.csv",
                [
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,10.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T08:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,11.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T09:00:00Z,ENERGY_DATA/SYN,16,WBL_1_Coil_Feed_Line,ActivePowerAVG,12.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T10:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,1.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T11:00:00Z,ENERGY_DATA/SYN,1,APFC_Slitting,ActivePowerAVG,2.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T12:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,CurrentAVG,3.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                    '2026-12-20T13:00:00Z,ENERGY_DATA/SYN,2,SYN_MAIN_FEEDER,CurrentAVG,4.0,"{""companyId"": ""SynCo"", ""plantId"": ""SYN""}"',
                ],
            )
            # Bounded batch_size=3 over 7 rows => 3 batches (3, 3, 1)
            report = replay_csv_through_ingestion_pipeline(
                db,
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                start_time_utc=_utc(2026, 12, 20, 8),
                end_time_utc=_utc(2026, 12, 20, 14),
                batch_size=3,
            )
            assert report.batches_executed == 3
            assert [b.mapped_records_submitted for b in report.batch_summaries] == [3, 3, 1]
            assert report.duplicate_keys_count == 1
            assert report.duplicate_rows_count == 1
            assert report.duplicate_observations[0].first_csv_line_number == 2
            assert report.duplicate_observations[0].duplicate_csv_line_number == 3
            assert report.duplicate_observations[0].first_raw_value == "10.0"
            assert report.duplicate_observations[0].duplicate_raw_value == "11.0"
            # mp16_ap uses flag_conflict, so the duplicate inside batch 0 becomes DUPLICATE_TIMESTAMP_CONFLICT
            assert report.ingestion_outcome_counts["normalized"] == 6
            assert report.ingestion_outcome_counts["deduplicated"] == 1

            # Verify adapter fetch_telemetry_batch respects limit + is_partial
            lookup = build_csv_series_lookup_from_db(db, source_id="SRC-SYN-CSV")
            adapter = CsvTelemetryReplayAdapter(
                csv_path=csv_file,
                source_id="SRC-SYN-CSV",
                series_lookup=lookup,
            )
            limited_resp = adapter.fetch_telemetry_batch(
                TelemetryBatchRequest(
                    source_id="SRC-SYN-CSV",
                    start_time_utc=_utc(2026, 12, 20, 8),
                    end_time_utc=_utc(2026, 12, 20, 14),
                    limit=2,
                )
            )
            assert len(limited_resp.records) == 2
            assert limited_resp.is_partial is True

            # Verify bounded records feed cleanly into orchestrate_telemetry_batch without plant-total aggregation
            full_resp = adapter.fetch_telemetry_batch(
                TelemetryBatchRequest(
                    source_id="SRC-SYN-CSV",
                    start_time_utc=_utc(2026, 12, 20, 8),
                    end_time_utc=_utc(2026, 12, 20, 14),
                )
            )
            assert full_resp.is_partial is False
            orch = orchestrate_telemetry_batch(
                db,
                request=TelemetryOrchestrationRequest(
                    plant_id="SYN-PLANT",
                    scope="meter_set",
                    meter_ids=["1", "16", "2"],
                    target_meter_parameter_ids=[ids["mp1_ap"], ids["mp16_ap"], ids["mp2_cur"]],
                    start_time_utc=_utc(2026, 12, 20, 8),
                    end_time_utc=_utc(2026, 12, 20, 14),
                    evaluated_at_utc=_utc(2026, 12, 20, 13),
                ),
                raw_records=full_resp.records,
            )
            assert orch.hierarchy_validation.is_valid is True
            assert len(orch.parameter_outcomes) == 3
            assert orch.aggregates
            assert all(agg.scope == "meter_set" for agg in orch.aggregates)
            assert any(agg.quality_state in ("invalid", "partial") for agg in orch.aggregates)
            assert orch.batch_result.total_input_records == 7
    finally:
        engine.dispose()


def test_replay_validation_guards(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad_header.csv"
    bad_csv.write_text("col_a,col_b\n1,2\n", encoding="utf-8")
    adapter = CsvTelemetryReplayAdapter(csv_path=bad_csv, source_id="SRC-1")
    with pytest.raises(MasterDataValidationError, match="missing required columns"):
        adapter.fetch_telemetry_batch(
            TelemetryBatchRequest(
                source_id="SRC-1",
                start_time_utc=_utc(2026, 12, 20, 8),
                end_time_utc=_utc(2026, 12, 20, 9),
            )
        )


@pytest.mark.skipif(
    not REAL_PLANT_2011_CSV.is_file(),
    reason="Real Plant 2011 CSV export not present in workspace.",
)
def test_actual_plant_2011_csv_bounded_dry_replay_without_fabricated_mappings() -> None:
    """Dry-replay the actual 30,359-row Plant 2011 CSV in bounded batches (<=2,000 rows/batch).

    Uses an isolated SQLite DB with a TelemetrySource only and zero fabricated
    Plant 2011 meters, parameters, units, or mappings, proving streaming batching,
    exact quarantine of blank-ID and (1, WBL_1_Coil_Feed_Line) MDI rows, and full
    missing-mapping diagnostics.
    """
    engine, session_local = _make_sqlite_session()
    try:
        with session_local() as db:
            db.add(
                TelemetrySource(
                    source_id="SRC-NMPL-PLANT-2011",
                    source_name="NMPL Complex EMS Plant 2011 Export",
                    source_type="influxdb_v2",
                    influx_bucket="NMPL_COMPLEX_EMS",
                    default_timezone="UTC",
                )
            )
            db.commit()

            report = replay_csv_through_ingestion_pipeline(
                db,
                csv_path=REAL_PLANT_2011_CSV,
                source_id="SRC-NMPL-PLANT-2011",
                start_time_utc=_utc(2026, 12, 20, 7),
                end_time_utc=_utc(2026, 12, 21, 8),
                expected_meter_names=PLANT_2011_CLARIFIED_METER_IDENTITIES,
                batch_size=2000,
                max_quarantined_details=100,
            )

            assert report.total_csv_rows_read == 30359
            assert report.outside_window_rows == 0
            assert report.batches_executed == 16
            assert all(b.rows_scanned <= 2000 for b in report.batch_summaries)
            assert report.mapped_records_submitted == 0
            assert report.quarantined_records_count == 30359
            assert report.quarantine_reason_counts == {
                "conflicting_meter_identity": 25,
                "missing_meter_identity": 25,
                "unmapped_meter": 30309,
            }
            assert report.duplicate_keys_count == 0
            assert report.duplicate_rows_count == 0
            assert report.quarantined_samples_truncated is True

            # Verify both special Plant 2011 diagnostic groups appear accurately in missing_mapping_inventory:
            conflicts = [
                item
                for item in report.missing_mapping_inventory
                if item.reason == "conflicting_meter_identity"
            ]
            assert len(conflicts) == 1
            assert conflicts[0].csv_meter_id == "1"
            assert conflicts[0].csv_meter_name == "WBL_1_Coil_Feed_Line"
            assert conflicts[0].field == "MDI"
            assert conflicts[0].row_count == 25

            missing_ids = [
                item
                for item in report.missing_mapping_inventory
                if item.reason == "missing_meter_identity"
            ]
            assert len(missing_ids) == 1
            assert missing_ids[0].csv_meter_id == ""
            assert missing_ids[0].csv_meter_name == ""
            assert missing_ids[0].field == "value"
            assert missing_ids[0].row_count == 25
    finally:
        engine.dispose()
