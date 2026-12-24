# Milestone 6 — Stage 1: Plant 2011 Electricity Parameter Expansion Audit and Engineering Validation

**Milestone:** Milestone 6 — Electricity Parameter Expansion (Stage 1: Historical Source Data Audit & Engineering Validation)  
**Mode:** Strictly Read-Only Audit (No DB writes, no schema/code changes, no ingestion persistence)  
**Dataset Audited:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z`  
**Target Database Verified:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)

---

## 1. Executive Summary

A read-only source and database audit was completed on the Plant 2011 historical telemetry export (`30,359` rows across `34` distinct `(meter_id, meter_name)` pairs and `25` UTC timestamps) and the `utility_dashboard_test` PostgreSQL baseline (`31` clean registered meters, `155` meter parameters/mappings, `3,320` persisted canonical samples).

### Summary Verdicts

| Candidate Parameter / Capability | CSV Field / Source | Target Unit | Recommendation | Key Finding / Blocking Condition |
|---|---|---|---|---|
| **Line Current** | `CurrentAVG` | `A` | **GO** | `664/664` clean observations; physically verified against `S / (sqrt(3) * V_LL)`; catalog parameter `current` (`A`) already exists. |
| **Phase-to-Neutral Voltage** | `VoltageP2NAVG` | `V` | **CONDITIONAL GO** | `664/664` clean observations; **two blockers**: (1) `uq_meter_parameters_meter_param` blocks mapping alongside `VoltageP2PAVG` under single `voltage` code; (2) **M22 (`Shade_Light`)** reports `150.41–160.92 V` (`25/25` timestamps) due to Y-phase sensing loss (`VoltageP2NY = 0.043–0.082 V`). |
| **Phase-to-Phase Voltage** | `VoltageP2PAVG` | `V` | **CONDITIONAL GO** | `664/664` clean observations; normal `390.77–424.26 V` (`V_P2P/V_P2N ≈ 1.732`) on 30 clean meters, but **M22 (`Shade_Light`)** collapses to `281.76–300.30 V` (`ratio ≈ 1.87`) from the same Y-phase voltage fault, plus same schema uniqueness collision with `voltage`. |
| **Cumulative Energy Consumption** | `EnergyConsumption` | `kWh` | **CONDITIONAL GO** | `664/664` clean observations, `0` negatives/resets across `633` transitions, cross-checked at `~1.0x` integrated `ActivePowerAVG` (`kWh` confirmed). Requires: (1) persistence implementation for `cumulative_register_intervals` (currently explicitly omitted by `telemetry_persistence.py`); (2) baseline/reset policy approval; (3) gap/partial-interval exclusion rules (`16` multi-hour gaps + `31` trailing `506s` slices); (4) M22 under-metering caveat. |
| **Peak Demand (`kW`)** | `ActivePowerAVG` (existing) | `kW` | **CONDITIONAL GO** (Per-Meter Snapshot Only) | Already ingested (`664/664` samples). Must be labeled as **Observed Hourly-Snapshot Peak Active Power** (last reading per UTC hour, NOT 15/30-min utility block demand or `kVA` `MDI`); tolerate `30` small negative rows (`M16, M29, M30`); withhold plant-total coincident peak until SLD hierarchy is confirmed. |
| **Peak Interval Consumption (`kWh`)** | `EnergyConsumption` (derived) | `kWh` | **NO-GO (until cumulative pipeline & interval gating are implemented)** | Cannot be queried from raw cumulative registers directly; requires persisted `cumulative_register_intervals` filtered strictly to standard contiguous intervals (`586` valid `3600s` intervals, excluding `16` `5h–10h` outage gaps and `31` `506s` trailing intervals) plus SLD exclusion (`include_in_plant_total=false`). |

---

## 2. Dataset & Database Baseline

### 2.1 Source Archive & Integrity Hashes

- **CSV file:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv`
  - SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`
  - Total rows: `30,359` across `7` columns (`time_utc`, `measurement`, `meter_id`, `meter_name`, `field`, `value`, `other_tags_json`)
- **Manifest JSON:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json`
  - SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`
  - Plant ID: `"2011"`, Bucket: `"NMPL_COMPLEX_EMS"`, Measurement: `"ENERGY_DATA/2011"`
  - Aggregation: `"last reading per field and tag set in each UTC hour"`
  - Window: `[2026-12-20T07:08:26Z, 2026-12-21T07:08:26Z)`
  - Manifest metadata declares `meter_count = 33`, `45` fields (`44` telemetry fields plus `value`)
- **Observed Timestamps (`25` distinct):** `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z` at `3600s` spacing, plus one trailing partial snapshot at `2026-12-21T07:08:26Z` (`506s` after `07:00:00Z`).
- **Observed `(meter_id, meter_name)` Pairs (`34` distinct):**
  - `31` clean Wave 1 meters (`2..30, 95, 98`): `664` meter-timestamp snapshots total (`15` meters with `25`, `2` meters with `21`, `5` meters with `19`, `8` meters with `17`, `1` meter with `16`).
  - `3` quarantined / non-Wave-1 identity pairs (`1,125` total CSV rows):
    - `('1', 'APFC_Slitting')`: `1,075` rows (`25` timestamps × `43` fields); `EnergyConsumption` frozen at `199517.8`, all `Current*`/`Voltage*`/`Power*`/`Frequency` = `0.0`, `PowerFactor*` = `-1.0`, `Temperature` = `24..28`.
    - `('1', 'WBL_1_Coil_Feed_Line')`: `25` rows of `MDI = 240301.7969` (collides on `meter_id='1'`).
    - `('', '')`: `25` blank-identity rows (`field='value'`, empty `value`, `other_tags_json='{}'`).

### 2.2 PostgreSQL Baseline (`utility_dashboard_test`)

Verified identical before and after all audit commands (zero database modifications):

| Table / Catalog | Verified Row Count | Notes |
|---|---:|---|
| `plants` | `1` | `plant_id="2011"`, `Plant 2011`, timezone `Asia/Kolkata` |
| `telemetry_sources` | `1` | `SRC-PLANT2011-INFLUX-HIST` |
| `meters` | `31` | Clean Wave 1 meters (`include_in_plant_total=false`, `parent_meter_id=null`) |
| `meter_parameters` | `155` | `31` meters × `5` active parameters (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`) |
| `meter_parameter_mappings` | `155` | All `mapping_status='verified'`, `source_data_type='float'`, `conversion_factor=1.0`, `conversion_offset=0`, `timestamp_convention='point_in_time'` |
| `telemetry_ingestion_jobs` | `2` | Job 1: `470` accepted; Job 2: `2,850` accepted; both `status='completed'`, `quarantined_count=0` |
| `telemetry_source_observations` | `3,320` | Historical replay observations |
| `normalized_telemetry_samples` | `3,320` | `664` per parameter across the 5 approved parameters; `3,320` `is_usable_for_official_kpi=true` |
| `cumulative_register_intervals` | `0` | Persistence explicitly unimplemented in `backend/app/services/telemetry_persistence.py` |
| `quarantined_telemetry_records` | `0` | Zero quarantined records in DB |
| `engineering_units` | `29` | Includes active units `A` (`current`), `V` (`voltage`), `kWh` (`energy`), `Wh` (`energy`), `kW`, `kVA`, `kVAr`, `Hz`, `ratio`, `unitless` |
| `measurement_parameters` | `24` | Includes `11` active `electricity` parameters (detailed below) |

