# Milestone 6 — Stage 6 / Step E3: Electricity Dashboard Cumulative Energy & Interval Ledger Implementation Plan (Revision 1)

- **Date:** 2026-12-25
- **Git Branch & Baseline Commit:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`, with completed Steps E1 & E2 uncommitted backend implementation)
- **Mode:** Planning Only (zero source code, test, database, migration, or Git changes)
- **Reference Baseline:**
  - [Stage 6 Cumulative Energy Design](docs/milestone_6_stage_6_cumulative_energy_implementation_design.md)
  - [Stage 5 Electricity Frontend Integration Report](docs/milestone_6_stage_5_electricity_frontend_integration_report.md)
  - [Step E1 Implementation Report](docs/milestone_6_stage_6_step_E_implementation_report.md)
  - [Step E2 Implementation Report](docs/milestone_6_stage_6_step_E2_implementation_report.md)

---

## 1. Objective, Rationale & Confirmed Architectural Decisions

### 1.1 Verified Current Project State
- **Backend Completed (Steps A–D, E1, E2):** PostgreSQL (`utility_dashboard_test`, Alembic `0006_telemetry_persistence`) stores `639` `energy_consumption` samples and `639` persisted `cumulative_register_intervals` (`593` `computed`, `16` `gap_computed`, `30` `no_baseline`) across the `30` clean Plant 2011 meters (`2..21, 23..30, 95, 98`). Meter `1` is unregistered (`404`), Meter `22` (`Shade_Light`) is unconfigured for `energy_consumption`, all `30` `expected_interval_seconds` values are `NULL` (`cadence_status="unconfigured"`), and all `31` meters keep `include_in_plant_total=false` and `parent_meter_id=null`. Three FastAPI endpoints exist:
  1. Single-meter consumption (E1): `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/consumption`
  2. Multi-meter consumption (E2): `GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/consumption`
  3. Single-meter interval ledger (E2): `GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/intervals`
- **Frontend Gap (Stage 5 Baseline):** `frontend/src/pages/ElectricityPage.jsx` integrates the `8` instantaneous/continuous parameters (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`, `current`, `voltage_p2n`, `voltage_p2p`) via `/latest` and `/series`, while `UNAVAILABLE_ENGINEERING_ITEMS` still marks `Energy consumption (kWh / kVAh)` as `"Unavailable — cumulative register policy pending"`.

### 1.2 Step E3 Objective & Confirmed Scope Decisions
Integrate the completed E1/E2 database-backed cumulative energy (`kWh`) endpoints and interval ledger endpoint **strictly inside `ElectricityPage.jsx`** using these approved decisions:
1. **Initial Period Selection (`Archive Full Span`, Historical Observed Coverage):**
   - Plant 2011 cumulative consumption initializes on **`Archive Full Span`** using the exact Plant 2011 historical dataset span **`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`** (`period_type="custom"`, `boundary_mode="strict"`).
   - Must be **explicitly labelled as historical observed archive coverage (`23h 08m 26s` · `2026-12-20 13:30 IST` to `2026-12-21 12:38:26 IST`)** — **never** presented as a complete calendar day, **never** silently boundary-shifted on calendar presets, and **never** prorated or extrapolated to `24h`.
2. **`DashboardPage.jsx` & Overview Strictly Out of Scope:** Integrate cumulative energy **only into `ElectricityPage.jsx`**. Leave `DashboardPage.jsx`, `OverviewElectricitySection.jsx`, and `overviewElectricity.js` completely unchanged (`Total kWh` on Overview stays `Pending`).
3. **Cursor-Based Interval Ledger Pagination:** Append **`100` rows per request** using the existing `/intervals` keyset `cursor` (`nextCursor`, `hasMore`), resetting pagination when meter, window, or filters change.
4. **Preserve Every E1/E2 Quality & Hierarchy Safeguard** (`complete` != gap-free/reset-free continuity, explicit `partial` & `unavailable`, warnings/continuity fields visible, selected-meter totals never presented as plant totals, `plant_total_kwh` always `blocked_pending_sld`).
5. **Backend, Database Schema & Ingestion Unchanged:** Zero edits to `backend/` source code, Alembic migrations, database records, or ingestion scripts.
6. **Focused Scope:** No unrelated refactoring.
   - Keep `APPROVED_PLANT_2011_PARAMETERS` (`frontend/src/api/telemetry.js`) scoped strictly to the `8` instantaneous `/latest` and `/series` parameters so Overview, `ElectricalTrendChart`, and `electricityGraphSettings.js` (where `peak_hour_consumption` and `mdi` stay disabled until `expected_interval_seconds` is configured) remain unaffected.

