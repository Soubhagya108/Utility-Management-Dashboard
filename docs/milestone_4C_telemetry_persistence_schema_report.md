# Milestone 4C — Telemetry Persistence Schema & Migration Report

**Date:** 2026-12-22  
**Target Database:** `utility_dashboard_test` (`localhost:5432`)  
**Migration Scope:** Alembic `0005_meter_registry` -> `0006_telemetry_persistence` (schema & models only; no telemetry ingestion executed)  
**Git Branch / HEAD:** `main` (`34aee95`, uncommitted working tree)

---

## 1. Preflight & Backup Verification

| Check | Result |
|---|---|
| Target PostgreSQL database | `utility_dashboard_test` |
| Starting Alembic revision | `0005_meter_registry` |
| Target Alembic head | `0006_telemetry_persistence` |
| Active `pytest` processes | None running |
| Pre-migration backup path | `C:\Users\soubhagya.vashistha\Documents\PROJECTS\db_backups\utility_management_dashboard\utility_dashboard_test_pre_0006_20261222.dump` |
| Backup file size | `60,009` bytes (`2026-12-22 16:04:16`) |
| `pg_restore --list` verification | Readable archive (`108` non-comment TOC entries verified with `pg_restore` 19) |
| Database role `CREATE DATABASE` privilege | `rolcreatedb = False` (`utility_app`), preventing disposable PostgreSQL test DB creation |

---

## 2. Files Created & Modified in Milestone 4C

### Created
- [telemetry_persistence.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/telemetry_persistence.py) — Five SQLAlchemy ORM models plus deterministic SHA-256 fingerprint helpers `compute_observation_fingerprint` and `compute_quarantine_fingerprint`.
- [0006_create_telemetry_persistence.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0006_create_telemetry_persistence.py) — Strictly additive Alembic migration (`down_revision = "0005_meter_registry"`, `revision = "0006_telemetry_persistence"`) with complete `downgrade()` dropping only the five new tables and their indexes.
- [test_telemetry_persistence_models.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_telemetry_persistence_models.py) — Unit tests covering fingerprint determinism, canonical conflict check constraints, quarantine nullability, cumulative delta non-negativity, and `ON DELETE RESTRICT` integrity.
- [milestone_4C_telemetry_persistence_schema_report.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/milestone_4C_telemetry_persistence_schema_report.md) — This report.

### Modified
- [__init__.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/__init__.py) — Exports `TelemetryIngestionJob`, `TelemetrySourceObservation`, `NormalizedTelemetrySample`, `CumulativeRegisterInterval`, and `QuarantinedTelemetryRecord`.
- [env.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/env.py) — Imports all five persistence models for Alembic `Base.metadata` discovery.
- [test_database.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_database.py) — Adds `test_telemetry_persistence_migration_offline_sql_and_sqlite_roundtrip`.

---

## 3. Migration Execution & PostgreSQL Schema Verification

