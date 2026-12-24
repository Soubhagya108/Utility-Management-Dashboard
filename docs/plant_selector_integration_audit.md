# Plant Selector Integration Audit Report

- **Date:** 2026-12-23
- **Mode:** Strictly Read-Only Audit (zero code edits, zero database changes, zero dependency changes, zero Git commits/pushes)
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted Milestone 5C–5F working-tree files untouched)

---

## 1. Executive Summary

Manual testing showed that the main **Overview** plant selector displays only `Chakan`, `Vithalapur`, and `Pune`, uses legacy demo data, and does not produce the expected backend-driven dashboard update, while the **Electricity** page already displays live database-backed telemetry for **Plant 2011 (`plant_id="2011"`)**.

Investigation of the React codebase, FastAPI routes, and PostgreSQL confirms that this behavior is caused by **five compounding architectural gaps rather than a broken `<select>` DOM event handler**:
1. The Overview dropdown options are hardcoded from a static mock dictionary ([plantData.js](../frontend/src/data/mock/plantData.js)) containing only `Chakan`, `Vithalapur`, and `Pune`—none of which exist in PostgreSQL.
2. `selectedPlant` defaults to `"Chakan"` inside [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) and never queries the existing backend endpoint `GET /api/v1/plants`, so **Plant 2011** is completely absent from the global plant selector.
3. The **Overview** page triggers zero backend API calls; it computes KPIs exclusively from static `2026-12-02` mock fixtures while hardcoding Power Factor, Production Quantity, Diesel, and Intensity as `"Unavailable"`.
4. After Milestone 5F Stage 3, [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) ignores `selectedPlant` entirely and pins `PLANT_2011_ID = "2011"`, while [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) swaps the topbar dropdown for a static `Plant 2011 (ID: 2011)` pill whenever `activePage === "Electricity"`.
5. Non-electricity pages (`Water`, `Compressed Air`, `Gas`, `Diesel`, `Production`, `Plant drill-down`, `Alerts`, `Reports`, `Admin`) still rely solely on mock `Chakan`/`Vithalapur`/`Pune` fixtures and are unprepared for real backend plant IDs such as `"2011"`.

---

## 2. Current Plant Selector Implementation

- **Options Source ([plantData.js](../frontend/src/data/mock/plantData.js)):** Exports `plantData` with three hardcoded mock objects (`Chakan`, `Vithalapur`, `Pune`) and `periods = ["Today", "Week", "Month"]`.
- **Selector Rendering ([DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx)):**
  - Lines 389–410 render a controlled `<select aria-label="Select plant" value={selectedPlant} onChange={(event) => setSelectedPlant(event.target.value)}>` over `Object.keys(plantData)` whenever `isElectricityPage === false`.
  - Lines 376–388 replace that `<select>` with static context pills (`Plant 2011 (ID: 2011)` / `Historical PostgreSQL Telemetry`) whenever `isElectricityPage === true`.
- **Application Entry ([App.jsx](../frontend/src/App.jsx)):** Holds only `showDashboardPreview` (`LoginPage` vs `DashboardPage`); holds no plant state.

---

## 3. Complete State and Data Flow

```text
App.jsx (showDashboardPreview only)
  └─ DashboardPage.jsx
       ├── selectedPlant state = useState("Chakan")   <-- disconnected from /api/v1/plants
       ├── Overview tab -> reads static mock fixtures (plantData, electricityData, waterData,
       │                   compressedAirData, gasData, baselineData, demandAnalytics,
       │                   historicalConsumptionData, electricityFlowData)
       │                   + hardcoded Unavailable (Power Factor, Diesel, Production, Intensity)
       ├── Electricity tab -> toolbar hides <select>, shows static "Plant 2011 (ID: 2011)"
       │                   -> renders <ElectricityPage /> with NO selectedPlant prop
       │                      └─ uses PLANT_2011_ID = "2011" -> GET /api/v1/meters & /api/v1/telemetry/...
       ├── Water / Compressed Air / Gas / Diesel / Production / Drilldown / Alerts / Reports
       │                   -> receive selectedPlant prop, query Chakan/Vithalapur/Pune mock data only
       └── Admin (BaselineManagementPage, keyed by selectedPlant) -> demo baselines only
```

