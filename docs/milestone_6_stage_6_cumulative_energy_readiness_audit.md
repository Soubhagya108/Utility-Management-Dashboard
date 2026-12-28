# Milestone 6 — Stage 6 / Stage 1: Cumulative Energy Backend Readiness Audit

- **Date:** 2026-12-25
- **Git Branch & Base Checkpoint:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Strictly Read-Only Audit (zero application code edits, zero database writes/migrations, zero ingestion changes, zero commits/pushes)
- **Target Database Inspected:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)
- **Source Dataset Audited:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z`

---

## 1. Executive Summary

The Utility Management Dashboard backend already has substantial domain scaffolding for cumulative energy telemetry:
- The catalog parameter `energy_consumption` (`kWh`, `value_semantics="cumulative_register"`) exists in `measurement_parameters`.
- The PostgreSQL table `cumulative_register_intervals` (`CumulativeRegisterInterval`) is already created in Alembic migration `0006_create_telemetry_persistence.py` with full foreign-key provenance (`telemetry_source_observations`, `normalized_telemetry_samples`, `telemetry_ingestion_jobs`), `CHECK` invariants, and `UNIQUE (meter_parameter_id, interval_end_utc)`.
- The provider-independent delta calculation engine `compute_cumulative_consumption(...)` in `backend/app/services/cumulative_register.py` already implements Decimal subtraction, first-reading `no_baseline` handling, reset events (`MeterResetEvent`), bounded rollover wrapping, explicit `unresolved` flagging for ambiguous negative deltas, and long-gap detection (`gap_computed`), and its 6 unit tests pass cleanly (`pytest tests/test_cumulative_register.py -v`: `6 passed` in `0.31s`).

However, **cumulative interval persistence and database-backed period consumption querying are not yet connected**:
1. `persist_pipeline_batch_in_transaction(...)` in `backend/app/services/telemetry_persistence.py` explicitly notes *"`cumulative_register_intervals` is NOT written or computed here"*; `cumulative_register_intervals` currently holds **`0` rows**.
2. Zero `meter_parameters` and zero `meter_parameter_mappings` exist yet for `energy_consumption` on any of the `31` registered Plant 2011 meters (`248` existing rows = `31 × 8` instantaneous parameters).
3. `backend/app/services/telemetry_queries.py` and `backend/app/api/v1/endpoints/telemetry.py` query only `normalized_telemetry_samples` (`/latest` and `/series`); no cumulative interval query service or boundary-based period consumption endpoint (`Today`, `Yesterday`, `Current month`, `Previous month`, `Custom`, `Shift`) exists yet.
4. Verification against both `utility_dashboard_test` and the raw Plant 2011 CSV confirmed all `664` clean `EnergyConsumption` observations across the `31` clean meters (`633` transitions: `586` 1-hour intervals, `16` multi-hour outage gaps of `5–10h`, `31` trailing `506s` intervals, `0` negative deltas, `0` duplicate timestamps, and `63` zero-delta transitions).
5. **Meter 22 (`Shade_Light`)** shows normal cumulative progression (`550120.19 -> 550192.44` = `+72.25 kWh` across `25` points, `0` resets/gaps), but cross-checking phase channels proves Y-phase voltage sensing loss (`VoltageP2NY = 0.0432–0.0824 V` while `CurrentY = 0.8934–8.0933 A` is `23.8%–35.5%` of phase currents), meaning `ActivePowerY` (`-0.0004..0.0001 kW`) and therefore measured `EnergyConsumption` **under-meter true three-phase consumption**.
6. **Plant-wide energy summation remains BLOCKED** because all `31` Plant 2011 meters still have `include_in_plant_total = False`, `parent_meter_id = NULL`, and single `scope_type` (`area`) without a verified SLD.
7. **Operational `7 to 7` shift calculation remains BLOCKED**, both because AM/PM shift boundaries and shift count are unconfirmed **and** because Plant 2011 historical timestamps occur at `:00 UTC` (`:30 IST`), meaning no observations sit at exact `00:00 IST` (`18:30Z`), `07:00 IST` (`01:30Z`), or `19:00 IST` (`13:30Z`) boundaries without an approved boundary-tolerance rule (compounded by the `01:30–06:30 IST` outage gap on `16` meters).

---

## 2. Existing Architecture

### 2.1 How Cumulative Readings Are Identified & Modeled
- **Catalog layer (`backend/app/models/measurement_parameter.py`, `backend/scripts/seed_reference_catalogs.py`):**
  - `MeasurementParameter.value_semantics` supports `'instantaneous'`, `'cumulative_register'`, `'interval_delta'`, and `'state_flag'`.
  - `energy_consumption` (`kWh`) is defined in `STANDARD_PARAMETERS` with `value_semantics="cumulative_register"`, `min_valid_value=None`, `max_valid_value=None`.
- **Meter configuration layer (`backend/app/models/meter.py`, `backend/app/schemas/meter.py`):**
  - `MeterParameter` stores per-meter `reading_mode` (must match `cumulative_register`), `reset_policy` (`'flag_unavailable' | 'rollover_wrap'`), `dedup_policy` (`'latest_wins' | 'flag_conflict'`), `register_max_value` (`Numeric > 0`), `rollover_threshold_ratio` (`(0, 1]`), and `boundary_tolerance_seconds` (`> 0`).
  - `validate_cumulative_parameter_settings(...)` requires `register_max_value` whenever `reset_policy == 'rollover_wrap'` and rejects rollover/tolerance fields on non-cumulative parameters.

### 2.2 Ingestion, Normalization, & Orchestration Pipeline
- **CSV Replay Adapter (`backend/app/services/telemetry_csv_replay.py`):**
  - Parses raw CSV text into `Decimal` (`_parse_csv_value`), quarantines conflicting/missing identities (`meter_id='1'`, `''`), and feeds `process_raw_telemetry_batch(...)` (`telemetry_ingestion_pipeline.py`).
  - `telemetry_ingestion_pipeline.py` resolves mappings via `telemetry_mapping_resolver.py` and delegates value scaling/validation to `normalize_telemetry_batch(...)` (`telemetry_normalization.py`). Neither ingestion nor normalization computes cumulative deltas; they normalize each register reading cleanly as a `NormalizedTelemetrySample`.
- **In-Memory Cumulative Engine (`backend/app/services/cumulative_register.py`, `backend/app/schemas/cumulative_consumption.py`):**
  - `compute_cumulative_consumption(...)` and `compute_meter_parameter_cumulative_consumption(...)` compute `CumulativeRegisterCalculationResult` containing preserved sorted input samples (`preserved_samples`) and derived `CumulativeIntervalConsumption` items.
  - **Callers:** Currently invoked **only** by `telemetry_orchestrator.py` (lines 729–773, feeding `aggregate_cumulative_intervals(...)` in `meter_hierarchy_aggregation.py` via the read-only `POST /api/v1/telemetry/evaluate` endpoint) and unit/integration tests (`test_cumulative_register.py`, `test_telemetry_orchestrator.py`, `test_telemetry_end_to_end_integration.py`).
- **Plant 2011 Ingestion Runner (`backend/scripts/run_plant_2011_historical_ingestion.py`):**
  - Supports `--scope` values `pilot`, `wave1`, `wave1_current`, `wave1_voltage`, and `wave1_voltage_all`. It does not yet define an `energy_consumption` scope.

### 2.3 Database Persistence & Existing Gaps in `cumulative_register_intervals`
- **Table & Model (`backend/app/models/telemetry_persistence.py` lines 525–680, Migration `backend/alembic/versions/0006_create_telemetry_persistence.py`):**
  - `cumulative_register_intervals` (`CumulativeRegisterInterval`) is **already created in PostgreSQL**, with:
    - Foreign keys (`ON DELETE RESTRICT`): `meter_parameter_id -> meter_parameters.id`, `previous_observation_id -> telemetry_source_observations.id`, `current_observation_id -> telemetry_source_observations.id`, `previous_sample_id -> normalized_telemetry_samples.id`, `current_sample_id -> normalized_telemetry_samples.id`, `ingestion_job_id -> telemetry_ingestion_jobs.id`, `unit_code -> engineering_units.unit_code`.
    - Invariants: `interval_start_utc IS NULL OR interval_start_utc < interval_end_utc`, `consumption_delta IS NULL OR consumption_delta >= 0`, `calculation_status IN ('computed', 'rollover_computed', 'reset_computed', 'gap_computed', 'no_baseline', 'unresolved')`, non-empty `diagnostic_code` and `reason`, plus `UNIQUE (meter_parameter_id, interval_end_utc)` (`uq_cri_meter_param_interval_end`).
- **Answers to Architecture Readiness Questions (1–9):**
  1. **How identified:** `MeasurementParameter.value_semantics == 'cumulative_register'` and `MeterParameter.reading_mode == 'cumulative_register'`.
  2. **Whether `cumulative_register_intervals` is implemented:** Schema/ORM/migration **yes**; DB persistence writer and query API **no**.
  3. **Service generating intervals:** `compute_cumulative_consumption(...)` in `backend/app/services/cumulative_register.py` (currently in-memory only).
  4. **During ingestion or separately:** Currently neither in production DB persistence (`telemetry_persistence.py` omits `cumulative_register_intervals`); only executed transiently in `telemetry_orchestrator.py`. Note `NormalizedTelemetrySample` rows are written first; `CumulativeRegisterInterval` references `previous_sample_id` and `current_sample_id` via FK.
  5. **How source observations are linked:** Schema-level FKs `previous_observation_id`, `current_observation_id`, `previous_sample_id`, `current_sample_id`, `ingestion_job_id` exist on `CumulativeRegisterInterval`. **Gap:** the Pydantic DTO `CumulativeIntervalConsumption` does **not** currently carry sample/observation IDs (`telemetry_persistence.py` must resolve them from persisted `NormalizedTelemetrySample` ORM rows via `id` and `winning_observation_id`).
  6. **Resets, rollovers, negative deltas:** Handled conservatively in `cumulative_register.py`: negative deltas under `reset_policy='flag_unavailable'` (default) without an explicit `MeterResetEvent` emit `calculation_status='unresolved'`, `consumption_delta=None`; rollovers require `reset_policy='rollover_wrap'`, `register_max_value`, optional `rollover_threshold_ratio`, and zero long gaps.
  7. **Idempotency & duplicate intervals:** Database constraint `uq_cri_meter_param_interval_end` prevents duplicate rows for `(meter_parameter_id, interval_end_utc)` at the DB level. However, because no persistence writer exists yet, **idempotent cross-batch baseline lookup, duplicate re-run skipping, and late-arriving backfill recalculation** (recomputing adjacent downstream `(t_mid, t_next]` if an earlier missing reading arrives later) remain unimplemented. Notice also `CumulativeRegisterInterval` has `created_at` but **no `updated_at` column**, unlike `NormalizedTelemetrySample`.
  8. **Duplicate ingestion risk:** Currently `telemetry_persistence.py` deduplicates raw source rows by `observation_fingerprint` and avoids overwriting unchanged `NormalizedTelemetrySample` rows, so adding a matching cumulative writer gated on affected sample inserts/updates + `uq_cri_meter_param_interval_end` upsert will prevent duplicate intervals—provided baseline lookup queries PostgreSQL for the immediately preceding valid canonical sample rather than computing from scratch per batch slice.
  9. **Quality & provenance retention:** Schema stores `previous_observation_id`, `current_observation_id`, `previous_sample_id`, `current_sample_id`, `calculation_status`, `diagnostic_code`, `diagnostic_flags`, `reset_applied`, `rollover_applied`, and `reason`. **Gap:** unlike `NormalizedTelemetrySample`, `CumulativeRegisterInterval` has no dedicated `is_usable_for_official_kpi` boolean column; usability must be derived from `calculation_status IN ('computed', 'rollover_computed', 'reset_computed', 'gap_computed') AND consumption_delta IS NOT NULL` AND interval-duration / gap checks.

### 2.4 Query Services & Existing APIs
- `backend/app/services/telemetry_queries.py` exposes `get_latest_telemetry_reading`, `get_telemetry_time_series`, and `get_multi_meter_telemetry_series`, all querying `normalized_telemetry_samples` filtered strictly by `_official_kpi_sample_filter(...)`.
- `backend/app/api/v1/endpoints/telemetry.py` exposes `POST /api/v1/telemetry/evaluate` plus the three `GET` endpoints reading `normalized_telemetry_samples`. No endpoint reads `cumulative_register_intervals` or computes boundary-to-boundary period deltas.

---

## 3. Database Inspection (`utility_dashboard_test`)

Read-only SQLAlchemy inspection against `utility_dashboard_test` (user `utility_app`, Alembic `0006_telemetry_persistence`) confirmed:

| Entity / Table | Verified Count | Notes |
|---|---:|---|
| `plants` | `1` | `plant_id='2011'`, `plant_name='Plant 2011'`, `timezone='Asia/Kolkata'`, `is_active=True` |
| `telemetry_sources` | `1` | `SRC-PLANT2011-INFLUX-HIST` |
| `engineering_units` | `29` | Includes active `kWh` (`quantity_type='energy'`) and `Wh` |
| `measurement_parameters` | `26` | Includes `energy_consumption` (`kWh`, `cumulative_register`, `min=None`, `max=None`, `is_active=True`) |
| `meters` | `31` | Plant `2011`: all `31` have `include_in_plant_total=False`, `parent_meter_id=NULL`, `scope_type='area'` (`1` distinct scope_type) |
| `meter_parameters` | `248` | `31 × 8` instantaneous parameters (`active_power`, `apparent_power`, `current`, `frequency`, `power_factor`, `reactive_power`, `voltage_p2n`, `voltage_p2p`); **`0` `cumulative_register` rows** |
| `meter_parameter_mappings` | `248` | Matching verified mappings for the 8 instantaneous parameters; **`0` energy mappings** |
| `telemetry_ingestion_jobs` | `4` | Pilot (`job 1`), Wave 1 (`job 2`), Current (`job 3`), Voltage (`job 4`) |
| `telemetry_source_observations` | `5,312` | Historical replay observations |
| `normalized_telemetry_samples` | `5,312` | `664` per parameter across the 8 mapped parameters (`M22` has `25` `voltage_p2n` and `25` `voltage_p2p` marked `quality_status='invalid'`, `is_usable_for_official_kpi=False`) |
| `cumulative_register_intervals` | **`0`** | Empty; reserved table unpopulated |
| `quarantined_telemetry_records` | `50` | Meter `22` invalid voltage audit rows |
| `electricity_measurements` (legacy) | `1` | Legacy row |
| `electricity_readings` (legacy) | `0` | Empty |

**Database readiness takeaway:** `engineering_units` (`kWh`) and `measurement_parameters` (`energy_consumption`) are **already seeded** (`0` catalog migrations needed), while `meter_parameters`, `meter_parameter_mappings`, and `cumulative_register_intervals` contain **zero** `energy_consumption` entries.

---

## 4. Historical Data Findings (`EnergyConsumption` in Plant 2011 CSV)

Independent Python inspection of `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv` and `.json` (aggregation: `"last reading per field and tag set in each UTC hour"`) **confirmed every previously reported Stage 1 figure and added full interval verification**:

- **Row Counts:**
  - Total `EnergyConsumption` CSV rows: **`689`**
  - Clean 31-meter cohort (`2..30, 95, 98`): **`664` observations** (`0` nulls, `0` `NaN`/`Inf`, `0` negative values).
  - Excluded cohort: **`25` rows** belonging to `('1', 'APFC_Slitting')`, frozen identically at `199517.8` across all `25` timestamps (already excluded by Wave 1 meter identity rules; `('1', 'WBL_1_Coil_Feed_Line')` has only `25` `MDI` rows and blank `''` has only `25` empty rows).
- **Ordering, Duplicates, & Transition Summary (`633` chronological transitions across `31` meters):**
  - Chronological ordering violations in source export: **`0`**
  - Duplicate `(meter_id, time_utc)` observations: **`0`**
  - **Negative deltas ($\Delta E < 0$):** **`0`** across all `633` transitions
  - **Zero deltas ($\Delta E = 0$):** **`63`** (`60` across `1h` intervals on low/intermittent or `0.5–1.0 kWh`-quantized meters + `3` across the trailing `506s` slice on `M9`, `M23`, `M27`)
  - **Interval spacing (`dt_counts`):**
    - **`586`** standard 1-hour intervals (`3,600s`; `526` positive deltas from `+0.05 kWh` on `M21 Tool_Room` to `+174.75 kWh` on `M98 Utility_SSC_1`, plus `60` zero deltas).
    - **`31`** trailing partial intervals (`506s` = `8m 26s` from `2026-12-21T07:00:00Z` to `07:08:26Z`).
    - **`16`** overnight communication/outage gaps spanning **`5h` to `10h`**:
      - `2 × 5h` (`18,000s`, `21:00Z -> 02:00Z`): `M5 PBL_2` (`+5.0 kWh`), `M28 Air_Compressor_(SSC-1)` (`+22.5 kWh`)
      - `13 × 7h` (`25,200s`, `19:00Z -> 02:00Z`): `M8` (`+3.00`), `M9` (`+0.8`), `M10` (`+6.69`), `M11` (`+2.89`), `M12` (`+6.5`), `M13` (`+3.5`), `M14` (`+2.5`), `M15` (`+2.0`), `M16` (`+4.19`), `M17` (`+2.75`), `M18` (`+0.81`), `M19` (`+0.09`), `M20` (`+2.81 kWh`)
      - `1 × 10h` (`36,000s`, `16:00Z -> 02:00Z`): `M24 MBL` (`+6.0 kWh`)
  - **Engineering unit confirmation (`kWh`):** Prior Stage 1 cross-check against integrated `ActivePowerAVG` across contiguous `1h` intervals matched at `~0.95–1.06` on steady continuous feeders (`M2=0.953`, `M16=1.005`, `M24=0.999`, `M98=1.018`), confirming primary **`kWh`** with **`conversion_factor = 1`**, **`conversion_offset = 0`**, and register quantization steps of `1.0 kWh` (`6` meters), `0.5 kWh` (`6` meters), and `0.01–0.25 kWh` (`19` meters).

### 4.1 UTC vs `Asia/Kolkata` Snapshot Cadence Finding
- Observed `25` UTC timestamps span `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z` (`:00 UTC`) plus `2026-12-21T07:08:26Z`.
- In `Asia/Kolkata` (`UTC+05:30`), those timestamps map to `2026-12-20 13:30:00 IST` through `2026-12-21 12:30:00 IST` (`:30 IST`), plus `12:38:26 IST`.
- **Snapshot counts drop during overnight hours:** `23` meters at `08:00Z–09:00Z`, `31` meters at `10:00Z–16:00Z`, `30` meters at `17:00Z–19:00Z`, `17` meters at `20:00Z–21:00Z`, `15` meters at `22:00Z–01:00Z`, returning to `31` meters at `02:00Z–07:08:26Z`.
- **No `EnergyConsumption` observations exist at exact IST half-hour/hour boundaries `00:00 IST` (`18:30Z`), `07:00 IST` (`01:30Z`), or `19:00 IST` (`13:30Z`).**

---

## 5. Required Interval Calculation Behavior (Cases A–G)

Evaluation of `cumulative_register.py` (`compute_cumulative_consumption`), `telemetry_persistence.py`, and `telemetry_queries.py` against all seven engineering edge cases:

| Case | Scenario | Existing Backend Support (`cumulative_register.py`) | Missing Functionality / Persistence & Query Requirements |
|---|---|---|---|
| **A. Normal readings** (`curr >= prev`) | Non-decreasing valid consecutive counter values | Computed via `Decimal` (`raw_delta = curr_val - prev_valid_val`); emits `calculation_status="computed"`, `diagnostic_code="NORMAL_INCREMENT"` or `"ZERO_INCREMENT"`. Preserves zero increments honestly without error. | Must persist rows to `cumulative_register_intervals` attaching DB `previous_sample_id`, `current_sample_id`, `previous_observation_id`, `current_observation_id`, and `ingestion_job_id`; expose read API separating normal `1h` intervals from partial intervals (`506s`). |
| **B. Meter reset** (`curr < prev`, authorized reset) | Intentional register zeroing or meter replacement | Supported only when explicit `MeterResetEvent(reset_at_utc, post_reset_baseline, pre_reset_final_value)` is supplied inside `(prev_ts, curr_ts]`; emits `reset_computed` / `CONFIGURED_RESET_APPLIED`. Rejects unconfigured negative jumps (`NEGATIVE_DELTA_UNRESOLVED`, `delta=None`). | No database table or API exists yet to persist authorized `MeterResetEvent` records cleanly across batch runs (`MeterResetEvent` is currently an ephemeral request-level Pydantic schema only). |
| **C. Meter rollover** (counter wrap) | Counter wraps cleanly from near `register_max_value` to `>= 0` | Supported **only** if `reset_policy='rollover_wrap'`, `register_max_value` is configured, `prev >= register_max_value * rollover_threshold_ratio`, `curr < min_pre_rollover`, and **no** long gap occurred (`NEGATIVE_DELTA_ACROSS_LONG_GAP`). | `MeterParameter` defaults to `reset_policy='flag_unavailable'` with `register_max_value=None`. **Must NOT invent register capacities** (`999999` vs `99999999`) for Plant 2011; keep `flag_unavailable` until hardware specs are confirmed. |
| **D. Missing readings** | No baseline or missing boundary value | First valid sample emits `no_baseline` (`delta=None`). Sample with `quality_status='missing'` or `normalized_value=None` emits `unresolved` (`MISSING_INPUT_VALUE`, `delta=None`) and sets `INTERMEDIATE_INVALID_SAMPLES_SKIPPED` on next valid transition. | Batch persistence must query DB for the last valid sample **before** `batch_start` so batch `N+1` does not wrongly emit `no_baseline`; query/UI layers must never coerce `None`/`no_baseline`/`unresolved` to `0`. |
| **E. Long communication gaps** | Multi-hour dropout (`5h`, `7h`, `10h` in Plant 2011) | Supported when `CumulativeDeltaPolicy(max_gap_seconds=...)` is configured: emits `calculation_status="gap_computed"`, `diagnostic_code="LONG_DATA_GAP_SPAN"`, and flag `LONG_DATA_GAP`. Negative delta across a long gap is always rejected (`unresolved`). **Important nuance:** `gap_computed.is_usable_for_kpi` currently returns **`True`** in `cumulative_consumption.py`! | **`gap_computed` safety rule needed:** Cumulative energy summed across an outage (`5h–10h`) gives valid total energy **for the whole bridged period** only if no unrecorded reset occurred, **but MUST be excluded from hourly/interval bar charts and "Peak Interval Consumption"**. Queries must expose/filter `interval_duration_seconds` and explicitly mark `gap_computed` vs contiguous `computed` intervals (and `506s` partial intervals). |
| **F. Duplicate readings** | Repeated `(meter_parameter_id, timestamp_utc)` | Enforced in `_deduplicate_chronological_samples` (`latest_wins` vs `flag_conflict` -> `CONFLICTING_DUPLICATE_TIMESTAMP`, `unresolved`) and persisted idempotently via `observation_fingerprint` + `uq_nts_meter_parameter_timestamp` (`is_conflicted=True` sets `is_usable_for_official_kpi=False`). | Persistence writer must upsert intervals deterministically by `uq_cri_meter_param_interval_end`, handle `value_conflict` samples identically to invalid samples (`unresolved`), and recalculate downstream interval `(t_mid, t_next]` cleanly if a late sample fills a prior gap. |
| **G. Invalid source readings** | `quality_status IN ('invalid','stale','offline')`, `is_usable_for_official_kpi=False`, unit mismatch, negative counter, or `conflicted` | Rejected in `_check_counter_validity(...)`: emits `unresolved` (`INVALID_INPUT_SAMPLE`, `delta=None`) and advances **only** `prev_valid_ts` from valid usable readings—never bridges from an invalid sample value. | Interval generator must ingest only canonical `normalized_telemetry_samples` (`is_usable_for_official_kpi=True`) as valid endpoints while recording `unresolved` intervals for non-usable samples cleanly without creating official KPI deltas. |

---

## 6. Reset and Rollover Handling Rules (Safeguards)

1. **Zero invented hardware assumptions:** `Plant 2011` (`energy_consumption` on `31` meters) has `0` negative deltas in the available dataset, and meter register bit-width / digit count (`register_max_value`, `rollover_threshold_ratio`) has **not** been provided by plant instrumentation engineering. Therefore:
   - All `31` `energy_consumption` `MeterParameter` rows **must** be configured initially with `reset_policy = "flag_unavailable"`, `register_max_value = NULL`, `rollover_threshold_ratio = NULL`.
2. **Never auto-treat negative deltas as rollovers:** Preserved by `cumulative_register.py`: under `flag_unavailable`, any future `curr_val < prev_valid_val` automatically produces `calculation_status = "unresolved"` (`NEGATIVE_DELTA_UNRESOLVED`, `consumption_delta = None`) unless an explicit authorized `MeterResetEvent` is later supplied.
3. **Persisting future resets cleanly:** Right now `MeterResetEvent` is only a transient schema parameter (`CumulativeDeltaPolicy.reset_events`). Before production live ingestion requires handling meter swaps/resets across independent batch runs, a durable reset registry (or admin endpoint/table) would be needed; for Plant 2011 historical replay, `0` resets exist.

---

## 7. Gap Handling & Interval Duration Discipline

- **`gap_computed` vs single-hour consumption:** Because Plant 2011 exports hourly last readings (`3,600s` nominal), `CumulativeDeltaPolicy(max_gap_seconds=3600)` (or `3600 + tolerance`) classifies the **`16` overnight outages (`18,000s`, `25,200s`, `36,000s`)** accurately as `calculation_status = "gap_computed"` (`LONG_DATA_GAP`).
  - Crucially: `aggregate_cumulative_intervals(...)` and `CumulativeIntervalConsumption.is_usable_for_kpi` treat `gap_computed` as usable total consumption (`72.00 kWh` over a period still includes consumption accrued during a blackout/comms loss once telemetry resumes cleanly without reset).
  - **HOWEVER**, a `7h` gap delta (e.g., `M28 +22.50 kWh` over `5h`, `M10 +6.69 kWh` over `7h`) **must NEVER be plotted as a single 1-hour bar or flagged as "Peak Hour Consumption"**, and the **`31` trailing `506s` slices** (`M98 +21.25 kWh` over `8m26s`) **must NEVER be plotted alongside `3,600s` intervals** as equal intervals.
- **Required safeguards:**
  1. Interval query responses must always include `interval_start_utc`, `interval_end_utc`, `duration_seconds`, `calculation_status`, and `diagnostic_flags`.
  2. Never bridge gaps silently into synthetic hourly rows (do not divide `22.50 kWh / 5h = 4.5 kWh/h`).
  3. Never turn unavailable/gap intervals into `0`.

---

## 8. Period & Timezone Requirements (`Today`, `Yesterday`, `Current Month`, `Previous Month`, `Custom`, `Shift`)

### 8.1 Existing Support vs Missing Period Engine
- `plants.timezone` is configured in PostgreSQL as **`Asia/Kolkata`** (`is_active=True`), and `Plant 2011` telemetry spans **`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`** (**`2026-12-20 13:30:00 IST` to `2026-12-21 12:38:26 IST`**).
- Backend normalization (`telemetry_normalization.py`) and query validation (`telemetry_queries.py`) use `zoneinfo.ZoneInfo` cleanly and enforce UTC-aware boundaries `[start_time_utc, end_time_utc)`.
- Frontend utility `getReportingPeriodRange` handles client-side `Asia/Kolkata` Today/Week/Month boundaries only for legacy endpoints; **no backend service currently calculates `Period Consumption = Ending Cumulative Reading - Starting Cumulative Reading` across `Today`, `Yesterday`, `Current month`, `Previous month`, `Custom`, or `Shift`.**

### 8.2 Boundary-Calculation Challenges Identified on Real Data
For any requested local period $[B_{\text{start}}, B_{\text{end}})$ in `Asia/Kolkata` (converted to UTC $[T_{\text{start}}, T_{\text{end}})$):
1. **Plant 2011 timestamps sit at `:30 IST` (`:00 UTC`), NOT `:00 IST`:**
   - Local IST midnight (`2026-12-21 00:00:00+05:30` = `2026-12-20T18:30:00Z`) falls *between* `18:00:00Z` (`23:30 IST`) and `19:00:00Z` (`00:30 IST`).
   - Exact boundary matching (`timestamp_utc == 2026-12-20T18:30:00Z`) finds **zero readings** for all 31 meters.
2. **Partial archive coverage for calendar presets:**
   - For `"Today"` (relative to archive date or live date), `"Yesterday"` (`2026-12-20 00:00..24:00 IST`), `"Current month"` (`2026-12`), and `"Previous month"` (`2026-11`), the dataset covers only `23h 08m 26s` across `2` IST calendar dates (`13:30 IST` Dec 20 through `12:38 IST` Dec 21).
   - Summing/subtracting available samples inside an incomplete day/month **without marking `partial` coverage or boundary offset** would misrepresent a partial 10.5-hour window as full daily `"Yesterday"` consumption.
3. **`"7 to 7"` Shift Boundaries (BLOCKED Pending Confirmation):**
   - `07:00 IST` = `01:30:00Z` and `19:00 IST` = `13:30:00Z` — neither matches `:00Z` timestamps, and **`16` of `31` meters have an overnight outage gap up to `02:00Z` (`07:30 IST`)**, missing all readings from `00:30/01:30 IST` to `06:30 IST`.
   - Before shift consumption can be implemented operationally, plant engineering/operations must confirm:
     1. Exact shift count and AM/PM schedule (e.g., Shift A `07:00–19:00 IST`, Shift B `19:00–07:00 IST`, or 3-shift schedule / handover rules).
     2. Boundary-matching policy when telemetry is hourly (`:30 IST`): fail/unavailable without reading within `boundary_tolerance_seconds`, nearest prior snapshot (`floor` within `<= 1800s`), or require higher-frequency (`<= 15 min`) live data for operational shift billing.
     3. Whether shift day attribution follows shift start date or shift end date.
   - **Rule:** Do NOT hardcode `"7 to 7"` shifts in backend or frontend code until formally signed off.

---

## 9. Meter 22 (`Shade_Light`) Independent Assessment

- **Do not conflate voltage fault with register mechanics:** Meter 22's `voltage_p2n` and `voltage_p2p` were excluded in Stage 4 (`quality_status='invalid'`, `is_usable_for_official_kpi=False`) because `VoltageP2NY = 0.0432–0.0824 V` collapses averaged voltage (`150.4–160.9 V` P2N / `281.8–300.3 V` P2P).
- **Direct inspection of Meter 22's `EnergyConsumption` (`25/25` CSV observations):**
  - Timeline is completely contiguous (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`, `0` gaps, `23` 1h intervals + `1` trailing `506s` interval).
  - Counter progresses strictly monotonically (`550120.19` -> `550192.44` = **`+72.25 kWh` total**, `1h` sum = **`72.00 kWh`**, per-hour range `0.50 .. 5.75 kWh`).
  - Matches internal meter integration (`trapezoidal ActivePowerAVG × 1h = 68.53 kWh`, ratio `1.051`).
