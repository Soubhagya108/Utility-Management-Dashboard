# Milestone 6 — Stage 6 / Step C1: Plant 2011 Historical Energy Consumption Ingestion — Dry-Run Audit Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Checkpoint:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Strictly Non-Persistent Dry-Run & Audit (`persisted_to_database = false`, zero DB writes, zero interval persistence, zero Git commits/pushes)
- **Target Database Verified:** `utility_dashboard_test` (Alembic `0006_telemetry_persistence`)
- **Recommendation for Step C2 Historical Sample Ingestion:** **GO**

---

## 1. Source Audit (`plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z`)

Direct read-only Python inspection of the historical Plant 2011 CSV export and JSON manifest verified:

| Property | Verified Finding |
|---|---|
| **CSV File & SHA-256** | `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv` (`2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`, `30,359` total data rows) |
| **JSON Manifest & SHA-256** | `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json` (`c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`) |
| **Manifest Scope & Aggregation** | `plant_id="2011"`, `bucket="NMPL_COMPLEX_EMS"`, `measurement="ENERGY_DATA/2011"`, `aggregation="last reading per field and tag set in each UTC hour"`, window `[2026-12-20T07:08:26Z, 2026-12-21T07:08:26Z)` |
| **Energy Field Rows Examined** | **`689`** `EnergyConsumption` rows (`0` other `*energy*` fields exist in the CSV) |
| **Timestamp Coverage** | `25` distinct UTC timestamps: `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z` (`:00 UTC` = `:30 IST`) plus trailing partial `2026-12-21T07:08:26Z` (`+506s`) |
| **Distinct Meter Identities in `EnergyConsumption`** | `32` `(meter_id, meter_name)` pairs (`30` approved meters + `('1', 'APFC_Slitting')` + `('22', 'Shade_Light')`); note `('1', 'WBL_1_Coil_Feed_Line')` (`25` `MDI` rows) and blank `('', '')` (`25` blank-value rows) exist elsewhere in the CSV |
| **Approved Cohort Rows (`30` meters)** | **`639`** rows across meters `2..21, 23..30, 95, 98` |
| **Excluded `EnergyConsumption` Rows (`2` meters)** | **`50`** rows: `25` rows on `('1', 'APFC_Slitting')` (frozen `199517.8`) + `25` rows on `('22', 'Shade_Light')` (excluded from Step B official KPI cohort due to Y-phase PT sensing loss) |
| **Malformed / Anomaly Checks (`689` rows)** | `0` missing/blank values, `0` non-numeric strings, `0` non-finite (`NaN`/`Inf`), `0` negative values, `0` duplicate `(meter_id, timestamp)` keys |
| **Source Unit (`kWh`)** | `other_tags_json` carries no explicit unit tag (`companyId="JBMGroup"`, `plantId="2011"`), and physical cross-check against `ActivePowerAVG` (`~1.0x` on contiguous 1h intervals) plus registered Step B catalog/mapping contract establish primary **`kWh`** (`conversion_factor=1`, `conversion_offset=0`) |

---

## 2. Pipeline Integration & Dry-Run Execution (`--scope wave1_energy`)

Extended the existing runner [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) cleanly with `--scope wave1_energy` (reusing `CsvTelemetryReplayAdapter` -> `process_raw_telemetry_batch` -> `telemetry_mapping_resolver` -> `telemetry_normalization`, plus in-memory `validate_cumulative_parameter_settings` and read-only `compute_cumulative_consumption` validation—with **zero** cumulative interval or telemetry DB writes).

