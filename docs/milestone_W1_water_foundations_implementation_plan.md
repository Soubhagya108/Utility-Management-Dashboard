# Milestone W1 — Water Management Foundations Implementation Plan

**Status:** Plan Only (Pending Review — No code, schema, database, synthetic data, or Git changes executed)  
**Prerequisite References:**  
- [water_management_implementation_plan.md](./water_management_implementation_plan.md) (Phase W1 / W2 roadmap)  
- [synthetic_water_dataset_specification.md](./synthetic_water_dataset_specification.md) & [synthetic_water_dataset_stage_s2_report.md](./synthetic_water_dataset_stage_s2_report.md)  
**System Baseline:** Branch `feat/plant2011-current-integration` @ `eda20855e13e2082841f04526613876778e816af` | Database `utility_dashboard_test` (`0006_telemetry_persistence`, `31` electricity meters, `0` water meters)

---

## 1. Existing Architecture Findings

### 1.1 Backend Telemetry & Cumulative Query Layer
1. **Reusable Unchanged:**
   - **Database schema & models (`0006_telemetry_persistence`):** `MeasurementParameter.utility_type` already includes `'water'`; `water_flow_rate` (`KL/hr`, `instantaneous`), `total_volume` (`KL`, `cumulative_register`), and `reused_volume` (`KL`, `cumulative_register`) are already active in PostgreSQL alongside active units `KL`, `L`, `KL/hr`, `L/hr`, `L/min`.
   - **Master-data APIs (`backend/app/api/v1/endpoints/meters.py`, `plants.py`, `parameters.py`, `units.py`):** `GET /api/v1/meters` already filters dynamically by `plant_id` and `utility_type` (`MeterFilters`).
   - **Instantaneous telemetry (`backend/app/services/telemetry_queries.py`):** `get_latest_telemetry_reading`, `get_telemetry_time_series`, and `get_multi_meter_telemetry_series` are utility-agnostic and return dynamic `unit_code` and `unit_symbol`.
   - **Cumulative interval ledger (`backend/app/schemas/telemetry_query.py`, `backend/app/services/cumulative_queries.py`):** `CumulativeIntervalLedgerItem` (`consumption_delta`, `unit_code`, `unit_symbol`) and `CumulativeIntervalLedgerResult` are already utility-neutral.
2. **Electricity-Coupled / Needs Generalization:**
   - `backend/app/schemas/telemetry_query.py`:
     - `_MeterPeriodConsumptionBodyBase` (`line 150`) defines `consumption_kwh: Decimal | None` (inherited by `MeterPeriodConsumptionResult` and `MultiMeterPeriodConsumptionItem`), even though `unit_code` and `unit_symbol` are resolved dynamically from `MeterParameter.target_unit_code`.
     - `MultiMeterPeriodConsumptionResult` (`lines 286, 295`) defines `plant_total_kwh` and `selected_meters_total_kwh` without top-level `unit_code` / `unit_symbol` or utility-neutral numeric fields.
     - Note: `line 14` imports `QualityStatus` from `app.schemas.electricity_measurement` (`"valid" | "stale" | "missing" | "offline" | "invalid"`). Functional at runtime; keep untouched in W1 to minimize diff and avoid unrelated import churn.
   - `backend/app/services/cumulative_queries.py`:
     - `_build_unavailable_item` (`line 317`), `_evaluate_meter_period_from_intervals` (`line 686`), and `get_multi_meter_period_consumption` (`lines 1515–1570`) read/write `consumption_kwh`, `plant_total_kwh`, and `selected_meters_total_kwh`, and `_SELECTED_TOTAL_NOTE` (`line 88`) mentions `plant_total_kwh`.
   - `backend/app/api/v1/endpoints/telemetry.py`:
     - Route docstrings (`lines 410, 515–518`) describe cumulative endpoints as energy/kWh specific (`plant_total_kwh`).

