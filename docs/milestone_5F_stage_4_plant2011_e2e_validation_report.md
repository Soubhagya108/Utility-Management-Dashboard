# Milestone 5F — Stage 4: Plant 2011 Electricity Dashboard End-to-End Validation Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted Milestone 5C–5F Stage 3 working-tree files preserved; zero commits/pushes executed)
- **Overall Runtime & Regression Outcome:** API/Proxy/Logic/Data Integrity/Build Checks **PASSED**; Live Interactive Chrome Browser Checks **BLOCKED** (host Chrome DevTools remote debugging unavailable)

---

## 1. Environment and Startup Results

- **Database:** `utility_dashboard_test` (`postgresql+psycopg`, Alembic revision `0006_telemetry_persistence`).
- **Backend Server (`uvicorn app.main:app --host 127.0.0.1 --port 8000`):** Started cleanly with zero startup errors (`Application startup complete`); verified `Access-Control-Allow-Origin: http://localhost:5173`. Stopped cleanly once HTTP runtime tests concluded.
- **Frontend Server (`http://localhost:5173/`):** Project Vite dev server already active on port `5173` (`PID 6040`), serving `200 OK` HTML (`<div id="root">`) and proxying `/api/v1/*` requests cleanly to FastAPI `http://127.0.0.1:8000`.

---

## 2. Chrome Browser Validation Status (`BLOCKED` vs Runtime API/Controller `PASS`)

- **Live Chrome Interactive Validation (`BLOCKED`):**
  - Invoked `browser` subagent (`chrome_devtools` MCP) to navigate `http://localhost:5173/`, verify rendered SVG charts/tooltips/DOM interactions, and capture screenshots.
  - `mcp_chrome_devtools_list_pages` failed immediately because host Google Chrome did not expose an active remote debugging port (`ENOENT` on `AppData\Local\Google\Chrome\User Data\DevToolsActivePort`).
  - **Consequence:** Live Chrome DOM layout inspection, Recharts SVG pixel verification, mouse-hover tooltips inside a live Chrome tab, and visual screenshots remain **BLOCKED / NOT EXECUTED**. Browser validation is **not** claimed.
- **What Passed Independently:**
  - React 19 SSR component markup rendering ([ElectricityPage.test.js](../frontend/src/pages/ElectricityPage.test.js)) verifying rendered `Plant 2011 (ID: 2011)` markup, five parameter headings, historical UTC window labels, pending-validation notices, negative reactive-power chart badges, loading/empty states, and absence of legacy `Chakan`/`Pune`/`Vithalapur` text.
  - Live Node HTTP runtime validation executing the actual frontend service & controller hooks ([telemetry.js](../frontend/src/api/telemetry.js), [usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js), [plant2011Dashboard.js](../frontend/src/utils/plant2011Dashboard.js), [telemetryChart.js](../frontend/src/utils/telemetryChart.js)) against `http://localhost:5173/api/v1/...` -> FastAPI -> PostgreSQL `utility_dashboard_test`.

---

## 3. API, Vite Proxy, and Meter Selection Results

Executed live HTTP requests through `http://localhost:5173` (Vite `/api` proxy -> FastAPI -> PostgreSQL) via `createPlantMetersController` and `createPlantTelemetryController`:
- **Plant 2011 Registered Meters:** Returned all **`31` active electricity meters** (`loading -> success`), preserving exact backend IDs and spellings (`10: Lighiting_Panel`, `14: MMC_2_Panel+OSL_Shear_Panel`, `16: WBL_1_Coil_Feed_Line`, `95: Utility_SSC_2`, `98: Utility_SSC_1`).
- **Search / Filtering (`filterMetersByQuery`):** Query `"WBL_1"` returned `3` meters (`16`, `17`, `18`), `"WBL"` returned `5` meters (`16`–`20`), and `"16"` returned `1` meter (`16`).
- **Multi-Meter API Dispatch:** `toggleMeterSelection(["2", "16"], "3", "multi")` selected `["2", "16", "3"]`, invoking multi-meter endpoints with repeated `?meter_ids=...` query params cleanly (`mode: "multi_meter"`, `3` independent comparison rows).
- **Rapid Selection Cancellation:** Concurrent controller dispatches `#2 -> #16 -> #24` resolved strictly to final meter `24` (`AbortError` / `requestId` guard suppressed stale earlier responses).
- *Note:* Direct mouse click/keyboard behavior inside Chrome DOM remains **BLOCKED**.

---

## 4. KPI Ground-Truth Comparisons Against PostgreSQL

Read-only SQL aggregations on `normalized_telemetry_samples` (`is_usable_for_official_kpi = true`) matched the UI pipeline (`buildPlant2011KpiCards` + `formatTelemetryValue`) across all five approved parameters:

