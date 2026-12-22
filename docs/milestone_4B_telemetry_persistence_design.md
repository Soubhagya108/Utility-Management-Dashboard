# MILESTONE 4B — PLANT 2011 TELEMETRY PERSISTENCE DESIGN & PREFLIGHT

- **Design Date:** `2026-12-22`
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`, `postgresql+psycopg`)
- **Mode:** Strictly Read-Only Preflight & Architecture Design (`zero migrations run, zero DB writes, zero source code edits, zero telemetry persisted`)
- **Classification Labels:**
  - **VERIFIED EXISTING** — Directly observed in repository source files, Alembic migrations, or PostgreSQL metadata.
  - **PROPOSED DESIGN** — Target persistence schema, constraints, transaction/locking protocol, and API plan for the next milestone.
  - **MISSING / NOT YET IMPLEMENTED** — Capability absent from the codebase today.
  - **ASSUMPTION REQUIRING CONFIRMATION** — Operational/engineering choice requiring sign-off before execution.

---

## 1. Verified Current-State Findings (**VERIFIED EXISTING**)

Inspected live repository state and PostgreSQL `utility_dashboard_test` directly:

| Area | Verified Finding |
|---|---|
| **Git Branch & Commit** | Branch `main`; latest commit `34aee95 feat(telemetry): add provider-independent ingestion and aggregation engines` |
| **Working Tree State** | Modified/staged Step 4C.2B & Milestone 2C files (`telemetry.py`, `router.py`, `config.py`, `telemetry_csv_replay.py`, `telemetry_orchestrator.py`, `seed_reference_catalogs.py`, `test_master_data_models.py`, etc.) + untracked Milestone `2A`–`4A` reports and Plant 2011 export folder |
| **Alembic Migration State** | Revision `0005_meter_registry` (`0001`–`0005` exist; **no `0006` migration exists**) |
| **Database Tables (`13`) & Counts** | `alembic_version=1`, `engineering_units=29`, `measurement_parameters=24`, `plants=1` (`'2011'`), `telemetry_sources=1` (`'SRC-PLANT2011-INFLUX-HIST'`), `meters=4` (`'2'`, `'4'`, `'16'`, `'21'`), `meter_parameters=20`, `meter_parameter_mappings=20`, `areas=0`, `equipment=0`, `meter_equipment_links=0`, `electricity_measurements=1`, `electricity_readings=0` |
| **Existing Telemetry Services** | Pure DTO-emitting services only: [telemetry_mapping_resolver.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_mapping_resolver.py), [telemetry_normalization.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_normalization.py), [telemetry_ingestion_pipeline.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_ingestion_pipeline.py), [telemetry_csv_replay.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_csv_replay.py), [telemetry_freshness.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_freshness.py), [cumulative_register.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/cumulative_register.py), [meter_hierarchy_aggregation.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/meter_hierarchy_aggregation.py), [telemetry_orchestrator.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_orchestrator.py) |
| **Existing Telemetry Persistence Models / Tests** | **None (`MISSING`)** for `telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, or `cumulative_register_intervals`. Only legacy `ElectricityReading` (`0001`) and `ElectricityMeasurement` (`0002`) exist. All `test_telemetry_*.py` tests operate exclusively in memory / SQLite without writing telemetry tables |
| **Existing Transaction & Concurrency Handling** | `commit_or_raise()` in [master_data_common.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/master_data_common.py) translates single-commit `IntegrityError` -> HTTP `409` and `SQLAlchemyError` -> `503`. No `SELECT ... FOR UPDATE`, savepoints, or deadlock retry loops exist yet |
| **Existing API & Security State** | Only `POST /api/v1/telemetry/evaluate` ([telemetry.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/telemetry.py)) exists (`persisted_to_database=False`). Zero authentication or RBAC exists on any router |

---

## 2. Existing Schema and Model Assessment (**VERIFIED EXISTING** vs **MISSING**)

- **Reused Master Data (Exact PK Types from `0003`–`0005`):**
  - `TelemetrySource`: `source_id VARCHAR(100)` (**natural string PK**, not integer/UUID)
  - `Plant`: `plant_id VARCHAR(100)` | `Meter`: `meter_id VARCHAR(100)` | `EngineeringUnit`: `unit_code VARCHAR(32)`
  - `MeterParameter`: `id INTEGER` | `MeterParameterMapping`: `id INTEGER`
