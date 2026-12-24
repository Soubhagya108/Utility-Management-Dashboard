# Milestone 5F — Stage 1: React Frontend Audit and Integration Readiness Report

- **Date:** 2026-12-23
- **Git Branch & Checkpoint:** `main` (`6dcb583`, plus uncommitted Milestone 5C–5E backend/doc work)
- **Audit Scope:** Strictly Read-Only inspection of `frontend/` and FastAPI integration contracts
- **Existing Frontend Test Baseline (`node --test`):** `63 passed, 0 failed` (`714.86 ms`)

---

## 1. Frontend Project Structure

The frontend is a Vite + React single-page application under `frontend/` without an external router or global state manager:

```text
frontend/
  .env.example
  .gitignore
  eslint.config.js
  index.html
  package.json
  package-lock.json
  vite.config.js
  src/
    main.jsx                          # Entry point mounting <App /> with index.css & design-system.css
    App.jsx                           # Switches between LoginPage and DashboardPage via useState
    App.css / index.css / design-system.css
    api/
      client.js                       # Generic fetch wrapper (requestJson, buildApiUrl, ApiError)
      electricityMeasurements.js      # LEGACY client targeting /api/v1/electricity/measurements
      electricityMeters.js            # LEGACY client targeting /api/v1/electricity/meters
    hooks/
      useElectricityMeasurements.js   # Abort-safe hook for legacy single-meter trends
      useElectricityMeters.js         # Abort-safe hook for legacy meter discovery table
    pages/
      LoginPage.jsx / .css            # Preview login screen transitioning to DashboardPage
      DashboardPage.jsx               # Shell header, sidebar, plant/period toolbar, mock Overview & page router
      ElectricityPage.jsx / .css      # Electricity dashboard (mixes mock sections + legacy live API panels)
      WaterPage.jsx, CompressedAirPage.jsx, GasPage.jsx, OperationsPages.jsx, ManagementPages.jsx
    components/
      layout/Sidebar.jsx              # Multi-utility collapsible sidebar navigation
      cards/KpiCard.jsx               # Reusable KPI display card (title, value, unit, icon, period)
      charts/
        ElectricalTrendChart.jsx      # Recharts LineChart for single-parameter time series
        EnergyConsumptionChart.jsx    # Recharts chart consuming mock kWh readings
        FeederConsumptionChart.jsx    # Feeder bar/detail chart (mock data)
        HistoricalConsumptionAnalytics.jsx
        ElectricalDemandMonitoring.jsx
      flows/                          # ElectricityFlowDistribution & Sankey (mock hierarchy)
      sld/LiveSld.jsx                 # SLD prototype (mock plant fixture data)
      tables/ElectricityMeterTable.jsx # Searchable, sortable, paginated meter summary table
      common/
        BaselineIndicator.jsx
        QualityStatusBadge.jsx        # Renders valid/stale/missing/invalid/offline/unknown badges
    data/                             # Mock plant, electricity, demand, baseline, SLD, & management data
    utils/                            # formatters.js, energyIntelligence.js, electricityFlow.js, csv.js, etc.
```

### How the Current React Application Connects
1. [main.jsx](../frontend/src/main.jsx) renders [App.jsx](../frontend/src/App.jsx).
2. `App` defaults to `LoginPage`, and clicking preview transitions to [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx).
3. `DashboardPage` holds three local UI states (`activePage`, `selectedPlant` defaulting to mock `"Chakan"`, `selectedPeriod` defaulting to `"Today"`) and lazy-loads utility pages such as [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx).
4. `ElectricityPage` currently renders:
   - **Mock sections:** Energy measurement (`kWh`/`kVAh`), demand monitoring (`kVA`), electricity KPI cards, `EnergyConsumptionChart`, `HistoricalConsumptionAnalytics`, `ElectricityFlowDistribution`, and `FeederConsumptionChart`.
   - **Legacy API sections:** `useElectricityMeasurements` (requires `VITE_ELECTRICITY_METER_ID` and queries `/api/v1/electricity/measurements`) and `useElectricityMeters` (queries `/api/v1/electricity/meters`). Neither reads Plant 2011 (`plant_id="2011"`) or `/api/v1/telemetry/...`.