### Cross-Module Sharing Assessment
- **Shared Across Overview, Water, Compressed Air, Gas, Diesel, Production & Efficiency:** Yes, *within mock data only* (`selectedPlant` flows down as a prop and updates mock readouts scaled by hardcoded plant factors—except Diesel and Production/Intensity fields which remain unavailable regardless of plant).
- **Shared With Electricity:** **No.** `ElectricityPage` does not consume `selectedPlant` or share selection state with the rest of the app. Moving from Overview (`"Chakan"`) to Electricity switches context abruptly to `"2011"`, and switching back reverts to `"Chakan"`.

---

## 4. Frontend and Backend Integration Findings

### Backend Capabilities Already Available (Verified Read-Only)
1. **Plant Master API ([plants.py](../backend/app/api/v1/endpoints/plants.py), [plants service](../backend/app/services/plants.py)):**
   - `GET /api/v1/plants` returns `PlantListResponse` (`items`, `total`, `limit`, `offset`, `has_more`) ordered by `plant_id`, supporting `is_active`, `limit` (`1..500`), and `offset` (`>= 0`).
   - `GET /api/v1/plants/{plant_id}` returns `PlantResponse` (`plant_id`, `plant_code`, `plant_name`, `timezone`, `location`, `is_active`, `created_at`, `updated_at`).
2. **PostgreSQL State (`utility_dashboard_test`):**
   - Verified `plants` table contains **1 active plant**:
     - `plant_id = '2011'`
     - `plant_code = '2011'`
     - `plant_name = 'Plant 2011'`
     - `timezone = 'Asia/Kolkata'`
     - `location = None`
     - `is_active = True`
   - Confirmed **0 records** exist for `Chakan`, `Vithalapur`, or `Pune` in PostgreSQL. Plant `2011` is an independent industrial plant and does **not** correspond to any of those mock names.

### Frontend API Gap
- No `src/api/plants.js` service or `usePlants` hook exists yet; `src/api/telemetry.js` exposes `PLANT_2011_ID = "2011"`, `fetchPlantMeters`, and telemetry endpoints, but [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) does not import any API module.

---

## 5. Exact Root Cause

The issue is a **combination of Legacy Demo Implementation + Missing Backend Plant Integration + Split State Architecture** (not a `<select>` click/DOM or `onChange` bug):

1. **Wrong Option Source:** The Overview `<select>` reads `Object.keys(plantData)` (`Chakan`, `Vithalapur`, `Pune`) instead of calling `GET /api/v1/plants`.
2. **Overview Uses Legacy Static Demo Data:** Selecting `Chakan` vs `Vithalapur` vs `Pune` only triggers synchronous mock scaling on `2026-12-02` demo snapshots while leaving Power Factor, Diesel, Production, and Intensity static `"Unavailable"`—creating the appearance that Overview is disconnected from real plant telemetry (which it is).
3. **Disconnected Electricity vs Overview State:** Because Plant `2011` live telemetry was integrated solely inside [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx), `DashboardPage` hid the dropdown on the Electricity tab rather than unifying `selectedPlantId` against PostgreSQL.

---

## 6. Affected Files

