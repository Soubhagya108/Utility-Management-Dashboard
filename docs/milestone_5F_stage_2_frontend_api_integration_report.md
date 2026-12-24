# Milestone 5F — Stage 2: Plant 2011 Frontend API Integration Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted changes only)
- **Test Results:** **`72 passed, 0 failed`** (`node --test`, `775.49 ms`); ESLint **`0 errors, 0 warnings`**

---

## 1. Files Created & Modified

### Modified
- [client.js](../frontend/src/api/client.js) — Updated `buildApiUrl()` to serialize array query parameters as repeated keys (`?meter_ids=2&meter_ids=4`) while preserving scalar and null/undefined/empty behavior.

### Created
- [telemetry.js](../frontend/src/api/telemetry.js) — Framework-independent Plant 2011 meter discovery and canonical telemetry API service functions + `summarizeTelemetrySeries()`.
- [usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js) — React hooks (`usePlantMeters`, `usePlantTelemetry`) and abort-safe request controllers (`createPlantMetersController`, `createPlantTelemetryController`).
- [telemetry.test.js](../frontend/src/api/telemetry.test.js) — Focused Node unit tests for query serialization, service URLs/validation, hook state transitions, stale-request cancellation, negative value preservation, and historical window defaults.
- [milestone_5F_stage_2_frontend_api_integration_report.md](./milestone_5F_stage_2_frontend_api_integration_report.md) — This report.

### Unmodified Scope Guardrails
- Zero changes to `ElectricityPage.jsx`, `DashboardPage.jsx`, KPI cards, charts, `package.json`, `package-lock.json`, backend endpoints, or PostgreSQL databases.

---

## 2. Backend API Routes Integrated

All calls use relative `/api/v1/...` paths (proxied by Vite to FastAPI in dev) via [client.js](../frontend/src/api/client.js):

1. **`GET /api/v1/meters`** (`fetchPlantMeters`)
   - Query params: `plant_id`, `utility_type`, `is_active`, `limit`, `offset` (`has_more` pagination loop up to `maxPages = 20`).
   - Preserves backend `meter_id` and `meter_name` verbatim without substituting mock plant lists.
2. **`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest`** (`fetchLatestTelemetryReading`)
   - Supports optional `allowNotFound = true` (returning `null` cleanly on HTTP `404` when a meter has no sample).
3. **`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series`** (`fetchTelemetryTimeSeries`)
   - Query params: `start_time_utc`, `end_time_utc`, `limit` (`1..5000`).
4. **`GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series`** (`fetchMultiMeterTelemetrySeries`)
   - Query params: repeated `meter_ids` (`?meter_ids=2&meter_ids=16` when provided), `start_time_utc`, `end_time_utc`, `limit` (`1..5000`).

---

## 3. Request & Normalized Response Structures

- **Meters (`fetchPlantMeters`):** Returns `{ plantId, items: [...], total, hasMore }`, where each item contains `{ meterId, meterCode, meterName, utilityType, scopeType, meterRole, plantId, areaId, parentMeterId, includeInPlantTotal, isActive, createdAt, updatedAt }` sorted naturally by `meterId`.
- **Sample Point (`normalizeTelemetrySamplePoint`):** Converts backend `TelemetrySamplePoint` decimal string `value` via `parseMeasurementValue()` (preserving negatives such as `-0.0329`, keeping `null`/invalid values `null` instead of `0`) and retains `timestampUtc`, `timestampMs`, `unitCode`, `unitSymbol`, `qualityStatus`, `resolutionStatus`, `isConflicted`, `isUsableForOfficialKpi`, `sourceId`, `lastJobId`.
- **Summary (`summarizeTelemetrySeries`):** Computes `{ latestPoint, latestValue, average, minimum, maximum, validCount }` strictly from `isUsableForOfficialKpi && Number.isFinite(value)` points (returning `null` values and `validCount: 0` when empty).
- **Single-Meter Series (`fetchTelemetryTimeSeries`):** Returns `{ plantId, plantName, meterId, meterName, parameterCode, parameterDisplayName, unitCode, unitSymbol, startTimeUtc, endTimeUtc, limit, returnedCount, hasMore, points, summary }`.
- **Multi-Meter Series (`fetchMultiMeterTelemetrySeries`):** Returns `{ plantId, plantName, parameterCode, parameterDisplayName, startTimeUtc, endTimeUtc, limit, totalReturned, hasMore, meters: [{ meterId, meterName, meterParameterId, unitCode, unitSymbol, returnedCount, points, summary }] }`.