- **Legacy Tables (`electricity_readings`, `electricity_measurements`):** Must remain untouched. They lack `meter_parameter_id`, `mapping_id`, `source_id` FKs, provenance lineage, conflict flags, and quarantine support, and must **not** be overloaded for pilot telemetry persistence.
- **DTO Contracts Ready for Persistence (`NormalizedTelemetrySample`, `RecordProcessingOutcome`, `CsvQuarantinedRecord`, `CumulativeIntervalConsumption`):** Already emit exact signed `Decimal(24,8)` raw & normalized values, UTC timestamps, `quality_status`, `validation_flags`, `source_id`, `mapping_id`, and `interval_start_utc`/`interval_end_utc`.

---

## 3. Proposed Persistence Architecture (`Migration 0006` — **PROPOSED DESIGN**)

To maintain an acyclic FK DAG (`ON DELETE RESTRICT` across PostgreSQL and SQLite test compatibility), tables are ordered as follows (`BigInteger().with_variant(Integer, "sqlite")` for high-volume IDs):

```text
telemetry_ingestion_jobs (PK id)
  ├── telemetry_source_observations (PK id, FK job_id, FK source_id, FK meter_parameter_id, FK mapping_id, self-FK superseded_by_observation_id)
  │     └── normalized_telemetry_samples (PK id, FK meter_parameter_id, FK winning_observation_id, FK source_id, FK mapping_id, FK last_job_id)
  │           └── cumulative_register_intervals (PK id, FK meter_parameter_id, nullable FKs start_sample_id & end_sample_id) [RESERVED / INACTIVE]
  └── quarantined_telemetry_records (PK id, FK ingestion_job_id, FK source_id, nullable FKs meter_id, meter_parameter_id, observation_id)
```

### Component Responsibilities & Columns

1. **`telemetry_ingestion_jobs` (Job Lifecycle & Replay Audit)**
   - Tracks `id`, `job_type` (`'csv_replay'`, `'manual_batch'`, `'influx_sync'`), `source_id` (`FK -> telemetry_sources.source_id NOT NULL`), `plant_id` (`FK -> plants.plant_id nullable`), `source_artifact_name`, `source_checksum_sha256` (`VARCHAR(64)` nullable), `window_start_utc`, `window_end_utc`, `status` (`'running'`, `'completed'`, `'completed_with_errors'`, `'failed'`), `total_input_rows`, `mapped_rows`, `normalized_inserted`, `normalized_updated`, `duplicate_noop_count`, `superseded_count`, `conflict_count`, `quarantined_error_count`, `quarantined_unmapped_count`, `error_summary` (`JSON`), `started_at_utc`, `completed_at_utc`.

2. **`telemetry_source_observations` (Provenance & Conflict Audit Ledger)**
   - Preserves every distinct source observation attempting to write to `(meter_parameter_id, timestamp_utc)` along with all 8 provenance attributes:
     - `source_id` (`FK -> telemetry_sources.source_id NOT NULL`)
     - `external_record_id` (`VARCHAR(255)` nullable — e.g. `filename:line:N`)
     - `meter_parameter_id` (`FK -> meter_parameters.id NOT NULL`)
     - `mapping_id` (`FK -> meter_parameter_mappings.id nullable`)
     - `mapping_priority` (`Integer nullable` — snapshot at ingest time)
     - `timestamp_utc` (`TIMESTAMPTZ NOT NULL`), `source_timestamp_raw` (`VARCHAR(64) nullable`)
     - `raw_value` (`Numeric(24,8) nullable`), `raw_value_text` (`VARCHAR(255) nullable`), `raw_unit_code` (`VARCHAR(32) nullable`)
     - `normalized_value` (`Numeric(24,8) nullable`), `target_unit_code` (`VARCHAR(32) NOT NULL`)
     - `quality_status` (`VARCHAR(16)`), `validation_flags` (`JSON`)
     - `ingestion_job_id` (`FK NOT NULL`), `last_seen_job_id` (`FK NOT NULL`), `occurrence_count` (`Integer default 1`), `last_seen_at_utc` (`TIMESTAMPTZ`)
     - `resolution_decision` (`'selected'`, `'superseded_by_priority'`, `'superseded_by_fallback'`, `'superseded_by_latest'`, `'value_conflict'`, `'rejected_invalid'`)
     - `resolution_reason` (`VARCHAR(500)`), `resolved_at_utc` (`TIMESTAMPTZ NOT NULL`), `superseded_by_observation_id` (`self-FK nullable`)
     - `observation_fingerprint` (`CHAR(64) NOT NULL`)

