# Milestone 5F — Stage 3: Plant 2011 Electricity Dashboard Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted changes only)
- **Test Results:** **`80 passed, 0 failed, 0 skipped`** (`node --test`, `4442.11 ms`)
- **ESLint Results:** **`0 errors, 0 warnings`** (`npx eslint .`)
- **Production Build:** `vite build` succeeded (`2843` modules, `1.88 s`)

---

## 1. Files Created and Modified

### Created
- [telemetryChart.js](../frontend/src/utils/telemetryChart.js) — Pure chart domain math (`computeYAxisDomain`), telemetry value/tick formatters (`formatTelemetryValue`, `formatTelemetryTickTime`), gap-aware single-series builder (`buildSingleSeriesChartData`), multi-meter timestamp aligner (`buildMultiSeriesChartData`), and distinct series color palette (`METER_SERIES_COLORS`).
- [plant2011Dashboard.js](../frontend/src/utils/plant2011Dashboard.js) — Plant 2011 dashboard view-model helpers (`HISTORICAL_WINDOW_PRESETS`, `validateHistoricalWindowSelection`, `formatHistoricalWindowSummary`, `filterMetersByQuery`, `toggleMeterSelection`, `buildPlant2011KpiCards`, `buildMultiMeterComparisonRows`, `UNAVAILABLE_ENGINEERING_ITEMS`).
- [plant2011Dashboard.test.js](../frontend/src/utils/plant2011Dashboard.test.js) — `7` unit tests covering negative Y-axis bounds, precision formatting, outage gap insertion without interpolation, multi-meter alignment, 31-meter filtering/toggling, per-meter KPI summarization, and custom UTC window validation.
- [ElectricityPage.test.js](../frontend/src/pages/ElectricityPage.test.js) — React 19 `renderToStaticMarkup` SSR verification test rendering [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx), [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx), and [KpiCard.jsx](../frontend/src/components/cards/KpiCard.jsx).
- [milestone_5F_stage_3_plant2011_electricity_dashboard_report.md](./milestone_5F_stage_3_plant2011_electricity_dashboard_report.md) — This report.

### Modified
- [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) — Replaced Chakan/Pune/Vithalapur mock electricity sections and legacy `/api/v1/electricity/*` panels with live Plant `2011` meter discovery (`usePlantMeters`) and persisted telemetry views (`usePlantTelemetry`).
- [ElectricityPage.css](../frontend/src/pages/ElectricityPage.css) — Added responsive styles for the historical time-range bar, 31-meter selector chips/pills, 5-card KPI grid, multi-meter comparison summary table, trend chart legends/badges, and pending engineering safeguard cards.
- [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx) — Removed `Math.max(0, ...)` negative-value Y-axis clipping via `computeYAxisDomain()`, added zero `<ReferenceLine>` when curves cross zero, added multi-meter `<Line>` rendering with per-meter tooltip rows, and preserved `connectNulls={false}` gap handling.
- [KpiCard.jsx](../frontend/src/components/cards/KpiCard.jsx) & [App.css](../frontend/src/App.css) — Extended `KpiCard` cleanly with optional `subtitle`, `stats` (`Avg` / `Max` / `Min`), and `latestTimestamp`, plus `.toolbar-static-pill` styling in `App.css`.
- [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) & [Sidebar.jsx](../frontend/src/components/layout/Sidebar.jsx) — Displayed `Plant 2011 (ID: 2011)` and `Historical PostgreSQL Telemetry` in the shell header when on the `Electricity` tab (while keeping Overview and other utility pages unchanged), and updated the sidebar status caption cleanly on the Electricity view.

### Unmodified Scope Guardrails
- Zero changes to backend source code, API endpoints, database schema/records, `package.json`, `package-lock.json`, or unrelated utility pages (`WaterPage`, `CompressedAirPage`, `GasPage`, `OperationsPages`, `ManagementPages`).

---

## 2. Dashboard Implementation Summary

The Electricity monitoring page now renders exclusively for **Plant 2011 (`plant_id="2011"`)** backed by PostgreSQL telemetry endpoints implemented in Milestone 5B2:
- Context header displays Plant ID (`2011`), live count of active backend meters (`31 active meters`), and the active UTC + IST historical query window.
- Mock Chakan, Pune, and Vithalapur meter fixtures, simulated kWh/kVAh cards, fake SLD flow charts, and legacy `VITE_ELECTRICITY_METER_ID` notices were removed from the Electricity view.
- Unconfirmed plant totals, energy (`kWh`/`kVAh`), `MDI`/demand utilization, and intensity per unit remain explicitly marked unavailable under a dedicated **Pending engineering validation** section.

