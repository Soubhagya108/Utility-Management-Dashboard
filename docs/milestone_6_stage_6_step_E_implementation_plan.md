# Milestone 6 — Stage 6 / Step E: Consumption Query Service & API Implementation Plan (Revision 1)

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Design Only — Revision 1 (zero application code edits, zero database schema/data changes, zero migrations, zero commits/pushes)
- **Prerequisite State Verified (Step D Complete):** `utility_dashboard_test` (`Alembic 0006_telemetry_persistence`), `639` `energy_consumption` normalized samples and `639` `cumulative_register_intervals` (`593` `computed`, `16` `gap_computed`, `30` `no_baseline`) across `30` clean meters (`2..21, 23..30, 95, 98`).

---

## 1. Current Architecture Findings

### 1.1 Existing Modules & Conventions Inspected
| Layer | Inspected File | Verified Conventions & Reusable Building Blocks |
|---|---|---|
| **Query Service** | `backend/app/services/telemetry_queries.py` | Provides `get_latest_telemetry_reading`, `get_telemetry_time_series`, `get_multi_meter_telemetry_series`; validates plant/parameter/meters without N+1 queries; exposes `_normalize_required_identifier`, `_coerce_utc_datetime`, `_validate_time_window` (max `366` days), `_validate_limit` (`1..5000`, default `1000`), `_restore_utc`, `_validate_plant_and_parameter`, `_validate_meters_in_plant` (max `200` meters), `_load_meter_parameter_metadata`; raises `MasterDataNotFoundError` / `MasterDataValidationError` / `MasterDataDatabaseError`. |
| **Query Schemas** | `backend/app/schemas/telemetry_query.py` | Pydantic v2 DTOs with `ConfigDict(extra="forbid")`, `Decimal` (`max_digits=24, decimal_places=8, allow_inf_nan=False`), timezone-aware UTC validation (`require_timezone_aware`), `limit`/`returned_count`/`has_more` pagination (`limit + 1` fetch pattern). |
| **FastAPI Routes** | `backend/app/api/v1/endpoints/telemetry.py` & `backend/app/api/v1/router.py` | Mounted under `/api/v1/telemetry`. Reuses `Depends(get_db)`, `require_nonempty_path_id`, `http_exception_for_service_error` (`404`/`422`/`503`), repeated `Query(...)` filters (`meter_ids`), OpenAPI `responses`. *(No auth/RBAC implemented yet — keep localhost/dev only.)* |
| **Persistence Models & Indexes** | `backend/app/models/telemetry_persistence.py`, `backend/app/models/meter.py`, `backend/alembic/versions/0006_create_telemetry_persistence.py` | `cumulative_register_intervals` already defines `UNIQUE (meter_parameter_id, interval_end_utc)` (`uq_cri_meter_param_interval_end`), `ix_cri_meter_param_interval` (`(meter_parameter_id, interval_start_utc, interval_end_utc)`), `ix_cri_ingestion_job_id`, FKs to `meter_parameters`, `normalized_telemetry_samples` (`previous_sample_id`, `current_sample_id`), `telemetry_source_observations` (`previous_observation_id`, `current_observation_id`), `telemetry_ingestion_jobs` (`ingestion_job_id`), and `engineering_units`. All `30` `energy_consumption` `MeterParameter` rows currently have `reset_policy='flag_unavailable'`, `register_max_value=NULL`, `boundary_tolerance_seconds=NULL`, and `expected_interval_seconds=NULL`. |
| **Cumulative Engine & Persistence** | `backend/app/services/cumulative_register.py`, `backend/app/services/cumulative_persistence.py` | Step D persisted `computed` (`NORMAL_INCREMENT`, `ZERO_INCREMENT`), `gap_computed` (`LONG_DATA_GAP_SPAN`), and `no_baseline` (`FIRST_READING_NO_BASELINE`). Invalid/negative/conflicted readings never become baselines (`_cumulative_anchor_filters`). |
| **Hierarchy & Plant Totals** | `backend/app/services/meter_hierarchy_aggregation.py` | All `31` Plant 2011 meters currently have `include_in_plant_total=False` and `parent_meter_id=NULL` pending verified SLD. Cross-meter plant totals remain blocked. |

