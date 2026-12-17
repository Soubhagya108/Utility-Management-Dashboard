# Comprehensive KPI Master Catalogue

**Project:** Industrial Utility Management IoT Dashboard  
**Document Purpose:** Baseline audit of existing dashboard KPIs and comprehensive management/operational KPI catalogue across all 10 system modules.  
**Status:** Design & Audit Specification (`Pending` stakeholder approval — no formulas, tariffs, budgets, or thresholds herein are treated as approved).

---

## 1. Audit of Existing Dashboard KPIs

The table below summarizes every KPI card, chart, table, calculation, and backend API observed across the current codebase (as of commit `2c70d87`):

| Module / Page | Existing KPI Cards & Status | Existing Charts & Tables | Existing Calculations & Data Source | Identified Issues, Duplicates & Gaps |
|---|---|---|---|---|
| **Overview** ([DashboardPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/DashboardPage.jsx)) | 6 `KpiCard`s (`Electricity`, `Water`, `Compressed air`, `Gas`, `Diesel`, `Power factor`) + `BaselineIndicator`s; 5 `Configuration and data status` cards; 3 `Production & energy intensity` cards | `ElectricalDemandMonitoring`, `HistoricalConsumptionAnalytics` | Sums valid mock period readings (`sumValidPeriodReadings`) and averages mock PF (`averageValidReadings`). `Diesel` (`[]`), `Production` (`null`), and `Intensity` (`null`) show `Unavailable`. | **No** total utility cost, actual-vs-budget, abnormal area ranking, or live alerts. `plantData` contains unused legacy static strings (`"1,250"`, `"0.10"`) inconsistent with period calculations. |
| **Electricity** ([ElectricityPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/ElectricityPage.jsx), [electricityData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/electricityData.js)) | 6 `KpiCard`s (`Total Energy Consumption`, `Current Power Demand`, `Maximum Demand`, `Power Factor`, `Average Voltage`, `Average Current`) + 7 `demand-monitoring` cards (`utilization`/`headroom` hardcoded `null`) | **Live API:** 3 `ElectricalTrendChart`s (`V`, `A`, `PF`), `ElectricityMeterTable` (with `name`/`area`/`energy` unmapped). **Mock:** `EnergyConsumptionChart`, `FeederConsumptionChart`, `HistoricalConsumptionAnalytics` | **Live API:** `GET /api/v1/electricity/measurements`, `/meters`, `/meters/{id}/latest`. **Mock:** `getElectricityKpis` uses `sumOrMissing` / `averageOrMissing`. | **Confirmed mock calculation flaw:** `getElectricityKpis` sums valid `energyConsumption` across `meterDefinitions` including both incoming supply (`factor: 1`) and sub-feeders (`factor: 0.58`), double-counting load. Missing `energy cost`, `DG contribution`, `frequency`, `load factor`, `grid import/export`, `budget vs actual`, and `intensity`. |
| **Water** ([WaterPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/WaterPage.jsx), [waterData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/waterData.js)) | 4 `KpiCard`s (`Total Water Consumption`, `Current Flow Rate`, `Water Consumption Intensity`, `Water Reuse Percentage`) + `BaselineIndicator` | `WaterConsumptionChart`, `HistoricalConsumptionAnalytics`, `WaterFlowRateChart`, `WaterSourceConsumptionChart`, `WaterMeterTable` | **Mock only.** Reuse `% = reusedVolume / totalConsumption * 100`. | **Misaligned calculation in mock:** `Water Consumption Intensity` divides `totalConsumption` by static `plantData[plantId].production` regardless of `reportingPeriod` (`Today`/`Week`/`Month`), unlike `ProductionPage` which warns against unaligned ratios. Missing `fresh water` vs `recycled`, `water balance`, `night-time flow`, `water cost`, `budget vs actual`. No backend API. |
| **Compressed Air** ([CompressedAirPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/CompressedAirPage.jsx), [compressedAirData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/compressedAirData.js)) | 6 `KpiCard`s (`Total Air Consumption`, `Current Air Flow Rate`, `Average Operating Pressure`, `Compressor Energy Consumption`, `Specific Power Consumption`, `Compressor Availability`) + `BaselineIndicator` | `CompressedAirConsumptionChart`, `HistoricalConsumptionAnalytics`, 2 `CompressedAirTrendChart`s (`bar`, `Nm³/hr`), `CompressedAirEfficiencyChart`, `CompressedAirCompressorTable` | **Mock only.** Specific power `power / (flow / 60)` (`kW / (Nm³/min)`). Availability `%` counts `Running`/`Standby` state rows. | Missing `loaded hours`, `unloaded hours`, `compressor running hours`, `leakage rate`, `air cost`, `air per production unit`, and `header pressure` vs compressor pressure separation. No backend API. |
| **Gas** ([GasPage.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/GasPage.jsx), [gasData.js](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/data/mock/gasData.js)) | 5 `KpiCard`s (`Total Gas Consumption`, `Current Gas Flow Rate`, `Average Gas Pressure`, `Gas Consumption Intensity`, `Estimated Gas Cost`) + `BaselineIndicator` | `GasConsumptionComparisonChart`, `HistoricalConsumptionAnalytics`, 2 `GasTrendChart`s, `GasAreaConsumptionChart`, `GasMeterTable` | **Mock only.** `Gas Consumption Intensity` and `Estimated Gas Cost` evaluate to `null` (`Unavailable`) because `approvedTariffPerUnit` and `productionMeasurement` are `null`. | Missing `previous-period` KPI card delta summary (chart compares windows), `abnormal consumption`, and `budget vs actual`. Unit isolation (`SCM` vs `Nm³` vs `kg`) is correctly enforced in UI. No backend API. |
| **Diesel / DG** (`DieselPage` in [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx)) | 6 unavailable metric cards (`Diesel consumption`, `DG operating status`, `Fuel level`, `DG generation`, `Fuel efficiency`, `Refill history`) | `HistoricalConsumptionAnalytics` (shows unavailable state) | No calculation logic or mock series (`readings: []`). | Missing `diesel cost`, `specific fuel consumption (L/kWh)`, `DG running hours`, `budget vs actual`, and all backend/DB structures. |
| **Production & Sales** (`ProductionPage` in [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx)) | 4 snapshot cards (`Production quantity`, `Electricity consumption snapshot`, `Electricity per production unit`, `Other utility intensity`) | None | Reads static single-value `plantData` snapshot (`getProductionSnapshot`) + placeholder banners for trends and sales. | Cosmetic/illustrative snapshot only (`not time-aligned`). Missing `production by line/shift/product`, `operating hours`, `utility cost per unit`, and all `Sales vs Consumption` KPIs. |
| **Cost & Budget** | None dedicated (1 unavailable `Cost and budget analysis` report entry in `ReportsPage`) | None | Explicitly reports `"Unavailable"` in `ReportsPage`. | Entire module missing (UI, tariffs, budgets, calculations, backend). |
| **Alerts & Monitoring** (`AlertsPage` in [OperationsPages.jsx](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/frontend/src/pages/OperationsPages.jsx)) | Filter count only (`N demo alerts`) | Alerts table (`Timestamp`, `Severity`, `Type`, `Utility / equipment`, `Description`, `Ack`, `Resolution`) | Client-side ephemeral derivation from mock quality exceptions and baseline thresholds (`useQualityAlerts`); state resets on reload. | No backend persistence, alert count KPIs, MTTR/closure metrics, `pressure`/`voltage`/`leakage`/`budget` alert engines, or notification delivery. |
| **Data Quality & System Health** | Overview shows `Utility data availability` (`X of 5 utilities available`) + `Meter Table` shows `QualityStatusBadge` | Meter tables across utilities + `PlantDrilldownPage` quality table + `ReportsPage` data-quality preview | `electricity_meters.py` computes worst `quality_status` per meter and `unresolved_measurements`. | Missing `% data availability`, `communication uptime %`, `missing/stale/invalid counts` KPIs, and utility-level completeness scorecards. |