| Meter | Parameter (Unit) | DB Sample Count | PostgreSQL Ground Truth (Latest / Avg / Min / Max) | Frontend UI Pipeline Output (Latest / Avg / Min / Max) |Match |
|---|---|---:|---|---|---|
| `2` (`Plant_SSC_1`) | `active_power` (kW) | `25` | `194.257` / `90.757` / `5.576` / `245.567` | `194.26` / `90.76` / `5.58` / `245.57` | PASS |
| `2` (`Plant_SSC_1`) | `reactive_power` (kVAr) | `25` | `78.613` / `37.3736` / `0.304` / `78.613` | `78.61` / `37.37` / `0.3` / `78.61` | PASS |
| `2` (`Plant_SSC_1`) | `apparent_power` (kVA) | `25` | `196.928` / `98.3445` / `5.708` / `259.823` | `196.93` / `98.34` / `5.71` / `259.82` | PASS |
| `2` (`Plant_SSC_1`) | `power_factor` (ratio) | `25` | `0.928` / `0.9336` / `0.839` / `0.999` | `0.928` / `0.9336` / `0.839` / `0.999` | PASS |
| `2` (`Plant_SSC_1`) | `frequency` (Hz) | `25` | `49.887` / `50.0124` / `49.887` / `50.085` | `49.89` / `50.01` / `49.89` / `50.09` | PASS |
| `16` (`WBL_1_Coil_Feed_Line`) | `active_power` (kW) | `19` | `7.4103` / `8.2028` / **`-0.0329`** / `13.3167` | `7.41` / `8.2` / **`-0.0329`** / `13.32` | PASS |
| `16` (`WBL_1_Coil_Feed_Line`) | `reactive_power` (kVAr) | `19` | `0.4831` / `0.2867` / **`-6.993`** / `2.4178` | `0.48` / `0.29` / **`-6.99`** / `2.42` | PASS |
| `16` (`WBL_1_Coil_Feed_Line`) | `apparent_power` (kVA) | `19` | `7.4237` / `8.6852` / `5.6306` / `13.6074` | `7.42` / `8.69` / `5.63` / `13.61` | PASS |
| `16` (`WBL_1_Coil_Feed_Line`) | `power_factor` (ratio) | `19` | `0.997` / `0.6209` / **`-0.999`** / `0.999` | `0.997` / `0.6209` / **`-0.999`** / `0.999` | PASS |
| `16` (`WBL_1_Coil_Feed_Line`) | `frequency` (Hz) | `19` | `49.906` / `50.0192` / `49.906` / `50.08` | `49.91` / `50.02` / `49.91` / `50.08` | PASS |

All `latestTimestampUtc` values matched `2026-12-21T07:08:26Z` (`2026-12-21T12:38:26+05:30` IST). Cross-meter totals remain suppressed (`include_in_plant_total=false`).

---

## 5. Chart Data & Y-Axis Domain Verification (`ElectricalTrendChart` Data Layer PASS / Live Chrome SVG `BLOCKED`)

- **Meter `16` Active Power (`buildSingleSeriesChartData`):** Computed `yDomain = [-2.03534, 15.31914]` (preserving `-0.0329 kW` below zero without clamping) across `20` chart rows (`19` actual readings + `1` synthetic `"missing"` placeholder breaking `connectNulls={false}` over `2026-12-20T20:00:00Z..2026-12-21T01:00:00Z`).
- **Multi-Meter `2`, `16`, `3` Reactive Power (`buildMultiSeriesChartData`):** Computed `yDomain = [-130.36408, 105.87088]` across `25` shared timestamps, preserving Meter `3`'s `-103.1062 kVAr` minimum.
- **Limitation:** Visual chart rendering, Recharts `<ResponsiveContainer>` resizing, and interactive pointer hover in Chrome remain **BLOCKED**.

---

## 6. Historical Range Validation

- **Default Window:** `2026-12-20T07:08:26Z` to `2026-12-21T07:08:27Z` returned all `25` samples for Meter `2` and `19` samples for Meter `16`.
- **`Last 6h` Preset:** `2026-12-21T01:08:26Z` to `2026-12-21T07:08:27Z` returned `7` live points for Meter `16`.
- **Empty Archive Sub-Window:** Custom validated range `2026-12-20T19:30:00Z` to `2026-12-21T01:30:00Z` returned `0` points for Meter `16` and transitioned `createPlantTelemetryController` to `status: "empty"` cleanly.
- **Out-of-Archive Guard:** `validateHistoricalWindowSelection` rejected `2026-12-23` dates cleanly with inline validation errors (no current-day fabrication).

---

## 7. Backend Unavailable & Retry Recovery Validation

Executed against the running Vite proxy (`http://localhost:5173`):
1. Stopped FastAPI (`uvicorn`) while Vite stayed running.
2. Both `createPlantMetersController` and `createPlantTelemetryController` received HTTP **`502`** from the Vite proxy, transitioned cleanly to `status: "error"` (`"The backend service or database is unavailable."`), and cleared stale data (`data: null`).
3. Restarted `uvicorn` on `127.0.0.1:8000` and re-ran both controllers (simulating Retry): immediate recovery to `status: "success"` (`31` meters, `19` Meter-`16` points), then stopped `uvicorn` cleanly.

