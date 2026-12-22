# MILESTONE 2A — DATABASE & MIGRATION PREFLIGHT
**Read-Only Inspection and Implementation Readiness Assessment**

- **Report Date:** `2026-12-22`
- **Project:** Utility Management Dashboard (Industrial Utility & Energy Management System)
- **Scope:** Database preflight, Alembic migration chain verification, ORM/schema compatibility, telemetry contract alignment, and security/backup readiness.
- **Compliance Confirmation:** Strictly read-only inspection. Zero edits were made to application source code, database schemas, PostgreSQL records, Alembic versions, dependencies, Git state, or datasets; no live InfluxDB connection was attempted.

---

### Status Legend

| Label | Meaning |
|---|---|
| **VERIFIED** | Directly confirmed from repository files, read-only database queries, or test collection in this session |
| **NOT VERIFIED** | Cannot be established from currently available workspace/database evidence |
| **BLOCKED** | Requires an external action, operator/engineering confirmation, or prerequisite approval before proceeding |
| **RECOMMENDATION** | Technical recommendation proposed for review; not yet an approved implementation decision |

---

## 1. Executive Summary

- **Database State (**VERIFIED**):** The currently configured backend connects via `postgresql+psycopg` to PostgreSQL `19.0` at `localhost:5432`, database `utility_dashboard_test`, with `ENVIRONMENT=development`. The database currently sits at Alembic revision `0002_electricity_measurements` with three tables (`alembic_version`, `electricity_measurements` = `1` row, `electricity_readings` = `0` rows). Local SQLite database files do not exist in the workspace (`db files: []`); SQLite is used only ephemerally in `pytest`.
- **Migration Chain (**VERIFIED**):** `alembic heads` resolves cleanly to a single linear head `0005_meter_registry`. Three additive migrations (`0003_master_data_core`, `0004_equipment_registry`, `0005_meter_registry`) are pending relative to `utility_dashboard_test`. None alter or drop `electricity_readings` or `electricity_measurements`. Read-only `tests/test_database.py` passes (`10 passed`), validating offline SQL generation and SQLite roundtrips.
- **Telemetry Source & Schema Compatibility (**VERIFIED**):** `TelemetrySource` uses string primary key `source_id VARCHAR(100)` (not an integer or UUID). Future telemetry tables (`telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, `telemetry_ingestion_jobs`) must reference `telemetry_sources.source_id`. Furthermore, `quarantined_telemetry_records.meter_id` and `meter_parameter_id` **must remain nullable** because rejected/unmapped/identity-conflict records cannot always resolve to a master-data meter or parameter.
- **Cumulative Interval Naming (**VERIFIED** / **RECOMMENDATION**):** Existing service contracts (`CumulativeIntervalConsumption` and `MeterIntervalContribution`) already standardize on `interval_start_utc` and `interval_end_utc`. All future DDL and repository schemas should standardize on `interval_start_utc` / `interval_end_utc` and retire `period_start_utc` / `period_end_utc`.
- **Backup & Security Blockers (**BLOCKED** / **VERIFIED**):** No backup or restorable PostgreSQL snapshot was found (**NOT VERIFIED** -> **BLOCKED** pending verified `pg_dump` before upgrades). All backend REST endpoints currently lack authentication and RBAC (**VERIFIED**); therefore, the backend must remain strictly localhost/development-only until access controls are added.

---

## 2. Verified Database Environment

| Check Item | Finding | Status | Evidence |
|---|---|---|---|
| **Engine & Driver** | PostgreSQL via `postgresql+psycopg` (`psycopg` v3) | **VERIFIED** | `get_database_url()` in [session.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/database/session.py) requires `drivername == "postgresql+psycopg"` |
| **Host & Port** | `localhost:5432` | **VERIFIED** | Parsed from `DATABASE_URL` via `get_database_url()`; direct read-only connection succeeded |
| **Database Name & Version** | `utility_dashboard_test` on `PostgreSQL 19.0 on x86_64-windows` (`is_superuser = off`) | **VERIFIED** | Direct read-only query (`SELECT version()`, `current_setting('is_superuser')`) |
| **PostgreSQL vs SQLite** | Configured target is PostgreSQL; zero `.db` files in workspace | **VERIFIED** | Recursive `.db` check returned `[]`; SQLite is used only in `pytest` fixtures |
| **Environment Classification** | Configured as `ENVIRONMENT=development` (`APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `CORS_ORIGINS`, `DATABASE_URL` present in `backend/.env`); `1` test row in `electricity_measurements` | **VERIFIED** / **NOT VERIFIED** | Settings confirm `development` and `utility_dashboard_test`; whether another staging/production database exists outside `.env` is **NOT VERIFIED** |
| **Current Alembic Revision (Live DB)** | `0002_electricity_measurements` | **VERIFIED** | `SELECT version_num FROM alembic_version` |
| **Current Live Tables & Counts** | `alembic_version` (`1` row), `electricity_measurements` (`1` row), `electricity_readings` (`0` rows) | **VERIFIED** | SQLAlchemy inspector + `COUNT(*)` read-only queries |
| **Backup / Snapshot Confirmation** | No `.sql`, `.dump`, `.bak`, or `.backup` snapshot exists in `backend/app`, `backend/scripts`, `backend/alembic`, or `docs`; external snapshots cannot be verified | **NOT VERIFIED** (**BLOCKED**) | Workspace search + manual backup prerequisite before migration |

