# Milestone 4D — Telemetry Persistence Service Report

**Date:** 2026-12-22  
**Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL)  
**Alembic Revision:** `0006_telemetry_persistence` (head)  
**Git Branch / Base Commit:** `main` (`34aee95`, uncommitted working tree)

---

## 1. Preflight Findings

Verified before implementation:
- **Git state:** Branch `main`, commit `34aee95` plus uncommitted Step 4C.2B–4C.6, Milestone 2A–4C, and Plant 2011 export files (`utility_dashboard_test` untouched during preflight).
- **Alembic & DB state:** `0006_telemetry_persistence (head)`; all five persistence tables (`telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `cumulative_register_intervals`, `quarantined_telemetry_records`) exist with `0` rows; master-data counts remain `plants=1`, `telemetry_sources=1`, `meters=4`, `meter_parameters=20`, `meter_parameter_mappings=20`, `engineering_units=29`, `measurement_parameters=24`.
- **Pipeline & model alignment:**
  - Verified all 20 Plant 2011 `meter_parameters` rows have `reading_mode='instantaneous'` and `dedup_policy='latest_wins'`.
  - Because `latest_wins` is the database default, equal-priority conflict handling cannot rely only on `dedup_policy='flag_conflict'`: equal-priority differing observations must always flag conflict rather than silently overwriting canonical telemetry.
  - Pre-mapping rejects (`missing_mapping`, `malformed_timestamp`, `conflicting_mappings`, `invalid_mapping_configuration`, `series_mismatch`) route to `QuarantinedTelemetryRecord` (where `meter_id`, `meter_parameter_id`, `source_field`, and `timestamp_utc` are nullable). Post-mapping observations preserve raw provenance in `TelemetrySourceObservation` (`source_field` resolved from record metadata, `MeterParameterMapping.source_field`, or parameter fallback).

---

## 2. Files Created & Modified

### Created
- [telemetry_persistence.py (schema)](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/telemetry_persistence.py) — Pydantic v2 DTO contracts (`TelemetryJobMetadata`, `TelemetryPersistenceBatchCounts`, `TelemetryPersistenceJobResult`, `IngestionJobType`, `IngestionMode`, `IngestionJobStatus`).
- [telemetry_persistence.py (service)](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_persistence.py) — Provider-independent transactional telemetry persistence service.
- [test_telemetry_persistence_service.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_telemetry_persistence_service.py) — Focused unit/functional persistence tests plus one conditional PostgreSQL locking test.
- [milestone_4D_telemetry_persistence_service_report.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/milestone_4D_telemetry_persistence_service_report.md) — This report.

### Existing Application & Migration Files Modified
- **None.** Migration `0006`, earlier migrations `0001`–`0005`, existing pipeline/normalization services, FastAPI routers, and React frontend files were left untouched.

---

## 3. Service Architecture & Public Methods

Located in [telemetry_persistence.py (service)](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_persistence.py):

### Public Functions & Exceptions
- **Exceptions (inheriting `MasterDataServiceError` hierarchy):**
  - `TelemetryPersistenceError`
  - `TelemetryPersistenceNotFoundError` (404-mappable missing source/plant)
  - `TelemetryPersistenceValidationError` (422-mappable invariant failure)
  - `TelemetryPersistenceConflictError` (409-mappable constraint violation)
  - `TelemetryPersistenceDatabaseError` (503-mappable DB error or exhausted retries)
- **Caller-Owned Transaction Helpers (flush-only; never call `commit()` or `rollback()`):**
  - `create_ingestion_job(db, *, metadata) -> TelemetryIngestionJob`
  - `lock_meter_parameters_for_update(db, meter_parameter_ids) -> dict[int, MeterParameter]`
  - `persist_pipeline_batch_in_transaction(db, *, job, processing_result, quarantined_records=(), raw_records=()) -> tuple[TelemetryPersistenceBatchCounts, int]`
  - `finalize_ingestion_job(db, *, job, counts, provider_errors=(), failed_reason=None, active_quarantine_errors=0) -> TelemetryIngestionJob`
- **Transaction-Owning Entrypoints:**
  - `persist_telemetry_batch(db, *, metadata, processing_result, quarantined_records=(), raw_records=(), max_retries=3, backoff_base_seconds=0.05, sleep_fn=time.sleep) -> TelemetryPersistenceJobResult`
  - `persist_telemetry_batches(db, *, metadata, batches, ...) -> TelemetryPersistenceJobResult`
- **Concurrency Utility:**
  - `is_retryable_postgres_error(exc) -> bool` (returns `True` strictly for PostgreSQL SQLSTATE `40P01` and `40001`).

### Cumulative Register Boundary
- `cumulative_register_intervals` is **not** written or queried. No `EnergyConsumption` deltas, rollover/reset logic, `kWh`/`kVAh`, or `MDI` calculations are performed.

---

## 4. Transaction Ownership & Concurrency Design

1. **Clear Transaction Boundary Separation:**
   - Callers that already own a SQLAlchemy transaction invoke `create_ingestion_job`, `persist_pipeline_batch_in_transaction`, and `finalize_ingestion_job`; these helpers issue `db.flush()` only so caller rollbacks cleanly undo every write.
   - `persist_telemetry_batch` and `persist_telemetry_batches` create and commit the initial `'running'` job row first, then execute each batch atomically inside a commit/rollback loop.
2. **Deadlock-Safe Parameter Locking:**
   - `lock_meter_parameters_for_update` deduplicates and sorts referenced `meter_parameter_id` values ascending (`ORDER BY meter_parameters.id ASC`) before issuing `SELECT ... FOR UPDATE`.
3. **Bounded Retry Policy (`40P01` / `40001` only):**
   - Only `DBAPIError` instances wrapping PostgreSQL SQLSTATE `40P01` (`deadlock_detected`) or `40001` (`serialization_failure`) trigger rollback, bounded exponential backoff + jitter, and retry up to `max_retries`.
   - Any other database or runtime error triggers immediate `db.rollback()` (leaving zero partial observations/canonical/quarantine writes) and safely records `status='failed'` on the job record without retrying.

---

## 5. Deduplication, Supersession & Conflict-Handling Behavior

- **Observation & Quarantine Fingerprint Deduplication:**
  - Deterministic SHA-256 `observation_fingerprint` and `quarantine_fingerprint` are preloaded per batch and checked intra-batch. Matching observations/quarantine rows increment `occurrence_count`, update `last_seen_job_id` and `last_seen_at_utc`, and leave canonical `normalized_telemetry_samples` untouched.
- **Signed Preservation & No Extra Scaling:**
  - Persists pipeline `raw_value` and `normalized_value` verbatim (verified with negative active power `-0.0329` remaining `quality_status='valid'`, `is_usable_for_official_kpi=True`).
- **Priority Supersession (`new_priority != existing_priority`):**
  - Strictly higher mapping priority (lower numeric priority integer) becomes `'selected'`, promotes `normalized_telemetry_samples`, and updates the prior observation to `'superseded_by_priority'` with `superseded_by_observation_id` linked.
  - Lower mapping priority is retained in `telemetry_source_observations` with `'superseded_by_priority'` and does not overwrite canonical data or get quarantined.
  - Unusable primary candidates superseded by usable fallback (`superseded_by_fallback`) and suppressed within-batch lower-priority candidates (`suppressed_by_priority`) remain preserved in the observation ledger.
- **Equal-Priority Conflict Handling:**
  - Differing values at equal mapping priority (either across batches or within-batch `DUPLICATE_TIMESTAMP_CONFLICT`) mark both observations `'value_conflict'`, flip `normalized_telemetry_samples` to `resolution_status='conflicted'`, `is_conflicted=True`, `is_usable_for_official_kpi=False` with `'VALUE_CONFLICT'` in `validation_flags`, and record an `'open_conflict'` entry in `quarantined_telemetry_records`.
- **Valid Data Protection Against Invalid Challengers:**
  - Post-mapping invalid/missing readings (`quality_status != 'valid'`) are recorded as `'rejected_invalid'` (plus quarantined) and never overwrite an existing `'valid'` or `'conflicted'` canonical sample (`superseded_by_observation_id` links to the preserved winner).
- **Quarantine Classification:**
  - Out-of-scope `unmapped_meter` / `unmapped_field` / `missing_mapping` route to `deferred_unmapped`; `conflicting_meter_identity` / `conflicting_mappings` / `ambiguous_series_mapping` route to `pending_engineering_review`; malformed/invalid inputs route to `open`.

---

## 6. Tests & Exact Verification Results

Executed focused tests (not the broad 16-module suite):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_persistence_service.py tests/test_telemetry_persistence_models.py tests/test_database.py -v
```

- **Total Result:** **22 passed, 1 skipped, 0 failed** (`3.69s`)
  - `tests/test_telemetry_persistence_service.py`: **9 passed, 1 skipped**:
    1. `test_job_lifecycle_valid_signed_persistence_and_no_cumulative_writes` — PASSED
    2. `test_job_creation_rejects_unknown_source_or_plant` — PASSED
    3. `test_quarantine_persistence_deduplication_and_partial_error_job_status` — PASSED
    4. `test_valid_supersession_higher_and_lower_priority` — PASSED
    5. `test_equal_priority_conflict_handling_excludes_from_kpi` — PASSED (covers both cross-batch equal-priority conflict and intra-batch `flag_conflict`)
    6. `test_invalid_observation_never_replaces_valid_canonical_sample` — PASSED
    7. `test_transaction_rollback_and_sorted_parameter_locking_order` — PASSED
    8. `test_bounded_retry_on_postgres_deadlock_and_no_retry_on_other_errors` — PASSED (covers `40P01` recovery, `40001` retry exhaustion, and `08006` zero-retry failure)
    9. `test_idempotent_multi_batch_and_repeated_submission` — PASSED
    10. `test_postgresql_for_update_locking_sql_when_configured` — **SKIPPED** (`TEST_POSTGRES_URL` not set so `utility_dashboard_test` remains unmutated)
  - `tests/test_telemetry_persistence_models.py`: **2 passed**
  - `tests/test_database.py`: **11 passed**

---

## 7. PostgreSQL Guarantees & Limitations

- **SQLite vs. PostgreSQL:** The 9 passing service tests ran on SQLite in-memory with `PRAGMA foreign_keys=ON`. SQLite ignores `SELECT ... FOR UPDATE` and does not simulate real multi-session lock contention or `40P01`/`40001` errors; bounded retry behavior was verified using injected SQLSTATE exceptions (`40P01`, `40001`, `08006`), while live multi-session PostgreSQL `FOR UPDATE` locking remains unexecuted until tested against an isolated PostgreSQL test database (`TEST_POSTGRES_URL`).
- **Observed Schema Notes (Non-Blocking for Milestone 4D):**
  1. `telemetry_source_observations` stores raw provenance, `resolution_status`, and `resolution_reason`, while normalized decimal values, `quality_status`, and `validation_flags` live on `normalized_telemetry_samples` (`migration 0006`). For equal-priority conflicts, both observations remain in the ledger and the canonical slot holds `is_conflicted=True` + `'VALUE_CONFLICT'`, while the quarantined conflict record captures the challenger's diagnostic context.
  2. `telemetry_source_observations.source_field` is `NOT NULL`; for any synthetic test mapping lacking `source_field`, the service falls back to `mp.parameter_code` after series/mapping checks.

---

## 8. Database Revision & Row Counts (`utility_dashboard_test`)

Verified read-only before and after Milestone 4D implementation:

| Table | Before 4D | After 4D | Change |
|---|---:|---:|---:|
| `alembic_version` | 1 (`0006_telemetry_persistence`) | 1 (`0006_telemetry_persistence`) | 0 |
| `engineering_units` | 29 | 29 | 0 |
| `measurement_parameters` | 24 | 24 | 0 |
| `plants` | 1 | 1 | 0 |
| `telemetry_sources` | 1 | 1 | 0 |
| `meters` | 4 | 4 | 0 |
| `meter_parameters` | 20 | 20 | 0 |
| `meter_parameter_mappings` | 20 | 20 | 0 |
| `telemetry_ingestion_jobs` | 0 | 0 | 0 |
| `telemetry_source_observations` | 0 | 0 | 0 |
| `normalized_telemetry_samples` | 0 | 0 | 0 |
| `cumulative_register_intervals` | 0 | 0 | 0 |
| `quarantined_telemetry_records` | 0 | 0 | 0 |

---

## 9. Git Status Summary

No changes were committed or pushed (`git branch --show-current` = `main`):
- **Milestone 4D untracked files (`??`):**
  - `backend/app/schemas/telemetry_persistence.py`
  - `backend/app/services/telemetry_persistence.py`
  - `backend/tests/test_telemetry_persistence_service.py`
  - `docs/milestone_4D_telemetry_persistence_service_report.md`
- Earlier Milestone 4C (`0006`, models, tests) and prior uncommitted Step 4C/Milestone 2A–4C artifacts remain untouched in the working tree.

*Milestone 4D complete. Stopped awaiting explicit review and approval before Milestone 4E.*
