# Milestone W2C — Synthetic Water Cumulative Interval Derivation Report (Dry-Run Only)

**Status:** Implementation, Automated Tests & PostgreSQL Dry-Run Complete (Pending Review & Approval — Zero intervals persisted to PostgreSQL; frontend, schema/migrations, dataset, and Git untouched)  
**Target Database:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)  
**Policy Enforced:** `CumulativeDeltaPolicy(max_gap_seconds=900)` (explicit 15-minute cadence; does not use 3600s default)

---

## 1. Architecture Inspection & Reused Services

- **Reused Calculation & Persistence Core:** Directly reuses `sync_cumulative_intervals_for_meter_parameters` ([cumulative_persistence.py](../backend/app/services/cumulative_persistence.py)) and `compute_cumulative_consumption` ([cumulative_register.py](../backend/app/services/cumulative_register.py)), following the same transactional pattern as [derive_plant_2011_cumulative_intervals.py](../backend/scripts/derive_plant_2011_cumulative_intervals.py).
- **Schema Check:** Existing `cumulative_register_intervals` table under Alembic `0006_telemetry_persistence` already supports dynamic `unit_code="KL"`, 5-key FK traceability (`previous_observation_id`, `current_observation_id`, `previous_sample_id`, `current_sample_id`, `ingestion_job_id`), and unique `(meter_parameter_id, interval_end_utc)`. Zero schema migrations required.
- **Parameter Scope Guard:** Selects strictly the `6` registered `total_volume` cumulative-register `MeterParameter`s (`IDs 279, 281, 283, 285, 287, 289` on `SIM-WTR-M01..M06` in `SIM-PLANT-WATER-01`), explicitly verifying `water_flow_rate` (`instantaneous`) is never processed and `Plant 2011` intervals remain untouched.

---

## 2. Deliverables Created

1. **[derive_synthetic_water_cumulative_intervals.py](../backend/scripts/derive_synthetic_water_cumulative_intervals.py)**  
   - Enforces `WATER_CUMULATIVE_INTERVAL_POLICY = CumulativeDeltaPolicy(max_gap_seconds=900)` and rejects any `max_gap_seconds != 900`.
   - Verifies database (`utility_dashboard_test`), Alembic (`0006_telemetry_persistence`), active `SIM-PLANT-WATER-01` / `SRC-SYNTHETIC-WATER-SIM`, all 6 `total_volume` parameters (`KL`, `cumulative_register`, `reset_policy="flag_unavailable"`, `expected_interval_seconds=900`), and instantaneous `water_flow_rate`.
   - Defaults to `--mode dry-run` (transaction rolled back cleanly inside `sync_cumulative_intervals_for_meter_parameters`). Persistence requires `--mode persist --confirm DERIVE-SYNTHETIC-WATER-CUMULATIVE`.
   - Does not hardcode expected output row counts (`17,280` / `17,274` / `6`); computes actual results from persisted samples and reports them directly.

2. **[test_synthetic_water_cumulative_intervals.py](../backend/tests/test_synthetic_water_cumulative_intervals.py)**  
   Automated tests verifying:
   - Normal 15-minute increments (`KL`)
   - Zero increments during flat shutdown (`computed`, `consumption_delta=0.00000000`, `ZERO_INCREMENT`)
   - Missing first baseline (`no_baseline`, `consumption_delta=None`, `FIRST_READING_NO_BASELINE`)
   - Long gap `1800s > 900s` (`gap_computed`, `LONG_DATA_GAP_SPAN`, no interpolation — proving `max_gap_seconds=900` triggers even where `3600s` would mask it)
   - Meter reset (`unresolved`, `consumption_delta=None`, `NEGATIVE_DELTA_UNRESOLVED`, followed by clean post-reset delta)
   - Unit correctness (`KL`) and exclusion of `water_flow_rate` (`0` intervals)
   - Dry-run non-persistence + atomic persist + repeat-run idempotency
   - Plant `2011` interval isolation + rejection of `max_gap_seconds=3600` + CLI `--confirm` guard

---

## 3. Automated Test Results

Executed (`backend/`):
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_synthetic_water_cumulative_intervals.py tests/test_synthetic_water_ingestion.py tests/test_synthetic_water_registration.py tests/test_cumulative_persistence.py -v
```
- **Result:** **`20 passed, 0 failed, 0 skipped`** (`3.76s`)

---

## 4. Dry-Run Verification Results (`utility_dashboard_test`)

Executed (`backend/`):
```powershell
.\.venv\Scripts\python.exe -m scripts.derive_synthetic_water_cumulative_intervals
```
- **Exit Code:** `0` (`mode: "dry-run"`, `persisted_to_database: false`)
- **Policy Verified:** `max_gap_seconds: 900`, `expected_interval_seconds: 900`, `unit_code: "KL"`, `parameter_code: "total_volume"`
- **Input Samples Processed:** `17,280` `total_volume` samples across `6` meters (`IDs 279, 281, 283, 285, 287, 289`)
- **Proposed Database Changes (Zero Applied in Dry-Run):**
  - `intervals_evaluated`: **`17,280`**
  - `intervals_inserted` (proposed): **`17,280`** (`intervals_updated: 0`, `intervals_unchanged: 0`)
  - `status_counts`: **`computed: 17,274`**, **`no_baseline: 6`**
  - `diagnostic_counts`: **`NORMAL_INCREMENT: 17,082`**, **`ZERO_INCREMENT: 192`** *(32 zero-flow intervals/meter on `2026-12-13`)*, **`FIRST_READING_NO_BASELINE: 6`**
- **Per-Meter Volume Reconciliation (Exact Match to Stage S2 Validation Report):**

| Meter ID | `meter_parameter_id` | Intervals Evaluated | `computed` | `no_baseline` | `ZERO_INCREMENT` | `total_computed_consumption` (`KL`) |
|---|---:|---:|---:|---:|---:|---:|
| `SIM-WTR-M01` | 279 | 2,880 | 2,879 | 1 | 32 | `7944.16900000` |
| `SIM-WTR-M02` | 281 | 2,880 | 2,879 | 1 | 32 | `3641.09200000` |
| `SIM-WTR-M03` | 283 | 2,880 | 2,879 | 1 | 32 | `6545.97000000` |
| `SIM-WTR-M04` | 285 | 2,880 | 2,879 | 1 | 32 | `6355.98900000` |
| `SIM-WTR-M05` | 287 | 2,880 | 2,879 | 1 | 32 | `2189.49400000` |
| `SIM-WTR-M06` | 289 | 2,880 | 2,879 | 1 | 32 | `3788.82000000` |

- **Post-Dry-Run PostgreSQL Non-Modification Check:**
  - `water_intervals_total_before` / `after`: `0` / `0`
  - `flow_rate_intervals_after`: `0`
  - `plant_2011_intervals_before` / `after`: `639` / `639`
  - Global table counts verified unchanged (`cumulative_register_intervals=639`, `normalized_telemetry_samples=40,511`, `telemetry_source_observations=40,511`, `telemetry_ingestion_jobs=7`, `quarantined_telemetry_records=50`).

---

## 5. Pending Next Step (Requires Explicit Approval)

When approved to persist the `17,280` `cumulative_register_intervals` rows (after taking a fresh `pg_dump` backup):
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.derive_synthetic_water_cumulative_intervals --mode persist --confirm DERIVE-SYNTHETIC-WATER-CUMULATIVE
```