Existing `electricity` rows in `measurement_parameters`:

| `parameter_code` | `display_name` | `default_unit_code` | `value_semantics` | `min_valid_value` | `max_valid_value` | Currently Mapped (Wave 1)? |
|---|---|---|---|---:|---:|---|
| `active_power` | Active Power Demand | `kW` | `instantaneous` | `NULL` | `NULL` | Yes (`31` meters) |
| `apparent_energy` | Apparent Energy Consumption | `kVAh` | `cumulative_register` | `0` | `NULL` | No |
| `apparent_power` | Apparent Power Demand | `kVA` | `instantaneous` | `NULL` | `NULL` | Yes (`31` meters) |
| `current` | Line Current | `A` | `instantaneous` | `0` | `NULL` | No |
| `energy_consumption` | Active Energy Consumption | `kWh` | `cumulative_register` | `NULL` | `NULL` | No |
| `frequency` | Supply Frequency | `Hz` | `instantaneous` | `0` | `NULL` | Yes (`31` meters) |
| `maximum_demand` | Maximum Demand | `kVA` | `interval_delta` | `0` | `NULL` | No |
| `mdi` | Maximum Demand Indicator (MDI) | `unitless` | `instantaneous` | `NULL` | `NULL` | No |
| `power_factor` | Power Factor | `ratio` | `instantaneous` | `-1` | `1` | Yes (`31` meters) |
| `reactive_power` | Reactive Power | `kVAr` | `instantaneous` | `NULL` | `NULL` | Yes (`31` meters) |
| `voltage` | Line / Phase Voltage | `V` | `instantaneous` | `0` | `NULL` | No |

### 2.3 Verification Checks Executed (Read-Only)

- `backend/scripts/run_plant_2011_historical_ingestion.py --mode dry-run --scope wave1`: exited `0`, confirming `30,359` CSV rows scanned, `3,320` already-persisted Wave 1 samples, `0` new eligible Wave 1 samples, `27,039` excluded (`25,914` unmapped fields, `1,075` unmapped meter `1/APFC_Slitting`, `25` conflicting meter identity `1/WBL_1_Coil_Feed_Line`, `25` missing meter identity `''`).
- `pytest tests/test_telemetry_csv_replay.py tests/test_plant_2011_ingestion_runner.py tests/test_cumulative_register.py -v`: `17 passed, 1 skipped` (`test_postgres_runner_wrong_db_persist_470_and_idempotent_replay` skipped cleanly because `TEST_POSTGRES_URL` is unset).