- **Evidence of under-metering (Critical Caveat):**
  - Across all `25` timestamps, Y-phase active load current flows (`CurrentY = 0.8934 .. 8.0933 A`, representing **`23.8%–35.5%`** — average **`28.9%`** — of total three-phase line current `CurrentR + CurrentY + CurrentB`).
  - Yet `ActivePowerY = -0.0004 .. 0.0001 kW` because sensed `VoltageP2NY ≈ 0.06 V`. Thus the physical meter registers **`~0 kWh` for Y-phase** and systematically **under-reports total three-phase energy consumption** by roughly a quarter to a third during this sensing fault!
- **Recommended handling (Decision Required):**
  - Either **(a)** persist `M22 EnergyConsumption` as **`valid` telemetry with an explicit instrumentation/under-metering caveat** (matching `active_power` / `current`, which are already `valid` in DB for M22) **or (b)** hold M22 `energy_consumption` as **excluded / diagnostic `invalid`** alongside M22 voltage until site Y-phase sensing is repaired. Do not hide the under-metering defect behind clean-looking numbers.

---

## 10. Plant-Total Limitations (`include_in_plant_total` & SLD Hierarchy)

Direct verification of `meters` in `utility_dashboard_test` shows:
- Plant `2011` has **`31` registered meters**, ALL with:
  - `include_in_plant_total = False`
  - `parent_meter_id = NULL`
  - `scope_type = 'area'`