3. **`normalized_telemetry_samples` (Canonical Telemetry Store for Downstream Reads)**
   - Holds **one canonical row per `(meter_parameter_id, timestamp_utc)`**:
     - `id`, `meter_parameter_id` (`FK NOT NULL`), `timestamp_utc` (`TIMESTAMPTZ NOT NULL`)
     - `raw_value` (`Numeric(24,8) nullable`), `raw_unit_code` (`VARCHAR(32) nullable`)
     - `normalized_value` (`Numeric(24,8) nullable`), `target_unit_code` (`FK -> engineering_units.unit_code NOT NULL`)
     - `quality_status` (`VARCHAR(16)` CHECK `IN ('valid','stale','missing','invalid','offline')`), `validation_flags` (`JSON`), `is_usable_for_official_kpi` (`Boolean NOT NULL`)
     - `source_id` (`FK -> telemetry_sources.source_id NOT NULL`), `mapping_id` (`FK -> meter_parameter_mappings.id nullable`)
     - `winning_observation_id` (`FK -> telemetry_source_observations.id NOT NULL`), `last_job_id` (`FK -> telemetry_ingestion_jobs.id NOT NULL`)
     - `created_at`, `updated_at`
   - Constraint: **`UNIQUE (meter_parameter_id, timestamp_utc)`** (`uq_nts_meter_param_ts`), plus index `(meter_parameter_id, is_usable_for_official_kpi, timestamp_utc)`.

4. **`quarantined_telemetry_records` (Non-Canonical Rejects, Identity Conflicts & Unmapped Scope)**
   - Columns: `id`, `ingestion_job_id` (`FK NOT NULL`), `last_seen_job_id` (`FK NOT NULL`), `source_id` (`FK -> telemetry_sources.source_id NOT NULL`), **`meter_id` (`FK -> meters.meter_id NULLABLE`)**, **`meter_parameter_id` (`FK -> meter_parameters.id NULLABLE`)**, `observation_id` (`FK -> telemetry_source_observations.id NULLABLE`).
   - Preserves raw payload strings unconditionally: `csv_meter_id`, `csv_meter_name`, `source_measurement`, `source_field`, `source_timestamp_raw`, `timestamp_utc` (`nullable`), `raw_value_text`, `source_tags_json` (`JSON`), `external_record_id`.
   - Classification & lifecycle: `quarantine_reason` (`'missing_meter_identity'`, `'conflicting_meter_identity'`, `'malformed_timestamp'`, `'malformed_tags_json'`, `'unmapped_meter'`, `'unmapped_field'`, `'outside_effective_window'`, `'draft_mapping_only'`, `'ambiguous_series_mapping'`, `'value_conflict'`, `'invalid_source_record'`), `resolution_status` (`'open_error'`, `'pending_engineering_review'`, `'deferred_unmapped'`, `'open_conflict'`, `'resolved_reprocessed'`, `'ignored_by_admin'`), `detail`, `missing_config_hint` (`JSON`), `occurrence_count` (`Integer default 1`), `first_seen_at_utc`, `last_seen_at_utc`, `reprocess_eligible` (`Boolean`), `quarantine_fingerprint` (`CHAR(64) NOT NULL`).

