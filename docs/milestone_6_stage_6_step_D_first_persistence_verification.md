# Milestone 6 — Stage 6 / Step D: First Persistence Post-Run Verification Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Strictly Read-Only Verification After First Persistence (`0` second persistence runs, `0` DB writes, `0` code/migration changes, `0` Step E work, `0` Git commits/pushes)
- **Target Database Verified:** `utility_dashboard_test` (Alembic `0006_telemetry_persistence`)
- **Pre-Persistence Backup Archive:** `utility_dashboard_test_pre_6_6d_cumulative_intervals_20261225.dump` (`580,222` bytes, `pg_restore --list` `rc = 0`, `193` TOC entries, stored outside repository)
- **Overall Step D First-Run Verification Status:** **PASS**

---

## 1. Execution Log Summary (First `--mode persist` Run)

First Step D execution completed cleanly against `utility_dashboard_test`:
```powershell
.\.venv\Scripts\python.exe -m scripts.derive_plant_2011_cumulative_intervals --mode persist --confirm DERIVE-PLANT-2011-CUMULATIVE
```
- **Exit Code:** `0` (`persisted_to_database = true`)
- **Execution Counts:**
  - `meter_parameters_processed`: **`30`** (`locked_meter_parameter_ids = [249..278]`)
  - `intervals_evaluated`: **`639`**
  - `intervals_inserted`: **`639`**
  - `intervals_updated`: **`0`**
  - `intervals_unchanged`: **`0`**
- **Warnings Emitted by Script:**
  - `LONG_DATA_GAP_SPAN`: `16` multi-hour communication-gap intervals marked `gap_computed` without interpolation or hourly distribution.
  - `FIRST_READING_NO_BASELINE`: `30` earliest readings anchored with `consumption_delta=NULL`.
- **Second Execution Idempotency:** Not executed yet (per Step D instructions; queued pending review).

---

## 2. Direct PostgreSQL Read-Only Verification (`utility_dashboard_test`)

### 2.1 Core Requirements Checklist

| Verification Check | Expected | Observed (`SELECT` Query) | Status |
|---|---:|---:|---|
| Database & Alembic Revision | `utility_dashboard_test` / `0006_telemetry_persistence` | `utility_dashboard_test` / `0006_telemetry_persistence` | **PASS** |
| Total `cumulative_register_intervals` | **`639`** | **`639`** (`id` `1..639`) | **PASS** |
| `calculation_status = 'computed'` | **`593`** | **`593`** (`530` `NORMAL_INCREMENT` + `63` `ZERO_INCREMENT`) | **PASS** |
| `calculation_status = 'gap_computed'` | **`16`** | **`16`** (`LONG_DATA_GAP_SPAN`, `2×5h`, `13×7h`, `1×10h`) | **PASS** |
| `calculation_status = 'no_baseline'` | **`30`** | **`30`** (`FIRST_READING_NO_BASELINE`) | **PASS** |
| Plant `2011` `energy_consumption` (`kWh`) ownership | `639 / 639` across `30` meters | `639 / 639` across `30` distinct meters (`2..21, 23..30, 95, 98`) | **PASS** |
| Valid traceable foreign keys (`JOIN` checks) | `639` curr + `609` prev + `30` null-baselines | `valid_curr_sample_fk = 639`, `valid_curr_obs_fk = 639`, `valid_job_fk = 639` (`job_id = 5`), `non_baseline_valid_prev_fk = 609`, `no_baseline_clean_nulls = 30` | **PASS** |
| Excluded meters (`1` and `22`) intervals | **`0`** | **`0`** | **PASS** |
| Duplicate `(meter_parameter_id, interval_end_utc)` keys | **`0`** | **`0`** | **PASS** |
| Negative `computed` deltas | **`0`** | **`0`** | **PASS** |
| `normalized_telemetry_samples` unchanged | **`5,951`** | **`5,951`** (`639` `energy_consumption` + `8 × 664` prior parameters) | **PASS** |
| `telemetry_source_observations` unchanged | **`5,951`** | **`5,951`** | **PASS** |
| `telemetry_ingestion_jobs` unchanged | **`5`** | **`5`** | **PASS** |
| `quarantined_telemetry_records` unchanged | **`50`** | **`50`** | **PASS** |

### 2.2 Per-Meter Persisted Intervals (`30` Clean Meters = `639` Rows)

