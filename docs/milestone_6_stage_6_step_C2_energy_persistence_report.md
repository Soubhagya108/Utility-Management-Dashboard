# Milestone 6 — Stage 6 / Step C2: Historical Energy Consumption Persistence Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Target Database:** `utility_dashboard_test` (`postgresql+psycopg://utility_app:***@localhost:5432/utility_dashboard_test`, Alembic `0006_telemetry_persistence`)
- **Pre-Persistence Backup Archive:** `utility_dashboard_test_pre_6_6c2_energy_persist_20261225.dump` (`530,573` bytes, `pg_dump -Fc` exit code `0`, `pg_restore --list` exit code `0`, `193` TOC entries, stored outside repository)
- **Overall Step C2 Status:** **COMPLETED / VERIFIED**

---

## 1. Pre-Execution Preflight & Safeguards

1. **Backup Created & Verified:** `utility_dashboard_test_pre_6_6c2_energy_persist_20261225.dump` (`530,573` bytes, `pg_dump -Fc`, `pg_restore --list` verified `193` entries, `rc = 0`).
2. **Database & Schema Verified:** Connected to `utility_dashboard_test` at Alembic revision `0006_telemetry_persistence`. No migrations, schema changes, or frontend changes were made.
3. **Energy Master-Data Mappings Confirmed:** Exactly **`30`** active `meter_parameters` (`id` `249–278`, `parameter_code='energy_consumption'`, `target_unit_code='kWh'`, `reading_mode='cumulative_register'`) and **`30`** active `meter_parameter_mappings` (`id` `249–278`, `source_field='EnergyConsumption'`, `source_unit_code='kWh'`, `conversion_factor=1`, `conversion_offset=0`, `mapping_status='verified'`).
4. **Pre-Persistence Dry-Run Passed:**
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1_energy --net-new-only --expected-net-new-count 639
   ```
   - Exit code: `0` (`persisted_to_database = false`)
   - `pilot_records_submitted = 639`, `pilot_normalized_count = 639`, `pilot_usable_count = 639`, `new_eligible_sample_count = 639`
   - `mapping_resolution_failures = 0`, `fingerprint_collisions = 0`, `canonical_key_collisions = 0`, `pilot_genuine_quarantined_count = 0`
   - `cumulative_validation_status_counts = {"computed": 593, "gap_computed": 16, "no_baseline": 30}`

---

## 2. Historical Persistence Execution

The existing runner (`backend/scripts/run_plant_2011_historical_ingestion.py`) implements persistence via `--mode persist --confirm INGEST-PLANT-2011-PILOT`. Executed against `utility_dashboard_test`:

```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1_energy --mode persist --confirm INGEST-PLANT-2011-PILOT --net-new-only --expected-net-new-count 639
```

### Runner Execution Summary
- **Exit Code:** `0` (`persisted_to_database = true`)
- **CSV / JSON SHA-256 Verified:**
  - CSV (`30,359` rows): `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`
  - JSON: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`
- **Persistence Job (`telemetry_ingestion_jobs.id = 5`):**
  - `source_id = "SRC-PLANT2011-INFLUX-HIST"`, `plant_id = "2011"`, `job_type = "csv_replay"`, `ingestion_mode = "persist"`, `status = "completed"`, `retry_attempts = 0`
  - `total_records_scanned = 639`
  - `observations_inserted = 639` (`observations_deduplicated = 0`)
  - `canonical_inserted = 639` (`canonical_updated = 0`, `canonical_conflicted = 0`)
  - `accepted_count = 639`, `rejected_count = 0`, `quarantined_inserted = 0`, `quarantined_deduplicated = 0`
  - `locked_meter_parameter_ids = [249..278]` (`30` IDs)
- **Out-of-Scope CSV Rows Preserved Outside DB Writes (`29,720`):**
  - `unmapped_field = 27,495`, `unmapped_meter = 2,175` (includes excluded Meter `1` `APFC_Slitting` and Meter `22` `Shade_Light`), `conflicting_meter_identity = 25`, `missing_meter_identity = 25`.

---

## 3. Before / After Database Verification (`utility_dashboard_test`)

### 3.1 Table Row Counts