- `backend/app/services/meter_hierarchy_aggregation.py` (`validate_meter_hierarchy`, `aggregate_cumulative_intervals`) enforces `include_in_plant_total` and refuses double-counting ancestors/descendants (`CONFLICTING_PLANT_TOTAL_HIERARCHY`). With zero meters marked `include_in_plant_total=True`, plant-total aggregation safely produces `unavailable` (`0` contributing meters) rather than blindly summing all 31 sub-feeders/incomers (`M2 Plant_SSC_1`, `M95 Utility_SSC_2`, `M98 Utility_SSC_1`, etc., where downstream sub-panels already overlap upstream switchboards).
- **Conclusion:** **Plant-wide cumulative kWh total remains strictly BLOCKED** until electrical engineering provides the confirmed Single Line Diagram (SLD) identifying incomers vs sub-feeders and authorizes `parent_meter_id` / `include_in_plant_total` updates. Never sum all 31 meters automatically.

---

## 11. Proposed Implementation Sequence (When Authorized)

1. **Master-Data & Ingestion Scope Preparation (GO / CONDITIONAL GO):**
   - Register `31` (or `30` excluding M22, per sign-off) `meter_parameters` (`parameter_code="energy_consumption"`, `reading_mode="cumulative_register"`, `target_unit_code="kWh"`, `reset_policy="flag_unavailable"`, `dedup_policy="latest_wins"`) and verified `meter_parameter_mappings` (`source_field="EnergyConsumption"`, `source_unit_code="kWh"`, `conversion_factor=1`, `conversion_offset=0`).
   - Add `--scope wave1_energy` (and/or M22-aware scope) to `run_plant_2011_historical_ingestion.py` using existing `CsvTelemetryReplayAdapter` + `process_raw_telemetry_batch` + `persist_telemetry_batches`.