*Credential Protection:* Password and connection string secrets in `backend/.env` were neither printed nor persisted anywhere in inspection outputs or this report.

---

## 3. Current and Expected Alembic Revisions

| Attribute | Value | Status | Reference |
|---|---|---|---|
| **Alembic Config** | `script_location = %(here)s/alembic`, `prepend_sys_path = .`, `sqlalchemy.url = postgresql+psycopg://` (overridden at runtime by `get_database_url()`) | **VERIFIED** | [alembic.ini](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic.ini) |
| **Env Model Registration** | Imports all 12 ORM models (`Area`, `ElectricityMeasurement`, `ElectricityReading`, `EngineeringUnit`, `Equipment`, `MeasurementParameter`, `Meter`, `MeterEquipmentLink`, `MeterParameter`, `MeterParameterMapping`, `Plant`, `TelemetrySource`) with `compare_type=True` | **VERIFIED** | [env.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/env.py) |
| **Linear Dependency Chain** | `<base>` -> `0001_electricity_readings` -> `0002_electricity_measurements` -> `0003_master_data_core` -> `0004_equipment_registry` -> `0005_meter_registry (head)` | **VERIFIED** | `alembic history` & `alembic heads` |
| **Multiple Heads / Broken Links** | None (`1` head: `0005_meter_registry`) | **VERIFIED** | `alembic heads` |
| **Connected DB Current Revision** | `0002_electricity_measurements` (`3` pending upgrades: `0003`, `0004`, `0005`) | **VERIFIED** | `alembic_version` table |
| **Migration Automated Tests** | `tests/test_database.py`: `10 passed` (covers offline SQL masking + SQLite roundtrip for `0002`–`0005`) | **VERIFIED** | Executed `pytest tests/test_database.py -v` (`220` total backend tests collected) |

---

## 4. Migration-by-Migration Assessment (`0001`–`0005`)