---

## 2. Files Likely to Change (Focused Scope)

### 2.1 Backend & Database Files
- **Zero changes** to backend source code, database schema, migrations, persistence/ingestion scripts, or persisted database rows.
- *(Pre-release verification note: live `TestClient(app)` HTTP lifecycle verification for E1/E2 endpoints remains a tracked verification task to run outside the socket-restricted Windows sandbox.)*

### 2.2 Frontend Files
| Action | File Path | Responsibility |
|---|---|---|
| **Modify** | `frontend/src/api/telemetry.js` | Add `CUMULATIVE_ENERGY_PARAMETER_CODE` (`"energy_consumption"`), `PLANT_2011_CUMULATIVE_ARCHIVE_SPAN` (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`), `DEFAULT_CUMULATIVE_LEDGER_LIMIT = 100`, `fetchMeterPeriodConsumption`, `fetchMultiMeterPeriodConsumption`, `fetchCumulativeIntervals`, and strict DTO normalizers preserving `null` vs `0`. *(Keep `APPROVED_PLANT_2011_PARAMETERS` untouched.)* |
| **Create** | `frontend/src/hooks/useCumulativeEnergy.js` | Pure request controllers (`createPeriodConsumptionController`, `createCumulativeIntervalsController`) with `AbortController`, request-ID stale-response protection, keyset `loadMore` (`100` rows/request append, dedup by `intervalId`), and React hooks (`usePeriodConsumption`, `useCumulativeIntervals`). |
| **Create** | `frontend/src/utils/cumulativeEnergyDashboard.js` | Pure view-model helpers: cumulative period presets (`Archive Full Span` explicitly tagged historical observed coverage vs IST calendar presets `today`/`yesterday`/`current_month`/`previous_month` requiring explicit `reference_date_local` and `strict`/`observed_span` vs `custom`), status/continuity badge mapping honoring E1/E2 caveats, warning/diagnostic labelers, and strict `Decimal`/coverage/duration formatters. |
| **Create** | `frontend/src/components/electricity/CumulativeEnergySection.jsx` | Focused panel inside `ElectricityPage.jsx`: period controls, historical-archive notice (`Not a full calendar day`), SLD-blocked Plant Total card, Selected-Meter Arithmetic Summary card (multi-meter mode), per-meter breakdown rows, and focus-meter keyset-paginated Interval Ledger (`100` rows/request append). |
| **Modify** | `frontend/src/utils/plant2011Dashboard.js` | Update only `UNAVAILABLE_ENGINEERING_ITEMS` `"Energy consumption (kWh / kVAh)"` copy to reflect that per-meter cumulative `kWh` is available in the Cumulative Energy section while `kVAh` apparent energy, `"7 to 7"` shifts, `MDI`, production intensity, and `Plant-level electrical totals & SLD` stay blocked/pending. |
| **Modify** | `frontend/src/pages/ElectricityPage.jsx` & `frontend/src/pages/ElectricityPage.css` | Mount `<CumulativeEnergySection ... />` wired to `activePlantId`, `activePlantName`, `effectiveSelectedIds`, `effectiveFocusMeterId`, `metersById`, and `meters.status`; add styles for status/warning badges, ledger table, archive notice, and `Load 100 more` pagination footer. |
| **Modify / Create** | `frontend/src/api/telemetry.test.js`, `frontend/src/hooks/useCumulativeEnergy.test.js`, `frontend/src/utils/cumulativeEnergyDashboard.test.js`, `frontend/src/utils/plant2011Dashboard.test.js`, `frontend/src/pages/ElectricityPage.test.js` | Unit, controller, normalization, React SSR, and regression tests covering all three cumulative endpoints, caveats, error/unavailable states, and keyset append pagination. |

*(Explicitly untouched: `DashboardPage.jsx`, `OverviewElectricitySection.jsx`, `overviewElectricity.js`, `electricityGraphSettings.js`, `GraphThresholdSelector.jsx`, `ElectricalTrendChart.jsx`, `usePlantTelemetry.js`, `backend/`.)*

---

## 3. API-to-Frontend Data Flow

### 3.1 Request Parameters & Exact Archive Window Alignment
1. **Shared Inputs from `ElectricityPage.jsx`:** `activePlantId` (e.g. `"2011"`), `effectiveSelectedIds`, `effectiveFocusMeterId`, `isPlant2011`, `metersById`, and `meters.status`.
2. **Initial Period Mode (`archive_full_span` on Plant 2011):**
   - Consumption query (`/consumption`): `period_type = "custom"`, `boundary_mode = "strict"`, `start_time_utc = "2026-12-20T08:00:00Z"`, `end_time_utc = "2026-12-21T07:08:26Z"`.
   - Interval ledger query (`/intervals`): uses half-open `[start_time_utc, end_time_utc)` on `interval_end_utc`. When querying the archive full span, pass `start_time_utc = "2026-12-20T08:00:00Z"` and `end_time_utc = "2026-12-21T07:08:27Z"` (`+1s` after final snapshot `07:08:26Z` so the trailing `506s` interval ending at `07:08:26Z` is included cleanly in the half-open ledger window without changing the displayed `2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z` observed consumption bounds).
   - **UI Labelling:** Explicitly displays `"Historical observed coverage · 23h 08m 26s (20 Dec 2026, 13:30 IST to 21 Dec 2026, 12:38 IST) — Not a complete calendar day; boundaries are not shifted and consumption is not prorated."`
3. **Interactive Calendar Presets & Custom Ranges:**
   - Users can switch to calendar presets (`today`, `yesterday`, `current_month`, `previous_month`) with an explicit `reference_date_local` input (default `"2026-12-21"` on Plant 2011; never silently passes `use_live_clock=true`) and explicit `boundary_mode` (`"strict"` default or `"observed_span"` opt-in), or enter `custom` UTC timestamps.
   - Switching to `yesterday` + `2026-12-21` + `strict` demonstrates `MISSING_BOUNDARY_READINGS` (`unavailable`, `null`) because `:30 IST` readings do not align to `00:00 IST`; switching to `observed_span` demonstrates explicit `partial` (`coverageRatio: 0.4167`, unprorated).
4. **Consumption Controller Flow (`usePeriodConsumption`):**
   - `effectiveSelectedIds.length === 0` or `!activePlantId` or `meters.status !== "success"` -> `status = "idle"` (no request).
   - `effectiveSelectedIds.length === 1` -> calls `fetchMeterPeriodConsumption` (E1 single-meter endpoint).
   - `effectiveSelectedIds.length > 1` -> calls `fetchMultiMeterPeriodConsumption` (E2 multi-meter endpoint with repeated `meter_ids` via `buildApiUrl`).
   - Strict Decimal string parsing (`"0.00000000"` -> `0`, `null` -> `null`, never `null -> 0`).
5. **Interval Ledger Controller Flow (`useCumulativeIntervals`):**
   - Calls `fetchCumulativeIntervals` for `effectiveFocusMeterId` with `limit = 100` (`DEFAULT_CUMULATIVE_LEDGER_LIMIT`), optional `calculation_statuses`, `standard_intervals_only = false`, and optional `cursor`.
   - Changing `focusMeterId`, window bounds, or filters aborts any in-flight request and resets `intervals = []` and `nextCursor = null`.
   - Clicking **Load 100 more intervals** (`hasMore === true && nextCursor`) fetches page `N + 1` with `cursor = nextCursor` (`limit = 100`), appending rows deduplicated by `intervalId`.

---

## 4. Preservation of E1 & E2 Quality & Hierarchy Safeguards

1. **`status="complete"` Never Implies Gap-Free or Reset-Free Continuity:**
   - Badge logic checks `status` + `isContinuousVerified` + `hasGapIntervals`:
     - `status === "complete" && isContinuousVerified === true && !hasGapIntervals` -> **`Complete · Continuity Verified`** (positive tone).
     - `status === "complete" && (!isContinuousVerified || hasGapIntervals)` (e.g., Meter `24`'s `10h` gap) -> **`Boundary Complete · Continuity Unverified (Gaps)`** (**warning** tone, never verified green), visibly stating that intermediate outage hours were unobserved and undetected resets/rollovers cannot be ruled out.
2. **Explicit `partial` & `unavailable` Differentiation:**
   - `status === "partial"` / `selectedMetersTotalStatus === "partial"` always renders **`Partial (Unprorated)`** (never `complete`) with `coverageRatio`, `actualStartLocal`..`actualEndLocal`, `skippedInvalidSampleCount`, `unverifiedSkippedSeconds`, and non-proration notice.
   - `consumptionKwh === null` / `selectedMetersTotalKwh === null` always renders **`Unavailable`** (never `0 kWh`), accompanied by `diagnosticCode` and `reason` (`MISSING_BOUNDARY_READINGS`, `METER_PARAMETER_NOT_CONFIGURED`, `NEGATIVE_DELTA_UNRESOLVED`, `UNKNOWN_RESET_OR_ROLLOVER`, `INTERVAL_CHAIN_INCONSISTENT`). Numeric `0` (`"0.00000000"`) renders cleanly as `0.00 kWh`.
   - Meter `22` (`Shade_Light`): single-meter HTTP `404` when `metersById[focusMeterId]` confirms it is an active registered meter displays **`Not configured / excluded for official cumulative energy_consumption`** (not a network outage error); multi-meter mode displays Meter `22`'s explicit `METER_PARAMETER_NOT_CONFIGURED` row while keeping `selectedMetersTotalKwh = null` (`unavailable`).
3. **Preserve Warnings & Cadence Uncertainty:**
   - Every warning (`EXPECTED_INTERVAL_UNCONFIGURED`, `NON_UNIFORM_INTERVAL_DURATION`, `PARTIAL_PERIOD_COVERAGE`, `INTERMEDIATE_INVALID_SAMPLES_SKIPPED`, `PERIOD_CONTAINS_COMMUNICATION_GAPS`, `UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION`) is surfaced visibly without filtering or hiding backend codes.
   - Interval ledger displays `durationSeconds` (`506s` non-uniform, `18000s`/`25200s`/`36000s` long gaps), `intervalClassification`, `isUsableForRateKpi`, and 5 FK traceability IDs (`previousSampleId`, `currentSampleId`, `previousObservationId`, `currentObservationId`, `ingestionJobId`), and disables `standard_intervals_only=true` whenever `standardIntervalFilteringSupported === false` (`cadenceStatus === "unconfigured"`).
4. **Plant Totals Blocked & Strictly Separated from Selected-Meter Totals:**
   - Multi-meter view renders **Plant Total (`kWh`): Blocked / Pending SLD** (`plant_total_kwh === null`, `plant_total_status === "blocked_pending_sld"`) separately from **Selected-Meter Arithmetic Sum (`N` meters · Unverified Hierarchy / No SLD Deduplication)** (`selectedMetersHierarchyVerified === false`).

---

## 5. Loading, Empty, Error, and Unavailable States

| Scope | State | Condition | UI Behaviour |
|---|---|---|---|
| **Consumption & Ledger** | `idle` | `!activePlantId`, `meters.status !== "success"`, or `effectiveSelectedIds.length === 0` | Prompts selection; zero cumulative API calls. |
| **Consumption / Ledger** | `loading` | Initial or filter/meter change request in flight | Inline loading indicator; cancels prior requests via `AbortController`. |
| **Single-Meter `/consumption` & `/intervals`** | `not_configured` (`404`) | `ApiError.status === 404` for an active registered meter in `metersById` (Meter `22`) | Explicit engineering notice identifying Meter `22` as unconfigured/excluded for cumulative `energy_consumption`; no fake zeros. |
| **Period Consumption** | `unavailable` (`200`) | `status === "unavailable"` or `selectedMetersTotalStatus === "unavailable"` | Renders `Unavailable`, `diagnosticCode`, `reason`, `latestAvailableSampleUtc`, and `qualityWarnings`. |
| **Interval Ledger** | `empty` (`200`) | `intervals.length === 0` and `!hasMore` | Explicit empty message + `cadenceStatus` (`unconfigured` / `configured`). |
| **Interval Ledger** | `cadence_unsupported` (`422`) | `standardIntervalFilteringSupported === false` (disabled proactively) or backend `422 EXPECTED_INTERVAL_UNCONFIGURED` | Explicit unsupported diagnostic banner explaining `expected_interval_seconds` is `NULL`; never displays empty `[]` as zero standard matches. |
| **Consumption / Ledger** | `error` (`422`/`503`/network) | Validation error (`422`, e.g. scan-row cap or bad dates), DB/service unavailable (`503`), or network error | Alert banner with backend error message + Retry button. |
| **Ledger Pagination** | `loading_more` / `append_error` | Appending `100` rows via `cursor = nextCursor` | Keeps existing rows mounted; shows spinner or inline append-retry without wiping loaded ledger rows. |

---

## 6. Test Plan & Acceptance Criteria

### 6.1 Automated Frontend Tests
1. **`frontend/src/api/telemetry.test.js`:** Query serialization (`meter_ids`, `calculation_statuses`, `cursor`, `limit=100`, `standard_intervals_only`), `null` vs `0` Decimal preservation, `plant_total_kwh: null`, `is_continuous_verified`, `has_gap_intervals`, `next_cursor`, and `ApiError` handling (`404`/`422`/`503`).
2. **`frontend/src/hooks/useCumulativeEnergy.test.js`:** `createPeriodConsumptionController` (`idle`, `loading`, single-vs-multi branching, Meter `22` `404` -> `not_configured` vs `503` `error`, `AbortController` race safety) and `createCumulativeIntervalsController` (filter reset, `100`-row keyset `loadNextPage` append without duplicates, append-error preservation).
3. **`frontend/src/utils/cumulativeEnergyDashboard.test.js`:** Archive-span observed-coverage labelling, E1/E2 Caveat #2 & #3 badge rules (`complete` + `!isContinuousVerified` -> warning, `partial` never `complete`, `null` -> `Unavailable`, `"0.00000000"` -> `0.00 kWh`), and all warning code humanizations.
4. **`frontend/src/utils/plant2011Dashboard.test.js` & `frontend/src/pages/ElectricityPage.test.js`:** Updated `UNAVAILABLE_ENGINEERING_ITEMS` assertions; React SSR tests confirming `ElectricityPage` mounts `CumulativeEnergySection` with `Archive Full Span` observed-coverage labelling (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`), SLD-blocked `plant_total_kwh`, unverified-continuity gap warnings, ledger pagination/columns, and untouched `DashboardPage` / Overview separation + zero mock data.
5. **Toolchain Checks (`frontend/`):** `npm.cmd test`, `npm.cmd run lint`, `npm.cmd run build` — zero errors, zero skipped tests.