5. **`cumulative_register_intervals` (Reserved Schema Only — Inactive for Pilot)**
   - Created in `0006` using reconciled naming from [cumulative_consumption.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/cumulative_consumption.py): `id`, `meter_parameter_id` (`FK NOT NULL`), `interval_start_utc` (`nullable`), `interval_end_utc` (`NOT NULL`), `previous_timestamp_utc`, `previous_value`, `current_timestamp_utc`, `current_value`, `consumption_delta` (`CHECK >= 0`), `unit_code`, `calculation_status`, `diagnostic_code`, `diagnostic_flags`, `reset_applied`, `rollover_applied`, `reason`, `start_sample_id` (`nullable`), `end_sample_id` (`nullable`), `last_job_id` (`nullable`), and **`UNIQUE (meter_parameter_id, interval_end_utc)`**.
   - **Pilot Restriction:** Zero rows written while all `20` pilot parameters have `reading_mode = 'instantaneous'`.

---

## 4. Observation Identity and Idempotency Strategy (**PROPOSED DESIGN**)

Answers Section 5 design questions cleanly without NULL-uniqueness loopholes:

1. **Unique Source Observation Identity:**
   - Compute deterministic SHA-256 `observation_fingerprint` over `(source_id, meter_parameter_id, timestamp_utc.isoformat(), mapping_id or 0, raw_value_text_canonical, normalized_value_canonical, quality_status)` with **`UNIQUE (observation_fingerprint)`**.
   - **Why:** In PostgreSQL, standard `UNIQUE` treats `NULL` values as distinct. Using a canonical `CHAR(64)` digest guarantees exact idempotency across PostgreSQL and SQLite even when `raw_value` or `mapping_id` is `NULL`.
2. **Same File Replayed Twice (`30,359` rows twice):**
   - For the `470` mapped pilot observations: `observation_fingerprint` matches the existing `telemetry_source_observations` row -> `occurrence_count += 1`, `last_seen_job_id = current_job.id`, `last_seen_at_utc = now_utc` (`duplicate_noop`); `normalized_telemetry_samples` (`470` rows) is **not rewritten**, guaranteeing `470` canonical samples after `1` or `10` replays.
   - For the `29,889` non-pilot / conflict / blank-ID rows: deterministic `quarantine_fingerprint` (`SHA-256` over `(source_id, quarantine_reason, csv_meter_id, csv_meter_name, source_measurement, source_field, source_timestamp_raw, raw_value_text)`) with **`UNIQUE (quarantine_fingerprint)`** increments `occurrence_count` instead of multiplying `29,889 × N` rows.
3. **Effect of Future Mapping Changes on Prior Observations:**
   - Existing `normalized_telemetry_samples` and `telemetry_source_observations` record their exact `mapping_id`, `mapping_priority`, `raw_value`, and `normalized_value` snapshot at ingest time and are **never silently retroactively altered**.
   - Changing a mapping uses `[effective_from, effective_to)` versioning (`0005`), and applying a new mapping to past timestamps requires an explicit, auditable **reprocessing job** (`resolution_decision` history preserved).

---

## 5. Duplicate, Conflict, Superseded & Invalid Data Handling (**PROPOSED DESIGN**)

