# P1 KPI Implementation Audit & Gap Analysis

> **Audit Mode:** Strictly Read-Only Repository Audit (no application code, database schema, migration, or mock dataset modified)  
> **Primary Reference:** [Detailed_P1_KPI_Calculation_Specification_v1.xlsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/Detailed_P1_KPI_Calculation_Specification_v1.xlsx) (`P1 KPI Specifications`, `Calculation Test Cases`, `Sign-off & Build Notes`)  
> **Repository State Audited:** Branch `main`, commit `2c70d87e5759dae7f7a036bc18eacd5e2ab1a435`  
> **Verified Test Baseline:** Backend `pytest` (`128 passed, 1 warning`); Frontend `npm.cmd test` (`59 passed, 1 failed` out of `60` tests)

---

## 1. Executive Summary

An evidence-based end-to-end audit was conducted across all React frontend pages/components, calculation utilities, mock datasets, FastAPI endpoints, SQLAlchemy/Alembic schemas, and automated test suites against the **22 P1 KPIs** (`MGT-01`–`MGT-04`, `DQL-01`–`DQL-02`, `ELC-01`–`ELC-04`, `ELC-06`, `WAT-01`, `WAT-04`, `AIR-01`, `AIR-02`, `AIR-04`, `GAS-01`, `DSL-01`, `DSL-02`, `PRD-01`, `PRD-02`, `ALT-01`) and **66 calculation test scenarios** (`T-01-01` through `T-22-03`) defined in `docs/Detailed_P1_KPI_Calculation_Specification_v1.xlsx`.

### Key Takeaways
1. **Zero P1 KPIs (`0 / 22`) are currently Fully Implemented** according to the specification's end-to-end bar (matching formula, required inputs, backend/API integration, data-quality and edge-case handling, passing test evidence, and verified frontend rendering).
2. **Real PostgreSQL-backed pipeline coverage exists only for raw electricity measurements, single-meter V/A/PF performance trends, and meter discovery/latest readings** (`GET/POST /api/v1/electricity/measurements`, `GET /api/v1/electricity/meters`, `GET /api/v1/electricity/meters/{meter_id}/latest`). Even there, plant-level KPI aggregation, register deltas, and demand billing calculations are absent.
3. **Substantial pure calculation building blocks exist on the frontend** for baseline comparison & alerting (`energyIntelligence.js`), 15-minute `kVA` demand interval summaries (`demandAnalytics.js`), historical comparison normalization (`historicalConsumptionData.js`), and multi-tier hierarchical electricity flow reconciliation (`electricityFlow.js`), accounting for the **6 Partially Implemented** KPIs—but they operate without backend aggregation endpoints, master-data registries, or approved business parameters.
4. **All Water, Compressed Air, and Gas modules (and top-level Electricity energy/demand KPI cards) remain `Mock / Static Only` (`8 / 22`)**, while **Cost/Budget (`MGT-01`, `MGT-02`, `MGT-04`), Data Availability (`DQL-01`), Diesel/DG (`DSL-01`, `DSL-02`), and Production/Intensity (`PRD-01`, `PRD-02`) are `Not Implemented` (`8 / 22`)**—mostly displaying intentional `"Unavailable"` placeholders rather than fabricated numbers.
5. **Active code/test defects exist today**, including parent+child mock summation in `getElectricityKpis`, static production denominator misuse in `getWaterKpis`, unweighted averaging for mock Power Factor and Compressed Air Header Pressure, and **1 failing frontend test** (`electricityFlow.test.js:46`) caused by an un-updated Sankey residual node ID (`"equipment-unsubmetered-summary"` vs `"unallocated-summary"`).

---

## 2. Overall Implementation Statistics

### 2.1 Classification Summary (22 P1 KPIs)

| Classification | Count | Share (%) | KPI IDs |
|---|---:|---:|---|
| **Fully Implemented** | **0** | **0.0%** | — |
| **Partially Implemented** | **6** | **27.3%** | `MGT-03`, `DQL-02`, `ELC-03`, `ELC-04`, `ELC-06`, `ALT-01` |
| **Mock / Static Only** | **8** | **36.4%** | `ELC-01`, `ELC-02`, `WAT-01`, `WAT-04`, `AIR-01`, `AIR-02`, `AIR-04`, `GAS-01` |
| **Not Implemented** | **8** | **36.4%** | `MGT-01`, `MGT-02`, `MGT-04`, `DQL-01`, `DSL-01`, `DSL-02`, `PRD-01`, `PRD-02` |
| **Total** | **22** | **100.0%** | All 22 P1 KPIs reconciled (`0 + 6 + 8 + 8 = 22`) |

### 2.2 Breakdown by Dashboard Module

| Module | Total P1 KPIs | Fully Implemented | Partially Implemented | Mock / Static Only | Not Implemented |
|---|---:|---:|---:|---:|---:|
| **Management** | 4 | 0 | 1 (`MGT-03`) | 0 | 3 (`MGT-01`, `MGT-02`, `MGT-04`) |
| **Data Quality** | 2 | 0 | 1 (`DQL-02`) | 0 | 1 (`DQL-01`) |
| **Electricity** | 5 | 0 | 3 (`ELC-03`, `ELC-04`, `ELC-06`) | 2 (`ELC-01`, `ELC-02`) | 0 |
| **Water** | 2 | 0 | 0 | 2 (`WAT-01`, `WAT-04`) | 0 |
| **Compressed Air** | 3 | 0 | 0 | 3 (`AIR-01`, `AIR-02`, `AIR-04`) | 0 |
| **Gas** | 1 | 0 | 0 | 1 (`GAS-01`) | 0 |
| **Diesel / DG** | 2 | 0 | 0 | 0 | 2 (`DSL-01`, `DSL-02`) |
| **Production** | 2 | 0 | 0 | 0 | 2 (`PRD-01`, `PRD-02`) |
| **Alerts** | 1 | 0 | 1 (`ALT-01`) | 0 | 0 |
| **Total** | **22** | **0** | **6** | **8** | **8** |

---

## 3. Individual Audit of All 22 P1 KPIs

### 3.1 Management Module (`MGT-01` – `MGT-04`)