---

## 8. Post-Validation PostgreSQL Integrity Verification

Direct read-only PostgreSQL query confirmed zero mutations across all E2E checks:
- Database: `utility_dashboard_test` (`alembic_version = 0006_telemetry_persistence`)
- Active electricity meters (`plant_id="2011"`): **`31`**
- Registered `meter_parameters`: **`155`**
- Registered `meter_parameter_mappings`: **`155`**
- `telemetry_source_observations`: **`3,320`**
- `normalized_telemetry_samples`: **`3,320`**
- `telemetry_ingestion_jobs`: **`2`**
- `quarantined_telemetry_records`: **`0`**

---

## 9. Regression Verification Summary

| Suite / Command | Outcome | Exact Breakdown |
|---|---|---|
| **Backend Telemetry Query Pytest** (`python -m pytest tests/test_telemetry_queries.py tests/test_telemetry_queries_api.py -v`, executed unsandboxed after sandboxed `TestClient` loopback wait) | **11 passed, 2 skipped, 0 failed** (`1.20 s`) | `11` unit + FastAPI SQLite `TestClient` HTTP contract tests passed (`test_telemetry_queries.py`: `3 passed, 1 skipped`; `test_telemetry_queries_api.py`: `8 passed, 1 skipped`). The `2` skipped tests are PostgreSQL-isolated tests awaiting explicit `TEST_POSTGRES_URL` env var; those exact routes were verified live against `utility_dashboard_test` in Section 3–4. |
| **Frontend Node Test Suite** (`node --test` across all `13` test files) | **80 passed, 0 failed, 0 skipped** (`3098.10 ms`) | Preserves all `63` baseline + `9` Stage 2 + `8` Stage 3 tests/SSR checks unchanged. |
| **Frontend ESLint** (`eslint .`) | **0 errors, 0 warnings** (`exit 0`) | Clean across all `.js` and `.jsx` source files. |
| **Vite Production Build** (`vite build`) | **Succeeded (`exit 0`)** (`1.82 s`) | `2843 modules transformed`; zero build errors. |

---

## 10. Non-Zero Commands Observed & Actual Classification

| Event / Command | Exit Code | Root Cause & Classification | Subsequent Status |
|---|---|---|---|
| `browser` subagent `mcp_chrome_devtools_list_pages` | N/A (Tool error) | **Environment blocker (`DevToolsActivePort` `ENOENT`)** — Host Chrome lacks remote debugging enabled; not an app defect. | Remains **BLOCKED** |
| Sandboxed `pytest tests/test_telemetry_queries.py tests/test_telemetry_queries_api.py -v` (`task-3290`) | Canceled at `60s+` | **Sandbox restriction** — `starlette.testclient.TestClient` loopback async portal blocked inside Windows sandbox; prior `task-3267` had also been canceled on interruption. | **PASSED** (`11 passed, 2 skipped` in `1.20 s`) when run with `BypassSandbox: true` |
| Duplicate Vite startup (`task-3230`) | `1` | **Pre-existing dev server** (`PID 6040` already serving `:5173`). | Superseded by active `http://localhost:5173/` (`200 OK`) |
| Sandboxed PostgreSQL preflight check | `1` | **Sandbox restriction** (host PostgreSQL `:5432` TCP blocked inside sandbox, plus two inline shell quoting/import typos). | **PASSED** (`exit 0`) via `BypassSandbox: true` |
| Initial inline E2E assertion (`3 !== 5`) | `1` | **Inline script expectation bug** — assumed `"WBL_1"` matched `5` meters when only `3` contain `"WBL_1"` (`WBL_AC_Panel` and `WBL_Magnetic_stacker` match `"WBL"`). | **PASSED** (`exit 0`) after fixing expectation (`"WBL_1"`=`3`, `"WBL"`=`5`) |

**Application Defects Discovered:** `0`.

---

## 11. Remaining Limitations & Recommended Next Steps

### Known Limitations
- Interactive Chrome rendering, Recharts SVG pointer tooltips, responsive browser viewport screenshots, and DOM event tests were not run due to missing Chrome remote debugging.
- The `2` PostgreSQL-isolated pytest cases require `TEST_POSTGRES_URL` pointing to `utility_dashboard_telemetry_test` when running isolated DB pytest checks.
- Plant-level SLD totals, `kWh`/`kVAh`, `MDI`, contract demand, and intensity per unit remain intentionally disabled pending electrical engineering sign-off.

### Recommended Next Steps
1. Perform a quick manual visual smoke check (or re-run the `browser` validator once Chrome is launched with remote debugging via `chrome://inspect/#remote-debugging`) to capture screenshots of single-meter negative curves and multi-meter comparisons.
2. When approved, create clean staged Git commits covering the reviewed Milestone 5C–5F deliverables (excluding raw datasets, database dumps, and `.env` secrets).
