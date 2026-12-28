# Milestone 6 — Stage 6 / Step B: Plant 2011 Cumulative Energy Meter Registration Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, uncommitted Step B script/tests/report only)
- **Target Database:** `utility_dashboard_test` (`Alembic 0006_telemetry_persistence`, zero migrations created or needed)
- **Pre-Registration Backup Archive:** `utility_dashboard_test_pre_6_6b_energy_reg_20261225.dump` (`529,622` bytes, `pg_dump -Fc`, verified via `pg_restore --list` with exit code `0` and `193` TOC entries, stored outside repository)
- **Status:** **PASS**

---

## 1. Files Inspected and Added/Modified

### 1.1 Existing Files Inspected (Read-Only, Unmodified)
- `backend/app/services/meters.py` (`create_meter_parameter`, `create_meter_parameter_mapping`, `_validate_meter_parameter_contract`)
- `backend/app/schemas/meter.py` (`MeterParameterCreate`, `MeterParameterMappingCreate`, `validate_cumulative_parameter_settings`, `validate_mapping_completeness`)
- `backend/app/services/telemetry_mapping_resolver.py` (`resolve_mapping_for_timestamp`)
- `backend/app/services/cumulative_register.py` (`compute_meter_parameter_cumulative_consumption`)
- `backend/scripts/run_plant_2011_historical_ingestion.py` (`EXPECTED_DB_NAME`, `EXPECTED_ALEMBIC_REVISION`, `EXPECTED_PLANT_ID`, `EXPECTED_SOURCE_ID`, `EXPECTED_MEASUREMENT`, `VOLTAGE_CLEAN_METER_NAMES`, `VOLTAGE_EXCLUDED_METER_IDS`)

### 1.2 New Files Created (Step B Only)
- `backend/scripts/register_plant_2011_energy_parameters.py`
- `backend/tests/test_plant_2011_energy_registration.py`
- `docs/milestone_6_stage_6_step_B_energy_meter_registration_report.md`

*(Zero core application services, models, schemas, Alembic migrations, existing scripts, or frontend files were modified.)*

---

## 2. Registration Approach

`backend/scripts/register_plant_2011_energy_parameters.py` (`register_plant_2011_energy_parameters`) reuses the existing master-data validation and persistence layer strictly without creating a parallel insertion mechanism:
1. Validates database identity (`utility_dashboard_test`), Alembic revision (`0006_telemetry_persistence`), active plant `"2011"`, active source `"SRC-PLANT2011-INFLUX-HIST"`, active unit `"kWh"` (`quantity_type="energy"`), and active parameter `"energy_consumption"` (`value_semantics="cumulative_register"`).
2. Verifies all `30` approved operational Plant 2011 meters exist cleanly and ensures non-approved meters (including Meter `"22"` `Shade_Light` and unregistered Meter `"1"`) have zero `energy_consumption` rows.
3. For each approved meter lacking `energy_consumption`, delegates persistence to existing `app.services.meters.create_meter_parameter(...)` (`MeterParameterCreate`) and `app.services.meters.create_meter_parameter_mapping(...)` (`MeterParameterMappingCreate`).
4. On subsequent runs, verifies existing `MeterParameter` and active priority-`1` `MeterParameterMapping` records against the approved contract (raising `MasterDataValidationError` on drift) and skips inserts cleanly (`parameters_created = 0`, `mappings_created = 0`).
5. Runs post-apply resolution verification via `resolve_mapping_for_timestamp(..., timestamp=2026-12-20T12:00:00Z, source_id="SRC-PLANT2011-INFLUX-HIST")` across all `30` `meter_parameter_id` records (`30 / 30` resolved).

---

## 3. Approved Configuration & Registered Meter Inventory (`30` Meters)

### 3.1 Applied Contract & Mapping Configuration

| Field | Configured Value |
|---|---|
| `parameter_code` | `"energy_consumption"` |
| `target_unit_code` | `"kWh"` |
| `reading_mode` | `"cumulative_register"` |
| `reset_policy` | `"flag_unavailable"` |
| `register_max_value` / `rollover_threshold_ratio` | `NULL` / `NULL` (no invented hardware register maximum) |
| `dedup_policy` | `"latest_wins"` |
| `boundary_tolerance_seconds` / `expected_interval_seconds` / `freshness_stale_seconds` / `offline_timeout_seconds` | `NULL` (matches existing Plant 2011 registration defaults) |
| `source_id` / `source_measurement` / `source_field` | `"SRC-PLANT2011-INFLUX-HIST"` / `"ENERGY_DATA/2011"` / `"EnergyConsumption"` |
| `source_tag_filters` | `{"companyId": "JBMGroup", "plantId": "2011"}` |
| `source_data_type` / `source_unit_code` | `"float"` / `"kWh"` |
| `conversion_factor` / `conversion_offset` | `1` / `0` (verified 1.0x kWh parity; no invented CT/PT scaling) |
| `priority` / `mapping_status` / `is_active` | `1` / `"verified"` / `True` |
| `timestamp_convention` / `source_timestamp_tz` | `"point_in_time"` / `"UTC"` |

### 3.2 Registered Meter Cohort (`meter_parameter_id` `249–278`, `mapping_id` `249–278`)