2. **Database Cumulative Interval Persistence Service (GO with constraints):**
   - Create a transaction-safe persistence step (`backend/app/services/cumulative_persistence.py` or extension invoked after `NormalizedTelemetrySample` flush/commit) that:
     - Locks target `MeterParameter` rows (`SELECT ... FOR UPDATE`), queries the immediately preceding usable sample in `normalized_telemetry_samples` (`timestamp_utc < min_batch_ts`), invokes `compute_cumulative_consumption(...)` without duplicating its math, maps `previous_sample_id` / `current_sample_id` / `winning_observation_id` onto `CumulativeRegisterInterval`, and upserts cleanly via `uq_cri_meter_param_interval_end`.
     - Recalculates downstream intervals cleanly if late/backfill samples arrive out of order.
     - Passes explicit `CumulativeDeltaPolicy(max_gap_seconds=3600)` so `5–10h` Plant 2011 outages classify accurately as `gap_computed`.
     - Consider optional Alembic migration `0007` adding `updated_at` (and optionally `is_usable_for_official_kpi` / interval duration index) on `cumulative_register_intervals` if backfill updates in place are desired.
3. **Controlled Ingestion Dry-Run & Historical Persistence (`utility_dashboard_test`):**
   - Take pre-ingestion `pg_dump -Fc` backup, run `--mode dry-run --scope wave1_energy`, persist controlled historical job (`job_id=5`), verify preservation of existing `5,312` rows + `0` regressions on `470`/`2,850`/`664`/`1,328` prior cohorts + idempotency (`0` net-new on replay).