Executed against `utility_dashboard_test`:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1_energy --net-new-only --expected-net-new-count 639
```

### Dry-Run Summary Results
- **Exit Code:** `0` (`persisted_to_database = false`, `persistence_job = null`, `batches_executed = 16`)
- **Total CSV Rows Examined:** `30,359` (`outside_window_rows = 0`)
- **Eligible `EnergyConsumption` Records Submitted (`30` approved meters):** **`639`** (`excluded_existing_count = 0`, `fingerprint_collisions = 0`, `canonical_key_collisions = 0`)
- **Mapping & Normalization Acceptance:**
  - `energy_consumption` (`kWh`, `cumulative_register`) resolved cleanly on **`639 / 639`** records (`mapping_resolution_failures = 0`).
  - `pilot_normalized_count = 639`, `pilot_usable_count = 639`, `pilot_unusable_count = 0`.
  - Rejected records (`provider_error` / normalization failure): **`0`**.
  - Genuine in-scope quarantined records: **`0`**.
  - Duplicate CSV observations: **`0`**.
- **Out-of-Scope / Excluded CSV Rows (`29,720` total):**
  - `unmapped_field`: `27,495` (non-`EnergyConsumption` fields on the `30` approved meters)
  - `unmapped_meter`: `2,175` (`1,100` rows = `25 × 44` fields for excluded Meter `22` `Shade_Light`, plus `1,075` rows = `25 × 43` fields for excluded `('1', 'APFC_Slitting')`)
  - `conflicting_meter_identity`: `25` (`('1', 'WBL_1_Coil_Feed_Line')` `MDI` conflict)
  - `missing_meter_identity`: `25` (blank `('', '')` rows)
  *(Exact row-count check: `639 + 29,720 = 30,359`.)*

---

## 3. Meter-Wise Breakdown (Approved `30` Meters + Excluded Cohort)

### 3.1 Approved Energy Cohort (`30` Meters = `639` Observations, `609` Transitions)

| ID | Meter Name | Obs | Min (`kWh`) | Max (`kWh`) | Span (`kWh`) | `3600s` | `506s` | Gap Hours | `0`-Δ Trans | Min Pos Δ | Max Δ (`kWh`) |
|---:|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| `2` | `Plant_SSC_1` | `25` | `5273382.0` | `5275248.0` | `1866.0` | `23` | `1` | `0` | `0` | `6.0` | `168.0` |
| `3` | `Slitting_Line` | `25` | `1552890.0` | `1553143.0` | `253.0` | `23` | `1` | `0` | `8` | `1.0` | `36.0` |
| `4` | `EOT-5/6/7` | `25` | `64119.95` | `64167.13` | `47.18` | `23` | `1` | `0` | `0` | `0.61` | `4.41` |
| `5` | `PBL_2` | `21` | `646059.0` | `646204.0` | `145.0` | `18` | `1` | `1 × 5h` | `0` | `1.0` | `13.0` |
| `6` | `PBL_1` | `25` | `1743446.0` | `1743760.0` | `314.0` | `23` | `1` | `0` | `2` | `1.0` | `33.0` |
| `7` | `New_office_light` | `25` | `241345.2` | `241366.11` | `20.91` | `23` | `1` | `0` | `0` | `0.20` | `1.41` |
| `8` | `Piler_Magnet_1&2` | `17` | `253142.2` | `253215.61` | `73.41` | `14` | `1` | `1 × 7h` | `0` | `0.81` | `5.4` |
| `9` | `Unico_Drive_System` | `17` | `90938.8` | `90964.0` | `25.2` | `14` | `1` | `1 × 7h` | `1` | `0.8` | `2.8` |
| `10` | `Lighiting_Panel` | `17` | `140086.7` | `140118.0` | `31.3` | `14` | `1` | `1 × 7h` | `0` | `0.09` | `6.69` |
| `11` | `EOT-08` | `17` | `157384.3` | `157405.0` | `20.7` | `14` | `1` | `1 × 7h` | `0` | `0.2` | `2.89` |
| `12` | `Press_400_Ton` | `17` | `503861.5` | `504009.0` | `147.5` | `14` | `1` | `1 × 7h` | `0` | `0.5` | `14.0` |
| `13` | `MCC_1_Panel` | `17` | `328299.5` | `328388.0` | `88.5` | `14` | `1` | `1 × 7h` | `0` | `1.0` | `6.5` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `17` | `280289.5` | `280359.5` | `70.0` | `14` | `1` | `1 × 7h` | `0` | `0.5` | `6.5` |
| `15` | `Uncoiler+Leveller` | `17` | `302832.0` | `302906.0` | `74.0` | `14` | `1` | `1 × 7h` | `0` | `0.5` | `8.5` |
| `16` | `WBL_1_Coil_Feed_Line` | `19` | `611385.19` | `611523.63` | `138.44` | `16` | `1` | `1 × 7h` | `0` | `1.13` | `12.63` |
| `17` | `WBL_1_Press_500T` | `19` | `561367.31` | `561496.81` | `129.50` | `16` | `1` | `1 × 7h` | `0` | `1.81` | `12.44` |
| `18` | `WBL_1_Feeder` | `19` | `246892.61` | `246934.61` | `42.00` | `16` | `1` | `1 × 7h` | `0` | `0.41` | `3.20` |
| `19` | `WBL_AC_Panel` | `19` | `448331.41` | `448334.5` | `3.09` | `16` | `1` | `1 × 7h` | `0` | `0.09` | `0.22` |
| `20` | `WBL_Magnetic_stacker` | `19` | `166816.2` | `166942.61` | `126.41` | `16` | `1` | `1 × 7h` | `0` | `1.41` | `10.39` |
| `21` | `Tool_Room` | `25` | `70729.45` | `70734.85` | `5.40` | `23` | `1` | `0` | `8` | `0.05` | `1.35` |
| `23` | `EH_1` | `25` | `57486.85` | `57494.0` | `7.15` | `23` | `1` | `0` | `1` | `0.05` | `0.5` |
| `24` | `MBL` | `16` | `1157711.0` | `1157824.0` | `113.0` | `13` | `1` | `1 × 10h` | `1` | `1.0` | `13.0` |
| `25` | `NBL_02` | `25` | `376800.91` | `376818.22` | `17.31` | `23` | `1` | `0` | `9` | `0.09` | `2.90` |
| `26` | `EOT-2/4` | `25` | `263682.81` | `263729.41` | `46.60` | `23` | `1` | `0` | `4` | `0.19` | `4.22` |
| `27` | `EOT-1/3` | `25` | `248482.8` | `248527.0` | `44.2` | `23` | `1` | `0` | `2` | `0.2` | `3.8` |
| `28` | `Air_Compressor_(SSC-1)` | `21` | `1488734.5` | `1489178.5` | `444.0` | `18` | `1` | `1 × 5h` | `0` | `5.0` | `32.5` |
| `29` | `NBL_01` | `25` | `1747160.5` | `1747209.5` | `49.0` | `23` | `1` | `0` | `12` | `1.0` | `8.0` |
| `30` | `CTL` | `25` | `830982.0` | `831171.0` | `189.0` | `23` | `1` | `0` | `15` | `1.0` | `40.0` |
| `95` | `Utility_SSC_2` | `25` | `573587.38` | `574195.81` | `608.43` | `23` | `1` | `0` | `0` | `1.06` | `45.12` |
| `98` | `Utility_SSC_1` | `25` | `2317595.75` | `2319510.25` | `1914.50` | `23` | `1` | `0` | `0` | `6.25` | `174.75` |

### 3.2 Excluded Identities (`50` `EnergyConsumption` Rows + Other Excluded Rows)
- **`('22', 'Shade_Light')`:** Excluded by cohort policy (`unmapped_meter`, `25` `EnergyConsumption` rows); cannot become an official energy KPI baseline.
- **`('1', 'APFC_Slitting')`:** Excluded (`unmapped_meter`, `25` frozen `199517.8` rows); `('1', 'WBL_1_Coil_Feed_Line')` (`conflicting_meter_identity`, `25` `MDI` rows); blank `('', '')` (`missing_meter_identity`, `25` empty rows).

---

## 4. Cumulative-Register Readiness Findings

In-memory read-only cumulative-register validation (`compute_cumulative_consumption`, `policy=CumulativeDeltaPolicy(max_gap_seconds=3600)`) across all `639` normalized `energy_consumption` samples confirmed:
- **Status Counts (`639` points = `30` baselines + `609` transitions):**
  - `no_baseline`: **`30`** (`FIRST_READING_NO_BASELINE`)
  - `computed`: **`593`** (`NORMAL_INCREMENT = 530`, `ZERO_INCREMENT = 63`), consisting of `563` contiguous `3,600s` (`1h`) intervals and `30` trailing partial `506s` slices (`2026-12-21T07:00:00Z -> 07:08:26Z`).
  - `gap_computed`: **`16`** (`LONG_DATA_GAP_SPAN`: `2 × 5h`, `13 × 7h`, `1 × 10h`).
  - `unresolved`: **`0`**.
- **Specific Readiness Checks:**
  1. **Negative values / negative deltas:** **`0`** negative register values and **`0`** non-monotonic / negative transitions. Unit test `test_wave1_energy_dry_run_validates_639_excludes_m22_and_rejects_negative_baselines` independently confirmed `_check_counter_validity` blocks any `< 0` reading (`COUNTER_OUT_OF_BOUNDS` / `NEGATIVE_COUNTER_VALUE` -> `unresolved`) so it can never become a valid baseline.
  2. **Duplicate timestamps:** **`0`**.
  3. **Zero-delta transitions:** **`63`** real zero increments (`60` on 1h intervals + `3` on trailing `506s` slices on `M9, M23, M27`), preserved cleanly as `ZERO_INCREMENT`.
  4. **Reset / rollover ambiguity:** **`0`** negative transitions; `reset_policy="flag_unavailable"` and `register_max_value=NULL` preserved without inventing hardware maximums or gap distribution.
  5. **Existing intervals & persistence:** Zero cumulative intervals were computed or written into PostgreSQL.

---

## 5. Database Before / After Verification (`utility_dashboard_test`)

| Table | Before Dry-Run | After Dry-Run | Delta |
|---|---:|---:|---:|
| `plants` / `telemetry_sources` / `meters` | `1` / `1` / `31` | `1` / `1` / `31` | `0` |
| `engineering_units` / `measurement_parameters` | `29` / `26` | `29` / `26` | `0` |
| `meter_parameters` / `meter_parameter_mappings` | `278` / `278` | `278` / `278` | `0` |
| `telemetry_ingestion_jobs` | `4` | `4` | `0` |
| `telemetry_source_observations` | `5,312` | `5,312` | `0` |
| `normalized_telemetry_samples` | `5,312` | `5,312` | `0` |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `50` | `50` | `0` |
| `electricity_measurements` / `electricity_readings` | `1` / `0` | `1` / `0` | `0` |

All existing `8` electricity parameters and their `5,312` persisted canonical samples remain completely unmodified.

---

## 6. Automated Test Results

Executed from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plant_2011_ingestion_runner.py tests/test_plant_2011_energy_registration.py tests/test_cumulative_register.py tests/test_telemetry_csv_replay.py tests/test_telemetry_mapping_resolver.py tests/test_telemetry_ingestion_pipeline.py tests/test_telemetry_normalization.py -v
```
- **Result:** **`47 passed, 1 skipped, 0 failed`** in `32.86s` (`test_postgres_runner_wrong_db_persist_470_and_idempotent_replay` skipped cleanly without `TEST_POSTGRES_URL`).