---

## 2. Existing Component & Page Inventory

| Asset | Purpose | Current Data Source | Reuse Readiness for Milestone 5F Stage 2 |
|---|---|---|---|
| [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx) | App shell, sidebar, plant/period controls | `plantData.js` mock (`Chakan`, `Vithalapur`, `Pune`) | Needs live plant selector (`Plant 2011` / `GET /api/v1/plants`) or explicit Plant 2011 support alongside clear historical context |
| [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) | Primary electricity monitoring page | Mix of mock fixtures + legacy `/api/v1/electricity/*` hooks | Refactor/add clean Plant 2011 telemetry section (or wire live meter selector, 5 KPIs, 5 charts, multi-meter comparison) while keeping unconfirmed kWh/MDI clearly marked unavailable |
| [KpiCard.jsx](../frontend/src/components/cards/KpiCard.jsx) | Reusable metric card (`title`, `value`, `unit`, `icon`, `tone`, `reportingPeriod`) | Passed props from parent | Directly reusable as-is for the 5 approved Plant 2011 parameters (`kW`, `kVAr`, `kVA`, `ratio`, `Hz`) |
| [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx) | Recharts `LineChart` with `QualityStatus` tooltip | Legacy series (`plotValue`, `timestamp`, `qualityStatus`) | Reusable **after fixing Y-axis clipping** (`Math.max(0, minimumValue - padding)` clips negative Plant 2011 values) |
| [ElectricityMeterTable.jsx](../frontend/src/components/tables/ElectricityMeterTable.jsx) | Paginated/searchable/sortable meter table | `useElectricityMeters` (`/api/v1/electricity/meters`) | Reusable layout/UI once wired to the 31 registered meters (`GET /api/v1/meters?plant_id=2011`) + latest values without fabricating missing energy/voltage/current columns |
| [QualityStatusBadge.jsx](../frontend/src/components/common/QualityStatusBadge.jsx) | Status pill (`valid`, `stale`, `missing`, `invalid`, `offline`) | `qualityStatus` string | Directly reusable (`normalized_telemetry_samples.quality_status`) |
| [Sidebar.jsx](../frontend/src/components/layout/Sidebar.jsx) | Responsive navigation shell | Static `menuGroups` | Reusable as-is (`Electricity` tab); footer notice should avoid claiming demo-only once live DB telemetry loads |
| [client.js](../frontend/src/api/client.js) | Base HTTP client with `ApiError` (`422`, `502/503/504`, network) | Fetch + `VITE_API_BASE_URL` | Reusable **after updating `buildApiUrl()`** to serialize arrays as repeated query params (`?meter_ids=2&meter_ids=4`) |

---

## 3. Package & Dependency Inventory

From [package.json](../frontend/package.json):
- **Runtime Dependencies:** `react` (`^19.3.1`), `react-dom` (`^19.3.1`), `recharts` (`^3.11.3`), `lucide-react` (`^1.84.0`)
- **Dev Dependencies:** `vite` (`^8.4.0`), `@vitejs/plugin-react` (`^6.3.0`), `eslint` (`^10.15.0`), `@eslint/js`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `globals`, `@types/react`, `@types/react-dom`
- **Assessment:** All required runtime packages (React 19, Vite 8, Recharts 3, Lucide icons, native `fetch`, Node `node:test`) are already installed. **Zero additional packages** (such as Redux, React Query, or Axios) are needed.

---

## 4. Backend Endpoint Inventory (Persisted Telemetry & Master Data)

Verified from [telemetry.py](../backend/app/api/v1/endpoints/telemetry.py), [meters.py](../backend/app/api/v1/endpoints/meters.py), and [plants.py](../backend/app/api/v1/endpoints/plants.py):