| Case | Persistence Behavior | Canonical Sample Effect | Quarantine Effect |
|---|---|---|---|
| **Valid new observation (`470` pilot points)** | Insert `telemetry_source_observations` (`selected`), upsert `normalized_telemetry_samples` (`winning_observation_id = obs.id`) | Inserted (`is_usable_for_official_kpi=True` when `valid`) | None |
| **Idempotent replay (`duplicate_noop`)** | Increment `occurrence_count`, update `last_seen_job_id` on matching `observation_fingerprint` | Unchanged | None (or increments `occurrence_count` on quarantine if pre-mapping) |
| **Valid superseded (lower priority / fallback / older `latest_wins`)** | Append new row in `telemetry_source_observations` (`superseded_by_priority` / `superseded_by_fallback` / `superseded_by_latest`, link `superseded_by_observation_id`) | Unchanged (or replaced if higher priority / newer under `latest_wins`) | **NEVER quarantined** |
| **Equal-priority or `flag_conflict` value mismatch** | Append new row in `telemetry_source_observations` (`value_conflict`); **never overwrite a valid canonical reading silently with an invalid/ambiguous challenger** | Under `flag_conflict`: preserve prior valid canonical sample or mark canonical slot `quality_status='invalid'` (`CONFLICTING_OBSERVATION`, `is_usable_for_official_kpi=False`) *only* via explicit conflict-resolution policy (**ASSUMPTION REQUIRING CONFIRMATION**: default to preserving valid canonical sample OR invalidating conflicted slot consistently with `dedup_policy`) | Upsert `quarantined_telemetry_records` (`quarantine_reason='value_conflict'`, `resolution_status='open_conflict'`, `observation_id=obs.id`) for admin triage |
| **Missing/Invalid Meter Identity (`25` blank IDs, `25` `(1, WBL_1_Coil_Feed_Line)`)** | Not inserted in `telemetry_source_observations` (no `meter_parameter_id`) | Unwritten | `quarantined_telemetry_records` (`missing_meter_identity` -> `open_error`; `conflicting_meter_identity` -> `pending_engineering_review`) |
| **Out-of-scope pilot backlog (`26,167` `unmapped_meter`, `3,672` `unmapped_field`)** | Not inserted in `telemetry_source_observations` | Unwritten | `quarantined_telemetry_records` (`resolution_status='deferred_unmapped'`, `reprocess_eligible=True`), excluded from active error alerts |
| **Post-mapping invalid numeric / missing / out-of-range (`raw_value = NaN`, sentinel, `None`)** | Insert `telemetry_source_observations` (`rejected_invalid`); never convert `None`/invalid to `0` | Write `quality_status='invalid'|'missing'` (`is_usable_for_official_kpi=False`) **only if** no valid sample exists at `(meter_parameter_id, timestamp_utc)`; never replace an existing valid sample with an invalid one | Optional alert summary / quarantine link (`open_error`) |

---

## 6. Transaction and Concurrency Strategy (**PROPOSED DESIGN**)

1. **Deterministic Per-Parameter Serialization Lock:**
   - Before reading/comparing existing `normalized_telemetry_samples` or writing `telemetry_source_observations` / future `cumulative_register_intervals`, sort all touched `meter_parameter_id` values ascending (`sorted(mp_ids)`) and execute:
     ```sql
     SELECT id FROM meter_parameters
     WHERE id IN (:sorted_mp_ids)
     ORDER BY id
     FOR UPDATE;
     ```
   - Serializes concurrent writes per parameter series while preventing cross-parameter deadlocks via canonical lock order.
2. **Batch Transaction Boundaries:**
   - **Job creation** (`telemetry_ingestion_jobs` with `status='running'`) commits immediately so crashes remain observable.
   - **Each bounded batch** (`batch_size <= 2,000`) executes observation upserts + canonical sample upserts + quarantine upserts inside **one atomic DB transaction** (`with db.begin():`), updating incremental job counters atomically with the batch commit.
   - **No partial half-batch writes:** Any DB error within a batch rolls back the entire batch cleanly.
3. **Transient Error Retries:**
   - Catch PostgreSQL transient concurrency errors (`SQLSTATE 40P01` deadlock_detected, `40001` serialization_failure) at the batch executor boundary, roll back cleanly, and retry up to `3` attempts with bounded exponential backoff + jitter.
4. **Future Cumulative Interval Protection (Reserved for Post-Pilot):**
   - Same `FOR UPDATE` lock on `meter_parameters.id` protects `[anchor_sample, successor_sample]` read + targeted delete + `compute_cumulative_consumption` insert inside one atomic transaction with `UNIQUE (meter_parameter_id, interval_end_utc)`.

---

## 7. Batch Failure and Recovery Strategy (**PROPOSED DESIGN**)

- **Fatal Job-Level Failure (e.g., missing/corrupt CSV file, inactive source, DB unavailable after retries):** Roll back active batch, update `telemetry_ingestion_jobs` (`status='failed'`, `error_summary` populated with traceback/reason & batch index), leave previously committed batches intact or support idempotent full-file re-run.
- **Recoverable Row-Level Failures (malformed timestamp, non-finite numeric, identity conflict):** Isolated per row via `CsvTelemetryReplayAdapter` / `process_raw_telemetry_batch` into `quarantined_telemetry_records` (`open_error` / `pending_engineering_review`) without aborting valid rows in the batch.
- **Re-Run Recovery:** Re-running the same source file after fixing an outage or promoting a mapping skips previously committed rows cleanly (`duplicate_noop`) and ingests only new or newly mapped rows.

---