---

## 3. Parameter-by-Parameter Technical & Engineering Findings

### 3.1 `CurrentAVG` (Proposed Parameter: `current`, Unit: `A`)

- **Coverage:** `689` total CSV rows (`664/664` across all `31` clean meters + `25` excluded rows on `M1 APFC_Slitting`). Zero missing values, zero `NaN`/`Inf`, zero negatives.
- **Clean Meter Range:** `0.0005 A` (`M21 Tool_Room`) to `386.2583 A` (`M98 Utility_SSC_1`); `0` exact-zero values on clean meters (the `25` zero readings belong exclusively to `M1 APFC_Slitting`).
- **Physical Unit Proof:** Comparing `CurrentAVG` against estimated 3-phase balanced line current $I_{\text{est}} = \frac{\text{ApparentPowerAVG} \times 1000}{\sqrt{3} \times \text{VoltageP2PAVG}}$ for all observations with `ApparentPowerAVG > 1.0 kVA`:
  - Balanced 3-phase feeders (`M3, M4, M5, M7, M9–M12, M14–M17, M20, M21, M24–M28, M30, M95, M98`) exhibit `I_meas / I_est` tightly between `0.992` and `1.069` (typically `1.000–1.021`).
  - Mildly unbalanced feeders (`M2, M6, M8, M13, M18, M22, M29`) span `0.667–1.319` due to single-phase/unbalanced loading across R/Y/B phases (`CurrentR/Y/B` arithmetic mean vs RMS vector sum).
  - **Conclusion:** Readings are already CT-scaled primary Amperes (`A`) with `conversion_factor = 1`.
- **Schema & Catalog Readiness:** `measurement_parameters.current` (`default_unit_code='A'`, `value_semantics='instantaneous'`, `min_valid_value=0`) already exists and matches directly.

### 3.2 `VoltageP2NAVG` (Phase-to-Neutral Voltage, Unit: `V`)

- **Coverage:** `689` total CSV rows (`664/664` across all `31` clean meters + `25` zero rows on `M1`). Zero missing values, zero `NaN`/`Inf`, zero negatives.
- **Nominal Distribution (`30` of `31` clean meters):** `[225.6158 .. 244.9504] V`, fully consistent with Indian 400/415 V 3-phase 4-wire nominal phase-to-neutral supply (`~230–240 V`).
- **CRITICAL ANOMALY — `M22 (Shade_Light)`:**
  - Across **all `25/25` timestamps**, `VoltageP2NAVG` reads `150.4114 – 160.9219 V`.
  - Phase inspection reveals `VoltageP2NR = 228.48 – 242.59 V` and `VoltageP2NB = 222.69 – 240.10 V`, while **`VoltageP2NY = 0.0432 – 0.0824 V`** (~0 V).
  - Crucially, `CurrentY = 0.8934 – 8.0933 A` shows active Y-phase load current flowing at all `25` timestamps, while `ActivePowerY` collapses to `-0.0004 – 0.0001 kW`.
  - **Diagnosis:** Open Y-phase voltage sensing circuit (blown PT fuse / loose Y potential tap) on meter `M22`. The meter's internal arithmetic average $\frac{233 + 0 + 230}{3} \approx 154\text{ V}$ cuts `VoltageP2NAVG` to roughly two-thirds of nominal.
- **Schema Collision Blocker:** Only one generic `voltage` row (`Line / Phase Voltage`, `V`, `min=0`) exists in `measurement_parameters`. Because `meter_parameters` enforces `uq_meter_parameters_meter_param (meter_id, parameter_code)`, `VoltageP2NAVG` cannot coexist with `VoltageP2PAVG` on the same meter without introducing distinct parameter codes (e.g., `voltage_p2n` and `voltage_p2p`).

### 3.3 `VoltageP2PAVG` (Phase-to-Phase Voltage, Unit: `V`)

- **Coverage:** `689` total CSV rows (`664/664` across all `31` clean meters + `25` zero rows on `M1`). Zero missing values, zero `NaN`/`Inf`, zero negatives.
- **Nominal Distribution (`30` of `31` clean meters):** `[390.7724 .. 424.2598] V`. For every single observation across all `30` normal meters, $\text{VoltageP2PAVG} / \text{VoltageP2NAVG} \in [1.7285, 1.7322]$, matching $\sqrt{3} \approx 1.73205$. Readings are already VT/PT-scaled line-to-line Volts (`V`).
- **CRITICAL ANOMALY — `M22 (Shade_Light)`:**
  - Across **all `25/25` timestamps**, `VoltageP2PAVG` reads `281.7573 – 300.2981 V` (`V_P2P / V_P2N = 1.8655 – 1.8732`).
  - Phase breakdown shows `VoltageP2PR = 228.46 – 242.58 V` and `VoltageP2PY = 222.64 – 240.05 V` (matching L-N voltage because $V_Y \approx 0\text{ V}$), while `VoltageP2PB = 393.83 – 418.27 V` remains normal line-to-line.