### 1.2 Frontend API, Hooks, Dashboard & Existing Tests
1. **Reusable Unchanged:**
   - `PlantSelectionProvider` (`frontend/src/context/PlantSelectionContext.jsx`) & `normalizePlantId` (`frontend/src/utils/plantSelection.js`).
   - `fetchPlantMeters`, `fetchLatestTelemetryReading`, `fetchTelemetryTimeSeries`, `fetchMultiMeterTelemetrySeries`, `fetchCumulativeIntervals` in `frontend/src/api/telemetry.js`.
   - `usePlantMeters` in `frontend/src/hooks/usePlantTelemetry.js` (already accepts `utilityType`).
   - `frontend/src/utils/telemetryChart.js` (`Asia/Kolkata` formatting, outage gap breaks, negative-preserving Y-axis domain).
2. **Electricity-Coupled / Needs Generalization:**
   - `frontend/src/api/telemetry.js`:
     - `normalizePeriodConsumptionBody` (`lines 562–566`) only reads `record.consumption_kwh` (`consumptionKwh`, `consumptionKwhRaw`).
     - `fetchMultiMeterPeriodConsumption` (`lines 811–817`) only reads `response.plant_total_kwh` and `response.selected_meters_total_kwh`.
     - Exports default `PLANT_2011_ID = "2011"`, `utilityType = "electricity"`, `CUMULATIVE_ENERGY_PARAMETER_CODE = "energy_consumption"`.
   - `frontend/src/hooks/usePlantTelemetry.js`:
     - `createPlantTelemetryController` / `usePlantTelemetry` (`lines 157–210`) defaults `parameterCodes = APPROVED_PLANT_2011_PARAMETER_CODES` and silently falls back to `PLANT_2011_HISTORICAL_WINDOW` (`2026-12-20T07:08:26Z..2026-12-21T07:08:26Z`) whenever `startTimeUtc`/`endTimeUtc` are omitted (or `resolveWindowFromLatest` finds no readings on the first meter/parameter pair).
   - `frontend/src/hooks/useCumulativeEnergy.js`:
     - Controller/hook defaults `plantId = PLANT_2011_ID` and `parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE` (`energy_consumption`), though callers can override both (`parameterCode` is passed through dynamically).
   - `frontend/src/pages/DashboardPage.jsx`:
     - Mounts `<WaterPage selectedPlant={safePlantProp} reportingPeriod={selectedPeriod} baselineRecords={baselineRecords} />` (`lines 574–585`) instead of passing centralized `key={selectedPlantId || "no-plant"}` and `plantId={selectedPlantId}` like `<ElectricityPage />` (`lines 569–572`).
     - Overview (`OVERVIEW_PLACEHOLDER_UTILITIES`, `lines 68–72, 456–472`) renders static `"Unavailable"` / `"Backend telemetry not configured"` cards for Water, Compressed air, Gas, Diesel/DG.
   - `frontend/src/pages/WaterPage.jsx` & legacy mock assets:
     - Currently imports `src/data/mock/waterData.js`, `src/data/mock/baselineData.js`, and legacy mock chart/table widgets, rendering fabricated snapshots regardless of PostgreSQL plant/meter state.
     - `frontend/src/pages/GlobalPlantSelector.test.js` (`line 148`) SSR-renders `WaterPage` with legacy `{ selectedPlant: "Plant 2011", reportingPeriod: "Today" }`.
     - `frontend/src/data/mock/mockKpiSafety.test.js` (`line 4, 17–23`) imports `getWaterKpis` directly from `src/data/mock/waterData.js`.

---

## 2. Exact Files Proposed for Modification

### Backend
- `backend/app/schemas/telemetry_query.py` *(Modify)*
- `backend/app/services/cumulative_queries.py` *(Modify)*
- `backend/app/api/v1/endpoints/telemetry.py` *(Modify — docstring/summary clarification only)*
- `backend/tests/test_cumulative_queries.py` *(Modify — add `total_volume`/`KL` tests)*
- `backend/tests/test_cumulative_queries_api.py` *(Modify — add response-contract assertions)*