---

## 2. Comprehensive KPI Catalogue Across All Modules

*(Note: All KPI IDs, formulas, units, and alert rules below are proposed specifications. Items marked **`Requires Approval`** cannot be implemented until stakeholders confirm underlying rules in [phase-2a-4-electricity-confirmation-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/phase-2a-4-electricity-confirmation-checklist.md) or equivalent utility checklists.)*

### Module A — Electricity

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `ELC-01` | **Total Electricity Consumption** | Track plant energy consumed per reporting window (`kWh` / `kVAh` separate). | `kWh` (or `kVAh`) | Per-meter normalized sum across authorized incomers (`R_end - R_start` for register; `sum(deltas)` for interval). | **No** (needs Meter Registry + normalization service) | **Yes** |
| `ELC-02` | **Grid Import & Export Energy** | Separate utility grid energy purchased vs. exported (solar/cogen/captive export). | `kWh` / `kVAh` | Separate import and export registers/channels on bidirectional grid billing meters. | **No** (needs bidirectional parameter/meter tagging) | **Yes** |
| `ELC-03` | **DG Electricity Contribution** | Track captive Diesel Generator kWh generated and share of total electricity. | `kWh`, `%` | Sum of `dg_incomer` normalized energy; share = `DG_kWh / (Grid_Import_kWh + DG_kWh) * 100`. | **No** (needs `dg_incomer` role in registry) | **Yes** |
| `ELC-04` | **Electricity Energy & Demand Cost** | Track financial electricity expense (energy slab + demand charge + PF penalty/rebate). | Currency (`INR`) | `sum(TOU_Energy * Slab_Rate) + Demand_Charge + Adjustments`. | **No** (needs Tariff Engine & Bills/Slabs) | **Yes** |
| `ELC-05` | **Current Power Demand** | Real-time plant electrical load monitoring. | `kW` or `kVA` | Freshness- & skew-checked sum of active authorized incomers' latest demand/power. | **Partial** (raw data queryable; missing freshness/incomer config) | **Yes** |
| `ELC-06` | **Maximum Demand (MD)** | Prevent utility demand penalty and manage peak load vs. Contract Demand. | `kVA` or `kW` | `max` over integrated 15/30-min billing demand windows in current cycle. | **No** (needs MD interval & coincident rule) | **Yes** |
| `ELC-07` | **Average Power Factor (PF)** | Monitor reactive power efficiency and avoid utility PF penalties. | `ratio` (0–1) | Energy-weighted (`kWh / kVAh`) or load-weighted mean over reporting period. | **Partial** (single-meter raw snapshots exist; plant aggregation rule unconfirmed) | **Yes** |
| `ELC-08` | **Average Voltage** | Track supply stability and under/over-voltage conditions by voltage class. | `V` (or `kV`) | Mean of same-voltage-tier incomer/busbar voltage parameters (`L-L` or `L-N`). | **Partial** (single-meter raw series exists; aggregation rule unconfirmed) | **Yes** |
| `ELC-09` | **Average Current** | Track busbar/feeder current loading and phase imbalance risk. | `A` | Phase mean per selected meter or same-tier incomer busbar total. | **Partial** (single-meter raw series exists; aggregation rule unconfirmed) | **Yes** |
| `ELC-10` | **Supply Frequency** | Monitor grid/DG frequency stability around nominal `50.0 Hz`. | `Hz` | Mean / min / max of valid `frequency` telemetry from main incomer/DG meters. | **Partial** (storable in `electricity_measurements`, needs aggregation API) | **Yes** |
| `ELC-11` | **Electrical Load Factor** | Measure how evenly plant electrical demand is utilized over time (`Avg Load / Peak Demand`). | `%` (or `ratio`) | `Total_kWh / (Max_Demand_kW * Hours_in_Period) * 100`. | **No** (needs verified `Total_kWh` and `Max_Demand_kW`) | **Yes** |
| `ELC-12` | **Peak Demand Period** | Identify exact timestamp/shift/hour when plant Maximum Demand occurred. | Timestamp + `kVA`/`kW` | Timestamp and shift of the interval achieving `Maximum Demand`. | **No** (depends on `ELC-06`) | **Yes** |
| `ELC-13` | **Area / Feeder-Wise Consumption** | Attribute electricity use across production lines, utilities, and areas. | `kWh`, `% share` | Normalized consumption per `sub_feeder` meter grouped by `area_name`/`feeder_name`. | **No** (needs `sub_feeder` hierarchy & registry) | **Yes** |
| `ELC-14` | **Electricity Intensity (per Production Unit)** | Track specific energy efficiency normalized for output volume. | `kWh / unit` | `Total_Electricity_kWh / Synchronized_Production_Qty`. | **No** (needs Production integration) | **Yes** |
| `ELC-15` | **Electricity Budget vs. Actual** | Track variance in consumption and cost against approved monthly/annual budgets. | `kWh`, `INR`, `%` | `Actual - Budget` and `(Actual - Budget) / Budget * 100`. | **No** (needs Budget & Tariff models) | **Yes** |
| `ELC-16` | **Previous-Period Comparison** | Benchmark today/week/month vs. prior day/week/month/year (`PoP` / `MoM` / `YoY`). | `kWh`, `%` | `(Current_Period - Prior_Period) / Prior_Period * 100`. | **No** (needs Energy Normalization API) | **Yes** |
| `ELC-17` | **Abnormal Electricity Consumption** | Detect spikes, unexpected off-shift base loads, or baseline breaches. | `kWh`, `% deviation` | Variance against time-of-day/baseline threshold or statistical control limit (`baseline + k*sigma`). | **No** (needs baselines, thresholds & alert engine) | **Yes** |

