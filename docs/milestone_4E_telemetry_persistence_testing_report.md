# Milestone 4E — Telemetry Persistence Testing & Validation Report

**Date:** 2026-12-22  
**Development Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL)  
**Alembic Revision:** `0006_telemetry_persistence` (head)  
**Git Branch / Base Commit:** `main` (`34aee95`, uncommitted working tree)  
**Overall Milestone Status:** **Stages 1, 2, and 4 PASSED; Stage 3 (Dedicated PostgreSQL Integration Tests) BLOCKED on missing `CREATEDB` privilege**

---

## 1. Preflight Findings

Verified prior to running staged tests:
- **Git branch & working tree:** `main`, commit `34aee95` plus uncommitted Milestone 2A–4D and Step 4C files.
- **Alembic revision:** `0006_telemetry_persistence (head)` on `utility_dashboard_test`.
- **Configured database URLs (passwords redacted):**
  - `backend/.env` -> `DATABASE_URL=postgresql+psycopg://utility_app:***@localhost:5432/utility_dashboard_test`
  - `TEST_POSTGRES_URL` -> Not configured in `backend/.env` or environment.
- **PostgreSQL cluster databases & role privileges:**
  - Non-template databases: `['postgres', 'utility_dashboard', 'utility_dashboard_test']` (`utility_dashboard_telemetry_test` does **not** exist).
  - Connected role `utility_app`: `rolsuper = False`, `rolcreatedb = False`, `rolcreaterole = False`.

---

## 2. Dedicated PostgreSQL Test Database Status (Blocker)

Per Section 4 of Milestone 4E:
- `utility_dashboard_test` was **not** modified, dropped, or used for destructive integration tests.
- `utility_dashboard` was **not** altered or assumed empty.
- Creating the dedicated test database `utility_dashboard_telemetry_test` is **blocked** because the configured role `utility_app` has `rolcreatedb = False` (`CREATEDB` privilege unavailable) and no superuser password or role-modification approval was granted.

### Required DBA / Superuser Action to Unblock Stage 3
Run as a PostgreSQL superuser (e.g., `postgres`) locally on `localhost:5432`:
```sql
CREATE DATABASE utility_dashboard_telemetry_test OWNER utility_app;
```
Once `utility_dashboard_telemetry_test` exists, apply Alembic `0001`–`0006` against it (`alembic upgrade head` with its own connection URL) and run the PostgreSQL integration suite with `TEST_POSTGRES_URL` set exclusively for the test process.

---

## 3. Staged Test Commands Executed & Exact Results

| Stage | Command (run in `backend/`) | Passed | Failed | Skipped | Duration |
|---|---|---:|---:|---:|---:|
| **Stage 1 (Models & Migrations)** | `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_persistence_models.py tests/test_database.py -v` | 13 | 0 | 0 | 2.77s |
| **Stage 2 (Persistence Service SQLite)** | `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_persistence_service.py -v` | 9 | 0 | 1 | 0.83s |
| **Stage 3 (Dedicated PostgreSQL)** | *Blocked — `utility_dashboard_telemetry_test` cannot be created (`rolcreatedb = False`)* | 0 | 0 | 0 | — |
| **Stage 4a (Normalization)** | `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_normalization.py -v` | 7 | 0 | 0 | 0.14s |
| **Stage 4b (Mapping Resolver)** | `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_mapping_resolver.py -v` | 9 | 0 | 0 | 0.71s |
| **Stage 4c (Ingestion Pipeline)** | `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_ingestion_pipeline.py -v` | 7 | 0 | 0 | 0.54s |
| **Observed Total (Stages 1, 2, 4)** | **5 test invocations** | **45** | **0** | **1** | **4.99s** |

### Skipped Test Detail
- `tests/test_telemetry_persistence_service.py::test_postgresql_for_update_locking_sql_when_configured` — **SKIPPED** (`TEST_POSTGRES_URL` unset). **Not counted as passed.**

---

## 4. Functional Coverage Verified (SQLite + Unit Tests)