### 1.2 Plant 2011 Data & Cadence Findings
- **Observation Window & Midnight Behavior:** Archive span `[2026-12-20T07:08:26Z, 2026-12-21T07:08:26Z)` contains `:00 UTC` (`:30 Asia/Kolkata`) snapshots from `2026-12-20T08:00:00Z` to `2026-12-21T07:00:00Z` plus one trailing snapshot at `2026-12-21T07:08:26Z`. Because `00:00:00+05:30` equals `18:30:00Z`, zero samples sit on IST midnight boundaries.
- **Origin of the `506`-Second Interval:** In the historical InfluxDB simulator export (`aggregation="last reading per field and tag set in each UTC hour"`), InfluxDB `aggregateWindow` emitted top-of-hour `:00Z` boundaries through `2026-12-21T07:00:00Z` and truncated the final partial hour at window close `2026-12-21T07:08:26Z` (`506` seconds = `8m 26s` after `07:00:00Z`), producing `30` `506s` slices (`27` positive + `3` zero increments).
- **Exclusions:** Meter `1` (`APFC_Slitting` / `WBL_1_Coil_Feed_Line` conflict) is unregistered (`404`); Meter `22` (`Shade_Light`) is registered for diagnostics only with zero `energy_consumption` `MeterParameter` (`0` samples, `0` intervals).

### 1.3 Index & Query Performance Assessment
- `uq_cri_meter_param_interval_end` serves per-meter chronological queries (`WHERE meter_parameter_id = :id AND interval_end_utc >= :start AND interval_end_utc < :end ORDER BY interval_end_utc ASC`) and batched multi-meter lookups (`IN (:sorted_mp_ids)`) in one SQL query without N+1 queries.
- `ix_nts_param_kpi_timestamp` accelerates boundary endpoint resolution on `normalized_telemetry_samples`.
- **Conclusion:** Existing `0006` indexes are sufficient; **zero schema changes or Alembic migrations are needed**.

---

## 2. Mandatory Design Policies & Service Architecture

Implement cumulative query functions in **`backend/app/services/cumulative_queries.py`**, reuse shared validators/metadata helpers from **`backend/app/services/telemetry_queries.py`**, add Pydantic v2 contracts (`ConfigDict(extra="forbid")`) in **`backend/app/schemas/telemetry_query.py`**, and expose read-only routes in **`backend/app/api/v1/endpoints/telemetry.py`**.

### 2.1 Policy 1 — Reset & Rollover (No Rollover Calculations in Step E)
- **No Rollover Calculations:** Step E does **not** implement rollover wrapping calculations, infer register rollovers, or assume any hardware `register_max_value`. All Plant 2011 `energy_consumption` parameters remain on `reset_policy = "flag_unavailable"` and `register_max_value = NULL`.
- **Negative / Reset-Like / Possible Rollover Blocking:** Any stored interval in `(actual_start_utc, actual_end_utc]` with:
  - Any stored interval in `(actual_start_utc, actual_end_utc]` with:
    - `calculation_status == "unresolved"` due to negative/reset/rollover/bound failure (`NEGATIVE_DELTA_UNRESOLVED`, `MISSING_ROLLOVER_THRESHOLD_RATIO`, `ROLLOVER_THRESHOLD_NOT_MET`, `NEGATIVE_DELTA_ACROSS_LONG_GAP`, `CONFLICTING_DUPLICATE_TIMESTAMP`, `COUNTER_OUT_OF_BOUNDS`, `COUNTER_ABOVE_REGISTER_MAX`, `UNIT_MISMATCH`), OR
    - any unexpected rollover/reset flag (`rollover_applied=True` or `reset_applied=True`) while `reset_policy == "flag_unavailable"`:
  **MUST block period consumption and keep the result strictly `status = "unavailable"`, `consumption_kwh = null`**, preserving the underlying `diagnostic_code` (e.g., `"NEGATIVE_DELTA_UNRESOLVED"` or `"UNKNOWN_RESET_OR_ROLLOVER"`) without fabricating or subtracting endpoints.