4. **Per-Meter Cumulative Interval & Boundary Period Query Service + API Endpoints:**
   - Extend `telemetry_queries.py` / `telemetry.py` with read-only endpoints for:
     - Meter-level cumulative intervals (`interval_start_utc`, `interval_end_utc`, `duration_seconds`, `consumption_delta`, `calculation_status`, `diagnostic_code`, `diagnostic_flags`), keeping `gap_computed` (`5h–10h`) and `506s` partial slices clearly distinguished from `3600s` 1h intervals.
     - Custom UTC / IST boundary period consumption (`Ending Reading - Starting Reading` or gap-aware status + exact boundary timestamps used, plus strict `boundary_tolerance_seconds` handling). Presets (`Today`, `Yesterday`, `Current Month`, `Previous Month`) must clearly report partial/unavailable coverage when boundary readings are absent.
5. **Comprehensive Automated Tests:**
   - Unit + PostgreSQL integration + concurrency/idempotency + backfill + FastAPI API tests (`cumulative_register_intervals` population, negative/reset `unresolved`, gap isolation, partial window reporting, non-summation across meters, and M22 policy verification).

---

## 12. Open Engineering Clarifications

1. **Meter 22 (`Shade_Light`) `EnergyConsumption` Policy:** Given `VoltageP2NY ≈ 0.06 V` with `CurrentY = 23.8%–35.5%` active load (meaning `EnergyConsumption` `+72.25 kWh` under-meters true load by excluding Y-phase power), should M22 `energy_consumption` be persisted as `valid` (with UI caveat/warning matching `active_power`), persisted as diagnostic `invalid` (excluded from official KPIs matching M22 voltage), or excluded?
2. **Shift Schedule (`"7 to 7"`):** Formal confirmation required on shift names/count, exact start/end times (`07:00–19:00 IST` / `19:00–07:00 IST` vs alternative), date attribution rule, and whether hourly `:30 IST` historical data may use a tolerance rule or shift KPIs remain disabled until `<= 15 min` live data arrives.
3. **Boundary Matching Tolerance (`boundary_tolerance_seconds`) for IST Daily/Monthly Periods:** Since Plant 2011 hourly timestamps sit at `:30 IST` (`00:30 IST`, `23:30 IST`) with zero `00:00 IST` (`18:30Z`) snapshots, confirm whether daily IST boundaries require exact match (`Unavailable` for Plant 2011 hourly snapshot exports) or an approved tolerance / prior-snapshot rule.
4. **Reset / Rollover Governance:** Confirm meter register maximums (`register_max_value`), rollover ratios, and operational workflow for authorizing future `MeterResetEvent` entries before live monitoring begins.
5. **Plant 2011 Single Line Diagram (SLD):** Required to configure `parent_meter_id` and `include_in_plant_total` before any plant-total cumulative kWh KPI can be enabled.