- **Schema Collision Blocker:** Shares the same `uq_meter_parameters_meter_param` collision with `VoltageP2NAVG` under the single `voltage` parameter code.

### 3.4 `EnergyConsumption` (Proposed Parameter: `energy_consumption`, Unit: `kWh`)

- **Coverage:** `689` total CSV rows (`664/664` across all `31` clean meters + `25` constant frozen rows at `199517.8` on `M1 APFC_Slitting`). Zero nulls, zero `NaN`/`Inf`, zero negatives.
- **Observed Register Span:** `57,486.85` (`M23 EH_1` start) to `5,275,248.0` (`M2 Plant_SSC_1` end).
- **Monotonicity & Rollover Check:** Across all `633` chronological adjacent transitions on the `31` clean meters:
  - `0` negative deltas ($\Delta E < 0$): no register rollovers or resets occurred in this 24-hour export.
  - `63` zero deltas ($\Delta E = 0$): `60` on `1h` intervals across intermittent/coarse-resolution meters (`M3: 8, M6: 2, M21: 8, M24: 1, M25: 9, M26: 4, M27: 1, M29: 12, M30: 15`) and `3` on the `506s` trailing interval (`M9, M23, M27`).
- **Physical Scaling Proof (`kWh` confirmed):** Comparing contiguous `1h` (`dt = 3600s`) register increments $\sum \Delta E_{1\text{h}}$ against integrated active power $\sum \frac{P_0 + P_1}{2}\Delta t_{\text{h}}$ (in kWh) yields ratios centered tightly around **`1.0`** across every meter:
  - High-load continuous feeders: `M2 = 0.953`, `M3 = 1.021`, `M6 = 0.960`, `M7 = 0.967`, `M8 = 0.960`, `M13 = 1.012`, `M16 = 1.005`, `M19 = 0.960`, `M22 = 1.051`, `M23 = 1.017`, `M24 = 0.999`, `M26 = 0.985`, `M28 = 0.978`, `M95 = 1.059`, `M98 = 1.018`.
  - Cyclic/intermittent loads show expected hourly-snapshot variance (`M17 = 0.876`, `M25 = 1.313`, `M27 = 1.456`), because instantaneous `ActivePowerAVG` at `:00` cannot capture duty cycles inside the hour, whereas `EnergyConsumption` integrates continuously.
  - **Conclusion:** `EnergyConsumption` is unambiguously cumulative **active energy in `kWh`** (`conversion_factor = 1`, no kWh/Wh rescaling or CT/PT multiplier needed).
- **Register Quantization & Resolution Heterogeneity:**
  - `1.0 kWh` integer steps: `M2, M3, M5, M6, M24, M30` (causes quantization steps or repeated `0 kWh` hours during low standby load).
  - `0.5 kWh` steps: `M12, M13, M14, M15, M28, M29`.
  - `0.01–0.25 kWh` finer steps: `M4, M7, M8, M9, M10, M11, M16–M23, M25–M27, M95, M98`.
- **Under-Metering Anomaly on `M22`:** Because `M22`'s `VoltageP2NY ≈ 0.06 V` while `CurrentY > 0.89 A`, both `ActivePowerAVG` and `EnergyConsumption` (`72.25 kWh` total increment) omit Y-phase power/energy (`~1/3` understated if load is balanced).

---

## 4. Meter-Wise Coverage Summary (All 34 Observed Pairs)

