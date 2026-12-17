# KPI Implementation Readiness Assessment

**Project:** Industrial Utility Management IoT Dashboard  
**Purpose:** Map every KPI from [kpi-master-catalogue.md](kpi-master-catalogue.md) against current backend/frontend capabilities, required data models/APIs, stakeholder approvals, and external integrations.

---

## 1. Readiness Classification Across All KPIs

### Group 1 — Implementable Today with Current Backend (`electricity_measurements` + `electricity_meters` Discovery/Latest)
*No database schema changes required; works with `GET /api/v1/electricity/measurements`, `/meters`, and `/meters/{meter_id}/latest`:*

| KPI ID | KPI Name | Current Capability & Remaining Work |
|---|---|---|
| `DQL-03` *(Electricity only)* | **Missing, Stale, Invalid, Offline & Unresolved Counts** | `GET /measurements?quality_status=...` provides `total` counts per status; `GET /meters` already returns `unresolved_measurements` and per-meter worst `quality_status`. UI summary cards can be added directly. |
| `DQL-04` *(Electricity only)* | **Last Successful Communication Timestamp** | `GET /meters` and `/meters/{meter_id}/latest` already return `last_communication_at` and `latest_timestamp` per meter. *(Threshold for flagging "silent meter" still needs approval.)* |
| Single-meter Raw Trends | **Voltage, Current, Power Factor, Frequency raw series** | `Voltage`, `Current`, and `Power Factor` trends are already live on `ElectricityPage.jsx`. `Frequency` (`Hz`) can be ingested into `electricity_measurements` and plotted using the same pattern without schema changes. |

---

### Group 2 — Requires New Backend Models, Master-Data Registry & Calculation Services
*Can use existing PostgreSQL + FastAPI architecture, but requires new tables (Alembic `0003+`), registry CRUD, and aggregation services:*

| Module | KPI IDs | Required Backend Additions |
|---|---|---|
| **Electricity Master Data & Energy** | `ELC-01`, `ELC-02`, `ELC-03`, `ELC-13`, `ELC-16` | `electricity_plant_configs`, `electricity_meters` (`meter_role`, `parent_meter_id`, `include_in_plant_total`, `energy_reading_mode`, `energy_interval_minutes`, `register_max_value`), measurement interval metadata (`aggregation_type`, `interval_minutes`), per-meter normalization engine, `/plants`, `/consumption`, `/consumption/feeders`, `/consumption/historical`. |
| **Electricity Demand & Quality KPIs** | `ELC-05`, `ELC-06`, `ELC-07`, `ELC-08`, `ELC-09`, `ELC-10`, `ELC-11`, `ELC-12`, `DQL-01`, `DQL-02` | Freshness/skew config per plant, `/kpis`, `/demand`, integrated demand interval logic, expected-poll interval tracking for availability `%` & uptime `%`. |
| **Water, Compressed Air, Gas & Diesel** | `WAT-01`–`WAT-11` *(excl. cost/intensity)*, `AIR-01`–`AIR-13` *(excl. cost/intensity)*, `GAS-01`–`GAS-08` *(excl. cost/intensity)*, `DSL-01`–`DSL-09` *(excl. cost)* | New time-series measurement models + meter/asset registries per utility (`water_meters`, `air_compressors` & `air_meters`, `gas_meters`, `diesel_tanks` & `dg_sets` & refill log table) + aggregation services. *(Reuses the validated Phase 1B/1C measurement & registry architecture.)* |
| **Baselines, Alerts & Reports** | `ELC-17`, `WAT-09`, `AIR-13`, `GAS-07`, `ALT-01`–`ALT-07`, `DQL-05` | Persistent `baselines` + `demand_configurations` tables (replacing in-memory `ManagementPages.jsx` state), `alert_rules` & `alerts` audit tables, background evaluation/watchdog worker, server-side report preview & CSV export endpoints. |
| **Authentication & RBAC** | Prerequisite for Admin/Write KPIs | User/role tables, auth endpoints, RBAC middleware/dependencies (`viewer`, `operator`, `admin`), and separate gateway ingestion credentials (replacing demo bypass in `LoginPage.jsx`). |

---

### Group 3 — Blocked Primarily on Stakeholder / Engineering / Finance Approval
*Cannot be coded accurately without formal business/engineering sign-off even after models exist:*