### 2.2 Policy 2 — Single-Meter First Scope & Explicit Multi-Meter Rules (No Plant Totals)
- **First Supported Scope (Single-Meter):** Primary focus is single-meter interval and period consumption (`GET .../meters/{meter_id}/parameters/{parameter_code}/intervals` and `GET .../meters/{meter_id}/parameters/{parameter_code}/consumption`).
- **Multi-Meter Scope (Explicit Meter IDs Required):**
  - `GET .../plants/{plant_id}/parameters/{parameter_code}/consumption` **MUST require non-empty explicit `meter_ids`** (`?meter_ids=2&meter_ids=4`, bounded `1..MAX_MULTI_METER_QUERY_COUNT`).
  - Omitting `meter_ids` is rejected with **HTTP `422`** (`MasterDataValidationError: "Explicit meter_ids are required for cumulative multi-meter queries."`) rather than implicitly loading/aggregating all plant meters.
  - Every requested meter ID is validated against the plant (`404` if unknown, `422` if mismatched plant; if an explicit meter like Meter `22` has no `energy_consumption` `MeterParameter`, it returns an explicit item `status = "unavailable"`, `consumption_kwh = null`, `diagnostic_code = "METER_PARAMETER_NOT_CONFIGURED"` rather than failing silently or guessing values).
- **Plant-Wide Totals Strictly Blocked:** Multi-meter responses MUST keep **`plant_total_kwh = null`**, **`plant_total_status = "blocked_pending_sld"`**, and include no cross-meter sums until SLD topology and `include_in_plant_total` rules are confirmed.

### 2.3 Policy 3 — Interval Classification (`506s` Partial Short & Unknown Cadence Uncertainty)
- Do **not** assume a `3600`-second standard cadence when `MeterParameter.expected_interval_seconds` is `NULL`/unknown (as is currently true on all `30` Plant 2011 `energy_consumption` rows).
- Classify each `cumulative_register_intervals` row deterministically and preserve cadence uncertainty in the response:
  - Always include `duration_seconds: int | None` (computed as `int((interval_end_utc - interval_start_utc).total_seconds())`), `expected_interval_seconds: int | None` (from `MeterParameter`), and `cadence_status: Literal["configured", "unconfigured"]`:
    1. When `calculation_status == "no_baseline"` -> `interval_classification = "no_baseline"`, `is_usable_for_period_total = False`, `is_usable_for_rate_kpi = False`.
    2. When `calculation_status == "unresolved"` -> `interval_classification = "unresolved"`, `is_usable_for_period_total = False`, `is_usable_for_rate_kpi = False`.
    3. When `calculation_status == "gap_computed"` -> `interval_classification = "long_gap"` (`5h`/`7h`/`10h` spans), `is_usable_for_period_total = True` (only with mandatory uncertainty warning), `is_usable_for_rate_kpi = False`.
    4. When `calculation_status == "computed"`:
       - **Case A — `expected_interval_seconds` IS configured (`> 0`):**
         - `duration_seconds == expected_interval_seconds` -> `"standard"` (`is_usable_for_rate_kpi = True`).
         - `0 < duration_seconds < expected_interval_seconds` (such as a `506s` slice under `3600s` expected cadence) -> `"partial_short"` (`is_usable_for_rate_kpi = False`, flag `"SHORT_PARTIAL_INTERVAL"`).
         - `duration_seconds > expected_interval_seconds` -> `"extended_span"` (`is_usable_for_rate_kpi = False`).
       - **Case B — `expected_interval_seconds` is `NULL` (Unknown / Unconfigured Cadence):**
         - **Do NOT silently treat `computed` intervals as `"standard"` (`3600s`)!**
         - Mark `cadence_status = "unconfigured"` and `interval_classification = "duration_unverified"` with **`is_usable_for_rate_kpi = False`**, set `peak_standard_interval_delta = null`, emit `"EXPECTED_INTERVAL_UNCONFIGURED"`, and expose **`observed_durations_seconds`** so consumers see `3600s` vs `506s` (`8m 26s`) explicitly and never conflate a `506s` slice with a `1h` reading.
         - When distinct sub-gap durations exist (e.g., `506s` alongside `3600s`), attach `"NON_UNIFORM_INTERVAL_DURATION"` so truncated window slices remain visually distinguished without assuming an unconfigured cadence. When `expected_interval_seconds` IS configured in master data (e.g., `3600`), full-cadence rows promote cleanly to `"standard"` and shorter slices to `"partial_short"`.
         - Under `standard_intervals_only: bool = False`: if `expected_interval_seconds` is `NULL` when `standard_intervals_only=True` is requested, return **`0` intervals** with `quality_warnings = ["EXPECTED_INTERVAL_UNCONFIGURED"]` rather than guessing `3600s`.