---

## 3. API Integration Details

- Consumes [telemetry.js](../frontend/src/api/telemetry.js) and [usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js) directly:
  - `usePlantMeters({ plantId: "2011", utilityType: "electricity", isActive: true })` loads all registered meters via `GET /api/v1/meters` and preserves exact backend `meterId` and `meterName` strings (`#10 Lighiting_Panel`, `#14 MMC_2_Panel+OSL_Shear_Panel`, `#16 WBL_1_Coil_Feed_Line`, etc.).
  - `usePlantTelemetry(...)` loads all `5` approved parameters (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`) across the active UTC range, automatically switching between single-meter series endpoints (`1` meter) and repeated `?meter_ids=...` multi-meter endpoints (`> 1` meter).

---

## 4. KPI Calculation Behavior

`buildPlant2011KpiCards()` derives `5` per-meter KPI cards from each meter's `summarizeTelemetrySeries()` result:
- **Latest value:** Most recent KPI-usable finite sample (`isUsableForOfficialKpi && Number.isFinite(value)`), preserving exact negative decimals (`-0.0329` via `formatTelemetryValue()`).
- **Historical Avg / Max / Min:** Arithmetic mean, maximum, and minimum strictly over KPI-usable finite observations inside the selected historical window.
- **Missing & Multi-Meter Rules:** Missing or empty series show `Unavailable` (never `0`). When multiple meters are selected, the KPI cards track a user-selectable focus meter (`Inspect KPIs for`) alongside an independent per-meter **Selected meter summary** table—never summing or cross-averaging across meters.

---

## 5. Chart Implementation

All `5` trend charts (`Active Power` kW, `Reactive Power` kVAr, `Apparent Power` kVA, `Power Factor` ratio, `Frequency` Hz) use [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx):
- **Fixed Negative-Value Clipping:** Replaced `Math.max(0, minimumValue - padding)` with `computeYAxisDomain()`, keeping the Y-axis lower bound strictly below negative observations (`-0.0329`, `-103.11`, `-0.85`) and adding a zero dashed `<ReferenceLine>` when curves cross `0`.
- **Honest Outage Gaps:** `buildSingleSeriesChartData()` and `buildMultiSeriesChartData()` detect multi-hour outages exceeding `1.75x` typical step cadence and inject null `"missing"` placeholders so Recharts (`connectNulls={false}`) renders clean gaps instead of misleading straight bridges.
- **Multi-Meter Readability:** Assigns distinct colors per meter (`METER_SERIES_COLORS`), renders per-chart legends (`#id meterName`), and lists per-meter readings + quality status in tooltips.

---

## 6. Meter Selection Behavior

- **Auto-Initialization Without State Effect Races:** Selects the first backend-returned active meter upon initial meter load while honoring explicit `"Clear selection"` clicks.
- **Modes & Filtering:** Live text filter matches ID or name across all `31` meters; segmented mode toggle switches between **Single meter** (one-click switch) and **Multi-meter compare** (checkbox toggling across multiple meters with removable focus pills).

---

## 7. Historical Date Handling

- **Presets & Bounds:** Defaults to the verified Plant 2011 archive (`2026-12-20T07:08:26Z` to `2026-12-21T07:08:27Z`), with quick presets (`Full archive (24h)`, `Last 12h`, `Last 6h`, `Custom UTC`) instead of querying `new Date()`.
- **Custom UTC Validation:** `validateHistoricalWindowSelection()` checks ISO validity, `start < end`, and intersection with `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z]`, surfacing an alert banner before issuing invalid out-of-archive requests.

---

## 8. Loading, Error, and Empty States

- **Meters Section:** Renders explicit banners for `loading` (`Fetching active electricity meters...`), `error` (with **Retry** button calling `meters.refetch()`), and `empty` (`No active Plant 2011 meters found`).
- **Telemetry Section & Charts:** Renders distinct banners for `idle` (`No meter selected`), `loading` (clearing old metric numbers rather than showing stale data), `error` (`Retry` via `telemetry.refetch()`), and `empty` (`No readings in selected window`), with matching chart empty states.

---

## 9. Browser / Visual Verification Evidence

- Automated Node SSR rendering verified component markup cleanly in [ElectricityPage.test.js](../frontend/src/pages/ElectricityPage.test.js) via Vite SSR + `react-dom/server` (`renderToStaticMarkup`), and `vite build` confirmed clean CSS/JS bundling across `ElectricityPage`, `DashboardPage`, `ElectricalTrendChart`, and `KpiCard`.
- Live interactive browser screenshot capture against a running FastAPI + Vite dev session was not executed in Stage 3 and is planned for Stage 4 end-to-end verification.

---

## 10. Test Results

- Command (`node --test` across all `13` frontend test files):
  - **`80 passed, 0 failed, 0 skipped`** (`4442.11 ms`)
  - Includes `71` pre-existing + Stage 2 tests (all intact and passing), `7` unit tests in [plant2011Dashboard.test.js](../frontend/src/utils/plant2011Dashboard.test.js), and `1` multi-assertion React SSR component test in [ElectricityPage.test.js](../frontend/src/pages/ElectricityPage.test.js).

---

## 11. ESLint & Build Results

- **ESLint (`eslint .`):** **`0 errors, 0 warnings`** (exit code `0`).
- **Vite Build (`vite build`):** **`2843` modules transformed**, succeeded in `1.88 s`.

---

## 12. Known Limitations

- Statistics (`Avg`, `Max`, `Min`) are computed client-side over fetched samples (`limit=5000`); no server-side statistical aggregation endpoint exists yet.
- Energy (`kWh`/`kVAh`), `MDI`, contract demand utilization, and plant SLD totals remain disabled pending engineering validation and Wave 2 rollout.
- Historical archive covers `2026-12-20T08:00:00Z` through `2026-12-21T07:08:26Z` only; live real-time streaming / InfluxDB polling is not part of this milestone.

---

## 13. Remaining Tasks for Stage 4

1. Start local FastAPI (`uvicorn`) + Vite dev server and perform end-to-end interactive browser verification against PostgreSQL `utility_dashboard_test` (`31` meters, `3,320` samples).
2. Capture visual desktop/mobile verification screenshots of single-meter negative trends (e.g., Meter `#16 WBL_1_Coil_Feed_Line`), multi-meter overlay charts, and outage gaps.
3. Review Stage 3 + Stage 4 diffs and prepare a clean Git commit checkpoint once approved.

---

## 14. Learning Objective Walkthrough

1. **How API data becomes React component state:** [usePlantMeters](../frontend/src/hooks/usePlantTelemetry.js) and [usePlantTelemetry](../frontend/src/hooks/usePlantTelemetry.js) wrap React `useState` and `useEffect`. When a fetch finishes cleanly, `setState({ status: "success", data, error: null })` updates React state and triggers a re-render of `ElectricityPage`.
2. **How selected meters affect API requests:** Clicking meters updates `selectionState` inside [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx). `effectiveSelectedIds` feeds into `usePlantTelemetry({ meterIds: effectiveSelectedIds, ... })`, whose `useEffect` detects the changed comma-joined key, aborts any stale request via `AbortController`, and dispatches either `/meters/{id}/parameters/{code}/series` (1 meter) or `/parameters/{code}/series?meter_ids=...` (>1 meter).
3. **How KPI cards receive their values:** `buildPlant2011KpiCards()` reads `telemetry.data.seriesByParameter[code]` for the focus meter, extracts `summary` (`summarizeTelemetrySeries()`), and passes formatted `Latest`, `Avg`, `Max`, and `Min` props into reusable [KpiCard.jsx](../frontend/src/components/cards/KpiCard.jsx).
4. **How Recharts consumes historical telemetry:** [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx) transforms normalized API points through `buildMultiSeriesChartData()` into chronological timestamp rows keyed by `meter_<id>`, feeding `<LineChart data={rows}>` with one `<Line connectNulls={false}>` per selected meter.
5. **How chart axes handle negative values:** Previously `Math.max(0, minimumValue - padding)` clipped negative curves at zero. Now `computeYAxisDomain()` keeps the lower Y-axis bound below `minimumValue` whenever `minimumValue < 0`, and `<ReferenceLine y={0} />` draws the zero baseline when data crosses positive and negative values.
6. **How loading and error states work:** Every request starts with `status: "loading"` and `data: null` (preventing stale numbers from staying visible on cards). Failed API responses transition to `status: "error"` and render an inline alert with a **Retry** button bound to `meters.refetch` or `telemetry.refetch`.
