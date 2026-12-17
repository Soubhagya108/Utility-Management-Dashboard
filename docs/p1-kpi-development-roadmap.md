# P1 KPI Development Roadmap

> **Audit Reference:** [p1-kpi-implementation-audit.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/p1-kpi-implementation-audit.md)  
> **Primary Specification:** [Detailed_P1_KPI_Calculation_Specification_v1.xlsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/Detailed_P1_KPI_Calculation_Specification_v1.xlsx) (`P1 KPI Specifications`, `Calculation Test Cases` `T-01-01`–`T-22-03`, `Sign-off & Build Notes`)  
> **Scope:** Roadmap for completing all **22 P1 KPIs** (`0` currently Fully Implemented; `6` Partially Implemented; `8` Mock / Static Only; `8` Not Implemented)

---

## 1. Guiding Delivery Principles (From Specification `Sign-off & Build Notes`)

1. **Decoupled Architecture:** Implement every KPI formula as a pure Python calculation function isolated from FastAPI routers, SQLAlchemy ORM queries, and React components.
2. **Do Not Block Engineering on Site Survey:** Build calculation engines, API schemas, database migrations, and UI states now against clearly labeled synthetic datasets (`"illustrative_demo"` / `"synthetic_test"`). Never fabricate plant meter IDs, approved tariffs, or production records in source defaults.
3. **Strict Data-Quality & Unit Semantics:** Keep `null`, `valid`, `stale`, `missing`, `invalid`, and `offline` distinct everywhere. Never turn unavailable inputs into `0`. Never mix `kWh`/`kW`/`kVA`, `SCM`/`Nm³`, or PF `ratio`/`%`.
4. **Sequential Delivery Pipeline:**
   `Pure calculation functions + pytest (T-XX-01..03)` -> `PostgreSQL models + FastAPI endpoints` -> `React API hooks + loading/empty/error states` -> `Plant approval & live ingestion cutover`.

---

## 2. Roadmap Overview & Phase Grouping

| Phase | Target KPIs Covered | Primary Theme | Can Build Immediately With Synthetic Data? | External Approvals Required for Production Cutover |
|---|---|---|---|---|
| **Phase 0 (Pre-Work)** | `ELC-06` test fix + mock defect guardrails | Regression hygiene & calculation safety | **Yes** | None |
| **Phase 1** | `ELC-01`, `ELC-02`, `ELC-03`, `ELC-04`, `ELC-06`, `DQL-02` | Electricity Master Registry, Energy Engine, Demand, Flow & Point Health | **Yes** | [phase-2a-4-electricity-confirmation-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/phase-2a-4-electricity-confirmation-checklist.md) |
| **Phase 2** | `WAT-01`, `AIR-01`, `AIR-02`, `AIR-04`, `GAS-01`, `DSL-01`, `DSL-02` | Multi-Utility Ingestion, Totalizers, Compressed Air Boundaries & Diesel/DG | **Yes** | Utility source mapping, `Nm³`/`SCM` basis, pressure bands, tank/flow selection |
| **Phase 3** | `PRD-01`, `PRD-02`, `WAT-04`, `MGT-03`, `DQL-01` | Production Data Model, Aligned Intensity, Historical Comparison & Availability `%` | **Yes** | Accepted output rules, UOM, shift calendar, polling SLA |
| **Phase 4** | `ALT-01`, `MGT-01`, `MGT-02`, `MGT-04` | Stateful Alert Engine, Tariff Master, Budgets & Management Cost KPIs | **Yes** (using demo tariffs/budgets tagged non-authoritative) | Finance tariff schedule, tax rules, budget versions, alert escalation SLA |
| **Phase 5** | All 22 P1 KPIs | Auth Boundary, Gateway Ingestion (`Node-RED` / `Modbus`), Stakeholder Sign-Off | **No** (requires plant infrastructure & approvals) | Site survey, meter commissioning, auth/RBAC, finance & engineering sign-off |

---

## 3. Detailed Phase Breakdown

---

### Phase 0 — Immediate Regression & Defect Remediation

**Objectives:** Restore a 100% passing test suite and prevent misleading calculations in existing UI surfaces before adding new backend services.