### 2.4 Policy 4 — Historical Periods & `Asia/Kolkata` Reference-Date Rules
- **Timezone (`Asia/Kolkata`):** Always resolve local calendar bounds using `ZoneInfo(plant.timezone)` (`"Asia/Kolkata"` = `UTC+05:30`, DST-safe) and convert half-open bounds `[requested_start_local, requested_end_local)` to UTC `[requested_start_utc, requested_end_utc)`.
- **No Silent Real-Current-Date Fallback on Historical Data:**
  - `period_type`: `"today" | "yesterday" | "current_month" | "previous_month" | "custom"`.
  - **`custom`:** Always supported via explicit timezone-aware `start_time_utc < end_time_utc` (max span `366` days).
  - **Relative presets (`today`, `yesterday`, `current_month`, `previous_month`):**
    - Accept explicit `reference_date_local: date | None = None` (`YYYY-MM-DD` in `plant.timezone`).
    - When `reference_date_local` is **omitted**, the query service checks the plant/meter's latest stored reading timestamp `latest_sample_utc`:
      - If `use_live_clock: bool = False` (safe default) and `reference_date_local` is omitted: **reject with HTTP `422`** (`"reference_date_local is required for relative period presets unless use_live_clock=true is explicitly requested."`), preventing historical archives from ever silently evaluating wall-clock `today`/`yesterday`/`current_month` against a later date and returning misleading results!
      - Only when `use_live_clock=true` is explicitly requested (e.g., future live plant dashboard) does it anchor to `datetime.now(ZoneInfo(plant.timezone)).date()`.
    - Response always echoes `period_anchor_source` (`"explicit_reference_date" | "live_clock" | "custom_utc_bounds"`), `reference_date_local`, `requested_start_utc/end_utc`, and `requested_start_local/end_local` + `latest_available_sample_utc` so callers always know whether the window matches archive coverage.

### 2.5 Policy 5 — Boundary Modes & Invalid Intermediate Samples
- **`boundary_mode: Literal["strict", "observed_span"] = "strict"`:**
  - **`strict` (Default):** Requires valid KPI-usable cumulative-eligible readings matching exact `requested_start_utc` and `requested_end_utc` (or within `MeterParameter.boundary_tolerance_seconds` ONLY if explicitly configured `> 0`; `NULL` on Plant 2011 means exact match). Missing start and/or end readings return **`status = "unavailable"`**, **`consumption_kwh = null`**, `diagnostic_code = "MISSING_BOUNDARY_READINGS"` (never silently shift to nearest reading and never return `0`).
  - **`observed_span`:** Resolves earliest (`S_first`) and latest (`S_last`) valid cumulative-eligible readings inside `[requested_start_utc, requested_end_utc]`:
    - `< 2` samples (`0` or `1`, e.g., single `no_baseline` reading) -> **`status = "unavailable"`**, **`consumption_kwh = null`**, `diagnostic_code = "INSUFFICIENT_OBSERVATIONS"`.
    - `>= 2` samples -> if `actual_start_utc > requested_start_utc` OR `actual_end_utc < requested_end_utc`, returns **`status = "partial"`** (`covered_seconds`, `expected_seconds`, `coverage_ratio < 1.0`, never `"complete"`, never extrapolated/prorated!).
