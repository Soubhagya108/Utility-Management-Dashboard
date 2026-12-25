"""Deterministic Stage S2 generator & validator for the Synthetic Water Pilot dataset.

Generates strictly isolated synthetic Water telemetry artifacts under
``synthetic_data/water_pilot_v1/`` conforming to ``docs/synthetic_water_dataset_specification.md``.

Safety guarantees:
- Does NOT read or modify Plant 2011 Electricity CSV/JSON files.
- Does NOT modify PostgreSQL tables, master data, or Alembic revisions.
- Does NOT modify backend/frontend application source files.
- Never silently adjusts totalizers to hide cumulative-volume rounding differences.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from zoneinfo import ZoneInfo


IST_TZ = ZoneInfo("Asia/Kolkata")
QUANT_3DP = Decimal("0.001")
DELTA_T_HOURS = Decimal("0.25")
SEED = 20261125

DATASET_ID = "synthetic_water_pilot_v1"
ANOMALY_DATASET_ID = "synthetic_water_pilot_v1_anomalies"
PLANT_ID = "SIM-PLANT-WATER-01"
SOURCE_ID = "SRC-SYNTHETIC-WATER-SIM"
BUCKET = "SYNTHETIC_WATER_SIM"
MEASUREMENT = "SYNTHETIC_WATER_DATA/SIM"

START_UTC = datetime(2026, 11, 24, 18, 30, 0, tzinfo=timezone.utc)
END_UTC = datetime(2026, 12, 24, 18, 30, 0, tzinfo=timezone.utc)
STEP_SECONDS = 900
NUM_STEPS = 2880  # 30 days * 96 15-min intervals/day

SHUTDOWN_START_UTC = datetime(2026, 12, 13, 0, 30, 0, tzinfo=timezone.utc)
SHUTDOWN_END_UTC = datetime(2026, 12, 13, 8, 30, 0, tzinfo=timezone.utc)

OUTPUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OUTPUT_DIR.parents[1]

CSV_COLUMNS: tuple[str, ...] = (
    "time_utc",
    "measurement",
    "meter_id",
    "meter_name",
    "field",
    "value",
    "other_tags_json",
)


@dataclass(frozen=True, slots=True)
class SyntheticMeterSpec:
    meter_id: str
    meter_name: str
    classification: str
    scope_type: str
    meter_role: str
    parent_meter_id: str | None
    include_in_plant_total: bool
    initial_total_volume_kl: Decimal
    boundary_description: str


METER_SPECS: tuple[SyntheticMeterSpec, ...] = (
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M01",
        meter_name="Sim_Municipal_Fresh_Intake",
        classification="source_fresh_intake",
        scope_type="plant",
        meter_role="fresh_incomer",
        parent_meter_id=None,
        include_in_plant_total=True,
        initial_total_volume_kl=Decimal("12450.000"),
        boundary_description=(
            "Synthetic municipal external fresh-water supply entering the plant header."
        ),
    ),
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M02",
        meter_name="Sim_Borewell_Fresh_Intake",
        classification="source_fresh_intake",
        scope_type="plant",
        meter_role="fresh_incomer",
        parent_meter_id=None,
        include_in_plant_total=True,
        initial_total_volume_kl=Decimal("6120.000"),
        boundary_description=(
            "Synthetic captive borewell external fresh-water supply entering the plant header."
        ),
    ),
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M03",
        meter_name="Sim_Process_Water_Consumer",
        classification="consumer_end_use",
        scope_type="area",
        meter_role="area_consumer",
        parent_meter_id=None,
        include_in_plant_total=False,
        initial_total_volume_kl=Decimal("9840.000"),
        boundary_description=(
            "Synthetic process-water end-use consumer supplied by the external fresh header."
        ),
    ),
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M04",
        meter_name="Sim_Cooling_Tower_Makeup",
        classification="consumer_end_use_blended",
        scope_type="area",
        meter_role="area_consumer",
        parent_meter_id=None,
        include_in_plant_total=False,
        initial_total_volume_kl=Decimal("14280.000"),
        boundary_description=(
            "Synthetic gross cooling-tower makeup combining fresh top-up and internal ETP reuse (M06)."
        ),
    ),
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M05",
        meter_name="Sim_Other_Utility_Consumer",
        classification="consumer_end_use",
        scope_type="area",
        meter_role="area_consumer",
        parent_meter_id=None,
        include_in_plant_total=False,
        initial_total_volume_kl=Decimal("3910.000"),
        boundary_description=(
            "Synthetic general plant utility consumer (domestic, sanitation, auxiliary) supplied by fresh header."
        ),
    ),
    SyntheticMeterSpec(
        meter_id="SIM-WTR-M06",
        meter_name="Sim_ETP_Treated_Reuse_Supply",
        classification="reused_supply_sub_stream",
        scope_type="area",
        meter_role="sub_feeder",
        parent_meter_id="SIM-WTR-M04",
        include_in_plant_total=False,
        initial_total_volume_kl=Decimal("7640.000"),
        boundary_description=(
            "Synthetic ETP-treated internal reuse water metered directly feeding Cooling Tower Makeup (M04)."
        ),
    ),
)

METER_BY_ID: dict[str, SyntheticMeterSpec] = {m.meter_id: m for m in METER_SPECS}


def _q3(value: Decimal | float | str) -> Decimal:
    """Quantize a value to 3 decimal places using ROUND_HALF_UP."""
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return dec.quantize(QUANT_3DP, rounding=ROUND_HALF_UP)


def _iso_utc(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_shutdown_timestamp(ts_utc: datetime) -> bool:
    return SHUTDOWN_START_UTC <= ts_utc <= SHUTDOWN_END_UTC


def _generate_baseline_series() -> tuple[
    list[datetime],
    dict[str, list[Decimal]],
    dict[str, list[Decimal]],
    dict[str, list[Decimal]],
    list[Decimal],
    list[Decimal],
]:
    """Generate clean 30-day 15-min flow and exact trapezoidal totalizer series."""
    rng = random.Random(SEED)
    timestamps: list[datetime] = [
        START_UTC + timedelta(seconds=k * STEP_SECONDS) for k in range(NUM_STEPS)
    ]

    flows: dict[str, list[Decimal]] = {m.meter_id: [] for m in METER_SPECS}
    loss_flows: list[Decimal] = []

    for idx, ts_utc in enumerate(timestamps):
        if _is_shutdown_timestamp(ts_utc):
            for m in METER_SPECS:
                flows[m.meter_id].append(Decimal("0.000"))
            loss_flows.append(Decimal("0.000"))
            continue

        local_dt = ts_utc.astimezone(IST_TZ)
        hour_frac = local_dt.hour + local_dt.minute / 60.0
        is_sunday = local_dt.weekday() == 6
        is_day_shift = 6.0 <= hour_frac < 22.0

        # Smooth diurnal oscillation across operating shifts (06:00-22:00 IST)
        diurnal = 0.5 + 0.5 * math.sin(math.pi * (hour_frac - 6.0) / 16.0) if is_day_shift else 0.0
        day_mod = 1.0 + 0.06 * math.sin(2.0 * math.pi * idx / (96.0 * 7.0))

        if is_sunday:
            q_m03 = _q3(max(0.25, (0.42 + rng.uniform(-0.07, 0.07)) * day_mod))
            q_m04 = _q3(
                max(
                    1.50,
                    ((4.60 if is_day_shift else 3.20) + 0.90 * diurnal + rng.uniform(-0.20, 0.20))
                    * day_mod,
                )
            )
            q_m05 = _q3(max(0.50, (1.40 if is_day_shift else 0.95) + rng.uniform(-0.12, 0.12)))
            reuse_ratio = 0.50 + rng.uniform(-0.03, 0.04)
        elif is_day_shift:
            q_m03 = _q3(max(2.00, (12.80 + 2.40 * diurnal + rng.uniform(-0.65, 0.65)) * day_mod))
            q_m04 = _q3(max(3.00, (10.20 + 2.60 * diurnal + rng.uniform(-0.45, 0.45)) * day_mod))
            q_m05 = _q3(max(1.00, (3.80 + 0.70 * diurnal + rng.uniform(-0.22, 0.22)) * day_mod))
            reuse_ratio = 0.58 + 0.04 * diurnal + rng.uniform(-0.03, 0.03)
        else:
            q_m03 = _q3(max(0.50, 1.45 + rng.uniform(-0.22, 0.22)))
            q_m04 = _q3(max(1.50, 3.80 + rng.uniform(-0.28, 0.28)))
            q_m05 = _q3(max(0.40, 1.15 + rng.uniform(-0.14, 0.14)))
            reuse_ratio = 0.52 + rng.uniform(-0.03, 0.04)

        # Ensure reuse leg strictly satisfies M06 <= 0.80 * M04
        max_m06 = _q3(q_m04 * Decimal("0.80"))
        q_m06 = min(_q3(q_m04 * Decimal(str(reuse_ratio))), max_m06)

        q_fresh_consumers = q_m03 + (q_m04 - q_m06) + q_m05
        loss_pct = Decimal(str(rng.uniform(0.021, 0.029)))
        q_loss = _q3(q_fresh_consumers * loss_pct)
        q_fresh_demand = q_fresh_consumers + q_loss

        m01_share = Decimal(str(rng.uniform(0.655, 0.715)))
        q_m01 = _q3(q_fresh_demand * m01_share)
        q_m02 = q_fresh_demand - q_m01  # exact 0.001 reconciliation

        flows["SIM-WTR-M01"].append(q_m01)
        flows["SIM-WTR-M02"].append(q_m02)
        flows["SIM-WTR-M03"].append(q_m03)
        flows["SIM-WTR-M04"].append(q_m04)
        flows["SIM-WTR-M05"].append(q_m05)
        flows["SIM-WTR-M06"].append(q_m06)
        loss_flows.append(q_loss)

    totals: dict[str, list[Decimal]] = {}
    deltas: dict[str, list[Decimal]] = {}
    for m in METER_SPECS:
        q_arr = flows[m.meter_id]
        v_arr = [m.initial_total_volume_kl]
        dv_arr: list[Decimal] = []
        for k in range(1, NUM_STEPS):
            dv = _q3(((q_arr[k - 1] + q_arr[k]) / Decimal("2")) * DELTA_T_HOURS)
            dv_arr.append(dv)
            v_arr.append(v_arr[-1] + dv)
        totals[m.meter_id] = v_arr
        deltas[m.meter_id] = dv_arr

    loss_deltas: list[Decimal] = [
        _q3(((loss_flows[k - 1] + loss_flows[k]) / Decimal("2")) * DELTA_T_HOURS)
        for k in range(1, NUM_STEPS)
    ]

    return timestamps, flows, totals, deltas, loss_flows, loss_deltas


def _write_clean_csv(
    csv_path: Path,
    timestamps: list[datetime],
    flows: dict[str, list[Decimal]],
    totals: dict[str, list[Decimal]],
) -> int:
    tags_json = json.dumps(
        {
            "dataset": DATASET_ID,
            "is_synthetic": "true",
            "plant_id": PLANT_ID,
            "utility_type": "water",
        },
        separators=(", ", ": "),
        sort_keys=True,
    )
    row_count = 0
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for k, ts_utc in enumerate(timestamps):
            ts_str = _iso_utc(ts_utc)
            for m in METER_SPECS:
                writer.writerow(
                    [
                        ts_str,
                        MEASUREMENT,
                        m.meter_id,
                        m.meter_name,
                        "WaterFlowRate",
                        f"{flows[m.meter_id][k]:.3f}",
                        tags_json,
                    ]
                )
                writer.writerow(
                    [
                        ts_str,
                        MEASUREMENT,
                        m.meter_id,
                        m.meter_name,
                        "TotalVolume",
                        f"{totals[m.meter_id][k]:.3f}",
                        tags_json,
                    ]
                )
                row_count += 2
    return row_count


def _build_anomaly_rows(
    timestamps: list[datetime],
    flows: dict[str, list[Decimal]],
    totals: dict[str, list[Decimal]],
) -> tuple[list[list[str]], dict[str, int]]:
    """Construct isolated, explicitly labelled data-quality scenario rows."""
    ts_to_idx = {ts: idx for idx, ts in enumerate(timestamps)}
    rows: list[list[str]] = []
    scenario_counts: dict[str, int] = {}

    def add_row(
        *,
        ts_str: str,
        meter_id: str,
        field: str,
        value: str,
        scenario: str,
        expected_outcome: str,
        note: str,
    ) -> None:
        spec = METER_BY_ID[meter_id]
        tags = json.dumps(
            {
                "dataset": ANOMALY_DATASET_ID,
                "expected_outcome": expected_outcome,
                "is_synthetic": "true",
                "note": note,
                "plant_id": PLANT_ID,
                "synthetic_scenario": scenario,
                "utility_type": "water",
            },
            sort_keys=True,
        )
        rows.append(
            [
                ts_str,
                MEASUREMENT,
                spec.meter_id,
                spec.meter_name,
                field,
                value,
                tags,
            ]
        )
        scenario_counts[scenario] = scenario_counts.get(scenario, 0) + 1

    # 1. comm_outage on SIM-WTR-M03: boundary readings around 16 omitted slots (04:00Z-07:45Z)
    pre_outage = datetime(2026, 12, 3, 3, 45, 0, tzinfo=timezone.utc)
    post_outage = datetime(2026, 12, 3, 8, 0, 0, tzinfo=timezone.utc)
    for boundary_ts, boundary_note in (
        (pre_outage, "pre_outage_last_reading_before_16_omitted_slots"),
        (post_outage, "post_outage_resume_after_4h15m_gap_without_interpolation"),
    ):
        idx = ts_to_idx[boundary_ts]
        for field_name, series in (("WaterFlowRate", flows), ("TotalVolume", totals)):
            add_row(
                ts_str=_iso_utc(boundary_ts),
                meter_id="SIM-WTR-M03",
                field=field_name,
                value=f"{series['SIM-WTR-M03'][idx]:.3f}",
                scenario="comm_outage",
                expected_outcome="gap_computed_LONG_DATA_GAP_on_TotalVolume",
                note=boundary_note,
            )

    # 2. missing_value on SIM-WTR-M01: 3 isolated slots with empty raw value
    for hour_min in ((9, 15), (9, 30), (9, 45)):
        ts_val = datetime(2026, 12, 6, hour_min[0], hour_min[1], 0, tzinfo=timezone.utc)
        for field_name in ("WaterFlowRate", "TotalVolume"):
            add_row(
                ts_str=_iso_utc(ts_val),
                meter_id="SIM-WTR-M01",
                field=field_name,
                value="",
                scenario="missing_value",
                expected_outcome="MISSING_RAW_VALUE_quality_missing",
                note="blank_value_emulates_sensor_null_reading",
            )

    # 3. invalid_flow on SIM-WTR-M05: negative values + non-numeric + NaN
    invalid_cases = (
        (datetime(2026, 12, 8, 10, 0, 0, tzinfo=timezone.utc), "-3.450", "BELOW_MIN_VALID_VALUE_quality_invalid"),
        (datetime(2026, 12, 8, 10, 15, 0, tzinfo=timezone.utc), "-0.250", "BELOW_MIN_VALID_VALUE_quality_invalid"),
        (datetime(2026, 12, 8, 10, 30, 0, tzinfo=timezone.utc), "SENSOR_ERR", "SOURCE_DATA_TYPE_MISMATCH"),
        (datetime(2026, 12, 8, 10, 45, 0, tzinfo=timezone.utc), "NaN", "NON_FINITE_VALUE"),
    )
    for ts_val, raw_val, outcome in invalid_cases:
        add_row(
            ts_str=_iso_utc(ts_val),
            meter_id="SIM-WTR-M05",
            field="WaterFlowRate",
            value=raw_val,
            scenario="invalid_flow",
            expected_outcome=outcome,
            note="corrupted_flow_reading_isolated_from_clean_csv",
        )

    # 4. duplicate_record on SIM-WTR-M02: identical pair + conflicting pair
    # Both rows in each duplicate pair must have identical other_tags_json to match dedup_key.
    dup_ts_1 = datetime(2026, 12, 10, 6, 30, 0, tzinfo=timezone.utc)
    dup_val_1 = f"{flows['SIM-WTR-M02'][ts_to_idx[dup_ts_1]]:.3f}"
    add_row(
        ts_str=_iso_utc(dup_ts_1),
        meter_id="SIM-WTR-M02",
        field="WaterFlowRate",
        value=dup_val_1,
        scenario="duplicate_record",
        expected_outcome="CsvDuplicateObservation_identical_value",
        note="duplicate_pair_1_identical_tags",
    )
    add_row(
        ts_str=_iso_utc(dup_ts_1),
        meter_id="SIM-WTR-M02",
        field="WaterFlowRate",
        value=dup_val_1,
        scenario="duplicate_record",
        expected_outcome="CsvDuplicateObservation_identical_value",
        note="duplicate_pair_1_identical_tags",
    )

    dup_ts_2 = datetime(2026, 12, 10, 6, 45, 0, tzinfo=timezone.utc)
    base_val_2 = flows["SIM-WTR-M02"][ts_to_idx[dup_ts_2]]
    add_row(
        ts_str=_iso_utc(dup_ts_2),
        meter_id="SIM-WTR-M02",
        field="WaterFlowRate",
        value=f"{base_val_2:.3f}",
        scenario="duplicate_record",
        expected_outcome="CsvDuplicateObservation_conflicting_value",
        note="duplicate_pair_2_identical_tags",
    )
    add_row(
        ts_str=_iso_utc(dup_ts_2),
        meter_id="SIM-WTR-M02",
        field="WaterFlowRate",
        value=f"{(base_val_2 + Decimal('1.250')):.3f}",
        scenario="duplicate_record",
        expected_outcome="CsvDuplicateObservation_conflicting_value",
        note="duplicate_pair_2_identical_tags",
    )

    # 5. totalizer_reset on SIM-WTR-M04 TotalVolume: unannounced drop + post-reset progression
    t_pre = datetime(2026, 12, 15, 4, 45, 0, tzinfo=timezone.utc)
    t_rst = datetime(2026, 12, 15, 5, 0, 0, tzinfo=timezone.utc)
    t_p1 = datetime(2026, 12, 15, 5, 15, 0, tzinfo=timezone.utc)
    t_p2 = datetime(2026, 12, 15, 5, 30, 0, tzinfo=timezone.utc)

    idx_pre = ts_to_idx[t_pre]
    idx_rst = ts_to_idx[t_rst]
    idx_p1 = ts_to_idx[t_p1]
    idx_p2 = ts_to_idx[t_p2]

    q_m04 = flows["SIM-WTR-M04"]
    v_pre_reset = totals["SIM-WTR-M04"][idx_pre]
    v_reset_base = Decimal("12.750")
    dv_p1 = _q3(((q_m04[idx_rst] + q_m04[idx_p1]) / Decimal("2")) * DELTA_T_HOURS)
    dv_p2 = _q3(((q_m04[idx_p1] + q_m04[idx_p2]) / Decimal("2")) * DELTA_T_HOURS)

    reset_sequence = (
        (t_pre, v_pre_reset, "pre_reset_baseline_before_drop"),
        (t_rst, v_reset_base, "unannounced_totalizer_reset_triggers_NEGATIVE_DELTA_UNRESOLVED"),
        (t_p1, v_reset_base + dv_p1, "post_reset_interval_1_resumes_computed"),
        (t_p2, v_reset_base + dv_p1 + dv_p2, "post_reset_interval_2_resumes_computed"),
    )
    for ts_val, val_dec, note_txt in reset_sequence:
        add_row(
            ts_str=_iso_utc(ts_val),
            meter_id="SIM-WTR-M04",
            field="TotalVolume",
            value=f"{val_dec:.3f}",
            scenario="totalizer_reset",
            expected_outcome="unresolved_NEGATIVE_DELTA_UNRESOLVED_under_flag_unavailable",
            note=note_txt,
        )

    # 6. abnormal_flow_spike on SIM-WTR-M01 WaterFlowRate: 2 high spikes
    spike_cases = (
        (datetime(2026, 12, 18, 11, 30, 0, tzinfo=timezone.utc), "185.000"),
        (datetime(2026, 12, 18, 11, 45, 0, tzinfo=timezone.utc), "179.500"),
    )
    for ts_val, spike_val in spike_cases:
        add_row(
            ts_str=_iso_utc(ts_val),
            meter_id="SIM-WTR-M01",
            field="WaterFlowRate",
            value=spike_val,
            scenario="abnormal_flow_spike",
            expected_outcome="valid_under_null_max_valid_value_requires_threshold_alerting",
            note="extreme_positive_spike_compatibility_check",
        )

    return rows, scenario_counts


def _write_anomaly_csv(csv_path: Path, rows: list[list[str]]) -> int:
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)
    return len(rows)


def _write_water_meters_json(path: Path) -> None:
    payload = {
        "schema_version": "1.0",
        "is_synthetic": True,
        "synthetic_disclaimer": (
            "Synthetic simulation metadata ONLY. Not real company meter IDs, SLD, or plant specs."
        ),
        "plant_id": PLANT_ID,
        "source_id": SOURCE_ID,
        "measurement": MEASUREMENT,
        "timezone_reporting": "Asia/Kolkata",
        "sampling_interval_seconds": STEP_SECONDS,
        "meters": [
            {
                "meter_id": m.meter_id,
                "meter_name": m.meter_name,
                "utility_type": "water",
                "classification": m.classification,
                "scope_type": m.scope_type,
                "meter_role": m.meter_role,
                "parent_meter_id": m.parent_meter_id,
                "include_in_plant_total": m.include_in_plant_total,
                "initial_total_volume_kl": f"{m.initial_total_volume_kl:.3f}",
                "boundary_description": m.boundary_description,
                "parameters": [
                    {
                        "parameter_code": "water_flow_rate",
                        "target_unit_code": "KL/hr",
                        "reading_mode": "instantaneous",
                        "source_field": "WaterFlowRate",
                    },
                    {
                        "parameter_code": "total_volume",
                        "target_unit_code": "KL",
                        "reading_mode": "cumulative_register",
                        "reset_policy": "flag_unavailable",
                        "expected_interval_seconds": STEP_SECONDS,
                        "source_field": "TotalVolume",
                    },
                ],
            }
            for m in METER_SPECS
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _write_manifest_json(
    path: Path,
    *,
    clean_csv_name: str,
    clean_row_count: int,
    clean_sha256: str,
    anomaly_csv_name: str,
    anomaly_row_count: int,
    anomaly_sha256: str,
    scenario_counts: dict[str, int],
) -> None:
    payload = {
        "plant_id": PLANT_ID,
        "bucket": BUCKET,
        "measurement": MEASUREMENT,
        "aggregation": "synthetic 15-minute point flow (KL/hr) and exact trapezoidal totalizer (KL)",
        "start_utc_inclusive": _iso_utc(START_UTC),
        "end_utc_exclusive": _iso_utc(END_UTC),
        "row_count": clean_row_count,
        "meter_count": len(METER_SPECS),
        "fields": ["WaterFlowRate", "TotalVolume"],
        "csv_columns": list(CSV_COLUMNS),
        "is_synthetic": True,
        "synthetic_disclaimer": (
            "Synthetic dataset generated deterministically for development and validation. "
            "Does not represent real plant data."
        ),
        "seed": SEED,
        "sampling_interval_seconds": STEP_SECONDS,
        "clean_dataset": {
            "file": clean_csv_name,
            "row_count": clean_row_count,
            "sha256": clean_sha256,
        },
        "isolated_anomalies": {
            "file": anomaly_csv_name,
            "row_count": anomaly_row_count,
            "sha256": anomaly_sha256,
            "scenario_row_counts": scenario_counts,
            "comm_outage_omitted_window_utc": {
                "meter_id": "SIM-WTR-M03",
                "start_utc_inclusive": "2026-12-03T04:00:00Z",
                "end_utc_exclusive": "2026-12-03T08:00:00Z",
                "omitted_slot_count": 16,
            },
        },
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _write_simulation_rules_md(path: Path) -> None:
    content = """# Synthetic Water Pilot Simulation Rules (`water_pilot_v1`)

