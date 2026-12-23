# Milestone 5A — Backend API & Query Layer Audit Report (READ-ONLY)

- **Audit Date:** 2026-12-23
- **Database Target Inspected (`read-only`):** `utility_dashboard_test` (PostgreSQL `19.0`, Alembic revision `0006_telemetry_persistence`)
- **Ingested Pilot Telemetry Baseline:** `1` ingestion job, `470` `telemetry_source_observations`, `470` `normalized_telemetry_samples` (`all valid`, `is_usable_for_official_kpi=True`), `0` cumulative intervals, `0` quarantine records.
- **Audit Mode:** Strictly Read-Only (zero source code edits, zero migrations, zero DB writes, zero Git mutations).

---

## 1. Executive Summary

The backend possesses a complete master-data CRUD API layer, a validated telemetry normalization/freshness/cumulative/hierarchy engine, and a verified PostgreSQL persistence layer (`470` Plant 2011 canonical historical observations stored). **However, zero existing FastAPI endpoints or backend query services currently read persisted telemetry from `normalized_telemetry_samples`, `telemetry_source_observations`, `telemetry_ingestion_jobs`, `cumulative_register_intervals`, or `quarantined_telemetry_records`.**

All existing telemetry retrieval endpoints under `/api/v1/electricity/*` query legacy tables (`electricity_readings` = `0` rows, `electricity_measurements` = `1` row), while the only route under `/api/v1/telemetry/*` (`POST /api/v1/telemetry/evaluate`) is a non-persistent diagnostic evaluator (`persisted_to_database=False`). Milestone 5B must introduce a dedicated read-only PostgreSQL telemetry query service, dashboard-friendly response schemas, and versioned `/api/v1/telemetry/*` query endpoints joined across the `0003`–`0006` schema.

---

## 2. Existing API Endpoint Inventory

All v1 routes mount under `/api/v1` via [router.py](../backend/app/api/v1/router.py) and [main.py](../backend/app/main.py). No authentication/RBAC middleware exists on any route.

