# Milestone 5D — Plant 2011 Wave 1 Master-Data Registration Report

- **Date:** 2026-12-23
- **Git Branch & Checkpoint:** `main` (`6dcb583`)
- **Target Database:** `utility_dashboard_test` (`0006_telemetry_persistence`)
- **Assessment Reference:** [milestone_5C_plant2011_data_expansion_assessment.md](./milestone_5C_plant2011_data_expansion_assessment.md)
- **Status:** **PASS**

---

## 1. Preflight & Pre-Registration Backup

| Check | Verified Detail | Status |
|---|---|---|
| **Git Branch & State** | `main` (`6dcb583`), clean working tree aside from untracked `docs/milestone_5C_plant2011_data_expansion_assessment.md`, `docs/phase-0-stabilization-report.md`, and the Plant 2011 CSV/JSON directory | **PASS** |
| **Database Identity & Revision** | `SELECT current_database()` = `utility_dashboard_test`, Alembic revision = `0006_telemetry_persistence` | **PASS** |
| **Source CSV & JSON Hashes** | CSV SHA-256 `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`; JSON SHA-256 `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4` | **PASS** |
| **Pre-Registration Backup** | Custom-format archive `utility_dashboard_test_pre_5d_wave1_20261223.dump` (`145,297` bytes, `pg_dump -Fc`) | **PASS** |
| **Backup Verification (`pg_restore --list`)** | Exit code `0`, `193` non-comment TOC entries | **PASS** |
| **Existing Pilot Baseline** | Plant `2011`, source `SRC-PLANT2011-INFLUX-HIST`, `4` meters (`2`, `4`, `16`, `21`), `20` `meter_parameters`, `20` verified mappings, `1` job, `470` source observations, `470` canonical samples | **PASS** |

---

## 2. Meter Registration Results (`+27` Meters)

Registered via existing service-layer validation (`app.services.meters.create_meter` + `MeterCreate`) under `plant_id="2011"`, `utility_type="electricity"`, `scope_type="area"`, `parent_meter_id=None`, `area_id=None`, `include_in_plant_total=False`, `is_active=True`, preserving exact source meter names (including source spellings `10: Lighiting_Panel` and `14: MMC_2_Panel+OSL_Shear_Panel`):

- `3`: `Slitting_Line`
- `5`: `PBL_2`
- `6`: `PBL_1`
- `7`: `New_office_light`
- `8`: `Piler_Magnet_1&2`
- `9`: `Unico_Drive_System`
- `10`: `Lighiting_Panel`
- `11`: `EOT-08`
- `12`: `Press_400_Ton`
- `13`: `MCC_1_Panel`
- `14`: `MMC_2_Panel+OSL_Shear_Panel`
- `15`: `Uncoiler+Leveller`
- `17`: `WBL_1_Press_500T`
- `18`: `WBL_1_Feeder`
- `19`: `WBL_AC_Panel`
- `20`: `WBL_Magnetic_stacker`
- `22`: `Shade_Light`
- `23`: `EH_1`
- `24`: `MBL`
- `25`: `NBL_02`
- `26`: `EOT-2/4`
- `27`: `EOT-1/3`
- `28`: `Air_Compressor_(SSC-1)`
- `29`: `NBL_01`
- `30`: `CTL`
- `95`: `Utility_SSC_2`
- `98`: `Utility_SSC_1`

Meter ID `'1'` (`APFC_Slitting` / `WBL_1_Coil_Feed_Line` conflict) and blank `""` identities were excluded and remain unregistered.

---

## 3. Parameter & Mapping Registration Results (`+135` Parameters, `+135` Verified Mappings)

For each of the `27` newly registered meters, created `5` `meter_parameters` (`create_meter_parameter` + `MeterParameterCreate`) and `5` `verified` `meter_parameter_mappings` (`create_meter_parameter_mapping` + `MeterParameterMappingCreate`):

| Source Field | Canonical `parameter_code` | Unit | Reading Mode | Factor / Offset | Priority / Status | Tag Filters & Timestamp Convention |
|---|---|---|---|---|---|---|
| `ActivePowerAVG` | `active_power` | `kW` | `instantaneous` | `1` / `0` | `1` / `verified` | `{"companyId": "JBMGroup", "plantId": "2011"}` / `point_in_time`, `UTC` |
| `ReactivePowerAVG` | `reactive_power` | `kVAr` | `instantaneous` | `1` / `0` | `1` / `verified` | `{"companyId": "JBMGroup", "plantId": "2011"}` / `point_in_time`, `UTC` |
| `ApparentPowerAVG` | `apparent_power` | `kVA` | `instantaneous` | `1` / `0` | `1` / `verified` | `{"companyId": "JBMGroup", "plantId": "2011"}` / `point_in_time`, `UTC` |
| `PowerFactorAVG` | `power_factor` | `ratio` | `instantaneous` | `1` / `0` | `1` / `verified` | `{"companyId": "JBMGroup", "plantId": "2011"}` / `point_in_time`, `UTC` |
| `Frequency` | `frequency` | `Hz` | `instantaneous` | `1` / `0` | `1` / `verified` | `{"companyId": "JBMGroup", "plantId": "2011"}` / `point_in_time`, `UTC` |

