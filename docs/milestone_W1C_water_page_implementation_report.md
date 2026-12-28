# Milestone W1C — Water Page Registration Integration Report

**Status:** Implemented & Verified (Stopped after W1C for review; Milestone W1 complete pending review)  
**Approved Plan:** [milestone_W1_water_foundations_implementation_plan.md](./milestone_W1_water_foundations_implementation_plan.md) (Stage W1C)  
**Prerequisite Reports:** [milestone_W1A_backend_implementation_report.md](./milestone_W1A_backend_implementation_report.md), [milestone_W1B_frontend_implementation_report.md](./milestone_W1B_frontend_implementation_report.md)

---

## 1. Files Modified / Created

1. `frontend/src/pages/DashboardPage.jsx` — Replaced legacy `selectedPlant`, `reportingPeriod`, and `baselineRecords` props on `<WaterPage />` with centralized `key={selectedPlantId || "no-plant"}` and `plantId={selectedPlantId}`. Kept Overview behavior unchanged (`Water` remains `"Unavailable"` / `"Backend telemetry not configured"`).
2. `frontend/src/pages/WaterPage.jsx` — Removed all `mock/waterData.js` and `mock/baselineData.js` dependencies and legacy demo charts/tables. Wired `WaterPage` to `useOptionalPlantSelection()` and `usePlantMeters({ plantId: activePlantId, utilityType: "water", enabled: Boolean(activePlantId) })` with `WaterPageView` rendering all honest registry states.
3. `frontend/src/pages/WaterPage.css` — Added `.water-status-banner` (`is-unconfigured`, `is-loading`, `is-error`, `is-empty`, `is-info`), `.water-retry-button`, `.water-meter-grid`, and `.water-meter-card` styles.
4. `frontend/src/pages/GlobalPlantSelector.test.js` — Updated `WaterPage` SSR test cases to verify centralized `PlantSelectionContext` propagation (`Plant 2011` and no-plant states) and confirm zero legacy mock plants (`Chakan`) or `DEMO SNAPSHOT` text appear.
5. `frontend/src/pages/WaterPage.test.js` *(Created)* — Added SSR and controller unit tests covering plant propagation, Overview non-regression, no plant selected, loading, error + retry, empty inventory, registered meter display without invented readings, and `createPlantMetersController` `utility_type=water` flows.

*(Preserved untouched: `frontend/src/data/mock/waterData.js` so `frontend/src/data/mock/mockKpiSafety.test.js` and unrelated mock consumers continue passing.)*

---

## 2. Plant Selection Integration

- `DashboardPage.jsx` passes `key={selectedPlantId || "no-plant"}` and `plantId={selectedPlantId}` directly to `<WaterPage />`, matching `<ElectricityPage />`.
- `WaterPage.jsx` resolves `activePlantId` from `propPlantId` or `useOptionalPlantSelection()` without creating any independent plant selector or falling back silently to `"2011"` when no plant is selected.

---

## 3. Meter Inventory Integration (`GET /api/v1/meters`)

- `WaterPage.jsx` invokes `usePlantMeters({ plantId: activePlantId, utilityType: "water", enabled: Boolean(activePlantId) })` and reads `meters.data?.items`.
- `WaterPage.test.js` also verified `createPlantMetersController` sends `plant_id={id}&utility_type=water` and transitions cleanly across `idle` (disabled without `plantId`), `loading`, `empty`, `error`, retry, and `success` (note: controller testing caught and fixed reading `meters.data?.items` rather than treating `meters.data` as a bare array).

---

## 4. UI States Implemented (`WaterPageView`)

- **No plant selected (`!activePlantId`):** Renders `"No plant selected"` context header and `"Plant selection required"` banner prompting selection from the top header.
- **Loading (`meters.status === "loading"`):** Displays `"Loading {plantName} water meters"` referencing `GET /api/v1/meters?plant_id={plantId}&utility_type=water`.
- **Error (`meters.status === "error"`):** Displays `"Unable to load {plantName} water meters"`, the backend error message, and an interactive `"Retry"` button bound to `meters.refetch`.
- **Empty inventory (`meters.status === "empty"`):** Displays `"0 registered"` and `"Zero active Water meters registered for {plantName}"` with zero fake charts, KPIs, or totals.
- **Registered meters (`meters.status === "success"`):** Displays `"N active"` and actual registered Water meters (`meterId`, `meterName`, `scopeType`, `meterRole`, `parentMeterId`) while explicitly stating that telemetry charts and cumulative consumption panels wait for Phase W2 source mapping and telemetry onboarding (no invented readings).

---

## 5. Mock-Data Dependencies Removed

- Removed imports of `getWaterConsumptionReadings`, `getWaterFlowRateReadings`, `getWaterKpis`, `getWaterMeterRows`, `getWaterSources`, `WATER_DEMO_SNAPSHOT_TIMESTAMP` (`mock/waterData.js`), `getApplicableBaseline` (`mock/baselineData.js`), `HistoricalConsumptionAnalytics`, `WaterConsumptionChart`, `WaterFlowRateChart`, `WaterSourceConsumptionChart`, and `WaterMeterTable` from `WaterPage.jsx`.
- Left `frontend/src/data/mock/waterData.js` intact for `mockKpiSafety.test.js`.
- Verified `DashboardPage.jsx` Overview `Water` card and `Other utility streams` indicator remain unchanged (`Backend telemetry not configured` / `Unavailable`).

---

## 6. Test, Lint & Build Results (`frontend/`)

1. **`npm.cmd test` (`node --test`):** **`106 passed, 0 failed, 0 skipped`** (`6286.35ms`).
   - All existing suites (`ElectricityPage.test.js`, `OverviewElectricitySection`, `telemetry.test.js`, `useCumulativeEnergy.test.js`, `mockKpiSafety.test.js`, updated `GlobalPlantSelector.test.js`) passed alongside new tests in `WaterPage.test.js`.
2. **`npm.cmd run lint` (`eslint .`):** Exited `0` (zero errors/warnings).
3. **`npm.cmd run build` (`vite build`):** Exited `0` (`2,843` modules transformed in `3.46s`; `WaterPage` bundle chunk built cleanly at `6.34 kB`).

---

## 7. Backend & Database Non-Interference

- Zero backend files modified in W1C.
- Zero synthetic dataset files or Electricity behavior modified in W1C.
- `utility_dashboard_test` (`0006_telemetry_persistence`) read-only verification confirmed unchanged baseline counts (`plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `telemetry_ingestion_jobs=5`, `telemetry_source_observations=5951`, `normalized_telemetry_samples=5951`, `cumulative_register_intervals=639`, `quarantined_telemetry_records=50`).
- Zero Git commits or pushes performed.

---

## 8. Remaining Limitations

1. Because `utility_dashboard_test` currently has `0` registered active Water meters, `WaterPage.jsx` displays the empty-inventory state on live Plant 2011 until Phase W2 meter/parameter onboarding occurs; live multi-meter Water inventory rendering in the UI is verified via React SSR and controller mocks (`WaterPage.test.js`), while interactive browser DOM testing remains unexecuted without Chrome DevTools.
2. Live `water_flow_rate` charts, `total_volume` cumulative consumption panels, interval ledgers, and Overview Water KPI cards remain deferred to Phase W2 pending real plant Water specifications and telemetry onboarding.
