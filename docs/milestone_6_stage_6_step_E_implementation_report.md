# Milestone 6 — Stage 6 / Step E1: Single-Meter Consumption Query Service & API Implementation Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Target Database Verified:** `utility_dashboard_test` (`Alembic 0006_telemetry_persistence`, zero schema changes, zero migrations, zero DB writes)
- **Scope Completed:** Step E1 (Single-meter period consumption service & FastAPI endpoint; Step E2 multi-meter/interval endpoints not started)
- **Overall Status:** **PASS**

---

## 1. Files Created and Modified

| Action | Path | Summary |
|---|---|---|
| **Created** | `backend/app/services/cumulative_queries.py` | Implements `get_meter_period_consumption` reading persisted `cumulative_register_intervals` & `normalized_telemetry_samples` (`Asia/Kolkata` conversion, `today`/`yesterday`/`current_month`/`previous_month`/`custom`, `strict` vs `observed_span`, gap/cadence/invalid-intermediate/chain checks, fail-closed blocking on unknown resets/rollovers/negative deltas). |
| **Modified** | `backend/app/schemas/telemetry_query.py` | Adds `PeriodType`, `BoundaryMode`, `PeriodAnchorSource`, `PeriodConsumptionStatus`, `CadenceStatus`, and `MeterPeriodConsumptionResult` (`ConfigDict(extra="forbid")`, `Decimal` precision, timezone-aware timestamp validators). |
| **Modified** | `backend/app/api/v1/endpoints/telemetry.py` | Adds `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption` (`read_meter_period_consumption`). |
| **Created** | `backend/tests/test_cumulative_queries.py` | Tests exact IST boundaries, zero increments, `strict` missing boundaries, `observed_span` partial coverage, `506s` non-uniform duration & unconfigured cadence warnings, `no_baseline` single-point windows, long gaps, negative/reset/rollover blocking, skipped invalid intermediate downgrades, historical reference dates, overlapping intervals, invalid plant/meter/parameter combinations, plus `TEST_POSTGRES_URL` integration test. |
| **Created** | `backend/tests/test_cumulative_queries_api.py` | Synchronous in-process FastAPI `APIRoute` & `app.openapi()` contract + `read_meter_period_consumption` integration tests (`strict`, `observed_span`, `custom`, `422`, `404`, and verification that Step E2 multi-meter route is absent). |
| **Created** | `docs/milestone_6_stage_6_step_E_implementation_report.md` | This Step E1 verification report. |

*(Zero migrations, zero database writes, zero changes to source telemetry, ingestion scripts, or frontend code.)*

---

## 2. Endpoint Calculation & Boundary Behavior

- **Endpoint Route:** `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption`
- **Timezone & Presets:** Resolves local half-open calendar windows `[00:00:00, next 00:00:00)` in `ZoneInfo(plant.timezone)` (`Asia/Kolkata` = `UTC+05:30` for Plant `2011`) and converts to UTC. Relative presets (`today`, `yesterday`, `current_month`, `previous_month`) reject omitted `reference_date_local` with HTTP `422` unless `use_live_clock=true` is explicitly requested, preventing silent wall-clock mismatches on historical archives. `custom` requires timezone-aware `start_time_utc < end_time_utc` (`max 366 days`).
- **Strict vs `observed_span`:**
  - `strict` (default): Requires valid cumulative-eligible boundary anchors at `requested_start_utc` and `requested_end_utc` (`boundary_tolerance_seconds=NULL` -> exact match). Missing start/end returns HTTP `200` with `status="unavailable"`, `consumption_kwh=null`, `diagnostic_code="MISSING_BOUNDARY_READINGS"`.
  - `observed_span`: Resolves earliest & latest valid anchors within `[requested_start_utc, requested_end_utc]` without extrapolation/proration (`status="partial"` when coverage is incomplete, `coverage_ratio < 1.0`, or `status="unavailable"` / `INSUFFICIENT_OBSERVATIONS` if `< 2` points).