- Source: `SRC-PLANT2011-INFLUX-HIST`, `source_measurement = "ENERGY_DATA/2011"`, `source_data_type = "float"`, `dedup_policy = "latest_wins"`, `expected_interval_seconds = None`, `freshness_stale_seconds = None`, `offline_timeout_seconds = None`.
- Existing catalog bounds preserved (`power_factor`: `-1` to `+1`; signed `active_power` and `reactive_power` preserved).
- Zero mappings created for `EnergyConsumption`, `MDI`, `Current*`, `Voltage*`, `THD_*`, `PhaseAngle*`, or `Temperature`.

---

## 4. Validation & Regression Test Results

### A. Live PostgreSQL Post-Registration Verification (`utility_dashboard_test`)
- Verified `31` active meters (`include_in_plant_total=False`, `parent_meter_id=None`, `area_id=None`, `scope_type="area"`), `155` unique `(meter_id, parameter_code)` pairs, and `155` active `verified` priority-`1` mappings without duplicates.
- Verified first `20` pilot mappings remain intact for meters `2`, `4`, `16`, and `21`.
- Ran `resolve_mapping_for_timestamp(..., timestamp=2026-12-20T12:00:00Z, source_id="SRC-PLANT2011-INFLUX-HIST")` across all **`155`** `meter_parameter_id` records: **`155 / 155` resolved cleanly**.
- Read-only `get_multi_meter_telemetry_series(..., plant_id="2011", parameter_code="active_power")` returned all `31` configured meters with the exact `94` existing pilot `active_power` points and `0` errors.

### B. Automated Test Suites (SQLite + Isolated `utility_dashboard_telemetry_test`)
Executed across `tests/test_telemetry_mapping_resolver.py`, `tests/test_meter_api.py`, `tests/test_plant_2011_ingestion_runner.py`, `tests/test_telemetry_queries.py`, and `tests/test_telemetry_queries_api.py`:
- **Result:** **`32 passed, 0 failed, 0 skipped`** (`1` FastAPI `TestClient`/`httpx` deprecation warning) in `7.78s`.
- Verified `utility_dashboard_telemetry_test` returned to `0` rows after test teardown.

---

## 5. Before / After Database Counts (`utility_dashboard_test`)

| Table | Before (Milestone 5C) | After (Milestone 5D) | Change |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `meters` | `4` | **`31`** | **`+27`** |
| `meter_parameters` | `20` | **`155`** | **`+135`** |
| `meter_parameter_mappings` | `20` | **`155`** | **`+135`** |
| `telemetry_ingestion_jobs` | `1` | `1` | `0` |
| `telemetry_source_observations` | `470` | `470` | `0` |
| `normalized_telemetry_samples` | `470` | `470` | `0` |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `0` | `0` | `0` |
| `electricity_measurements` (legacy) | `1` | `1` | `0` |
| `electricity_readings` (legacy) | `0` | `0` | `0` |

---

## 6. Safeguards & Confirmation

- **Zero Telemetry Ingestion:** Zero new ingestion jobs, source observations, normalized samples, cumulative intervals, or quarantine rows created; existing `470` canonical pilot samples are completely untouched.
- **Unmodified Code & Files:** Zero application source files, ingestion runner files, Alembic migrations, frontend files, `.env`, or Plant 2011 CSV/JSON source files were modified.
- **Git State:** Uncommitted docs only (`docs/milestone_5C_plant2011_data_expansion_assessment.md`, `docs/milestone_5D_plant2011_wave1_master_data_registration_report.md`, plus preserved pre-existing untracked `docs/phase-0-stabilization-report.md` and Plant 2011 dataset folder); nothing staged, committed, or pushed.

---

## 7. Deviations or Blockers

- **Deviations:** None (`pg_dump`/`pg_restore` were invoked from the local PostgreSQL `Program Files` installation directory because PostgreSQL client binaries were not on default shell `PATH`).
- **Blockers:** None for Wave 1 registration. Next controlled historical ingestion (`+2,850` Wave 1 observations across the `27` new meters) awaits Milestone 5E authorization.