| Table | Before Step C2 | After Step C2 | Delta |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `26` | `26` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `278` | `278` | `0` |
| `meter_parameter_mappings` | `278` | `278` | `0` |
| `telemetry_ingestion_jobs` | `4` | `5` | **`+1`** (`job_id=5`) |
| `telemetry_source_observations` | `5,312` | `5,951` | **`+639`** |
| `normalized_telemetry_samples` | `5,312` | `5,951` | **`+639`** |
| `cumulative_register_intervals` | `0` | `0` | **`0`** |
| `quarantined_telemetry_records` | `50` | `50` | **`0`** |
| `electricity_measurements` / `electricity_readings` | `1` / `0` | `1` / `0` | `0` / `0` |

### 3.2 Canonical Samples by Parameter (Existing Parameters Preserved Unchanged)

| Parameter Code | Sample Count | Official KPI Usable Count | Status vs Before Step C2 |
|---|---:|---:|---|
| `active_power` | `664` | `664` | Unchanged |
| `apparent_power` | `664` | `664` | Unchanged |
| `current` | `664` | `664` | Unchanged |
| `energy_consumption` | **`639`** | **`639`** | **Newly Persisted (`+639`, `target_unit_code='kWh'`, `quality_status='valid'`)** |
| `frequency` | `664` | `664` | Unchanged |
| `power_factor` | `664` | `664` | Unchanged |
| `reactive_power` | `664` | `664` | Unchanged |
| `voltage_p2n` | `664` | `639` | Unchanged (`25` Meter `22` invalid diagnostics preserved) |
| `voltage_p2p` | `664` | `639` | Unchanged (`25` Meter `22` invalid diagnostics preserved) |
| **Total** | **`5,951`** | **`5,901`** | **`+639`** |

### 3.3 Energy Meter Representation (`30` Meters = `639` Samples)

- Distinct meters with `energy_consumption` samples: **`30`** (`2..21, 23..30, 95, 98`).
- Excluded meters with `energy_consumption` samples (`1` and `22`): **`0`**.
- Duplicate keys (`(meter_parameter_id, timestamp_utc)` and `(meter_id, parameter_code, timestamp_utc)`): **`0`**.

| Meter ID | Meter Name | Persisted Samples | Min Register (`kWh`) | Max Register (`kWh`) |
|---:|---|---:|---:|---:|
| `2` | `Plant_SSC_1` | `25` | `5273382.00000000` | `5275248.00000000` |
| `3` | `Slitting_Line` | `25` | `1552890.00000000` | `1553143.00000000` |
| `4` | `EOT-5/6/7` | `25` | `64119.95000000` | `64167.13000000` |
| `5` | `PBL_2` | `21` | `646059.00000000` | `646204.00000000` |
| `6` | `PBL_1` | `25` | `1743446.00000000` | `1743760.00000000` |
| `7` | `New_office_light` | `25` | `241345.20000000` | `241366.11000000` |
| `8` | `Piler_Magnet_1&2` | `17` | `253142.20000000` | `253215.61000000` |
| `9` | `Unico_Drive_System` | `17` | `90938.80000000` | `90964.00000000` |
| `10` | `Lighiting_Panel` | `17` | `140086.70000000` | `140118.00000000` |
| `11` | `EOT-08` | `17` | `157384.30000000` | `157405.00000000` |
| `12` | `Press_400_Ton` | `17` | `503861.50000000` | `504009.00000000` |
| `13` | `MCC_1_Panel` | `17` | `328299.50000000` | `328388.00000000` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `17` | `280289.50000000` | `280359.50000000` |
| `15` | `Uncoiler+Leveller` | `17` | `302832.00000000` | `302906.00000000` |
| `16` | `WBL_1_Coil_Feed_Line` | `19` | `611385.19000000` | `611523.63000000` |
| `17` | `WBL_1_Press_500T` | `19` | `561367.31000000` | `561496.81000000` |
| `18` | `WBL_1_Feeder` | `19` | `246892.61000000` | `246934.61000000` |
| `19` | `WBL_AC_Panel` | `19` | `448331.41000000` | `448334.50000000` |
| `20` | `WBL_Magnetic_stacker` | `19` | `166816.20000000` | `166942.61000000` |
| `21` | `Tool_Room` | `25` | `70729.45000000` | `70734.85000000` |
| `23` | `EH_1` | `25` | `57486.85000000` | `57494.00000000` |
| `24` | `MBL` | `16` | `1157711.00000000` | `1157824.00000000` |
| `25` | `NBL_02` | `25` | `376800.91000000` | `376818.22000000` |
| `26` | `EOT-2/4` | `25` | `263682.81000000` | `263729.41000000` |
| `27` | `EOT-1/3` | `25` | `248482.80000000` | `248527.00000000` |
| `28` | `Air_Compressor_(SSC-1)` | `21` | `1488734.50000000` | `1489178.50000000` |
| `29` | `NBL_01` | `25` | `1747160.50000000` | `1747209.50000000` |
| `30` | `CTL` | `25` | `830982.00000000` | `831171.00000000` |
| `95` | `Utility_SSC_2` | `25` | `573587.38000000` | `574195.81000000` |
| `98` | `Utility_SSC_1` | `25` | `2317595.75000000` | `2319510.25000000` |