---

## 13. Technical Decision Matrix (`GO` / `CONDITIONAL GO` / `BLOCKED`)

| Capability / Work Item | Classification | Rationale & Conditions |
|---|---|---|
| Register `energy_consumption` (`kWh`) master data & ingest raw `EnergyConsumption` into `normalized_telemetry_samples` (`30` clean meters) | **GO** | `energy_consumption` (`kWh`) already seeded; `639+` clean observations (`664` across 31 meters); unit confirmed at `1.0x kWh`; `0` negatives/dups/nulls; existing CSV replay + ingestion + persistence pipeline ready. |
| Persist derived `cumulative_register_intervals` (`reset_policy='flag_unavailable'`, `max_gap_seconds=3600`) | **GO** | `cumulative_register_intervals` schema & `compute_cumulative_consumption` already exist cleanly; requires new persistence adapter + DB-baseline lookup + `uq_cri_meter_param_interval_end` idempotent upsert (`0` fabricated resets/rollovers). |
| Per-meter cumulative interval API & hourly/custom consumption display (exposing `gap_computed` & `506s` duration clearly) | **GO** | Safe per meter when partial (`506s`) and multi-hour gap (`5h–10h`) intervals are explicitly labeled and never equated with `3600s` bars or coerced to `0`. |
| Meter `22` (`Shade_Light`) cumulative energy KPI inclusion | **CONDITIONAL GO** | Counter mechanics are monotonically clean (`+72.25 kWh`), **but** active Y-phase voltage loss causes `~29%` current-share under-metering. Safe only if M22 diagnostic caveat vs `invalid` policy is confirmed first. |
| Daily (`Today` / `Yesterday`), Monthly (`Current` / `Previous`), and Custom `Asia/Kolkata` boundary consumption (`End - Start`) | **CONDITIONAL GO** | `Asia/Kolkata` timezone plumbing works cleanly, **but** Plant 2011 has no `:00 IST` (`00:00 IST`) snapshots and spans `< 24h` (`Dec 20–21`), so incomplete/out-of-boundary windows must return explicit `partial` / `unavailable` status unless a formal `boundary_tolerance_seconds` rule is approved. |
| Automatic meter rollover detection (`rollover_wrap`) & unassisted meter reset compensation | **BLOCKED** | Meter hardware `register_max_value`, `rollover_threshold_ratio`, and durable `MeterResetEvent` authorization workflow are not yet provided/implemented. Must keep `reset_policy='flag_unavailable'`. |
| `"7 to 7"` shift consumption calculations | **BLOCKED** | Shift count, AM/PM boundaries, date attribution rule, and `:30 IST` boundary tolerance are unconfirmed (further impacted by overnight `01:30–06:30 IST` outages across `16` meters). |
| Plant-wide electricity consumption total (`Plant Total kWh`) & Peak Interval Plant Total | **BLOCKED** | Zero meters have `include_in_plant_total=True` (`parent_meter_id=NULL` for all 31 meters); SLD topology has not been provided. Automatic cross-meter summation is strictly prohibited. |