| Migration ID | Purpose | Tables | Important Columns | Constraints & Indexes | Dependencies | Risk |
|---|---|---|---|---|---|---|
| `0001_electricity_readings` ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0001_create_electricity_readings.py)) | Legacy simple meter reading log (**VERIFIED**) | Creates `electricity_readings` | `id` (PK Int), `meter_id` (`String(100)`), `voltage` (`10,3`), `current` (`10,3`), `power_kw` (`12,4`), `frequency` (`7,3`), `power_factor` (`5,4`), `created_at` | Checks: non-empty `meter_id`, `voltage>=0`, `current>=0`, `power_kw>=0`, `frequency>=0`, `power_factor` in `[0,1]`; Indexes: `(created_at)`, `(meter_id, created_at)` | `down_revision = None` (Already applied) | Legacy schema (`power_factor >= 0`, `power_kw >= 0` incompatible with signed telemetry; leave untouched) |
| `0002_electricity_measurements` ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0002_create_electricity_measurements.py)) | Scope-aware electricity measurements table (**VERIFIED**) | Creates `electricity_measurements` | `id` (PK Int), `plant_id`/`equipment_id`/`meter_id` (`String(100)` nullable), `scope` (`String(16)`), `parameter`, `value` (`24,8`), `unit`, `timestamp` (tz), `quality_status`, `last_communication_at`, `source`, `created_at` | Checks: `scope IN ('plant','equipment','meter')`, scope identifier exclusivity, `quality_status IN ('valid','stale','missing','invalid','offline')`, PG finite check on `value`; Indexes: `(meter_id, timestamp)`, `(plant_id, timestamp)` | `0001_electricity_readings` (Already applied; holds `1` test row) | Leave untouched for backward compatibility |
| `0003_master_data_core` ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0003_create_master_data_core.py)) | Reference catalogs, plants, and hierarchical areas (**VERIFIED**) | Creates `engineering_units`, `measurement_parameters`, `plants`, `areas` | `engineering_units.unit_code` (`String(32)` PK); `measurement_parameters.parameter_code` (`String(100)` PK), `min_valid_value`/`max_valid_value` (`24,8` nullable); `plants.plant_id` (`String(100)` PK), `timezone` (`'Asia/Kolkata'`); `areas.area_id` (`String(100)` PK), `parent_area_id` | FKs (`ON DELETE RESTRICT`): `default_unit_code -> engineering_units.unit_code`, `areas.plant_id -> plants.plant_id`, `areas.parent_area_id -> areas.area_id`; Partial unique indexes: `uq_areas_plant_root_name` (`parent_area_id IS NULL`), `uq_areas_plant_parent_name` (`parent_area_id IS NOT NULL`); bounds & enum checks | `0002_electricity_measurements` (**Pending**) | **Low** (strictly additive DDL; zero changes to `0001`/`0002` tables). Note: downgrade drops populated catalog/plant rows |
| `0004_equipment_registry` ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0004_create_equipment_registry.py)) | Industrial asset/equipment registry (**VERIFIED**) | Creates `equipment` | `equipment_id` (`String(100)` PK), `equipment_code` (`String(32)` nullable), `equipment_name`, `plant_id`, `area_id` (nullable), `equipment_type` (`String(64)`), `utility_domain`, `rated_capacity_value` (`18,4`), `rated_capacity_unit` (`String(32)`) | FKs (`ON DELETE RESTRICT`): `plant_id -> plants.plant_id`, `area_id -> areas.area_id`, `rated_capacity_unit -> engineering_units.unit_code`; `UQ (plant_id, equipment_code)`; capacity value/unit pairing & `> 0` checks; `6` indexes | `0003_master_data_core` (**Pending**) | **Low** (strictly additive DDL). Relies on `0003` tables |
| `0005_meter_registry` ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/alembic/versions/0005_create_meter_registry.py)) | Telemetry sources, meter registry, equipment links, meter parameter contracts, and schema-flexible mappings (**VERIFIED**) | Creates `telemetry_sources`, `meters`, `meter_equipment_links`, `meter_parameters`, `meter_parameter_mappings` | `telemetry_sources.source_id` (`String(100)` PK); `meters.meter_id` (`String(100)` PK), `parent_meter_id`, `include_in_plant_total`, `meter_role`, `scope_type`; `meter_parameters.id` (`Integer` PK), `reading_mode`, `reset_policy`, `dedup_policy`, `register_max_value`, `rollover_threshold_ratio`; `meter_parameter_mappings.id` (`Integer` PK), `source_id`, `priority`, `effective_from`/`to`, `conversion_factor`/`offset`, `mapping_status` | All FKs `ON DELETE RESTRICT`; `meters` guards (`utility_type <> 'production'`, `plant_scope_no_area`, `plant_total_scope_guard`, `no_self_parent`); `meter_parameters` `UQ (meter_id, parameter_code)` & threshold order checks; `meter_parameter_mappings` partial unique `uq_mpm_active_open_end` (`is_active IS true AND effective_to IS NULL`) | `0004_equipment_registry` (**Pending**) | **Low** on schema upgrade (strictly additive DDL). **Medium** operational risk if run without backup or against wrong target DB |

**Sequence Assessment (**VERIFIED**):** Migrations `0003` -> `0004` -> `0005` form an intact, additive chain and can be applied cleanly in sequence **once target database identity is confirmed and a verified PostgreSQL backup exists**.

---

## 5. ORM and Schema Compatibility Findings