---

### Module B — Water

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `WAT-01` | **Total Water Consumption** | Measure total plant water intake/withdrawal across approved sources. | `KL` (or `m³`) | Normalized sum of valid plant intake/source meters. | **No** (no water backend model) | **Yes** |
| `WAT-02` | **Fresh Water Consumption** | Monitor municipal, borewell, or tanker raw water withdrawal. | `KL` | Sum of meters classified with source_type `fresh` (`municipal`, `borewell`, `surface`). | **No** | **Yes** |
| `WAT-03` | **Recycled / Reused Water Consumption & Reuse %** | Track ETP/STP/RO recovery efficiency and freshwater offset. | `KL`, `%` | `Recycled_KL`; `Reuse % = Recycled_KL / Total_Water_Input_KL * 100`. | **No** | **Yes** |
| `WAT-04` | **Water Cost** | Track raw water procurement, pumping, and effluent treatment cost. | Currency (`INR`) | `sum(Source_Volume_KL * Source_Tariff)` (+ optional treatment rate). | **No** (needs Tariff config) | **Yes** |
| `WAT-05` | **Plant Water Balance & Unaccounted Loss** | Reconcile total intake vs. metered area uses + recycled + effluent discharge to surface leaks/unmetered loss. | `KL`, `%` | `Balance_Diff = Intake - (Process_Submeters + Evaporation/Discharge)`. | **No** (needs full water meter tree) | **Yes** |
| `WAT-06` | **Water Consumption by Area** | Attribute water usage across cooling towers, boilers, process lines, and domestic zones. | `KL`, `% share` | Normalized consumption per area sub-meter. | **No** | **Yes** |
| `WAT-07` | **Water Intensity (per Production Unit)** | Track water efficiency normalized for manufacturing volume. | `KL / unit` | `Total_Water_KL / Synchronized_Production_Qty` (or Fresh Water Intensity). | **No** (needs Production integration) | **Yes** |
| `WAT-08` | **Minimum Night-Time Flow (MNF)** | Detect underground pipe bursts, valve leaks, and wastage during non-production night hours. | `KL/hr` (or `L/min`) | Minimum/average valid flow rate during defined non-operating night window (e.g., `01:00–04:00 IST`). | **No** (needs flow telemetry + schedule config) | **Yes** |
| `WAT-09` | **Abnormal Water Consumption** | Flag sudden consumption spikes or elevated night-time base flow. | `KL`, `% deviation` | Comparison vs. approved area baseline / MNF baseline threshold. | **No** | **Yes** |
| `WAT-10` | **Month-on-Month (MoM) Water Comparison** | Track seasonal and operational trends across months. | `KL`, `%` | `(Current_Month - Prior_Month) / Prior_Month * 100`. | **No** | **Yes** |
| `WAT-11` | **Water Budget vs. Actual** | Monitor withdrawal/cost against plant environmental and budget limits. | `KL`, `INR`, `%` | `Actual - Budget` and `% variance`. | **No** | **Yes** |