- **Safety Guards:**
  - Zero increments preserved as `0.00000000` (`status="complete"`).
  - Unconfigured cadence (`expected_interval_seconds=NULL`) emits `cadence_status="unconfigured"`, `"EXPECTED_INTERVAL_UNCONFIGURED"`, and `"NON_UNIFORM_INTERVAL_DURATION"` when `506s` slices appear alongside `3600s` intervals.
  - Long communication gaps (`gap_computed`) set `has_gap_intervals=True`, `gap_interval_count`, `gap_seconds_total`, `is_continuous_verified=False`, and `"PERIOD_CONTAINS_COMMUNICATION_GAPS"` without hourly distribution.
  - Skipped invalid intermediate samples (`INTERMEDIATE_INVALID_SAMPLES_SKIPPED`) downgrade `status` from `"complete"` to `"partial"`, reporting `skipped_invalid_sample_count` and `unverified_skipped_seconds`.
  - Negative deltas (`NEGATIVE_DELTA_UNRESOLVED`), unknown resets/rollovers (`UNKNOWN_RESET_OR_ROLLOVER`), duplicate/overlapping interval chains (`INTERVAL_CHAIN_INCONSISTENT`), and missing intermediate links fail closed (`status="unavailable"`, `consumption_kwh=null`).
  - Excluded Meter `1` (unregistered) and Meter `22` (unconfigured for `energy_consumption`) return `404`; non-cumulative parameters (e.g. `active_power`) return `422`.

---

## 3. Observed Request / Response Examples Against `utility_dashboard_test`

Executed read-only against persisted Step D PostgreSQL data (`Plant 2011`):

1. **Strict `yesterday` (`reference_date_local=2026-12-21`) on Meter `2` (`Plant_SSC_1`):**
   - `requested_start_local`: `"2026-12-20T00:00:00+05:30"` (`"2026-12-19T18:30:00Z"`), `requested_end_local`: `"2026-12-21T00:00:00+05:30"` (`"2026-12-20T18:30:00Z"`)
   - Output: `status="unavailable"`, `consumption_kwh=null`, `diagnostic_code="MISSING_BOUNDARY_READINGS"`, `quality_warnings=["EXPECTED_INTERVAL_UNCONFIGURED"]`, `latest_available_sample_utc="2026-12-21T07:08:26Z"`.
2. **`observed_span` `yesterday` (`reference_date_local=2026-12-21`) on Meter `2` (`Plant_SSC_1`):**
   - Output: `status="partial"`, `consumption_kwh="932.00000000"`, `actual_start_utc="2026-12-20T08:00:00Z"`, `actual_end_utc="2026-12-20T18:00:00Z"`, `covered_seconds=36000`, `coverage_ratio="0.4167"`, `starting_sample_id=5472`, `ending_sample_id=5482`, `starting_reading_value="5273382.00000000"`, `ending_reading_value="5274314.00000000"`, `ingestion_job_ids=[5]`, `quality_warnings=["EXPECTED_INTERVAL_UNCONFIGURED", "PARTIAL_PERIOD_COVERAGE"]`.
3. **`custom` full span (`[2026-12-20T08:00:00Z, 2026-12-21T07:08:26Z]`, `strict`) on Meter `24` (`MBL` with `10h` gap + `506s` trailing slice):**
   - Output: `status="complete"`, `consumption_kwh="113.00000000"`, `covered_seconds=83306`, `coverage_ratio="1.0000"`, `is_continuous_verified=false`, `has_gap_intervals=true`, `gap_interval_count=1`, `gap_seconds_total=36000`, `interval_count=15`, `quality_warnings=["EXPECTED_INTERVAL_UNCONFIGURED", "NON_UNIFORM_INTERVAL_DURATION", "PERIOD_CONTAINS_COMMUNICATION_GAPS"]`, `starting_sample_id=5585`, `ending_sample_id=5600`, `ingestion_job_ids=[5]`.

