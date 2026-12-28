# Milestone W1B — Frontend Utility-Neutral Cumulative Consumption Integration Report

**Status:** Implemented & Verified (Stopped after W1B; awaiting approval before W1C)  
**Approved Plan:** [milestone_W1_water_foundations_implementation_plan.md](./milestone_W1_water_foundations_implementation_plan.md) (Stage W1B only)  
**Prerequisite Backend Report:** [milestone_W1A_backend_implementation_report.md](./milestone_W1A_backend_implementation_report.md)

---

## 1. Files Modified

1. `frontend/src/api/telemetry.js` — Generalized single-meter and multi-meter cumulative consumption normalizers (`consumptionValue`, `plantTotalValue`, `selectedMetersTotalValue`, `unitCode`, `unitSymbol`) while preserving all legacy `*_kwh` fields and `unavailable`/null guards.
2. `frontend/src/hooks/usePlantTelemetry.js` — Added `utilityType = "electricity"` and `allowElectricityArchiveFallback` safeguards to `createPlantTelemetryController` and `usePlantTelemetry` so non-Electricity callers (including Water) cannot inherit Electricity parameter defaults or `PLANT_2011_HISTORICAL_WINDOW` fallback dates.
3. `frontend/src/hooks/useCumulativeEnergy.js` — Added utility-neutral `utilityType` guarding inside `createPeriodConsumptionController` / `usePeriodConsumption` and exported `useCumulativeConsumption` while keeping existing Electricity exports, signatures, and defaults intact.
4. `frontend/src/api/telemetry.test.js` — Added parity checks on existing cumulative tests plus dedicated W1B tests covering Water `KL` single/multi-meter payloads, legacy Electricity fallbacks, mixed-unit/`unavailable` suppression, and `createPlantTelemetryController` Water archive-fallback guards.
5. `frontend/src/hooks/useCumulativeEnergy.test.js` — Added `useCumulativeConsumption` export/controller tests covering explicit Water parameter routing (`total_volume`), omission safeguards, and unchanged Electricity defaults.

No UI pages (`WaterPage.jsx`, `DashboardPage.jsx`, `ElectricityPage.jsx`), backend files, Alembic migrations, database records, synthetic dataset files, or Git history were modified in W1B.

---

## 2. Normalization Changes (`frontend/src/api/telemetry.js`)

- **Single-meter & per-meter body (`normalizePeriodConsumptionBody`):**
  - Prefers `consumption_value` when supplied and falls back to `consumption_kwh` when normalizing `consumptionValue` and `consumptionValueRaw`.
  - Preserves legacy `consumptionKwh` and `consumptionKwhRaw`.
  - Enforces `null` on both numeric fields whenever `status === "unavailable"`.
  - Retains all warnings, continuity diagnostics, gap counts/seconds, boundary metadata, and traceability IDs unchanged without unit conversion or fabricated defaults.
- **Multi-meter envelope (`fetchMultiMeterPeriodConsumption`):**
  - Normalizes `plantTotalValue`, `selectedMetersTotalValue`, `unitCode`, and `unitSymbol`, while retaining `plantTotalKwh` and `selectedMetersTotalKwh`.
  - Respects explicit backend envelope `unit_code: null` (e.g., `UNIT_MISMATCH_ACROSS_SELECTED_METERS`) instead of inferring from member rows; derives uniform member unit only when a legacy pre-W1A payload omits `unit_code`.
  - Enforces `selectedMetersTotalValue = null` and `selectedMetersTotalKwh = null` whenever `selected_meters_total_status === "unavailable"`.

---

## 3. Hook Changes

