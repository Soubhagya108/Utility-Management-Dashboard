# Milestone 6 — Stage 6 / Step C1 Final Review: Historical Energy Consumption Dry-Run

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Review Mode:** Strictly Read-Only Verification (zero code changes, zero mapping changes, zero database writes, zero Step C2 execution, zero Git commits/pushes)
- **Target Database Verified:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)
- **Artifacts Reviewed:**
  - `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv`
  - `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json`
  - `backend/scripts/register_plant_2011_energy_parameters.py`
  - `backend/scripts/run_plant_2011_historical_ingestion.py`
  - `backend/app/services/cumulative_register.py`
  - `backend/app/services/telemetry_csv_replay.py`
  - `docs/milestone_6_stage_6_cumulative_energy_implementation_design.md`
  - `docs/milestone_6_stage_6_step_B_energy_meter_registration_report.md`
  - `docs/milestone_6_stage_6_step_C1_energy_ingestion_dry_run_report.md`
- **Final Recommendation for Step C2:** **`GO`**

---

## Executive Summary

All eight independent verification checks pass against the source CSV export, backend cumulative-register engine, Step C1 dry-run output (`--scope wave1_energy --net-new-only --expected-net-new-count 639`), and live PostgreSQL state (`utility_dashboard_test`):

| Check # | Verification Point | Verified Result | Status |
|---:|---|---|---|
| 1 | Exact `EnergyConsumption` row count in source CSV | **`689`** rows (`0` other `*energy*` fields) out of `30,359` total CSV rows | PASS |
| 2 | Meter-wise row counts & excluded-row reasons | **`639`** clean rows across `30` meters + **`50`** excluded energy rows (`25` `1\|APFC_Slitting` + `25` `22\|Shade_Light`), reconciled cleanly with `29,720` total out-of-scope CSV rows (`639 + 29,720 = 30,359`) | PASS |
| 3 | Source readings mapped to `kWh` | `30 / 30` mappings (`id` `249–278`) map `source_field='EnergyConsumption'`, `source_unit_code='kWh'` -> `target_unit_code='kWh'` (`factor=1`, `offset=0`, `mapping_status='verified'`); `639 / 639` dry-run mapping resolution | PASS |
| 4 | Exactly `30` approved meters included | `meter_parameters` (`parameter_code='energy_consumption'`) contains `30` active rows across `30` distinct meters (`2..21, 23..30, 95, 98`); dry-run `per_meter_counts` matches the exact `30` IDs | PASS |
| 5 | Meter `1` & Meter `22` excluded from official energy calculations | `0` `energy_consumption` `meter_parameters` rows for `'1'` or `'22'`; `0` observations submitted for `'1'` or `'22'` in `wave1_energy`; quarantined/excluded cleanly | PASS |
| 6 | Long-gap readings NOT interpolated or distributed across missing hours | Verified in `cumulative_register.py` (`compute_cumulative_consumption`) and live-tested on `M24` (`MBL`, `10h` gap): single span `delta = curr - prev` with zero synthetic hourly intervals and zero proration | PASS |
| 7 | `gap_computed` distinguished from normal 1h consumption | `gap_computed` (`LONG_DATA_GAP_SPAN`, flag `LONG_DATA_GAP`, `16` intervals) strictly separated from `computed` (`NORMAL_INCREMENT` / `ZERO_INCREMENT`, `593` intervals) and `no_baseline` (`30`) | PASS |
| 8 | Dry-run did not change PostgreSQL data | Pre- and post-dry-run counts in `utility_dashboard_test` are identical: `normalized_telemetry_samples = 5,312` (`0` `energy_consumption` samples), `cumulative_register_intervals = 0`, `telemetry_ingestion_jobs = 4`, `quarantined_telemetry_records = 50` | PASS |

---

## 1. Exact `EnergyConsumption` Row Count in Source CSV

Direct inspection of `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv` (`SHA-256: 2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`):

- **Total CSV data rows:** `30,359`
- **CSV headers:** `time_utc`, `measurement`, `meter_id`, `meter_name`, `field`, `value`, `other_tags_json`
- **Distinct `*energy*` fields in CSV:** `["EnergyConsumption"]` (no other energy field exists)
- **Exact `EnergyConsumption` rows:** **`689`**
- **Distinct `(meter_id, meter_name)` pairs in `EnergyConsumption`:** **`32`** (`30` approved meters + `1|APFC_Slitting` + `22|Shade_Light`)
- **Timestamp coverage (`time_utc`):** `25` distinct UTC timestamps from `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z` (`24` top-of-hour UTC ticks) plus trailing partial timestamp `2026-12-21T07:08:26Z` (`+506s`)
- **Approved-cohort data hygiene (`639` rows):** `0` missing/blank values, `0` non-numeric values, `0` non-finite values, `0` negative values, `0` duplicate `(meter_id, time_utc)` keys.