- **How Invalid Intermediate Samples Affect Period Consumption & Coverage:**
  - Step D (`cumulative_persistence.py`) guarantees invalid/conflicted/negative samples never become baselines, emitting `unresolved` (`INVALID_INPUT_SAMPLE` / `MISSING_INPUT_VALUE` / `COUNTER_OUT_OF_BOUNDS` / `CONFLICTING_DUPLICATE_TIMESTAMP`) on the bad timestamp and flagging `"INTERMEDIATE_INVALID_SAMPLES_SKIPPED"` on the enclosing bridged valid interval.
  - Inside Step E's period continuity check over `(actual_start_utc, actual_end_utc]`:
    1. If any blocking anomaly exists (`NEGATIVE_DELTA_UNRESOLVED`, `CONFLICTING_DUPLICATE_TIMESTAMP`, `MISSING_ROLLOVER_THRESHOLD_RATIO`, `ROLLOVER_THRESHOLD_NOT_MET`, `NEGATIVE_DELTA_ACROSS_LONG_GAP`, `COUNTER_OUT_OF_BOUNDS`, `COUNTER_ABOVE_REGISTER_MAX`, `UNIT_MISMATCH`, unknown reset/rollover, or duplicate/overlapping interval chain discrepancy), return **`status = "unavailable"`**, **`consumption_kwh = null`**, preserving the exact blocking `diagnostic_code`.
    2. If skipped invalid source readings occurred (`INTERMEDIATE_INVALID_SAMPLES_SKIPPED` or `INVALID_INPUT_SAMPLE` / `MISSING_INPUT_VALUE` bridged cleanly between valid endpoints inside `(actual_start_utc, actual_end_utc]`):
       - Period **MUST NOT** return `status = "complete"` — **downgrade strictly to `status = "partial"`** (preserving `consumption_kwh` only as the bridged endpoint delta across valid samples).
       - Populate explicit coverage/quality fields:
         - `has_intermediate_invalid_skipped = True`
         - `skipped_invalid_sample_count` (count of skipped invalid points inside the window)
         - `unverified_skipped_seconds` (duration of the bridged interval(s) containing skipped invalid samples, vs raw `covered_seconds`)
         - `quality_warnings += ["INTERMEDIATE_INVALID_SAMPLES_SKIPPED"]`
         - `reason` stating clearly that intermediate sample(s) failed validation and were excluded from baselines without fabricating readings.
    3. If `gap_computed` (`LONG_DATA_GAP_SPAN`) intervals fall inside `(actual_start_utc, actual_end_utc]`:
       - Set `has_gap_intervals = True`, `gap_interval_count`, `gap_seconds_total`, and `quality_warnings += ["PERIOD_CONTAINS_COMMUNICATION_GAPS"]` (and when full boundary coverage otherwise holds on a long-gap window, preserve `is_continuous_verified = False` alongside the warning that outage hours were unmonitored).
- **Duplicate / Overlapping Interval Guard:** Before summing interval deltas over `(actual_start_utc, actual_end_utc]`, verify sorted chain monotonicity: `interval[i].interval_start_utc` equals the preceding computable `interval.interval_end_utc` (`interval[0].interval_start_utc == actual_start_utc` and `interval[-1].interval_end_utc == actual_end_utc`) and no two computable intervals have duplicate `interval_end_utc` or overlapping `[interval_start_utc, interval_end_utc)` spans; any overlap/gap discrepancy fails safely to `status = "unavailable"`, `consumption_kwh = null`, `diagnostic_code = "INTERVAL_CHAIN_INCONSISTENT"`.

### 2.6 Authorization Rule Before Writing Any `reset_computed` Consumption
If future meters configure explicit `MeterParameter.reset_policy != "flag_unavailable"`, only pre-persisted `reset_computed` intervals derived from an explicit authorized `MeterResetEvent` may sum `consumption_delta` (and `rollover_computed` remains unsupported in Step E). For Plant 2011 (`reset_policy = "flag_unavailable"`), zero resets or rollovers are authorized.

---

## 3. Proposed FastAPI Endpoints & Examples

| Endpoint | Response Model | Auth / Guard Summary |
|---|---|---|
| `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals` | `CumulativeIntervalSeriesResult` | Single-meter primary scope. `404` unknown plant/meter/parameter; `422` non-cumulative parameter, invalid window/limit/status; `200` with explicit `duration_seconds`, `cadence_status`, `is_usable_for_rate_kpi`, and FK traceability (`previous_sample_id`, `current_sample_id`, `previous_observation_id`, `current_observation_id`, `ingestion_job_id`). |
| `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption` | `MeterPeriodConsumptionResult` | Single-meter period query (`today`/`yesterday`/`current_month`/`previous_month`/`custom`, `Asia/Kolkata`, `boundary_mode=strict` default vs `observed_span`, `reference_date_local` required for presets unless `use_live_clock=true`). Returns `200` with explicit `status: complete \| partial \| unavailable` (`consumption_kwh: null` when unavailable/blocked). |
| `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption` | `MultiMeterPeriodConsumptionResult` | Multi-meter explicit scope (`meter_ids` **required** `?meter_ids=2&meter_ids=4`, `422` if omitted; `plant_total_kwh = null`, `plant_total_status = "blocked_pending_sld"`). |