| Meter ID | Meter Name | Registry Status |Obs (`I / Vn / Vp / E`) | Gaps (`>1h`) | `1h` Intervals (Zero ΔE) | `506s` Slice ΔE (kWh) | `CurrentAVG` (A) | `VoltageP2NAVG` (V) | `VoltageP2PAVG` (V) | Total ΔE (kWh) | Max `ActivePowerAVG` (kW) | Notable Notes / Anomalies |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `APFC_Slitting` | Excluded | 25 | 0 | 23 (23) | 0.00 | `0.00–0.00` | `0.0–0.0` | `0.0–0.0` | `0.00` | `0.00` | Frozen register `199517.8`; ID=1 conflict |
| 1 | `WBL_1_Coil_Feed_Line` | Excluded | 0 | — | — | — | — | — | — | — | — | `MDI` only (25 rows); ID=1 conflict |
| `""` | `""` | Excluded | 0 | — | — | — | — | — | — | — | — | Empty tags / blank `value` (25 rows) |
| 2 | `Plant_SSC_1` | Registered | 25 | 0 | 23 (0) | 22.00 | `7.87–373.50` | `230.0–242.3` | `398.4–419.6` | `1866.00` | `245.57` | `1.0 kWh` integer step |
| 3 | `Slitting_Line` | Registered | 25 | 0 | 23 (8) | 1.00 | `0.08–203.52` | `232.0–242.4` | `401.9–419.8` | `253.00` | `98.82` | `1.0 kWh` integer step; idle hours |
| 4 | `EOT-5/6/7` | Registered | 25 | 0 | 23 (0) | 1.06 | `0.65–22.00` | `230.4–242.8` | `399.1–420.6` | `47.18` | `15.01` | Complete |
| 5 | `PBL_2` | Registered | 21 | 1 (5h) | 18 (0) | 2.00 | `2.34–24.78` | `231.2–240.2` | `400.4–416.1` | `145.00` | `14.80` | Missing `22:00Z–01:00Z`; `1.0 kWh` step |
| 6 | `PBL_1` | Registered | 25 | 0 | 23 (2) | 2.00 | `0.93–68.61` | `229.2–242.0` | `397.1–419.2` | `314.00` | `45.32` | `1.0 kWh` integer step |
| 7 | `New_office_light` | Registered | 25 | 0 | 23 (0) | 0.20 | `0.83–2.59` | `229.3–242.0` | `397.1–419.2` | `20.91` | `1.77` | Complete |
| 8 | `Piler_Magnet_1&2` | Registered | 17 | 1 (7h) | 14 (0) | 0.81 | `7.72–8.92` | `234.5–241.7` | `406.2–418.7` | `73.41` | `5.47` | Missing `08–09Z`, `20–01Z` |
| 9 | `Unico_Drive_System` | Registered | 17 | 1 (7h) | 14 (0) | 0.00 | `1.00–6.65` | `234.2–241.9` | `405.7–419.0` | `25.20` | `4.55` | Missing `08–09Z`, `20–01Z` |
| 10 | `Lighiting_Panel` | Registered | 17 | 1 (7h) | 14 (0) | 0.09 | `0.81–3.48` | `234.2–240.8` | `405.6–417.0` | `31.30` | `2.29` | Missing `08–09Z`, `20–01Z` (spelling preserved) |
| 11 | `EOT-08` | Registered | 17 | 1 (7h) | 14 (0) | 0.20 | `0.41–5.79` | `233.6–240.4` | `404.5–416.3` | `20.70` | `4.10` | Missing `08–09Z`, `20–01Z` |
| 12 | `Press_400_Ton` | Registered | 17 | 1 (7h) | 14 (0) | 0.50 | `0.43–26.08` | `233.8–240.3` | `404.9–416.2` | `147.50` | `17.63` | Missing `08–09Z`, `20–01Z`; `0.5 kWh` step |
| 13 | `MCC_1_Panel` | Registered | 17 | 1 (7h) | 14 (0) | 1.00 | `2.17–27.12` | `234.2–240.6` | `405.6–416.7` | `88.50` | `7.08` | Missing `08–09Z`, `20–01Z`; `0.5 kWh` step |
| 14 | `MMC_2_Panel+OSL_Shear_Panel` | Registered | 17 | 1 (7h) | 14 (0) | 0.50 | `0.59–12.76` | `234.1–240.6` | `405.4–416.8` | `70.00` | `5.99` | Missing `08–09Z`, `20–01Z`; `0.5 kWh` step |
| 15 | `Uncoiler+Leveller` | Registered | 17 | 1 (7h) | 14 (0) | 0.50 | `0.00–16.48` | `234.7–242.0` | `406.6–419.1` | `74.00` | `11.15` | Missing `08–09Z`, `20–01Z`; `0.5 kWh` step |
| 16 | `WBL_1_Coil_Feed_Line` | Registered | 19 | 1 (7h) | 16 (0) | 1.13 | `7.99–19.99` | `227.5–240.4` | `394.0–416.4` | `138.44` | `13.32` | Missing `20–01Z`; 1 neg `ActivePowerAVG` (`-0.0329`) |
| 17 | `WBL_1_Press_500T` | Registered | 19 | 1 (7h) | 16 (0) | 1.81 | `0.94–33.73` | `227.6–240.5` | `394.3–416.5` | `129.50` | `22.92` | Missing `20–01Z` |
| 18 | `WBL_1_Feeder` | Registered | 19 | 1 (7h) | 16 (0) | 0.41 | `4.78–9.01` | `227.7–240.4` | `394.3–416.4` | `42.00` | `6.89` | Missing `20–01Z` |
| 19 | `WBL_AC_Panel` | Registered | 19 | 1 (7h) | 16 (0) | 0.09 | `0.52–0.55` | `227.5–240.0` | `394.0–415.7` | `3.09` | `0.21` | Missing `20–01Z`; Y-phase current `~0.0007 A` |
| 20 | `WBL_Magnetic_stacker` | Registered | 19 | 1 (7h) | 16 (0) | 1.41 | `0.70–20.47` | `228.2–240.1` | `395.3–415.9` | `126.41` | `13.44` | Missing `20–01Z` |
| 21 | `Tool_Room` | Registered | 25 | 0 | 23 (8) | 0.15 | `0.00–2.70` | `228.5–241.7` | `395.8–418.7` | `5.40` | `1.88` | `6` zero `ActivePowerAVG` rows |
| 22 | `Shade_Light` | Registered | 25 | 0 | 23 (0) | 0.25 | `0.93–11.33` | **`150.4–160.9`** | **`281.8–300.3`** | `72.25` | `5.81` | **CRITICAL: `VoltageP2NY ≈ 0.06V` (`25/25`)** |
| 23 | `EH_1` | Registered | 25 | 0 | 23 (0) | 0.00 | `0.31–1.37` | `228.5–241.2` | `395.7–417.9` | `7.15` | `0.94` | Complete |
| 24 | `MBL` | Registered | 16 | 1 (10h) | 13 (1) | 2.00 | `0.37–28.01` | `229.1–239.9` | `396.7–415.6` | `113.00` | `14.71` | Missing `17:00Z–01:00Z`; `1.0 kWh` step |
| 25 | `NBL_02` | Registered | 25 | 0 | 23 (9) | 0.22 | `0.05–6.09` | `228.9–242.1` | `396.4–419.2` | `17.31` | `3.92` | Intermittent zero-ΔE hours |
| 26 | `EOT-2/4` | Registered | 25 | 0 | 23 (4) | 0.60 | `0.22–16.72` | `228.9–242.2` | `396.5–419.5` | `46.60` | `11.34` | Complete |
| 27 | `EOT-1/3` | Registered | 25 | 0 | 23 (1) | 0.00 | `0.27–7.04` | `228.8–242.3` | `396.3–419.6` | `44.20` | `4.86` | Complete |
| 28 | `Air_Compressor_(SSC-1)` | Registered | 21 | 1 (5h) | 18 (0) | 5.00 | `4.90–56.20` | `233.7–245.0` | `404.8–424.3` | `444.00` | `39.76` | Missing `22:00Z–01:00Z`; `0.5 kWh` step |
| 29 | `NBL_01` | Registered | 25 | 0 | 23 (12) | 1.00 | `0.00–29.88` | `225.6–242.2` | `390.8–419.5` | `49.00` | `18.31` | `13` tiny negative `ActivePowerAVG` rows |
| 30 | `CTL` | Registered | 25 | 0 | 23 (15) | 5.00 | `0.01–92.64` | `230.2–242.3` | `398.8–419.7` | `189.00` | `60.70` | `16` tiny negative `ActivePowerAVG` rows; `1.0 kWh` step |
| 95 | `Utility_SSC_2` | Registered | 25 | 0 | 23 (0) | 3.81 | `1.63–78.86` | `234.7–242.0` | `406.5–419.1` | `608.43` | `51.46` | Complete |
| 98 | `Utility_SSC_1` | Registered | 25 | 0 | 23 (0) | 21.25 | `7.94–386.26` | `235.6–242.5` | `408.2–420.0` | `1914.50` | `263.39` | Complete; `0.25 kWh` step |