| File | Current Role / Finding |
|---|---|
| [App.jsx](../frontend/src/App.jsx) | Top-level preview toggle; no shared plant state or provider. |
| [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) | Owns `selectedPlant = "Chakan"`, renders mock `plantData` dropdown (hidden on Electricity tab), computes mock Overview cards, triggers zero backend API calls. |
| [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) | Hardcodes `PLANT_2011_ID = "2011"` instead of accepting `selectedPlantId` from shared shell state. |
| [plantData.js](../frontend/src/data/mock/plantData.js) | Source of hardcoded `Chakan`, `Vithalapur`, `Pune` plant options. |
| [WaterPage.jsx](../frontend/src/pages/WaterPage.jsx), [CompressedAirPage.jsx](../frontend/src/pages/CompressedAirPage.jsx), [GasPage.jsx](../frontend/src/pages/GasPage.jsx), [OperationsPages.jsx](../frontend/src/pages/OperationsPages.jsx), [ManagementPages.jsx](../frontend/src/pages/ManagementPages.jsx) | All consume `selectedPlant` strings matched against hardcoded `Chakan`/`Vithalapur`/`Pune` mock maps; none handle real backend `plant_id` values (`"2011"`) gracefully yet (e.g., `GasPage` hits an alert error because `getGasConfiguration("2011")` is `undefined`). |
| [HistoricalConsumptionAnalytics.jsx](../frontend/src/components/charts/HistoricalConsumptionAnalytics.jsx), [ElectricalDemandMonitoring.jsx](../frontend/src/components/charts/ElectricalDemandMonitoring.jsx), [ElectricityFlowPreview.jsx](../frontend/src/components/flows/ElectricityFlowPreview.jsx) | Overview sub-widgets tied directly to `Chakan`/`Vithalapur`/`Pune` mock fixtures. |
| [telemetry.js](../frontend/src/api/telemetry.js), [usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js) | Already parameterized by `plantId`; ready to support any backend `plant_id`. |
| [plants.py](../backend/app/api/v1/endpoints/plants.py) | Existing backend `GET /api/v1/plants` & `GET /api/v1/plants/{plant_id}` endpoints (ready to consume with zero backend changes). |

---

## 7. Recommended Implementation Architecture

1. **Create Backend Plant Service & Hook (`frontend/src/api/plants.js`, `frontend/src/hooks/usePlants.js`):**
   - `fetchPlants({ isActive: true })` queries `GET /api/v1/plants` via [client.js](../frontend/src/api/client.js) (`requestJson`) with pagination (`has_more`), returning normalized records (`{ plantId, plantCode, plantName, timezone, location, isActive }`).
   - `usePlants()` manages `"loading" | "success" | "empty" | "error"`, `AbortController` cleanup, and `refetch()`.
2. **Introduce One Shared Plant Selection State / Context (`frontend/src/context/PlantContext.jsx` or state in `DashboardPage` shared via Context):**
   - Single `selectedPlantId` shared across **all** sidebar views (`Overview`, `Electricity`, `Water`, `Compressed Air`, `Gas`, `Diesel / DG`, `Production & efficiency`, `Plant drill-down`, `Alerts`, `Reports`, `Admin`).
   - Populate the topbar `<select>` dynamically with `items` from `usePlants()` (showing `<plantName> (ID: <plantId>)`, e.g., `Plant 2011 (ID: 2011)`), handling loading/error/empty dropdown states gracefully without inventing `Chakan`/`Pune`/`Vithalapur`.
   - Automatically initialize `selectedPlantId` to the first active returned plant (preserving `"2011"` when loaded) once `usePlants()` resolves.
3. **Wire Overview (`DashboardPage.jsx`) to Backend Capabilities Safely:**
   - Replace `Chakan`/`Vithalapur`/`Pune` Overview cards when a real backend plant is active:
     - Fetch `usePlantMeters({ plantId: selectedPlantId, utilityType: undefined, isActive: true })` to inspect which utilities actually have registered meters on that plant (`31` electricity meters for Plant `2011`; `0` water/gas/air/diesel meters).
     - Display honest per-plant status cards on Overview:
       - Electricity: Show active registered meter count (`31 meters`) + approved telemetry scope summary (`5` instantaneous parameters active) while explicitly keeping plant-total `kWh`, `Power Factor`, and `MDI` marked **`Unavailable — pending SLD / cumulative register confirmation`**.
       - Water, Compressed Air, Gas, Diesel, Production: Explicitly display **`Unavailable — no meters or telemetry registered for <plantName>`** cleanly rather than showing `Chakan` numbers.