### 3.1 Example: Single-Meter Intervals (Meter `2` `Plant_SSC_1` Including `506s` Trailing Slice Under Unconfigured Cadence)
`GET /api/v1/telemetry/plants/2011/meters/2/parameters/energy_consumption/intervals?start_time_utc=2026-12-21T06:00:00Z&end_time_utc=2026-12-21T08:00:00Z`

*(Note: sample/observation/interval IDs below are illustrative; register values match Plant 2011 `M2` observations.)*

```json
{
  "plant_id": "2011",
  "plant_name": "Plant 2011",
  "meter_id": "2",
  "meter_name": "Plant_SSC_1",
  "meter_parameter_id": 249,
  "parameter_code": "energy_consumption",
  "parameter_display_name": "Energy Consumption",
  "unit_code": "kWh",
  "unit_symbol": "kWh",
  "start_time_utc": "2026-12-21T06:00:00Z",
  "end_time_utc": "2026-12-21T08:00:00Z",
  "expected_interval_seconds": null,
  "cadence_status": "unconfigured",
  "observed_durations_seconds": [3600, 506],
  "standard_intervals_only": false,
  "limit": 1000,
  "returned_count": 2,
  "has_more": false,
  "quality_warnings": [
    "EXPECTED_INTERVAL_UNCONFIGURED",
    "NON_UNIFORM_INTERVAL_DURATION"
  ],
  "peak_standard_interval_delta": null,
  "peak_standard_interval_end_utc": null,
  "intervals": [
    {
      "interval_id": 24,
      "interval_start_utc": "2026-12-21T06:00:00Z",
      "interval_end_utc": "2026-12-21T07:00:00Z",
      "duration_seconds": 3600,
      "previous_value": "5275120.00000000",
      "current_value": "5275232.00000000",
      "consumption_delta": "112.00000000",
      "unit_code": "kWh",
      "unit_symbol": "kWh",
      "calculation_status": "computed",
      "interval_classification": "duration_unverified",
      "diagnostic_code": "NORMAL_INCREMENT",
      "diagnostic_flags": [],
      "reset_applied": false,
      "rollover_applied": false,
      "is_usable_for_period_total": true,
      "is_usable_for_rate_kpi": false,
      "previous_sample_id": 5336,
      "current_sample_id": 5337,
      "previous_observation_id": 5336,
      "current_observation_id": 5337,
      "ingestion_job_id": 5,
      "reason": "Cumulative interval consumption computed as 112.0 kWh."
    },
    {
      "interval_id": 25,
      "interval_start_utc": "2026-12-21T07:00:00Z",
      "interval_end_utc": "2026-12-21T07:08:26Z",
      "duration_seconds": 506,
      "previous_value": "5275232.00000000",
      "current_value": "5275248.00000000",
      "consumption_delta": "16.00000000",
      "unit_code": "kWh",
      "unit_symbol": "kWh",
      "calculation_status": "computed",
      "interval_classification": "duration_unverified",
      "diagnostic_code": "NORMAL_INCREMENT",
      "diagnostic_flags": ["NON_UNIFORM_INTERVAL_DURATION"],
      "reset_applied": false,
      "rollover_applied": false,
      "is_usable_for_period_total": true,
      "is_usable_for_rate_kpi": false,
      "previous_sample_id": 5337,
      "current_sample_id": 5338,
      "previous_observation_id": 5337,
      "current_observation_id": 5338,
      "ingestion_job_id": 5,
      "reason": "Cumulative interval consumption computed as 16.0 kWh."
    }
  ]
}
```

### 3.2 Example: Strict `yesterday` on `:30 IST` Data (`unavailable` + `null`)
`GET /api/v1/telemetry/plants/2011/meters/2/parameters/energy_consumption/consumption?period_type=yesterday&reference_date_local=2026-12-21` -> returns HTTP `200` with `status: "unavailable"`, `consumption_kwh: null`, `requested_start_local: "2026-12-20T00:00:00+05:30"`, `requested_end_local: "2026-12-21T00:00:00+05:30"`, `requested_start_utc: "2026-12-19T18:30:00Z"`, `requested_end_utc: "2026-12-20T18:30:00Z"`, `coverage_ratio: "0.0000"`, `diagnostic_code: "MISSING_BOUNDARY_READINGS"`.