---

## 4. Query Serialization Changes ([client.js](../frontend/src/api/client.js))

Updated `buildApiUrl(path, query, explicitBaseUrl)`:
- When `Array.isArray(value)` is passed (e.g., `meter_ids: [2, 4]`), iterates elements and invokes `searchParams.append(key, String(item))` for each defined, non-null, non-empty element, producing `?meter_ids=2&meter_ids=4`.
- Scalar values continue calling `searchParams.set(key, String(value))`, skipping `undefined`, `null`, and `""`.

---

## 5. Custom Hook Behavior ([usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js))

Both `usePlantMeters` and `usePlantTelemetry` wrap pure controller factories (`createPlantMetersController`, `createPlantTelemetryController`):
- **States Returned:** `status` (`"idle" | "loading" | "success" | "empty" | "error"`), `data`, `error`, and `refetch()`.
- **Idle / Empty Guard:** Skips network calls cleanly with `status: "idle"` when `enabled === false`, `plantId` is blank, `meterIds` is empty, or `parameterCodes` is empty; sets `status: "empty"` when backend returns `0` meters or `0` points across requested series.
- **Single vs Multi-Meter Dispatch:** A single selected meter ID triggers concurrent `fetchTelemetryTimeSeries` calls per requested parameter (`Promise.all`); multiple selected meter IDs trigger concurrent `fetchMultiMeterTelemetrySeries` calls.
- **Dependency Stability:** Normalizes `meterIds` and `parameterCodes` into stable comma-joined dependency keys so inline React array literals never cause infinite refetch loops.
- **Race / Stale Request Protection:** Every `run()` increments a monotonic `latestRequestId`, creates an `AbortController`, aborts any in-flight request before starting a newer one (and on React unmount cleanup), and ignores `AbortError` or stale responses whose `requestId !== latestRequestId`.

---

## 6. Historical Date-Window Handling

- Plant 2011 ingested telemetry covers `2026-12-20T08:00:00Z` through `2026-12-21T07:08:26Z`.
- Rather than assuming today's clock date (`new Date()`), `createPlantTelemetryController` uses `PLANT_2011_HISTORICAL_WINDOW` (`startTimeUtc = "2026-12-20T07:08:26Z"`, `endTimeUtc = "2026-12-21T07:08:27Z"`, half-open upper bound capturing the `07:08:26Z` last snapshot) whenever explicit `startTimeUtc`/`endTimeUtc` are omitted.
- When `resolveWindowFromLatest: true` is passed without explicit bounds, it queries `/latest` for the primary meter/parameter and derives a `[latest - 24h, latest + 1s)` window via `buildHistoricalWindowFromLatest()`, falling back safely to `PLANT_2011_HISTORICAL_WINDOW` if `/latest` returns `404`.

---

## 7. Test Coverage, ESLint & Regression Results

- **Full Node Test Suite (`node --test` across all 11 test files):** **`72 passed, 0 failed`** (`775.49 ms`):
  - Existing regression baseline: **`63 passed, 0 failed`** (unchanged and unweakened).
  - New telemetry integration suite ([telemetry.test.js](../frontend/src/api/telemetry.test.js)): **`9 passed, 0 failed`**, covering array query serialization, scalar regression, multi-page meter retrieval with exact backend names (`10: Lighiting_Panel`, `14: MMC_2_Panel+OSL_Shear_Panel`), `/latest` negative `-0.0329` & `404 -> null`, single-meter series + `summary` statistics, multi-meter repeated `meter_ids`, empty-state null safety, `503` error state, `historical_default` vs `latest_anchored_24h` windows, idle guard, and stale-request `AbortController` cancellation.