### 6.2 Step E3 Acceptance Criteria
- `ElectricityPage.jsx` displays database-backed E1/E2 cumulative consumption and keyset-paginated (`100` rows/request) interval ledger; `DashboardPage.jsx` and Overview remain untouched.
- Initial Plant 2011 selection defaults to `Archive Full Span` (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`), explicitly labelled as historical observed coverage (not a full calendar day, never prorated or boundary-shifted).
- All E1/E2 quality/hierarchy safeguards, Meter `22` handling, and disabled `standard_intervals_only` protections are enforced and tested cleanly.
- Zero changes to backend source code, schemas, database records, migrations, or ingestion pipeline.

---

## 7. Dependencies & Risks

- **Dependencies:** Backend E1/E2 FastAPI endpoints (`backend/app/api/v1/endpoints/telemetry.py`), `frontend/src/api/client.js`, `PlantSelectionProvider`, `usePlantMeters`.
- **Execution & Verification Notes:** Live `TestClient(app)` HTTP lifecycle tests (backend E1/E2 caveat) and live Chrome DevTools browser rendering cannot execute inside this restricted sandbox; Step E3 implementation will be verified via `node --test`, React SSR (`renderToStaticMarkup`), `eslint`, and `vite build`, while live browser inspection & unblocked HTTP integration remain separately runnable outside the sandbox.
- **Risks & Mitigations:**
  - *Meter `22` `404` vs unknown route:* Disambiguated using `metersById[focusMeterId]`.
  - *Half-open `/intervals` vs exact-endpoint `/consumption` archive end:* `/intervals` adds `+1s` (`2026-12-21T07:08:27Z`) strictly to the `/intervals` query bound so the trailing `506s` row at `07:08:26Z` appears in the ledger while displayed archive span stays `2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`.
  - *Conflating `status="complete"` with gap-free continuity or selected totals with plant totals:* Mitigated structurally by badge checks, warning banners, and explicit `blocked_pending_sld` card separation.
