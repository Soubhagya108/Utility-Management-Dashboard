# Plant Selector Stage 2 — Electricity Overview Correction Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted changes preserved; zero commits/pushes made)
- **Full Node Test Suite:** **`89 passed, 0 failed, 0 skipped`** (`5777.18 ms` across `16` test files)
- **ESLint:** **`0 errors, 0 warnings`** (`exit 0`)
- **Vite Production Build:** **`✓ built in 3.48s`** (`2842` modules transformed)

---

## 1. Root Cause of the Original Issue

During Stage 2 of the global plant selector update, non-mock Overview rendering was intentionally replaced with placeholder cards so legacy `Chakan`/`Vithalapur`/`Pune` mock figures would not leak onto `Plant 2011`. As a result, `DashboardPage.jsx` hardcoded the Overview **Electricity** card as `Unavailable` for `Total kWh`, `Power Factor`, `SLD`, and overall status—even though the same application already had verified meter discovery and historical telemetry APIs serving all `31` Plant 2011 meters on the `Electricity` tab.

---

## 2. Existing API and Hooks Reused

Zero new backend routes, schemas, or duplicate fetch helpers were added. Overview directly reuses the Milestone 5F Stage 2 API & hook layer:
- **`usePlantMeters` ([usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js)):** Calls `GET /api/v1/meters?plant_id={selectedPlantId}&utility_type=electricity&is_active=true` whenever Overview is active and a valid registered plant is selected via `usePlantSelection()`.
- **`usePlantTelemetry` ([usePlantTelemetry.js](../frontend/src/hooks/usePlantTelemetry.js)):** Passes the active plant's registered meter IDs and `APPROVED_PLANT_2011_PARAMETER_CODES` (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`) with `resolveWindowFromLatest: true` and `limit: MAX_TELEMETRY_SERIES_LIMIT` (`5000`), automatically issuing multi-meter series queries (`GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series`) or single-meter queries (`GET .../meters/{meter_id}/...`) without hardcoding `"2011"` or any specific plant's timestamps.
- **`buildMultiMeterComparisonRows` & `formatTelemetryValue` ([plant2011Dashboard.js](../frontend/src/utils/plant2011Dashboard.js), [telemetryChart.js](../frontend/src/utils/telemetryChart.js)):** Computes per-meter latest readings, timestamps, and negative-preserving formatted strings strictly from official-KPI-eligible samples (`isUsableForOfficialKpi`).

---

## 3. UI Changes Implemented

1. **Overview Electricity KPI Card ([DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx), [overviewElectricity.js](../frontend/src/utils/overviewElectricity.js)):**
   - Displays `{reportingMeterCount} / {totalRegisteredMeters}` (`reporting meters`), meter-level Active Power range (`Meter kW`, e.g., `-0.0329–... kW`), explicit `Pending` indicators for `Total kWh` and `SLD / PF`, and the latest observation timestamp.
   - Retains the **Open Electricity monitoring** navigation button to jump straight into the full interactive Electricity dashboard.
   - Respects `plantsStatus` and switches dynamically with the global plant selector; displays loading, error (**Retry**), empty, and unconfigured states cleanly.
2. **Overview Meter-Level Electrical Telemetry Panel ([OverviewElectricitySection.jsx](../frontend/src/components/overview/OverviewElectricitySection.jsx), [App.css](../frontend/src/App.css)):**
   - Renders explicit historical snapshot UTC + IST timestamps.
   - Shows per-meter observed parameter ranges for **Active Power (`kW`)**, **Reactive Power (`kVAr`)**, **Apparent Power (`kVA`)**, **Power Factor (`ratio`)**, and **Frequency (`Hz`)**, plus a clearly marked **Total kWh & SLD Hierarchy: Pending validation** card.
   - Includes a compact scrollable per-meter table (first `6` meters by default with a `Show all N meters` / `Show compact (6)` toggle) listing each meter's latest Active Power, Reactive Power, Apparent Power, Power Factor, Frequency, and Latest Reading timestamp.
   - Displays dedicated `loading`, `error` (with **Retry** button), `empty`, `unconfigured` (`0` registered meters), and `idle` banners styled directly inside `App.css` so Overview renders properly before lazy `ElectricityPage.css` loads.