---

### Module C — Compressed Air

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `AIR-01` | **Total Compressed-Air Consumption / Delivery** | Measure total air generated or consumed across plant headers/areas. | `Nm³` (or `SCFM`/`m³`) | Normalized sum of plant header/compressor flow totalizers (keeping standard vs. actual volume units distinct). | **No** | **Yes** |
| `AIR-02` | **Instantaneous Air Flow Rate** | Monitor real-time plant air demand against compressor capacity. | `Nm³/hr` (or `Nm³/min`) | Fresh sum of active header/compressor flow transmitters. | **No** | **Yes** |
| `AIR-03` | **Header Pressure (Supply & Dew Point)** | Ensure stable process air pressure (`bar`) without wasteful over-pressurization. | `bar` | Mean/min/max of main supply header pressure sensor(s) (distinct from internal compressor discharge pressure). | **No** | **Yes** |
| `AIR-04` | **Compressor Electricity Consumption** | Track electricity consumed specifically by the compressed-air station (compressors + dryers). | `kWh` | Sum of normalized electrical sub-meters serving compressors/dryers. | **No** | **Yes** |
| `AIR-05` | **Compressor Running Hours** | Support preventive maintenance and utilization tracking. | `hours` | Integrated duration while compressor run signal/current > idle threshold. | **No** | **Yes** |
| `AIR-06` | **Compressor Loaded Hours & Load Factor** | Measure productive compressed-air generation vs. wasted unloaded idling. | `hours`, `%` | Duration in `Loaded` state; `Loaded % = Loaded_Hours / Running_Hours * 100`. | **No** (needs PLC/VFD state tags) | **Yes** |
| `AIR-07` | **Compressor Unloaded Hours & Idle Energy Waste** | Quantify energy wasted while compressors run unloaded. | `hours`, `kWh` | Duration in `Unloaded` state; energy during unloaded intervals. | **No** | **Yes** |
| `AIR-08` | **Specific Power Consumption (SPC)** | Primary efficiency KPI: electrical energy required per unit of air delivered. | `kWh / Nm³` or `kW / (Nm³/min)` | Period-aligned `Compressor_kWh / Air_Delivered_Nm³` (or paired `kW / (Nm³/min)`). | **No** | **Yes** |
| `AIR-09` | **Compressor Efficiency & Availability Indicators** | Track station health (`Running`/`Standby`/`Maintenance`/`Fault`) and efficiency vs. OEM curve. | `%` | Operational availability `%` + SPC comparison against OEM rated specific power. | **No** | **Yes** |
| `AIR-10` | **Compressed Air Leakage Indicator** | Estimate non-productive air loss during shut/non-production windows or pressure-decay tests. | `Nm³/hr`, `% of Avg Flow` | Non-production base flow rate / average operating flow (or pressure decay calculation). | **No** (needs schedule/zero-production tag) | **Yes** |
| `AIR-11` | **Air Consumption per Production Unit** | Measure compressed-air intensity of manufacturing output. | `Nm³ / unit` | `Total_Air_Nm³ / Synchronized_Production_Qty`. | **No** | **Yes** |
| `AIR-12` | **Cost of Compressed Air** | Convert compressor electrical + maintenance energy into cost per `Nm³`. | Currency (`INR`, `INR/Nm³`) | `(Compressor_kWh * Electricity_Effective_Rate)` (+ optional maintenance/consumables if approved). | **No** | **Yes** |
| `AIR-13` | **Abnormal Pressure & Consumption Alerts** | Detect header pressure drops (starving tools) or sudden demand spikes (line rupture). | `bar`, `Nm³/hr` | Low/high header pressure thresholds; abnormal flow vs. production state. | **No** | **Yes** |

