# Management Dashboard KPI Prioritization & Layout Recommendation

**Project:** Industrial Utility Management IoT Dashboard  
**Companion Specifications:** [kpi-master-catalogue.md](kpi-master-catalogue.md) | [kpi-formula-and-data-requirements.md](kpi-formula-and-data-requirements.md)  
**Purpose:** Define an uncluttered executive Management Overview vs. detailed utility-page KPI placement.

---

## 1. Design Principle: Avoid Overcrowding & Never Mix Engineering Units

1. **Executive Overview (`Overview`) answers four management questions in 10 seconds:**
   - *What are we consuming across each utility, and how does it compare to the prior period?*
   - *How much is it costing vs. approved budget?*
   - *How efficiently are utilities turning into production output?*
   - *Where are abnormal consumptions, contract demand risks, or critical alerts occurring?*
2. **No invalid cross-utility unit summation:** Physical consumption (`kWh`, `KL`, `Nm³`, `SCM`, `L`) **cannot** be summed directly into one meaningless number (`kWh + KL + Nm³`). Instead, **"Total Utility Consumption"** is presented at the executive level as:
   - The **5 synchronized utility consumption cards** side-by-side in native units (with `% vs. prior period`), plus
   - **Total Utility Cost (`CST-01`)** in common currency (`INR`), and optionally an approved **Primary Energy Equivalent (`MJ` / `TOE`)** index only if energy management approves standard calorific conversion factors **`[REQUIRES STAKEHOLDER APPROVAL]`**.

---

## 2. Recommended Management Overview (`Overview` Page)

### Tier 1 — Executive Summary Strip (4 High-Signal Cards)
1. **Total Utility Cost (`CST-01`)** — Total `INR` across Electricity, Water, Gas, and Diesel (excluding internal Compressed Air cost to avoid double-counting) + `% vs. prior period`.
2. **Actual vs. Budget (`CST-03`)** — Period spend vs. approved budget (`INR` variance & `%`, plus Month-End Forecast badge `CST-06`).
3. **Utility Cost per Production Unit (`PRD-07` / `CST-04`)** — `INR / unit` + `% vs. prior period` (displays `Unavailable` cleanly until synchronized production & cost feeds are active).
4. **Critical Alerts & Offline Meters (`ALT-01`, `DQL-04`)** — Count of open `Critical` alerts + silent/offline meters (links directly to `Alerts`).

### Tier 2 — Utility Consumption & Efficiency Snapshot (5 Native-Unit Cards + Intensity Row)
Each utility card displays **Actual Consumption**, **Previous-Period `%` delta (`PoP`)**, **Baseline/Budget status**, and **Data Completeness badge (`DQL-05`)**:
1. **Electricity Consumption (`ELC-01`, `ELC-16`)** — `kWh` (with Grid vs. DG split sub-label `ELC-03` + Current/Max Demand utilization summary `ELC-05`/`ELC-06`).
2. **Water Consumption (`WAT-01`, `WAT-10`)** — `KL` (with Reuse `%` sub-label `WAT-03`).
3. **Compressed Air Consumption (`AIR-01`)** — `Nm³` (with station Specific Power `AIR-08` sub-label, noting energy is already accounted in Electricity).
4. **Gas Consumption (`GAS-01`, `GAS-06`)** — Plant-configured unit (`SCM` / `Nm³` / `kg`, never converted silently).
5. **Diesel Consumption (`DSL-01`)** — `L` (with DG `kWh` generated `DSL-06` and tank reserve autonomy `DSL-03` when DG is active).

Directly beneath or paired cleanly inside a compact **Production Efficiency Band (`PRD-06`)**:
- **Utility Consumption per Production Unit** (`kWh/unit`, `KL/unit`, `Nm³/unit`, `gas_unit/unit`) alongside **Total Production (`PRD-01`)**, explicitly marked `Unavailable` unless production timestamps match the selected utility window.

### Tier 3 — Action & Exception Panels (3 Focused Widgets)
1. **Top Abnormal-Consuming Areas (`ELC-17`, `WAT-09`, `AIR-13`, `GAS-07`)** — Top 5 plant areas/feeders ranked by `% variance over baseline` or off-shift waste (`MNF`, compressed-air leakage), clicking through to `Plant drill-down`.
2. **Critical & Unacknowledged Alerts Feed (`ALT-01`–`ALT-06`)** — Top 5 active exceptions (`Critical` first) with time open and quick navigation to `Alerts`.
3. **Previous-Period Performance & Cost Trend (`CST-05`, `HistoricalConsumptionAnalytics`)** — Utility-selectable multi-period comparison (`Current vs. Prior Period` + `Budget` target line).

---

## 3. KPI Placement Matrix: Management Overview vs. Detailed Pages

