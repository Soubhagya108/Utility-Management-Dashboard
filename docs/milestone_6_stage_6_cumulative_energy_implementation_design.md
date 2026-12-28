# Milestone 6 — Stage 6 / Stage 2: Cumulative Energy Implementation Design

- **Date:** 2026-12-25
- **Git Branch & Base Checkpoint:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Design & Test-Planning Only (zero code edits, zero database changes, zero migrations, zero commits/pushes)
- **Prerequisite:** Stage 1 Cumulative Energy Backend Readiness Audit (`docs/milestone_6_stage_6_cumulative_energy_readiness_audit.md`)

Throughout every section below, decisions are explicitly separated into:
- **Confirmed Existing Behavior** (directly verified in source code or `utility_dashboard_test`)
- **Proposed Technical Behavior** (design to implement in subsequent authorized steps)
- **Engineering Confirmation Required** (open stakeholder decisions before operational activation)

---

## 1. Architecture & Reusable Services

Do **not** recreate existing cumulative delta, normalization, or aggregation math. Reuse existing services cleanly:

| Existing Module | Exact Functions / Contracts to Reuse | Current Role & Boundary |
|---|---|---|
| `backend/app/models/telemetry_persistence.py` | `TelemetryIngestionJob`, `TelemetrySourceObservation`, `NormalizedTelemetrySample`, `CumulativeRegisterInterval`, `QuarantinedTelemetryRecord`, `compute_observation_fingerprint`, `compute_quarantine_fingerprint` | **Confirmed Existing Behavior:** Migration `0006_create_telemetry_persistence.py` already created `cumulative_register_intervals` with FKs to samples, observations, jobs, and `meter_parameters`, plus `UNIQUE (meter_parameter_id, interval_end_utc)` (`uq_cri_meter_param_interval_end`). |
| `backend/app/schemas/meter.py` | `validate_cumulative_parameter_settings`, `ResetPolicy`, `DedupPolicy` | **Confirmed Existing Behavior:** Enforces `register_max_value` when `reset_policy='rollover_wrap'` and rejects rollover/tolerance fields on non-cumulative modes. |
| `backend/app/services/cumulative_register.py` | `compute_cumulative_consumption`, `compute_meter_parameter_cumulative_consumption`, `_to_utc`, `_check_counter_validity`, `_deduplicate_chronological_samples` | **Confirmed Existing Behavior:** Computes Decimal interval deltas (`computed`, `rollover_computed`, `reset_computed`, `gap_computed`, `no_baseline`, `unresolved`), preserves input samples, handles `MeterResetEvent`, and refuses unverified negative deltas (`flag_unavailable`). Tested by 6 tests in `backend/tests/test_cumulative_register.py`. |
| `backend/app/schemas/cumulative_consumption.py` | `CumulativeDeltaPolicy`, `MeterResetEvent`, `CumulativeIntervalConsumption`, `CumulativeRegisterCalculationResult`, `CumulativeCalculationStatus`, `CumulativeDiagnosticCode` | **Confirmed Existing Behavior:** Validates `interval_start_utc < interval_end_utc`, `consumption_delta >= 0`, and exposes `is_usable_for_kpi`. **Design Gap:** `CumulativeIntervalConsumption` does not carry `previous_sample_id`, `current_sample_id`, `previous_observation_id`, or `current_observation_id` (resolved by the persistence adapter via DB sample IDs). |
| `backend/app/services/telemetry_csv_replay.py` | `CsvTelemetryReplayAdapter`, `_parse_csv_value` | **Confirmed Existing Behavior:** Streams Plant 2011 CSV batches safely, quarantines `meter_id='1'` / `''`, and produces `ProviderRawTelemetryRecord` batches. |
| `backend/app/services/telemetry_ingestion_pipeline.py` & `telemetry_normalization.py` | `process_raw_telemetry_batch`, `normalize_telemetry_batch`, `preload_parameters_with_mappings` | **Confirmed Existing Behavior:** Resolves verified mappings, applies `conversion_factor`/`conversion_offset`, checks bounds, and emits canonical `NormalizedTelemetrySample` DTOs. |
| `backend/app/services/telemetry_persistence.py` | `create_ingestion_job`, `lock_meter_parameters_for_update`, `persist_pipeline_batch_in_transaction`, `finalize_ingestion_job`, `persist_telemetry_batch`, `persist_telemetry_batches` | **Confirmed Existing Behavior:** Atomic batch transaction manager with sorted `SELECT ... FOR UPDATE` locking and bounded PG `40P01`/`40001` retries. Explicitly notes `cumulative_register_intervals` is not yet computed or persisted. |
| `backend/app/services/meter_hierarchy_aggregation.py` | `validate_meter_hierarchy`, `aggregate_cumulative_intervals`, `aggregate_meter_contributions` | **Confirmed Existing Behavior:** Enforces `include_in_plant_total` and prevents double counting. Reused later once SLD hierarchy is confirmed; until then returns `unavailable` for plant totals cleanly. |
| `backend/scripts/run_plant_2011_historical_ingestion.py` | `verify_database_preflight`, `execute_pilot_ingestion`, `resolve_scope_meters`, `resolve_scope_fields`, `resolve_scope_diagnostic_invalid_meters` | **Confirmed Existing Behavior:** Supports `--mode dry-run` (default) and `--mode persist --confirm INGEST-PLANT-2011-PILOT`, plus `--net-new-only` and diagnostic-invalid flagging (established in Stage 4 for Meter 22). |
| `backend/app/services/telemetry_queries.py` & `backend/app/api/v1/endpoints/telemetry.py` | `_validate_time_window`, `_validate_limit`, `_validate_plant_and_parameter`, `_validate_meters_in_plant`, `_official_kpi_sample_filter`, `http_exception_for_service_error` | **Confirmed Existing Behavior:** Validates UTC bounds `[start_time_utc, end_time_utc)`, plant/meter membership, and official KPI filtering without N+1 queries. |

---

## 2. Database Design & Migration Assessment