| Meter ID | Meter Name | Total Rows | `computed` | `gap_computed` | `no_baseline` | Computed + Gap Span (`kWh`) |
|---:|---|---:|---:|---:|---:|---:|
| `2` | `Plant_SSC_1` | `25` | `24` | `0` | `1` | `1866.00000000` |
| `3` | `Slitting_Line` | `25` | `24` | `0` | `1` | `253.00000000` |
| `4` | `EOT-5/6/7` | `25` | `24` | `0` | `1` | `47.18000000` |
| `5` | `PBL_2` | `21` | `19` | `1` | `1` | `145.00000000` |
| `6` | `PBL_1` | `25` | `24` | `0` | `1` | `314.00000000` |
| `7` | `New_office_light` | `25` | `24` | `0` | `1` | `20.91000000` |
| `8` | `Piler_Magnet_1&2` | `17` | `15` | `1` | `1` | `73.41000000` |
| `9` | `Unico_Drive_System` | `17` | `15` | `1` | `1` | `25.20000000` |
| `10` | `Lighiting_Panel` | `17` | `15` | `1` | `1` | `31.30000000` |
| `11` | `EOT-08` | `17` | `15` | `1` | `1` | `20.70000000` |
| `12` | `Press_400_Ton` | `17` | `15` | `1` | `1` | `147.50000000` |
| `13` | `MCC_1_Panel` | `17` | `15` | `1` | `1` | `88.50000000` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `17` | `15` | `1` | `1` | `70.00000000` |
| `15` | `Uncoiler+Leveller` | `17` | `15` | `1` | `1` | `74.00000000` |
| `16` | `WBL_1_Coil_Feed_Line` | `19` | `17` | `1` | `1` | `138.44000000` |
| `17` | `WBL_1_Press_500T` | `19` | `17` | `1` | `1` | `129.50000000` |
| `18` | `WBL_1_Feeder` | `19` | `17` | `1` | `1` | `42.00000000` |
| `19` | `WBL_AC_Panel` | `19` | `17` | `1` | `1` | `3.09000000` |
| `20` | `WBL_Magnetic_stacker` | `19` | `17` | `1` | `1` | `126.41000000` |
| `21` | `Tool_Room` | `25` | `24` | `0` | `1` | `5.40000000` |
| `23` | `EH_1` | `25` | `24` | `0` | `1` | `7.15000000` |
| `24` | `MBL` | `16` | `14` | `1` | `1` | `113.00000000` |
| `25` | `NBL_02` | `25` | `24` | `0` | `1` | `17.31000000` |
| `26` | `EOT-2/4` | `25` | `24` | `0` | `1` | `46.60000000` |
| `27` | `EOT-1/3` | `25` | `24` | `0` | `1` | `44.20000000` |
| `28` | `Air_Compressor_(SSC-1)` | `21` | `19` | `1` | `1` | `444.00000000` |
| `29` | `NBL_01` | `25` | `24` | `0` | `1` | `49.00000000` |
| `30` | `CTL` | `25` | `24` | `0` | `1` | `189.00000000` |
| `95` | `Utility_SSC_2` | `25` | `24` | `0` | `1` | `608.43000000` |
| `98` | `Utility_SSC_1` | `25` | `24` | `0` | `1` | `1914.50000000` |
| **Total** | **`30` clean meters** | **`639`** | **`593`** | **`16`** | **`30`** | `—` (not summed across meters pending SLD) |

*(Unrelated registry & legacy table counts also confirmed unchanged: `plants=1`, `telemetry_sources=1`, `engineering_units=29`, `measurement_parameters=26`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `electricity_measurements=1`, `electricity_readings=0`.)*

---

## 3. Git Status

- **Branch:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, `0` commits/pushes made)
- **Modified tracked files:**
  - `backend/app/schemas/cumulative_consumption.py`
  - `backend/app/services/cumulative_register.py`
  - `backend/app/services/telemetry_persistence.py`
  - `backend/scripts/run_plant_2011_historical_ingestion.py`
  - `backend/tests/test_plant_2011_ingestion_runner.py`
- **Untracked files:**
  - `backend/app/services/cumulative_persistence.py`
  - `backend/scripts/derive_plant_2011_cumulative_intervals.py`
  - `backend/scripts/register_plant_2011_energy_parameters.py`
  - `backend/tests/test_cumulative_persistence.py`
  - `backend/tests/test_plant_2011_energy_registration.py`
  - `docs/milestone_6_stage_6_*` reports (including `docs/milestone_6_stage_6_step_D_first_persistence_verification.md`)
  - `docs/phase-0-stabilization-report.md`
  - `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`

---

## 4. Conclusion

The first Step D persistence run against `utility_dashboard_test` inserted all **`639`** cumulative energy intervals (`593` `computed`, `16` `gap_computed`, `30` `no_baseline`) cleanly across the **`30`** approved Plant 2011 meters with 100% foreign-key traceability, zero duplicates, zero excluded-meter (`1`, `22`) intervals, and zero unintended side effects on existing telemetry. Stopped here awaiting authorization for the second-run PostgreSQL idempotency verification.