---

## 5. Data-Quality and Anomaly Findings

1. **Meter `M22 (Shade_Light)` Y-Phase Voltage Loss (Hardware / Wiring Fault):**
   - `VoltageP2NY = 0.0432–0.0824 V` across all `25` observations while `CurrentY = 0.8934–8.0933 A` is non-zero and active.
   - Pulls `VoltageP2NAVG` down by `~33%` (`150.4–160.9 V`) and `VoltageP2PAVG` down to `281.8–300.3 V`, shifting `V_P2P/V_P2N` from `1.732` to `~1.87` and forcing `ActivePowerY ≈ 0 kW` (`-0.0004..0.0001`).
   - **Impact:** Voltage threshold alerts on `M22` will fire immediately and accurately reflect a real instrumentation fault; however, `M22`'s `ActivePowerAVG` and `EnergyConsumption` under-report true three-phase load.
2. **Midnight / Overnight Outage Gaps (16 Meters Missing Overnight Hours):**
   - Three distinct outage cohorts exist:
     - `M8–M15`: missing `08–09Z` and `20:00Z–01:00Z` (`17` timestamps each; `7h` gap between `19:00Z` and `02:00Z`).
     - `M16–M20` (`WBL_1` group): missing `20:00Z–01:00Z` (`19` timestamps each; `7h` gap). Notice on `M19`, `EnergyConsumption` increased only `0.09 kWh` across that `7h` gap (`448333.41 -> 448333.50`), confirming panel de-energization rather than missing continuous consumption on `M19`, whereas other meters (`M10: +6.69 kWh`, `M12: +6.50 kWh`, `M28: +22.50 kWh`) accrued consumption during gaps.
     - `M5, M28`: missing `22:00Z–01:00Z` (`21` timestamps; `5h` gap).
     - `M24 (MBL)`: missing `17:00Z–01:00Z` (`16` timestamps; `10h` gap).
3. **Partial Trailing Snapshot (`2026-12-21T07:08:26Z`):**
   - Exactly `506 seconds` (`8m 26s`) after `07:00:00Z`, creating a `~0.14h` tail interval on all `31` clean meters. This slice must never be compared on equal footing against `3600s` (1-hour) intervals in Peak Interval Consumption charts or KPIs.