Verified across Stages 1, 2, and 4:
- **Ingestion job lifecycle:** Creation, `running -> completed`, `completed_with_errors`, `failed` recording, unknown `source_id` / `plant_id` rejection (`TelemetryPersistenceNotFoundError`), accurate counts and UTC completion timestamps.
- **Observation persistence:** Immutable raw observation insertion, exact signed `raw_value` (`-0.0329`) and `raw_value_text` preservation, `source_tags` lineage, deterministic 64-char SHA-256 `observation_fingerprint`, and idempotent duplicate `occurrence_count` + `last_seen_job_id` updates.
- **Normalized sample persistence:** Canonical creation linked via `winning_observation_id`, unique `(meter_parameter_id, timestamp_utc)`, signed active-power preservation with `is_usable_for_official_kpi=True`, and zero writes to `cumulative_register_intervals`.
- **Quarantine handling:** Pre-mapping rejects and `CsvQuarantinedRecord` rows persisted with reason codes (`conflicting_meter_identity`, `malformed_timestamp`, `no_mapping_found`, `value_conflict`), deterministic `quarantine_fingerprint`, and duplicate `occurrence_count` increments.
- **Supersession & conflict handling:** Bi-directional priority supersession (`1` over `2`, `2` preserved as `superseded_by_priority`), cross-batch and intra-batch equal-priority conflicts marking both observations `'value_conflict'` and canonical rows `is_conflicted=True, is_usable_for_official_kpi=False` (`'VALUE_CONFLICT'`), and invalid observations (`quality_status != 'valid'`) blocked from overwriting valid canonical rows.
- **Transaction rollback & mocked PG SQLSTATE retry logic:** Caller-owned transaction rollback leaves `0` rows; simulated mid-transaction error rolls back observations/samples cleanly and marks the job `'failed'`; mocked `OperationalError` with `SQLSTATE='40P01'` retries and recovers; mocked `40001` exhausts retries and raises `TelemetryPersistenceDatabaseError`; mocked `08006` does not retry; `lock_meter_parameters_for_update` emits `ORDER BY meter_parameters.id ASC`.

---

## 5. PostgreSQL-Specific Tests & Concurrency Findings

- **NOT YET EXECUTED ON LIVE POSTGRESQL:** Because `utility_dashboard_telemetry_test` could not be created (`rolcreatedb = False`), the following PostgreSQL-specific checks remain **unverified against live PostgreSQL** and are **not claimed as passed**:
  1. Live PostgreSQL `SELECT ... FOR UPDATE` execution and sorted row lock ordering across concurrent sessions.
  2. Real concurrent submissions (`threading` / multi-session) for the same `(meter_parameter_id, timestamp_utc)` and identical `observation_fingerprint` against live PostgreSQL.
  3. Live PostgreSQL deadlock (`40P01`) / `SERIALIZABLE` serialization conflict (`40001`) reproduction and end-to-end rollback verification on PostgreSQL (currently verified only via mocked SQLSTATE exceptions on SQLite).

---

## 6. Defects Discovered & Code Fixes Made

- **Defects discovered in this milestone:** None (`0` failures across all 45 executed unit/SQLite/regression cases; `0` source files modified during Milestone 4E).

---

## 7. Development Database Verification (`utility_dashboard_test`)

| Table | Before 4E | After 4E | Change |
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

## 8. Git Status & Remaining Limitations

- **Git status:** Clean relative to Milestone 4D except the addition of this untracked report (`docs/milestone_4E_telemetry_persistence_testing_report.md`). Zero code, migrations, mappings, or Plant 2011 data files were modified, committed, or pushed.
- **Remaining limitation / blocker:** Stage 3 dedicated PostgreSQL integration & multi-session concurrency verification cannot run until a PostgreSQL administrator creates `utility_dashboard_telemetry_test` owned by `utility_app` (or grants `CREATEDB` / provides an isolated test database URL).

*Stopped at Stage 3 blocker as instructed. Awaiting DBA database creation / approval before proceeding.*