| Workstream | Tasks |
|---|---|
| **Frontend Test Fix** | Update [electricityFlow.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js#L90-L94) to assert against the unified `"unallocated-summary"` residual node ID emitted by [electricityFlow.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.js#L527-L565) and verify residual origin breakdown (`residualOrigins`). |
| **Mock Defect Quarantine** | Annotate or isolate flawed mock aggregators in [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L357-L390) (incomer+sub-feeder double sum, unweighted PF), [waterData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js#L371-L380) (static `plantData.production`), and [compressedAirData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js#L530-L537) (cross-compressor pressure average). |

**Exit Criteria:** Frontend `npm.cmd test` returns `60/60` passing, ESLint `0` errors/warnings, and backend `pytest` stays `128+` passing.

---

### Phase 1 — Electricity Registry, Energy Calculation, Demand, Flow & Point Quality

**Target KPIs:** `ELC-01`, `ELC-02`, `ELC-03`, `ELC-04`, `ELC-06`, `DQL-02`

#### Dependencies & Prerequisites
- Existing PostgreSQL `electricity_measurements` table (`0002_electricity_measurements`).
- Proposed schemas designed in `docs/phase-2a-4-*` documentation.
- Non-blocking for implementation: synthetic plant & meter master fixtures in test/dev seeds (no hardcoded real plant names).

#### Database Work (Alembic Migration `0003+`)
1. `plants`: `plant_id` (PK), `plant_name`, `timezone` (default `Asia/Kolkata`), `aggregation_mode`, `freshness_stale_seconds`, `freshness_offline_seconds`, `md_basis` (`kW` | `kVA`), `md_interval_minutes` (`15` | `30`), `contract_demand`, `billing_cycle_start_day`, `pf_method`.
2. `electricity_meters`: `meter_id` (PK), `plant_id` (FK), `meter_name`, `area_name`, `feeder_name`, `meter_role` (`grid_incomer` | `dg_incomer` | `main_feeder` | `sub_feeder` | `equipment` | `plant_aggregate`), `parent_meter_id` (self-FK with cycle check), `include_in_plant_total` (bool), `energy_reading_mode` (`cumulative` | `interval`), `register_max_value` (nullable Numeric), `expected_interval_seconds`, `is_active`.
3. `measurement_point_health` (optional view/cache or computed service over `electricity_meters` + `electricity_measurements`).

#### Backend Work (Pure Functions + Services + FastAPI Endpoints)
1. **Pure calculation module (`backend/app/services/kpi_electricity.py`)**:
   - `calculate_register_consumption(readings, register_max=None)`: Computes `end - start`; detects rollover (`next < prev` with `register_max`) vs meter reset/drop (flags anomaly instead of silent negative/zero); handles duplicate timestamps explicitly.
   - `calculate_interval_consumption(readings)`: Sums valid intervals in reporting window; surfaces gaps/completeness metadata.
   - `aggregate_plant_consumption(...)`: Sums `include_in_plant_total` meters only (or approved `plant_aggregate` precedence rule); never mixes grid and DG silently.
   - `calculate_current_demand(...)`: Evaluates latest valid, fresh (`<= freshness_stale_seconds`) `kW` readings across approved demand points; rejects mixed/unsynchronized multi-incomer states or marks partial.
   - `calculate_maximum_demand(...)`: Computes `max` valid demand interval in active period/billing cycle in configured basis (`kW` or `kVA`), plus contract utilization & headroom when `contract_demand > 0`.
   - `calculate_power_factor(...)`: Supports configured incomer PF or energy-weighted `kWh / kVAh`, clamping/flagging invalid PF outside `[0, 1]`.
   - `build_electricity_flow(...)`: Backend twin of `electricityFlow.js` over PostgreSQL `electricity_meters` hierarchy and consumption aggregates.
   - `evaluate_point_health(...)`: Evaluates freshness against `last_communication_at`, distinguishes registered vs unregistered (`unresolved`) points, reports `stale`, `offline`, `missing`, `invalid` counts separately (`DQL-02`).
2. **Endpoints**:
   - `GET /api/v1/electricity/plants` & `GET/PUT /api/v1/electricity/plants/{plant_id}/config`
   - `GET/POST/PATCH /api/v1/electricity/meters/registry`
   - `GET /api/v1/electricity/kpis` (`ELC-01`, `ELC-02`, `ELC-03`, `ELC-04` summary + quality metadata)
   - `GET /api/v1/electricity/consumption` & `GET /api/v1/electricity/demand`
   - `GET /api/v1/electricity/flow` (`ELC-06`)
   - `GET /api/v1/data-quality/points` (`DQL-02` for electricity initially, extensible to all utilities)

#### Frontend Work
- Add plant/meter hooks connecting `ElectricityPage` KPI cards, `EnergyConsumptionChart`, `ElectricalDemandMonitoring`, `ElectricityFlowDistribution`, and `DashboardPage` electricity cards to the new endpoints with loading, empty, partial-quality, and retry states.
- Retire duplicate legacy `FeederConsumptionChart` panel once `ElectricityFlowDistribution` reads backend `/electricity/flow`.

#### Testing Requirements & KPI Acceptance Criteria
- **`ELC-01` (`T-07-01..03`)**: Verify cumulative `end - start`, rollover wrap, reset rejection, interval summing, and zero parent-child double counting. Acceptance: Plant `kWh` excludes sub-feeders and exposes missing/stale gap indicators.
- **`ELC-02` (`T-08-01..03`)**: Verify latest valid fresh `kW`, stale exclusion, multi-incomer timestamp guard, and unit check (`kW` only). Acceptance: Stale/offline meters never report stale values as live `kW`.
- **`ELC-03` (`T-09-01..03`)**: Verify window max valid interval, contract utilization & zero/missing contract demand (`null` utilization/headroom), `kW`/`kVA` isolation. Acceptance: Top KPI card matches peak logic of `ElectricalDemandMonitoring`.
- **`ELC-04` (`T-10-01..03`)**: Verify approved method (incomer or `kWh/kVAh`), invalid PF rejection, zero `kVAh -> N/A`. Acceptance: Plant PF card stops unweighted arithmetic averaging.
- **`ELC-06` (`T-11-01..03`)**: Verify incoming minus canonical tier allocation, residual attribution, negative balance warning (`< 0`), incomplete branch handling. Acceptance: Backend flow endpoint matches `electricityFlow.js` rules 1:1.
- **`DQL-02` (`T-06-01..03`)**: Verify distinct stale/offline count, timeout aging transition, separate `missing`/`invalid` visibility, unregistered-point flagging. Acceptance: Live counter matches underlying registered + discovered meters.

---

### Phase 2 — Multi-Utility Measurement Models & Core Consumption Engines

**Target KPIs:** `WAT-01`, `AIR-01`, `AIR-02`, `AIR-04`, `GAS-01`, `DSL-01`, `DSL-02`

#### Dependencies & Prerequisites
- Phase 1 meter registry pattern and pure totalizer/interval engine functions (reused for Water, Compressed Air, Gas, and DG output).

#### Database Work
1. Generalized or utility-specific measurement + meter tables (`utility_meters`, `utility_measurements`, or modular tables per domain: `water_measurements`, `compressed_air_measurements`, `gas_measurements`) carrying `unit`, `quality_status`, `reading_mode` (`totalizer` | `interval`), `scaling_factor`, `register_max_value`, `last_communication_at`, and tz-aware `timestamp`.
2. **Compressed Air Header Bands (`compressed_air_headers`)**: Header ID, plant, approved `low_bar`, `high_bar`, freshness threshold.
3. **Diesel Stock / DG Tables**:
   - `diesel_tank_logs` (`tank_id`, `plant_id`, `log_timestamp`, `opening_litres`, `receipts_litres`, `closing_litres`, `transfer_out_litres`, `quality_status`, plus optional inline flow-meter `diesel_flow_measurements`).
   - DG electricity meters modeled in `electricity_meters` with `meter_role = "dg_incomer"` (`DSL-02`).

#### Backend Work
1. Pure totalizer/interval engine shared across `WAT-01`, `AIR-01`, `GAS-01` enforcing unit isolation (`kL`, `Nm³`, `SCM`/`Nm³`/`kg` never mixed silently) and source boundary rules (e.g., fresh vs recycled water not double-counted).
2. `AIR-02` endpoint summing/delta-calculating electricity consumption for meters tagged as compressed-air system assets.
3. `AIR-04` endpoint returning **each header independently** with latest valid, fresh pressure (`bar`) and band state (`Within band`, `Low`, `High`, `Unavailable`), explicitly blocking cross-header averaging.
4. `DSL-01` service implementing stock balance (`opening + receipts - closing - transfers`) or inline flow totalizer, returning `unavailable` if closing stock is missing and raising anomaly flag on negative delta.
5. `DSL-02` service querying DG incomer meters (`meter_role = "dg_incomer"`) independently of grid import totals.

#### Frontend Work
- Replace mock data providers in [WaterPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/WaterPage.jsx), [CompressedAirPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/CompressedAirPage.jsx), [GasPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/GasPage.jsx), and `DieselPage` ([OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L149-L192)) with API hooks & tables mirroring the Electricity pattern.
- Update `CompressedAirPage` pressure UI from `Average Operating Pressure` to individual header status cards (`AIR-04`).

#### Testing Requirements & KPI Acceptance Criteria
- **`WAT-01` (`T-12-01..03`)**: Totalizer delta, reset/rollover, unit check (`kL`), fresh/reused source isolation.
- **`AIR-01` (`T-14-01..03`)**: `Nm³` preservation (`Nm³` vs `m³` rejection), totalizer/interval accuracy, quality gating.
- **`AIR-02` (`T-15-01..03`)**: Compressor `end - start` register delta, incomplete compressor warning.
- **`AIR-04` (`T-16-01..03`)**: Per-header evaluation against band, stale rejection, refusal to average headers.
- **`GAS-01` (`T-17-01..03`)**: Unit preservation (`SCM` vs `Nm³` mismatch blocked), totalizer delta accuracy.
- **`DSL-01` (`T-18-01..03`)**: Stock balance arithmetic, missing closing stock -> `unavailable`, negative delta anomaly flag.
- **`DSL-02` (`T-19-01..03`)**: DG register delta / interval sum, strict isolation from grid electricity import (`ELC-01`).

---

### Phase 3 — Production, Cross-Utility Intensity, Historical Trends & Data Availability

**Target KPIs:** `PRD-01`, `PRD-02`, `WAT-04`, `MGT-03`, `DQL-01`

#### Dependencies & Prerequisites
- Phase 1 (`ELC-01`, `DQL-02`) and Phase 2 (`WAT-01`, `AIR-01`, `GAS-01`, `DSL-01`) consumption services.

#### Database Work
1. `production_lines`, `shifts`, `products`: Scope hierarchy (`plant_id -> area_id -> line_id`), product `uom`, accepted/good output definitions.
2. `production_records`: `plant_id`, `line_id`, `shift_id`, `product_id`, `accepted_quantity` (Numeric), `rejected_quantity`, `uom`, `window_start`, `window_end`, `quality_status`.
3. `utility_scope_mappings`: Maps utility meters (`electricity`, `water`, `air`, `gas`, `diesel`) to plant or production-line scopes for valid intensity denominators.

#### Backend Work
1. `PRD-01`: `GET/POST /api/v1/production/output` aggregating accepted quantities by plant/line/shift/product; blocks summing mismatched product UOMs unless explicitly normalized; missing feed returns `null`/`unavailable`.
2. `PRD-02` & `WAT-04`: `GET /api/v1/analytics/intensity` enforcing matching `[plant, line/scope, time_window]` across numerator (utility KPI) and denominator (`PRD-01`), rejecting `production <= 0 -> N/A` and mismatched scopes (`422`/unavailable status).
3. `MGT-03`: `GET /api/v1/analytics/historical-comparison` returning time-series buckets + equivalent-period comparison (`Today` vs Yesterday, `Week` vs prior equivalent days, `MTD` vs prior month equivalent elapsed days) in the exact structure consumed by [normalizeHistoricalConsumptionResponse](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/historicalConsumptionData.js#L249-L285).
4. `DQL-01`: `GET /api/v1/data-quality/availability` computing `valid_received_intervals / expected_intervals * 100` across configured utility meters using `expected_interval_seconds` (excluding scheduled maintenance windows if configured).

#### Frontend Work
- Wire `ProductionPage` & `DashboardPage` production/intensity cards to `PRD-01` / `PRD-02` APIs.
- Fix `WaterPage` intensity card (`WAT-04`) to consume aligned backend intensity rather than static `plantData.production`.
- Connect `HistoricalConsumptionAnalytics` (`MGT-03`) across `DashboardPage` and utility pages to backend historical API.
- Add `Data Availability (%)` KPI card (`DQL-01`) alongside `Stale / Offline Points` (`DQL-02`).

#### Testing Requirements & KPI Acceptance Criteria
- **`PRD-01` (`T-20-01..03`)**: Line/shift/product filtering, UOM mismatch rejection, missing production -> `unavailable`.
- **`PRD-02` & `WAT-04` (`T-13-01..03`, `T-21-01..03`)**: Exact division `consumption / production`, `production = 0 -> N/A`, scope/window mismatch rejection, per-utility unit preservation (`kWh/unit`, `kL/unit`, `Nm³/unit`).
- **`MGT-03` (`T-03-01..03`)**: Percent delta calculation, zero prior period -> `N/A`, equivalent elapsed-days boundary.
- **`DQL-01` (`T-05-01..03`)**: Percentage accuracy, exclusion of `stale`/`missing`/`invalid`/`offline` from numerator, `expected = 0 -> N/A`.

---

### Phase 4 — Alert Engine, Tariffs, Budgets & Management Cost KPIs

**Target KPIs:** `ALT-01`, `MGT-01`, `MGT-02`, `MGT-04`

#### Dependencies & Prerequisites
- Phase 1–3 utility consumption & baseline infrastructure (`ALT-01` relies on consumption totals; `MGT-01`/`02`/`04` rely on approved consumption totals per utility).

#### Database Work
1. `alert_rules` (`plant_id`, `utility`, `kpi_type`, `warning_threshold`, `critical_threshold`, `required_consecutive_intervals`, `hysteresis_margin`, `cooldown_minutes`, `is_active`).
2. `alert_events` (`rule_id`, `triggered_at`, `severity`, `observed_value`, `status` [`open` | `acknowledged` | `resolved`], `acknowledged_by`, `acknowledged_at`, `resolved_at`, `notes`).
3. `utility_tariffs` (`plant_id`, `utility`, `effective_from`, `effective_to`, `unit_rate`, `fixed_charge`, `demand_charge`, `tax_percent`, `currency` default `INR`, `status` [`Draft` | `Approved`]).
4. `utility_budgets` (`plant_id`, `utility`, `period_type`, `period_key`, `budget_amount`, `version`, `status` [`Draft` | `Approved`]).

#### Backend Work
1. **Alert Evaluation Engine (`ALT-01`)**: Evaluates interval streams sequentially against `required_consecutive_intervals` (suppressing transient 1-interval spikes when duration > 1), enforces `valid`-only input gating (never raises threshold alerts from `null`/`missing`/`stale`/`invalid`/`offline`), applies hysteresis & cooldown, and persists `alert_events` via `/api/v1/alerts` (`GET`, `POST /acknowledge`, `POST /resolve`).
2. **Cost & Budget Engine (`MGT-01`, `MGT-02`, `MGT-04`)**: Applies approved tariff schedules per utility consumption KPI (`MGT-01` total `₹`, `MGT-02` per-utility `₹` & `% share`, `MGT-04` variance `₹` & `%`), flags partial cost totals when any utility consumption or tariff is missing, guards zero total cost and zero budget denominators (`N/A`).

#### Frontend Work
- Connect `AlertsPage` ([OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L484-L654)) and `BaselineManagementPage` to persistent backend CRUD/action endpoints.
- Activate Cost & Budget cards on `DashboardPage` (Management Overview), `GasPage` (`Estimated Gas Cost`), and `ReportsPage`. Label synthetic demo tariffs visibly until Finance approval.

#### Testing Requirements & KPI Acceptance Criteria
- **`ALT-01` (`T-22-01..03`)**: Verify 2-consecutive-interval firing vs single-spike suppression, no firing on missing/stale data, hysteresis/cooldown behavior, and database persistence of Acknowledge/Resolve state.
- **`MGT-01` (`T-01-01..03`)**: Verify total cost summation across utilities, partial-missing warning flag, tariff applicability by date.
- **`MGT-02` (`T-02-01..03`)**: Verify per-utility share `%` adds cleanly to `100%` over covered utilities and returns `N/A` on `total_cost = 0`.
- **`MGT-04` (`T-04-01..03`)**: Verify `actual - budget` and `% variance` sign convention, `budget = 0 -> N/A`, and version approval filtering.

---

### Phase 5 — Production Readiness, Authentication & Live IoT Cutover

**Scope (Currently Out of Scope for Synthetic Build Phase):**
1. **Authentication & RBAC:** Replace demo login in frontend with verified API authentication separating read-only viewers, operations engineers (alert ack, baseline drafts), admins (meter/plant/tariff approval), and IoT gateway service tokens (`POST` ingest).
2. **Live Edge Integration:** Commission `Modbus RTU / TCP` + `Node-RED` gateways pushing validated, timezone-aware JSON payloads to `/api/v1/*/measurements` with gateway buffering and `last_communication_at` heartbeats.
3. **Plant Data Cutover:** Populate master tables from verified CSVs (such as `docs/templates/electricity-meter-master-template.csv`) after formal engineering & finance sign-off.
4. **End-to-End Live Browser & PostgreSQL Verification:** Re-run the full backend `pytest`, frontend tests, and live headless/visual Chrome DevTools walkthrough over all 9 dashboard modules.