## 8. Migration Plan (**PROPOSED DESIGN**)

- **Status:** `0006_telemetry_persistence` does **NOT** exist (`MISSING`). Existing migrations `0001`–`0005` remain unmodified.
- **Planned Future Migration (`0006_telemetry_persistence`, `down_revision = '0005_meter_registry'`):**
  1. Create `telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, and `cumulative_register_intervals` with `ON DELETE RESTRICT` FKs, check constraints (`quality_status`, `resolution_decision`, `resolution_status`, `calculation_status`), unique constraints (`uq_tso_fingerprint`, `uq_nts_meter_param_ts`, `uq_qtr_fingerprint`, `uq_cri_param_interval_end`), and query indexes.
  2. Strict additive DDL only — zero alterations to `0001`–`0005` tables.
  3. Clean `downgrade()` dropping the 5 new tables in reverse dependency order (`cumulative_register_intervals` -> `quarantined_telemetry_records` -> `normalized_telemetry_samples` -> `telemetry_source_observations` -> `telemetry_ingestion_jobs`).
  4. **Pre-requisite:** Verified `pg_dump` snapshot prior to running `0006` in the future implementation milestone.

---

## 9. API Integration Plan (**PROPOSED DESIGN** — Deferred to Implementation)

Keep `POST /api/v1/telemetry/evaluate` ([telemetry.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/telemetry.py)) strictly non-persistent (`persisted_to_database=False`). Future endpoints to add in `backend/app/api/v1/endpoints/telemetry.py` + `backend/app/services/telemetry_persistence.py`:

| Planned Interface | Method & Path | Responsibility | Error Contract |
|---|---|---|---|
| **Historical Replay / Persistence Service** | Service `persist_csv_replay_job(...)` + protected admin `POST /api/v1/telemetry/ingestion-jobs/replay-csv` *(local-only / gated on auth)* | Executes `replay_csv_through_ingestion_pipeline` + transactional persistence, enforces `batch_size` & server-side path allowlist (no arbitrary filesystem traversal) | `404` missing source/plant/file, `409` uniqueness conflict, `422` validation, `503` DB error |
| **Job Status Queries** | `GET /api/v1/telemetry/ingestion-jobs`, `GET /api/v1/telemetry/ingestion-jobs/{job_id}` | Inspect job status, batch progress, row counters, `source_checksum_sha256`, error summary | `404` unknown job, `503` DB error |
| **Canonical Telemetry Query** | `GET /api/v1/telemetry/samples` | Filter by `plant_id`, `meter_id`, `parameter_code`, `start_utc`, `end_utc`, `usable_only` (`default=True`), `quality_status`, paginated (`limit <= 1000`); never fabricates missing points or plant totals | `422` invalid range/naive timestamps |
| **Provenance & Quarantine Inspection** | `GET /api/v1/telemetry/observations`, `GET /api/v1/telemetry/quarantine` | Inspect observation audit lineage (`superseded_*`, `value_conflict`) and triage quarantine buckets (`open_error`, `pending_engineering_review`, `open_conflict`, `deferred_unmapped`) | `422` invalid filters |

---

## 10. Security Considerations (**VERIFIED EXISTING GAP** & **PROPOSED GUARD**)

- **Authentication / RBAC Gap (`VERIFIED EXISTING`):** No authentication, JWT/API-key verification, or role-based access control exists on any endpoint today (`backend/app/api/v1/router.py`).
- **Path Traversal Risk on CSV Replay Endpoints:** Any future HTTP replay trigger must **never** accept arbitrary server filesystem paths from unauthenticated callers; accept only registered source/configured replay dataset identifiers or CLI execution until auth + admin RBAC exist.
- **Deployment Rule:** Keep the backend bound strictly to `127.0.0.1` (`ENVIRONMENT=development`, `CORS_ORIGINS=['http://localhost:5173', 'http://127.0.0.1:5173']`) and do **not** expose any ingestion or write endpoint to corporate or plant networks until authentication, RBAC, and rate limiting are implemented.

---

## 11. Pilot Acceptance Criteria (For Future Milestone 4C Persistence Execution)

1. `Migration 0006` applies cleanly on `utility_dashboard_test` (`0005` -> `0006`) with full backup & SQLite + PostgreSQL test parity.
2. Pilot historical replay persists **`470` `normalized_telemetry_samples`** (`125` Meter `'2'`, `125` Meter `'4'`, `95` Meter `'16'`, `125` Meter `'21'`) and **`470` `'selected'` `telemetry_source_observations`** with zero CT/PT multipliers (`raw_value == normalized_value`).
3. `-0.0329` kW on Meter `'16'` is persisted verbatim (`quality_status='valid'`, `is_usable_for_official_kpi=True`), and all `94` `PowerFactorAVG` readings in `[-1, +1]` persist as valid.
4. `25` `(1, WBL_1_Coil_Feed_Line)` rows (`conflicting_meter_identity` -> `pending_engineering_review`), `25` blank-ID rows (`missing_meter_identity` -> `open_error`), `3,672` `unmapped_field` rows, and `26,167` `unmapped_meter` rows (`deferred_unmapped`) remain isolated without contaminating Meter `'16'` or error alerts.
5. Re-running the exact same CSV replay produces **`0` new canonical samples**, increments `occurrence_count`, records `duplicate_noop_count = 470` cleanly, and keeps `cumulative_register_intervals = 0` (`include_in_plant_total = False` unchanged on all 4 meters).

---

## 12. Outstanding Decisions and Blockers

1. **`flag_conflict` Canonical Slot Rule (`ASSUMPTION REQUIRING CONFIRMATION`):** Confirm whether an unresolved cross-source `value_conflict` under `dedup_policy='flag_conflict'` should (a) leave an already-valid canonical sample valid while flagging `open_conflict` in quarantine, or (b) flip the canonical slot to `quality_status='invalid'` (`is_usable_for_official_kpi=False`) until resolved. *(Recommendation: (b) under `flag_conflict` and (a) for invalid incoming challengers.)*
2. **Quarantine Granularity for Unmapped Backlog (`29,839` `deferred_unmapped` rows):** Confirm persisting all `29,839` deduplicated `quarantined_telemetry_records` rows (`reprocess_eligible=True`) vs summarized series backlog + on-demand CSV re-scan.
3. **Authentication vs CLI-First Execution (`BLOCKER` for HTTP write endpoint):** Triggering persistence via CLI script first avoids adding an unauthenticated HTTP write route while auth/RBAC is still pending.
4. **Deferred Engineering Approvals (Non-blocking for 470 pilot samples, blocking for later KPIs):** `EnergyConsumption` semantics, `MDI` definition, `Voltage` P2N vs P2P, `-0.0329` kW root cause, `kVAh` source, and Plant `2011` SLD.

---

## 13. Recommended Next Implementation Sequence (Milestone 4C — Pending Approval)

1. **Pre-Migration Backup:** Capture verified `pg_dump` backup of `utility_dashboard_test` (with `29` units, `24` parameters, `1` plant, `1` source, `4` meters, `20` meter parameters, `20` mappings).
2. **Add SQLAlchemy Models + `alembic/versions/0006_telemetry_persistence.py` + `tests/test_telemetry_persistence_models.py`:** Test offline SQL, SQLite roundtrip, and `0006` upgrade/downgrade before touching live DB.
3. **Implement Persistence Service (`backend/app/services/telemetry_persistence.py`):** Per-parameter sorted `FOR UPDATE` locking, idempotent `observation_fingerprint` & `quarantine_fingerprint`, batch atomicity, deadlock retry, and job status tracking reusing `CsvTelemetryReplayAdapter` + `process_raw_telemetry_batch`.
4. **Implement Read-Only Telemetry Query APIs (`GET /api/v1/telemetry/samples`, `/observations`, `/quarantine`, `/ingestion-jobs`):** Keep ingestion triggered via controlled CLI runner (or gated behind future auth) without exposing unauthenticated write routes.
5. **Execute & Verify Controlled Pilot Persistence (Separate Execution Milestone):** Run twice idempotently on Plant `2011` CSV and verify exact `470` canonical samples, `-0.0329` preservation, conflict isolation, and zero cumulative/plant-total calculations.

*Milestone 4B complete. Zero source code, migrations, database records, or files outside this report were modified.*