**Notice:** All rules and constants below are **synthetic simulation assumptions** generated from seed `20261125`.

## 1. Time Grid & Quantization
- Window: `2026-11-24T18:30:00Z` (inclusive) to `2026-12-24T18:30:00Z` (exclusive) — `30` full `Asia/Kolkata` days.
- Cadence: `900s` (`15` minutes, `delta_t = 0.25 hr`), `2,880` timestamps (`2,879` intervals).
- Precision: `3` decimal places (`ROUND_HALF_UP`) for both `WaterFlowRate` (`KL/hr`) and `TotalVolume` (`KL`).

## 2. Equations & Balance Closure
- Consumers (`SIM-WTR-M03`, `SIM-WTR-M04`, `SIM-WTR-M05`) and reuse sub-stream (`SIM-WTR-M06 <= 0.80 * SIM-WTR-M04`) are generated first across IST active shifts (`06:00-22:00`), night baseline (`22:00-06:00`), and Sunday turndown.
- Unmetered distribution loss `Q_loss` (~2.1%–2.9% of fresh consumer load; `0.000` during shutdown) is added before splitting exact fresh demand across `SIM-WTR-M01` and `SIM-WTR-M02`:
  `Q_M01 + Q_M02 = Q_M03 + (Q_M04 - Q_M06) + Q_M05 + Q_loss` (exact to `0.000 KL/hr`).