### 2.1 Existing Table Compatibility (`cumulative_register_intervals`)
- **Confirmed Existing Behavior:**
  - `cumulative_register_intervals` already exists in Alembic revision `0006_telemetry_persistence` with:
    - `id`, `meter_parameter_id` (`FK -> meter_parameters.id`), `previous_observation_id`, `current_observation_id` (`FK -> telemetry_source_observations.id`), `previous_sample_id`, `current_sample_id` (`FK -> normalized_telemetry_samples.id`), `ingestion_job_id` (`FK -> telemetry_ingestion_jobs.id`), `interval_start_utc`, `interval_end_utc`, `previous_value`, `current_value`, `consumption_delta`, `unit_code` (`FK -> engineering_units.unit_code`), `calculation_status`, `diagnostic_code`, `diagnostic_flags` (`JSON`), `reset_applied`, `rollover_applied`, `reason`, `created_at`.
    - `UniqueConstraint("meter_parameter_id", "interval_end_utc", name="uq_cri_meter_param_interval_end")`.
    - `Index("ix_cri_meter_param_interval", "meter_parameter_id", "interval_start_utc", "interval_end_utc")`.
    - **Zero** `cumulative_register_intervals` rows exist today; `engineering_units` (`kWh`) and `measurement_parameters` (`energy_consumption`, `cumulative_register`, `min_valid_value=NULL`, `max_valid_value=NULL`) already exist in `utility_dashboard_test`.

### 2.2 Schema Decision: Adopt Alembic `0006_telemetry_persistence` (No Migration `0007`)
- **Proposed Technical Behavior:**
  - **Adopt Alembic revision `0006_telemetry_persistence` as-is without creating migration `0007`.**
  - An `updated_at` column on `cumulative_register_intervals` is **not currently required**: the existing `ingestion_job_id` foreign key and `created_at` timestamp, together with `uq_cri_meter_param_interval_end`, are sufficient for tracking which ingestion/recalculation job last wrote or recalculated an interval in place during backfill.
  - Interval duration (`duration_seconds`) is derived deterministically from `(interval_end_utc - interval_start_utc)` in SQL/Python without adding redundant columns.
  - **Counter addition in Pydantic schemas:** Add optional `intervals_computed`, `intervals_gap_computed`, `intervals_no_baseline`, `intervals_unresolved`, and `intervals_updated` fields (`default=0`) to `TelemetryPersistenceBatchCounts` (`backend/app/schemas/telemetry_persistence.py`) so all existing persistence tests pass without breaking schema compatibility.

---

## 3. Master Data & Ingestion Design (Steps A–C)

### 3.1 Step A — Catalog Verification (`energy_consumption`)
- **Confirmed Existing Behavior:** `measurement_parameters.energy_consumption` already exists in `backend/scripts/seed_reference_catalogs.py` (`STANDARD_PARAMETERS`) and in PostgreSQL (`utility_dashboard_test`) with `default_unit_code="kWh"`, `value_semantics="cumulative_register"`, `min_valid_value=None`, `max_valid_value=None`, `is_active=True`.
- **Proposed Technical Behavior:** Add a preflight/verification check confirming `energy_consumption` and `kWh` match expected contracts; **consider** setting `min_valid_value = Decimal("0")` ONLY after checking backward compatibility across tests—otherwise keep `min_valid_value = None` in catalog since `cumulative_register.py` (`_check_counter_validity`) already rejects `< 0` cumulative counter readings (`NEGATIVE_COUNTER_VALUE`).

### 3.2 Step B — Meter-Parameter & Verified Source Mappings (31 Registered vs 30 Official KPI Cohort)
- **Confirmed Existing Behavior:**
  - `31` meters (`2..30, 95, 98`) are registered under `plant_id="2011"` with `include_in_plant_total=False`, `parent_meter_id=NULL`, `scope_type="area"`. Excluded source IDs (`meter_id='1'`, `''`) remain outside the 31-meter registry.
  - `meter_parameters` requires `reading_mode="cumulative_register"`, `target_unit_code="kWh"`, `reset_policy="flag_unavailable"`, `dedup_policy="latest_wins"`, `register_max_value=None`, `rollover_threshold_ratio=None`, `boundary_tolerance_seconds=None`.