- **ESLint (`npx eslint .`):** **`0 errors, 0 warnings`**.

---

## 8. Unresolved Backend Limitations (Carried Safely into Stage 3)

- Backend endpoints do not compute server-side `avg`/`min`/`max`; Stage 2 derives per-meter window statistics client-side in `summarizeTelemetrySeries()`.
- Plant-total energy (`kWh`), `MDI`, and SLD topology remain unavailable (`include_in_plant_total = false`) until engineering sign-off.
- No telemetry endpoint accepts relative named periods (`Today`, `Week`); Stage 3 UI period/date controls must map to explicit ISO-8601 UTC bounds.

---

## 9. Suggested Next-Stage Sequence (Stage 3)

1. Fix negative Y-axis clamping (`Math.max(0, ...)`) in [ElectricalTrendChart.jsx](../frontend/src/components/charts/ElectricalTrendChart.jsx).
2. Wire `usePlantMeters` and `usePlantTelemetry` into [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx) (and Plant 2011 context in [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx)) with a `31`-meter selector, historical range controls, `5` KPI cards (`Latest` + `Avg/Min/Max`), `5` trend charts, multi-meter comparison, and `loading`/`empty`/`error` states.
3. Run `node --test`, `eslint`, Vite build, and live browser E2E verification against FastAPI + `utility_dashboard_test`.

---

## 10. Beginner-Friendly Walkthrough (Learning Objective)

1. **What an API service file does ([telemetry.js](../frontend/src/api/telemetry.js)):** It is a plain JavaScript module whose only job is talking to FastAPI endpoints, validating inputs, parsing backend decimal strings like `"-0.03290000"` into numbers, and returning clean objects (`{ points, summary }`).
2. **Why separate API calls from React components:** Separating network logic from JSX keeps UI components simple and focused on layout/display, lets you test URL formatting and error handling in Node without launching a browser, and lets multiple components reuse the same backend calls.
3. **What a custom React hook does ([usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js)):** A custom hook packages `useState`, `useEffect`, and request-cancellation (`AbortController`) into one reusable function (`usePlantTelemetry(...)`) so components just read `{ status, data, error, refetch }` without rewriting fetch boilerplate.
4. **How `useState` and `useEffect` manage API data:** `useEffect` watches inputs (`meterIds`, `parameterCodes`, `startTimeUtc`, `endTimeUtc`) and starts fetching when they change. As the fetch starts, completes, fails, or returns empty data, `setState` updates React state and triggers a clean re-render.
5. **How loading, error, and empty states work:** Before data arrives, `status === "loading"` renders a spinner/loading banner; if the request fails, `status === "error"` displays `error.message` plus a Retry button; if the backend returns `0` points (`points: []`), `status === "empty"` shows a clear "No readings available" message rather than faking `0`.
6. **How array query parameters reach FastAPI:** `buildApiUrl()` converts `meter_ids: ["2", "16"]` into `?meter_ids=2&meter_ids=16` using `searchParams.append`. FastAPI reads repeated query keys into Python `meter_ids: list[str]` automatically.

### End-to-End Flow Example
```text
React Component (e.g., meter selector picks "16" & "active_power")
  -> usePlantTelemetry({ plantId: "2011", meterIds: "16", parameterCodes: ["active_power"] })
    -> createPlantTelemetryController sets status="loading", calls fetchTelemetryTimeSeries(...)
      -> requestJson("/api/v1/telemetry/plants/2011/meters/16/parameters/active_power/series", { query })
        -> Vite /api proxy forwards HTTP GET to FastAPI read_telemetry_time_series()
          -> telemetry_queries.get_telemetry_time_series() queries normalized_telemetry_samples in PostgreSQL
        <- FastAPI returns JSON TelemetryTimeSeriesResult (with "-0.03290000" decimals)
      <- telemetry.js normalizes values & computes summarizeTelemetrySeries()
    <- controller confirms request is not stale/aborted and updates state (status="success")
<- React re-renders with typed points and KPI summary ready for Stage 3 charts and cards.
```

*Milestone 5F Stage 2 complete. Stopped awaiting approval before starting Stage 3 UI integration.*