4. **Source Identity Collisions (`meter_id=1` and blank `""`):**
   - Already quarantined by Wave 1 rules (`CsvTelemetryReplayAdapter` & runner), leaving `31` clean meters; expansion pipelines must preserve these exact exclusions.
5. **Small Negative `ActivePowerAVG` Values (`30` rows):**
   - `M16`: `1` observation (`-0.0329 kW`), `M29`: `13` observations (`-0.0010` to `-0.0003 kW`), `M30`: `16` observations (`-0.0014` to `-0.0004 kW`). Consistent with standby/idle meter noise or regenerative drive energy; already permitted by `measurement_parameters.active_power` (`min_valid_value = NULL`).
6. **Single-/Two-Phase Current Unbalance (`M19, M21, M23`):**
   - `M19` shows `CurrentY = ~0.0007 A` across all `19` timestamps (`CurrentR ~ 0.46 A`, `CurrentB ~ 1.11 A`), unlike `M22` because `VoltageP2NY` on `M19` is normal (`>227 V`) — confirming a genuinely unloaded Y phase on a light HVAC panel rather than a voltage fault.

---

## 6. Consumption Calculation Feasibility (`EnergyConsumption`)

- **Physical & Engine Alignment:**
  - `backend/app/services/cumulative_register.py` (`compute_cumulative_consumption`) already handles `Decimal` precision, deduplication, positive increments (`computed`), reset/rollover detection, gap flagging (`gap_computed`), and baseline marking (`no_baseline`).
  - `cumulative_register_intervals` exists in Alembic revision `0006_telemetry_persistence` with unique key `(meter_parameter_id, interval_end_utc)` and non-negative delta constraint.
- **Observed Data Behavior:**
  - Zero rollovers or counter resets across all `633` clean transitions (`min_valid_value = None` on `energy_consumption` in PostgreSQL should be reviewed/set to `>= 0` before enabling cumulative calculation so `cumulative_register.py` rejects negative counter values cleanly).
  - Contiguous `1h` intervals exist for `586` of `633` transitions (`92.6%`), yielding valid per-meter hourly kWh profiles.
  - Because `meter_parameters` have `default_reporting_interval_seconds = NULL` or `3600s` (must be explicitly verified per meter/parameter) and `telemetry_persistence.py` explicitly notes **`cumulative_register_intervals` is NOT yet persisted**, Milestone 6 Stage 2+ would need to implement `cumulative_register_intervals` persistence plus interval-duration tagging before exposing hourly/daily consumption KPIs to the API/UI.
- **Total-Day Energy vs Interval Energy:**
  - Even across an outage gap (e.g., `M24` 10h gap), `E_end - E_start` (`113.00 kWh`) preserves exact net cumulative consumption over the archive span for that meter, whereas gap-spanning deltas cannot be attributed to a single hour.

---

## 7. Peak Demand (`kW`) & Peak Interval Consumption (`kWh`) Feasibility

### 7.1 Peak Demand (`kW`) from `ActivePowerAVG`

- **Observed Ranges:** Single-meter maximum `ActivePowerAVG` spans `0.205 kW` (`M19`) to `263.387 kW` (`M98 Utility_SSC_1`) and `245.567 kW` (`M2 Plant_SSC_1`). Coincident sum across all reporting clean meters reaches `846.851 kW` at `2026-12-21T04:00:00Z` (`31/31` meters reporting), while the sum of non-coincident per-meter maxima is `1,013.412 kW`.
- **Critical Limitation:** Because the export stores only the **last reading per UTC hour**, intermediate sub-hourly spikes (e.g., 15-minute utility demand peaks or crane/press inrush peaks) are unobserved. Therefore:
  - Per-meter `max(ActivePowerAVG)` is valid ONLY as **"Observed Hourly-Snapshot Peak Active Power (kW)"**, NOT billing Maximum Demand (`kVA`/`kW`) or utility tariff MDI.
  - Plant-wide coincident Peak Demand remains blocked because SLD parent-child relationships (`parent_meter_id=null`, `include_in_plant_total=false`) are unconfirmed (summing `M2 Plant_SSC_1`, `M98 Utility_SSC_1`, and downstream sub-meters risks double counting!).

### 7.2 Peak Interval Consumption (`kWh`) from `EnergyConsumption`

- **Observed Contiguous `1h` Peaks:** Valid `3600s` peak hourly consumption reaches `174.75 kWh` (`M98`), `168.00 kWh` (`M2`), `45.12 kWh` (`M95`), `40.00 kWh` (`M30`), `36.00 kWh` (`M3`), `33.00 kWh` (`M6`), down to `0.22 kWh` (`M19`).
- **Feasibility Blockers:**
  1. `cumulative_register_intervals` persistence is unimplemented (`0` rows in PostgreSQL).
  2. Unfiltered register deltas across the `16` outage gaps (`5h–10h`) mix multi-hour totals with 1-hour totals (e.g., `M10` accrues `6.69 kWh` across a 7h gap vs `2.31 kWh` max in any true 1h window), invalidating naive `MAX(delta)`.
  3. The `31` trailing `506s` intervals (`07:00:00Z -> 07:08:26Z`) must also be filtered out by duration (`interval_duration_seconds == 3600` within boundary tolerance).
  4. Same SLD hierarchy restriction forbids summing into a plant-total Peak Interval Consumption KPI until SLD topology is confirmed.