---

## 4. Test Execution Results

### 4.1 Step E1 Cumulative Query & API Suite
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py -v
```
- **Result:** **`6 passed, 1 skipped, 0 failed`** in `1.18s` (`test_postgres_cumulative_period_consumption_query_when_configured` skipped because `TEST_POSTGRES_URL` is unset).
- **Note on API Test Runner Strategy:** Live socket/loopback `TestClient` / `asyncio.run` blocks inside the sandboxed Windows environment; `test_cumulative_queries_api.py` verifies real `APIRoute` registration, `app.openapi()` schemas/status codes, and `read_meter_period_consumption` directly in-process against real SQLite/SQLAlchemy queries and `MeterPeriodConsumptionResult` serialization without mocking calculations.

### 4.2 Combined Step E1 + Backend Cumulative/Telemetry Regression Suite
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py tests/test_cumulative_persistence.py tests/test_cumulative_register.py tests/test_telemetry_queries.py tests/test_telemetry_persistence_service.py -v
```
- **Result:** **`30 passed, 5 skipped, 0 failed`** in `3.68s` (`35` collected items).
- **Skipped Tests (`5`, all gated on optional `TEST_POSTGRES_URL` env var):**
  1. `tests/test_cumulative_queries.py::test_postgres_cumulative_period_consumption_query_when_configured`
  2. `tests/test_telemetry_queries.py::test_postgres_query_service_canonical_filtering_negative_and_multi_meter`
  3. `tests/test_telemetry_persistence_service.py::test_postgresql_for_update_locking_sql_when_configured`
  4. `tests/test_telemetry_persistence_service.py::test_postgresql_concurrent_same_and_different_meter_parameters`
  5. `tests/test_telemetry_persistence_service.py::test_postgresql_supersession_conflicts_rollback_and_retry`

---

## 5. Database State & Git Status Verification

- **Database & Schema (`utility_dashboard_test`, `Alembic 0006_telemetry_persistence`):** Zero schema changes, zero migrations, and zero row modifications confirmed (`plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `telemetry_ingestion_jobs=5`, `telemetry_source_observations=5,951`, `normalized_telemetry_samples=5,951`, `cumulative_register_intervals=639`, `quarantined_telemetry_records=50`).
- **Git Branch:** `feat/plant2011-current-integration` (at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, `0` commits/pushes made).
- **Step E1 Files Modified / Created:**
  - Modified: `backend/app/schemas/telemetry_query.py`, `backend/app/api/v1/endpoints/telemetry.py`
  - Untracked: `backend/app/services/cumulative_queries.py`, `backend/tests/test_cumulative_queries.py`, `backend/tests/test_cumulative_queries_api.py`, `docs/milestone_6_stage_6_step_E_implementation_report.md`

**Stop Boundary:** Step E1 complete; Step E2 (multi-meter / `/intervals` endpoints) has not been started.

---

## 6. Review & Conditional Acceptance Record

- **Acceptance Status:** **Conditionally Accepted** (Step E1 approved to proceed into Step E2 planning only).
- **Recorded Acceptance Caveats:**
  1. Actual FastAPI HTTP integration testing (end-to-end ASGI/`TestClient` request lifecycle covering FastAPI query-string coercion, `RequestValidationError`, path routing, `Depends(get_db)` wiring, and `JSONResponse`/`503` wire responses) remains outstanding due to the Windows sandbox ASGI/loopback hang.
  2. Consumers must inspect `is_continuous_verified`, `has_gap_intervals`, `diagnostic_code`, and `quality_warnings` alongside `status` whenever evaluating consumption responses.
  3. `status="complete"` indicates boundary-complete endpoint coverage without invalid-sample skipping/bridging and must never be interpreted as proof of gap-free or reset-free continuity.