---

## 2. Meter-Wise Row Counts and Excluded-Row Reasons

### 2.1 Complete Meter-Wise CSV Counts for `EnergyConsumption` (`32` Identities = `689` Rows)

| Meter ID | Meter Name | CSV `EnergyConsumption` Rows | Step C1 Scope Status | Notes / Exclusion Reason |
|---:|---|---:|---|---|
| `1` | `APFC_Slitting` | `25` | Excluded (`unmapped_meter`) | Unregistered Meter `1` identity (frozen `199517.8` across all `25` timestamps; conflicting `('1', 'WBL_1_Coil_Feed_Line')` exists elsewhere in CSV) |
| `2` | `Plant_SSC_1` | `25` | Included | Full `25`-timestamp coverage |
| `3` | `Slitting_Line` | `25` | Included | Full `25`-timestamp coverage (`8` zero-delta intervals) |
| `4` | `EOT-5/6/7` | `25` | Included | Full `25`-timestamp coverage |
| `5` | `PBL_2` | `21` | Included | Contains `1 × 5h` gap |
| `6` | `PBL_1` | `25` | Included | Full `25`-timestamp coverage (`2` zero-delta intervals) |
| `7` | `New_office_light` | `25` | Included | Full `25`-timestamp coverage |
| `8` | `Piler_Magnet_1&2` | `17` | Included | Contains `1 × 7h` gap |
| `9` | `Unico_Drive_System` | `17` | Included | Contains `1 × 7h` gap |
| `10` | `Lighiting_Panel` | `17` | Included | Contains `1 × 7h` gap |
| `11` | `EOT-08` | `17` | Included | Contains `1 × 7h` gap |
| `12` | `Press_400_Ton` | `17` | Included | Contains `1 × 7h` gap |
| `13` | `MCC_1_Panel` | `17` | Included | Contains `1 × 7h` gap |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `17` | Included | Contains `1 × 7h` gap |
| `15` | `Uncoiler+Leveller` | `17` | Included | Contains `1 × 7h` gap |
| `16` | `WBL_1_Coil_Feed_Line` | `19` | Included | Contains `1 × 7h` gap |
| `17` | `WBL_1_Press_500T` | `19` | Included | Contains `1 × 7h` gap |
| `18` | `WBL_1_Feeder` | `19` | Included | Contains `1 × 7h` gap |
| `19` | `WBL_AC_Panel` | `19` | Included | Contains `1 × 7h` gap |
| `20` | `WBL_Magnetic_stacker` | `19` | Included | Contains `1 × 7h` gap |
| `21` | `Tool_Room` | `25` | Included | Full `25`-timestamp coverage |
| `22` | `Shade_Light` | `25` | Excluded (`unmapped_meter`) | Excluded from Step B official KPI registration due to Y-phase PT sensing loss / invalid electrical baselines |
| `23` | `EH_1` | `25` | Included | Full `25`-timestamp coverage |
| `24` | `MBL` | `16` | Included | Contains `1 × 10h` gap (`2026-12-20T16:00:00Z -> 2026-12-21T02:00:00Z`) |
| `25` | `NBL_02` | `25` | Included | Full `25`-timestamp coverage |
| `26` | `EOT-2/4` | `25` | Included | Full `25`-timestamp coverage |
| `27` | `EOT-1/3` | `25` | Included | Full `25`-timestamp coverage |
| `28` | `Air_Compressor_(SSC-1)` | `21` | Included | Contains `1 × 5h` gap |
| `29` | `NBL_01` | `25` | Included | Full `25`-timestamp coverage |
| `30` | `CTL` | `25` | Included | Full `25`-timestamp coverage |
| `95` | `Utility_SSC_2` | `25` | Included | Full `25`-timestamp coverage |
| `98` | `Utility_SSC_1` | `25` | Included | Full `25`-timestamp coverage |
| **Totals** | **`32` CSV identities (`30` approved + `2` excluded)** | **`689`** | **`639` Included / `50` Excluded** | `14×25 + 2×21 + 5×19 + 8×17 + 1×16 = 639`; excluded `2×25 = 50` |

### 2.2 Full Reconciliation of All `30,359` CSV Rows in `--scope wave1_energy` Dry-Run