---

## 4. Engineering Safeguards Enforced

- **Zero Plant-Wide Summation:** Because `include_in_plant_total=false` across all `31` meters until SLD topology is confirmed, meter power values are kept strictly per meter (never summed and never labeled as plant totals).
- **No Unapproved Plant Power Factor:** Never computes a cross-meter arithmetic average for Power Factor (`Plant Power Factor` card stays `Unavailable`).
- **Pending Total kWh & SLD:** `Total kWh` and `SLD` stay explicitly `Pending` / `Pending validation`; instantaneous `kW` is never integrated into `kWh`.
- **Signed Negatives & Missing Data Integrity:** Negative values (`-0.0329 kW`, `-103.11 kVAr`, `-0.999` PF) remain preserved; missing parameters remain `Unavailable` (never substituted with `0`).
- **Historical Timestamp Clarity:** Clearly marks observations as historical snapshots along with exact formatted IST and ISO-8601 UTC timestamps.

---

## 5. Tests and Verification Results

- **Added [overviewElectricity.test.js](../frontend/src/utils/overviewElectricity.test.js) (`3` test suites/cases):**
  1. `buildOverviewElectricitySummary` & `buildOverviewElectricityKpiCard`: verifies `2 / 3 reporting meters`, latest timestamp extraction, preserved negative values (`-0.0329 kW`, `-0.999` PF), `Unavailable` missing parameter ranges, `Pending` `Total kWh` / `SLD / PF`, and zero cross-meter sums (`194.22` absent).
  2. `resolveOverviewElectricityStatus` & controller flows: verifies `loading`, `unconfigured`, `empty`, `error` (`503`), Retry recovery, and plant switching (`2011` -> `2012` returning empty instead of Plant 2011 meters).
  3. `OverviewElectricitySection` React 19 Vite SSR rendering: verifies rendered negative values, `Unavailable` missing cells, `Pending validation`, UTC timestamp badge, `error` Retry button, and `unconfigured` Plant `2012` empty state without Plant `2011` leakage.
- **Full Node Test Suite:** **`89 passed, 0 failed, 0 skipped`** (`5777.18 ms` across `16` test files).
- **ESLint (`eslint .`):** **`0 errors, 0 warnings`**.
- **Vite Production Build (`vite build`):** **`✓ built in 3.48s`** (`2842` modules transformed).

---

## 6. Files Changed

### Created
- [overviewElectricity.js](../frontend/src/utils/overviewElectricity.js)
- [OverviewElectricitySection.jsx](../frontend/src/components/overview/OverviewElectricitySection.jsx)
- [overviewElectricity.test.js](../frontend/src/utils/overviewElectricity.test.js)
- [plant_selector_stage_2_electricity_overview_correction_report.md](./plant_selector_stage_2_electricity_overview_correction_report.md)

### Modified
- [DashboardPage.jsx](../frontend/src/pages/DashboardPage.jsx)
- [App.css](../frontend/src/App.css)

*(Confirmed unmodified: [ElectricityPage.jsx](../frontend/src/pages/ElectricityPage.jsx), backend files, PostgreSQL database, migrations, dependencies, and Git history.)*

---

## 7. Remaining Limitations

- Overview's `usePlantTelemetry` call uses `resolveWindowFromLatest: true`, which anchors the `24h` window from the first sorted meter's `/latest` reading (`normalizedMeterIds[0]`); if a future multi-meter plant registers a first meter without `active_power` data while later meters have readings, `/latest` falls back cleanly to default bounds unless enhanced to scan additional meters.
- Water, Compressed Air, Gas, Diesel / DG, and Production telemetry integration on Overview remain outside this scope.
- Interactive live Chrome DevTools inspection on Overview remains deferred until Chrome remote debugging is enabled on the host.