#### `MGT-01` — Total utility cost (`₹`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `MGT-01` |
| **Module** | Management |
| **KPI Name** | Total utility cost (`₹`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (placeholder `"Unavailable"` cost state only) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None (explicitly unavailable) |
| **Test Coverage** | No tests for `MGT-01` (`T-01-01`, `T-01-02`, `T-01-03` uncovered) |
| **Evidence** | [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L724-L734) (`ReportsPage` returns null/unavailable tariff/cost lines); [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx) contains no live cost total card. Backend has no tariff or billing schema/router. |
| **Missing Requirements** | Approved tariff schedules (`₹/kWh`, fixed/demand charges, water/air/gas/diesel rates), `Σ utility_cost_i` calculation engine, partial/missing-utility roll-up warning flags, currency/tax basis confirmation. |
| **Remaining Work** | Define tariff master model + cost calculation service + `GET /api/v1/management/costs` API + unit tests for `T-01-01..T-01-03` + wire Management/Reports UI cards. |

#### `MGT-02` — Utility cost by utility (`₹; %`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `MGT-02` |
| **Module** | Management |
| **KPI Name** | Utility cost by utility (`₹; %`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (`GasPage` and `ReportsPage` render `"Unavailable"` placeholders) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None (explicitly unavailable) |
| **Test Coverage** | No tests for `MGT-02` (`T-02-01`–`T-02-03` uncovered) |
| **Evidence** | [gasData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/gasData.js#L506-L512) (`Estimated Gas Cost` returns `null`); [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L724-L734). |
| **Missing Requirements** | Per-utility tariff evaluation, share `% = cost_i / total_utility_cost * 100` with zero-denominator guard (`total_utility_cost == 0 -> N/A`), exclusion of missing utilities from share sum without forcing zero. |
| **Remaining Work** | Build per-utility cost breakdown service layered on top of `MGT-01` tariffs + utility consumption engines, expose breakdown API + UI chart/table + tests (`T-02-01..T-02-03`). |

#### `MGT-03` — Consumption vs previous period (`%; unit`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `MGT-03` |
| **Module** | Management |
| **KPI Name** | Consumption vs previous period (`%; unit`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Implemented (UI + API normalizer exist; currently fed synthetic demo history) |
| **Backend Status** | Missing |
| **Calculation Status** | Incomplete (percent delta formula implemented in frontend helper; backend period alignment & register/interval aggregation missing) |
| **Data Source** | Mock / Synthetic (`illustrative_demo`, with `normalizeHistoricalConsumptionResponse` adapter ready for API) |
| **Test Coverage** | Frontend unit tests cover API normalization, MTD marking, zero/missing previous handling ([historicalConsumptionData.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/historicalConsumptionData.test.js#L8-L71)) — satisfies `T-03-01..T-03-03` on frontend helper only; no backend tests. |
| **Evidence** | [historicalConsumptionData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/historicalConsumptionData.js#L135-L285) (`getComparisonSummary`, `normalizeHistoricalConsumptionResponse` compute `(current - previous) / previous * 100` and return `null` if `previous <= 0`); [HistoricalConsumptionAnalytics.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/charts/HistoricalConsumptionAnalytics.jsx#L87-L100); [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx) & [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx). Note: Demo dataset returns `previousConsumption: null` (`comparison_unavailable`). |
| **Missing Requirements** | Backend historical period aggregation endpoint (`Today` vs Yesterday, `Week` vs prior equivalent days, `MTD` vs prior month equivalent elapsed days), backend unit-preservation across utilities, persistent DB time-series queries. |
| **Remaining Work** | Implement backend historical comparison service + endpoint per utility, wire `HistoricalConsumptionAnalytics` via API hook, add backend pytest cases matching `T-03-01..T-03-03`. |

#### `MGT-04` — Utility cost vs budget (`₹; %`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `MGT-04` |
| **Module** | Management |
| **KPI Name** | Utility cost vs budget (`₹; %`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Missing |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None |
| **Test Coverage** | None (`T-04-01..T-04-03` uncovered) |
| **Evidence** | No budget model, budget upload/config screen, or variance card exists across frontend or backend ([OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L724-L734)). |
| **Missing Requirements** | Budget version master table (plant/utility/period), approved `actual_cost - budget` and `% variance` calculation, zero-budget denominator guard, budget version approval workflow. |
| **Remaining Work** | Create budget configuration tables/APIs + budget variance computation (`MGT-01` dependency) + frontend Budget vs Actual card/report + tests (`T-04-01..T-04-03`). |

---

### 3.2 Data Quality Module (`DQL-01` – `DQL-02`)

#### `DQL-01` — Data availability (`%`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `DQL-01` |
| **Module** | Data Quality |
| **KPI Name** | Data availability (`%`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Missing (only shows `X of 5 utilities available` feed count and Sankey node quality counts) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None for interval availability percentage |
| **Test Coverage** | None (`T-05-01..T-05-03` uncovered) |
| **Evidence** | [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L506-L513) counts utility module availability, and [ElectricityFlowSummary.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/flows/ElectricityFlowSummary.jsx#L56-L66) displays raw Valid/Stale/Missing node counts. Neither implements `valid_received_intervals / expected_intervals * 100`. |
| **Missing Requirements** | Meter/point polling schedule metadata (`expected_interval_seconds`), expected vs received `valid` interval counting across window (`expected_intervals = 0 -> N/A`), exclusion of `stale`/`missing`/`invalid`/`offline` from `valid` numerator, multi-utility coverage. |
| **Remaining Work** | Add polling interval configuration to meter/point registry, build backend availability aggregator (`GET /api/v1/data-quality/availability`), add Data Availability KPI widget & tests (`T-05-01..T-05-03`). |

#### `DQL-02` — Stale / offline point count (`Count`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `DQL-02` |
| **Module** | Data Quality |
| **KPI Name** | Stale / offline point count (`Count`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Partial (`ElectricityMeterTable` shows live meter statuses & unresolved banner; `ElectricityFlowSummary` shows synthetic node breakdown; no unified `Stale + Offline` KPI counter across plant/utilities) |
| **Backend Status** | Partial (`GET /api/v1/electricity/meters` derives worst `quality_status` & `unresolved_measurements` for electricity meters only) |
| **Calculation Status** | Incomplete (counts distinct `meter_id` rows dynamically from `electricity_measurements`, lacks freshness timeout rule, lacks combined KPI endpoint & non-electricity point coverage) |
| **Data Source** | PostgreSQL (`electricity_measurements`) for electricity meter table; Synthetic/Mock for other utilities and Sankey |
| **Test Coverage** | Backend API tests verify distinct meter discovery, `valid`/`stale`/`missing`/`invalid`/`offline` status aggregation, `unresolved_measurements` ([test_electricity_meters_api.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_electricity_meters_api.py)); Frontend tests in [electricityMeters.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/api/electricityMeters.test.js). Partial coverage against `T-06-01..T-06-03` for electricity only. |
| **Evidence** | [electricity_meters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/electricity_meters.py#L129-L183); [electricity_meters.py router](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/api/v1/endpoints/electricity_meters.py#L1-L85); [ElectricityMeterTable.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/tables/ElectricityMeterTable.jsx#L19-L85); [ElectricityFlowSummary.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/flows/ElectricityFlowSummary.jsx#L62-L65). |
| **Missing Requirements** | Configurable freshness SLA threshold (auto-transition to `stale`/`offline` when `last_communication_at` ages out), point master registry for registered vs unregistered points across all utilities, dedicated `Stale / Offline Point Count` summary endpoint & KPI card keeping `missing`/`invalid` distinct. |
| **Remaining Work** | Introduce master point/meter registry + freshness threshold evaluator, expose `GET /api/v1/data-quality/summary`, add Stale/Offline KPI card on Management Overview, extend tests for `T-06-01..T-06-03`. |

---

### 3.3 Electricity Module (`ELC-01` – `ELC-04`, `ELC-06`)

#### `ELC-01` — Electricity consumption (`kWh`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ELC-01` |
| **Module** | Electricity |
| **KPI Name** | Electricity consumption (`kWh`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Partial (KPI cards and `EnergyConsumptionChart` exist visually but read mock data) |
| **Backend Status** | Partial (raw `electricity_measurements` ingest/query exists; **zero consumption calculation endpoint**) |
| **Calculation Status** | Missing (mock calculation `sumOrMissing(getValidValues(...))` sums raw mock values including incomers and sub-feeders = double counting) |
| **Data Source** | Mock (`electricityData.js`) for KPIs/charts; PostgreSQL stores raw measurements only |
| **Test Coverage** | No unit/API tests for cumulative register delta, rollover/reset, or incomer-only consumption aggregation (`T-07-01..T-07-03` uncovered). |
| **Evidence** | [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L169-L178); [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L357-L366); [electricity_measurement.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/electricity_measurement.py#L1-L96). |
| **Missing Requirements** | Meter registry (`cumulative` vs `interval` mode, `register_max_value`, `include_in_plant_total`, incomer vs DG vs sub-feeder role), register delta (`end - start`), reset/rollover detection (`current < previous` flag), duplicate interval handling, backend `GET /api/v1/electricity/consumption` API. |
| **Remaining Work** | Build Electricity Meter Registry + pure Python energy calculation engine (register delta + interval sum + rollover/reset guard) + backend API + wire `ElectricityPage` KPI & `EnergyConsumptionChart` + tests (`T-07-01..T-07-03`). |

#### `ELC-02` — Current demand (`kW`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ELC-02` |
| **Module** | Electricity |
| **KPI Name** | Current demand (`kW`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Partial (KPI card + Sankey `kW` mode exist, backed by mock/synthetic data) |
| **Backend Status** | Partial (`/meters/{meter_id}/latest` returns latest single-meter parameters if stored; no plant/incomer `kW` demand aggregation endpoint) |
| **Calculation Status** | Incomplete (mock `getElectricityKpis` sums all mock meters; Sankey checks timestamp alignment in `kW` mode on synthetic data) |
| **Data Source** | Mock (`electricityData.js`, `electricityFlowData.js`) |
| **Test Coverage** | Sankey checks `kW` timestamp alignment on synthetic data ([electricityFlow.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js)); no backend `ELC-02` tests (`T-08-01..T-08-03`). |
| **Evidence** | [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L368-L374); [electricityFlow.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.js#L77-L94); [electricity_meters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/electricity_meters.py). |
| **Missing Requirements** | Approved incomer/plant demand measurement point mapping, freshness threshold enforcement (`stale` excluded from live total), `kW` vs `kVA` isolation, multi-incomer coincident timestamp alignment in backend. |
| **Remaining Work** | Configure approved demand incomer points + freshness threshold, build backend current demand KPI query, wire `Current Power Demand` KPI card & Sankey `kW` feed, add tests (`T-08-01..T-08-03`). |

#### `ELC-03` — Maximum demand (`kW or kVA`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ELC-03` |
| **Module** | Electricity |
| **KPI Name** | Maximum demand (`kW or kVA`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Partial (`ElectricalDemandMonitoring` computes & charts peak `kVA` intervals on mock data; top KPI card `Maximum Demand` sums mock values naively; `demandComparison` blanks utilization/headroom until verified) |
| **Backend Status** | Missing |
| **Calculation Status** | Partial (pure helper `summarizeDemand` in frontend excludes `stale`/`missing` intervals & computes peak/utilization correctly on `kVA` mock series; top KPI uses faulty `sumOrMissing`; no multi-incomer coincident backend logic) |
| **Data Source** | Mock (`demandAnalytics.js`, `electricityData.js`) |
| **Test Coverage** | Frontend unit tests in [demandAnalytics.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/demandAnalytics.test.js#L35-L79) & `energyIntelligence.test.js` verify `stale`/`missing` exclusion, local Asia/Kolkata date slicing, and contract comparison; zero backend tests. |
| **Evidence** | [demandAnalytics.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/demandAnalytics.js#L62-L100); [ElectricalDemandMonitoring.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/charts/ElectricalDemandMonitoring.jsx#L1-L99); [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L87-L95); [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L376-L382). |
| **Missing Requirements** | Confirmation of MD basis (`kW` vs `kVA`), demand integration window (15-min vs 30-min), billing cycle start day, and contract demand value; backend MD aggregation endpoint across billing period; fix top KPI card to stop calling `sumOrMissing` across all meters. |
| **Remaining Work** | Add plant demand config (`contract_demand`, `basis`, `interval_minutes`, `billing_cycle_day`), build backend MD computation endpoint, connect `ElectricalDemandMonitoring` + `Maximum Demand` card, add `T-09-01..T-09-03` tests. |

#### `ELC-04` — Power factor (`PF`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ELC-04` |
| **Module** | Electricity |
| **KPI Name** | Power factor (`PF`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Implemented for single-meter `Power Factor` trend & meter table (`ElectricityPage`); Mock/flawed for plant-level PF KPI card |
| **Backend Status** | Partial (`GET /api/v1/electricity/measurements` & `/meters/{meter_id}/latest` return PostgreSQL `power_factor` in `ratio` unit) |
| **Calculation Status** | Incomplete (single-meter trend reads live PostgreSQL `power_factor` directly; plant KPI calls unweighted `averageOrMissing` on mock values, which `ELC-04` prohibits without approval) |
| **Data Source** | PostgreSQL (`electricity_measurements`) for single-meter trend & meter table; Mock (`electricityData.js`) for plant PF KPI card |
| **Test Coverage** | Backend & frontend tests verify single-meter `power_factor` fetching, Decimal precision, null handling, unit preservation ([test_electricity_measurements_api.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_electricity_measurements_api.py), [electricityMeasurements.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/api/electricityMeasurements.test.js)); no weighted plant PF test (`T-10-01..T-10-03`). |
| **Evidence** | [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L52-L59); [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L199-L317); [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L384-L390); [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L177). |
| **Missing Requirements** | Stakeholder approval for plant-level PF method (approved incomer meter PF vs energy-weighted `kWh/kVAh`, clamping/flagging invalid `> 1.0` PF readings), backend plant PF KPI endpoint, replacing unweighted mock average on `Power Factor` card. |
| **Remaining Work** | Add PF bounds check (`[0, 1]` valid range or explicit flag), implement backend approved-incomer / `kWh/kVAh` plant PF endpoint, wire plant KPI card, test `T-10-01..T-10-03`. |

#### `ELC-06` — Feeder / department energy allocation (`kWh; %`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ELC-06` |
| **Module** | Electricity |
| **KPI Name** | Feeder / department energy allocation (`kWh; %`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Implemented (`ElectricityFlowDistribution` Sankey + summary cards + department ranking on `ElectricityPage` and `ElectricityFlowPreview` on `DashboardPage`; legacy `FeederConsumptionChart` still coexists) |
| **Backend Status** | Missing |
| **Calculation Status** | Implemented in frontend utility (`buildElectricityFlowModel` sums root incoming, sums one canonical allocation tier without parent-child double counting, calculates `Residual = Incoming - Allocated`, flags negative balance explicitly, keeps `missing`/`stale`/`invalid`/`offline` distinct) |
| **Data Source** | Synthetic (`electricityFlowData.js`) for Sankey; Mock (`electricityData.js`) for legacy `FeederConsumptionChart` |
| **Test Coverage** | Extensive frontend unit suite in [electricityFlow.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js) covering `T-11-01..T-11-03` rules — **1 test currently fails** at line 93 due to node ID rename (`"unallocated-summary"` vs `"equipment-unsubmetered-summary"`). Zero backend tests. |
| **Evidence** | [electricityFlow.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.js#L150-L650); [ElectricityFlowSummary.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/components/flows/ElectricityFlowSummary.jsx#L24-L69); [ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L319-L395); [electricityFlow.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js#L46-L95). |
| **Missing Requirements** | Fix stale assertion in `electricityFlow.test.js:90-94`; backend meter-hierarchy schema (parent-child meter/department mappings) + backend allocation/reconciliation endpoint (`GET /api/v1/electricity/flow`); retire or migrate legacy `FeederConsumptionChart`. |
| **Remaining Work** | Update `electricityFlow.test.js` assertion, implement backend meter hierarchy registry + flow aggregation service, wire `ElectricityFlowDistribution` to API, confirm plant meter hierarchy with electrical team. |

---

### 3.4 Water Module (`WAT-01`, `WAT-04`)

#### `WAT-01` — Water consumption (`kL`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `WAT-01` |
| **Module** | Water |
| **KPI Name** | Water consumption (`kL`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Implemented visually (`WaterPage` KPI cards, consumption chart, meter table) backed by mock data |
| **Backend Status** | Missing |
| **Calculation Status** | Missing cumulative totalizer delta / rollover logic (uses `sumValidPeriodReadings` / `sumOrMissing` on mock `totalVolume`) |
| **Data Source** | Mock (`waterData.js`) |
| **Test Coverage** | Generic `sumValidPeriodReadings` tests in `energyIntelligence.test.js`; zero Water API/model tests (`T-12-01..T-12-03` uncovered). |
| **Evidence** | [WaterPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/WaterPage.jsx#L1-L222); [waterData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js#L341-L361); [energyIntelligence.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/energyIntelligence.js#L109-L168). |
| **Missing Requirements** | Water meter/measurement backend schema & Alembic migration, source classification (municipal/borewell/treated/recycled boundary without double counting), totalizer `end - start` / rollover / scaling handling, API endpoint + UI hook. |
| **Remaining Work** | Create `water_measurements` / shared utility measurement schema + water consumption service + API + hook integration + `T-12-01..T-12-03` tests. |

#### `WAT-04` — Water intensity (`kL/unit`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `WAT-04` |
| **Module** | Water |
| **KPI Name** | Water intensity (`kL/unit`) |
| **Status** | **Mock / Static Only** (Contains active spec violation) |
| **Frontend Status** | Partial (`WaterPage` renders a mock intensity value using static denominator; `DashboardPage` shows `"Unavailable"`) |
| **Backend Status** | Missing |
| **Calculation Status** | Incomplete / Incorrect on `WaterPage`: divides `Today`/`Week`/`Month` mock `totalConsumption` by a single static un-timestamped `plantData[plantId].production` number! |
| **Data Source** | Mock (`waterData.js` + static `plantData.js`) |
| **Test Coverage** | Zero `WAT-04` tests (`T-13-01..T-13-03` uncovered) |
| **Evidence** | [waterData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js#L330-L339); [waterData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js#L371-L380); [plantData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/plantData.js#L1-L42). |
| **Missing Requirements** | Time- and scope-aligned `accepted_production_quantity` feed (`PRD-01`), blocking calculation when numerator/denominator windows mismatch or `production <= 0`, backend intensity calculation service (`WAT-01 / PRD-01`). |
| **Remaining Work** | Remove static `plantData.production` denominator from `getWaterKpis`, integrate `PRD-01` time-aligned production input, build backend water intensity calculation + tests (`T-13-01..T-13-03`). |

---

### 3.5 Compressed Air Module (`AIR-01`, `AIR-02`, `AIR-04`)

#### `AIR-01` — Compressed-air consumption (`Nm³`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `AIR-01` |
| **Module** | Compressed Air |
| **KPI Name** | Compressed-air consumption (`Nm³`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Implemented visually (`CompressedAirPage`) backed by mock data |
| **Backend Status** | Missing |
| **Calculation Status** | Missing totalizer delta & `Nm³` reference-condition verification (`sumValidPeriodReadings` on mock `airDelivery` only) |
| **Data Source** | Mock (`compressedAirData.js`) |
| **Test Coverage** | No Compressed Air backend or domain tests (`T-14-01..T-14-03` uncovered) |
| **Evidence** | [CompressedAirPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/CompressedAirPage.jsx#L1-L290); [compressedAirData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js#L512-L521). |
| **Missing Requirements** | Backend compressed-air measurement schema/API, `Nm³` standard reference condition tagging (never mixing `m³` or `CFM` without approved conversion), totalizer delta/reset logic. |
| **Remaining Work** | Build Compressed Air measurement schema + flow totalizer calculation service + API + hook wiring + tests (`T-14-01..T-14-03`). |

#### `AIR-02` — Compressor energy consumption (`kWh`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `AIR-02` |
| **Module** | Compressed Air |
| **KPI Name** | Compressor energy consumption (`kWh`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Implemented visually (`CompressedAirPage`) backed by mock data |
| **Backend Status** | Missing |
| **Calculation Status** | Missing compressor boundary register-delta / interval calculation (sums mock `energyConsumption` period array only) |
| **Data Source** | Mock (`compressedAirData.js`) |
| **Test Coverage** | None (`T-15-01..T-15-03` uncovered) |
| **Evidence** | [CompressedAirPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/CompressedAirPage.jsx#L1-L290); [compressedAirData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js#L538-L547). |
| **Missing Requirements** | Confirmed compressor meter boundary (main motors vs dryers/auxiliary blowers), backend register-delta / interval-sum endpoint for compressor sub-meters, exclusion of `stale`/`missing` compressors with partial warning. |
| **Remaining Work** | Register compressor meters in Electricity/Utility meter registry, expose compressor energy aggregation endpoint, connect `CompressedAirPage`, test `T-15-01..T-15-03`. |

#### `AIR-04` — Header pressure (`bar`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `AIR-04` |
| **Module** | Compressed Air |
| **KPI Name** | Header pressure (`bar`) |
| **Status** | **Mock / Static Only** (Contains design mismatch) |
| **Frontend Status** | Partial (displays `Average Operating Pressure` across compressors rather than per-header status vs approved low/high band) |
| **Backend Status** | Missing |
| **Calculation Status** | Incorrect / Incomplete: averages pressure across mock units via `averageOrMissing(validPressures)` without per-header separation or approved low/high pressure band checking (`AIR-04` forbids averaging distinct headers) |
| **Data Source** | Mock (`compressedAirData.js`) |
| **Test Coverage** | None (`T-16-01..T-16-03` uncovered) |
| **Evidence** | [compressedAirData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js#L530-L537); [CompressedAirPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/CompressedAirPage.jsx#L1-L290). |
| **Missing Requirements** | Distinct header point mapping, approved `low_bar` / `high_bar` band thresholds per header, backend latest valid & fresh pressure query (`bar` only, no cross-header averaging), band state evaluation (`Low` / `Within Band` / `High` / `Unavailable`). |
| **Remaining Work** | Model header pressure points & approved bands, build latest header pressure endpoint + band evaluator, update UI from cross-compressor average to per-header cards, test `T-16-01..T-16-03`. |

---

### 3.6 Gas Module (`GAS-01`)

#### `GAS-01` — Gas consumption (`SCM or Nm³`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `GAS-01` |
| **Module** | Gas |
| **KPI Name** | Gas consumption (`SCM or Nm³`) |
| **Status** | **Mock / Static Only** |
| **Frontend Status** | Implemented visually (`GasPage` preserves `SCM`/`Nm³`/`kg` unit metadata) backed by mock data |
| **Backend Status** | Missing |
| **Calculation Status** | Incomplete (mock aggregation preserves units cleanly via `getGasConfiguration` + `sumValidPeriodReadings`, but lacks totalizer delta/reset & backend persistence) |
| **Data Source** | Mock (`gasData.js`) |
| **Test Coverage** | Zero Gas tests (`T-17-01..T-17-03` uncovered) |
| **Evidence** | [GasPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/GasPage.jsx#L1-L332); [gasData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/gasData.js#L445-L480). |
| **Missing Requirements** | Gas measurement DB schema & API, approved unit basis (`SCM` vs `Nm³` vs `kg`, no silent equating), totalizer `end - start` / rollover handling and correction factor metadata if applicable. |
| **Remaining Work** | Build Gas measurement schema + totalizer consumption endpoint + unit validation, connect `GasPage`, add tests (`T-17-01..T-17-03`). |

---

### 3.7 Diesel / DG Module (`DSL-01` – `DSL-02`)

#### `DSL-01` — Diesel consumption (`L`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `DSL-01` |
| **Module** | Diesel / DG |
| **KPI Name** | Diesel consumption (`L`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (`DieselPage` exists visually with `"Unavailable"` placeholders; `DashboardPage` passes `readings: []`) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None (explicitly empty / unavailable) |
| **Test Coverage** | Historical empty Diesel test only ([historicalConsumptionData.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/historicalConsumptionData.test.js#L38-L48)); `T-18-01..T-18-03` uncovered. |
| **Evidence** | [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L138-L144); [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L149-L192). |
| **Missing Requirements** | Method selection (stock balance `opening + receipts - closing - transfers` vs inline flow meter), tank log / flow schema + DB migration, negative consumption anomaly flag, closing-stock missing guard (`unavailable`, not `0`). |
| **Remaining Work** | Build Diesel stock/receipt/flow backend schema & calculation service, expose API + connect `DieselPage` & `DashboardPage`, add `T-18-01..T-18-03` tests. |

#### `DSL-02` — DG electricity generation (`kWh`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `DSL-02` |
| **Module** | Diesel / DG |
| **KPI Name** | DG electricity generation (`kWh`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (`DieselPage` shows `"Unavailable"` placeholder for `"DG generation"`) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None (explicitly unavailable) |
| **Test Coverage** | None (`T-19-01..T-19-03` uncovered) |
| **Evidence** | [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L154-L180). |
| **Missing Requirements** | Dedicated DG output meter registry classification (never mixed silently into grid import totals), register delta / interval sum calculation in backend, separate grid vs DG reporting confirmation. |
| **Remaining Work** | Tag DG meters in meter registry (`role = dg_incomer`), build DG generation aggregation service/endpoint, connect `DieselPage`, add tests (`T-19-01..T-19-03`). |

---

### 3.8 Production Module (`PRD-01` – `PRD-02`)

#### `PRD-01` — Production quantity by line/shift/product (`Production units`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `PRD-01` |
| **Module** | Production |
| **KPI Name** | Production quantity by line/shift/product (`Production units`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (`ProductionPage` displays static `plantData` snapshot warning and awaiting-source placeholders; `DashboardPage` sets production `value: null`) |
| **Backend Status** | Missing |
| **Calculation Status** | Missing |
| **Data Source** | None (`DashboardPage` sets `null`; `ProductionPage` shows static un-timestamped `plantData` note) |
| **Test Coverage** | None (`T-20-01..T-20-03` uncovered) |
| **Evidence** | [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L200-L213); [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L194-L252). |
| **Missing Requirements** | Production schema (`plant_id`, `line_id`, `shift_id`, `product_code`, `accepted_quantity`, `uom`, `shift_date`/timestamps), confirmed accepted-output & scrap exclusion rules, API ingestion/query endpoints (`GET/POST /api/v1/production/output`). |
| **Remaining Work** | Build production master/records tables + aggregation service (by line/shift/product with consistent UOM) + API + hook wiring + tests (`T-20-01..T-20-03`). |

#### `PRD-02` — Utility consumption per unit produced (`kWh/unit`, `kL/unit`, etc.)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `PRD-02` |
| **Module** | Production |
| **KPI Name** | Utility consumption per unit produced (`kWh/unit, kL/unit, etc.`) |
| **Status** | **Not Implemented** |
| **Frontend Status** | Partial (`DashboardPage` and `GasPage` render explicit `"Unavailable"` / `null` intensity cards; `WaterPage` computes an invalid mock ratio against static `plantData`) |
| **Backend Status** | Missing |
| **Calculation Status** | Incomplete (pure helper `calculateEnergyIntensity(consumption, production)` handles `production <= 0 -> null`, but zero scope/window alignment or backend service exists) |
| **Data Source** | None for live/aligned calculation |
| **Test Coverage** | Zero aligned-intensity tests (`calculateEnergyIntensity` is exported in [energyIntelligence.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/energyIntelligence.js#L102-L107) without direct `PRD-02` alignment tests in `energyIntelligence.test.js`); `T-21-01..T-21-03` uncovered. |
| **Evidence** | [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L214-L228); [DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L586-L597); [energyIntelligence.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/energyIntelligence.js#L102-L107). |
| **Missing Requirements** | Time- and scope-matched join between each utility consumption KPI and `PRD-01` accepted production, explicit `production <= 0 -> N/A` and scope-mismatch rejection, independent calculation per utility (`Electricity`, `Water`, `Air`, `Gas`, `Diesel`). |
| **Remaining Work** | Build backend utility intensity service parameterized per utility (dependent on `PRD-01` + utility consumption services), fix `WaterPage` card, test `T-21-01..T-21-03`. |

---

### 3.9 Alerts Module (`ALT-01`)

#### `ALT-01` — High / abnormal consumption exception (`Alert / Count`)
| Field | Audit Assessment |
|---|---|
| **KPI ID** | `ALT-01` |
| **Module** | Alerts |
| **KPI Name** | High / abnormal consumption exception (`Alert / Count`) |
| **Status** | **Partially Implemented** |
| **Frontend Status** | Partial (`AlertsPage` renders threshold & data-quality alerts with client-only Acknowledge/Resolve state; derived on the fly from mock consumption & in-memory baseline drafts) |
| **Backend Status** | Missing |
| **Calculation Status** | Incomplete (`useQualityAlerts` + `calculateBaselineComparison` + `getThresholdStatus` evaluate `Warning`/`Critical` thresholds cleanly while excluding `null` readings and separating `stale`/`offline` alerts, **but evaluate only a single instantaneous period summary** without consecutive-interval duration persistence, hysteresis, or cooldown) |
| **Data Source** | Mock / In-memory (`baselineData.js` drafts + mock utility readings) |
| **Test Coverage** | Threshold direction & missing-actual guard covered in [energyIntelligence.test.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/energyIntelligence.test.js#L19-L72); zero duration-persistence (`2 consecutive valid intervals`), hysteresis/cooldown, or backend alert lifecycle tests (`T-22-01..T-22-03` partial only). |
| **Evidence** | [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx#L69-L147) (`useQualityAlerts` & `AlertsPage`); [energyIntelligence.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/energyIntelligence.js#L5-L85); [baselineData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/baselineData.js#L162-L235). |
| **Missing Requirements** | Backend alert rules & alert events tables (persistence for Acknowledge/Resolve/owner/SLA), consecutive-interval duration rule (`N consecutive valid intervals`), hysteresis/cooldown re-arming logic, suppression of alerts on `missing`/`stale`/`invalid`/`offline` consumption inputs. |
| **Remaining Work** | Design alert rules & event persistence schema, build pure Python rule evaluator (duration + hysteresis + cooldown + quality gate), expose `/api/v1/alerts`, connect `AlertsPage` & `BaselineManagementPage`, test `T-22-01..T-22-03`. |

---

## 4. Confirmed Existing Defects, Inconsistencies & Spec Violations

| # | Severity | Location | Exact Defect / Inconsistency | Specification Rule Violated |
|---|---|---|---|---|
| 1 | **High** | [electricityFlow.test.js:90-94](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js#L90-L94) vs [electricityFlow.js:527-565](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.js#L527-L565) | **Failing frontend test (`59/60` pass)**: `buildElectricityFlowModel()` groups all residual flows into node ID `"unallocated-summary"`, whereas test `supports all 4 hierarchy depths cleanly without inflating plant unallocated at equipment depth` still looks for removed ID `"equipment-unsubmetered-summary"` and asserts `measuredValue === 540`. | QA / Regression Baseline (`ELC-06`) |
| 2 | **High** | [electricityData.js:357-382](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L357-L382) | **Double counting in mock Electricity KPIs**: `getElectricityKpis()` sums `energyConsumption`, `currentDemand`, and `maximumDemand` across all `meterDefinitions` (which include incomers and sub-feeders), inflating plant totals. | `ELC-01`, `ELC-02`, `ELC-03` (Never double-count parent & child meters) |
| 3 | **High** | [waterData.js:330-380](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js#L330-L380) | **Unaligned static denominator in Water Intensity**: `getWaterKpis()` divides period water consumption by a static un-timestamped `plantData[plantId].production` snapshot (`Water Consumption Intensity`), giving inconsistent results across reporting periods. | `WAT-04`, `PRD-02` (Time & scope alignment required between numerator and denominator) |
| 4 | **Medium** | [electricityData.js:384-390](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js#L384-L390) & [DashboardPage.jsx:177](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx#L177) | **Unweighted mock Power Factor average**: Computes arithmetic mean across meters (`averageOrMissing` / `averageValidReadings`). | `ELC-04` (Do not default to unweighted arithmetic mean for plant PF) |
| 5 | **Medium** | [compressedAirData.js:530-537](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js#L530-L537) | **Cross-compressor pressure averaging without band check**: `Average Operating Pressure` uses `averageOrMissing(validPressures)` across multiple units instead of independent per-header pressure & low/high band check. | `AIR-04` (Do not average distinct headers; compare against approved band) |
| 6 | **Medium** | [ElectricityPage.jsx:334-395](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx#L334-L395) | **Coexisting conflicting feeder views**: `ElectricityPage` displays both the hierarchy-aware synthetic `ElectricityFlowDistribution` (`ELC-06`) and the legacy mock `FeederConsumptionChart` panel from `electricityData.js`. | `ELC-06` (Consistent single source of truth for feeder allocation) |
| 7 | **Medium** | Backend codebase (`backend/app/api/v1/`) | **Zero KPI calculation services or multi-utility persistence**: Only `electricity_measurements` (raw readings) and legacy `electricity_readings` tables exist. Cost, budgets, data-availability schedules, water, air, gas, diesel, production, and alert rules have no models, services, or endpoints. | Workbook `Sign-off & Build Notes`: "Keep KPI calculation functions pure and separate from API/database access and React presentation." |

---

## 5. Development Gap Analysis Matrix

*(Includes all 22 non-fully-implemented P1 KPIs)*

| KPI ID | KPI Name | Current Status | Frontend Gap | Backend Gap | Database Gap | Edge-Case Gap | Test Gap | Business Approval Needed |
|---|---|---|---|---|---|---|---|---|
| `MGT-01` | Total utility cost | Not Implemented | Wire Management/Reports cost cards + partial warning | Tariff evaluation & total cost API missing | `utility_tariffs` / rate-slab & tax config tables missing | Missing utility roll-up flag; zero/partial exclusion | Backend & frontend tests for `T-01-01..03` | Approved tariffs, fixed/demand charges, tax & currency cut-off |
| `MGT-02` | Utility cost by utility | Not Implemented | Wire utility cost share chart/cards (`GasPage` & `Reports`) | Per-utility cost breakdown endpoint missing | Tariff & cost rollup attribution per utility | Zero total cost (`total=0 -> N/A`); partial exclusion | `T-02-01..03` unit & API tests | Utility billing boundaries & DG/utility tariff mapping |
| `MGT-03` | Consumption vs previous period | Partially Implemented | Connect `HistoricalConsumptionAnalytics` to live API instead of mock | Period-over-period historical aggregation API missing | Indexed time-series aggregates / calendar boundaries | Zero prior period (`N/A`), MTD equivalent days, leap/month-end | Backend pytest cases for `T-03-01..03` | Calendar vs shift-day cut-off & partial-month comparison rule |
| `MGT-04` | Utility cost vs budget | Not Implemented | Build Budget vs Actual cards & variance views | Budget CRUD & variance comparison API missing | `utility_budgets` versioned table missing | Zero/unconfigured budget (`N/A`), unapproved draft exclusion | `T-04-01..03` unit & API tests | Budget versions, fiscal period boundaries, variance threshold |
| `DQL-01` | Data availability | Not Implemented | Add Data Availability `%` card on Management / Quality views | Availability calculation service (`valid / expected`) missing | Polling expectation (`expected_interval_seconds`) in meter master | `expected = 0 -> N/A`, `stale/offline` excluded from valid numerator | `T-05-01..03` unit & API tests | Expected polling frequency & scheduled maintenance window policy |
| `DQL-02` | Stale / offline point count | Partially Implemented | Add global `Stale + Offline` KPI counter across utilities | Unified summary endpoint + freshness watchdog missing | Master point registry for Water/Air/Gas/Diesel/Production | Timeout transition (`valid -> stale -> offline`), unregistered points | Non-electricity & watchdog tests (`T-06-01..03`) | Confirmed stale timeout & offline threshold per gateway/meter |
| `ELC-01` | Electricity consumption | Mock / Static Only | Replace `getElectricityKpis` / `EnergyConsumptionChart` mock source | Energy consumption service & `/electricity/consumption` API missing | `electricity_meters` & `plants` master registry missing | Cumulative register reset/rollover, duplicate timestamps, no double counting | `T-07-01..03` register & interval tests | Cumulative vs interval mode, rollover/reset, incomer vs DG rules |
| `ELC-02` | Current demand | Mock / Static Only | Wire `Current Power Demand` card & Sankey `kW` mode to API | Live incomer `kW` aggregation endpoint missing | `electricity_meters` role & freshness config missing | Mixed-timestamp incomer rejection, `stale` exclusion, `kW != kVA` | `T-08-01..03` multi-incomer & freshness tests | Approved demand measurement point(s) & freshness SLA |
| `ELC-03` | Maximum demand | Partially Implemented | Wire `ElectricalDemandMonitoring` & fix top `Maximum Demand` card | Coincident/billing-meter MD endpoint missing | Plant `demand_settings` (`contract_demand`, `interval`, `basis`) missing | `kW` vs `kVA` mixing guard, stale block exclusion, incomplete billing window | Backend MD & coincident peak tests (`T-09-01..03`) | `kW` vs `kVA` basis, 15/30-min interval, billing day, contract MD |
| `ELC-04` | Power factor | Partially Implemented | Replace mock `averageOrMissing` on plant `Power Factor` card | Approved plant PF calculation endpoint missing | Plant PF method config & incomer role flag missing | Out-of-range PF (`> 1.0` / `< 0`), `kWh=kVAh=0 -> N/A`, no unweighted avg | Plant PF calculation tests (`T-10-01..03`) | Approved plant PF formula (incomer vs `kWh/kVAh`) |
| `ELC-06` | Feeder / department allocation | Partially Implemented | Connect Sankey to API; retire legacy `FeederConsumptionChart`; fix failing test | Meter hierarchy & flow reconciliation API missing | `electricity_meters.parent_meter_id` & role/department mapping | Multi-tier negative balance (`< 0`), incomplete branch vs unmetered | Fix `electricityFlow.test.js:90`; add backend flow tests (`T-11-01..03`) | Confirmed plant hierarchy (incomers, feeders, departments) & tolerance |
| `WAT-01` | Water consumption | Mock / Static Only | Connect `WaterPage` KPIs/charts/table to API | Water measurement ingestion & consumption calculation APIs missing | `water_measurements` & water source registry missing | Totalizer rollover/reset, scaling factor, fresh vs recycled boundary | `T-12-01..03` water totalizer/interval tests | Source mapping, totalizer units, reuse/storage balance boundary |
| `WAT-04` | Water intensity | Mock / Static Only | Remove static `plantData.production` calculation; connect API | Aligned water intensity endpoint missing | Dependent on `WAT-01` + `PRD-01` tables | `production <= 0 -> N/A`, time/scope mismatch guard | `T-13-01..03` alignment & denominator tests | Approved plant/line production denominator mapping |
| `AIR-01` | Compressed-air consumption | Mock / Static Only | Connect `CompressedAirPage` consumption KPI/charts/table to API | Compressed-air ingestion & flow calculation APIs missing | `compressed_air_measurements` & flow meter master missing | `Nm³` vs `m³` unit isolation, totalizer rollover/reset | `T-14-01..03` compressed air tests | `Nm³` standard reference conditions & flow boundary |
| `AIR-02` | Compressor energy consumption | Mock / Static Only | Connect compressor energy cards/charts to API | Compressor boundary energy endpoint missing | Compressor sub-meter mapping in `electricity_meters` | Auxiliaries/dryers inclusion boundary, `stale`/`missing` compressor exclusion | `T-15-01..03` compressor energy tests | Exact compressor meter boundary (main vs dryers/aux) |
| `AIR-04` | Header pressure | Mock / Static Only | Replace average pressure KPI with per-header pressure & band status cards | Latest per-header pressure & band evaluator endpoint missing | Header pressure master & `low_bar`/`high_bar` band config missing | Never average separate headers; `stale/offline` -> unavailable | `T-16-01..03` header band tests | Header list and approved low/high operating pressure bands |
| `GAS-01` | Gas consumption | Mock / Static Only | Connect `GasPage` consumption KPI/charts/table to API | Gas ingestion & totalizer consumption APIs missing | `gas_measurements` & gas meter unit/correction config missing | `SCM` vs `Nm³` vs `kg` separation, correction factor, totalizer reset | `T-17-01..03` gas unit & totalizer tests | Source unit, standard conditions, correction factor basis |
| `DSL-01` | Diesel consumption | Not Implemented | Replace `DieselPage` & Dashboard `"Unavailable"` placeholders via API | Diesel stock-balance / flow-meter APIs missing | `diesel_tank_logs` / `diesel_deliveries` or flow tables missing | Missing closing stock -> `unavailable`; negative stock delta anomaly | `T-18-01..03` stock-balance & negative-delta tests | Choice of stock-balance vs flow-meter method & tank calibration |
| `DSL-02` | DG electricity generation | Not Implemented | Replace `DieselPage` `"DG generation"` placeholder via API | DG meter generation aggregation API missing | DG meter classification (`dg_incomer`) in `electricity_meters` | Keep DG generation strictly separated from grid import totals | `T-19-01..03` DG generation tests | Confirmed DG meter IDs & grid vs DG separation policy |
| `PRD-01` | Production quantity | Not Implemented | Wire `ProductionPage` & `DashboardPage` cards to Production API | Production CRUD/ingestion & aggregation APIs missing | `production_records`, lines, shifts, products, UOM tables missing | Mixed product UOM guard, draft/scrap exclusion, missing feed -> `null` | `T-20-01..03` line/shift/product tests | Accepted/good output rules, scrap/rework, UOM & shift calendar |
| `PRD-02` | Utility per production unit | Not Implemented | Wire `DashboardPage` & utility pages intensity cards | Unified utility intensity service missing | Dependent on utility consumption + `PRD-01` | Scope/period mismatch rejection, `production <= 0 -> N/A`, unit fidelity | `T-21-01..03` multi-utility intensity tests | Shared scope mapping between meters and production lines |
| `ALT-01` | High / abnormal consumption exception | Partially Implemented | Connect `AlertsPage` & `BaselineManagementPage` to persistent alert API | Alert rule evaluation engine + persistent alert CRUD API missing | `alert_rules`, `alert_events` (ack/resolve/history) & `baselines` tables | Duration persistence (`N consecutive valid intervals`), hysteresis/cooldown, quality gate | `T-22-01..03` persistence, cooldown & quality tests | Thresholds, consecutive interval count, hysteresis, ownership & SLA |

---

## 6. Recommended Implementation Sequence

Aligned with **Sheet 3 (`Sign-off & Build Notes`)** of the specification workbook, development can proceed immediately using **pure calculation functions + synthetic datasets + automated tests** without blocking on plant PLC/Node-RED hardware or final finance approvals:

1. **Immediate Maintenance Fix (Pre-Phase)**: Fix the single failing frontend unit test ([electricityFlow.test.js:90-94](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/utils/electricityFlow.test.js#L90-L94)) and remove/quarantine double-counting mock calculations (`getElectricityKpis`, `getWaterKpis`, `AIR-04` average pressure) with explicit deprecation/warning labels.
2. **Phase A — Master Data Registry & Pure Calculation Foundation (Unblocks `ELC-*`, `DQL-*`)**:
   - Build PostgreSQL tables & APIs for `plants`, `electricity_meters` (roles, cumulative vs interval mode, hierarchy, freshness SLA), and pure Python calculation services (`register_delta`, `interval_sum`, `reset/rollover`, `power_factor`, `demand_aggregation`, `hierarchy_reconciliation`).
3. **Phase B — Multi-Utility Data Models & Core Consumption Engines (`WAT-01`, `AIR-01/02/04`, `GAS-01`, `DSL-01/02`)**:
   - Introduce clean utility measurement models (shared multi-utility schema or dedicated domain tables), totalizer/stock-balance engines, header-pressure band checks, and API endpoints validated with synthetic datasets.
4. **Phase C — Production, Cross-Utility Intensity & Historical Comparison (`PRD-01`, `PRD-02`, `WAT-04`, `MGT-03`, `DQL-01`)**:
   - Build `production_records` + shift/line/UOM alignment, scope-validated intensity calculations, and backend historical period-over-period + data-availability endpoints.
5. **Phase D — Alert Persistence, Tariffs, Budgets & Executive Cost (`ALT-01`, `MGT-01`, `MGT-02`, `MGT-04`)**:
   - Implement stateful alert rules (duration persistence, hysteresis, cooldown, persisted Ack/Resolve), tariff/rate tables, budget versions, and management cost KPIs.
6. **Phase E — Stakeholder Sign-off & Real Plant Cutover**:
   - Swap synthetic plant/meter seeds for verified plant master CSVs, approved engineering formulas, and authenticated Node-RED/gateway ingestion once site surveys and sign-offs close.