---

### Module D — Gas

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `GAS-01` | **Total Gas Consumption** | Track fuel/process gas used per plant in its configured engineering unit. | `SCM`, `Nm³`, or `kg` | Normalized sum across plant gas incomer meters (no silent `SCM`/`Nm³`/`kg` conversion). | **No** | **Yes** |
| `GAS-02` | **Gas Cost** | Track gas procurement expense. | Currency (`INR`) | `Total_Gas_Qty * Approved_Gas_Tariff` (or GCV-adjusted formula if billed in `MMBTU`/`kcal`). | **No** | **Yes** |
| `GAS-03` | **Instantaneous Gas Flow Rate & Line Pressure** | Monitor burner/furnace demand and safe supply pressure. | `SCM/hr` (`Nm³/hr`, `kg/hr`), `bar` | Latest fresh telemetry across active gas flow/pressure meters. | **No** | **Yes** |
| `GAS-04` | **Area / Process-Wise Gas Consumption** | Attribute gas usage to furnaces, boilers, ovens, or paint booths. | `SCM`/`Nm³`/`kg`, `%` | Normalized consumption per area sub-meter. | **No** | **Yes** |
| `GAS-05` | **Gas Consumption per Production Unit** | Monitor thermal energy efficiency per unit produced. | `unit_gas / prod_unit` | `Total_Gas_Qty / Synchronized_Production_Qty`. | **No** | **Yes** |
| `GAS-06` | **Gas Consumption Trends (PoP / MoM)** | Identify heating drift, seasonal shifts, and efficiency changes. | `unit_gas`, `%` | Hourly/daily/monthly series with equivalent prior-period % change. | **No** | **Yes** |
| `GAS-07` | **Abnormal Gas Consumption** | Flag burner inefficiency, regulator failure, or suspected leak/after-hours flow. | `unit_gas`, `%` | Variance against baseline or positive flow during scheduled shutdown. | **No** | **Yes** |
| `GAS-08` | **Gas Budget vs. Actual** | Track fuel volume and cost against monthly budget. | `unit_gas`, `INR`, `%` | `Actual - Budget` and `% variance`. | **No** | **Yes** |