### Frontend
- `frontend/src/api/telemetry.js` *(Modify)*
- `frontend/src/api/telemetry.test.js` *(Modify)*
- `frontend/src/hooks/usePlantTelemetry.js` *(Modify — window fallback guard & utility-safe defaults)*
- `frontend/src/hooks/useCumulativeEnergy.js` *(Modify — add utility-neutral hook/alias `useCumulativeConsumption` & optional default-free parameter requirement without altering `useCumulativeEnergy` signature)*
- `frontend/src/pages/DashboardPage.jsx` *(Modify — pass `plantId={selectedPlantId}` to `<WaterPage />`)*
- `frontend/src/pages/WaterPage.jsx` *(Modify — remove `mock/waterData.js` imports; wire `usePlantMeters({ plantId, utilityType: "water" })` + `performance-status-banner` empty/loading/error/plant-required states)*
- `frontend/src/pages/WaterPage.css` *(Modify — add status-banner/readiness styling consistent with `ElectricityPage.css`)*
- `frontend/src/pages/GlobalPlantSelector.test.js` *(Modify — test `WaterPage` with `PlantSelectionProvider` & empty-meter state)*
- `frontend/src/pages/WaterPage.test.js` *(Create — focused tests for Water readiness states and absence of mock/synthetic leakage)*

*(Note: `frontend/src/data/mock/waterData.js` is NOT deleted in W1 so `mockKpiSafety.test.js` keeps passing unchanged, while `WaterPage.jsx` completely stops using it.)*

---

## 3. Proposed Implementation Stages

### Stage W1A — Backend Utility-Neutral Cumulative Value Fields
1. Add additive utility-neutral fields to `backend/app/schemas/telemetry_query.py`:
   - On `_MeterPeriodConsumptionBodyBase`: `consumption_value: Decimal | None = Field(default=None, max_digits=24, decimal_places=8, allow_inf_nan=False)`.
   - On `MultiMeterPeriodConsumptionResult`:
     - `unit_code: str | None = Field(default=None, min_length=1, max_length=32)`
     - `unit_symbol: str | None = Field(default=None, min_length=1, max_length=32)`
     - `plant_total_value: Decimal | None = Field(default=None, max_digits=24, decimal_places=8, allow_inf_nan=False)`
     - `selected_meters_total_value: Decimal | None = Field(default=None, max_digits=24, decimal_places=8, allow_inf_nan=False)`
2. Update `backend/app/services/cumulative_queries.py`:
   - Always populate `consumption_value = consumption_total` and `selected_meters_total_value = selected_total_value`.
   - Set `unit_code` / `unit_symbol` on `MultiMeterPeriodConsumptionResult` when all requested meters share a single unit (otherwise `None` when unit-mismatched/unavailable).
   - Keep `consumption_kwh` / `selected_meters_total_kwh` populated **only when `unit_code == "kWh"`** (otherwise `None`) so Electricity responses stay 100% unchanged while `KL` / `m³` parameters never misreport kiloliters under `_kwh` keys.
   - Keep `plant_total_value = None` and `plant_total_kwh = None` (`plant_total_status = "blocked_pending_sld"`).
3. Update OpenAPI docstrings in `backend/app/api/v1/endpoints/telemetry.py`.
4. Add unit/integration tests in `test_cumulative_queries.py` and `test_cumulative_queries_api.py` covering `total_volume` (`KL`) alongside existing `energy_consumption` (`kWh`) regression checks.

### Stage W1B — Frontend Telemetry API & Hook Generalization
1. Update `frontend/src/api/telemetry.js`:
   - In `normalizePeriodConsumptionBody`, compute `consumptionValue = parseNullableDecimal(record.consumption_value ?? record.consumption_kwh)` (and `consumptionValueRaw`) while keeping `consumptionKwh` / `consumptionKwhRaw` intact for existing Electricity callers.
   - In `fetchMultiMeterPeriodConsumption`, populate `plantTotalValue`, `selectedMetersTotalValue`, `unitCode`, and `unitSymbol` alongside `plantTotalKwh` and `selectedMetersTotalKwh`.
2. Update `frontend/src/hooks/usePlantTelemetry.js`:
   - Add an explicit option (e.g., `fallbackToArchiveWindow = true` for backward compatibility, or explicit `defaultWindow = PLANT_2011_HISTORICAL_WINDOW` default that non-Electricity callers can pass as `null`) so Water callers never query `Plant 2011` Electricity's `2026-12-20..21` archive timestamps when no window or latest telemetry sample exists (emitting `status: "empty"` instead).
