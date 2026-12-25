# Water Management Module — Architectural Audit & Implementation Plan

**Status:** Draft for review (Read-only architectural audit completed; no source code, database schema, records, tests, or Git state modified)  
**Target Baseline:** Branch `feat/plant2011-current-integration` @ `fcf570349d04ae948b6aa50cd0782cfc194a1ea3` | Database `utility_dashboard_test` | Alembic revision `0006_telemetry_persistence`

---

## 1. Current Verified System State

### 1.1 Database & Reference Catalog Baseline (`utility_dashboard_test`)
- **Registered plants:** `2011` (`Plant 2011`)
- **Registered telemetry sources:** `SRC-PLANT2011-INFLUX-HIST` (`Plant 2011 Historical InfluxDB Simulator`, `is_active = true`)
- **Registered meters by utility:** `electricity: 31`, **`water: 0`**
- **Active water parameters already present in `measurement_parameters` (`utility_type = 'water'`):**
  - `water_flow_rate` — *Water Flow Rate*, `default_unit_code = 'KL/hr'`, `value_semantics = 'instantaneous'`, `min_valid_value = 0`, `max_valid_value = NULL`, `is_active = true`
  - `total_volume` — *Total Water Volume*, `default_unit_code = 'KL'`, `value_semantics = 'cumulative_register'`, `min_valid_value = 0`, `max_valid_value = NULL`, `is_active = true`
  - `reused_volume` — *Reused Water Volume*, `default_unit_code = 'KL'`, `value_semantics = 'cumulative_register'`, `min_valid_value = 0`, `max_valid_value = NULL`, `is_active = true`
- **Active water-relevant units already present in `engineering_units`:**
  - `volume`: `KL`, `L`
  - `volume_flow_rate`: `KL/hr`, `L/hr`, `L/min`
- **Source telemetry datasets in repository:** Only Plant 2011 Electricity CSV/JSON files exist (`ENERGY_DATA/2011/`). **No water dataset, manifest, or live InfluxDB source exists in the repository.**

### 1.2 Frontend Water Baseline
- `frontend/src/pages/WaterPage.jsx`, `WaterMeterTable.jsx`, `WaterFlowRateChart.jsx`, `WaterConsumptionChart.jsx`, and `WaterSourceConsumptionChart.jsx` currently consume legacy mock data (`frontend/src/data/mock/waterData.js`) via props from `DashboardPage.jsx` (`selectedPlant`, `reportingPeriod`, `baselineRecords`).
- `DashboardPage.jsx` already tracks global plant selection through `PlantSelectionProvider` (`selectedPlantId`) and displays `"Other utility streams: Not configured"` on Overview until real backend telemetry is available.

---

## 2. Architectural Assessment (Answering the 5 Core Questions)

### Question 1 — What existing infrastructure can be reused unchanged?
Most of the backend data layer and API surface is already utility-agnostic and supports `utility_type = 'water'` with zero schema migrations:

1. **PostgreSQL schema & ORM models (Alembic `0006_telemetry_persistence`):**
   - `plants`, `areas`, `equipment`, `telemetry_sources`, `engineering_units`, `measurement_parameters` (`utility_type` check constraint already allows `'water'`), `meters`, `meter_parameters`, `meter_parameter_mappings`, `meter_equipment_links`.
   - `telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `cumulative_register_intervals`, `quarantined_telemetry_records`.
2. **Master-data APIs:**
   - `GET /api/v1/plants`, `GET /api/v1/meters` (`MeterFilters.utility_type='water'`), `POST/PATCH /api/v1/meters`, `POST/GET/PATCH /api/v1/meters/{meter_id}/parameters`, `POST/GET/PATCH .../mappings`, `GET /api/v1/parameters`, `GET /api/v1/units`.
3. **Ingestion, mapping, normalization, validation, and cumulative persistence core:**
   - `telemetry_mapping_resolver.py`, `telemetry_normalization.py` (unit scaling via `conversion_factor` and `conversion_offset`, range bounds, quality statuses), `telemetry_ingestion_pipeline.py`, `telemetry_persistence.py`, `cumulative_register.py` (`reset_policy`, `rollover_threshold_ratio`, `dedup_policy`, `gap_computed`, `no_baseline`, `unresolved`), and `cumulative_persistence.py`.
4. **Instantaneous telemetry query endpoints (`/api/v1/telemetry`):**
   - `GET /plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest`
   - `GET /plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series`
   - `GET /plants/{plant_id}/parameters/{parameter_code}/series`
   - Ready as-is for `water_flow_rate` and raw `total_volume` register readings (all return dynamic `unit_code` and `unit_symbol`).
5. **Cumulative interval ledger endpoint:**
   - `GET /plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals` (keyset pagination, boundary/quality flags, dynamic `unit_code` and `unit_symbol`).
6. **Frontend shared foundations:**
   - `PlantSelectionProvider` (`src/context/PlantSelectionContext.jsx`), `fetchPlantMeters({ plantId, utilityType })`, `fetchLatestTelemetryReading`, `fetchTelemetryTimeSeries`, `fetchMultiMeterTelemetrySeries`, `usePlantMeters`, and `src/utils/telemetryChart.js` (`Asia/Kolkata` formatting, outage gap handling, multi-meter series alignment).

---

### Question 2 — What needs to become utility-independent or configurable?
A small set of components reuse electrical assumptions or `_kwh` naming and must be generalized cleanly without breaking Electricity:

| Layer | Current Electricity Coupling | Required Utility-Independent Change |
|---|---|---|
| **Backend Cumulative Schemas & Queries** | `app/schemas/telemetry_query.py` (`_MeterPeriodConsumptionBodyBase.consumption_kwh`, `MultiMeterPeriodConsumptionResult.plant_total_kwh`, `selected_meters_total_kwh`) and `app/services/cumulative_queries.py` use `_kwh` field names even though `unit_code` and `unit_symbol` are resolved dynamically from `MeterParameter.target_unit_code`. (`QualityStatus` is also imported from `app.schemas.electricity_measurement`.) | Add utility-neutral numeric fields (`consumption_value`, `plant_total_value`, `selected_meters_total_value`) alongside existing `*_kwh` fields (populated conditionally when `unit_code == "kWh"` or preserved as deprecated aliases for backward compatibility with existing Electricity consumers and tests). |
| **Backend CSV Replay & CLI Scripts** | `app/services/telemetry_csv_replay.py` defines a Plant 2011 electricity identity guard (`PLANT_2011_CLARIFIED_METER_IDENTITIES`); `backend/scripts/` (`register_plant_2011_energy_parameters.py`, `run_plant_2011_historical_ingestion.py`, `derive_plant_2011_cumulative_intervals.py`) target `ENERGY_DATA/2011` and electricity scopes. | Keep the `(time_utc, measurement, meter_id, meter_name, field, value, other_tags_json)` adapter contract, and generalize dataset path, telemetry source, meter identity checks, and utility/parameter scope rather than duplicating pipeline code. |
| **Frontend Telemetry API Client (`src/api/telemetry.js`)** | Defaults `plantId = "2011"`, `utilityType = "electricity"`, `parameterCode = "energy_consumption"`; normalizes only `consumption_kwh`, `plant_total_kwh`, `selected_meters_total_kwh`; exports `APPROVED_PLANT_2011_PARAMETERS`. | Read `consumption_value ?? consumption_kwh` (and total equivalents) in normalizers; decouple default `utilityType` / parameter catalogs so modules pass explicit parameter definitions (`water_flow_rate`, `total_volume`). |
| **Frontend Telemetry Hooks (`src/hooks/usePlantTelemetry.js`, `src/hooks/useCumulativeEnergy.js`)** | `usePlantTelemetry` falls back to `PLANT_2011_HISTORICAL_WINDOW` when `startTimeUtc`/`endTimeUtc` are omitted (`resolveWindowFromLatest` only probes the first meter/parameter pair); `useCumulativeEnergy` defaults to `energy_consumption`. | Make default window behavior configurable (require explicit bounds or resolve from latest timestamps across configured parameters without falling back to Plant 2011 Electricity's Dec 2026 window for Water); generalize `useCumulativeEnergy` into a reusable `useCumulativeConsumption` hook accepting `{ parameterCode, unitLabel }`. |
| **Frontend Chart & Cumulative UI** | `ElectricalTrendChart.jsx` uses Recharts generically (`title`, `unit`, `seriesList`, `thresholds`) but has electrical file/CSS naming; `CumulativeEnergySection.jsx` hardcodes `PLANT_2011_CUMULATIVE_ARCHIVE_SPAN` and `kWh` labels. | Extract/alias a shared `TelemetryTrendChart` (preserving `ElectricalTrendChart` exports) and parameterize cumulative period UI labels/units (`KL`, `m³`, etc.) and period options (live/selected dates vs archive-only span). |
| **Frontend Page Wiring (`DashboardPage.jsx`)** | Passes legacy `selectedPlant` name, `reportingPeriod`, and `baselineRecords` props to `<WaterPage />` instead of centralized `plantId = selectedPlantId`. | Pass `key={selectedPlantId || "no-plant"}` and `plantId={selectedPlantId}` (matching `<ElectricityPage />`), removing dependence on `mock/waterData.js`. |

---

### Question 3 — What water-specific implementation is required?
Only genuinely water-domain concerns need new code:

1. **Water parameter & meter registration tooling (once meter specs are supplied):**
   - Idempotent script/config registering plant water meters (`utility_type = 'water'`, `meter_role` / `scope_type`), `meter_parameters` (`water_flow_rate`, `total_volume`, and `reused_volume` if recycled streams exist), and `meter_parameter_mappings` from the verified source field names and scaling factors.
2. **Water telemetry ingestion & cumulative interval derivation run:**
   - Reuse the existing ingestion pipeline + `CumulativeRegisterCalculation` service (or live adapter when SCADA/InfluxDB is wired) for water CSV/source data and derive `cumulative_register_intervals` for `total_volume` (and `reused_volume` if applicable).
3. **Frontend Water API/config & dashboard (`WaterPage.jsx` replacement):**
   - Replace `mock/waterData.js` imports in `WaterPage.jsx` with:
     - `usePlantMeters({ plantId, utilityType: "water" })`
     - Instantaneous `water_flow_rate` series + latest KPI cards (`usePlantTelemetry`)
     - Cumulative `total_volume` period consumption + interval ledger (`useCumulativeConsumption`)
   - Explicit empty/unconfigured state when a plant has `0` registered water meters (instead of displaying fabricated legacy values).
   - Preserved Milestone 6 E1/E2/E3 data-quality semantics: `no_baseline`, `gap_computed`, `is_continuous_verified`, `quality_warnings`, `observed_span` vs `strict` boundaries, and **no plant-wide water balance / total KPI until source hierarchy & fresh-vs-reused meter roles are confirmed**.
4. **Tests:**
   - Backend tests verifying utility-neutral consumption fields (`consumption_value`, `selected_meters_total_value`, `plant_total_value`) alongside backward-compatible `*_kwh` fields for both `kWh` and `KL` cumulative parameters.
   - Frontend unit/controller tests for `WaterPage` (unconfigured plant empty state, flow-rate time-series + cumulative `total_volume` KPI/ledger states, and meter selection).

---

### Question 4 — What actual source data and engineering information are missing?
Master-data registration and data ingestion for Water are **blocked** until the plant engineering team confirms the following inputs (none of these should be assumed or invented):

1. **Source telemetry dataset or live connection details:**
   - Historical Water CSV + JSON manifest (matching simulator contract or exported format) **or** InfluxDB/SCADA measurement, tags, and bucket/polling configuration.
2. **Water meter inventory:**
   - Authoritative meter IDs, meter names, plant association (`plant_id`), `area_id`/`equipment_id`, `meter_role` (e.g., main municipal/borewell incomer vs WTP/RO/ETP vs process/cooling sub-meter), and whether any meter is `fresh` vs `reused` vs `effluent`.
3. **Source field mappings & engineering units:**
   - Exact source `measurement` and `field` names for Flow Rate and Cumulative Totalizer per meter.
   - Raw unit emitted by each sensor/PLC (e.g., `KL/hr` vs `L/min` vs `m³/hr` for flow; `KL` vs `L` vs `m³` for totalizer) and any pulse factor / `conversion_factor` / `conversion_offset`.
   - Note: if raw meters report in `m³` or `m³/hr`, verify whether `engineering_units` needs `m3` / `m3/hr` added (currently `KL`, `L`, `KL/hr`, `L/hr`, `L/min` exist; `1 m³ = 1 KL`).
4. **Cumulative totalizer register behavior:**
   - `register_max_value` and `rollover_threshold_ratio` (if rollover handling is needed), `reset_policy` (`flag_unavailable` unless explicitly specified otherwise), `dedup_policy`, and expected telemetry sampling cadence (`expected_interval_seconds`).
5. **Water-balance & analytical rules (if/when Overview or MNF/Leakage is added):**
   - Hierarchy/aggregation rules (`include_in_plant_total` equivalent for fresh intake vs recycled water so sub-meters are never double-counted into plant intake).
   - Non-operating / night-shift schedule windows before implementing Minimum Night Flow (MNF) / leakage diagnostics.

---

### Question 5 — What is the smallest practical implementation scope?
Keep the first Water release tightly scoped to the two confirmed parameters (**Flow rate** `water_flow_rate` and **Cumulative totalizer** `total_volume`) using a **two-phase incremental delivery**:

#### Phase W1 — Utility-Neutral Foundations & Honest Empty-State Wiring (Can proceed immediately, zero invented data)
1. **Backend schema & query generalization (backward-compatible):**
   - Add `consumption_value`, `plant_total_value`, and `selected_meters_total_value` to `MeterPeriodConsumptionResult` and `MultiMeterPeriodConsumptionResult` (while keeping `*_kwh` populated when `unit_code == "kWh"` so existing Electricity API contracts and tests remain untouched).
   - Add focused backend tests with a non-`kWh` (`KL`) test fixture proving `total_volume` consumption and multi-meter totals serialize cleanly under `consumption_value` / `selected_meters_total_value` with `unit_code = "KL"`.
2. **Frontend API & hook generalization + honest Water tab:**
   - Generalize `telemetry.js` consumption normalizers (`consumption_value ?? consumption_kwh`) and hook defaults (`usePlantTelemetry` / `useCumulativeConsumption`) to accept utility/parameter configuration without hardcoding `Plant 2011` Electricity archive windows.
   - Wire `DashboardPage.jsx` `<WaterPage plantId={selectedPlantId} />` and update `WaterPage.jsx` to query `GET /api/v1/meters?plant_id={id}&utility_type=water`.
   - When 0 water meters are registered (current Plant 2011 state), render a clear, truthful **"No water meters configured for this plant"** empty state rather than `mock/waterData.js` demo charts, and keep Overview Water summary withheld (`Not configured`).
   - *(Deferred from W1: `reused_volume`, MNF/leakage analytics, plant-wide water balance totals, and Water Overview KPIs until real data + hierarchy exist.)*

#### Phase W2 — Data-Dependent Water Onboarding & Live Water Dashboard (Blocked until Section 4 engineering inputs arrive)
1. Audit supplied Plant Water CSV/source data (data types, units, gaps, resets, negative/corrupt registers — analogous to Milestone 5C/6 Step 1).
2. Register verified water meters, `meter_parameters` (`water_flow_rate`, `total_volume`), and `meter_parameter_mappings` (only adding `m3`/`m3/hr` units if source units require it).
3. Ingest validated water telemetry via the existing pipeline and derive `cumulative_register_intervals` for `total_volume`.
4. Enable the full `WaterPage.jsx` views over real backend data:
   - Registered Water Meter selector
   - Instantaneous `water_flow_rate` KPIs & trend/comparison chart (reusing the `TelemetryTrendChart` pattern)
   - Period `total_volume` cumulative consumption cards (`strict` vs `observed_span`) & cursor-paginated interval ledger with full data-quality badges
   - End-to-end backend + frontend verification.

---

## 3. Summary Checklist for Review

- **Can we reuse the Electricity backend database schema, ingestion pipeline, normalization, and cumulative engine unchanged?** Yes.
- **Do any database migrations appear necessary for Phase W1/W2?** No (`0006_telemetry_persistence` already supports `utility_type = 'water'`, `total_volume`, and `water_flow_rate`).
- **What is the only backend API contract gap?** Adding utility-neutral consumption value fields (`consumption_value`, `selected_meters_total_value`, `plant_total_value`) alongside existing `*_kwh` fields in `telemetry_query.py` / `cumulative_queries.py`.
- **What blocks end-to-end Water data onboarding today?** Absence of Water telemetry source files/stream, authoritative Water meter inventory, source field/unit definitions, and register specifications.