### 3.3 Example: Multi-Meter Requiring Explicit `meter_ids` (`plant_total_kwh: null`)
- `GET /api/v1/telemetry/plants/2011/parameters/energy_consumption/consumption?period_type=yesterday&reference_date_local=2026-12-21` (omitting `meter_ids`) -> **HTTP `422`** (`explicit meter_ids required`).
- `GET ...?period_type=yesterday&reference_date_local=2026-12-21&boundary_mode=observed_span&meter_ids=2&meter_ids=24` -> **HTTP `200`**, `plant_total_kwh: null`, `plant_total_status: "blocked_pending_sld"`, per-meter items showing `status: "partial"`, exact `actual_start/end` (`UTC` + `Asia/Kolkata`), `coverage_ratio`, `quality_warnings`, and sample/observation/job traceability.

---

## 4. Required Test Design (`test_cumulative_queries.py` & `test_cumulative_queries_api.py`)

All 12 mandatory scenarios must be tested explicitly across service and HTTP layers:

| # | Test Scenario | What Must Be Asserted |
|---|---|---|
| 1 | **Exact period boundaries** | `strict` mode succeeds (`status = "complete"`, `coverage_ratio = 1.0000`, exact `Decimal` delta) when valid readings sit on exact start & end UTC bounds. |
| 2 | **Missing start / end boundaries** | Missing start only, missing end only, or both missing -> `strict` returns `status = "unavailable"`, `consumption_kwh = None`, `MISSING_BOUNDARY_READINGS`; `observed_span` with `>= 2` inner readings returns `status = "partial"` with `coverage_ratio < 1.0`, never prorated; `< 2` readings returns `unavailable`. |
| 3 | **Long gaps (`gap_computed`)** | Multi-hour `gap_computed` intervals return `interval_classification = "long_gap"`, `is_usable_for_rate_kpi = False`, are excluded from `standard_intervals_only=True`, never prorated, and trigger `has_gap_intervals = True`, `gap_interval_count`, `gap_seconds_total`, and `"PERIOD_CONTAINS_COMMUNICATION_GAPS"` in period consumption. |
| 4 | **No baseline (`no_baseline`)** | Earliest `no_baseline` row has `consumption_delta = None`, `previous_sample_id = None`, `is_usable_for_period_total = False`; single-sample window returns `status = "unavailable"`, `consumption_kwh = None`. |
| 5 | **Zero increments (`ZERO_INCREMENT`)** | `0.00000000` kWh delta is returned as `Decimal("0.00000000")` (not `None`), summing cleanly to `0.00000000` over a zero-usage period, distinct from `unavailable` (`null`). |
| 6 | **Negative / reset-like changes** | Negative delta stored as `unresolved` (`NEGATIVE_DELTA_UNRESOLVED` / `COUNTER_OUT_OF_BOUNDS`) inside a window blocks period summation (`status = "unavailable"`, `consumption_kwh = None`, `diagnostic_code = "NEGATIVE_DELTA_UNRESOLVED"`, `unresolved_interval_count >= 1`). |
| 7 | **Unknown rollover** | Unconfigured/ambiguous rollover (`MISSING_ROLLOVER_THRESHOLD_RATIO`, `ROLLOVER_THRESHOLD_NOT_MET`, `NEGATIVE_DELTA_ACROSS_LONG_GAP`, or unexpected `rollover_applied=True` under `flag_unavailable`) remains blocked (`status = "unavailable"`, `consumption_kwh = None`), proving zero rollover calculation or `register_max_value` assumptions exist. |
| 8 | **Invalid intermediate samples** | Valid `08:00` -> skipped `invalid`/`missing` `09:00` -> valid `10:00` (`INTERMEDIATE_INVALID_SAMPLES_SKIPPED`): period returns `status = "partial"` (NEVER `"complete"`), `has_intermediate_invalid_skipped = True`, `skipped_invalid_sample_count = 1`, `unverified_skipped_seconds`, and `"INTERMEDIATE_INVALID_SAMPLES_SKIPPED"` warning; conflicted/negative sample blocks (`status = "unavailable"`, `consumption_kwh = None`). |
| 9 | **Explicit multi-meter selection & no plant totals** | Omitting `meter_ids` on multi-meter `/consumption` raises `MasterDataValidationError` (`422`); explicit `meter_ids` returns batched per-meter results (no N+1 queries), handles unconfigured Meter `22` safely (`unavailable` / `METER_PARAMETER_NOT_CONFIGURED`) & Meter `1` (`404`), and enforces `plant_total_kwh is None` (`blocked_pending_sld`). |
| 10 | **`Asia/Kolkata` timezone conversion** | Verifies `UTC+05:30` midnight (`2026-12-20T00:00:00+05:30 == 2026-12-19T18:30:00Z`), `current_month` / `previous_month` IST calendar boundaries (e.g., Dec 1 `00:00 IST == Nov 30 18:30Z`), and dual `*_utc` + `*_local` fields. |
| 11 | **Historical reference dates & custom ranges** | Relative presets (`today`, `yesterday`, `current_month`, `previous_month`) reject omitted `reference_date_local` with `422` when `use_live_clock=False` (proving no silent live-clock fallback on historical data); explicit `reference_date_local` evaluates exact historical dates; `custom` ranges validate strict `start < end` bounds. |
| 12 | **Duplicate or overlapping intervals + `506s` cadence** | Injecting synthetic overlapping/duplicate intervals in SQLite fails safety chain validation (`status = "unavailable"`, `consumption_kwh = None`, `INTERVAL_CHAIN_INCONSISTENT`); unconfigured `expected_interval_seconds=None` preserves `"duration_unverified"` and flags `"NON_UNIFORM_INTERVAL_DURATION"` on `506s` + `3600s` mixes, while configured `expected_interval_seconds=3600` separates `"standard"` (`3600s`) from `"partial_short"` (`506s`). |