3. Update `frontend/src/hooks/useCumulativeEnergy.js`:
   - Export utility-neutral `createPeriodConsumptionController` / `useCumulativeConsumption` aliases supporting `parameterCode` cleanly without breaking existing `useCumulativeEnergy.test.js` or `CumulativeEnergySection.jsx`.
4. Extend `frontend/src/api/telemetry.test.js` to cover utility-neutral `consumption_value` / `KL` payloads AND `consumption_kwh` fallback payloads.

### Stage W1C — Dashboard & Truthful Empty-State `WaterPage` Integration
1. Update `frontend/src/pages/DashboardPage.jsx`:
   - Render `<WaterPage key={selectedPlantId || "no-plant"} plantId={selectedPlantId} />`.
   - Keep Overview `OVERVIEW_PLACEHOLDER_UTILITIES` Water card displaying `"Unavailable"` / `"Backend telemetry not configured"` (`0` water meters currently exist in PostgreSQL).
2. Refactor `frontend/src/pages/WaterPage.jsx` + `WaterPage.css`:
   - Resolve active plant from `propPlantId` or `useOptionalPlantSelection()` (`PlantSelectionProvider`).
   - Query `usePlantMeters({ plantId: activePlantId, utilityType: "water", enabled: Boolean(activePlantId) })` against `GET /api/v1/meters`.
   - Render clear status banners matching `ElectricityPage.jsx` conventions:
     - `!activePlantId`: `"Plant selection required"`
     - `meters.status === "loading"`: `"Loading {plantName} water meters"`
     - `meters.status === "error"`: error message + Retry button
     - `meters.status === "empty"` (current Plant 2011 state): `"Water telemetry not configured for {plantName}"` explaining `0` active water meters exist in PostgreSQL and no mock/synthetic values are substituted
     - `meters.status === "success"` (forward-ready for future registered meters): render registered water meter selector cards/chips and explicit notice that Water telemetry series/consumption panels activate once Water parameters & telemetry are onboarded (Phase W2).
3. Update `GlobalPlantSelector.test.js` and create `WaterPage.test.js` verifying all readiness states and confirming zero legacy mock names (`Chakan`, `Vithalapur`, `Pune`, `WATER_DEMO_SNAPSHOT_TIMESTAMP`) or synthetic readings appear.

---

## 4. API Compatibility Strategy

- **Strict Additive Evolution (`extra="forbid"` safe):** Pydantic response models use `ConfigDict(extra="forbid")`; existing schemas in `telemetry_query.py` only add optional defaulted fields (`consumption_value`, `plant_total_value`, `selected_meters_total_value`, and `MultiMeterPeriodConsumptionResult.unit_code` / `unit_symbol`) without renaming or removing `consumption_kwh`, `plant_total_kwh`, or `selected_meters_total_kwh`.
- **Unit-Honest Backward Compatibility:**
  - When `unit_code == "kWh"`, **both** `consumption_kwh` and `consumption_value` (and selected-meter totals) carry identical `Decimal` values. Existing Electricity API consumers and existing test assertions continue passing unmodified.
  - When `unit_code != "kWh"` (e.g., `"KL"` for `total_volume`), `consumption_value` / `selected_meters_total_value` carry the `Decimal` value, `unit_code`/`unit_symbol` identify `"KL"`, and `*_kwh` stay `None` so kiloliters are never mislabelled as kWh.
- **No New Endpoints or Breaking Path Changes:** All existing `/api/v1/telemetry/...` and `/api/v1/meters` routes keep identical URLs, HTTP status codes, and query parameters.

---

## 5. Frontend Integration Strategy