| KPI Category | Place on Management Overview? | Belongs on Detailed Utility / Ops Page Instead | Rationale |
|---|---|---|---|
| **Total Utility Cost & Actual vs. Budget** | **Yes (Tier 1)** | Detailed slab/tariff breakdown on `Reports` / Cost view | Executives manage budget variance; slab/TOU audit is detailed finance work. |
| **5 Utility Totals + PoP Comparison** | **Yes (Tier 2)** | Hourly/feeder charts & meter tables on each Utility page | Gives instant plant-wide resource snapshot without clutter. |
| **Utility Consumption & Cost per Production Unit** | **Yes (Tier 2)** | Line/shift/SKU intensity breakdown on `Production` page | Headline efficiency belongs on Overview; shift diagnostics belong on Production. |
| **Top Abnormal Areas & Critical Alerts** | **Yes (Tier 3)** | Full alert table, Ack/Resolve workflow on `Alerts` | Surfaces immediate outliers without crowding Overview with long tables. |
| **Maximum Demand Utilization %** | **Compact sub-metric / alert** | Full 7-card `ElectricalDemandMonitoring` panel on `Electricity` | Crucial only when approaching limit; full chart/interval view belongs on `Electricity`. |
| **Voltage, Current, Frequency, Power Factor** | **No** *(remove standalone PF card from Overview once replaced by Tier 1–3, or keep only if PF penalty risk is active)* | `ElectricityPage` (`ElectricalTrendChart` + Meter Table) | Electrical engineering diagnostics clutter executive Overview. |
| **Header Pressure, Loaded/Unloaded Hours, SPC** | **No** | `CompressedAirPage` | Equipment maintenance/tuning metrics belong on Compressed Air page. |
| **Water Balance & Night-Time Flow (MNF)** | **No** *(only surface MNF leakage if it triggers an Abnormal Area/Alert)* | `WaterPage` | Engineering diagnostic detail for maintenance/utilities team. |
| **SFC (`L/kWh`), Tank Autonomy, Refills** | **No** | `DieselPage` | Generator operational metrics belong on Diesel / DG page. |
| **Sales vs. Cost %** | **No** *(unless Finance specifically requests monthly executive tile)* | `Production & Sales` page + Monthly Management Report | Commercial revenue metrics depend on monthly invoicing cycles, not live hourly telemetry. |
| **Missing/Stale/Offline Counts per Meter** | **Rollup completeness badge only** | Meter Tables + `Data Quality` report | Per-meter diagnostics overload management views. |

---

## 4. Illustrative Wireframe Example (`SYNTHETIC / DEMO` — Not Actual Plant Data)

> **NOTICE: SYNTHETIC / DEMO EXAMPLE ONLY.** Every identifier, cost, and quantity below is purely illustrative to show card layout, unit separation, and unavailable/partial states.

```text
+---------------------------------------------------------------------------------------------------+
| HEADER: Plant [DEMO-PLANT-01 v]   Reporting Period: [Today] [Week] [Month]   Quality: 98.4% Valid |
+---------------------------------------------------------------------------------------------------+
| TIER 1 · EXECUTIVE SUMMARY (SYNTHETIC EXAMPLE)                                                    |
| [Total Utility Cost ] [Actual vs Budget   ] [Cost / Prod Unit  ] [Critical Alerts & Silent Meters] |
| [ INR 4,82,500      ] [ +4.2% Over Budget ] [ Unavailable      ] [ 2 Critical · 1 Offline Meter  ] |
| [ +2.8% vs Prior    ] [ Forecast: Over    ] [ (No Prod Sync)   ] [ View Alerts ->                ] |
+---------------------------------------------------------------------------------------------------+
| TIER 2 · UTILITY CONSUMPTION & INTENSITY (SYNTHETIC EXAMPLE — NATIVE UNITS PRESERVED)             |
| [Electricity: 14,200 kWh (+3.1%)] [Water: 610 KL (-1.8%)] [Air: 92,000 Nm³ (+6.4%)]               |
| [Gas: 1,450 SCM (+0.5%)]          [Diesel: 120 L (DG 4%)]                                         |
| Production Intensity: Electricity [Unavailable kWh/u] · Water [Unavailable KL/u] · (Awaiting MES) |
+---------------------------------------------------------------------------------------------------+
| TIER 3 · ACTION & COMPARISON                                                                      |
| [Top Abnormal Areas (by % vs Baseline)]      | [Previous-Period & Budget Trend Chart]             |
|  1. DEMO-AREA-COMP (Air)  +18.4%  [Warning]  |  (Bar/Line chart: Current vs Prior Period          |
|  2. DEMO-AREA-COOL (Water)+12.1%  [Warning]  |   with Budget reference line & null gaps intact)   |
+---------------------------------------------------------------------------------------------------+
```