---

## 5. Open Engineering Questions (Confirm Before Step E Implementation)

1. **Single-meter response for Meter `22` (`Shade_Light`, registered meter without `energy_consumption` parameter):** Confirm returning HTTP `200` with empty `intervals=[]` on `/intervals` vs HTTP `404` / `200 (status="unavailable", diagnostic_code="METER_PARAMETER_NOT_CONFIGURED")` on `/consumption`.
2. **Default preset anchor API requirement (`reference_date_local`):** Plan proposes requiring `reference_date_local` on relative presets (`today`, `yesterday`, `current_month`, `previous_month`) unless `use_live_clock=true` is passed explicitly; confirm whether the frontend will always pass `reference_date_local` for historical pilot viewing.
3. **`standard_intervals_only` filter while `expected_interval_seconds` is `NULL`:** Confirm returning `0` items + `EXPECTED_INTERVAL_UNCONFIGURED` warning until master-data `expected_interval_seconds = 3600` is reviewed and explicitly configured in PostgreSQL (or passing an optional explicit audit cadence if desired later).
4. **Deferred out of Step E:** Shifts (`"7 to 7"`), plant totals (`blocked_pending_sld`), rollover wrap logic, and frontend integration (`Step F`+) remain out of scope.

---

## 6. Expected Files to Change During Step E Implementation

*(Zero migrations, zero database writes, zero ingestion/CSV edits, zero rollover math, zero frontend changes in Step E.)*

| Action | File Path | Purpose |
|---|---|---|
| **Modify** | `backend/app/schemas/telemetry_query.py` | Add strict Pydantic v2 DTOs (`CumulativeIntervalPoint`, `CumulativeIntervalSeriesResult`, `MeterPeriodConsumptionResult`, `MultiMeterPeriodConsumptionItem`, `MultiMeterPeriodConsumptionResult`). |
| **Modify** | `backend/app/services/telemetry_queries.py` | Share existing validation & metadata helpers cleanly. |
| **Create** | `backend/app/services/cumulative_queries.py` | Implement `get_cumulative_intervals`, `get_meter_period_consumption`, `get_multi_meter_period_consumption`. |
| **Modify** | `backend/app/api/v1/endpoints/telemetry.py` | Add the three read-only cumulative GET routes. |
| **Create** | `backend/tests/test_cumulative_queries.py` | Implement all 12 service-layer test scenarios. |
| **Create** | `backend/tests/test_cumulative_queries_api.py` | HTTP status/contract/query-param validation tests (`200`/`404`/`422`). |
| **Create** | `docs/milestone_6_stage_6_step_E_implementation_report.md` | Post-implementation verification report after Step E authorization. |