- **Approved & Registered (`30` meters):** `2` (`Plant_SSC_1`), `3` (`Slitting_Line`), `4` (`EOT-5/6/7`), `5` (`PBL_2`), `6` (`PBL_1`), `7` (`New_office_light`), `8` (`Piler_Magnet_1&2`), `9` (`Unico_Drive_System`), `10` (`Lighiting_Panel`), `11` (`EOT-08`), `12` (`Press_400_Ton`), `13` (`MCC_1_Panel`), `14` (`MMC_2_Panel+OSL_Shear_Panel`), `15` (`Uncoiler+Leveller`), `16` (`WBL_1_Coil_Feed_Line`), `17` (`WBL_1_Press_500T`), `18` (`WBL_1_Feeder`), `19` (`WBL_AC_Panel`), `20` (`WBL_Magnetic_stacker`), `21` (`Tool_Room`), `23` (`EH_1`), `24` (`MBL`), `25` (`NBL_02`), `26` (`EOT-2/4`), `27` (`EOT-1/3`), `28` (`Air_Compressor_(SSC-1)`), `29` (`NBL_01`), `30` (`CTL`), `95` (`Utility_SSC_2`), `98` (`Utility_SSC_1`).
- **Explicitly Excluded (`2`):**
  - Meter `22` (`Shade_Light`): **Zero** `energy_consumption` registrations created (`m22_energy_cnt = 0`). Existing `25` `voltage_p2n` and `25` `voltage_p2p` diagnostic `invalid` (`is_usable_for_official_kpi=False`) rows and `50` quarantine audit rows remain untouched.
  - Meter `1` (`APFC_Slitting` / `WBL_1_Coil_Feed_Line` conflict) and blank `""`: Unregistered and excluded.

---

## 4. Execution & Database Verification (`utility_dashboard_test`)

### 4.1 Dry-Run, Controlled Apply, and Idempotent Rerun

1. **Dry-Run (`--mode dry-run`):** `approved_meter_count=30`, `parameters_created=30`, `mappings_created=30`, `dry_run=true` (`0` DB writes).
2. **First Apply (`--mode apply --confirm REGISTER-PLANT-2011-ENERGY`):** `parameters_created=30`, `parameters_existing=0`, `mappings_created=30`, `mappings_existing=0`, `resolver_verified_count=30`.
3. **Second Apply (Live Idempotency Check):** `parameters_created=0`, `parameters_existing=30`, `mappings_created=0`, `mappings_existing=30`, `resolver_verified_count=30` (`0` duplicate rows created).

### 4.2 Before / After Table Counts & Existing Parameter Parity

| Table | Before Step B | After Step B | Delta |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `26` | `26` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `248` | **`278`** | **`+30`** |
| `meter_parameter_mappings` | `248` | **`278`** | **`+30`** |
| `telemetry_ingestion_jobs` | `4` | `4` | `0` |
| `telemetry_source_observations` | `5,312` | `5,312` | `0` |
| `normalized_telemetry_samples` | `5,312` | `5,312` | `0` |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `50` | `50` | `0` |

**Existing 8 Electricity Parameters & Hierarchy Parity:**
- All `8` pre-existing mapped electricity parameters (`active_power`, `apparent_power`, `current`, `frequency`, `power_factor`, `reactive_power`, `voltage_p2n`, `voltage_p2p`) retain exact `31` `meter_parameters`, `31` `meter_parameter_mappings`, and `664` `normalized_telemetry_samples` each (`0` mutations).
- `energy_consumption` holds `30` `meter_parameters` (`cumulative_register`, `kWh`, `flag_unavailable`, `latest_wins`), `30` verified `meter_parameter_mappings`, and `0` ingested telemetry samples (`cumulative_register_intervals = 0`).
- All `31` registered meters preserve `include_in_plant_total = False` (`SUM = 0`) and `parent_meter_id = NULL` (`COUNT = 0`).

---

## 5. Automated Test Verification

| Execution Command (from `backend/`) | Result | Notes |
|---|---|---|
| `.\.venv\Scripts\python.exe -m pytest tests/test_plant_2011_energy_registration.py tests/test_cumulative_register.py tests/test_master_data_models.py tests/test_telemetry_mapping_resolver.py tests/test_plant_2011_ingestion_runner.py -v` | **`30 passed, 2 skipped, 0 failed`** (`34.46s`) | Skipped tests are PostgreSQL-specific tests requiring `DATABASE_URL` / `TEST_POSTGRES_URL` inside sandboxed pytest (`test_postgresql_master_data_schema_and_constraints_when_configured`, `test_postgres_runner_wrong_db_persist_470_and_idempotent_replay`). |
| `.\.venv\Scripts\python.exe -m pytest tests/test_meter_api.py -v` | **`6 passed, 0 failed, 0 skipped`** (`1.86s`) | Executed outside sandbox for FastAPI `TestClient` loopback socket support. |
| **Combined Verification Total** | **`36 passed, 2 skipped, 0 failed`** | Verified compatibility of new `energy_consumption` registration with `compute_meter_parameter_cumulative_consumption(...)`. |

---

## 6. Unresolved Issues, Warnings, & Git Verification

- **Meter `22` (`Shade_Light`) & SLD Hierarchy:** Meter `22` remains excluded from official energy KPI registration pending Y-phase voltage sensing repair (`VoltageP2NY ≈ 0.06 V`) and engineering sign-off; Plant-wide energy summation remains blocked (`include_in_plant_total = False`).
- **Historical Data Status:** No historical `EnergyConsumption` observations or cumulative intervals were ingested in Step B (deferred strictly to Step C/D upon approval).
- **Git Status Before & After:**
  - Before Step B: Branch `feat/plant2011-current-integration` at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, `0` modified tracked files, only design/audit docs & dataset directory untracked.
  - After Step B: Same branch and commit (`fcf5703`), `0` modified tracked files, nothing committed or pushed, and only the three Step B deliverables added untracked (`backend/scripts/register_plant_2011_energy_parameters.py`, `backend/tests/test_plant_2011_energy_registration.py`, `docs/milestone_6_stage_6_step_B_energy_meter_registration_report.md`).