---

### Module E — Diesel / DG

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `DSL-01` | **Diesel Consumption** | Track actual fuel burned by DG sets, boilers, or plant equipment. | `L` (Litres) | Sum of flow-meter consumption or reconciled tank depletion `(Opening + Refills - Closing)`. | **No** | **Yes** |
| `DSL-02` | **Diesel Cost** | Quantify expensive backup-power and fuel expenditure. | Currency (`INR`) | `Diesel_Consumed_L * Weighted_Avg_or_Batch_Price`. | **No** | **Yes** |
| `DSL-03` | **Diesel Tank Stock & Days of Autonomy** | Prevent backup fuel stockouts during extended grid outages. | `L`, `% capacity`, `hours` | Calibrated tank level sensor `Volume_L`; autonomy = `Usable_Stock_L / Avg_DG_Burn_Rate_L_per_hr`. | **No** | **Yes** |
| `DSL-04` | **Fuel Refill Records & Reconciliation Variance** | Audit fuel deliveries and detect pilferage or level-sensor drift. | `L`, count | Logged refill receipts vs. tank level step-rise (`Refill_Logged - Level_Gain`). | **No** | **Yes** |
| `DSL-05` | **DG Running Hours** | Track generator utilization and service intervals. | `hours` | Engine run-hour meter delta or integrated `DG_Running` status duration. | **No** | **Yes** |
| `DSL-06` | **DG Energy Generation** | Measure electrical output produced by DG sets. | `kWh` (and `kVAh`) | Normalized energy from `dg_incomer` meter(s). | **No** (even `dg_incomer` electricity requires registry) | **Yes** |
| `DSL-07` | **Specific Fuel Consumption (SFC)** | Primary DG fuel-efficiency metric (`L/kWh` or `kWh/L`). | `L / kWh` (or `kWh / L`) | `DG_Diesel_Consumed_L / DG_kWh_Generated` over synchronized DG run intervals. | **No** | **Yes** |
| `DSL-08` | **DG Load % & Efficiency Indicators** | Detect wet-stacking (chronic under-loading) or overload risk. | `% of rated kW/kVA` | `DG_Avg_Power / DG_Rated_Capacity * 100` during running hours + SFC vs. OEM curve. | **No** | **Yes** |
| `DSL-09` | **Diesel Budget vs. Actual** | Track backup fuel volume and spend vs. planned budget. | `L`, `INR`, `%` | `Actual - Budget` and `% variance`. | **No** | **Yes** |

---

### Module F — Production