### 3.4 Post-Persistence Idempotency Dry-Run Check

Re-ran:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1_energy --net-new-only --expected-net-new-count 0
```
- **Exit Code:** `0` (`persisted_to_database = false`)
- `excluded_existing_count = 639`, `pilot_records_submitted = 0`, `new_eligible_sample_count = 0`, `fingerprint_collisions = 0`, `canonical_key_collisions = 0`.

---

## 4. Verification Tests

### 4.1 Completed Core Ingestion & Cumulative Regression Suite (`task-4497`)
Executed from `backend/` (`BypassSandbox: false`):
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plant_2011_ingestion_runner.py tests/test_plant_2011_energy_registration.py tests/test_cumulative_register.py tests/test_telemetry_csv_replay.py tests/test_telemetry_mapping_resolver.py tests/test_telemetry_ingestion_pipeline.py tests/test_telemetry_normalization.py -v
```
- **Result:** **`47 passed, 1 skipped, 0 failed`** in `31.90s` (`test_postgres_runner_wrong_db_persist_470_and_idempotent_replay` skipped without `TEST_POSTGRES_URL`).

### 4.2 Persistence Service & Query API Suite (`task-4501`, Canceled on Sandbox `TestClient` Hang)
Executed from `backend/` (`BypassSandbox: false`):
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_persistence_service.py tests/test_telemetry_queries.py tests/test_telemetry_queries_api.py -v
```
- **Observed Partial Progress Before Stall:**
  - `tests/test_telemetry_persistence_service.py`: `9 passed`, `3 skipped` (the 3 `TEST_POSTGRES_URL`-gated PostgreSQL locking/concurrency tests).
  - `tests/test_telemetry_queries.py`: `4 passed`, `1 skipped` (`test_postgres_query_service_canonical_filtering_negative_and_multi_meter`).
- **Exact Hang Location & Resolution:**
  - Stalled at `tests/test_telemetry_queries_api.py::test_latest_reading_endpoint_returns_latest_eligible_negative_sample_and_metadata` inside FastAPI/Starlette `TestClient(app)` startup while running in the sandboxed Windows environment (where internal AnyIO/loopback socketpair setup can block).
  - Task `task-4501` was canceled; `Get-Process -Name python` and task inspection confirmed zero active background processes remain. Per instructions, the suite was not restarted (`test_telemetry_queries_api.py` remains uncompleted in this run).

---

## 5. Git Status & Next Boundary

- **Branch:** `feat/plant2011-current-integration` (at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, `0` commits/pushes made)
- **Modified Tracked Files (existing from Step C1):**
  - `backend/scripts/run_plant_2011_historical_ingestion.py`
  - `backend/tests/test_plant_2011_ingestion_runner.py`
- **Untracked Files:**
  - `backend/scripts/register_plant_2011_energy_parameters.py`
  - `backend/tests/test_plant_2011_energy_registration.py`
  - `docs/milestone_6_stage_6_cumulative_energy_implementation_design.md`
  - `docs/milestone_6_stage_6_cumulative_energy_readiness_audit.md`
  - `docs/milestone_6_stage_6_step_A_catalog_parity_report.md`
  - `docs/milestone_6_stage_6_step_B_energy_meter_registration_report.md`
  - `docs/milestone_6_stage_6_step_C1_energy_ingestion_dry_run_report.md`
  - `docs/milestone_6_stage_6_step_C1_final_review.md`
  - `docs/milestone_6_stage_6_step_C2_energy_persistence_report.md`
  - `docs/phase-0-stabilization-report.md`
  - `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`

**Next Milestone Boundary:** Step C2 persistence is complete and verified; Step D (`cumulative_register_intervals` calculation/persistence) has not been started.
