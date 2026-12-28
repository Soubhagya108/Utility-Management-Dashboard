# Milestone 6 — Stage 6 / Step E2: Multi-Meter Consumption & Interval Ledger Implementation Report

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Plan Followed:** [Step E2 Implementation Plan (Revision 1)](docs/milestone_6_stage_6_step_E2_implementation_plan.md)
- **Target Database Verified (Read-Only):** `utility_dashboard_test` (`Alembic 0006_telemetry_persistence`, zero schema changes, zero migrations, zero DB writes)
- **Scope Completed:** Step E2 (Multi-meter consumption query & interval ledger query; zero commits/pushes, zero frontend/ingestion edits)
- **Overall Status:** **PASS (with recorded HTTP/TestClient sandbox limitation)**

---

## 1. Files Created and Modified

| Action | Path | Summary |
|---|---|---|
| **Modified** | `backend/app/schemas/telemetry_query.py` | Factored shared `_MeterPeriodConsumptionBodyBase`; added `IntervalClassification`, `PlantTotalStatus`, `LedgerPaginationMode`, `MultiMeterPeriodConsumptionItem`, `MultiMeterPeriodConsumptionResult`, `CumulativeIntervalLedgerItem`, and `CumulativeIntervalLedgerResult` (`ConfigDict(extra="forbid")`, `Decimal` precision, timezone-aware validators). |
| **Modified** | `backend/app/services/cumulative_queries.py` | Refactored single/multi-meter period chain evaluation into `_evaluate_meter_period_from_intervals`; implemented `get_multi_meter_period_consumption` (constant `O(1)` batched queries, explicit `meter_ids`, fail-closed selected-meter totals, `blocked_pending_sld` plant lock, `MAX_MULTI_METER_INTERVAL_SCAN_ROWS = 50000`) and `get_cumulative_intervals` (keyset cursor `(interval_end_utc, id)`, `standard_intervals_only` rejection on unconfigured cadence, 5 FK traceability). |
| **Modified** | `backend/app/api/v1/endpoints/telemetry.py` | Added `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption` (`read_multi_meter_period_consumption`) and `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals` (`read_cumulative_intervals`). |
| **Modified** | `backend/tests/test_cumulative_queries.py` | Added tests for multi-meter validation matrix, aggregation/gap/partial/unavailable rules, single-vs-multi-meter parity, `@pytest.mark.parametrize([1, 10, 100, 200])` `O(1)` query counts, interval scan budget cap, interval ledger classifications & 5 FKs, `standard_intervals_only` rejection on `NULL` cadence, keyset cursor pagination + concurrent tail/backfill inserts, and extended `TEST_POSTGRES_URL` coverage. |
| **Modified** | `backend/tests/test_cumulative_queries_api.py` | Updated OpenAPI/route contract test for both Step E2 endpoints and added synchronous handler/error suites (`200`, `404`, `422`, `503`) for both new endpoints. |
| **Created** | `docs/milestone_6_stage_6_step_E2_implementation_report.md` | This Step E2 verification report. |

---

## 2. Implemented Endpoint Behaviour

### 2.1 Multi-Meter Consumption (`GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption`)
- **Explicit Meter Selection & Precedence:** `meter_ids` is strictly required (`Query(..., min_length=1, max_length=1000)`, unique normalized limit `200`, `422` if omitted/empty/blank/`>200` or cross-plant). Duplicate IDs are trimmed and deduplicated cleanly (`meter_id ASC`). Unknown IDs or excluded Meter `1` fail the request deterministically with `404` before cross-plant `422`s.
- **Unconfigured / Inactive Meters (`Meter 22`):** Registered Meter `22` (`Shade_Light`, lacking `energy_consumption` `MeterParameter`) returns HTTP `200` with explicit item `status="unavailable"`, `consumption_kwh=null`, `diagnostic_code="METER_PARAMETER_NOT_CONFIGURED"` rather than aborting valid sibling meters.
- **Aggregation & Plant Safety Lock:**
  - `plant_total_kwh` is always `null` and `plant_total_status = "blocked_pending_sld"`.
  - When `unavailable_count > 0`, unit codes mismatch, or any meter lacks `consumption_kwh`, `selected_meters_total_kwh` is `null` and `selected_meters_total_status = "unavailable"`.
  - When `unavailable_count == 0` and `partial_count >= 1` (at least one selected meter is `"partial"` and remaining meters are `"complete"` with matching `unit_code`), `selected_meters_total_kwh` contains the exact unprorated 8-decimal `Decimal` sum of those `complete` and `partial` meters' `consumption_kwh` values, explicitly labelled with `selected_meters_total_status = "partial"` (never `"complete"`), `selected_meters_is_continuous_verified = false`, `partial_count >= 1`, `selected_meters_hierarchy_verified = false`, and propagated partial warnings (`PARTIAL_PERIOD_COVERAGE` / `INTERMEDIATE_INVALID_SAMPLES_SKIPPED`) alongside `UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION`.
  - Only when all selected meters are `"complete"` (same `unit_code`) is `selected_meters_total_status = "complete"`, while preserving `selected_meters_is_continuous_verified = all(...)` and `selected_meters_has_gap_intervals = any(...)`.

### 2.2 Cumulative Interval Ledger (`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals`)
- **Keyset Cursor Pagination:** Deterministic ordering `ORDER BY interval_end_utc ASC, id ASC` using opaque base64url `cursor`/`next_cursor`, `has_more`, and `limit` (`1..5000`, default `1000`), avoiding `OFFSET` duplicate/skip drift during concurrent tail ingestion (`422` on malformed or out-of-window cursors).
- **`standard_intervals_only` Cadence Policy:** Rejects `standard_intervals_only=true` when `expected_interval_seconds` is `NULL` (`<= 0`) with **HTTP `422`** (`EXPECTED_INTERVAL_UNCONFIGURED`), never returning empty `[]` as if zero intervals matched. Default `standard_intervals_only=false` exposes `standard_interval_filtering_supported=false`, `cadence_status="unconfigured"`, `"duration_unverified"` classification, and `peak_standard_interval_delta=null`.