| Dry-Run Bucket | CSV Row Count | Breakdown & Reason |
|---|---:|---|
| Included (`normalized`, `pilot_usable_count`) | **`639`** | `EnergyConsumption` across the `30` approved clean meters |
| `excluded_out_of_scope` (`unmapped_field`) | `27,495` | Non-`EnergyConsumption` fields across the `30` approved meters |
| `excluded_out_of_scope` (`unmapped_meter`) | `2,175` | Meter `22` `Shade_Light` (`25` `EnergyConsumption` + `1,075` other fields = `1,100`) + Meter `1` `APFC_Slitting` (`25` `EnergyConsumption` + `1,050` other fields = `1,075`) |
| `excluded_out_of_scope` (`conflicting_meter_identity`) | `25` | `('1', 'WBL_1_Coil_Feed_Line')` (`MDI` field conflict) |
| `excluded_out_of_scope` (`missing_meter_identity`) | `25` | Blank `('', '')` identity rows |
| **Total CSV Rows Reconciled** | **`30,359`** | `639 + 29,720 = 30,359` (`outside_window_rows = 0`) |

---

## 3. Confirmation of `kWh` Unit Mapping

Direct PostgreSQL query against `utility_dashboard_test` verified:

- **`meter_parameters` (`parameter_code = 'energy_consumption'`):**
  - Count: **`30`** (`id` `249` through `278`, `distinct_meters = 30`)
  - `target_unit_code = 'kWh'`
  - `reading_mode = 'cumulative_register'`
  - `reset_policy = 'flag_unavailable'`
  - `register_max_value IS NULL`
  - `dedup_policy = 'latest_wins'`
  - `is_active = true`
- **`meter_parameter_mappings` (for the same `30` `meter_parameters`):**
  - Count: **`30`** (`id` `249` through `278`)
  - `source_field = 'EnergyConsumption'`
  - `source_unit_code = 'kWh'`
  - `conversion_factor = 1`
  - `conversion_offset = 0`
  - `mapping_status = 'verified'`
  - `is_active = true`
- **Dry-run execution verification:** `mapping_resolution_failures = 0`, `pilot_normalized_count = 639`, `per_parameter_counts = {"energy_consumption": 639}` — all `639` source readings resolved and normalized cleanly to **`kWh`**.

---

## 4. Confirmation of Exactly `30` Approved Meters

Both PostgreSQL master-data inspection and live dry-run output confirm the exact same `30`-meter set (`count = 30`):

`2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 23, 24, 25, 26, 27, 28, 29, 30, 95, 98`

- `telemetry_ingestion_runner` submitted `per_meter_counts` with exactly those `30` meter keys, totaling `639` observations.

---

## 5. Confirmation that Meter `1` and Meter `22` Are Excluded from Official Energy Calculations

1. **Master-Data Exclusion:** Direct SQL query filtering `parameter_code = 'energy_consumption'` and `meter_id IN ('1', '22')` returned **`0`** rows.
2. **Runner & Adapter Exclusion:**
   - Meter `1` (`APFC_Slitting` and `WBL_1_Coil_Feed_Line`) is unregistered and is routed to `excluded_reason_counts` (`unmapped_meter` / `conflicting_meter_identity`), never entering `normalized_telemetry_samples`.
   - Meter `22` (`Shade_Light`) is registered for diagnostics on prior electrical parameters only (`voltage_p2n` / `voltage_p2p` marked non-usable), has **zero** `energy_consumption` parameter registration (`meter_parameters`) or mapping (`meter_parameter_mappings`), and its `25` `EnergyConsumption` CSV rows are excluded under `unmapped_meter` during `--scope wave1_energy`.
3. **Downstream Protection:** Because `normalized_telemetry_samples` for `energy_consumption` will never contain Meter `1` or Meter `22` rows (and `_check_counter_validity` in `cumulative_register.py` also requires `is_usable_for_official_kpi=True`), neither meter can form baselines or enter official `cumulative_register_intervals` or KPI totals.

---

## 6. Confirmation that Long-Gap Readings Are NOT Interpolated or Distributed

Verified both in source code (`backend/app/services/cumulative_register.py`, `compute_cumulative_consumption`) and by executing `compute_cumulative_consumption` directly against the actual CSV rows of Meter `24` (`MBL`, `16` readings, `1 × 10h` outage):

- **Actual `M24` gap transition produced by `compute_cumulative_consumption` (`policy = CumulativeDeltaPolicy(max_gap_seconds=3600)`):**
  - `previous_timestamp_utc`: `2026-12-20T16:00:00Z` (`previous_value`: `1157766.0`)
  - `current_timestamp_utc`: `2026-12-21T02:00:00Z` (`current_value`: `1157772.0`)
  - `interval_start_utc`: `2026-12-20T16:00:00Z`, `interval_end_utc`: `2026-12-21T02:00:00Z`
  - `consumption_delta`: `6.0` kWh (`1157772.0 - 1157766.0`)
  - `calculation_status`: `"gap_computed"`
  - `diagnostic_code`: `"LONG_DATA_GAP_SPAN"`
  - `diagnostic_flags`: `["LONG_DATA_GAP"]`
  - `reason`: `"Cumulative consumption 6.0 kWh computed across long data gap (36000.0s > max_gap_seconds=3600s)."`