- **Proposed Technical Behavior:**
  - Clearly distinguish the **31 registered Plant 2011 meters** from the **30-meter official energy KPI cohort** (`2..21, 23..30, 95, 98`):
    - **30-meter official KPI cohort:** Register active `meter_parameters` and verified `meter_parameter_mappings` (`source_id="SRC-PLANT2011-INFLUX-HIST"`, `source_measurement="ENERGY_DATA/2011"`, `source_field="EnergyConsumption"`, `source_data_type="float"`, `source_unit_code="kWh"`, `conversion_factor=1`, `conversion_offset=0`, `source_tag_filters={"companyId":"JBMGroup","plantId":"2011"}`, `mapping_status="verified"`, `timestamp_convention="point_in_time"`, `source_timestamp_tz="UTC"`). These `30` meters yield `639` KPI-usable historical samples.
    - **Meter 22 (`Shade_Light`, 31st registered meter — proposed diagnostic-invalid treatment):** Register `meter_parameter` + verified `meter_parameter_mapping` (`31` total energy `meter_parameters` / `mappings`, matching the Stage 4 Voltage registration layout) so raw Meter 22 readings (`25` observations, `550120.19 -> 550192.44`) are preserved traceably without unmapped loss, **AND explicitly mark all Meter 22 `EnergyConsumption` ingestion records `source_quality_status="invalid"` (`is_usable_for_official_kpi=False`, diagnostic audit reason `Y_PHASE_VOLTAGE_LOSS_UNDER_METERING`)**.
  - **Why invalid Meter 22 readings cannot become official cumulative intervals:**
    1. `telemetry_normalization.py` propagates `source_quality_status="invalid"` into `NormalizedTelemetrySample(quality_status="invalid", is_usable_for_official_kpi=False)`, enforced by PostgreSQL `CHECK` constraint `ck_nts_kpi_usable_requires_valid_unconflicted`.
    2. `cumulative_register.py` (`_check_counter_validity`) rejects any sample with `is_usable_for_official_kpi=False` (`INVALID_INPUT_SAMPLE`, `calculation_status="unresolved"`, `consumption_delta=None`), and **never advances `prev_valid_ts` / `prev_valid_val` to an invalid reading**. Because all `25` Meter 22 samples are `invalid`, `prev_valid` remains `None` across the entire timeline and `0` official `computed`/`gap_computed` cumulative intervals can ever be emitted for Meter 22.
    3. Meter 22 remains separately inspectable via `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, and optional `include_diagnostic=True` diagnostic queries without ever contributing to official energy KPIs.
  - Do **NOT** modify `include_in_plant_total`, `parent_meter_id`, or `scope_type` on any of the `31` meters.
- **Engineering Confirmation Required:** Confirm final Meter 22 operational policy (keep diagnostic `invalid` pending Y-phase PT repair vs future re-enablement after site repair).

### 3.3 Step C — Historical Cumulative Sample Ingestion (`wave1_energy_all` / `wave1_energy`)
- **Confirmed Existing Behavior:** `run_plant_2011_historical_ingestion.py` runs `CsvTelemetryReplayAdapter` -> `process_raw_telemetry_batch` -> `persist_telemetry_batches` with strict `--scope`, `--net-new-only`, `--expected-net-new-count`, and `--confirm INGEST-PLANT-2011-PILOT` guards.
- **Proposed Technical Behavior:**
  - Consistent with Stage 4 (`wave1_voltage` vs `wave1_voltage_all`), support `--scope wave1_energy_all` (`664` total observations across `31` meters = `639` valid official KPI observations across the `30`-meter cohort + `25` diagnostic `invalid` Meter 22 observations via `resolve_scope_diagnostic_invalid_meters`) and `--scope wave1_energy` (`639` clean-cohort-only observations if strict clean-only replay is needed).
  - Step C ingests **raw observations and canonical `normalized_telemetry_samples` only** (cumulative intervals remain unpopulated until Steps D–E execute).
  - Pre-ingestion safety: Mandatory `pg_dump -Fc` backup + `pg_restore --list`, `--mode dry-run` verification (`0` collisions, `0` negative deltas), then controlled persist preserving all `5,312` existing rows (`jobs 1–4`).

---

## 4. Interval Persistence, Cross-Batch Baseline, & Idempotent Replay Design (Steps D–E)

### 4.1 Execution Timing & Atomic Transaction Boundary
- **Confirmed Existing Behavior:** `CumulativeRegisterInterval` requires FKs `previous_sample_id`, `current_sample_id`, `previous_observation_id`, `current_observation_id`, and `ingestion_job_id`. Inside `persist_pipeline_batch_in_transaction(...)` (`telemetry_persistence.py`), `MeterParameter` rows are already locked via `SELECT ... FOR UPDATE`, and `NormalizedTelemetrySample` + `TelemetrySourceObservation` rows are flushed before transaction commit.
- **Proposed Technical Behavior (`backend/app/services/cumulative_persistence.py`):**
  - Expose two explicit entrypoints:
    1. **Inline batch persistence helper** `persist_cumulative_intervals_in_transaction(db, *, job, affected_meter_parameter_ids, min_timestamp_utc, policy)` invoked inside `persist_pipeline_batch_in_transaction(...)` (strictly for locked MPs whose `reading_mode == "cumulative_register"` **only when** at least one `NormalizedTelemetrySample` for that MP was inserted, updated, or conflicted in the batch — or via explicit opt-in flag `persist_cumulative_intervals: bool = False` initially so Step C can ingest raw samples separately before Step D turns on interval derivation, or standalone backfill helper!).
    2. **Standalone deterministic rebuilder/backfill service** `sync_cumulative_intervals_for_meter_parameter(db, *, meter_parameter_id, start_time_utc=None, end_time_utc=None, ingestion_job_id=None, policy)` for one-off post-Step-C derivation of already-persisted samples and repair/backfill.
  - Because `persist_pipeline_batch_in_transaction` holds `FOR UPDATE` locks on `MeterParameter` rows in sorted `mp_id` order, concurrent jobs touching overlapping `meter_parameter_id` values serialize cleanly without `CumulativeRegisterInterval` race conditions.

### 4.2 Cross-Batch Baseline Lookup, Invalid-Sample Baseline Rules, & Out-of-Order Backfill
- **Proposed Technical Behavior** for a target `mp_id` with newly inserted/updated sample timestamps $T_{\text{changed}} = [t_1, \dots, t_k]$:
  1. **Find Prior Valid Baseline (Invalid Samples Never Selected):** Query `normalized_telemetry_samples` strictly for the latest **valid KPI-usable** sample before $\min(T_{\text{changed}})$:
     - `SELECT * FROM normalized_telemetry_samples WHERE meter_parameter_id = :mp_id AND timestamp_utc < :min_t AND is_usable_for_official_kpi IS TRUE AND quality_status = 'valid' AND NOT is_conflicted AND normalized_value IS NOT NULL ORDER BY timestamp_utc DESC LIMIT 1`.
     - **Baseline isolation safeguard:** An invalid, stale, missing, offline, or conflicted sample (including all `25` Meter 22 rows or any corrupted sample on a clean meter) **can never be selected** as `previous_sample_id` or `previous_value`.
  2. **Find Downstream Window Endpoint:** Query `normalized_telemetry_samples` for the first **valid KPI-usable** sample strictly after $\max(T_{\text{changed}})$ (reading through the latest stored sample if no later valid sample exists).
  3. **Load All Stored Samples (Valid + Invalid) Ordered Ascending:** Fetch all `NormalizedTelemetrySample` ORM rows for `mp_id` in `[anchor_start_ts, anchor_end_ts]` ordered by `timestamp_utc ASC` (converting ORM rows to `NormalizedTelemetrySample` schemas and retaining a map `(timestamp_utc) -> (sample.id, sample.winning_observation_id)`).
  4. **Delegate Math to `compute_cumulative_consumption(...)`:** Call existing `compute_cumulative_consumption(window_samples, meter_parameter=mp, bounds=mp.parameter, policy=policy)`:
     - When an intermediate invalid sample $t_{\text{bad}}$ falls between prior valid $t_{\text{prev}}$ and subsequent valid $t_{\text{next}}$: `compute_cumulative_consumption` emits `calculation_status="unresolved"` (`INVALID_INPUT_SAMPLE`, `consumption_delta=None`) at `t_bad`, **leaves `(prev_valid_ts, prev_valid_val)` anchored at `t_prev`**, and when `t_next` is evaluated against `t_prev`, sets `"INTERMEDIATE_INVALID_SAMPLES_SKIPPED"` in `diagnostic_flags`.
     - **Safeguard against silent bridging:** Although `compute_cumulative_consumption` computes `(t_next - t_prev)` across a skipped invalid reading with `INTERMEDIATE_INVALID_SAMPLES_SKIPPED`, downstream period/KPI queries **must detect any `unresolved` rows or `INTERMEDIATE_INVALID_SAMPLES_SKIPPED` flags inside the queried window and mark the period explicitly degraded (`warning` / `partial` or `unavailable` depending on policy)** rather than silently treating the bridged delta as unblemished official continuity.
     - If `anchor_start_ts` was the prior valid baseline, discard the synthetic `no_baseline` interval emitted for that anchor itself (keeping its sample/observation IDs as `previous_sample_id`/`previous_observation_id`).
     - Only if NO prior valid baseline exists in PostgreSQL does the earliest valid sample receive `calculation_status = "no_baseline"`.
  5. **Idempotent In-Place Backfill Upsert (`uq_cri_meter_param_interval_end`, Migration `0006`):**
     - Load existing `CumulativeRegisterInterval` rows for `mp_id` matching the derived intervals' `interval_end_utc` timestamps.
     - If an existing row matches all computed attributes (`previous_sample_id`, `current_sample_id`, `previous_value`, `current_value`, `consumption_delta`, `calculation_status`, `diagnostic_code`, `diagnostic_flags`, `reason`), **skip write** (idempotent no-op).
     - If new: insert `CumulativeRegisterInterval(...)` with `ingestion_job_id`.
     - If changed (e.g., late-arriving backfill filled a `7h` outage gap, splitting `(19:00Z..02:00Z]` into `(19:00Z..22:00Z]` + updated `(22:00Z..02:00Z]` `computed`, or a higher-priority sample superseded an existing reading): update the existing row in place on `uq_cri_meter_param_interval_end` updating `ingestion_job_id` without requiring an `updated_at` column.
  - **Duplicate Replay Guarantee:** Re-ingesting identical batches deduplicates via `observation_fingerprint`, causes `0` sample changes (or matches the idempotency guard), and yields **zero duplicate rows** and **zero interval mutations**.

---

## 5. Interval Quality Rules & Long-Gap / `max_gap_seconds` Safety

To avoid any contradiction between classifying intervals above `3600s` vs accepting `gap_computed`, interval eligibility is governed along **three explicit, independent axes**:

| Scenario | Calculation Status (`calculation_status`) & `diagnostic_code` | Delta Value (`consumption_delta`) | Axis 1: Mathematically Computable? | Axis 2: Period Consumption (`End - Start`) Behavior | Axis 3: Eligible for Hourly / Rate / `Peak Hour` KPI? |
|---|---|---|---|---|---|
| **Normal contiguous interval** (`dt == 3600s`, `curr > prev`) | `computed` / `NORMAL_INCREMENT` | `curr - prev > 0` | **Yes** | **Yes** (`is_standard_interval = True`) | **Yes** (`duration_seconds == expected_interval_seconds`) |
| **Zero-delta interval** (`dt == 3600s`, `curr == prev`) | `computed` / `ZERO_INCREMENT` | `0.00000000` | **Yes** | **Yes** (real zero standby or coarse quantization step; distinct from `NULL`) | **Yes** (`0 kWh` valid hourly reading) |
| **Short partial interval** (`0 < dt < 3600s`, e.g. `506s` trailing snapshot) | `computed` (`SHORT_PARTIAL_INTERVAL` flag at query classification) | `curr - prev >= 0` | **Yes** | Contributes to observed end boundary delta when bounded within period; never upscaled to 1h | **No** (`is_partial_interval = True`; `506s` slice MUST NOT compete unnormalized with `3600s` intervals) |
| **Long communication gap** (`dt > max_gap_seconds`, e.g., `max_gap_seconds=3600` -> `5h, 7h, 10h`) | `gap_computed` / `LONG_DATA_GAP_SPAN` + `LONG_DATA_GAP` | `curr - prev >= 0` | **Yes** (`End - Start >= 0` is mathematically computable) | **Qualified Yes WITH Mandatory Uncertainty Warning** (see below): endpoint delta includes energy registered during outage, **NOT equivalent to verified standard hourly telemetry and does NOT prove reset-free continuity across unmonitored hours** | **NO — Strictly Excluded** (`duration_seconds > expected_interval_seconds`; NEVER interpolate or distribute gap consumption across missing hours or rank as Peak Hour) |
| **First reading (`no_baseline`)** | `no_baseline` / `FIRST_READING_NO_BASELINE` | `NULL` (`None`) | **No** | Contributes start anchor `E(t_0)` if matched at `T_start`; no interval consumption of its own | **No** |
| **Authorized Meter Reset** (`MeterResetEvent` inside `(t0, t1]`) | `reset_computed` / `CONFIGURED_RESET_APPLIED` (`reset_applied=True`) | `(pre_final - prev) + (curr - post_reset)` (or `curr - post_reset`) | **Yes** (explicit event only) | **Yes** with audit warning (`PRE_RESET_CONSUMPTION_UNCAPTURED` when `pre_reset_final_value` is missing) | **No** unless reset window equals standard cadence & pre-reset reading exists |
| **Unassisted Negative Delta** (`curr < prev`, `reset_policy='flag_unavailable'`) | `unresolved` / `NEGATIVE_DELTA_UNRESOLVED` | `NULL` (`None`) | **No** | **No — Blocked** (`status="unresolved"` / `"unavailable"`, `consumption_kwh=None`) | **No** |
| **Unknown Rollover** (`flag_unavailable`, missing `register_max_value`, ratio unmet, or across long gap) | `unresolved` (`MISSING_ROLLOVER_THRESHOLD_RATIO` / `ROLLOVER_THRESHOLD_NOT_MET` / `NEGATIVE_DELTA_ACROSS_LONG_GAP`) | `NULL` (`None`) | **No** | **No — Blocked** (never invent `register_max_value` or auto-wrap) | **No** |
| **Missing boundary / missing value** (`normalized_value IS NULL` or `quality_status='missing'`) | `unresolved` / `MISSING_INPUT_VALUE` | `NULL` (`None`) | **No** | `strict` mode returns `status="unavailable"` (`consumption_kwh=None`); `observed_span` mode returns explicit `status="partial"` (`coverage_ratio < 1.0`, never prorated) | **No** |
| **Invalid / Conflicted / Stale / Offline source reading** (`is_usable_for_official_kpi=False` or `is_conflicted=True`) | `unresolved` (`INVALID_INPUT_SAMPLE` or `CONFLICTING_DUPLICATE_TIMESTAMP`) | `NULL` (`None`) | **No** | **Invalid reading NEVER becomes a baseline.** Any period containing an intermediate invalid reading cannot silently claim clean KPI continuity (`INTERMEDIATE_INVALID_SAMPLES_SKIPPED` warning / exclusion). All 25 Meter 22 observations stay `unresolved`. | **No** |
| **Duplicate identical timestamp** | `dedup_policy`: `latest_wins` -> `computed`; `flag_conflict` identical -> `computed`; differing -> `unresolved` (`VALUE_CONFLICT`) | Normalized delta or `NULL` | Depends on conflict | Identical deduped -> Yes; differing values -> **Blocked (`unresolved`)** | Depends on conflict |

### Long-Gap Safety Rules (`max_gap_seconds = 3600`)
1. **`gap_computed` means computable endpoint delta, NOT hourly equivalence:** Classifying `dt > 3600s` (`5h`, `7h`, `10h` outages) as `gap_computed` preserves the mathematical `E(after_gap) - E(before_gap)` difference while preventing those intervals from masquerading as standard `3600s` hourly intervals.
2. **Reset uncertainty during an unmonitored outage:** Even when `E(after_gap) >= E(before_gap)`, **a meter reset or counter wrap occurring inside a communication outage cannot be ruled out or detected from endpoint readings alone** (for example, a meter reset followed by enough post-reset accumulation to exceed `E(before_gap)` would look monotonically positive). Therefore:
   - Any period calculation spanning one or more `gap_computed` intervals **must emit explicit quality warning metadata** (`has_gap_intervals=True`, `gap_interval_count`, `gap_seconds_total`, `diagnostic_code="PERIOD_CONTAINS_COMMUNICATION_GAPS"` / `warning_reason="Intermediate hours were unobserved; reset-free continuity across gap(s) cannot be proven from endpoint readings alone"`), and **must never assert that continuity is verified/unbroken**.
3. **Zero interpolation or gap allocation:** Gap consumption (`+22.5 kWh` over `5h`, `+6.69 kWh` over `7h`) **must never be divided evenly or allocated across missing timestamps**, and all `gap_computed` intervals are strictly excluded from 1-hour rate charts and `Peak Hour Consumption`.

---

## 6. Period Consumption Design (`Asia/Kolkata`) & Boundary Resolution

### 6.1 Supported Scopes (Shifts Excluded)
- **Supported period scopes:** `today`, `yesterday`, `current_month`, `previous_month`, `custom`.
- **Shift consumption:** Explicitly **out of scope / BLOCKED** until electrical/operations engineering confirms AM/PM boundaries, shift count, date attribution, and hourly `:30 IST` boundary policy for `"7 to 7"`.
- **Timezone:** Always derived from `plant.timezone` in PostgreSQL (`Asia/Kolkata` for Plant 2011) via `zoneinfo.ZoneInfo`, converted to half-open UTC bounds `[requested_start_utc, requested_end_utc)` while retaining local calendar bounds (`requested_start_local`, `requested_end_local`, `timezone="Asia/Kolkata"`).

### 6.2 Boundary Resolution Policy (`strict` Default, Explicit `partial` on `observed_span`)
Given requested period bounds `[requested_start_utc, requested_end_utc)` (`expected_seconds = requested_end_utc - requested_start_utc`):
1. **Unresolved Continuity Check First:** Inspect `cumulative_register_intervals` overlapping `(actual_start_utc, actual_end_utc]`. If any uncompensated negative jump / conflict (`NEGATIVE_DELTA_UNRESOLVED`, `VALUE_CONFLICT`, etc.) falls inside the window, period consumption is **blocked** (`status = "unresolved"`, `consumption_kwh = None`)—never subtract `E(end) - E(start)` blindly across an unresolved break.
2. **Boundary Matching Modes (`boundary_mode`):**
   - **`strict` (Mandatory Safe Default):**
     - Requires KPI-usable canonical readings at **exact** `requested_start_utc` and `requested_end_utc` (or within an approved non-zero `MeterParameter.boundary_tolerance_seconds`; currently `NULL` across Plant 2011, so exact match applies).
     - If either boundary reading is missing (e.g., `00:00 IST` = `18:30Z` has zero readings because Plant 2011 snapshots sit at `:30 IST` = `:00Z`), return **`status = "unavailable"`**, `consumption_kwh = None`, `diagnostic_code = "MISSING_BOUNDARY_READINGS"`. Never silently shift to an arbitrary nearest reading and never return `0`.
   - **`observed_span` (Opt-in Explicit Partial Mode ONLY):**
     - May be requested explicitly when inspecting incomplete archives (such as the `23h 08m 26s` Plant 2011 dataset) where exact calendar boundaries lack readings.
     - Resolves the earliest KPI-usable reading $S_{\text{first}}$ and latest KPI-usable reading $S_{\text{last}}$ strictly within `[requested_start_utc, requested_end_utc]` (`actual_start_utc = S_first.timestamp_utc`, `actual_end_utc = S_last.timestamp_utc`).
     - When `actual_start_utc > requested_start_utc` OR `actual_end_utc < requested_end_utc` (any incomplete boundary coverage): **MUST return `status = "partial"` (NEVER `"complete"`)** alongside:
       - `requested_start_utc`, `requested_end_utc`, `requested_start_local`, `requested_end_local`
       - `actual_start_utc`, `actual_end_utc`, `actual_start_local`, `actual_end_local`
       - `covered_seconds = (actual_end_utc - actual_start_utc)`
       - `expected_seconds = (requested_end_utc - requested_start_utc)`
       - `coverage_ratio = covered_seconds / expected_seconds` (`Decimal`, e.g., `0.4375` for `10.5h / 24h`)
       - `consumption_kwh = S_last.value - S_first.value` (reported strictly as the observed partial-window difference—**never extrapolated or prorated** to estimate a full day or month, and never substituted with `0`).
     - If `< 2` usable readings exist inside `[requested_start_utc, requested_end_utc]`, even `observed_span` returns **`status = "unavailable"`** (`consumption_kwh = None`).
   - **No silent nearest-neighbor tolerance:** Any `within_tolerance` matching remains inactive unless engineering explicitly configures and approves `MeterParameter.boundary_tolerance_seconds`.

---

## 7. API Contract Proposals (Read-Only)

All endpoints live under `/api/v1/telemetry/plants/{plant_id}/...`, reuse `_validate_plant_and_parameter`, `_validate_meters_in_plant`, `_validate_time_window`, and `http_exception_for_service_error`, enforce `ConfigDict(extra="forbid")`, and **never sum across meters** while `include_in_plant_total=False`.

### 7.1 Endpoint 1 — Per-Meter Cumulative Intervals
`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals`
- **Query Params:** `start_time_utc`, `end_time_utc`, `calculation_statuses` (optional repeated filter), `standard_intervals_only: bool = False`, `include_diagnostic: bool = False` (strictly defaults `False` so Meter 22 invalid rows remain excluded unless diagnostics requested explicitly), `limit: int = 1000` (`1..5000`).
- **Response (`CumulativeIntervalSeriesResult`):**
  - Metadata: `plant_id`, `plant_name`, `meter_id`, `meter_name`, `meter_parameter_id`, `parameter_code`, `unit_code`, `unit_symbol`, `start_time_utc`, `end_time_utc`, `expected_interval_seconds`, `returned_count`, `has_more`.
  - Summary breakdown (never fabricates zero): `standard_interval_count`, `partial_interval_count`, `gap_interval_count`, `unresolved_interval_count`, `no_baseline_count`, `peak_standard_interval_delta` (`Decimal | None`, max over `standard` `3600s` intervals only!), `peak_standard_interval_end_utc`.
  - Items (`CumulativeIntervalPoint`): `interval_id`, `interval_start_utc`, `interval_end_utc`, `duration_seconds`, `previous_value`, `current_value`, `consumption_delta`, `calculation_status`, `diagnostic_code`, `diagnostic_flags`, `interval_classification` (`"standard" | "partial_short" | "long_gap" | "no_baseline" | "unresolved"`), `is_usable_for_period_total`, `is_usable_for_rate_kpi`, `reason`.

### 7.2 Endpoint 2 — Multi-Meter Period Consumption (No Plant Summation)
`GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption`
- **Query Params:**
  - `period_type`: `"today" | "yesterday" | "current_month" | "previous_month" | "custom"`
  - `start_time_utc`, `end_time_utc` (required when `period_type == "custom"`, derived from `plant.timezone` = `Asia/Kolkata` for calendar presets)
  - `meter_ids: list[str] | None` (optional repeated filter; omitted returns all configured plant meters; never sums across meters)
  - `boundary_mode: Literal["strict", "observed_span"] = "strict"` (default `"strict"`, guaranteeing missing boundaries return `unavailable` instead of silent approximation)
  - `reference_date_local` (optional ISO date for historical archive evaluation when not evaluating live "today")
- **Response (`MultiMeterPeriodConsumptionResult`):**
  - Plant & requested window metadata: `plant_id`, `plant_name`, `timezone`, `parameter_code`, `unit_symbol`, `period_type`, `boundary_mode`, `requested_start_utc`, `requested_end_utc`, `requested_start_local`, `requested_end_local`, `expected_seconds`, **`plant_total_kwh: null`**, **`plant_total_status: "blocked_pending_sld"`**.
  - `meters: list[MeterPeriodConsumptionItem]`:
    - `meter_id`, `meter_name`, `meter_parameter_id`, `status` (`"complete" | "partial" | "unavailable" | "unresolved" | "diagnostic_excluded"`), `consumption_kwh: Decimal | null`, `starting_reading_value`, `actual_start_utc`, `actual_start_local`, `ending_reading_value`, `actual_end_utc`, `actual_end_local`, `covered_seconds`, `expected_seconds`, `coverage_ratio: Decimal`, `has_gap_intervals: bool`, `gap_interval_count: int`, `gap_seconds_total: int`, `has_intermediate_invalid_skipped: bool`, `unresolved_interval_count: int`, `quality_warnings: list[str]`, `diagnostic_code`, `reason`.

---

## 8. Frontend Integration Proposal (Step H — Separate Stage After Backend Approval)

Reuse the existing Milestone 5F / Stage 5 architecture cleanly:
- **API Client (`frontend/src/api/telemetry.js`):**
  - Add `fetchMeterCumulativeIntervals(...)` and `fetchPlantPeriodConsumption(...)` using `requestJson` + `buildApiUrl`.
  - Keep `APPROVED_PLANT_2011_PARAMETERS` strictly aligned with the verified DB parameters; **only** add `energy_consumption` (`Energy Consumption`, `kWh`) cleanly after Step C–G backend checks pass (never read CSV).
- **Hooks (`frontend/src/hooks/usePlantTelemetry.js`):**
  - Extend or pair `createPlantTelemetryController` with `createPeriodConsumptionController` (preserving AbortController race safety and error/empty/loading states).
- **UI & Graph Settings (`ElectricityPage.jsx`, `electricityGraphSettings.js`, `plant2011Dashboard.js`, `ElectricalTrendChart.jsx`):**
  - Enable `energy_consumption` / `peak_hour_consumption` in `electricityGraphSettings.js` **strictly for standard 1h intervals** (`standard_intervals_only`), visually tagging `506s` partial slices and hiding/annotating `5–10h` `gap_computed` spans so hourly bar/line charts never show misleading spikes.
  - Add **Period Consumption Card / Table** (`Today`, `Yesterday`, `Current Month`, `Previous Month`, `Custom`) showing per-meter `End - Start` (`kWh`), actual boundary timestamps (`IST` & `UTC`), explicit `Partial` / `Unavailable` badges when boundary coverage is missing, Meter 22's diagnostic exclusion notice, and continuing to keep Plant Total kWh visibly `Unavailable — awaiting confirmed SLD topology`.
  - Overview page (`overviewElectricity.js`) continues summarizing per-meter status cleanly without cross-meter kWh sums.

---

## 9. Detailed Test Plan

All synthetic fixtures must isolate **only** exceptional cases not present in Plant 2011 (resets, unknown rollovers, cross-batch splits, conflicting duplicates, out-of-order late arrival). Real Plant 2011 CSV/JSON readings must remain unmodified.

| Test Area & File | Test Case | Expected Behavior Verified |
|---|---|---|
| **Catalog & Master Data** (`test_master_data_models.py`, `test_meter_api.py`) | Verify `energy_consumption` seed parity (`kWh`, `cumulative_register`); register `meter_parameter` (`flag_unavailable`) | Rejects `rollover_wrap` without `register_max_value`; preserves existing 8 parameters untouched. |
| **Normal Increase & Zero Delta** (`test_cumulative_persistence.py`) | Ingest Plant 2011 `M4`, `M21` (`0` negative deltas, `8` zero deltas on M21) | `normals -> computed`; zero deltas emit `0.00000000` (`ZERO_INCREMENT`) without nullifying or erroring. |
| **Meter Reset (Synthetic)** (`test_cumulative_persistence.py`) | Supply explicit `MeterResetEvent` inside interval | Emits `reset_computed`, preserves `reset_applied=True`, sums `(pre_final - prev) + (curr - post_reset)`. |
| **Unknown Rollover (Synthetic)** (`test_cumulative_persistence.py`) | Drop from `99950` to `12` under `reset_policy='flag_unavailable'` (and under `rollover_wrap` missing ratio or spanning long gap) | Emits `unresolved` (`NEGATIVE_DELTA_UNRESOLVED` / `MISSING_ROLLOVER_THRESHOLD_RATIO` / `NEGATIVE_DELTA_ACROSS_LONG_GAP`), `consumption_delta=NULL`. Never guesses `register_max_value`. |
| **Duplicate Replay & Conflict** (`test_cumulative_persistence.py`) | Re-run identical batch twice; submit conflicting equal-priority reading at existing timestamp | Replay: `0` duplicate rows in `cumulative_register_intervals` (`uq_cri_meter_param_interval_end`); conflict: sample marked `is_conflicted=True`, interval marked `unresolved` (`CONFLICTING_DUPLICATE_TIMESTAMP`). |
| **Cross-Batch Baseline** (`test_cumulative_persistence.py`) | Persist hours `08:00Z..12:00Z` in Job A, then `13:00Z..18:00Z` in Job B | Job B queries `12:00Z` DB baseline and produces `computed` (`12:00Z -> 13:00Z`) instead of false `no_baseline`. |
| **Late-Arrival / Out-of-Order Backfill** (`test_cumulative_persistence.py`) | Persist `19:00Z` and `02:00Z` (`gap_computed` `7h`), then backfill `22:00Z` | Existing `02:00Z` row updates cleanly from `gap_computed` `(19:00Z..02:00Z]` to `computed` `(22:00Z..02:00Z]`, and new `(19:00Z..22:00Z]` row inserts cleanly. |
| **Long Communication Gap & Short Partial** (`test_plant_2011_ingestion_runner.py`, `test_telemetry_queries.py`) | Persist Plant 2011 `M5`/`M24`/`M28` (`5–10h` gaps) and `07:08:26Z` (`506s` trailing slice) | Gaps classified `gap_computed` (`LONG_DATA_GAP`); `506s` classified `partial_short`. Both **excluded** when querying `standard_intervals_only=True` / `peak_standard_interval_delta` and never prorated across missing hours; period totals emit explicit `has_gap_intervals=True`, `gap_seconds_total > 0`, and `quality_warnings` noting unmonitored outage reset uncertainty. |
| **Invalid Intermediate Sample (Synthetic)** (`test_cumulative_persistence.py`, `test_telemetry_queries.py`) | Insert `t1=valid(100)`, `t2=invalid(50)` or `stale(105)`, `t3=valid(115)` | `t2` emits `unresolved` (`INVALID_INPUT_SAMPLE`, `delta=NULL`), `prev_valid` stays anchored on `t1(100)` (never advances to `t2`), `(t1->t3]` receives `INTERMEDIATE_INVALID_SAMPLES_SKIPPED` (`15`), and query layer surfaces `has_intermediate_invalid_skipped=True` warning rather than silent clean KPI continuity. |
| **Missing Boundary & IST Presets** (`test_telemetry_queries.py`, `test_telemetry_queries_api.py`) | Query `yesterday` / `today` / `current_month` / `previous_month` / custom IST boundaries on Plant 2011 (`:30 IST` data) | Exact missing `00:00 IST` (`18:30Z`) returns `status="unavailable"` in default `strict` mode (`consumption_kwh=None`); explicit `observed_span` mode returns `status="partial"` with `requested_start/end`, `actual_start/end`, `covered_seconds`, `expected_seconds`, and `coverage_ratio < 1.0`, **never fabricating `0` or extrapolating**. |
| **Invalid Source & Meter 22 Exclusion** (`test_plant_2011_ingestion_runner.py`, `test_telemetry_queries_api.py`) | Ingest Plant 2011 with Meter 22 (`invalid` under-metering diagnostic across all 25 obs) and query `/consumption` & `/intervals` | Meter 22 raw readings preserved traceably, `cumulative_register_intervals` emits `unresolved` (`INVALID_INPUT_SAMPLE`) with `0` valid KPI intervals (`prev_valid` never initialized), and official KPI queries exclude Meter 22 (`status="diagnostic_excluded"`, `consumption_kwh=None`). |
| **Multi-Meter Without Plant Summation** (`test_telemetry_queries_api.py`) | Query `GET .../parameters/energy_consumption/consumption` across all 31 registered meters | Returns 30 clean KPI meters + excluded Meter 22 status clearly while asserting `plant_total_kwh is None` and `plant_total_status == "blocked_pending_sld"`. |
| **Frontend Integration & Threshold UI** (`frontend/src/**/*.test.js`) | Test Period cards, Missing/Partial/Gap-Warning badges, `standard_intervals_only` bar filtering, Meter 22 exclusion, `Graphs & Thresholds`, ESLint, Vite build | Zero fabricated zeros, zero prorating, distinct `kWh` period vs hourly units, and clean SSR/lint/build parity. |

---

## 10. Ordered Implementation Sequence (A -> H, Strictly Separate)

1. **Step A — Catalog Parity Check:** Verify `energy_consumption` (`kWh`, `cumulative_register`) catalog parity cleanly under existing reference catalogs.
2. **Step B — Master-Data Registration (`utility_dashboard_test`, 31 Meters / 30 KPI Cohort):** Register `31` `meter_parameters` (`reading_mode='cumulative_register'`, `flag_unavailable`) and `31` `meter_parameter_mappings` (`EnergyConsumption -> energy_consumption`)—explicitly designating the `30` clean KPI meters vs Meter `22` diagnostic isolation—without modifying `include_in_plant_total` or `parent_meter_id`.
3. **Step C — Historical Raw Sample Ingestion (`--scope wave1_energy_all`):** Take `pg_dump -Fc` backup, run dry-run, and persist raw observations + `normalized_telemetry_samples` (`639` valid across 30 meters + `25` diagnostic `invalid` on Meter 22; prior `5,312` rows untouched; `cumulative_register_intervals` still `0` here).
4. **Step D — Cumulative Interval Persistence Service (On Alembic `0006`):** Implement `backend/app/services/cumulative_persistence.py` using existing Migration `0006` (`0` new migrations, no `updated_at`), derive intervals via `compute_cumulative_consumption`, attach sample/observation/job FKs, and populate `cumulative_register_intervals` for the ingested `energy_consumption` cohort (`0` KPI intervals for Meter 22).
5. **Step E — Cross-Batch Baseline, Backfill, & Idempotency:** Implement prior valid-only DB baseline lookup (`is_usable_for_official_kpi IS TRUE`), intermediate-invalid preservation (`INTERMEDIATE_INVALID_SAMPLES_SKIPPED`), in-place downstream recalculation on late-arriving backfill (`uq_cri_meter_param_interval_end`), and idempotent zero-duplicate replay verification.
6. **Step F — Per-Meter Interval & IST Period Query Service:** Extend `telemetry_queries.py` & `telemetry_query.py` with `Asia/Kolkata` boundary resolution (`strict` default vs explicit `observed_span` `partial` with `coverage_ratio`), long-gap uncertainty warnings, intermediate-invalid surfacing, `3600s` vs `506s`/`gap_computed` separation, and Meter 22 exclusion.
7. **Step G — Read-Only FastAPI Cumulative Endpoints:** Expose `/intervals` and `/consumption` endpoints in `telemetry.py` with OpenAPI & HTTP status validation (`404`/`422`/`503`) and `plant_total_kwh: null` (`blocked_pending_sld`).
8. **Step H — Frontend Dashboard Integration:** Wire API client, hooks, Period Consumption selector (`Today`, `Yesterday`, `Current Month`, `Previous Month`, `Custom`) with `partial`/`unavailable`/gap-warning UI states, clean hourly bars (`standard_intervals_only`), and M22 / SLD warnings into `ElectricityPage`.

---

## 11. Engineering Dependencies & Blockers

1. **Meter 22 (`Shade_Light`) Decision (`Stage 6 Step B/C` prerequisite):** Confirm proposed diagnostic `invalid` exclusion (30-meter official KPI cohort + traceable M22 diagnostics) vs future re-enablement once Y-phase voltage sensing is repaired.
2. **Boundary Matching Policy (`Step F` prerequisite):** Confirm `strict` default (`unavailable` on missing `:00 IST` midnight snapshots) and whether UI presets (`Today`/`Yesterday`/`Current Month`/`Previous Month`) display `observed_span` `partial` mode or strictly `unavailable` on incomplete archives.
3. **`"7 to 7"` Shift Specification (`Future Stage`, BLOCKED):** Remains blocked until AM/PM boundary times, shift count, attribution date, and live `<= 15 min` vs `:30 IST` tolerance rules are confirmed.
4. **Plant 2011 Single Line Diagram (SLD) (`Future Stage`, BLOCKED):** Required before enabling `include_in_plant_total=True`, `parent_meter_id` hierarchy, or Plant Total kWh KPIs.
5. **Meter Hardware Register Specs (`Future Live Stage`, BLOCKED):** Required before changing any meter away from `reset_policy='flag_unavailable'` to `rollover_wrap`.

---

## 12. Acceptance Criteria

Implementation of Milestone 6 Stage 6 is complete only when:
1. Alembic revision remains `0006_telemetry_persistence` (no new migration required) and all `5,312` pre-existing Wave 1 + Current + Voltage samples and `jobs 1–4` remain byte-for-byte intact in `utility_dashboard_test`.
2. `normalized_telemetry_samples` and `cumulative_register_intervals` persist Plant 2011 `energy_consumption` idempotently (`0` duplicates on replay, `0` negative/fabricated deltas, invalid intermediate samples never selected as baselines, all `16` outage gaps marked `gap_computed`, all `31` `506s` slices isolated as `partial_short`).
3. All `25` Meter `22` observations remain traceable diagnostics (`quality_status='invalid'`, `0` valid KPI intervals) and never enter official energy KPI totals.
4. `GET /intervals` and `GET /consumption` return exact `Decimal` period/interval results over `Asia/Kolkata` bounds, default to `strict` boundary resolution (`unavailable` on missing boundaries), expose `coverage_ratio` + `status='partial'` cleanly in explicit `observed_span` mode without prorating, attach explicit reset-uncertainty warnings to periods spanning `gap_computed` intervals, keep `plant_total_kwh = null` (`blocked_pending_sld`), and never hardcode unconfirmed shifts.
5. All backend pytest suites (`test_cumulative_register.py`, new `test_cumulative_persistence.py`, `test_plant_2011_ingestion_runner.py`, `test_telemetry_queries.py`, `test_telemetry_queries_api.py`, PostgreSQL integration/concurrency tests when `TEST_POSTGRES_URL` is configured) and frontend tests/lint/build pass with zero skipped security/integrity assertions.
