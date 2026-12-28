# Milestone 6 — Stage 6 / Step D: Second Persistence & Idempotency Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Target Database:** `utility_dashboard_test` (`postgresql+psycopg://utility_app:***@localhost:5432/utility_dashboard_test`, Alembic `0006_telemetry_persistence`)
- **Execution Boundary:** Second Step D `--mode persist` execution + read-only DB/ID checks + regression tests (`0` Step E changes, `0` Git commits/pushes)
- **Overall Step D Status:** **PASS / IDEMPOTENT**

---

## 1. Second Persistence Execution Summary

Executed the exact same persistence command against `utility_dashboard_test`:
```powershell
Set-Location backend; .\.venv\Scripts\python.exe -m scripts.derive_plant_2011_cumulative_intervals --mode persist --confirm DERIVE-PLANT-2011-CUMULATIVE
```

- **Exit Code:** `0` (`persisted_to_database = true`)
- **Second-Run Counts:**
  - `meter_parameters_processed`: **`30`** (`locked_meter_parameter_ids = [249..278]`)
  - `intervals_evaluated`: **`639`**
  - `intervals_inserted`: **`0`**
  - `intervals_updated`: **`0`**
  - `intervals_unchanged`: **`639`**
- **Status & Diagnostic Counts Evaluated:**
  - `computed`: **`593`** (`530` `NORMAL_INCREMENT` + `63` `ZERO_INCREMENT`)
  - `gap_computed`: **`16`** (`LONG_DATA_GAP_SPAN`, flag `LONG_DATA_GAP`)
  - `no_baseline`: **`30`** (`FIRST_READING_NO_BASELINE`)
- **Warnings Emitted:**
  - `LONG_DATA_GAP_SPAN`: `16` multi-hour communication-gap intervals marked `gap_computed` without interpolation or hourly distribution.
  - `FIRST_READING_NO_BASELINE`: `30` earliest readings anchored with `consumption_delta=NULL`.

---

## 2. Direct PostgreSQL Post-Rerun Verification (`utility_dashboard_test`)

### 2.1 Existing Interval ID & `created_at` Immutability Proof

Snapshot taken across all `639` rows in `cumulative_register_intervals` ordered by `id` (`SELECT id, created_at::text, ingestion_job_id FROM cumulative_register_intervals ORDER BY id`) immediately before vs after the second persistence run:

| Metric | Before Second Run | After Second Run | Match |
|---|---:|---:|---|
| Row count | `639` | `639` | **Exact Match** |
| `min(id)` / `max(id)` | `1` / `639` | `1` / `639` | **Exact Match** |
| `min(created_at)` | `2026-12-25 14:15:14.171627+05:30` | `2026-12-25 14:15:14.171627+05:30` | **Exact Match** |
| `max(created_at)` | `2026-12-25 14:15:14.171627+05:30` | `2026-12-25 14:15:14.171627+05:30` | **Exact Match** |
| `(id \| created_at \| ingestion_job_id)` SHA-256 | `4e0a85d4c9e4ac7b8cc1502ac8736a0794b5e93f5be7930959f34d482872cdd0` | `4e0a85d4c9e4ac7b8cc1502ac8736a0794b5e93f5be7930959f34d482872cdd0` | **Exact Match (`true`)** |
| Duplicate `(meter_parameter_id, interval_end_utc)` keys | `0` | `0` | **Zero Duplicates** |

### 2.2 Final Table Counts (`utility_dashboard_test`)

| Table | Before Second Run | After Second Run | Delta |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `26` | `26` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `278` | `278` | `0` |
| `meter_parameter_mappings` | `278` | `278` | `0` |
| `telemetry_ingestion_jobs` | `5` | `5` | `0` |
| `telemetry_source_observations` | `5,951` | `5,951` | `0` |
| `normalized_telemetry_samples` | `5,951` | `5,951` | `0` |
| `cumulative_register_intervals` | **`639`** | **`639`** | **`0`** (`593` `computed`, `16` `gap_computed`, `30` `no_baseline`) |
| `quarantined_telemetry_records` | `50` | `50` | `0` |
| `electricity_measurements` / `electricity_readings` | `1` / `0` | `1` / `0` | `0` / `0` |

---

## 3. Regression Test Results (`task-4689`)

Executed from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_persistence.py tests/test_cumulative_register.py tests/test_plant_2011_ingestion_runner.py tests/test_plant_2011_energy_registration.py tests/test_telemetry_persistence_service.py tests/test_telemetry_queries.py -v
```

- **Summary:** **`36 passed, 5 skipped, 0 failed`** in `38.24s` (`41` collected items).
- **Exact Skipped Tests (`5`, all gated on optional `TEST_POSTGRES_URL` env var):**
  1. `tests/test_plant_2011_ingestion_runner.py::test_postgres_runner_wrong_db_persist_470_and_idempotent_replay`
  2. `tests/test_telemetry_persistence_service.py::test_postgresql_for_update_locking_sql_when_configured`
  3. `tests/test_telemetry_persistence_service.py::test_postgresql_concurrent_same_and_different_meter_parameters`
  4. `tests/test_telemetry_persistence_service.py::test_postgresql_supersession_conflicts_rollback_and_retry`
  5. `tests/test_telemetry_queries.py::test_postgres_query_service_canonical_filtering_negative_and_multi_meter`
- *(Note: `tests/test_telemetry_queries_api.py` was not included in this run because Step D made zero API/route changes and `TestClient(app)` blocks inside the sandboxed Windows runner environment.)*

---

## 4. Git Status

- **Branch:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, `0` commits/pushes made)
- **Modified Tracked Files:**
  - `backend/app/schemas/cumulative_consumption.py`
  - `backend/app/services/cumulative_register.py`
  - `backend/app/services/telemetry_persistence.py`
  - `backend/scripts/run_plant_2011_historical_ingestion.py`
  - `backend/tests/test_plant_2011_ingestion_runner.py`
- **Untracked Files:**
  - `backend/app/services/cumulative_persistence.py`
  - `backend/scripts/derive_plant_2011_cumulative_intervals.py`
  - `backend/scripts/register_plant_2011_energy_parameters.py`
  - `backend/tests/test_cumulative_persistence.py`
  - `backend/tests/test_plant_2011_energy_registration.py`
  - `docs/milestone_6_stage_6_*` reports (including `docs/milestone_6_stage_6_step_D_idempotency_report.md`)
  - `docs/phase-0-stabilization-report.md`
  - `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`

---

## 5. Conclusion

Step D persistence is **idempotently verified** on `utility_dashboard_test`: the second execution evaluated `639` intervals and made zero database writes (`0` inserted, `0` updated, `639` unchanged), preserving all `639` primary keys (`1..639`), `created_at` timestamps, and existing telemetry counts identically. Step E has not been started.