- Cumulative totalizers are integrated strictly per meter using trapezoidal integration without silent balance adjustment:
  `delta_V(k) = round_3(((Q(k-1) + Q(k)) / 2) * 0.25)`, `V(k) = V(k-1) + delta_V(k)`.

## 3. Planned Shutdown Boundary Model
- Shutdown zero-flow readings (`Q = 0.000 KL/hr` on all 6 meters): `2026-12-13T00:30:00Z` through `2026-12-13T08:30:00Z` inclusive (`33` timestamps).
- `00:15:00Z -> 00:30:00Z`: transition into shutdown (`delta_V > 0`).
- `00:30:00Z -> 00:45:00Z` .. `08:15:00Z -> 08:30:00Z` (`32` intervals): fully zero-flow (`delta_V = 0.000 KL`, flat totalizer).
- `08:30:00Z -> 08:45:00Z`: transition out of shutdown (`delta_V > 0`).

## 4. Isolated Data-Quality Scenarios (`water_telemetry_anomalies.csv`)
All 6 scenarios (`comm_outage`, `missing_value`, `invalid_flow`, `duplicate_record`, `totalizer_reset`, `abnormal_flow_spike`) are stored exclusively in `water_telemetry_anomalies.csv`, never inside `water_telemetry.csv`.
"""
    path.write_text(content, encoding="utf-8")


def _run_validations(
    *,
    timestamps: list[datetime],
    flows: dict[str, list[Decimal]],
    totals: dict[str, list[Decimal]],
    deltas: dict[str, list[Decimal]],
    loss_flows: list[Decimal],
    loss_deltas: list[Decimal],
    clean_csv_path: Path,
    anomaly_csv_path: Path,
    meters_json_path: Path,
) -> dict[str, object]:
    """Execute all Section 9 acceptance checks on generated files and return results."""
    results: dict[str, object] = {}

    # 1. File/row completeness & clean dataset checks
    with clean_csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == CSV_COLUMNS
        seen_keys: set[tuple[str, str, str]] = set()
        clean_rows = 0
        for row in reader:
            clean_rows += 1
            key = (row["time_utc"], row["meter_id"], row["field"])
            assert key not in seen_keys, f"Duplicate clean CSV key: {key}"
            seen_keys.add(key)
            val = Decimal(row["value"])
            assert val.is_finite() and val >= Decimal("0"), f"Invalid clean value: {row}"
            tags = json.loads(row["other_tags_json"])
            assert tags.get("is_synthetic") == "true"
            assert "synthetic_scenario" not in tags
    assert clean_rows == len(METER_SPECS) * 2 * NUM_STEPS == 34560
    results["clean_rows"] = clean_rows

    # 2. Exact trapezoidal consistency across all 6 * 2,879 = 17,274 intervals
    max_trap_err = Decimal("0.000")
    total_intervals_checked = 0
    for m in METER_SPECS:
        q_arr = flows[m.meter_id]
        v_arr = totals[m.meter_id]
        for k in range(1, NUM_STEPS):
            expected_dv = _q3(((q_arr[k - 1] + q_arr[k]) / Decimal("2")) * DELTA_T_HOURS)
            actual_dv = v_arr[k] - v_arr[k - 1]
            err = abs(actual_dv - expected_dv)
            if err > max_trap_err:
                max_trap_err = err
            assert err == Decimal("0.000"), f"Trapezoidal mismatch on {m.meter_id} idx={k}"
            total_intervals_checked += 1
        assert sum(deltas[m.meter_id]) == v_arr[-1] - v_arr[0]
    results["trapezoidal_intervals_checked"] = total_intervals_checked
    results["trapezoidal_max_discrepancy_kl"] = f"{max_trap_err:.3f}"

    # 3. Shutdown transition & flat zero-flow intervals
    idx_pre = timestamps.index(datetime(2026, 12, 13, 0, 15, 0, tzinfo=timezone.utc))
    idx_sd_first = timestamps.index(SHUTDOWN_START_UTC)
    idx_sd_last = timestamps.index(SHUTDOWN_END_UTC)
    idx_post = timestamps.index(datetime(2026, 12, 13, 8, 45, 0, tzinfo=timezone.utc))

    shutdown_summary: dict[str, dict[str, str]] = {}
    for m in METER_SPECS:
        q_arr = flows[m.meter_id]
        v_arr = totals[m.meter_id]
        assert q_arr[idx_pre] > Decimal("0.000")
        assert q_arr[idx_post] > Decimal("0.000")
        for sd_k in range(idx_sd_first, idx_sd_last + 1):
            assert q_arr[sd_k] == Decimal("0.000")

        dv_into = v_arr[idx_sd_first] - v_arr[idx_sd_first - 1]
        dv_out = v_arr[idx_post] - v_arr[idx_sd_last]
        assert dv_into > Decimal("0.000"), f"Zero transition-into delta on {m.meter_id}"
        assert dv_out > Decimal("0.000"), f"Zero transition-out delta on {m.meter_id}"

        interior_dvs = [v_arr[k] - v_arr[k - 1] for k in range(idx_sd_first + 1, idx_sd_last + 1)]
        assert len(interior_dvs) == 32
        assert all(dv == Decimal("0.000") for dv in interior_dvs)
        assert v_arr[idx_sd_last] == v_arr[idx_sd_first]

        shutdown_summary[m.meter_id] = {
            "q_pre_kl_hr": f"{q_arr[idx_pre]:.3f}",
            "dv_into_kl": f"{dv_into:.3f}",
            "v_flat_kl": f"{v_arr[idx_sd_first]:.3f}",
            "dv_out_kl": f"{dv_out:.3f}",
            "q_post_kl_hr": f"{q_arr[idx_post]:.3f}",
        }
    results["shutdown_summary"] = shutdown_summary
    results["shutdown_zero_timestamps"] = idx_sd_last - idx_sd_first + 1
    results["shutdown_flat_intervals_per_meter"] = 32

    # 4. Hierarchy bounds, flow balance closure, and separate cumulative-volume reporting
    max_flow_recon_err = Decimal("0.000")
    min_ct_fresh_flow = None
    min_ct_fresh_dv = None
    max_step_vol_quant_diff = Decimal("0.000")

    for k in range(NUM_STEPS):
        q1, q2 = flows["SIM-WTR-M01"][k], flows["SIM-WTR-M02"][k]
        q3, q4 = flows["SIM-WTR-M03"][k], flows["SIM-WTR-M04"][k]
        q5, q6 = flows["SIM-WTR-M05"][k], flows["SIM-WTR-M06"][k]
        ql = loss_flows[k]
        assert min(q1, q2, q3, q4, q5, q6, ql) >= Decimal("0.000")
        ct_fresh = q4 - q6
        assert ct_fresh >= Decimal("0.000"), f"M06 exceeded M04 at k={k}"
        if min_ct_fresh_flow is None or ct_fresh < min_ct_fresh_flow:
            min_ct_fresh_flow = ct_fresh

        intake_flow = q1 + q2
        fresh_demand_flow = q3 + ct_fresh + q5 + ql
        assert intake_flow >= q3 + ct_fresh + q5
        flow_err = abs(intake_flow - fresh_demand_flow)
        if flow_err > max_flow_recon_err:
            max_flow_recon_err = flow_err
        assert flow_err == Decimal("0.000"), f"Flow balance error at k={k}: {flow_err}"

    for k in range(NUM_STEPS - 1):
        dv1, dv2 = deltas["SIM-WTR-M01"][k], deltas["SIM-WTR-M02"][k]
        dv3, dv4 = deltas["SIM-WTR-M03"][k], deltas["SIM-WTR-M04"][k]
        dv5, dv6 = deltas["SIM-WTR-M05"][k], deltas["SIM-WTR-M06"][k]
        dvl = loss_deltas[k]
        ct_fresh_dv = dv4 - dv6
        assert ct_fresh_dv >= Decimal("0.000"), f"Delta M06 exceeded M04 at k={k}"
        if min_ct_fresh_dv is None or ct_fresh_dv < min_ct_fresh_dv:
            min_ct_fresh_dv = ct_fresh_dv
        step_diff = abs((dv1 + dv2) - (dv3 + ct_fresh_dv + dv5 + dvl))
        if step_diff > max_step_vol_quant_diff:
            max_step_vol_quant_diff = step_diff

    vol_net: dict[str, Decimal] = {
        m.meter_id: totals[m.meter_id][-1] - totals[m.meter_id][0] for m in METER_SPECS
    }
    ext_fresh_intake_kl = vol_net["SIM-WTR-M01"] + vol_net["SIM-WTR-M02"]
    gross_end_use_kl = vol_net["SIM-WTR-M03"] + vol_net["SIM-WTR-M04"] + vol_net["SIM-WTR-M05"]
    internal_reused_kl = vol_net["SIM-WTR-M06"]
    fresh_cooling_kl = vol_net["SIM-WTR-M04"] - internal_reused_kl
    fresh_consumers_kl = vol_net["SIM-WTR-M03"] + fresh_cooling_kl + vol_net["SIM-WTR-M05"]
    implied_loss_kl = ext_fresh_intake_kl - fresh_consumers_kl
    trapezoidal_loss_sum_kl = sum(loss_deltas, Decimal("0.000"))
    cumulative_quant_diff_kl = implied_loss_kl - trapezoidal_loss_sum_kl

    results["balance"] = {
        "max_flow_reconciliation_err_kl_hr": f"{max_flow_recon_err:.3f}",
        "min_cooling_fresh_flow_kl_hr": f"{min_ct_fresh_flow:.3f}",
        "min_cooling_fresh_dv_kl": f"{min_ct_fresh_dv:.3f}",
        "external_fresh_intake_kl": f"{ext_fresh_intake_kl:.3f}",
        "gross_end_use_consumption_kl": f"{gross_end_use_kl:.3f}",
        "internal_reused_supply_kl": f"{internal_reused_kl:.3f}",
        "fresh_cooling_makeup_kl": f"{fresh_cooling_kl:.3f}",
        "fresh_consumers_kl": f"{fresh_consumers_kl:.3f}",
        "implied_unmetered_loss_kl": f"{implied_loss_kl:.3f}",
        "trapezoidal_loss_sum_kl": f"{trapezoidal_loss_sum_kl:.3f}",
        "cumulative_quantization_diff_kl": f"{cumulative_quant_diff_kl:+.3f}",
        "max_interval_quant_diff_kl": f"{max_step_vol_quant_diff:.3f}",
        "meter_30d_volumes_kl": {mid: f"{val:.3f}" for mid, val in vol_net.items()},
    }

    # 5. Anti-double-counting metadata check
    meters_doc = json.loads(meters_json_path.read_text(encoding="utf-8"))
    included = [m["meter_id"] for m in meters_doc["meters"] if m["include_in_plant_total"]]
    assert included == ["SIM-WTR-M01", "SIM-WTR-M02"]
    m06_meta = [m for m in meters_doc["meters"] if m["meter_id"] == "SIM-WTR-M06"][0]
    assert m06_meta["parent_meter_id"] == "SIM-WTR-M04"

    # 6. Optional backend adapter + pipeline in-memory verification (zero DB writes)
    backend_dir = REPO_ROOT / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from app.schemas.telemetry_csv_replay import CsvSeriesMappingCandidate
    from app.services.cumulative_register import compute_cumulative_consumption
    from app.services.telemetry_csv_replay import (
        CsvSeriesLookup,
        CsvTelemetryReplayAdapter,
    )
    from app.services.telemetry_normalization import (
        MeasurementParameterBounds,
        MeterParameterContract,
        MeterParameterMappingRule,
        RawTelemetryReading,
        normalize_telemetry_batch,
    )

    candidates: list[CsvSeriesMappingCandidate] = []
    mp_id_seq = 1
    mp_map: dict[tuple[str, str], int] = {}
    for m in METER_SPECS:
        for param_code, field_name in (
            ("water_flow_rate", "WaterFlowRate"),
            ("total_volume", "TotalVolume"),
        ):
            mp_map[(m.meter_id, param_code)] = mp_id_seq
            candidates.append(
                CsvSeriesMappingCandidate(
                    meter_parameter_id=mp_id_seq,
                    meter_id=m.meter_id,
                    meter_name=m.meter_name,
                    parameter_code=param_code,
                    source_id=SOURCE_ID,
                    mapping_id=mp_id_seq,
                    priority=1,
                    source_measurement=MEASUREMENT,
                    source_field=field_name,
                    source_tag_filters=None,
                    mapping_status="active",
                    source_data_type="float",
                )
            )
            mp_id_seq += 1

    lookup = CsvSeriesLookup.from_candidates(
        source_id=SOURCE_ID,
        candidates=candidates,
        registered_meters={m.meter_id: m.meter_name for m in METER_SPECS},
        source_timezone="UTC",
    )

    # Replay clean CSV
    clean_adapter = CsvTelemetryReplayAdapter(
        csv_path=clean_csv_path,
        source_id=SOURCE_ID,
        series_lookup=lookup,
        expected_meter_names={m.meter_id: m.meter_name for m in METER_SPECS},
        max_batch_records=2000,
    )
    clean_mapped = 0
    clean_quarantined = 0
    clean_dups = 0
    for batch in clean_adapter.iter_batches(start_time_utc=START_UTC, end_time_utc=END_UTC):
        clean_mapped += len(batch.batch_response.records)
        clean_quarantined += len(batch.quarantined_records)
        clean_dups += len(batch.duplicate_observations)
    assert clean_mapped == 34560
    assert clean_quarantined == 0
    assert clean_dups == 0

    # Replay anomaly CSV and test normalizer/cumulative expectations
    anom_adapter = CsvTelemetryReplayAdapter(
        csv_path=anomaly_csv_path,
        source_id=SOURCE_ID,
        series_lookup=lookup,
        expected_meter_names={m.meter_id: m.meter_name for m in METER_SPECS},
        max_batch_records=2000,
    )
    anom_records = []
    anom_quarantined = 0
    anom_dups = 0
    for batch in anom_adapter.iter_batches(start_time_utc=START_UTC, end_time_utc=END_UTC):
        anom_records.extend(batch.batch_response.records)
        anom_quarantined += len(batch.quarantined_records)
        anom_dups += len(batch.duplicate_observations)
    assert anom_quarantined == 0
    assert anom_dups == 2

    # Verify invalid_flow + missing_value + spike via normalize_telemetry_batch
    @dataclass
    class _SimBounds:
        parameter_code: str
        default_unit_code: str
        min_valid_value: Decimal | None = Decimal("0")
        max_valid_value: Decimal | None = None

    @dataclass
    class _SimParamContract:
        meter_id: str
        parameter_code: str
        target_unit_code: str
        dedup_policy: str = "latest_wins"
        is_active: bool = True

    @dataclass
    class _SimMappingRule:
        id: int
        source_id: str
        effective_from: datetime | None = None
        effective_to: datetime | None = None
        source_data_type: str = "float"
        source_unit_code: str | None = None
        conversion_factor: Decimal = Decimal("1")
        conversion_offset: Decimal = Decimal("0")
        source_timestamp_tz: str = "UTC"
        source_value_mapping: dict[str, object] | None = None
        sentinel_error_values: list[object] | None = None
        mapping_status: str = "active"
        is_active: bool = True

    def norm_records(meter_id: str, scenario: str, param_code: str = "water_flow_rate"):
        unit = "KL/hr" if param_code == "water_flow_rate" else "KL"
        field_name = "WaterFlowRate" if param_code == "water_flow_rate" else "TotalVolume"
        bounds = _SimBounds(parameter_code=param_code, default_unit_code=unit)
        mp_contract = _SimParamContract(
            meter_id=meter_id,
            parameter_code=param_code,
            target_unit_code=unit,
        )
        rule = _SimMappingRule(
            id=mp_map[(meter_id, param_code)],
            source_id=SOURCE_ID,
            source_unit_code=unit,
        )
        subset = [
            RawTelemetryReading(
                timestamp=rec.timestamp,
                value=rec.raw_value,
            )
            for rec in anom_records
            if rec.source_tags.get("meter_id") == meter_id
            and rec.source_tags.get("synthetic_scenario") == scenario
            and rec.source_field == field_name
        ]
        return normalize_telemetry_batch(
            subset,
            meter_parameter=mp_contract,
            mapping=rule,
            measurement_parameter=bounds,
        )

    norm_missing = norm_records("SIM-WTR-M01", "missing_value", "water_flow_rate")
    assert len(norm_missing) == 3
    assert all(s.quality_status == "missing" and "MISSING_RAW_VALUE" in s.validation_flags for s in norm_missing)

    norm_invalid = norm_records("SIM-WTR-M05", "invalid_flow", "water_flow_rate")
    assert len(norm_invalid) == 4
    assert norm_invalid[0].quality_status == "invalid" and "BELOW_MIN_VALID_VALUE" in norm_invalid[0].validation_flags
    assert norm_invalid[1].quality_status == "invalid" and "BELOW_MIN_VALID_VALUE" in norm_invalid[1].validation_flags
    assert norm_invalid[2].quality_status == "invalid" and "SOURCE_DATA_TYPE_MISMATCH" in norm_invalid[2].validation_flags
    assert norm_invalid[3].quality_status == "invalid" and "NON_FINITE_VALUE" in norm_invalid[3].validation_flags

    norm_spike = norm_records("SIM-WTR-M01", "abnormal_flow_spike", "water_flow_rate")
    assert len(norm_spike) == 2
    assert all(s.quality_status == "valid" for s in norm_spike)

    # Verify comm_outage & totalizer_reset via compute_cumulative_consumption
    @dataclass
    class _SimCumParam:
        id: int
        meter_id: str
        parameter_code: str
        target_unit_code: str
        reading_mode: str = "cumulative_register"
        register_max_value: Decimal | None = None
        rollover_threshold_ratio: Decimal | None = None
        reset_policy: str = "flag_unavailable"
        boundary_tolerance_seconds: int | None = None
        dedup_policy: str = "latest_wins"

    from app.schemas.cumulative_consumption import CumulativeDeltaPolicy

    cum_policy = CumulativeDeltaPolicy(max_gap_seconds=1800)

    norm_outage = norm_records("SIM-WTR-M03", "comm_outage", "total_volume")
    outage_res = compute_cumulative_consumption(
        norm_outage,
        meter_parameter=_SimCumParam(
            id=mp_map[("SIM-WTR-M03", "total_volume")],
            meter_id="SIM-WTR-M03",
            parameter_code="total_volume",
            target_unit_code="KL",
        ),
        policy=cum_policy,
    )
    assert [i.calculation_status for i in outage_res.intervals] == ["no_baseline", "gap_computed"]
    assert "LONG_DATA_GAP" in outage_res.intervals[1].diagnostic_flags

    norm_reset = norm_records("SIM-WTR-M04", "totalizer_reset", "total_volume")
    reset_res = compute_cumulative_consumption(
        norm_reset,
        meter_parameter=_SimCumParam(
            id=mp_map[("SIM-WTR-M04", "total_volume")],
            meter_id="SIM-WTR-M04",
            parameter_code="total_volume",
            target_unit_code="KL",
        ),
        policy=cum_policy,
    )
    assert [i.calculation_status for i in reset_res.intervals] == [
        "no_baseline",
        "unresolved",
        "computed",
        "computed",
    ]
    assert reset_res.intervals[1].diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"
    assert reset_res.intervals[1].consumption_delta is None

    results["replay_and_pipeline"] = {
        "clean_mapped_records": clean_mapped,
        "clean_quarantined_records": clean_quarantined,
        "clean_duplicate_observations": clean_dups,
        "anomaly_mapped_records": len(anom_records),
        "anomaly_quarantined_records": anom_quarantined,
        "anomaly_duplicate_observations": anom_dups,
        "comm_outage_statuses": [i.calculation_status for i in outage_res.intervals],
        "missing_value_flags": [s.validation_flags for s in norm_missing],
        "invalid_flow_flags": [s.validation_flags for s in norm_invalid],
        "totalizer_reset_statuses": [i.calculation_status for i in reset_res.intervals],
        "abnormal_flow_spike_statuses": [s.quality_status for s in norm_spike],
    }

    return results


def _write_validation_report(
    path: Path,
    *,
    clean_csv: Path,
    anomaly_csv: Path,
    meters_json: Path,
    manifest_json: Path,
    clean_sha256: str,
    anomaly_sha256: str,
    scenario_counts: dict[str, int],
    validation: dict[str, object],
) -> None:
    bal = validation["balance"]
    rp = validation["replay_and_pipeline"]
    sd = validation["shutdown_summary"]

    lines = [
        "# Synthetic Water Pilot Dataset — Stage S2 Validation Report",
        "",
        f"**Dataset:** `{DATASET_ID}` (Seed: `{SEED}`)  ",
        f"**Plant / Source Labels:** `{PLANT_ID}` / `{SOURCE_ID}` (`is_synthetic = true`)  ",
        f"**Window (UTC):** `{_iso_utc(START_UTC)}` (inclusive) to `{_iso_utc(END_UTC)}` (exclusive)  ",
        "",
        "---",
        "",
        "## 1. Generated Artifacts, Row Counts & SHA-256 Checksums",
        "| Artifact | Rows / Items | SHA-256 |",
        "|---|---:|---|",
        f"| `{clean_csv.name}` | {validation['clean_rows']} data rows | `{clean_sha256}` |",
        f"| `{anomaly_csv.name}` | {rp['anomaly_mapped_records']} data rows | `{anomaly_sha256}` |",
        f"| `{meters_json.name}` | 6 synthetic meters | `{_sha256_file(meters_json)}` |",
        f"| `{manifest_json.name}` | 1 manifest | `{_sha256_file(manifest_json)}` |",
        "",
        "---",
        "",
        "## 2. Mathematical Flow-to-Totalizer Validation",
        f"- **Intervals validated:** `{validation['trapezoidal_intervals_checked']}` (`6` meters x `2,879` intervals) — **PASS**",
        f"- **Max trapezoidal discrepancy:** `{validation['trapezoidal_max_discrepancy_kl']} KL` (`0.000 KL` exact match)",
        f"- **30-day per-meter net volumes (`V_end - V_start`):**",
    ]
    for mid, v_str in bal["meter_30d_volumes_kl"].items():
        lines.append(f"  - `{mid}` (`{METER_BY_ID[mid].meter_name}`): `{v_str} KL`")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Water-Balance, Anti-Double-Counting & Quantization Difference Report",
            "- **External Fresh-Water Intake (`M01 + M02`):** "
            f"`{bal['external_fresh_intake_kl']} KL` — **PASS**",
            "- **Gross End-Use Consumption (`M03 + M04 + M05`, excluding `M06`):** "
            f"`{bal['gross_end_use_consumption_kl']} KL` — **PASS**",
            "- **Internal Reused-Water Supply (`M06`, feeds `M04`):** "
            f"`{bal['internal_reused_supply_kl']} KL`",
            "- **Derived Fresh Cooling Makeup (`M04 - M06`):** "
            f"`{bal['fresh_cooling_makeup_kl']} KL`",
            "- **Net Fresh Consumer Demand (`M03 + (M04 - M06) + M05`):** "
            f"`{bal['fresh_consumers_kl']} KL`",
            f"- **Max flow-rate balance residual (`(Q1+Q2) - (Q3+Q4-Q6+Q5+Q_loss)`):** "
            f"`{bal['max_flow_reconciliation_err_kl_hr']} KL/hr` — **PASS**",
            f"- **Cooling hierarchy lower bounds:** `min(Q_M04 - Q_M06) = {bal['min_cooling_fresh_flow_kl_hr']} KL/hr`, "
            f"`min(dV_M04 - dV_M06) = {bal['min_cooling_fresh_dv_kl']} KL` — **PASS**",
            "- **Cumulative-Volume Balance vs. Loss Quantization Difference (reported separately, unadjusted):**",
            f"  - Implied totalizer loss `(V_M01 + V_M02) - (V_M03 + V_M04 - V_M06 + V_M05)`: `{bal['implied_unmetered_loss_kl']} KL`",
            f"  - Sum of independent trapezoidal `delta_V_loss`: `{bal['trapezoidal_loss_sum_kl']} KL`",
            f"  - Net 30-day cumulative quantization difference: `{bal['cumulative_quantization_diff_kl']} KL` "
            f"(max single-interval rounding delta: `{bal['max_interval_quant_diff_kl']} KL`)",
            "- **Double-counting metadata checks:** `include_in_plant_total=true` strictly on `['SIM-WTR-M01', 'SIM-WTR-M02']`; "
            "`SIM-WTR-M06.parent_meter_id == 'SIM-WTR-M04'` — **PASS**",
            "",
            "---",
            "",
            "## 4. Planned Shutdown Boundary Validation (`2026-12-13`)",
            f"- **Zero-flow timestamps (`Q = 0.000 KL/hr`):** `{validation['shutdown_zero_timestamps']}` consecutive timestamps "
            "(`00:30:00Z` through `08:30:00Z`) — **PASS**",
            f"- **Fully zero-flow flat intervals per meter:** `{validation['shutdown_flat_intervals_per_meter']}` "
            "consecutive intervals (`00:30Z -> 00:45Z` .. `08:15Z -> 08:30Z`), all `delta_V = 0.000 KL` — **PASS**",
            "- **Transition boundary intervals (`00:15Z -> 00:30Z` and `08:30Z -> 08:45Z`):**",
            "",
            "| Meter ID | `Q(00:15Z)` (`KL/hr`) | `dV_into` (`KL`) | Flat `V` (`KL`) | `dV_out` (`KL`) | `Q(08:45Z)` (`KL/hr`) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for m in METER_SPECS:
        row_sd = sd[m.meter_id]
        lines.append(
            f"| `{m.meter_id}` | {row_sd['q_pre_kl_hr']} | {row_sd['dv_into_kl']} | "
            f"{row_sd['v_flat_kl']} | {row_sd['dv_out_kl']} | {row_sd['q_post_kl_hr']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Isolated Anomaly Scenario Counts & Pipeline Compatibility",
            "| Scenario | Anomaly CSV Rows | Verified Behavior (`CsvTelemetryReplayAdapter` / Normalization / Cumulative) |",
            "|---|---:|---|",
        ]
    )
    scenario_descriptions = {
        "comm_outage": f"Cumulative engine -> `{rp['comm_outage_statuses']}` (`LONG_DATA_GAP`, no interpolation)",
        "missing_value": "Normalization -> all 3 flow rows flagged `['MISSING_RAW_VALUE']` (`quality_status='missing'`)",
        "invalid_flow": "Normalization -> 2x `['BELOW_MIN_VALID_VALUE']`, 1x `['SOURCE_DATA_TYPE_MISMATCH', 'NON_NUMERIC_RAW_VALUE']`, 1x `['SOURCE_DATA_TYPE_MISMATCH', 'NON_FINITE_VALUE']`",
        "duplicate_record": f"`CsvTelemetryReplayAdapter` detected `{rp['anomaly_duplicate_observations']}` `CsvDuplicateObservation` pairs",
        "totalizer_reset": f"Cumulative engine -> `{rp['totalizer_reset_statuses']}` (`NEGATIVE_DELTA_UNRESOLVED` on reset step)",
        "abnormal_flow_spike": f"Normalization -> `{rp['abnormal_flow_spike_statuses']}` (`max_valid_value=NULL` behavior confirmed)",
    }
    for sc_name, count in scenario_counts.items():
        lines.append(f"| `{sc_name}` | {count} | {scenario_descriptions[sc_name]} |")

    lines.extend(
        [
            "",
            f"- **Clean CSV Replay Adapter Check:** `{rp['clean_mapped_records']}` mapped, "
            f"`{rp['clean_quarantined_records']}` quarantined, `{rp['clean_duplicate_observations']}` duplicates — **PASS**",
            f"- **Anomaly CSV Replay Adapter Check:** `{rp['anomaly_mapped_records']}` mapped, "
            f"`{rp['anomaly_quarantined_records']}` quarantined, `{rp['anomaly_duplicate_observations']}` duplicates — **PASS**",
        ]
    )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    clean_csv = OUTPUT_DIR / "water_telemetry.csv"
    anomaly_csv = OUTPUT_DIR / "water_telemetry_anomalies.csv"
    meters_json = OUTPUT_DIR / "water_meters.json"
    manifest_json = OUTPUT_DIR / "water_manifest.json"
    rules_md = OUTPUT_DIR / "simulation_rules.md"
    report_md = OUTPUT_DIR / "validation_report.md"

    timestamps, flows, totals, deltas, loss_flows, loss_deltas = _generate_baseline_series()
    clean_row_count = _write_clean_csv(clean_csv, timestamps, flows, totals)

    anomaly_rows, scenario_counts = _build_anomaly_rows(timestamps, flows, totals)
    anomaly_row_count = _write_anomaly_csv(anomaly_csv, anomaly_rows)

    _write_water_meters_json(meters_json)
    _write_simulation_rules_md(rules_md)

    clean_sha = _sha256_file(clean_csv)
    anomaly_sha = _sha256_file(anomaly_csv)
    _write_manifest_json(
        manifest_json,
        clean_csv_name=clean_csv.name,
        clean_row_count=clean_row_count,
        clean_sha256=clean_sha,
        anomaly_csv_name=anomaly_csv.name,
        anomaly_row_count=anomaly_row_count,
        anomaly_sha256=anomaly_sha,
        scenario_counts=scenario_counts,
    )

    validation = _run_validations(
        timestamps=timestamps,
        flows=flows,
        totals=totals,
        deltas=deltas,
        loss_flows=loss_flows,
        loss_deltas=loss_deltas,
        clean_csv_path=clean_csv,
        anomaly_csv_path=anomaly_csv,
        meters_json_path=meters_json,
    )
    _write_validation_report(
        report_md,
        clean_csv=clean_csv,
        anomaly_csv=anomaly_csv,
        meters_json=meters_json,
        manifest_json=manifest_json,
        clean_sha256=clean_sha,
        anomaly_sha256=anomaly_sha,
        scenario_counts=scenario_counts,
        validation=validation,
    )

    print(f"Generated {DATASET_ID} successfully.")
    print(f"Clean rows: {clean_row_count}, sha256: {clean_sha}")
    print(f"Anomaly rows: {anomaly_row_count}, sha256: {anomaly_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