- **No synthetic intervals & no distribution:** `16` input readings produced exactly `16` interval outputs (`1` `no_baseline` + `14` `computed` + `1` `gap_computed`). No intermediate synthetic hourly timestamps (`17:00Z..01:00Z`) were generated, and `6.0 kWh` was **never** divided or prorated across the `10` missing hours.

---

## 7. Confirmation that `gap_computed` Is Distinguished from Normal One-Hour Consumption

In `cumulative_register.py` (`compute_cumulative_consumption`), when `gap_seconds > max_gap_seconds` (`3600` seconds), `is_long_gap` switches both status and diagnostics away from normal contiguous intervals:

| Transition Category | `calculation_status` | `diagnostic_code` | `diagnostic_flags` | Live Step C1 Dry-Run Count (`639` Points) |
|---|---|---|---|---:|
| First valid sample (baseline anchor) | `no_baseline` | `FIRST_READING_NO_BASELINE` | `[]` | **`30`** |
| Contiguous `3600s` (`1h`) + trailing `506s` slices (positive delta) | `computed` | `NORMAL_INCREMENT` | `[]` | **`530`** (`503` 1h + `27` `506s`) |
| Contiguous `3600s` (`1h`) + trailing `506s` slices (zero delta) | `computed` | `ZERO_INCREMENT` | `[]` | **`63`** (`60` 1h + `3` `506s`) |
| Multi-hour communication gaps (`gap_seconds > 3600`) | `gap_computed` | `LONG_DATA_GAP_SPAN` | `["LONG_DATA_GAP"]` | **`16`** (`2 × 5h`, `13 × 7h`, `1 × 10h`) |
| Unusable / invalid / unresolved / negative resets | `unresolved` | (error/exclusion code) | (diagnostic flags) | **`0`** |

This explicit separation enables downstream Step D/E query services to include/flag `gap_computed` transparently in period summaries (reporting `has_gap_intervals` / `PERIOD_CONTAINS_COMMUNICATION_GAPS` without extrapolating) while keeping hourly-rate and `Peak Hour` attribution strictly limited to clean contiguous intervals.

---

## 8. Confirmation that Dry-Run Did Not Change PostgreSQL Data

Live read-only SQL checks against `utility_dashboard_test` executed **before and after** re-running the Step C1 dry-run (`.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1_energy --net-new-only --expected-net-new-count 639`) confirmed zero PostgreSQL modifications:

| Table | Before Live Dry-Run | After Live Dry-Run | Expected Delta (`0`) |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `26` | `26` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `278` | `278` | `0` |
| `meter_parameter_mappings` | `278` | `278` | `0` |
| `telemetry_ingestion_jobs` | `4` | `4` | `0` |
| `telemetry_source_observations` | `5,312` | `5,312` | `0` |
| `normalized_telemetry_samples` (all parameters) | `5,312` | `5,312` | `0` |
| `normalized_telemetry_samples` (`energy_consumption` only) | `0` | `0` | `0` |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `50` | `50` | `0` |
| `electricity_measurements` / `electricity_readings` | `1` / `0` | `1` / `0` | `0` / `0` |

Persisted `normalized_telemetry_samples` breakdown remains untouched at exactly `664` rows for each of the `8` previously ingested parameters (`active_power`, `apparent_power`, `current`, `frequency`, `power_factor`, `reactive_power`, `voltage_p2n`, `voltage_p2p`; `8 × 664 = 5,312`).

---

## Final Recommendation for Step C2

### **Verdict: `GO`**

Step C1 dry-run validation passes every readiness, unit-mapping, cohort-exclusion, gap-handling, and non-persistence requirement:
1. Exactly **`639`** clean `EnergyConsumption` observations across the **`30`** approved meters are verified, mapped 1:1 to **`kWh`**, and conflict-free (`0` duplicates, `0` negative readings, `0` mapping failures).
2. Meter **`1`** and Meter **`22`** are strictly excluded at both registration and dry-run runner boundaries.
3. Communication gaps are never interpolated or prorated and are explicitly isolated as `gap_computed` (`LONG_DATA_GAP_SPAN`, `16` intervals) separate from normal `computed` intervals (`593`).
4. PostgreSQL `utility_dashboard_test` remains unmodified (`5,312` existing samples, `0` energy samples, `0` cumulative intervals).

**Authorized Next Action (upon explicit Step C2 approval):** Create a fresh pre-Step-C2 PostgreSQL backup of `utility_dashboard_test`, then execute `--scope wave1_energy --net-new-only --expected-net-new-count 639 --persist` to ingest the `639` canonical `energy_consumption` samples into `normalized_telemetry_samples` (keeping `cumulative_register_intervals` deferred to Step D).