| Method & Path | Query / Path Parameters | Behavior & Limits |
|---|---|---|
| `GET /api/v1/plants` | `is_active`, `limit` (`1..500`, default `100`), `offset` (`>= 0`) | Returns `PlantListResponse` (`items`, `total`, `limit`, `offset`, `has_more`) |
| `GET /api/v1/meters` | `plant_id`, `area_id`, `equipment_id`, `utility_type`, `scope_type`, `is_active`, `limit` (`1..500`, default `100`), `offset` (`>= 0`) | Returns `MeterListResponse` (`items` sorted cleanly; covers all `31` Plant 2011 meters in one request with `limit=100`) |
| `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest` | Path: `plant_id`, `meter_id`, `parameter_code` | Returns latest KPI-usable `TelemetrySamplePoint` (`200`), or `404` when no eligible reading exists (never zero-fills) |
| `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series` | Path: `plant_id`, `meter_id`, `parameter_code`; Query: `start_time_utc` (inclusive ISO-8601 UTC), `end_time_utc` (exclusive ISO-8601 UTC, span `<= 366` days), `limit` (`1..5000`, default `1000`) | Returns chronological `TelemetryTimeSeriesResult` (`200`, `points=[]` when empty; `has_more` pagination indicator; `422` on invalid timestamps/limit/cross-plant meter; `404` on unknown entities; `503` on DB error) |
| `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series` | Path: `plant_id`, `parameter_code`; Query: `start_time_utc`, `end_time_utc`, optional repeated `meter_ids` (`?meter_ids=2&meter_ids=4`, max `200`; omit for all active plant meters configured for the parameter), `limit` (`1..5000`, default `1000`) | Returns `MultiMeterTelemetrySeriesResult` grouped per meter (`meters[]`) |

> **Important Backend Capability Boundary:** None of the telemetry `GET` endpoints compute server-side `avg`/`min`/`max`, aggregations, or plant totals (`include_in_plant_total=False`). Also, no endpoint accepts `period=Today` directly; the frontend passes explicit timezone-aware `start_time_utc` and `end_time_utc` bounds.

---

## 5. Actual Backend API Response Schema Examples

Derived directly from [telemetry_query.py](../backend/app/schemas/telemetry_query.py) and [meter.py (schemas)](../backend/app/schemas/meter.py):

### A. `GET /api/v1/meters?plant_id=2011&utility_type=electricity&is_active=true` (`MeterListResponse`)
```json
{
  "items": [
    {
      "meter_id": "16",
      "meter_code": null,
      "meter_name": "WBL_1_Coil_Feed_Line",
      "utility_type": "electricity",
      "scope_type": "area",
      "meter_role": null,
      "plant_id": "2011",
      "area_id": null,
      "parent_meter_id": null,
      "include_in_plant_total": false,
      "communication_protocol": null,
      "communication_address": null,
      "remarks": null,
      "is_active": true,
      "created_at": "2026-12-22T...",
      "updated_at": "2026-12-22T..."
    }
  ],
  "total": 31,
  "limit": 100,
  "offset": 0,
  "has_more": false
}
```

### B. `GET /api/v1/telemetry/plants/2011/meters/16/parameters/active_power/latest` (`TelemetrySamplePoint`)
```json
{
  "sample_id": 19,
  "meter_parameter_id": 11,
  "plant_id": "2011",
  "plant_name": "Plant 2011",
  "meter_id": "16",
  "meter_name": "WBL_1_Coil_Feed_Line",
  "parameter_code": "active_power",
  "parameter_display_name": "Active Power Demand",
  "value": "7.41030000",
  "unit_code": "kW",
  "unit_symbol": "kW",
  "timestamp_utc": "2026-12-21T07:08:26Z",
  "quality_status": "valid",
  "resolution_status": "canonical_selected",
  "is_conflicted": false,
  "is_usable_for_official_kpi": true,
  "source_id": "SRC-PLANT2011-INFLUX-HIST",
  "last_job_id": 1
}
```
*(Note: `Decimal` serializes as JSON string, e.g. `"-0.03290000"` for negative readings.)*