### Migration Command
Executed against `utility_dashboard_test`:
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```
- Exit code: `0`
- Post-migration `alembic current`: `0006_telemetry_persistence (head)`

### Verified Tables, Constraints, Foreign Keys & Indexes

All 5 tables exist in PostgreSQL with **0 rows** and all foreign keys enforced with `ON DELETE RESTRICT`:

1. **`telemetry_ingestion_jobs`** (PK: `id`, rows: `0`)
   - **FKs (`RESTRICT`):** `plant_id -> plants.plant_id`, `source_id -> telemetry_sources.source_id`
   - **Check constraints (`11`):** `job_type_supported`, `ingestion_mode_supported`, `status_supported`, `window_ordered`, plus non-negative count guards (`total_scanned`, `accepted`, `rejected`, `quarantined`, `duplicate`, `superseded`, `conflict`)
   - **Indexes (`3`):** `ix_tij_plant_id`, `ix_tij_source_started`, `ix_tij_status`

2. **`telemetry_source_observations`** (PK: `id`, rows: `0`)
   - **FKs (`RESTRICT`):** `ingestion_job_id`, `last_seen_job_id -> telemetry_ingestion_jobs.id`, `mapping_id -> meter_parameter_mappings.id`, `meter_id -> meters.meter_id`, `meter_parameter_id -> meter_parameters.id`, `source_id -> telemetry_sources.source_id`, `superseded_by_observation_id -> telemetry_source_observations.id`
   - **Unique constraint:** `uq_tso_observation_fingerprint` on `("observation_fingerprint",)`
   - **Check constraints (`7`):** `source_field_nonempty`, `fingerprint_len_64`, `mapping_priority_positive`, `timestamp_convention_supported`, `source_timestamp_tz_nonempty`, `resolution_status_supported`, `occurrence_count_positive`
   - **Indexes:** `ix_tso_ingestion_job_id`, `ix_tso_meter_param_timestamp`, `ix_tso_meter_timestamp`, `ix_tso_resolution_status`, `ix_tso_source_timestamp`, plus unique index `uq_tso_observation_fingerprint`

3. **`normalized_telemetry_samples`** (PK: `id`, rows: `0`)
   - **FKs (`RESTRICT`):** `last_job_id -> telemetry_ingestion_jobs.id`, `mapping_id -> meter_parameter_mappings.id`, `meter_parameter_id -> meter_parameters.id`, `raw_unit_code -> engineering_units.unit_code`, `target_unit_code -> engineering_units.unit_code`, `source_id -> telemetry_sources.source_id`, `winning_observation_id -> telemetry_source_observations.id`
   - **Unique constraint:** `uq_nts_meter_parameter_timestamp` on `("meter_parameter_id", "timestamp_utc")`
   - **Check constraints (`3`):** `quality_status_supported`, `resolution_status_supported`, `ck_normalized_telemetry_samples_kpi_usable_requires_val_db30` (PostgreSQL truncated identifier for `ck_normalized_telemetry_samples_kpi_usable_requires_valid_unconflicted`, enforcing `NOT is_usable_for_official_kpi OR (quality_status = 'valid' AND NOT is_conflicted AND normalized_value IS NOT NULL)`)
   - **Indexes:** `ix_nts_last_job_id`, `ix_nts_param_kpi_timestamp`, `ix_nts_source_timestamp`, plus unique index `uq_nts_meter_parameter_timestamp`

4. **`cumulative_register_intervals`** (PK: `id`, rows: `0`)
   - **FKs (`RESTRICT`):** `current_observation_id -> telemetry_source_observations.id`, `previous_observation_id -> telemetry_source_observations.id`, `current_sample_id -> normalized_telemetry_samples.id`, `previous_sample_id -> normalized_telemetry_samples.id`, `ingestion_job_id -> telemetry_ingestion_jobs.id`, `meter_parameter_id -> meter_parameters.id`, `unit_code -> engineering_units.unit_code`
   - **Unique constraint:** `uq_cri_meter_param_interval_end` on `("meter_parameter_id", "interval_end_utc")`
   - **Check constraints (`5`):** `calculation_status_supported`, `consumption_delta_nonnegative`, `diagnostic_code_nonempty`, `interval_ordered`, `reason_nonempty`
   - **Indexes:** `ix_cri_ingestion_job_id`, `ix_cri_meter_param_interval`, plus unique index `uq_cri_meter_param_interval_end`

5. **`quarantined_telemetry_records`** (PK: `id`, rows: `0`)
   - **FKs (`RESTRICT`):** `ingestion_job_id`, `last_seen_job_id -> telemetry_ingestion_jobs.id`, `meter_id -> meters.meter_id`, `meter_parameter_id -> meter_parameters.id`, `observation_id -> telemetry_source_observations.id`, `source_id -> telemetry_sources.source_id`
   - **Unique constraint:** `uq_qtr_quarantine_fingerprint` on `("quarantine_fingerprint",)`
   - **Check constraints (`5`):** `diagnostic_detail_nonempty`, `fingerprint_len_64`, `occurrence_count_positive`, `reason_code_nonempty`, `resolution_status_supported`
   - **Indexes:** `ix_qtr_ingestion_job_id`, `ix_qtr_meter_timestamp`, `ix_qtr_source_timestamp`, `ix_qtr_status_reason`, plus unique index `uq_qtr_quarantine_fingerprint`

---

## 4. Pre- vs. Post-Migration Row Counts (`utility_dashboard_test`)

| Table | Before `0006` | After `0006` | Change |
|---|---:|---:|---:|
| `alembic_version` | 1 | 1 | 0 (revision `0006_telemetry_persistence`) |
| `engineering_units` | 29 | 29 | 0 |
| `measurement_parameters` | 24 | 24 | 0 |
| `plants` | 1 | 1 | 0 |
| `areas` | 0 | 0 | 0 |
| `equipment` | 0 | 0 | 0 |
| `telemetry_sources` | 1 | 1 | 0 |
| `meters` | 4 | 4 | 0 |
| `meter_equipment_links` | 0 | 0 | 0 |
| `meter_parameters` | 20 | 20 | 0 |
| `meter_parameter_mappings` | 20 | 20 | 0 |
| `electricity_measurements` | 1 | 1 | 0 |
| `electricity_readings` | 0 | 0 | 0 |
| `telemetry_ingestion_jobs` | — | 0 | Created empty |
| `telemetry_source_observations` | — | 0 | Created empty |
| `normalized_telemetry_samples` | — | 0 | Created empty |
| `cumulative_register_intervals` | — | 0 | Created empty |
| `quarantined_telemetry_records` | — | 0 | Created empty |

---

## 5. Automated Verification Results

Executed after migration `0006` was applied:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_database.py tests/test_telemetry_persistence_models.py -v
```
- **Result:** **13 passed, 0 failed, 0 skipped** (`2.76s`).
  - `tests/test_database.py`: `11` passed (including `test_telemetry_persistence_migration_offline_sql_and_sqlite_roundtrip` covering `0006` offline SQL and SQLite `upgrade`/`downgrade` roundtrip).
  - `tests/test_telemetry_persistence_models.py`: `2` passed (`test_deterministic_fingerprints`, `test_observation_canonical_conflict_quarantine_and_restrict_fks`).
- **Scope note:** A broader 16-module telemetry regression run was halted prior to migration after stalling past 56 dots and was intentionally not relaunched in this milestone; no live PostgreSQL `downgrade()` test was run on `utility_dashboard_test`.

---

## 6. Git Working Tree Status

No changes were committed or pushed. Current working tree status (`git status --short`):
- **Milestone 4C modified tracked files (` M`):** `backend/alembic/env.py`, `backend/app/models/__init__.py`, `backend/tests/test_database.py`
- **Milestone 4C new untracked files (`??`):** `backend/alembic/versions/0006_create_telemetry_persistence.py`, `backend/app/models/telemetry_persistence.py`, `backend/tests/test_telemetry_persistence_models.py`, `docs/milestone_4C_telemetry_persistence_schema_report.md`
- **Pre-existing uncommitted/untracked files from earlier milestones remain untouched** (`Step 4C.2B`, `Step 4C.3`–`4C.6`, `Milestone 2A`–`4B` docs, `docs/phase-0-stabilization-report.md`, and the Plant 2011 raw export folder).