*(Physical production metrics and utility-efficiency metrics are kept strictly distinct from financial sales metrics.)*

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `PRD-01` | **Total Production Quantity** | Measure verified manufacturing output per reporting window. | Plant product unit (e.g., `units`, `MT`, `kg`) | Sum of ERP/MES or approved manual production logs inside `[start, end)` matching utility timezone. | **No** (no production model/source) | **Yes** |
| `PRD-02` | **Production by Line** | Enable line-level utility intensity and bottleneck analysis. | Product unit | Production grouped by `line_id`. | **No** | **Yes** |
| `PRD-03` | **Production by Shift** | Compare utility efficiency across Shift A/B/C and detect night-shift wastage. | Product unit | Production grouped by `shift_id` matching utility shift boundaries. | **No** | **Yes** |
| `PRD-04` | **Production by Product / SKU** | Account for product-mix energy differences (heavy vs. light energy SKUs). | Product unit | Production grouped by `product_code` / `sku_family`. | **No** | **Yes** |
| `PRD-05` | **Production Trends & Operating Hours** | Distinguish idle-plant utility base load from active production hours. | `units`, `hours` | Time-series output + active line operating hours (`Scheduled` vs. `Running`). | **No** | **Yes** |
| `PRD-06` | **Utility Consumption per Unit Produced** | Specific Energy/Water/Air/Gas Consumption (`SEC`, `SWC`, etc.). | `kWh/unit`, `KL/unit`, `Nm³/unit`, `SCM/unit` | `Valid_Utility_Consumption / Synchronized_Production_Qty` (requires time alignment; `null` if production = 0 or unsynced). | **No** | **Yes** |
| `PRD-07` | **Utility Cost per Unit Produced** | Track manufacturing utility cost competitiveness per output unit. | `INR / unit` | `Total_Utility_Cost / Synchronized_Production_Qty`. | **No** | **Yes** |

---

### Module G — Sales vs. Consumption

> **Domain Boundary Principle:**
> - **Physical Consumption (`kWh`, `KL`, `Nm³`, `SCM`, `L`)** measures physical resources drawn from meters.
> - **Production Efficiency (`Utility / Unit Produced`)** measures operational plant performance independent of selling price or inventory lag.
> - **Financial Performance (`Utility Cost / Sales %`)** links utility cost to commercial revenue and is sensitive to inventory buildup, product pricing, and billing timing—so Sales and Production must never be merged or substituted for one another.

| KPI ID | KPI Name | Category | Business Purpose | Primary Unit | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `SLS-01` | **Sales Quantity & Sales Value** | Financial / Commercial | Provide commercial denominator from approved ERP/billing feed. | `units`, `INR` | **No** | **Yes** |
| `SLS-02` | **Production vs. Sales Ratio (Inventory Build/Draw)** | Operational-Commercial Link | Explain why sales-normalized utility intensity diverges when goods are produced for stock vs. sold from inventory. | `ratio` / `%`, `units` | **No** | **Yes** |
| `SLS-03` | **Utility Consumption vs. Production** | Production Efficiency | Validate physical utility elasticity as output scales up/down. | `utility_unit / prod_unit`, correlation | **No** | **Yes** |
| `SLS-04` | **Utility Cost vs. Sales & Cost as % of Sales** | Financial Performance | Measure utility spend as a share of commercial revenue (`Total_Utility_Cost / Net_Sales_Value * 100`). | `INR`, `%` | **No** | **Yes** |
| `SLS-05` | **Monthly Sales vs. Utility Cost Trends** | Financial Performance | Track margin erosion from tariff hikes or low plant utilization. | `INR`, `%`, trend | **No** | **Yes** |

---

### Module H — Cost and Budget

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `CST-01` | **Total Utility Cost** | Executive total spend across all metered utilities. | Currency (`INR`) | `Electricity_Cost + Water_Cost + Gas_Cost + Diesel_Cost` (avoiding double-counting compressor kWh already in Electricity!). | **No** | **Yes** |
| `CST-02` | **Utility-Wise Cost Breakdown** | Show cost share by utility (Electricity, Water, Gas, Diesel, plus internal memo cost for Compressed Air). | `INR`, `% share` | Per-utility cost computed strictly from approved effective-dated tariff rules. | **No** | **Yes** |
| `CST-03` | **Actual vs. Budget & Variance (Amount & %)** | Track financial discipline by plant and utility (`Actual - Budget`, `%`). | `INR`, `%` | Compares accrued period cost against approved plant/utility monthly budget. | **No** | **Yes** |
| `CST-04` | **Cost per Production Unit** | Financial unit manufacturing cost of utilities (`CST-01 / PRD-01`). | `INR / unit` | `Total_Utility_Cost / Synchronized_Production_Qty`. | **No** | **Yes** |
| `CST-05` | **Month-on-Month (MoM) Cost Trend** | Track cost trajectory across rolling 12 months. | `INR`, `%` | Monthly cost series and MoM delta. | **No** | **Yes** |
| `CST-06` | **Month-End Forecast Cost (Run-Rate Projection)** | Warn plant head early if month-to-date pace will exceed monthly budget. | `INR` | `MTD_Cost + Projected_Remaining_Days_Cost` (fixed + variable estimate; requires finance rule approval). | **No** | **Yes** |
| `CST-07` | **Tariff & Penalty Impact Analysis** | Separate consumption variance from tariff rate increases, TOU peak penalties, and PF/MD surcharges. | `INR` | Price-variance + surcharge attribution (`MD excess`, `PF penalty/incentive`, `TOU peak premium`). | **No** | **Yes** |