### C. `GET /api/v1/telemetry/plants/2011/meters/16/parameters/active_power/series?...` (`TelemetryTimeSeriesResult`)
```json
{
  "plant_id": "2011",
  "plant_name": "Plant 2011",
  "meter_id": "16",
  "meter_name": "WBL_1_Coil_Feed_Line",
  "parameter_code": "active_power",
  "parameter_display_name": "Active Power Demand",
  "unit_code": "kW",
  "unit_symbol": "kW",
  "start_time_utc": "2026-12-20T07:08:26Z",
  "end_time_utc": "2026-12-21T07:08:27Z",
  "limit": 1000,
  "returned_count": 19,
  "has_more": false,
  "points": [ "...TelemetrySamplePoint objects ordered chronologically ASC..." ]
}
```

### D. `GET /api/v1/telemetry/plants/2011/parameters/active_power/series?...` (`MultiMeterTelemetrySeriesResult`)
```json
{
  "plant_id": "2011",
  "plant_name": "Plant 2011",
  "parameter_code": "active_power",
  "parameter_display_name": "Active Power Demand",
  "start_time_utc": "2026-12-20T07:08:26Z",
  "end_time_utc": "2026-12-21T07:08:27Z",
  "limit": 1000,
  "total_returned": 664,
  "has_more": false,
  "meters": [
    {
      "meter_id": "2",
      "meter_name": "Plant_SSC_1",
      "meter_parameter_id": 1,
      "unit_code": "kW",
      "unit_symbol": "kW",
      "returned_count": 25,
      "points": [ "...TelemetrySamplePoint..." ]
    }
  ]
}
```

### E. Error Response Format (`HTTPException`)
- `404` / `422` (domain) / `503`: `{"detail": "<string error message>"}`
- `422` (FastAPI query validation): `{"detail": [{"loc": ["query", "..."], "msg": "...", "type": "..."}]}`
- Existing `formatErrorDetail()` in [client.js](../frontend/src/api/client.js) already parses both string and Pydantic array `detail` formats cleanly.

---

## 6. CORS & Local-Development Readiness

- **Vite Proxy (Recommended Default):** [vite.config.js](../frontend/vite.config.js) proxies `/api/*` -> `http://127.0.0.1:8000` (`changeOrigin: true`), and [client.js](../frontend/src/api/client.js) uses relative URLs when `VITE_API_BASE_URL` is unset/empty. Requests appear same-origin (`http://localhost:5173/api/v1/...`), bypassing browser CORS restrictions during local development.
- **Backend CORS Configuration:** [config.py](../backend/app/core/config.py) defaults `cors_origins = ["http://localhost:5173"]` and [main.py](../backend/app/main.py) enables `GET, POST, PUT, PATCH` with `allow_credentials=True`.
- **Caveat:** If someone sets `VITE_API_BASE_URL=http://127.0.0.1:8000` directly AND opens Vite on `127.0.0.1:5173` or port `5174`, FastAPI's default CORS origin (`http://localhost:5173`) will block browser XHR unless `CORS_ORIGINS` is updated in `backend/.env`. Leaving `VITE_API_BASE_URL` blank avoids this cleanly.

---

## 7. Frontend-to-Backend Data Mapping

All first-release metrics operate **per selected meter** (or multi-meter comparison for a chosen parameter), with **zero plant-total summation** across the `31` meters:

| Dashboard Element | Backend Source | Exact Value & Summary Derivation | Engineering Safety Rules |
|---|---|---|---|
| **31-Meter Selector** | `GET /api/v1/meters?plant_id=2011&utility_type=electricity&is_active=true&limit=100` | `items[]` sorted numerically by `meter_id` (`meter_id`, `meter_name`) | Shows all `31` clean meters (`2..30`, `95`, `98`); meter `'1'` is absent |
| **Active Power KPI (kW)** | `/series` or `/latest` (`parameter_code="active_power"`) | **Latest:** last valid point's numeric `value` + `timestamp_utc`; **Avg / Max / Min:** computed on valid `points[]` in window | Preserve negative readings (`-0.0329` on `16`, `29`, `30`); never show `kWh` |
| **Reactive Power KPI (kVAr)** | `/series` or `/latest` (`parameter_code="reactive_power"`) | **Latest**, **Avg**, **Max**, **Min** from `points[]` | Preserve signed capacitive negative kVAr (`-103.1062` kVAr min) |
| **Apparent Power KPI (kVA)** | `/series` or `/latest` (`parameter_code="apparent_power"`) | **Latest**, **Avg**, **Max**, **Min** from `points[]` | Never label or treat as Maximum Demand (`MDI`) |
| **Average Power Factor KPI (`ratio`)** | `/series` or `/latest` (`parameter_code="power_factor"`) | **Latest**, **Window Arithmetic Mean** (labeled clearly as sample average over window, `-1` to `+1`), **Max**, **Min** | Preserve signed range `[-1, +1]`; do **not** sum or average across meters |
| **Frequency KPI (Hz)** | `/series` or `/latest` (`parameter_code="frequency"`) | **Latest**, **Avg**, **Max**, **Min** from `points[]` | Non-additive across meters |
| **5 Historical Trend Charts** | `GET /api/v1/telemetry/plants/2011/meters/{meter_id}/parameters/{param}/series` | `chartData = points.map(p => ({ timestamp: p.timestamp_utc, plotValue: parseMeasurementValue(p.value), qualityStatus: p.quality_status }))` | `connectNulls={false}`; **fix `ElectricalTrendChart` `yDomain`** to allow negative values! |
| **Multi-Meter Comparison** | `GET /api/v1/telemetry/plants/2011/parameters/{param}/series?meter_ids=...` | Compares selected meters side-by-side (`meters[].points`) for one chosen parameter (`active_power`, etc.) | Requires `limit=5000` (since `664` points fit easily inside `5000`, `has_more=false`) and `buildApiUrl` array fix |
| **Energy (kWh), MDI, SLD Totals** | *Not available in Wave 1 DB* | Display explicitly as `"Unavailable — awaiting engineering validation"` | No client-side integration of `kW * h`, no kVAh estimation, no plant totals |

### Distinction of Statistics
- **Latest Reading:** Value of the most recent valid point (`timestamp_utc` largest, via `/latest` or `points[points.length - 1]`).
- **Historical Average:** Arithmetic mean of finite `plotValue` entries across the selected time window (`points.length > 0`), otherwise `"Unavailable"`.
- **Historical Maximum / Minimum:** Exact `Math.max(...)` and `Math.min(...)` across finite `plotValue` entries in the window (retaining negative minimums).

---

## 8. Proposed Integration Design (Minimal & Idiomatic)

Keep the existing CSS tokens, Lucide icons, Recharts library, Vite proxy, and React local state / hooks pattern (no Redux, React Query, or Router needed):

1. **Extend API Client (`frontend/src/api/client.js`):**
   - Update `buildApiUrl` so array query parameters emit repeated keys (`searchParams.append(key, String(item))`), required for `meter_ids`.
2. **Add Dedicated Telemetry API Module (`frontend/src/api/telemetry.js`):**
   - `fetchRegisteredMeters({ plantId = "2011", utilityType = "electricity", signal, baseUrl, fetchImpl })` -> `GET /api/v1/meters`
   - `fetchLatestMeterParameter({ plantId = "2011", meterId, parameterCode, signal, ... })` -> `GET /api/v1/telemetry/plants/{plantId}/meters/{meterId}/parameters/{parameterCode}/latest` (gracefully handling `404` as `null` when a meter has no sample rather than crashing the whole dashboard)
   - `fetchMeterParameterSeries({ plantId = "2011", meterId, parameterCode, startTimeUtc, endTimeUtc, limit = 1000, ... })` -> `/series`
   - `fetchMultiMeterSeries({ plantId = "2011", parameterCode, startTimeUtc, endTimeUtc, meterIds, limit = 5000, ... })` -> multi-meter `/series`
   - Pure helper `summarizeTelemetrySeries(points)` returning `{ latest, average, minimum, maximum, count }`, preserving negative values and returning `null` when `points` is empty.