### A. Health & Legacy Electricity Endpoints
| Method & Path | File / Handler | Request / Query Schema | Response Schema | Data Source | Persisted Pilot Telemetry? |
|---|---|---|---|---|---|
| `GET /`, `GET /health` | [main.py](../backend/app/main.py#L50-L57) | None | `dict[str, str]` | In-process | No |
| `GET /api/v1/health`, `GET /api/v1/readiness` | [health.py](../backend/app/api/v1/endpoints/health.py#L18-L58) | None | `dict` (`SELECT 1` for DB readiness) | PostgreSQL ping | No |
| `GET/POST /api/v1/electricity/readings` | [electricity.py](../backend/app/api/v1/endpoints/electricity.py#L20-L61) | `ElectricityReadingCreate` | `ElectricityReadingResponse` | **Legacy** `electricity_readings` (`0` rows) | **No** |
| `GET/POST /api/v1/electricity/measurements` | [electricity_measurements.py](../backend/app/api/v1/endpoints/electricity_measurements.py#L44-L161) | `ElectricityMeasurementFilters`, `ElectricityMeasurementCreate` | `ElectricityMeasurementListResponse`, `ElectricityMeasurementResponse` | **Legacy** `electricity_measurements` (`1` row) | **No** |
| `GET /api/v1/electricity/meters`, `GET /api/v1/electricity/meters/{meter_id}/latest` | [electricity_meters.py](../backend/app/api/v1/endpoints/electricity_meters.py#L25-L85) -> [electricity_meters.py (service)](../backend/app/services/electricity_meters.py) | `ElectricityMeterFilters`, `ElectricityMeterLatestFilters` | `ElectricityMeterDiscoveryResponse`, `ElectricityMeterLatestResponse` | **Legacy** `electricity_measurements` | **No** |

### B. Master-Data Registry Endpoints
| Prefix | File | Endpoints | Request / Response Contracts | Data Source |
|---|---|---|---|---|
| `/api/v1/units` | [units.py](../backend/app/api/v1/endpoints/units.py) | `POST`, `GET`, `GET /{unit_code}`, `PATCH /{unit_code}` | `EngineeringUnitCreate/Update/Filters/Response/ListResponse` | `engineering_units` (`29` rows) |
| `/api/v1/parameters` | [parameters.py](../backend/app/api/v1/endpoints/parameters.py) | `POST`, `GET`, `GET /{parameter_code}`, `PATCH /{parameter_code}` | `MeasurementParameterCreate/Update/Filters/Response/ListResponse` | `measurement_parameters` (`24` rows) |
| `/api/v1/plants` | [plants.py](../backend/app/api/v1/endpoints/plants.py) | `POST`, `GET`, `GET /{plant_id}`, `PATCH /{plant_id}`, `POST/GET /{plant_id}/areas` | `Plant*` & `Area*` schemas | `plants` (`1` row), `areas` (`0` rows) |
| `/api/v1/areas` | [areas.py](../backend/app/api/v1/endpoints/areas.py) | `GET /{area_id}`, `PATCH /{area_id}` | `AreaUpdate/Response` | `areas` |
| `/api/v1/equipment` | [equipment.py](../backend/app/api/v1/endpoints/equipment.py) | `POST`, `GET`, `GET /{equipment_id}`, `PATCH /{equipment_id}` | `Equipment*` schemas | `equipment` (`0` rows) |
| `/api/v1/telemetry-sources` | [telemetry_sources.py](../backend/app/api/v1/endpoints/telemetry_sources.py) | `POST`, `GET`, `GET /{source_id}`, `PATCH /{source_id}` | `TelemetrySource*` schemas | `telemetry_sources` (`1` row) |
| `/api/v1/meters` | [meters.py](../backend/app/api/v1/endpoints/meters.py) | Meter CRUD, `PUT /{meter_id}/equipment`, `POST/GET/PATCH /{meter_id}/parameters`, `POST/GET/PATCH .../mappings` | `Meter*`, `MeterParameter*`, `MeterParameterMapping*` | `meters` (`4`), `meter_parameters` (`20`), `meter_parameter_mappings` (`20`) |

### C. Existing Telemetry Endpoint
| Method & Path | File / Handler | Request / Response Schema | Data Source & Behavior |
|---|---|---|---|
| `POST /api/v1/telemetry/evaluate` | [telemetry.py](../backend/app/api/v1/endpoints/telemetry.py#L140-L188) (`evaluate_telemetry_endpoint`) | `TelemetryEvaluationApiRequest` -> `TelemetryEvaluationApiResponse` | Reads master data for validation only; evaluates **caller-supplied `raw_records` or internal hook** in memory via `orchestrate_telemetry_batch`; `persisted_to_database=False`, `get_telemetry_provider_hook()` returns `None`. **Does NOT query `normalized_telemetry_samples`.** |

*(Confirmed via repository search: zero endpoints or services read CSV files directly except the offline CLI/replay simulator in `telemetry_csv_replay.py` and `scripts/run_plant_2011_historical_ingestion.py`.)*

---

## 3. Database Model & Relationship Analysis

### Registered Models (`backend/app/models/`)
- **Reference & Spatial Master Data:**
  - `Plant` ([plant.py](../backend/app/models/plant.py)): PK `plant_id` (`String(100)`), `plant_code`, `plant_name`, `timezone`, `is_active`.
  - `Area` ([area.py](../backend/app/models/area.py)): PK `area_id`, FK `plant_id -> plants.plant_id`, self-FK `parent_area_id -> areas.area_id`.
  - `Equipment` ([equipment.py](../backend/app/models/equipment.py)): PK `equipment_id`, FKs `plant_id`, `area_id`, `rated_capacity_unit -> engineering_units.unit_code`.
  - `EngineeringUnit` ([engineering_unit.py](../backend/app/models/engineering_unit.py)): PK `unit_code`, `display_symbol`, `quantity_type`.
  - `MeasurementParameter` ([measurement_parameter.py](../backend/app/models/measurement_parameter.py)): PK `parameter_code`, `display_name`, `utility_type`, FK `default_unit_code -> engineering_units.unit_code`, `value_semantics`, `min_valid_value`, `max_valid_value`.
  - `TelemetrySource` ([telemetry_source.py](../backend/app/models/telemetry_source.py)): PK `source_id`, `source_name`, `source_type`, `influx_bucket`, `default_timezone`, `is_active`.
- **Meter & Mapping Registry ([meter.py](../backend/app/models/meter.py)):**
  - `Meter`: PK `meter_id`, `meter_name`, `utility_type`, `scope_type`, FKs `plant_id -> plants.plant_id`, `area_id -> areas.area_id`, self-FK `parent_meter_id -> meters.meter_id`, `include_in_plant_total`.
  - `MeterEquipmentLink`: Composite PK `(meter_id, equipment_id)`.
  - `MeterParameter`: PK `id` (`Integer`), `UNIQUE(meter_id, parameter_code)`, FKs `meter_id -> meters.meter_id`, `parameter_code -> measurement_parameters.parameter_code`, `target_unit_code -> engineering_units.unit_code`; holds `reading_mode`, `dedup_policy`, `expected_interval_seconds`, `freshness_stale_seconds`, `offline_timeout_seconds`, `reset_policy`, `register_max_value`. Relationships: `meter`, `parameter`, `target_unit`, `mappings`.
  - `MeterParameterMapping`: PK `id` (`Integer`), FKs `meter_parameter_id -> meter_parameters.id`, `source_id -> telemetry_sources.source_id`, `source_unit_code -> engineering_units.unit_code`; `priority`, `conversion_factor`, `conversion_offset`, `mapping_status`.
- **Telemetry Persistence Layer ([telemetry_persistence.py](../backend/app/models/telemetry_persistence.py), Migration `0006`):**
  - `TelemetryIngestionJob`: PK `id`, FKs `source_id -> telemetry_sources.source_id`, `plant_id -> plants.plant_id`.
  - `TelemetrySourceObservation`: PK `id`, FKs `ingestion_job_id`, `last_seen_job_id`, `source_id`, `meter_id`, `meter_parameter_id`, `mapping_id`, self-FK `superseded_by_observation_id`, `UNIQUE(observation_fingerprint)`.
  - `NormalizedTelemetrySample`: PK `id`, `UNIQUE(meter_parameter_id, timestamp_utc)`, FKs `meter_parameter_id -> meter_parameters.id`, `raw_unit_code -> engineering_units.unit_code`, `target_unit_code -> engineering_units.unit_code`, `winning_observation_id -> telemetry_source_observations.id`, `source_id -> telemetry_sources.source_id`, `mapping_id -> meter_parameter_mappings.id`, `last_job_id -> telemetry_ingestion_jobs.id`. Indexed on `(meter_parameter_id, is_usable_for_official_kpi, timestamp_utc)`.
  - `CumulativeRegisterInterval`: PK `id`, FKs to `meter_parameters`, `telemetry_source_observations`, `normalized_telemetry_samples`, `telemetry_ingestion_jobs`, `engineering_units`; `UNIQUE(meter_parameter_id, interval_end_utc)` (`0` rows).
  - `QuarantinedTelemetryRecord`: PK `id`, `UNIQUE(quarantine_fingerprint)`, nullable FKs `meter_id`, `meter_parameter_id`, `observation_id`, required FKs `ingestion_job_id`, `last_seen_job_id`, `source_id` (`0` rows).

### Verified Canonical Telemetry Join Path
To query normalized telemetry cleanly by plant and meter:
1. `Plant` (`plant_id`)
2. ← `Meter` (`Meter.plant_id == Plant.plant_id`)
3. ← `MeterParameter` (`MeterParameter.meter_id == Meter.meter_id`)
4. → `MeasurementParameter` (`MeasurementParameter.parameter_code == MeterParameter.parameter_code` for `display_name`, `utility_type`, `value_semantics`) and `EngineeringUnit` (`EngineeringUnit.unit_code == MeterParameter.target_unit_code` for `display_symbol`, `quantity_type`)
5. ← `NormalizedTelemetrySample` (`NormalizedTelemetrySample.meter_parameter_id == MeterParameter.id`, indexed via `ix_nts_param_kpi_timestamp` on `(meter_parameter_id, is_usable_for_official_kpi, timestamp_utc)`)
6. *(Optional provenance join)* → `TelemetrySource` (`source_id`), `TelemetryIngestionJob` (`last_job_id`), and `TelemetrySourceObservation` (`winning_observation_id`) for `last_seen_at_utc` / raw lineage.

---

## 4. Existing Telemetry Query Capabilities Assessment

| Capability | Classification | Evidence & Current State |
|---|---|---|
| **Latest reading for a meter and parameter** | **Not implemented** *(for persisted telemetry)* | Exists only for legacy `ElectricityMeasurement` in `_fetch_latest_per_meter_parameter()` ([electricity_meters.py](../backend/app/services/electricity_meters.py#L44-L86)). Zero query code targets `NormalizedTelemetrySample`. |
| **Historical readings over a time range** | **Not implemented** *(for persisted telemetry)* | Legacy `/api/v1/electricity/measurements` queries `ElectricityMeasurement`; no service filters `NormalizedTelemetrySample.timestamp_utc`. *(Index `ix_nts_param_kpi_timestamp` already supports this.)* |
| **Chronologically ordered time-series** | **Not implemented** *(for persisted telemetry)* | Legacy queries order descending by `ElectricityMeasurement.timestamp`; no chronological time-series query exists on `NormalizedTelemetrySample`. |
| **Filtering by plant, meter, and parameter** | **Not implemented** *(for persisted telemetry)* | Master-data services (`list_meters` in [meters.py](../backend/app/services/meters.py)) resolve meters/parameters, but no query joins `Meter` + `MeterParameter` + `NormalizedTelemetrySample`. |
| **Grouping readings by meter** | **Not implemented** *(for persisted telemetry)* | Pattern exists only for `ElectricityMeasurement` inside `discover_electricity_meters()` ([electricity_meters.py](../backend/app/services/electricity_meters.py#L148-L183)). |
| **Retrieving last-update timestamps** | **Partially implemented** | `TelemetryIngestionJob.completed_at_utc`, `TelemetrySourceObservation.last_seen_at_utc`, and `NormalizedTelemetrySample.updated_at` / `timestamp_utc` are persisted in PostgreSQL, and `ElectricityMeterSummary` returns `latest_timestamp` on legacy data; no service surfaces canonical sample last-update metadata. |
| **Identifying missing or stale readings** | **Partially implemented** | Pure evaluation logic exists in `evaluate_parameter_freshness()` / `evaluate_meter_parameters_health()` ([telemetry_freshness.py](../backend/app/services/telemetry_freshness.py#L265-L920)), **not** wired to database queries on `NormalizedTelemetrySample`. Moreover, all `20` Plant 2011 `meter_parameters` rows have `NULL` timing thresholds (`(None, None, None)`), so freshness resolves cleanly to `health_status='unknown'` (`MISSING_FRESHNESS_CONFIG`). |
| **Excluding conflicted, invalid, or KPI-ineligible samples** | **Partially implemented** | Database schema and persistence enforce `is_conflicted`, `quality_status`, and `is_usable_for_official_kpi` (`ck_normalized_telemetry_samples_kpi_usable_requires_val_db30` + index `ix_nts_param_kpi_timestamp`). Pure helper `aggregate_normalized_samples_at_instant()` checks `.is_usable_for_official_kpi`, **but** no DB query service queries `NormalizedTelemetrySample` with `is_usable_for_official_kpi.is_(True)`. |

---

## 5. KPI Implementation Readiness Matrix

Derived from verified schema/code ([measurement_parameter.py](../backend/app/models/measurement_parameter.py), [cumulative_register.py](../backend/app/services/cumulative_register.py), [meter_hierarchy_aggregation.py](../backend/app/services/meter_hierarchy_aggregation.py)) and `utility_dashboard_test` (`470` canonical rows across meters `2`, `4`, `16`, `21`):

| Metric | Technical Feasibility Today | Verified DB Data / Constraints | Engineering & Implementation Status |
|---|---|---|---|
| **Active Power (kW)** | **Ready for Meter-Level Query API** | `94` valid primary-side canonical samples (`min = -0.0329`, `max = 245.5670` kW; factor=`1`, offset=`0`). Negative readings preserved as `valid` and KPI-usable. | Per-meter latest & chronological series ready; **plant-total aggregation blocked** (`include_in_plant_total=False`, no approved SLD). |
| **Reactive Power (kVAr)** | **Ready for Meter-Level Query API** | `94` valid primary-side canonical samples (`min = -6.9930`, `max = 78.6130` kVAr). | Per-meter latest & series ready; plant-total blocked until SLD confirmed. |
| **Apparent Power (kVA)** | **Ready for Meter-Level Query API** | `94` valid primary-side canonical samples (`min = 0.0003`, `max = 259.8230` kVA). | Per-meter latest & series ready; must **not** be treated as Maximum Demand (`MDI`). |
| **Power Factor** | **Ready for Meter-Level Query API** | `94` valid canonical samples in `[-1, +1]` (`min = -0.9990`, `max = 1.0000`, unit `ratio`). | Per-meter queries ready; plant-wide PF aggregation must remain unavailable (`null`) unless weighted method (`kWh/kVAh` or incomer) is approved (`aggregate_normalized_samples_at_instant` rejects non-additive quantity types). |
| **Frequency (Hz)** | **Ready for Meter-Level Query API** | `94` valid canonical samples (`min = 49.8870`, `max = 50.0850` Hz, `min_valid_value=0`). | Per-meter queries ready; non-additive frequency is excluded from plant-sum aggregation. |
| **Electricity Consumption (kWh)** | **Blocked for Pilot Dataset** | `EnergyConsumption` excluded in pilot (`0` rows persisted; `cumulative_register_intervals = 0`). | Cumulative engine exists ([cumulative_register.py](../backend/app/services/cumulative_register.py)), **but** rollovers/reset policy, meter mappings, and cumulative persistence remain unapproved for Plant 2011. |
| **Apparent Energy (kVAh)** | **Blocked / Unavailable** | `apparent_energy` catalog unit exists; `0` meter parameters, `0` mappings, `0` rows in DB. | Must remain unavailable (`null`) until source mapping or approved calculation method is confirmed. |
| **Maximum Demand / MDI** | **Blocked / Unavailable** | `mdi` catalog parameter registered (`unitless`); `0` meter parameters, `0` mappings, `0` rows in DB; `25` CSV `MDI` rows sit under conflicting meter `id=1`. | Unitless `MDI` must **not** be equated with contract demand or instantaneous `kVA`; requires engineering confirmation. |

*(Additional invariant verified: missing/absent values remain `None`/`null` in DB and Pydantic DTOs (`NormalizedTelemetrySample`), never zero-filled; `_fit_dto_decimal` and `persistence` never apply CT/PT scaling.)*

---

## 6. Data Quality & Freshness Assessment

1. **Row-Level Quality & Conflict Discrimination (`NormalizedTelemetrySample`):**
   - `quality_status` CheckConstraint strictly enforces `'valid' | 'stale' | 'missing' | 'invalid' | 'offline'`.
   - Conflict separation uses explicit columns `is_conflicted` (`Boolean`) and `resolution_status` (`'canonical_selected' | 'conflicted' | 'superseded_override'`), backed by `TelemetrySourceObservation` (`resolution_status = 'value_conflict'`).
   - Official KPI exclusion is enforced at the database level via CheckConstraint `NOT is_usable_for_official_kpi OR (quality_status = 'valid' AND NOT is_conflicted AND normalized_value IS NOT NULL)`. Queries for official KPIs filter on `is_usable_for_official_kpi.is_(True)`, whereas diagnostic queries can surface `is_conflicted` / `quality_status != 'valid'` / `validation_flags` cleanly.
2. **Freshness / Offline Evaluation (`telemetry_freshness.py` & `telemetry_health.py`):**
   - `TelemetryHealthStatus` supports `'fresh' | 'delayed' | 'stale' | 'offline' | 'unknown'`.
   - Existing `evaluate_parameter_freshness()` excludes non-usable samples from advancing `latest_usable_timestamp_utc`, checks active flags (`meter_is_active`, `parameter_is_active`, `source_is_active`), detects clock skew, and returns **`health_status='unknown'`, `diagnostic_code='MISSING_FRESHNESS_CONFIG'`** whenever `expected_interval_seconds` / `freshness_stale_seconds` / `offline_timeout_seconds` are `NULL` — matching all 20 Plant 2011 `meter_parameters` rows (`TIMING_CONFIG: [(None, None, None, 20)]`).
   - **Gap:** `NormalizedTelemetrySample` DB rows (`app.models.telemetry_persistence.NormalizedTelemetrySample`) do not automatically convert into the Pydantic DTO (`app.schemas.telemetry_sample.NormalizedTelemetrySample`) for `evaluate_meter_parameters_health()`, nor does an API expose DB-backed freshness yet. Also, live Plant 2011 polling cadence is unconfirmed (`hourly` historical export only), so no interval should be hardcoded.

---

## 7. API Response Design Readiness & Proposed Structure

### Current Schema Readiness
- **Unusable directly for DB telemetry endpoints:**
  - `ElectricityMeterSummary` / `ElectricityLatestParameterReading` ([electricity_meter.py](../backend/app/schemas/electricity_meter.py)): Tightly shaped around legacy `ElectricityMeasurement` (`parameter`, `unit`, missing `meter_name`, missing `plant_name`, missing `is_conflicted`, missing `is_usable_for_official_kpi`, missing `raw_value`, missing `display_name`).
  - `NormalizedTelemetrySample` ([telemetry_sample.py](../backend/app/schemas/telemetry_sample.py)): Pure normalization DTO lacking `plant_id`, `plant_name`, `meter_name`, `parameter_display_name`, `unit_symbol`, `is_conflicted`, and `last_updated_at_utc`.
- **Reusable pattern:** `to_utc_response` timezone restoration helper in [master_data_common.py](../backend/app/services/master_data_common.py), pagination envelopes (`total`, `limit`, `offset`, `has_more`) from [electricity_measurement.py](../backend/app/schemas/electricity_measurement.py), and `ConfigDict(extra="forbid")` + `require_timezone_aware`.

### Recommended Milestone 5B Response Structure (Proposed)
1. **Normalized Sample / Time-Series Point (`TelemetrySamplePointResponse`):**
   - `sample_id: int`, `meter_parameter_id: int`
   - `plant_id: str`, `plant_name: str`
   - `meter_id: str`, `meter_name: str`
   - `parameter_code: str`, `parameter_display_name: str`
   - `value: Decimal | None` (`normalized_value`, serialized cleanly as signed decimal; `None` when missing/unscaled), `raw_value: Decimal | None`
   - `unit_code: str` (`target_unit_code`), `unit_symbol: str` (`EngineeringUnit.display_symbol`)
   - `timestamp_utc: datetime`
   - `quality_status: QualityStatus`, `resolution_status: str`, `is_conflicted: bool`, `is_usable_for_official_kpi: bool`, `validation_flags: list[str]`
   - `source_id: str`, `last_job_id: int`, `last_updated_at_utc: datetime` (`NormalizedTelemetrySample.updated_at` / latest job `completed_at_utc`)
2. **Latest Meter Snapshot (`MeterLatestTelemetryResponse`):**
   - `plant_id`, `plant_name`, `meter_id`, `meter_name`, `utility_type`, `scope_type`, `is_active`
   - `latest_timestamp_utc: datetime | None`, `last_ingested_at_utc: datetime | None`
   - `parameters: list[LatestParameterSnapshot]` (each with parameter metadata, latest `value`, `unit_code`/`unit_symbol`, `timestamp_utc`, `quality_status`, `is_conflicted`, `is_usable_for_official_kpi`, `health_status` defaulting cleanly to `'unknown'` without hardcoded interval assumptions, `last_updated_at_utc`)
3. **Time-Series / Grouped Query Envelope (`TelemetryTimeSeriesResponse` / `TelemetryQueryListResponse`):**
   - Explicit filter echo (`plant_id`, `meter_ids`, `parameter_codes`, `start_time_utc`, `end_time_utc`, `usable_only`), chronological ordering (`timestamp_utc ASC` for chart series; explicit pagination `limit`/`offset`/`has_more` for flat sample listings), plus meter-grouped series structure (`meters: list[MeterSeriesGroup]`) and `data_provenance` (`historical_simulation` vs future live, `is_live_telemetry=False`).

---

## 8. Existing Testing Coverage

Observed test inventory in `backend/tests/`:
- **Legacy API Tests:** `test_electricity_measurements_api.py`, `test_electricity_meters_api.py`, `test_telemetry_api.py` (uses `FastAPI.TestClient` + SQLite `:memory:` `client` fixture from [conftest.py](../backend/tests/conftest.py)).
- **Master-Data & Model Tests:** `test_database.py`, `test_master_data_models.py`, `test_equipment_models.py`, `test_meter_models.py`, `test_master_data_api.py`, `test_equipment_api.py`, `test_meter_api.py`.
- **Telemetry Engine & Persistence Tests:** `test_telemetry_normalization.py`, `test_telemetry_mapping_resolver.py`, `test_telemetry_ingestion_pipeline.py`, `test_telemetry_freshness.py`, `test_cumulative_register.py`, `test_meter_hierarchy_aggregation.py`, `test_telemetry_orchestrator.py`, `test_telemetry_csv_replay.py`, `test_telemetry_end_to_end_integration.py`, `test_telemetry_persistence_models.py`, `test_telemetry_persistence_service.py` (verified against both SQLite & `utility_dashboard_telemetry_test`), `test_plant_2011_ingestion_runner.py`.
- **Recommended Milestone 5B Testing Approach:**
  - Isolate query service & endpoint unit tests using SQLite `:memory:` fixtures (avoiding `utility_dashboard_test` mutations) with UTC restoration (`_restore_utc` / `to_utc_response`).
  - Add targeted integration tests against isolated `utility_dashboard_telemetry_test` verifying PostgreSQL join SQL, KPI usability filtering, negative `-0.0329` preservation, conflict exclusion (`is_usable_for_official_kpi=False`), chronological ordering, and empty-window responses without calling broad hanging multi-module `TestClient` sweeps simultaneously on Windows.

---

## 9. Missing Capabilities & Identified Gaps

1. **No Persisted Telemetry Query Service:** Missing SQLAlchemy read repository/service for `NormalizedTelemetrySample`, `TelemetrySourceObservation`, `TelemetryIngestionJob`, and `QuarantinedTelemetryRecord`.
2. **No Read-Only Persisted Telemetry API Endpoints:** No `GET /api/v1/telemetry/samples`, `GET /api/v1/telemetry/meters/{meter_id}/latest` (or plant-scoped latest/series endpoints), `GET /api/v1/telemetry/ingestion-jobs`, or `GET /api/v1/telemetry/quarantine` routes exist yet.
3. **Legacy Split:** `/api/v1/electricity/*` reads stale/test `electricity_measurements` (`1` row) and `electricity_readings` (`0` rows), completely disconnected from `normalized_telemetry_samples` (`470` rows).
4. **Missing Dashboard DTO Contracts:** No schema bridges `NormalizedTelemetrySample` + `Meter` + `Plant` + `MeasurementParameter` + `EngineeringUnit` + last-update metadata cleanly.
5. **Unconfigured Operational Metadata (Engineering-Blocked):**
   - `freshness_stale_seconds` / `offline_timeout_seconds` are `NULL` on all 20 pilot `meter_parameters`.
   - Cumulative energy (`EnergyConsumption`), `MDI`, `kVAh`, `Voltage` (P2N vs P2P), `Current`, and Plant 2011 electrical SLD hierarchy (`include_in_plant_total=False`) remain unapproved for KPI publication.
6. **Authentication / RBAC Absence:** Existing router has no auth/RBAC; read-only telemetry endpoints must note local development binding until auth is implemented.

---

## 10. Recommended Implementation Sequence for Milestone 5B

1. **Step 5B.1 — Telemetry Query Schemas (`backend/app/schemas/telemetry_query.py`):** Define strict Pydantic v2 (`extra="forbid"`) query filters (bounded UTC window `max_span_days`, optional `meter_ids`, `parameter_codes`, `usable_only: bool = True`, `include_conflicted: bool = False`, pagination `limit`/`offset`) and dashboard response DTOs (samples, chronological series grouped by meter, latest snapshot per meter, ingestion job status).
2. **Step 5B.2 — PostgreSQL Query Service (`backend/app/services/telemetry_queries.py`):** Implement read-only SQLAlchemy queries over `NormalizedTelemetrySample` joined with `MeterParameter`, `Meter`, `Plant`, `MeasurementParameter`, `EngineeringUnit`, and `TelemetryIngestionJob`:
   - Enforce `usable_only` (`is_usable_for_official_kpi.is_(True)` default for official KPIs) while supporting explicit diagnostic inspection (`usable_only=False`).
   - Preserve exact signed `Decimal` values (`-0.0329`), never substitute `0` for `None`, restore SQLite UTC offsets safely, and integrate `evaluate_parameter_freshness()` returning `'unknown'` when timing thresholds are `NULL`.
3. **Step 5B.3 — Read-Only Telemetry Query API Endpoints (`backend/app/api/v1/endpoints/telemetry.py`):** Expose versioned `GET` endpoints (e.g., `GET /api/v1/telemetry/samples`, `GET /api/v1/telemetry/timeseries`, `GET /api/v1/telemetry/plants/{plant_id}/meters/latest`, `GET /api/v1/telemetry/ingestion-jobs`), leaving legacy `/api/v1/electricity/*` untouched unless explicitly deprecated later.
4. **Step 5B.4 — Focused SQLite & Isolated PostgreSQL Query Tests:** Test latest-per-meter, chronological ordering, multi-meter grouping, conflict/invalid exclusion under `usable_only=True`, signed negative `-0.0329` return, unavailable/null energy KPIs, and real PostgreSQL query verification against `utility_dashboard_test` (read-only) and `utility_dashboard_telemetry_test`.

---

## Final Verification

- **Source code modified:** None (except creation of this audit deliverable `docs/milestone_5A_backend_api_query_layer_audit_report.md`).
- **Database records / schema changed:** None (`utility_dashboard_test` unchanged at `0006_telemetry_persistence` with `1` job, `470` observations, `470` canonical samples, `0` cumulative intervals, `0` quarantine rows).
- **Telemetry ingestion executed:** None.
- **Frontend files modified:** None.
- **Git commits / pushes made:** None.

*Milestone 5A read-only audit complete. Stopped awaiting explicit approval before Milestone 5B.*