---

## 3. Read-Only Live PostgreSQL Verification (`utility_dashboard_test`)

Executed inside `SET TRANSACTION READ ONLY` against persisted Step D data (`Alembic 0006_telemetry_persistence`):

1. **`get_multi_meter_period_consumption` with `['2', '22', '24']` (`[2026-12-20T08:00:00Z, 2026-12-21T07:08:26Z)`):**
   - `plant_total_kwh=None`, `plant_total_status='blocked_pending_sld'`, `selected_meters_total_kwh=None`, `selected_meters_total_status='unavailable'`.
   - Items: `('2', 'complete', 'PERIOD_CONSUMPTION_COMPLETE')`, `('22', 'unavailable', 'METER_PARAMETER_NOT_CONFIGURED')`, `('24', 'complete', 'PERIOD_CONTAINS_COMMUNICATION_GAPS')`.
2. **`get_multi_meter_period_consumption` with `['2', '24']` (`[2026-12-20T08:00:00Z, 2026-12-21T07:08:26Z)`):**
   - `selected_meters_total_kwh='1979.00000000'`, `selected_meters_total_status='complete'`, `selected_meters_is_continuous_verified=False`, `selected_meters_has_gap_intervals=True`.
   - `selected_meters_quality_warnings=['UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION', 'EXPECTED_INTERVAL_UNCONFIGURED', 'NON_UNIFORM_INTERVAL_DURATION', 'PERIOD_CONTAINS_COMMUNICATION_GAPS']`.
3. **`get_cumulative_intervals` on Meter `24` (`limit=5`):**
   - `cadence_status='unconfigured'`, `standard_interval_filtering_supported=False`, `returned_count=5`, `has_more=True`, `next_cursor` populated, `observed_durations_seconds=[3600]`.
   - Calling with `standard_intervals_only=True` raised `MasterDataValidationError`: `"EXPECTED_INTERVAL_UNCONFIGURED: standard_intervals_only=true is unsupported because expected_interval_seconds is not configured (NULL) for meter '24' parameter 'energy_consumption'."`

---

## 4. Test Commands & Exact Results

### 4.1 Focused Step E1/E2 Query & API Suite
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py -v
```
- **Result:** **`16 passed, 1 skipped, 0 failed`** in `4.77s` (`17` collected; `1` skipped because `TEST_POSTGRES_URL` is unset).

### 4.2 Relevant Backend Regression Suite (6 Modules)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py tests/test_cumulative_persistence.py tests/test_cumulative_register.py tests/test_telemetry_queries.py tests/test_telemetry_persistence_service.py -v
```
- **Result:** **`40 passed, 5 skipped, 0 failed`** in `6.98s` (`45` collected; all `5` skipped tests are gated on unset `TEST_POSTGRES_URL`).

---

## 5. Query-Count & Performance Verification

- Verified via parametrized SQLAlchemy `before_cursor_execute` inspection across **`1`, `10`, `100`, and `200` meters** (`test_multi_meter_constant_query_count_across_meter_scales`):
  - `strict` mode stayed `<= 7` SQL queries at `1`, `10`, `100`, and `200` meters (`O(1)`).
  - `observed_span` mode stayed `<= 8` SQL queries at `1`, `10`, `100`, and `200` meters (`O(1)`).
- Verified interval scan cap (`MAX_MULTI_METER_INTERVAL_SCAN_ROWS = 50000`) fails cleanly with `422` (`MasterDataValidationError`) when exceeded (`test_multi_meter_interval_scan_budget_enforced`), never silently truncating results.

---

## 6. Known Limitations

1. **HTTP Integration Testing Limitation (Plan Discrepancy vs Revision 1 Section 9.3):** Revision 1 Section 9.3 planned adding a dedicated `TestClient(app)` suite in `test_cumulative_queries_api.py`. A direct probe of `TestClient(app).get('/health')` (`task-4912`) hung past 10s in the Windows sandbox and was cancelled, so dedicated `TestClient` HTTP tests were not added. Synchronous `APIRoute` registration, `app.openapi()` contract checks, `read_multi_meter_period_consumption` / `read_cumulative_intervals` handler tests, and `Model.model_dump(mode="json")` / `HTTPException` (`404`/`422`/`503`) verification all passed, while live `TestClient` HTTP lifecycle testing remains outstanding.
2. **`TEST_POSTGRES_URL` Suite Skipped:** The 5 optional PostgreSQL test cases gated on `TEST_POSTGRES_URL` were skipped (`utility_dashboard_test` itself was verified via read-only `SET TRANSACTION READ ONLY` execution).
3. **Consumer Semantics:** As in Step E1, `status="complete"` / `selected_meters_total_status="complete"` indicates boundary-complete coverage and never proves gap-free/reset-free continuity when `is_continuous_verified=false` / `has_gap_intervals=true`.

---

## 7. Database & Git Status Confirmation

- **Database (`utility_dashboard_test`, `Alembic 0006_telemetry_persistence`):** Confirmed unchanged (`plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `telemetry_ingestion_jobs=5`, `telemetry_source_observations=5,951`, `normalized_telemetry_samples=5,951`, `cumulative_register_intervals=639`, `quarantined_telemetry_records=50`). Zero migrations, zero DB writes.
- **Git Branch:** `feat/plant2011-current-integration` at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3` (`0` commits/pushes made).

**Stop Boundary:** Step E2 is complete and verified; waiting for review and explicit approval before starting Step E3.