3. **Add Telemetry Hooks (`frontend/src/hooks/usePlantTelemetry.js`):**
   - `useRegisteredMeters(plantId)` with `loading` / `empty` / `error` / `success` states and `AbortController` cleanup.
   - `useMeterTelemetryDashboard({ plantId, meterId, startTimeUtc, endTimeUtc })` fetching all 5 approved parameters concurrently via `Promise.all` (using a clean `AbortController` + request-ID guard, just like `useElectricityMeasurements.js`), exposing unified `loading`, `empty`, `error` (with `retry`), and `success` states.
4. **Update Chart & Electricity Page Components:**
   - **Fix `ElectricalTrendChart.jsx`:** Remove the `Math.max(0, ...)` floor when negative values exist (or add `allowNegative = true` / natural signed domain `[min - pad, max + pad]`).
   - **Integrate in `ElectricityPage.jsx` (and/or Plant 2011 panel + `DashboardPage.jsx` plant context):**
     - Clear historical-simulation banner noting exact dataset window (`2026-12-20 12:38 IST` to `2026-12-21 12:38 IST`, simulated historical InfluxDB export, not live plant SCADA).
     - Interactive **Meter Selector** populated from all `31` database meters (`2..30`, `95`, `98`, showing `meter_id — meter_name`), plus **Time Window Controls** initialized to cover the persisted historical window (instead of empty `"Today"` relative to `2026-12-23`!) and a **Multi-Meter Comparison** selector (`2–5` meters on one parameter using multi-meter `/series`).
     - Reuse existing `KpiCard` (displaying Latest + Avg / Min / Max sub-caption) and `ElectricalTrendChart` (5 trend charts: Active Power, Reactive Power, Apparent Power, Power Factor, Frequency).

---

## 9. Missing Prerequisites, Issues & Blockers Found

1. **Historical Time Window vs System Clock:** System clock is `2026-12-23`, while ingested Plant 2011 data spans `2026-12-20T08:00:00Z .. 2026-12-21T07:08:26Z`. A naive `"Today"` filter (`2026-12-23`) returns `0` points (`200 OK`, `points: []`). **Stage 2 Mitigation:** Auto-anchor the initial historical query window from the latest available sample (e.g., `[latest - 24h, latest + 1s)` or `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)` with explicit date-range controls), alongside reporting `empty` state honestly if the user narrows to an empty window.
2. **Chart Negative Clipping Bug (`ElectricalTrendChart.jsx` line 55-58):** Currently clamps `yDomain[0]` to `>= 0`. Must fix before rendering Plant 2011 `active_power`, `reactive_power`, and `power_factor`.
3. **Array Query Serialization (`client.js` line 36):** `searchParams.set` breaks repeated `meter_ids` query params. Must use `append` for arrays.
4. **No Plant-Wide Totals / kWh / MDI:** Intentionally blocked until engineering SLD and cumulative reset rules are approved; must remain hidden or explicitly shown as `"Unavailable"`.

---

## 10. Recommended Implementation Sequence for Stage 2

1. **Step 2.1:** Fix array query parameter serialization in `src/api/client.js` and add `node:test` unit tests.
2. **Step 2.2:** Create `src/api/telemetry.js` (`fetchRegisteredMeters`, `fetchMeterParameterSeries`, `fetchMultiMeterSeries`, `fetchLatestMeterParameter`, `summarizeTelemetrySeries`) with thorough `node:test` tests covering negative `-0.0329` parsing, null/empty safety, `404`/`422`/`503` handling, and array serialization.
3. **Step 2.3:** Create `src/hooks/usePlantTelemetry.js` with abort/race protection and tests.
4. **Step 2.4:** Fix signed Y-axis domain in `src/components/charts/ElectricalTrendChart.jsx` (and verify no existing tests break).
5. **Step 2.5:** Wire `ElectricityPage.jsx` (and clean Plant `2011` selector in `DashboardPage.jsx`) to render the `31`-meter dropdown, `5` live KPI cards (Latest/Avg/Min/Max), `5` Recharts trend charts, multi-meter comparison view, historical dataset provenance notice, and explicit `loading` / `empty` / `error` banners.
6. **Step 2.6:** Run `npm test` + `npm run build` + `npm run lint` + live browser verification against local FastAPI + `utility_dashboard_test`.