### A. Telemetry Source Identity (**VERIFIED**)
- `TelemetrySource` ([telemetry_source.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/telemetry_source.py)) defines its primary key as **`source_id: Mapped[str] = mapped_column(String(100), primary_key=True)`** (natural string identifier, **not** an `Integer` or `UUID`).
- `MeterParameterMapping` ([meter.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/meter.py)) already references `ForeignKey("telemetry_sources.source_id", ondelete="RESTRICT")` via `source_id: String(100)`.
- `ProviderRawTelemetryRecord.source_id`, `TelemetryBatchRequest.source_id`, `NormalizedTelemetrySample.source_id`, `RecordProcessingOutcome.source_id`, and `TelemetryHealthEvaluation.source_id` all use `source_id: str` (`min_length=1, max_length=100`).
- **Design rule (**RECOMMENDATION**):** Do **not** introduce a surrogate `telemetry_source_id INTEGER` or `telemetry_sources.id`. Any future `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, or `telemetry_ingestion_jobs` column referencing a source **must** be `source_id VARCHAR(100) REFERENCES telemetry_sources(source_id) ON DELETE RESTRICT`.

### B. Cumulative Register Intervals & Naming Reconciliation (**VERIFIED**)
Existing cumulative contracts in [cumulative_consumption.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/cumulative_consumption.py) and `compute_cumulative_consumption()` in [cumulative_register.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/cumulative_register.py) use these exact field names:

| Concept | Exact Existing DTO / Service Field Name | Type & Semantics (**VERIFIED**) |
|---|---|---|
| Interval start timestamp | `interval_start_utc` | `datetime \| None` (UTC-aware; `None` only when `calculation_status == "no_baseline"`) |
| Interval end timestamp | `interval_end_utc` | `datetime` (UTC-aware; invariant `interval_start_utc < interval_end_utc` when present) |
| Start reading & timestamp | `previous_value`, `previous_timestamp_utc` | `Decimal(24,8) \| None`, `datetime \| None` |
| End reading & timestamp | `current_value`, `current_timestamp_utc` | `Decimal(24,8) \| None`, `datetime` |
| Calculated consumption | `consumption_delta` | `Decimal(24,8) \| None` (`>= 0`) |
| Related meter parameter | `meter_parameter_id` (+ `meter_id`, `parameter_code`, `unit_code`) | `int > 0` (`FK -> meter_parameters.id`) |
| Calculation diagnostics | `calculation_status`, `diagnostic_code`, `diagnostic_flags`, `reset_applied`, `rollover_applied`, `reason` | Literal enums + JSON/text |
| Provenance | *(Not on `CumulativeIntervalConsumption` DTO directly)* | Future DB table should store `start_sample_id` / `end_sample_id` (`FK -> normalized_telemetry_samples.id`) + `ingestion_job_id` so source provenance chains cleanly via `winning_observation_id` |

*(Verified consistently in [hierarchy_aggregation.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/hierarchy_aggregation.py): `MeterIntervalContribution` also uses `interval_start_utc` and `interval_end_utc`.)*

### C. Telemetry Relationships and Nullability Rules (**RECOMMENDATION** / **VERIFIED** PK types)
Master-data primary keys verified in `0003`–`0005`:
- `plants.plant_id`: `String(100)` | `meters.meter_id`: `String(100)` | `telemetry_sources.source_id`: `String(100)`
- `meter_parameters.id`: `Integer` | `meter_parameter_mappings.id`: `Integer`

Expected FK relationships and mandatory nullability rules for future `0006` persistence tables:

| Future Table | Key Foreign Keys & Nullability | Rationale |
|---|---|---|
| `telemetry_ingestion_jobs` | `source_id -> telemetry_sources.source_id` (`NULL` allowed if synthetic/multi-source; `NOT NULL` for single-source CSV/Influx job), `plant_id -> plants.plant_id` (`NULL` allowed if multi-plant) | Tracks replay/fetch run identity, file hash, status, and row counters |
| `telemetry_source_observations` | `ingestion_job_id -> telemetry_ingestion_jobs.id` (**NOT NULL**), `last_seen_job_id -> telemetry_ingestion_jobs.id` (`NULL`), `source_id -> telemetry_sources.source_id` (**NOT NULL**), `meter_parameter_id -> meter_parameters.id` (**NOT NULL** — pre-parameter rejects go to quarantine), `mapping_id -> meter_parameter_mappings.id` (`NULL` allowed if `missing_mapping`/`invalid_mapping_configuration` occurs at pipeline stage), `superseded_by_observation_id -> telemetry_source_observations.id` (`NULL`) | Preserves all 8 provenance attributes for canonical winners, `duplicate_noop`, valid superseded challengers, and post-mapping `value_conflict` / `rejected_invalid` observations |
| `normalized_telemetry_samples` | `meter_parameter_id -> meter_parameters.id` (**NOT NULL**), `source_id -> telemetry_sources.source_id` (`NULL`), `mapping_id -> meter_parameter_mappings.id` (`NULL`), `winning_observation_id -> telemetry_source_observations.id` (**NOT NULL** for persisted ingestion), `last_job_id -> telemetry_ingestion_jobs.id` (`NULL`), `UNIQUE (meter_parameter_id, timestamp_utc)` | Canonical KPI & analytics read layer |
| `quarantined_telemetry_records` | `ingestion_job_id -> telemetry_ingestion_jobs.id` (**NOT NULL**), `source_id -> telemetry_sources.source_id` (**NOT NULL**), `meter_id -> meters.meter_id` (**NULLABLE**), `meter_parameter_id -> meter_parameters.id` (**NULLABLE**), `observation_id -> telemetry_source_observations.id` (`NULLABLE`) | **Critical:** `meter_id` and `meter_parameter_id` **MUST be nullable** because blank-ID rows (`25` CSV rows), identity-conflict rows (`25` rows on ID `1`), unregistered meters, and unmapped fields lack valid master-data FKs; preserve raw strings (`csv_meter_id`, `csv_meter_name`, `source_measurement`, `source_field`) unconditionally |
| `cumulative_register_intervals` | `meter_parameter_id -> meter_parameters.id` (**NOT NULL**), `start_sample_id -> normalized_telemetry_samples.id` (**NULLABLE** — `no_baseline` and unanchored invalid points have no baseline sample), `end_sample_id -> normalized_telemetry_samples.id` (**NULLABLE** — allows unresolved conflict intervals where canonical slot is missing/ambiguous), `last_job_id -> telemetry_ingestion_jobs.id` (`NULL`), `UNIQUE (meter_parameter_id, interval_end_utc)` | Derived intervals remain strictly tied to canonical parameter & locked rebuild window |

### D. Status of Previously Proposed Deferred Tables

| Proposed Table | Classification | Assessment & Evidence |
|---|---|---|
| `meter_parameter_health_snapshots` | **2. Better deferred to a later milestone** (**RECOMMENDATION**) | `telemetry_freshness.py` and [telemetry_health.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/telemetry_health.py) evaluate freshness statelessly on demand (`fresh`, `delayed`, `stale`, `offline`, `unknown`). Persisting historical health snapshots adds write load with low value for a static 24h CSV replay and belongs to live continuous polling. |
| `meter_hierarchy_aggregates` | **2. Better deferred** & **3. Dependent on engineering confirmation / plant SLD** (**BLOCKED**) | [hierarchy_aggregation.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/hierarchy_aggregation.py) already models validated totals on demand. Persisting aggregates before receiving Plant 2011's SLD (`parent_meter_id`, `meter_role`, `include_in_plant_total`) and confirming `EnergyConsumption` semantics risks persisting double-counted plant totals. |
| `electricity_demand_contracts` | **2. Better deferred** & **3. Dependent on engineering confirmation** (**BLOCKED**) | Plant 2011 CSV is an `hourly_last` export that cannot validate 15-minute peak/contract demand; additionally, sanctioned contract demand (`kVA`), tariff windows, and `MDI` definitions remain unconfirmed. |

---

## 6. Telemetry Source Foreign-Key Summary

- **TelemetrySource Primary Key (**VERIFIED**):** `telemetry_sources.source_id` (`VARCHAR(100)`).
- **Exact Foreign Key (**RECOMMENDATION**):** `source_id VARCHAR(100) REFERENCES telemetry_sources(source_id) ON DELETE RESTRICT`.
- **Pipeline Consistency (**VERIFIED**):** Every telemetry contract (`MeterParameterMapping`, `ProviderRawTelemetryRecord`, `TelemetryBatchRequest`, `NormalizedTelemetrySample`, `RecordProcessingOutcome`) already passes `source_id: str`. No adapter/DTO translation layer is needed.

---

## 7. Cumulative Interval Naming Recommendation

- **Observed Conflict:** Revision 1 / Revision 2 prose used `period_start_utc` / `period_end_utc`, whereas existing Pydantic contracts in [cumulative_consumption.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/cumulative_consumption.py) (`CumulativeIntervalConsumption`) and [hierarchy_aggregation.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/hierarchy_aggregation.py) (`MeterIntervalContribution`) both implement **`interval_start_utc`** and **`interval_end_utc`**.
- **RECOMMENDATION:** Standardize exclusively on **`interval_start_utc`**, **`interval_end_utc`**, **`previous_timestamp_utc`**, **`previous_value`**, **`current_timestamp_utc`**, **`current_value`**, and **`consumption_delta`** in `cumulative_register_intervals` and all Milestone 2+ API/service contracts, eliminating `period_start_utc` / `period_end_utc`.

---

## 8. Observation-Ledger Compatibility Findings

- **Compatibility with Existing Ingestion Pipeline (**VERIFIED**):** `process_raw_telemetry_batch()` in [telemetry_ingestion_pipeline.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_ingestion_pipeline.py) already returns `RecordProcessingOutcome` containing `source_id`, `mapping_id`, `resolved_priority`, `used_fallback`, `external_record_id`, `raw_timestamp`, `timestamp_utc`, `original_raw_value`, `status` (`normalized`, `deduplicated`, `suppressed_by_priority`, `superseded_by_fallback`, `missing_mapping`, `conflicting_mappings`, etc.), `diagnostic_detail`, and `normalized_sample`. This maps 1:1 onto `telemetry_source_observations`.
- **Append-Only Ledger vs Idempotent Replay Updates (**RECOMMENDATION**):**
  - Treat `telemetry_source_observations` as **append-only for distinct observation facts** (keyed conceptually by `(meter_parameter_id, timestamp_utc, source_id, mapping_id, raw_value_digest, normalized_value, quality_status)`): whenever a new source, mapping, value, or timestamp arrives, insert a new immutable observation row.
  - Treat **identical re-submissions** (`duplicate_noop`—same source, mapping, timestamp, value digest, and quality from a repeated replay of the same file/window) **idempotently** by incrementing `occurrence_count`, updating `last_seen_at_utc` and `last_seen_job_id` on the matching observation row. This preserves audit proof of every replay execution without row-count explosion across repeated CSV runs.
- **Valid-but-Superseded vs Quarantine Separation (**RECOMMENDATION**):** Valid fallback/lower-priority/older-arrival observations (`superseded_by_priority`, `superseded_by_fallback`, `superseded_by_latest`) remain solely in `telemetry_source_observations` (linked via `superseded_by_observation_id`) and **never** enter `quarantined_telemetry_records`.
- **Equal-Priority Conflicting Observations (**RECOMMENDATION**):**
  - If two active mappings hold equal `priority` (`conflicting_mappings` in resolver) or equal-priority cross-source / `dedup_policy='flag_conflict'` observations deliver **different values** for `(meter_parameter_id, timestamp_utc)`:
    1. **Never silently overwrite a previously valid canonical reading in `normalized_telemetry_samples` with an invalid, malformed, or conflicting ambiguous challenger.**
    2. Record the incoming observation in `telemetry_source_observations` with `resolution_decision='value_conflict'` (or flag both conflicting candidates) and create/increment an `open_conflict` entry in `quarantined_telemetry_records` (`observation_id` linked) referencing the existing canonical `winning_observation_id`.
    3. Under `dedup_policy='flag_conflict'`, expose conflict status explicitly for DQ review and **exclude the conflicted timestamp from official KPI aggregations** until an administrator/engineer resolves the conflict (either retaining the valid canonical sample or manually promoting a verified replacement).

---

## 9. Tables Recommended for Immediate Implementation vs Deferral

### Immediate Scope (`Migration 0006` — After Milestone 2A Sign-Off & Prerequisites)
1. `telemetry_ingestion_jobs` (replay/batch run metadata, `file_sha256`, counts)
2. `telemetry_source_observations` (provenance & conflict ledger)
3. `normalized_telemetry_samples` (canonical `UNIQUE (meter_parameter_id, timestamp_utc)` KPI store)
4. `quarantined_telemetry_records` (`invalid_source_record`, `identity_conflict`, `unmapped_record` with `deferred_unmapped`, `value_conflict`, `malformed_timestamp`, `malformed_payload`)
5. `cumulative_register_intervals` (schema aligned to `interval_start_utc` / `interval_end_utc`; populated only for parameters whose `cumulative_register` semantics are confirmed)

### Deferred Scope (Not in `0006`)
- `meter_parameter_health_snapshots`
- `meter_hierarchy_aggregates` (pending plant SLD)
- `electricity_demand_contracts` (pending 15-min live data & tariff/demand spec)
- InfluxDB schema discovery / topology candidate tables (pending live InfluxDB inspection)

### Exact Codebase Locations for Future Pilot & Selective Mapping Work (**VERIFIED**)
No Plant 2011 records have been seeded or registered. When authorized later:
- **Reference Catalog Updates (Gate 2):** [seed_reference_catalogs.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py) (`STANDARD_UNITS` needs `kVAr`, `unitless`; `STANDARD_PARAMETERS` needs `reactive_power`, `mdi`, `power_factor.min_valid_value = -1`, and `active_power.min_valid_value = None` pending negative-power confirmation) and runtime endpoints `/api/v1/units` ([units.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/units.py)) & `/api/v1/parameters` ([parameters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/parameters.py)).
- **Plant & Telemetry Source Registration (Gate 3):** `/api/v1/plants` ([plants.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/plants.py)) and `/api/v1/telemetry-sources` ([telemetry_sources.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/telemetry_sources.py)).
- **Selective Meter, Parameter & Mapping Registration (Gates 3–4):** Service layer [meters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/meters.py) and endpoints `POST /api/v1/meters`, `POST /api/v1/meters/{meter_id}/parameters`, `POST /api/v1/meters/{meter_id}/parameters/{meter_parameter_id}/mappings` in [meters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/meters.py).
- **Selective CSV Series Matching (Gate 5):** `CsvSeriesLookup` / `build_csv_series_lookup_from_db` in [telemetry_csv_replay.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_csv_replay.py) resolves per `(measurement, field, tag_filters, timestamp)` independently—unconfirmed parameters (`EnergyConsumption`, `MDI` operational semantics, `Voltage` P2N vs P2P) can remain unmapped (`unmapped_field`) or `draft` without blocking ingestion of independently confirmed parameters (`ActivePowerAVG` signed `kW`, `ReactivePowerAVG` `kVAr`, `ApparentPowerAVG` `kVA`, `PowerFactorAVG` `-1..+1`, `Frequency` `Hz`, `CurrentAVG` `A`) using `conversion_factor = 1` (no extra CT/PT scaling) and `parent_meter_id = NULL` / `include_in_plant_total = False`. `kVAh` must remain unmapped/unavailable until a genuine source or approved calculation is established.

---

## 10. Security and Backup Readiness

| Area | Finding | Status | Detail |
|---|---|---|---|
| **Authentication** | Zero authentication middleware or token/session verification on any backend route | **VERIFIED** | Scan across `backend/app/api/v1/endpoints/*.py` shows `Depends(get_db)` and `Depends(get_telemetry_provider_hook)` only; zero `HTTPBearer`, `OAuth2`, JWT, or API key checks |
| **Authorization / RBAC** | Zero role or permission checks | **VERIFIED** | Any caller reaching the FastAPI port can call `POST`, `PUT`, `PATCH`, and `POST /api/v1/telemetry/evaluate` |
| **Write & Telemetry Endpoints** | All master-data write routes (`/plants`, `/areas`, `/equipment`, `/units`, `/parameters`, `/telemetry-sources`, `/meters/**`), legacy writes (`/electricity*`), and `/telemetry/evaluate` are unprotected | **VERIFIED** | [telemetry.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/telemetry.py) carries an explicit `SECURITY NOTICE (DEPLOYMENT BLOCKER)` |
| **Network Exposure Posture** | `ENVIRONMENT=development`, `CORS_ORIGINS=['http://localhost:5173', 'http://127.0.0.1:5173']` | **VERIFIED** | CORS only constrains browser cross-origin calls; binding Uvicorn to non-loopback interfaces would expose all unauthenticated endpoints to the plant/corporate network. **Must remain local `127.0.0.1` only until auth + RBAC + rate limiting are implemented** |
| **Database Backup** | No local dump/snapshot verified in workspace; remote/OS pgBackRest/automated backup status unknown | **NOT VERIFIED** (**BLOCKED**) | Pre-migration `pg_dump --format=custom` + restore verification is a hard prerequisite before applying `0003`–`0005` |

---

## 11. Risks, Blockers, and Unresolved Decisions

### Blockers Before Migration / Pilot Execution
1. **Unverified Target Database & Missing Backup (**BLOCKED**):** Confirm `localhost:5432/utility_dashboard_test` is the exact intended pilot DB (or verify target connection) and create + verify a `pg_dump` snapshot prior to running `alembic upgrade`.
2. **Milestone 2 Execution Approval (**BLOCKED**):** Explicit authorization required before applying `0003`–`0005`, running seed scripts, or writing `0006`.
3. **Authentication Blocker for Any Non-Local Deployment (**VERIFIED BLOCKER**):** Backend must never be bound to corporate or plant network interfaces until authentication, authorization/RBAC, and rate limiting are built.

### Engineering & Product Decisions Still Open (Affecting Gate 4 / Gate 5 Scope, Not Gate 1)
1. **Final Pilot Meter Set:** Whether pilot starts strictly with candidate IDs `2`, `4`, `16`, `21`, includes confirmed ID `1` (`APFC_Slitting`), or registers all `32` logical Plant 2011 meters.
2. **`EnergyConsumption` Register Semantics:** Confirm cumulative register vs interval-delta behavior and meter reset rules before enabling `cumulative_register_intervals` calculation.
3. **Negative `ActivePowerAVG = -0.0329` kW (`meter_id=16`):** Confirm physical meaning (idle noise vs polarity vs backfeed); until confirmed, set `active_power.min_valid_value = None` and preserve `-0.0329` verbatim without zero-clamping.
4. **Power Factor Seed Bound:** Update `power_factor.min_valid_value` from `0` to `-1` in `seed_reference_catalogs.py` to match confirmed `-1..+1` range.
5. **Catalog Additions:** Add `kVAr`, `unitless`, `reactive_power`, and `mdi` cleanly in `seed_reference_catalogs.py`; preserve `MDI` as unitless without equating it to `kVAh` or measured `kVA` demand.
6. **Voltage Field Selection:** Confirm `VoltageP2NAVG` vs `VoltageP2PAVG` (or separate parameters).
7. **25 Identity-Conflict Rows (`meter_id=1`, `WBL_1_Coil_Feed_Line`, `MDI=240301.7969`):** Confirm quarantine disposition; keep isolated under `identity_conflict`.
8. **Plant 2011 SLD & Hierarchy:** Keep `parent_meter_id = NULL` and `include_in_plant_total = False` until plant supplies verified SLD.

---

## 12. Recommended Next Milestone

**Recommended Next Step — Milestone 2B (Controlled Database Upgrade, Reference Seed & Authentication/Persistence Foundations), strictly after explicit approval:**

1. Confirm the target PostgreSQL database and capture a verified pre-migration `pg_dump` backup.
2. Apply existing additive Alembic migrations `0003` -> `0004` -> `0005` (`alembic upgrade head`) and confirm `electricity_measurements` (`1` row) and `electricity_readings` (`0` rows) remain intact.
3. Update [seed_reference_catalogs.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py) (`kVAr`, `unitless`, `reactive_power`, `mdi`, `power_factor` `min_valid_value = -1`, `active_power` `min_valid_value = None`) and execute `--dry-run` + idempotent seed.
4. Design & implement Milestone `0006` (`telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, `cumulative_register_intervals`) using `telemetry_sources.source_id`, `interval_start_utc` / `interval_end_utc`, nullable quarantine meter/parameter FKs, and sorted `FOR UPDATE` cumulative rebuild locking—alongside authentication/RBAC before any non-local hosting.

---

*Milestone 2A complete. Waiting for user review and explicit approval before executing any database upgrade, seed, or code change.*
