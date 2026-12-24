# Plant Selector Integration — Stage 2: Global Plant Selector UI Integration Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted changes preserved; zero commits/pushes executed)
- **Node Test Suite:** **`86 passed, 0 failed, 0 skipped`** (`4197.00 ms` across `15` test files)
- **ESLint:** **`0 errors, 0 warnings`** (`exit 0`)
- **Vite Production Build:** **`✓ built in 1.62s`** (`2840` modules transformed)

---

## 1. Files Changed

### Created
- [GlobalPlantSelector.test.js](../frontend/src/pages/GlobalPlantSelector.test.js) — Multi-state Vite React 19 SSR verification suite covering backend-populated `<select>` options, loading/empty/error states without mock fallback, unsupported registered plants in `ElectricityPage`, error state isolation in `ElectricityPage`, Plant 2011 preservation, and crash-free non-mock rendering across all utility, operations, and admin views.
- [plant_selector_stage_2_report.md](./plant_selector_stage_2_report.md) — This Stage 2 implementation report.

### Modified
- [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) — Replaced mock `plantData` dropdown and independent `selectedPlant` state with centralized `usePlantSelection()`; added loading, empty, and error banners with **Retry** (`refetchPlants()`); removed Chakan/Vithalapur/Pune mock Overview comparisons in favor of explicit registered-plant readiness cards; keyed `<ElectricityPage key={selectedPlantId || "no-plant"} plantId={selectedPlantId} />`; guarded `localStorage` access for SSR safety.
- [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) — Removed implicit Stage 1 error fallback to `"2011"` when mounted inside `PlantSelectionProvider`; scoped `selectionState` cleanly to `activePlantId`; suppressed Plant 2011-only Wave 1 presets/messages whenever another registered plant ID is selected (`resolveWindowFromLatest: true` for non-2011 plants, plus explicit `"Electricity telemetry not configured"` and `"No supported electricity telemetry"` empty states).
- [ManagementPages.jsx](../frontend/src/pages/ManagementPages.jsx) — Scoped `BaselineManagementPage` plant filter/draft dropdowns cleanly to `[selectedPlant]` whenever `selectedPlant` is absent from mock `plantData` so Chakan/Vithalapur/Pune options never leak into non-mock plant views.
- [App.css](../frontend/src/App.css) — Added styling for `.plant-control-error`, `.plant-retry-button`, `.global-plant-banner` (`is-loading`, `is-error`, `is-empty`), and `.overview-link-button`.

### Unmodified Scope Guardrails
- Zero changes to backend source code, FastAPI endpoints, database schemas/records, telemetry ingestion, KPI calculations, historical datasets, `package.json`, or Git commits.

---

## 2. How the Global Selector Obtains Registered Plants

- `<DashboardPage />` runs inside [PlantSelectionProvider.jsx](../frontend/src/context/PlantSelectionProvider.jsx) mounted by [App.jsx](../frontend/src/App.jsx).
- `PlantSelectionProvider` invokes `usePlants()` (`GET /api/v1/plants?is_active=true` via [plants.js](../frontend/src/api/plants.js)), returning normalized plant objects (`plantId` strictly preserved as a trimmed string, `plantName`, `timezone`, etc.).
- [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) reads `{ plants, plantsStatus, plantsError, selectedPlantId, selectedPlant, setSelectedPlantId, refetchPlants }` from `usePlantSelection()` with zero independent `selectedPlant` state.
- When `plantsStatus === "success"`, the header `<select aria-label="Select plant">` renders `<option key={plant.plantId} value={plant.plantId}>{plant.plantName}</option>`, keeping `plantId` as a string and updating `PlantSelectionProvider` via `setSelectedPlantId(event.target.value)`.

---

## 3. How Shared Selection Propagates to `ElectricityPage`

- [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) renders `<ElectricityPage key={selectedPlantId || "no-plant"} plantId={selectedPlantId} />`.
- [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) consumes `propPlantId` or `useOptionalPlantSelection()`, keeps `selectionState` scoped to `activePlantId`, and retains `PLANT_2011_ID = "2011"` default fallback strictly when rendered standalone outside `PlantSelectionProvider`.
- When `activePlantId === "2011"`, all Milestone 5F Wave 1 archive presets (`2026-12-20T07:08:26Z` to `2026-12-21T07:08:27Z`), 31-meter selector, 5 KPI cards, negative-domain charts, multi-meter table, and engineering safeguards operate unchanged.

---

## 4. Loading, Empty, and Error Behavior

- **Loading (`plantsStatus === "loading"`):** Header selector shows a disabled `"Loading plants…"` option with a `global-plant-banner` status notice; `ElectricityPage` waits cleanly (`activePlantId === ""`) without firing premature `"2011"` requests.
- **Empty (`plantsStatus === "empty"`):** Header selector shows `"No registered plants"`, Overview and `ElectricityPage` display explicit unconfigured banners, and zero Chakan/Pune/Vithalapur mock data is substituted.
- **Error (`plantsStatus === "error"`):** Header control and top banner display `"Unable to load registered plants"` alongside **Retry** buttons wired to `refetchPlants()`; `ElectricityPage` clears `activePlantId` and prompts for valid plant selection instead of silently loading `"2011"`.

---

## 5. Unsupported Plant & Non-Electricity Behavior

- **Other Registered Plants in `ElectricityPage` (`activePlantId !== "2011"`):**
  - Wave 1 archive presets for Plant `2011` are hidden so Plant `2011` timestamps are never implied for another facility.
  - `usePlantMeters({ plantId: activePlantId })` queries `GET /api/v1/meters?plant_id=<activePlantId>`. If `0` meters exist, renders `"Electricity telemetry not configured for <Plant Name> (plant ID <id>)"`; if meters exist without telemetry (`telemetry.status === "empty"`), renders `"No supported electricity telemetry in selected window"`.
- **Overview & Non-Electricity Pages (`Water`, `Compressed Air`, `Gas`, `Diesel / DG`, `Production`, `Plant drill-down`, `Alerts`, `Reports`, `Admin`):**
  - Overview renders registered-plant utility readiness cards (`Electricity` linking to the live Electricity tab; other streams explicitly marked `"Unavailable"`).
  - Non-electricity pages receive `selectedPlantLabel` (`"Plant 2011"`), render safely with zero crashes or Chakan/Pune/Vithalapur options, and report metrics as unavailable / empty.

---

## 6. Test, ESLint, and Build Results

| Verification Check | Result | Exact Details |
|---|---|---|
| **ESLint (`eslint .`)** | **`0 errors, 0 warnings`** | Clean across all `.js` and `.jsx` files after final edit. |
| **Full Node Test Suite (`node --test`, `15` files)** | **`86 passed, 0 failed, 0 skipped`** (`4197.00 ms`) | Includes `85` prior tests + Stage 2 SSR test in [GlobalPlantSelector.test.js](../frontend/src/pages/GlobalPlantSelector.test.js). |
| **Vite Production Build (`vite build`)** | **`✓ built in 1.62s`** | `2840` modules transformed, zero errors. |

---

## 7. Remaining Limitations

- Full backend integration for non-electricity utilities (`Water`, `Compressed Air`, `Gas`, `Diesel / DG`, `Production`), Overview plant-total KPIs, and persistent baseline/alert management remains deferred to future milestones / Stage 3.
- `Plant 2011` remains the only registered active plant with electrical telemetry in `utility_dashboard_test`.
- Interactive click/change events in a live Chrome browser were not re-captured here because Chrome remote debugging remained unavailable on the host (`DevToolsActivePort` `ENOENT`); verification used Node tests + React 19 Vite SSR + production build.