---

## 11. Files Expected to Change in Stage 2

- **Modified:**
  - `frontend/src/api/client.js`
  - `frontend/src/components/charts/ElectricalTrendChart.jsx`
  - `frontend/src/pages/ElectricityPage.jsx` / `ElectricityPage.css`
  - `frontend/src/pages/DashboardPage.jsx`
- **Created:**
  - `frontend/src/api/telemetry.js`
  - `frontend/src/api/telemetry.test.js`
  - `frontend/src/hooks/usePlantTelemetry.js`
  - (Optional) `frontend/src/components/charts/MultiMeterComparisonChart.jsx`

---

## 12. Beginner-Friendly Guide (Learning Objective)

1. **How React components are organized:** React builds UI out of small reusable building blocks called components. `App.jsx` sits at the top (`LoginPage` or `DashboardPage`). `DashboardPage` draws the outer frame (sidebar + header) and swaps pages (`ElectricityPage`, `WaterPage`, etc.) depending on which tab is clicked. Inside `ElectricityPage`, focused components handle one job each (`KpiCard` shows one number, `ElectricalTrendChart` draws one line chart, `ElectricityMeterTable` renders the table).
2. **How the frontend communicates with FastAPI:** The browser cannot connect to PostgreSQL directly for security and browser-sandbox reasons. Instead, React calls HTTP URLs (like `/api/v1/telemetry/...`) using `fetch()`. Vite's development proxy (`vite.config.js`) forwards `/api/*` requests from port `5173` to FastAPI running on port `8000`, which queries PostgreSQL and returns JSON.
3. **What an API service layer does:** Files in `src/api/` (`client.js`, `telemetry.js`) keep network URLs, error handling, and JSON-to-number conversion out of UI components. React components simply call functions like `fetchMeterParameterSeries(...)` and receive clean JavaScript objects instead of dealing with HTTP status codes or string decimals (`"-0.03290000"`).
4. **How backend JSON becomes chart data:** FastAPI returns `points: [{ timestamp_utc: "2026-12-20T08:00:00Z", value: "-0.03290000", quality_status: "valid" }, ...]`. The API/chart layer converts the string `"value"` into a JavaScript number (`-0.0329`) or `null` if invalid/missing, producing `{ timestamp, plotValue, qualityStatus }` objects ready to plot.
5. **Why loading, empty, and error states matter:** Network requests take time and can fail or return zero rows. Showing a **loading** banner tells users data is arriving; an **empty** state cleanly explains `"No readings in this range"` without faking `0` values; an **error** banner surfaces backend/network issues with a `Retry` button rather than crashing or showing blank cards.
6. **How Recharts consumes telemetry data:** Recharts `<LineChart data={chartData}>` loops over each item in `chartData`. `<XAxis dataKey="timestamp" />` reads timestamps along the bottom (formatted into `Asia/Kolkata` via `formatTrendTimestamp`), and `<Line dataKey="plotValue" connectNulls={false} />` plots every numeric reading while leaving visible gaps at `null` points instead of drawing misleading lines across missing hours.

---

## 13. Git Status & Audit Confirmation

- **Git Working Tree:** Identical to post-Milestone 5E Stage 2 state (`backend/scripts/run_plant_2011_historical_ingestion.py`, `backend/tests/test_plant_2011_ingestion_runner.py`, Milestone 5C–5E reports, plus new audit deliverable `docs/milestone_5F_stage_1_frontend_audit_report.md` and preserved pre-existing untracked files).
- **Safeguards Confirmed:** Zero frontend code modified, zero packages installed/modified, zero backend or database changes made, zero commits or pushes performed.

*Milestone 5F Stage 1 audit complete. Stopped awaiting approval before starting Stage 2 implementation.*