---

## 8. Engineering Clarifications Still Required Before Implementation

1. **Voltage Canonical Schema Decision (`VoltageP2NAVG` vs `VoltageP2PAVG`):** Should both parameters be represented distinctly in `measurement_parameters` (e.g., `voltage_p2n` and `voltage_p2p`, both unit `V`), or is only one desired on the dashboard?
2. **`M22 (Shade_Light)` Instrumentation Confirmation:** Confirm whether `M22` had a known open Y-phase PT/voltage-sense fuse (`VoltageP2NY ≈ 0.06 V`) during `2026-12-20..21`, and whether `M22` should remain flagged as degraded/unusable for official energy KPIs while still surfacing voltage alarms.
3. **Cumulative Register Policy (`EnergyConsumption`):** Confirm `register_max_value` (rollover ceiling), `reset_policy` (e.g., `flag_unavailable`), and expected `boundary_tolerance_seconds` / `max_gap_seconds` rules per meter for `cumulative_register_intervals`.
4. **Plant Single-Line Diagram (SLD) & Metering Tree:** Confirm `parent_meter_id` and `include_in_plant_total` across `M2..M30, M95, M98` (specifically whether `M2`, `M95`, `M98` are incomers feeding `M3–M30`) before exposing any plant-total kW or kWh aggregations.
5. **Peak Metric UI Terminology:** Confirm acceptance of displaying **"Observed Hourly-Snapshot Peak Active Power (kW)"** (distinct from tariff MDI/Maximum Demand) per meter, and whether `Peak Interval Consumption (kWh)` requires strict `3600s`-only interval filtering.

---

## 9. Recommended Integration Scope

- **Wave A (Lowest Risk, Minimal Schema/Code Change):**
  - **1 parameter (`CurrentAVG -> current`, `A`)**, OR **3 instantaneous parameters (`current`, `voltage_p2n`, `voltage_p2p`)** once distinct voltage parameter codes are approved in `measurement_parameters` and `M22` fault handling/flagging is documented.
  - Persist through existing `telemetry_ingestion_pipeline` + `telemetry_persistence` into `normalized_telemetry_samples` (`+664` samples per parameter across all `31` clean meters), and expose `Observed Hourly-Snapshot Peak Power (kW)` purely as a derived view/metric over existing `active_power` samples with explicit non-billing labeling.
- **Wave B (Separate Cumulative Milestone After Policy Approval):**
  - `EnergyConsumption -> energy_consumption` (`kWh`), implementing `cumulative_register_intervals` persistence, `3600s` interval-duration filtering (excluding `16` outage gaps and `31` `506s` partial slices), and `Peak Hourly Interval Consumption (kWh)`.

---

## 10. Explicit Per-Parameter Recommendations

| Item | Decision | Justification & Next Prerequisite |
|---|---|---|
| `CurrentAVG` (`A`) | **GO** | `100%` clean coverage (`664/664`), unit `A` proven via $S/(\sqrt{3}V_{LL})$, catalog code `current` already exists, zero schema blockers. |
| `VoltageP2NAVG` (`V`) | **CONDITIONAL GO** | Ready in CSV (`664/664`), requires: (a) distinct `measurement_parameters` code (`voltage_p2n`) to avoid colliding with `VoltageP2PAVG`, and (b) preserving `M22`'s `~154 V` fault reading accurately (or warning badge) rather than silencing it. |
| `VoltageP2PAVG` (`V`) | **CONDITIONAL GO** | Ready in CSV (`664/664`), requires: (a) distinct `measurement_parameters` code (`voltage_p2p`) due to `uq_meter_parameters_meter_param`, and (b) accounting for `M22`'s `~289 V` fault collapse (`VoltageP2NY ≈ 0.06 V`). |
| `EnergyConsumption` (`kWh`) | **CONDITIONAL GO** | Register increments are clean (`633/633` monotonic, proven `kWh`), but requires implementing `cumulative_register_intervals` persistence, setting `min_valid_value=0` and cumulative reset/rollover/gap policy, and suppressing plant-level totals pending SLD. |
| Peak Demand (`kW`) from `ActivePowerAVG` | **CONDITIONAL GO** | Already ingested (`664/664`), valid **per-meter** only if explicitly labeled **"Observed Hourly-Snapshot Peak Active Power (kW)"**, tolerating `30` small negative rows, and withholding plant-wide totals pending SLD. |
| Peak Interval Consumption (`kWh`) | **NO-GO (for direct integration today)** | Blocked until `cumulative_register_intervals` persistence is implemented and interval queries strictly isolate `3600s` intervals from the `16` `5h–10h` gaps and `31` `506s` trailing slices (plus SLD approval for any plant total). |