---

## 7. Files Inspected / Modified & Git Status

- **Files Modified:**
  - `backend/scripts/run_plant_2011_historical_ingestion.py` (added `--scope wave1_energy` and read-only dry-run cumulative validation checks)
  - `backend/tests/test_plant_2011_ingestion_runner.py` (added `test_wave1_energy_dry_run_validates_639_excludes_m22_and_rejects_negative_baselines`)
- **File Created:**
  - `docs/milestone_6_stage_6_step_C1_energy_ingestion_dry_run_report.md`
- **Git Status Before & After:**
  - Branch `feat/plant2011-current-integration` stays at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3`.
  - Tracked files modified: `run_plant_2011_historical_ingestion.py` and `test_plant_2011_ingestion_runner.py` only; Step A/B/C1 docs and Step B registration script/tests remain uncommitted (`0` commits/pushes made).

---

## 8. Recommendation for Step C2

**Verdict: `GO`**

The dry-run verified **`639 / 639`** clean `EnergyConsumption` observations across the `30` registered Plant 2011 meters with `0` collisions, `0` mapping failures, `0` negative deltas, clean exclusion of Meter `22` and Meter `1`, and `0` database mutations. **Step C2 (`persist_telemetry_batches` into `normalized_telemetry_samples` for `--scope wave1_energy --net-new-only --expected-net-new-count 639` after a pre-Step-C2 backup)** is safe to authorize when ready.