- **`usePlantTelemetry` & `createPlantTelemetryController` (`frontend/src/hooks/usePlantTelemetry.js`):**
  - Preserves default `utilityType = "electricity"`, `plantId = PLANT_2011_ID`, `parameterCodes = APPROVED_PLANT_2011_PARAMETER_CODES`, and `PLANT_2011_HISTORICAL_WINDOW` fallback when `utilityType === "electricity"`.
  - When `utilityType !== "electricity"` (e.g., `"water"`) or `allowElectricityArchiveFallback === false`:
    - Does not inherit `PLANT_2011_ID` or `APPROVED_PLANT_2011_PARAMETER_CODES`.
    - Emits `"idle"` if `plantId`, `meterIds`, or `parameterCodes` are omitted.
    - Emits `"empty"` with zero `/series` requests if explicit timestamps are missing and `resolveWindowFromLatest` returns no sample — never substituting `PLANT_2011_HISTORICAL_WINDOW` or fabricating a Water date range.
- **`useCumulativeConsumption` & `createPeriodConsumptionController` (`frontend/src/hooks/useCumulativeEnergy.js`):**
  - Added `utilityType` scoping inside `createPeriodConsumptionController.run` and `usePeriodConsumption` (`"electricity"` preserves `PLANT_2011_ID` + `"energy_consumption"` defaults; non-Electricity requires explicit `plantId` and `parameterCode` or stays `"idle"`).
  - Exported `useCumulativeConsumption` (defaulting `utilityType = "water"`) reusing `usePeriodConsumption` cleanly without breaking any existing `useCumulativeEnergy.js` consumers (`CumulativeEnergySection.jsx`).

---

## 4. Electricity Compatibility & Water `KL` Test Results

- **Targeted tests (`node --test src/api/telemetry.test.js src/hooks/useCumulativeEnergy.test.js`):** **`17 passed, 0 failed`**.
  - Existing Electricity single-meter, multi-meter, `allowNotFound`, negative-value, Stage 5 (`current`, `voltage_p2n`, `voltage_p2p`), and E1/E2 consumption & ledger tests all passed with additive `consumptionValue`/`selectedMetersTotalValue`/`plantTotalValue` parity verified.
  - Water `KL` tests confirmed single-meter `consumptionValue = 85.5`, `unitCode = "KL"`, `unitSymbol = "KL"`, `consumptionKwh = null`; multi-meter partial `selectedMetersTotalValue = 125.75`, `selectedMetersTotalStatus = "partial"`, `plantTotalValue = null`; and mixed `KL`+`L` / `unavailable` envelopes suppressing numeric totals (`selectedMetersTotalValue = null`).
  - Hook tests confirmed Water never inherits `APPROVED_PLANT_2011_PARAMETER_CODES`, `PLANT_2011_HISTORICAL_WINDOW`, or `energy_consumption`, while Electricity archive defaults stay intact.

---

## 5. Full Frontend Test, Lint & Build Results

Executed from `frontend/`:
1. **`npm test` (`node --test`):** **`104 passed, 0 failed, 0 skipped`** (`7355ms`, including `ElectricityPage.test.js`, `OverviewElectricitySection`, `GlobalPlantSelector.test.js`, `telemetry.test.js`, `useCumulativeEnergy.test.js`, `mockKpiSafety.test.js`).
2. **`npm run lint` (`eslint .`):** Exited `0` (zero errors/warnings).
3. **`npm run build` (`vite build`):** Exited `0` (`2847` modules transformed, built in `2.60s`).

---

## 6. Backend, Synthetic Data & Database Non-Interference

- Zero files modified in `backend/` or `synthetic_data/` during W1B.
- `utility_dashboard_test` (`0006_telemetry_persistence`) read-only check verified baseline counts unchanged (`plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `telemetry_ingestion_jobs=5`, `telemetry_source_observations=5951`, `normalized_telemetry_samples=5951`, `cumulative_register_intervals=639`, `quarantined_telemetry_records=50`).

---

## 7. Remaining Limitations

1. `WaterPage.jsx` and `DashboardPage.jsx` UI wiring (Stage W1C) has not started yet; `WaterPage.jsx` still awaits Stage W1C approval to drop legacy `mock/waterData.js` usage and render backend meter readiness states (`GET /api/v1/meters?utility_type=water`).
2. Live backend Water charts and cumulative consumption sections depend on future meter/telemetry onboarding (Phase W2).
