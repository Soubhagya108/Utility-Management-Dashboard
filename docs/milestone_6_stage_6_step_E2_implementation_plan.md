# Milestone 6 — Stage 6 / Step E2: Multi-Meter Consumption & Interval Ledger Implementation Plan (Revision 1)

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, with conditionally accepted Step E1 uncommitted changes)
- **Mode:** Planning Only (zero Step E2 production code edits, zero test edits, zero DB/migration changes, zero persistence runs, zero Git commits/pushes)
- **Reference Baseline:** [Step E Implementation Plan (Revision 1)](docs/milestone_6_stage_6_step_E_implementation_plan.md), [Step E1 Implementation Report](docs/milestone_6_stage_6_step_E_implementation_report.md)

---

## 1. Prerequisite State & Preserved Step E1 Conditional Acceptance Caveats

Step E1 (`get_meter_period_consumption` and `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption`) is **conditionally accepted** with three caveats preserved across Step E2:

1. **Outstanding HTTP Lifecycle Verification:** Actual FastAPI HTTP integration testing (`TestClient(app)` / ASGI request lifecycle exercising query-string parsing, `RequestValidationError`, path routing, `Depends(get_db)` resolution, `JSONResponse` serialization, and HTTP `200`/`404`/`422`/`503` wire responses) remains outstanding due to the Windows sandbox ASGI/loopback hang.
2. **Mandatory Consumer Field Inspection:** Consumers (including callers of Step E2 endpoints and any future React UI) must inspect `is_continuous_verified`, `has_gap_intervals`, `diagnostic_code`, and `quality_warnings` alongside `status` (and combined equivalents on multi-meter responses).
3. **Strict Meaning of `status="complete"`:** `status="complete"` indicates boundary-complete endpoint coverage without invalid-sample bridging and **must never** be interpreted as proof of gap-free or reset-free continuity (e.g., Meter `24`'s 10-hour `gap_computed` outage yields `status="complete"`, `is_continuous_verified=false`, `has_gap_intervals=true`, `diagnostic_code="PERIOD_CONTAINS_COMMUNICATION_GAPS"`).

### Scope of Step E2
Step E2 adds **two read-only database-backed endpoints and matching query services** over persisted `cumulative_register_intervals` and `normalized_telemetry_samples`:
1. **Multi-Meter Period Consumption Query:**
   - Service: `get_multi_meter_period_consumption(...)` in `backend/app/services/cumulative_queries.py`
   - Endpoint: `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption` (`read_multi_meter_period_consumption`)
2. **Single-Meter Interval Ledger Query:**
   - Service: `get_cumulative_intervals(...)` in `backend/app/services/cumulative_queries.py`
   - Endpoint: `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals` (`read_cumulative_intervals`)

### Explicit Step E2 Exclusions (Out of Scope)
- **No implicit all-meter queries:** `meter_ids` is strictly required on multi-meter `/consumption` (`422` if omitted or empty).
- **No plant-wide energy aggregation:** `plant_total_kwh` remains `null` and `plant_total_status="blocked_pending_sld"` until verified SLD topology and `include_in_plant_total` rules exist.
- **No rollover wrap arithmetic, proration/extrapolation, or gap interpolation.**
- **No direct CSV reads, no schema/Alembic changes (`0006_telemetry_persistence` unchanged), no shift templates, and no frontend edits.**

---

## 2. Multi-Meter Aggregation & Selected-Meter Total Policy

### 2.1 Plant Totals Remain Strictly Blocked
- `plant_total_kwh` is unconditionally `null`.
- `plant_total_status` is unconditionally `"blocked_pending_sld"`.
- `plant_total_reason` explicitly states that plant-wide totals are blocked pending verified SLD hierarchy and `include_in_plant_total` configuration (currently `false` on all 31 Plant 2011 meters).

### 2.2 Selected-Meter Combined Total (`selected_meters_total_*`) Rules
Because multi-meter queries take an explicit caller-provided `meter_ids` list, Step E2 exposes an explicitly scoped **arithmetic summary across the selected meters only**, strictly separated from `plant_total_*`, and governed by fail-closed status rules:

| Per-Meter Outcome Composition | `selected_meters_total_kwh` | `selected_meters_total_status` | `selected_meters_is_continuous_verified` | Rule / Rationale |
|---|---|---|---|---|
| **Any** meter has `status="unavailable"` OR unit codes mismatch across meters | `null` | `"unavailable"` | `false` | **Never** sum a subset while treating an `unavailable` meter (missing boundaries, unresolved anomaly, negative delta, unconfigured Meter `22`) as `0`. |
| **Zero** `"unavailable"` meters AND **`>= 1`** meter has `status="partial"` (same unit) | `Decimal` sum of all `meters[*].consumption_kwh` (8 d.p.) | `"partial"` | `false` | Every selected meter has a real endpoint delta, but >=1 meter is `observed_span` partial or skipped invalid intermediate samples; combined result MUST be `"partial"`, **never** `"complete"`. |
| **All** meters have `status="complete"` (same unit) | `Decimal` sum of all `meters[*].consumption_kwh` (8 d.p.) | `"complete"` | `all(m.is_continuous_verified for m in meters)` | All selected meters have full window boundary coverage; `selected_meters_has_gap_intervals = any(m.has_gap_intervals)` preserves Caveat #2 & #3 so `"complete"` still does NOT imply gap-free/reset-free continuity when any meter spans a `gap_computed` outage. |

Additional mandatory safeguards on combined fields:
- Always set `selected_meters_hierarchy_verified = False` and include `"UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION"` in `selected_meters_quality_warnings` plus `selected_meters_total_note` clarifying that `selected_meters_total_kwh` is an arithmetic sum over caller-selected `meter_ids` only and does **not** deduplicate feeder/incomer hierarchy relationships.
- Propagate `"PERIOD_CONTAINS_COMMUNICATION_GAPS"` into `selected_meters_quality_warnings` whenever `selected_meters_has_gap_intervals` is `True`, `"INTERMEDIATE_INVALID_SAMPLES_SKIPPED"` whenever any meter skipped invalid intermediate samples, and `"EXPECTED_INTERVAL_UNCONFIGURED"` whenever any meter has `cadence_status == "unconfigured"`.

---

## 3. Meter ID Validation Policy (`meter_ids`)

Step E2 enforces a strict boundary between **request-level structural/master-data validation errors (HTTP `404` / `422`)** and **per-meter telemetry/configuration availability outcomes (HTTP `200` item `status="unavailable"`)**:

| Case | Layer | Multi-Meter `/consumption` Behaviour | Single-Meter `/intervals` Behaviour |
|---|---|---|---|
| **Omitted or empty `meter_ids`** (`?` without `meter_ids`, or `meter_ids=[]` in Python) | Request-level | **HTTP `422`** (`FastAPI RequestValidationError` or `MasterDataValidationError`). | N/A |
| **Blank `meter_id`** (e.g. `meter_ids=2&meter_ids=   `) | Request-level | **HTTP `422`** (`MasterDataValidationError`: `meter_id must not be blank`). | **HTTP `422`** (`require_nonempty_path_id`) |
| **Duplicate IDs** (e.g. `?meter_ids=2&meter_ids=2` or `?meter_ids= 2 &meter_ids=2`) | Request-level normalization | Accepted: whitespace-trimmed and deduplicated into deterministic `meter_id ASC` order **before** counting toward `MAX_MULTI_METER_QUERY_COUNT` (`200`). `requested_meter_ids` echoes the deduplicated sorted list; raw count above `1000` query params capped via `Query(..., max_length=1000)` to prevent query-string abuse. | Single `meter_id` trimmed. |
| **`> 200` unique valid IDs** | Request-level | **HTTP `422`** (`meter_ids cannot exceed 200 meters per query`). | N/A |
| **Unknown `meter_id` or excluded Meter `1`** (not registered in `meters`) | Request-level | **HTTP `404`** (`MasterDataNotFoundError`: `Meter '<id>' was not found`). | **HTTP `404`** |
| **Cross-plant `meter_id`** (`meter.plant_id != plant_id`) | Request-level | **HTTP `422`** (`MasterDataValidationError`: `Meter '<id>' does not belong to plant '<plant_id>'`). | **HTTP `422`** |
| **Mixed valid + invalid IDs** (e.g. `[2, 1]` or `[2, OTHER_PLANT_M]`) | Request-level fail-fast | Entire request fails cleanly before telemetry lookup (`404` if any ID is unknown/excluded Meter `1`; `422` if all exist and any belongs to another plant). **Deterministic precedence:** check all missing IDs (`404`) before cross-plant mismatches (`422`) so HTTP status does not depend on query param ordering. | N/A |
| **Registered meter without `energy_consumption` `MeterParameter` (e.g. Meter `22` `Shade_Light`), alone or mixed (`[2, 22]`)** | **Per-meter outcome** (multi-meter) / Request-level (single-meter) | **HTTP `200`**: Meter `2` computes normally; Meter `22` returns explicit item `status="unavailable"`, `consumption_kwh=null`, `diagnostic_code="METER_PARAMETER_NOT_CONFIGURED"` (`unavailable_count += 1`, causing `selected_meters_total_kwh=null`, `selected_meters_total_status="unavailable"`). | **HTTP `404`** (consistent with Step E1 single-meter `/consumption`). |
| **Registered meter with `Meter.is_active=false`, inactive `MeterParameter`, or non-cumulative `reading_mode`** | **Per-meter outcome** (multi-meter) / Request-level (single-meter) | **HTTP `200`**: Explicit item `status="unavailable"`, `consumption_kwh=null`, `diagnostic_code="METER_INACTIVE"` / `"METER_PARAMETER_INACTIVE"` / `"INVALID_METER_PARAMETER_MODE"`. | **HTTP `422`** |

---

## 4. Endpoint Contracts & Interval Ledger Pagination

### 4.1 Endpoint A — Multi-Meter Period Consumption
- **Route:** `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption`
- **Path Parameters:** `plant_id`, `parameter_code` (`Path(min_length=1)`)
- **Query Parameters:**
  - `meter_ids: Annotated[list[str], Query(..., min_length=1, max_length=1000)]` (**REQUIRED**; max `200` unique normalized IDs)
  - `period_type: PeriodType` (**REQUIRED**)
  - `boundary_mode: BoundaryMode = "strict"`
  - `reference_date_local: date | None = None` (required for relative presets unless `use_live_clock=true`)
  - `use_live_clock: bool = False`
  - `start_time_utc: datetime | None = None` (required only for `period_type="custom"`)
  - `end_time_utc: datetime | None = None` (required only for `period_type="custom"`)
- **Responses:** `200` (`MultiMeterPeriodConsumptionResult`), `404`, `422`, `503`.

### 4.2 Endpoint B — Single-Meter Cumulative Interval Ledger
- **Route:** `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals`
- **Path Parameters:** `plant_id`, `meter_id`, `parameter_code` (`Path(min_length=1)`)
- **Query Parameters:**
  - `start_time_utc: datetime` (**REQUIRED**, inclusive lower bound on `interval_end_utc`, timezone-aware ISO-8601)
  - `end_time_utc: datetime` (**REQUIRED**, exclusive upper bound on `interval_end_utc`, timezone-aware ISO-8601; max span `366` days)
  - `calculation_statuses: list[CumulativeCalculationStatus] | None = None` (optional repeated filter; `422` if passed empty or with unsupported status)
  - `standard_intervals_only: bool = False` (see Section 5 for explicit `NULL` cadence rejection rule)
  - `cursor: str | None = None` (optional opaque keyset continuation token from prior `next_cursor`)
  - `limit: int = DEFAULT_TELEMETRY_QUERY_LIMIT` (`1000`, valid range `1..5000`)
- **Responses:** `200` (`CumulativeIntervalLedgerResult`), `404`, `422`, `503`.

### 4.3 Interval Ledger Ordering, Keyset Cursor & Concurrency Behaviour
- **Deterministic Total Ordering & Tie-Breaker:**
  - Always `ORDER BY cumulative_register_intervals.interval_end_utc ASC, cumulative_register_intervals.id ASC`.
  - Although `uq_cri_meter_param_interval_end` already enforces unique `(meter_parameter_id, interval_end_utc)` in the database, including primary key `id` guarantees a strict tie-breaker across all SQL dialects and query shapes.
- **Keyset Cursor Pagination (Instead of `OFFSET`):**
  - `cursor` / `next_cursor` encode `{"v": 1, "end_utc": "<ISO-8601 Z>", "id": <int>}` as URL-safe base64 JSON (`pagination_mode="keyset_cursor"`).
  - First page omits `cursor`; malformed, unparseable, negative-`id`, naive-timestamp, or out-of-window (`cursor_end_utc < start_dt or >= end_dt`) cursors raise `MasterDataValidationError` (**HTTP `422`**).
  - Subsequent pages apply keyset filter:
    `(interval_end_utc > cursor_end_utc) OR (interval_end_utc == cursor_end_utc AND id > cursor_id)`.
  - Service executes `.limit(limit + 1)`:
    - `has_more = len(rows) > limit`
    - `page_rows = rows[:limit]`
    - `next_cursor` is encoded from `(page_rows[-1].interval_end_utc, page_rows[-1].id)` when `has_more` is `True`, else `None`.
    - Response includes `limit`, `returned_count`, `has_more`, `next_cursor`, and `pagination_mode="keyset_cursor"`.
- **Effect of Concurrent Inserts / Upserts:**
  - **Append-forward ingestion** (new intervals added with `interval_end_utc > last_returned_end_utc`): keyset cursor resumes strictly after `(cursor_end_utc, cursor_id)` with **zero duplicate rows and zero skipped rows** (avoiding `OFFSET` shift bugs), cleanly reaching newly persisted tail rows inside `[start_dt, end_dt)`.
  - **Out-of-order historical backfill** (a row inserted with `interval_end_utc <= cursor_end_utc` after page 1 was already fetched): subsequent pages will not duplicate earlier rows or shift backward; seeing late backfilled rows earlier than the cursor requires re-querying from page 1 (`cursor=None`).
  - **In-place `ON CONFLICT` updates** of already-returned rows remain isolated to prior pages (`READ COMMITTED` snapshot per page HTTP request).

---

## 5. `standard_intervals_only` Policy (When `expected_interval_seconds` Is `NULL`)

All 30 `energy_consumption` `MeterParameter` rows currently have `expected_interval_seconds = NULL`. Because an unconfigured expected cadence makes it **impossible to know** what constitutes a "standard" interval duration, returning `200 OK` with `intervals=[]` (`returned_count=0`) would falsely equate **"unknown cadence"** with **"zero standard intervals in this window"**.

Therefore, Step E2 enforces explicit rejection/diagnostics:
1. **When `standard_intervals_only=true` and `mp.expected_interval_seconds is None` (or `<= 0`):**
   - **MUST NOT** return `200` with empty `intervals=[]`.
   - Raise `MasterDataValidationError` (**HTTP `422 Unprocessable Content`**) with deterministic diagnostic prefix:
     `"EXPECTED_INTERVAL_UNCONFIGURED: standard_intervals_only=true is unsupported because expected_interval_seconds is not configured (NULL) for meter '<meter_id>' parameter '<parameter_code>'."`
   - *(Note on endpoint inspection vs `422`: rejecting the unsupported filter parameter with `422` + `EXPECTED_INTERVAL_UNCONFIGURED` cleanly protects list consumers that check `intervals.length === 0`, while leaving the default unfiltered `/intervals` call working with `200 OK`.)*
2. **When `standard_intervals_only=false` (default) and `mp.expected_interval_seconds is None`:**
   - Returns `200 OK` with all matching ledger rows classified explicitly as `"duration_unverified"` (`is_usable_for_rate_kpi=False`), alongside:
     - `expected_interval_seconds = None`
     - `cadence_status = "unconfigured"`
     - `standard_interval_filtering_supported = False` (so clients know upfront that `standard_intervals_only=true` is unsupported!)
     - `peak_standard_interval_delta = None`, `peak_standard_interval_end_utc = None`
     - `"EXPECTED_INTERVAL_UNCONFIGURED"` in `quality_warnings` (plus `"NON_UNIFORM_INTERVAL_DURATION"` when mixed durations such as `506s` and `3600s` occur).
3. **When `mp.expected_interval_seconds` IS configured (`> 0`) and `standard_intervals_only=true`:**
   - Filtering uses SQL-level exact cadence matching (`calculation_status == 'computed'`, `interval_start_utc IS NOT NULL`, and dialect-safe exact second difference `== expected_interval_seconds` inside SQL, or keyset-batched scanning if cross-dialect SQL diff is unavailable) so `.limit(limit + 1)` yields **exact `has_more` and `next_cursor`** without partial pages.

---

## 6. Query / Service Design & Shared Refactor (`cumulative_queries.py`)

1. **Extract Shared Period Evaluator:** Refactor Step E1's interval validation/aggregation loop in `get_meter_period_consumption` into `_evaluate_meter_period_from_intervals(...)` reused identically by single-meter and multi-meter queries (zero duplicate business rules).
2. **Extract Generalized Multi-MP Anchor Filter:** Build `_cumulative_anchor_filters_for_column(mp_ids, parameter)` matching Step E1/Step D `_cumulative_anchor_filters` predicates, applying per-MP `target_unit_code` and `register_max_value` checks cleanly.
3. **Batched Multi-Meter Execution Sequence (`get_multi_meter_period_consumption`):**
   - **Query 1:** `Plant` (`db.get`) & Query 2: `MeasurementParameter` (`db.get`) — or unified `validate_plant_and_parameter` (2 tiny PK lookups).
   - **Query 3:** Batch `Meter` check (`SELECT ... WHERE meter_id IN sorted_ids`), rejecting unknown IDs (`404`) deterministically before cross-plant mismatches (`422`).
   - **Query 4:** Batch `MeterParameter` + `EngineeringUnit.display_symbol` join (`WHERE meter_id IN ... AND parameter_code = ...`), partitioning unconfigured/inactive meters into immediate `unavailable` items.
   - **Query 5:** Batch `MAX(timestamp_utc) GROUP BY meter_parameter_id` on `normalized_telemetry_samples` for eligible MPs.
   - **Query 6 (+ optional Query 7 in `observed_span`):**
     - `strict`: batch `SELECT` at `(requested_start_utc, requested_end_utc)` (or bounded tolerance windows when configured).
     - `observed_span`: batch `MIN(timestamp_utc), MAX(timestamp_utc) GROUP BY meter_parameter_id` within `[requested_start_utc, requested_end_utc]`, followed by a single batched `(meter_parameter_id, timestamp_utc) IN endpoint_pairs` point fetch (`<= 2 * N` rows, zero full-history sample scan).
   - **Query 7 / 8:** Single batched `SELECT` on `cumulative_register_intervals` scoped tightly via per-MP range disjunctions (`or_(and_(mp_id == id_i, interval_end_utc > start_i, interval_end_utc <= end_i), ...)`) ordered by `(meter_parameter_id ASC, interval_end_utc ASC, id ASC)` and bounded by `.limit(MAX_MULTI_METER_INTERVAL_SCAN_ROWS + 1)`.
4. **Preserve Step E1 Quality & Failure Semantics:** Zero increments (`0.00000000`), `gap_computed` (`is_continuous_verified=False`, `"PERIOD_CONTAINS_COMMUNICATION_GAPS"`), `INTERMEDIATE_INVALID_SAMPLES_SKIPPED` (`status="partial"`), and fail-closed blocking on resets/rollovers/negative deltas/corrupt chains per meter.

---

## 7. Response Schemas (`backend/app/schemas/telemetry_query.py`)

All Step E2 DTOs enforce `ConfigDict(extra="forbid")`, `Decimal` (`max_digits=24, decimal_places=8, allow_inf_nan=False`), and `require_timezone_aware`:

1. **`IntervalClassification`:** `Literal["standard", "partial_short", "extended_span", "duration_unverified", "long_gap", "no_baseline", "reset_computed", "rollover_computed", "unresolved"]`
2. **`PlantTotalStatus`:** `Literal["blocked_pending_sld"]`
3. **`MultiMeterPeriodConsumptionItem`:** Per-meter status, consumption, boundaries, coverage, cadence, gaps, skipped invalid counts, `quality_warnings`, `diagnostic_code`, `reason`, traceability IDs, with nullable `meter_parameter_id`, `unit_code`, `unit_symbol` (for Meter `22` / unconfigured items).
4. **`MultiMeterPeriodConsumptionResult`:**
   - Envelope metadata (`plant_id`, `plant_name`, `timezone`, `parameter_code`, `parameter_display_name`, window/preset fields, `requested_meter_ids`).
   - Plant safety lock: `plant_total_kwh: Decimal | None = None`, `plant_total_status: PlantTotalStatus = "blocked_pending_sld"`, `plant_total_reason: str`.
   - Selected-meter combined summary: `selected_meters_total_kwh: Decimal | None = None`, `selected_meters_total_status: PeriodConsumptionStatus`, `selected_meters_is_continuous_verified: bool = False`, `selected_meters_has_gap_intervals: bool = False`, `selected_meters_hierarchy_verified: bool = False`, `selected_meters_quality_warnings: list[str]`, `selected_meters_total_note: str`.
   - Status counters: `requested_meter_count`, `complete_count`, `partial_count`, `unavailable_count`.
   - `meters: list[MultiMeterPeriodConsumptionItem]`.
5. **`CumulativeIntervalLedgerItem`:** All persisted interval metrics, `duration_seconds`, `interval_classification`, `is_usable_for_period_total`, `is_usable_for_rate_kpi`, and all 5 FK traceability IDs (`previous_sample_id`, `current_sample_id`, `previous_observation_id`, `current_observation_id`, `ingestion_job_id`).
6. **`CumulativeIntervalLedgerResult`:** Ledger metadata, `expected_interval_seconds`, `cadence_status`, `standard_interval_filtering_supported: bool`, `observed_durations_seconds`, `standard_intervals_only`, `calculation_statuses`, `pagination_mode: Literal["keyset_cursor"] = "keyset_cursor"`, `limit`, `returned_count`, `has_more`, `next_cursor: str | None = None`, `quality_warnings`, `peak_standard_interval_delta: Decimal | None = None`, `peak_standard_interval_end_utc: datetime | None = None`, and `intervals: list[CumulativeIntervalLedgerItem]`.

---

## 8. Performance Bounds & Supporting Database Indexes

### 8.1 Explicit Limits & Bounded History Guarantees
| Guardrail | Configured Limit | Purpose |
|---|---|---|
| `MAX_MULTI_METER_QUERY_COUNT` | `200` unique meters | Caps fan-out per multi-meter request. |
| Raw `meter_ids` query list cap | `1000` raw tokens | Caps duplicate-heavy query strings before dedup. |
| `MAX_TELEMETRY_QUERY_SPAN_DAYS` | `366` days | Prevents unbounded multi-year time-window scans. |
| `MAX_MULTI_METER_INTERVAL_SCAN_ROWS` | `50,000` rows | Hard upper bound on `.limit(50_001)` in multi-meter `cumulative_register_intervals` fetch (raises `422` if exceeded instead of OOM/loading unbounded history across 200 meters x 366 days). |
| `/intervals` `limit` | `1..5,000` (default `1,000`) | Caps ledger page payload size via keyset `.limit(limit + 1)`. |
| `observed_span` sample scan | `<= 2 * N` (`<= 400`) rows | Uses SQL `MIN`/`MAX` + point lookup; never loads interior hourly/sub-hourly sample rows across `200` meters x `366` days. |

### 8.2 Constant SQL Query Budget
- **Multi-meter `/consumption`:** Constant `O(1)` **`<= 8` SQL queries** total (`<= 7` in `strict` exact-match, `<= 8` in `observed_span`) regardless of whether `1`, `10`, `100`, or `200` meters are queried.
- **Single-meter `/intervals`:** Constant **`<= 5` SQL queries** per page (`Plant`, `MeasurementParameter`, `Meter`, `MeterParameter`+`Unit`, and keyset-paginated `CumulativeRegisterInterval` `.limit(limit + 1)`).

### 8.3 Supporting Database Indexes (Existing `0006` Schema — No Migration Needed)
- `meters`: Primary key `meter_id` and `ix_meters_plant_active (plant_id, is_active)` for batch `meter_id IN (...)` validation.
- `meter_parameters`: `uq_meter_parameters_meter_param (meter_id, parameter_code)` and `ix_meter_parameters_parameter_code` for batch MP metadata loading.
- `normalized_telemetry_samples`:
  - `ix_nts_param_kpi_timestamp (meter_parameter_id, is_usable_for_official_kpi, timestamp_utc)` for `MAX`/`MIN` KPI-usable boundary and latest-sample aggregation.
  - `uq_nts_meter_parameter_timestamp (meter_parameter_id, timestamp_utc)` for exact endpoint point-fetches.
- `cumulative_register_intervals`:
  - `uq_cri_meter_param_interval_end (meter_parameter_id, interval_end_utc)` for `/intervals` keyset pagination (`interval_end_utc >= start AND < end ORDER BY interval_end_utc, id`) and per-MP `(interval_end_utc > start_i AND <= end_i)` multi-meter range scans.
  - `ix_cri_meter_param_interval (meter_parameter_id, interval_start_utc, interval_end_utc)` and primary key `id` for tie-breaking.

---

## 9. Planned Test Cases (`test_cumulative_queries.py` & `test_cumulative_queries_api.py`)

### 9.1 Multi-Meter & Query-Count Tests (`test_cumulative_queries.py`)
1. **Multi-meter validation matrix (`meter_ids`):**
   - Omitted / empty `meter_ids`, blank `"   "`, `> 200` unique IDs -> `MasterDataValidationError`.
   - Duplicate IDs (`[" 2 ", "2", "4"]`) -> deduplicated cleanly (`requested_meter_ids == ["2", "4"]`).
   - Unknown ID / excluded Meter `1` (alone or mixed `[2, 1]`) -> `MasterDataNotFoundError` (`404`).
   - Cross-plant ID (alone or mixed `[2, OTHER]`) -> `MasterDataValidationError` (`422`).
   - Mixed `[1, OTHER_PLANT]` vs `[OTHER_PLANT, 1]` -> deterministic `MasterDataNotFoundError` (`404`) precedence.
   - Mixed `[2, 22]` -> succeeds (`200`), Meter `22` item is `"unavailable"` (`METER_PARAMETER_NOT_CONFIGURED`).
2. **Combined total & status propagation rules:**
   - All `"complete"` (gap-free) -> `selected_meters_total_status="complete"`, exact sum, `selected_meters_is_continuous_verified=True`.
   - Mixed `"complete"` + gap-containing Meter `24` -> `selected_meters_total_status="complete"`, `selected_meters_is_continuous_verified=False`, `selected_meters_has_gap_intervals=True`, `"PERIOD_CONTAINS_COMMUNICATION_GAPS"` present.
   - Mixed `"complete"` + `"partial"` (`observed_span` / `INTERMEDIATE_INVALID_SAMPLES_SKIPPED`) -> `selected_meters_total_status="partial"` (never `"complete"`), exact non-prorated sum, `selected_meters_is_continuous_verified=False`.
   - Any `"unavailable"` item (strict missing boundary, negative/reset/rollover unresolved, Meter `22`, inactive MP) -> `selected_meters_total_kwh=None`, `selected_meters_total_status="unavailable"`.
   - Always assert `plant_total_kwh is None`, `plant_total_status == "blocked_pending_sld"`, `selected_meters_hierarchy_verified is False`.
3. **Parametrized `O(1)` query-count test (`1`, `10`, `100`, `200` meters):**
   - Seed `200` meters in SQLite; run `@pytest.mark.parametrize("meter_count", [1, 10, 100, 200])` with SQLAlchemy `before_cursor_execute` listener on both `strict` and `observed_span` modes, asserting SQL statement count stays constant (`<= 8` statements at `1`, `10`, `100`, and `200` meters, zero `O(N)` growth).
4. **Interval scan budget safety test:**
   - Verify exceeding `MAX_MULTI_METER_INTERVAL_SCAN_ROWS` (tested with monkeypatched low threshold in unit test) raises `MasterDataValidationError` cleanly rather than loading unbounded rows.
5. **Single-vs-multi-meter parity & PostgreSQL extension (`TEST_POSTGRES_URL`):**
   - Verify item-by-item equality with `get_meter_period_consumption` across all presets/modes and extend the optional `TEST_POSTGRES_URL` test to cover multi-meter and `/intervals`.

### 9.2 Interval Ledger & Keyset Pagination Tests (`test_cumulative_queries.py`)
1. **`standard_intervals_only` & `NULL` cadence:**
   - When `expected_interval_seconds=None`: `standard_intervals_only=False` succeeds (`cadence_status="unconfigured"`, `standard_interval_filtering_supported=False`, `"duration_unverified"`, `peak_standard_interval_delta=None`, `"EXPECTED_INTERVAL_UNCONFIGURED"`); `standard_intervals_only=True` raises `MasterDataValidationError` containing `"EXPECTED_INTERVAL_UNCONFIGURED"` (never returns `[]`).
   - When `expected_interval_seconds=3600`: separates `"standard"` (`3600s`) vs `"partial_short"` (`506s`) vs `"extended_span"` (`7200s`); `standard_intervals_only=True` returns exact `"standard"` rows with accurate `has_more`/`next_cursor` across page boundaries.
2. **All classifications & 5 FK traceability:** `no_baseline`, `unresolved`, `long_gap`, `reset_computed`, `rollover_computed`, `computed`, plus `calculation_statuses` filtering (`422` if empty/invalid).
3. **Keyset pagination & concurrent insert simulation:**
   - Page through multi-row window with `limit=2`, verifying deterministic `(interval_end_utc, id)` order, `has_more`, `next_cursor`, final `next_cursor=None`, and `422` on malformed/corrupt/naive cursor.
   - Insert a newer interval at the tail between page 1 and page 2 fetches -> confirm zero duplicates, zero skipped rows, and page traversal reaches the new tail row inside `[start_dt, end_dt)`.
   - Insert an earlier backfill row (`<= cursor_end_utc`) between page 1 and page 2 -> confirm page 2 resumes cleanly after cursor without repeating page-1 items.

### 9.3 API & HTTP Lifecycle Tests (`test_cumulative_queries_api.py`)
1. **Route registration & OpenAPI schema checks:** Confirm both Step E2 endpoints, query parameters (including required `meter_ids`, `cursor`, `standard_intervals_only`), and `200`/`404`/`422`/`503` responses.
2. **In-process handler tests:** Direct verification of `read_multi_meter_period_consumption` and `read_cumulative_intervals` (`200`, `404` on Meter `1` / Meter `22` single-meter `/intervals`, `200` Meter `22` unavailable item on multi-meter, `422` `standard_intervals_only=true` with `NULL` cadence, simulated `SQLAlchemyError` -> `503`).
3. **Full HTTP `TestClient(app)` tests (Closing Step E1 Caveat #1):** Add dedicated `TestClient` suite exercising real URL routing, query-string coercion/rejection (`422` on omitted `meter_ids`, invalid enum strings, malformed ISO timestamps, invalid `cursor`), `Depends(get_db)` override/cleanup, and wire JSON serialization (`200`/`404`/`422`/`503`) to run where ASGI/sockets are unblocked.

---

## 10. Risks & Dependencies

1. **ASGI / `TestClient` Windows Sandbox Limitation (Step E1 Caveat #1):** Live `TestClient` HTTP tests cannot complete inside the socket-restricted sandbox; plan includes both sandbox-runnable handler/OpenAPI checks and `TestClient` HTTP tests to verify outside socket restrictions before release.
2. **Hierarchy Double-Counting Guard:** Until SLD topology is modeled and `include_in_plant_total` is populated, UI/API consumers must heed `plant_total_status="blocked_pending_sld"` and `selected_meters_hierarchy_verified=false` rather than presenting an arbitrary selected-meter sum as an official plant total.
3. **Scan Budget vs Large Multi-Meter Windows:** `MAX_MULTI_METER_INTERVAL_SCAN_ROWS=50,000` safely covers ~69 days across 30 Plant 2011 hourly meters (~10 days across 200 hourly meters); if future sub-minute multi-month queries are needed across 200 meters, SQL window aggregation or async reporting would be required later.
4. **Dependencies:** Step E1 service/schemas (`cumulative_queries.py`, `telemetry_query.py`, `telemetry.py`), shared validators (`telemetry_queries.py`, `cumulative_persistence.py`, `master_data_common.py`), and Alembic `0006` persistence tables/indexes.