---

### Module I — Alerts and Monitoring

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `ALT-01` | **Active Alerts by Severity & Utility** | Instant operational triage of Critical/Warning exceptions. | Count | Count of open/acknowledged alerts grouped by `severity` and `utility`. | **No** (no backend alert store) | **Yes** |
| `ALT-02` | **High / Abnormal Consumption Alerts** | Trigger when hourly/daily consumption exceeds approved baseline or statistical control limit. | Count, `% over` | Evaluates consumption windows vs. approved baseline thresholds. | **No** | **Yes** |
| `ALT-03` | **Pressure / Voltage / Power Quality Threshold Alerts** | Protect equipment from low air/gas pressure, under/over-voltage, or low PF. | Count | Compares real-time parameter readings against approved engineering limits + hysteresis/duration. | **No** | **Yes** |
| `ALT-04` | **Offline Meter & Stale Data Alerts** | Alert maintenance/IT when meters lose communication beyond cutoff. | Count | Generated when `now - last_communication_at > threshold` or `quality_status` = `offline`/`stale`. | **No** (no background watchdog) | **Yes** |
| `ALT-05` | **Budget Threshold Alerts** | Early warning when MTD spend/forecast crosses budget `%` thresholds (e.g., 80% / 100%). | Count, `% budget` | Compares MTD/forecast cost against approved budget threshold. | **No** | **Yes** |
| `ALT-06` | **Leakage Indicator Alerts** | Surface elevated water MNF or compressed-air off-shift flow. | Count, flow rate | Triggers when non-production base flow exceeds approved threshold. | **No** | **Yes** |
| `ALT-07` | **Alert Acknowledgement & Closure Metrics (MTTA / MTTR)** | Measure operational responsiveness (`% Acknowledged`, Mean Time to Acknowledge, Mean Time to Resolve). | `%`, `minutes/hours` | Derived from `created_at`, `acknowledged_at`, `resolved_at` in persisted alert audit log. | **No** | **Yes** |

---

### Module J — Data Quality and System Health

| KPI ID | KPI Name | Business Purpose | Primary Unit | Calculation Basis / Summary | Implementable with Current Model? | Approval Required? |
|---|---|---|---|---|---|---|
| `DQL-01` | **Data Availability % (by Utility & Plant)** | Quantify trustworthiness of KPIs and reports (`valid` expected intervals / total expected intervals). | `%` | `Valid_Intervals / Expected_Intervals * 100`. | **Partial** (possible for electricity once `interval_minutes` & meter registry exist) | **Yes** |
| `DQL-02` | **Meter Communication Uptime %** | Measure gateway/RS-485/Modbus link reliability per meter. | `%` | `(Expected_Polls - Offline_Polls) / Expected_Polls * 100`. | **No** | **Yes** |
| `DQL-03` | **Missing, Stale & Invalid Reading Counts** | Pinpoint sensor faults, scaling bugs, or gateway dropouts separately (`never collapsed into valid`). | Count, `%` | `COUNT` per `quality_status` (`missing`, `stale`, `invalid`, `offline`) + `unresolved_measurements`. | **Yes** (for `electricity_measurements` via `GET /measurements` & `/meters`!) | **No** (counts work; thresholds require approval) |
| `DQL-04` | **Last Successful Communication & Silent Meter Count** | Identify dead meters immediately (`now - last_communication_at`). | Timestamp, Count | Latest `last_communication_at` per meter (`GET /api/v1/electricity/meters` already returns this for electricity!). | **Yes** (for Electricity `/meters`); **No** for other utilities | **Yes** (cutoff threshold) |
| `DQL-05` | **Data Completeness by Utility** | Executive confidence score showing which utilities have complete period coverage. | `%` | Composite valid-interval completeness per utility (`Electricity`, `Water`, `Compressed Air`, `Gas`, `Diesel`). | **No** | **Yes** |