- **Zero Impact on Electricity:** `ElectricityPage.jsx`, `CumulativeEnergySection.jsx`, `OverviewElectricitySection.jsx`, and `useCumulativeEnergy` preserve identical exports, default `PLANT_2011_*` constants, and UI behavior.
- **Fallback-Safe Consumption Parsing:** Normalizers in `telemetry.js` evaluate `consumption_value ?? consumption_kwh` (and `selected_meters_total_value ?? selected_meters_total_kwh`), tolerating either field order and storing `unitCode` / `unitSymbol` cleanly.
- **No Cross-Utility Window Leakage:** Passing `defaultWindow: null` (or `fallbackToArchiveWindow: false`) for Water prevents `usePlantTelemetry` from querying Plant 2011 Electricity's Dec 2026 archive timestamps if Water telemetry spans a different date range later.
- **Honest "Not Configured" First:** Until real Plant 2011 (or approved synthetic test-harness) water meters and telemetry are onboarded under a separate approved milestone, `WaterPage.jsx` displays registered backend state (`0` meters $\to$ not configured) instead of `mock/waterData.js` demo data or synthetic CSV numbers.

---

## 6. Testing & Regression Requirements

Before closing Milestone W1 (after explicit approval to implement), all existing and new checks must run and pass:
1. **Backend:**
   - `.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py -v` (confirm all existing Electricity cumulative tests pass + new `total_volume` / `KL` assertions pass)
   - `.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_queries.py tests/test_telemetry_queries_api.py -v`
2. **Frontend:**
   - `npm test` (must pass `ElectricityPage.test.js`, `GlobalPlantSelector.test.js`, `telemetry.test.js`, `useCumulativeEnergy.test.js`, `mockKpiSafety.test.js`, `overviewElectricity.test.js`, plus new `WaterPage.test.js`)
   - `npm run lint` (`0` ESLint errors/warnings)
   - `npm run build` (clean Vite production bundle)
3. **Database & Git Integrity:**
   - Confirm `utility_dashboard_test` counts and Alembic revision (`0006_telemetry_persistence`) remain untouched (backend tests run against isolated fixture DB / mocked DB helpers per existing test suite conventions).

---

## 7. Explicit Out-of-Scope Items

1. Creating any separate Water microservice, router prefix (`/api/v1/water/...`), or duplicate ingestion/query pipeline.
2. Introducing new Alembic database migrations (`0007+`).
3. Registering synthetic Water meters (`SIM-WTR-M01..M06`) in `utility_dashboard_test` or any live/plant database.
4. Ingesting `synthetic_data/water_pilot_v1/*.csv` into PostgreSQL or connecting any UI component directly to CSV files.
5. Displaying synthetic Water values as real Plant 2011 readings on `WaterPage.jsx` or Overview.
6. Modifying Electricity KPI rules, thresholds, charts, archive presets, or `ElectricityPage.jsx`.
7. Implementing live Water flow/totalizer charts, interval ledger tables, water-balance aggregations, reused-water KPIs, or Overview Water telemetry cards (all belong to Phase W2 after telemetry onboarding).
8. Committing or pushing changes to Git.

---

## 8. Risks & Unresolved Dependencies

1. **Test Schema Exact-Dict Equality Risk (Low):** Any backend unit test asserting exact `.model_dump()` keys on `MeterPeriodConsumptionResult` or `MultiMeterPeriodConsumptionResult` will see the new additive `*_value` / `unit_code` fields and would require updating expected keys in `test_cumulative_queries.py` / `test_cumulative_queries_api.py`.
2. **Legacy Mock Test Coupling (Low, Mitigated):** `GlobalPlantSelector.test.js` line 148 currently passes legacy `{ selectedPlant: "Plant 2011" }` props to `WaterPage`, and `mockKpiSafety.test.js` tests `mock/waterData.js` directly. Updating `GlobalPlantSelector.test.js` to provide `PlantSelectionProvider` context for `WaterPage` while leaving `mock/waterData.js` untouched prevents collateral test breakage.
3. **Downstream Phase W2 Blockers (External Engineering Inputs):** Onboarding operational Water telemetry (real plant or isolated test DB) still depends on confirmed plant water meter IDs, roles (`fresh` vs `reused` vs `sub_feeder`), source tags/measurements, raw units (`KL/hr` vs `L/min` vs `m³/hr`), totalizer reset/rollover parameters, and water-balance SLD rules.