4. **Parameterize `ElectricityPage` cleanly without regressing Plant 2011:**
   - Pass `plantId={selectedPlantId}` and `plant={selectedPlant}` to [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) (defaulting `plantId = PLANT_2011_ID` if rendered standalone).
   - Key local selection state cleanly on `plantId` (`<ElectricityPage key={selectedPlantId} plantId={selectedPlantId} plant={selectedPlant} />`) so changing plants immediately resets meter selection and queries `GET /api/v1/meters?plant_id=<id>`.
   - Resolve default window per plant (`PLANT_2011_HISTORICAL_WINDOW` when `plantId === "2011"`, or Stage 2's `resolveWindowFromLatest: true` for future plants).
5. **Graceful Empty / Unconfigured Handling on Non-Electricity Pages:**
   - Add a reusable `"Utility telemetry not configured for this plant"` state guard on `WaterPage`, `CompressedAirPage`, `GasPage`, `DieselPage`, `ProductionPage`, `PlantDrilldownPage`, `AlertsPage`, `ReportsPage`, and `BaselineManagementPage` whenever `selectedPlantId` has no backend meters/config for that utility (instead of showing legacy Chakan mock fixtures or an unhandled `"Gas configuration is unavailable"` alert).

---

## 8. Risks and Backward Compatibility

- **Existing Mock Unit Tests:** Multiple existing `node --test` suites (`mockKpiSafety.test.js`, `historicalConsumptionData.test.js`, `demandAnalytics.test.js`, `electricityFlow.test.js`, `sldData.test.js`) import `src/data/mock/*` and `src/utils/*` using `"Chakan"`. Retain pure mock helper exports in `src/data/mock/*` untouched during UI migration so those unit tests remain `100%` passing until mock modules are explicitly retired.
- **Standalone SSR / Component Tests:** Keep `ElectricityPage` defaulting its `plantId` prop to `"2011"` so [ElectricityPage.test.js](../frontend/src/pages/ElectricityPage.test.js) continues rendering seamlessly without requiring a wrapper provider unless explicitly passed.
- **Multi-Utility Regression Risk:** Updating `Overview` and other utility tabs to render backend-aware empty states removes silent fallback to `Chakan` numbers; verify each tab renders an informative unconfigured banner rather than throwing `TypeError` on missing mock keys (especially `GasPage` and `Overview`'s `currentPlant.utilities` lookup, which currently crashes if `plantData[selectedPlant]` is `undefined`!).

---

## 9. Suggested Implementation Stages

1. **Stage A — Backend Plant API & Shared State Foundation:** Create `frontend/src/api/plants.js`, `frontend/src/hooks/usePlants.js`, and shared plant selection hook/context (`usePlantSelection`), plus unit tests for plant fetching and default selection.
2. **Stage B — Topbar Plant Selector & `ElectricityPage` Parameterization:** Wire `usePlants()` into `DashboardPage.jsx`'s global plant selector across all tabs (including Electricity), pass `selectedPlantId` into `ElectricityPage.jsx`, and verify Plant `2011` telemetry switching cleanly with zero regressions.
3. **Stage C — Overview & Non-Electricity Empty/Unconfigured Guards:** Update Overview and utility/operations/admin pages to safely handle real backend plants (`plant_id="2011"`) without mock `Chakan`/`Vithalapur`/`Pune` fallback or `plantData[selectedPlant]` undefined crashes, plus full Node tests, ESLint, Vite build, and runtime verification.

---

## 10. Confirmation of Read-Only Safeguards

- **Source code modified:** None.
- **Database schemas, migrations, or records modified:** None.
- **API endpoints created or altered:** None.
- **Dependencies installed or updated:** None.
- **Git commits or pushes executed:** None; all uncommitted Milestone 5C–5F work remains intact.