| Approval Domain | Blocked KPIs | Decisions Required |
|---|---|---|
| **Electricity Meter & Aggregation Rules** | `ELC-01`, `ELC-02`, `ELC-03`, `ELC-05`, `ELC-13`, `ELC-16` | Cumulative register vs. interval delta mode; reset/rollover handling; `Asia/Kolkata` midnight-straddling rule; `scope="plant"` vs. incomer precedence; Grid vs. DG separation; duplicate-interval policy; partial-total policy. *(Captured in [phase-2a-4-electricity-confirmation-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/phase-2a-4-electricity-confirmation-checklist.md).)* |
| **Electrical Power-Quality & Demand Rules** | `ELC-06`–`ELC-12` | Demand parameter (`kW` vs. `kVA`), 15 vs. 30-min interval, coincident vs. billing meter, billing cycle start day, contract demand values, PF weighting (`kWh/kVAh` vs. load-weighted), L-L vs. L-N voltage & tier rules, current sum vs. mean, freshness & skew thresholds. |
| **Water, Air, Gas & DG Engineering Rules** | `WAT-03`, `WAT-05`, `WAT-08`, `AIR-06`–`AIR-10`, `GAS-01`, `DSL-04`, `DSL-07`, `DSL-08` | Water reuse `%` denominator & MNF night window; compressed air running/loaded threshold & leakage test rule; gas canonical unit (`SCM` vs `Nm³` vs `kg`) & GCV basis; DG `L/kWh` vs tank reconciliation tolerance. |
| **Financial, Tariff & Budget Governance** | `ELC-04`, `ELC-15`, `WAT-04`, `WAT-11`, `AIR-12`, `GAS-02`, `GAS-08`, `DSL-02`, `DSL-09`, `CST-01`–`CST-07`, `ALT-05` | Utility tariff structures (TOU slabs, MD charges, PF penalty/rebate, taxes), fuel inventory costing method (FIFO/avg), forecast methodology, monthly budgets per plant/utility. |
| **Alert & Data Quality Policies** | `ALT-01`–`ALT-07`, `DQL-01`, `DQL-02` | `stale` inclusion vs. exclusion in KPI totals, completeness `%` minimum threshold, offline timeout, alert hysteresis & escalation rules. |

---

### Group 4 — Requires External Data Sources & Industrial Integrations
*Cannot compute real values regardless of backend logic until upstream OT/IT systems deliver inputs:*

| External Source | Dependent KPIs | Required Interface / Data Contract |
|---|---|---|
| **Field Meters & Edge Gateways (Node-RED / Modbus RTU-TCP / RS-485)** | All live utility KPIs (`ELC`, `WAT`, `AIR`, `GAS`, `DSL`, `DQL`) | Authenticated `POST` ingestion pipelines from meters/PLCs (compressor loaded/unloaded signals, DG run status, tank levels, flow/energy registers) with calibrated scaling and UTC timestamps. |
| **ERP / MES / Production Entry System** | `PRD-01`–`PRD-07`, `ELC-14`, `WAT-07`, `AIR-11`, `GAS-05`, `CST-04`, `SLS-02`, `SLS-03` | Timestamped or shift-aligned production logs (`line_id`, `shift_id`, `product_code`, `quantity`, `unit`, `quality_status`) matching plant reporting windows. |
| **ERP / Commercial Sales Feed** | `SLS-01`, `SLS-02`, `SLS-04`, `SLS-05` | Period-aligned sales quantity & net sales revenue (`INR`) kept strictly isolated from physical production feeds. |
| **Finance / Utility Billing & Budget Master** | `ELC-04`, `ELC-15`, `WAT-04`, `WAT-11`, `GAS-02`, `GAS-08`, `DSL-02`, `CST-01`–`CST-07` | Approved effective-dated tariff schedules, fuel purchase prices/refill invoices, and plant/utility monthly budgets. |

---

## 2. Recommended KPI Implementation Sequence (Phased Roadmap)

1. **Phase 2A.4A — Electricity Stakeholder Sign-Off + Master Data & Data-Quality Summary:**
   - Complete sign-off on [phase-2a-4-electricity-confirmation-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/phase-2a-4-electricity-confirmation-checklist.md) and populate `electricity-meter-master-template.csv`.
   - Implement `DQL-03` / `DQL-04` telemetry health summary cards (immediately viable) + Migration `0003` (`electricity_plant_configs`, `electricity_meters`, `electricity_baselines`) + `/plants` & Meter Registry APIs.
2. **Phase 2A.4B — Electricity Consumption, Feeder & Demand Backend + UI Wiring:**
   - Implement Per-Meter Normalization Engine (`ELC-01`, `ELC-02`, `ELC-03`, `ELC-13`, `ELC-16`, `DQL-01`), then `/kpis` & `/demand` (`ELC-05`, `ELC-06`, `ELC-11`, `ELC-12`), keeping unapproved `ELC-07`/`08`/`09` guarded until signed off. Wire remaining mock sections of `ElectricityPage.jsx`.
3. **Phase 2B — Authentication, RBAC & Baseline Persistence:**
   - Connect `LoginPage.jsx` to real backend auth/RBAC; replace in-memory `BaselineManagementPage` & `demandConfigurations` with PostgreSQL APIs (`ELC-17`).
4. **Phase 3 — Expand Utility Backends (Water -> Compressed Air -> Gas -> Diesel):**
   - Implement measurement + registry + KPI/chart endpoints per utility (`WAT-01`–`08`, `AIR-01`–`10`, `GAS-01`–`06`, `DSL-01`–`08`) using the validated electricity pattern; replace mock datasets page by page.
5. **Phase 4 — Industrial IoT Edge Integration (Node-RED / Modbus) & Alerts Watchdog:**
   - Connect gateway ingestion with machine tokens, live staleness/offline watchdog (`ALT-01`–`07`), and `DQL-02`/`DQL-05` SLA tracking.
6. **Phase 5 — Production, Cost/Budget, Sales vs. Consumption & Automated Reports:**
   - Integrate ERP/MES production (`PRD-01`–`07`), approved tariffs & budgets (`CST-01`–`07`), commercial sales (`SLS-01`–`05`), and backend-generated Reports 1–7 ([utility-reporting-specification.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/utility-reporting-specification.md)).
