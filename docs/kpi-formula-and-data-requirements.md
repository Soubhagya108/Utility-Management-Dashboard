# KPI Formulas, Units & Data Requirements Specification

**Project:** Industrial Utility Management IoT Dashboard  
**Companion Catalogue:** [kpi-master-catalogue.md](kpi-master-catalogue.md)  
**Scope Note:** Every formula, dependency, and assumption requiring plant-specific electrical, operational, or financial confirmation is explicitly tagged **`[REQUIRES STAKEHOLDER APPROVAL]`**. No unapproved thresholds, tariffs, budgets, or benchmarks are invented.

---

## Synthetic / Demo Data Policy

While real plant devices, tariffs, and ERP feeds are unintegrated:
1. All sample payloads, fixtures, and UI test records must carry an explicit `DEMO` or `SYNTHETIC` label and must **never** be presented as actual plant performance.
2. Do not fabricate confirmed plant names, meter IDs, tariffs, or budgets.
3. Synthetic test fixtures must preserve physical consistency (e.g., `kWh <= kVAh`, sub-feeders <= incomer total, `SFC` realistic for rated kW, identical units within a series) and must **never** mix silently with real production data.

---

## Global Calculation Rules (Baseline Conventions)

- **Timezones:** Store UTC (`Z`) internally; evaluate daily/monthly/shift boundaries in plant timezone (`Asia/Kolkata`, `UTC+05:30` unless configured otherwise).
- **Null & Quality Integrity:** Missing (`null`), `invalid`, and `offline` readings remain `null` and **never** become `0`. `stale` inclusion/exclusion and minimum completeness `%` **`[REQUIRES STAKEHOLDER APPROVAL]`**.
- **Unit Isolation:** Never mix or silently convert `kWh` vs. `kVAh`, `kW` vs. `kVA`, `KL` vs. `KL/hr`, or `SCM` vs. `Nm³` vs. `kg`.
- **Internal Energy Double-Counting Guard:** Electricity cost (`CST-02`) includes Compressor Electricity (`AIR-04`) physically; therefore `AIR-12` (Cost of Compressed Air) is an **internal cost allocation / memo metric** and must **never** be added on top of `ELC-04` inside `CST-01` (Total Utility Cost).

---

## Detailed KPI Specifications (Modules A – J)

*(To keep specifications complete across all 13 mandatory attributes without loss of detail, every KPI below follows the exact 13-point schema.)*

---

### Module A — Electricity KPIs

#### 1. `ELC-01` Total Electricity Consumption
1. **KPI name:** Total Electricity Consumption
2. **Utility/module:** Electricity
3. **Business purpose:** Measure total electrical energy drawn for plant operations over a reporting window (`Today`, `Week`, `Month`, custom range).
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**
   - Stage 1 (Per-meter normalization into $[W_{\text{start}}, W_{\text{end}})$):
     - If `energy_reading_mode == cumulative_register`: $E_m = R(t_{\text{end}}) - R(t_{\text{start}})$ (with approved rollover/reset guard).
     - If `energy_reading_mode == interval_delta`: $E_m = \sum_{i \in W} E_{m,i}$ (deduplicated, valid intervals only).
   - Stage 2 (Plant aggregate): $\sum_{m \in \text{authorized incomers}} E_m$ (or `scope="plant"` feed per approved precedence). Sub-feeders (`sub_feeder`) and `equipment` meters are strictly excluded.
5. **Unit:** `kWh` (active energy) and `kVAh` (apparent energy) — tracked separately.
6. **Required input parameters:** `energy_kwh` / `energy_kvah`, `timestamp`, `unit`, `quality_status`, `meter_id`, `scope`.
7. **Required data source:** `electricity_measurements` + Meter Registry (`energy_reading_mode`, `include_in_plant_total`, `meter_role`) + Plant Config (`plant_total_source_mode`).
8. **Calculation frequency:** Every 15 min / hourly (or on-demand query over indexed timestamps).
9. **Reporting frequency:** Hourly, Daily, Weekly, Monthly.
10. **Recommended visualization:** KPI card + stacked/bar consumption chart (`EnergyConsumptionChart`).
11. **Alert / threshold logic:** Trigger high-consumption or incomplete-data flag when variance exceeds approved baseline threshold or completeness falls below threshold **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Requires confirmed register vs. interval mode, DG inclusion rule, midnight-straddling rule, and duplicate-interval rule.
13. **Implementable with current data model?** **No** — requires `electricity_meters` registry, `electricity_plant_configs`, and energy aggregation service.

#### 2. `ELC-02` Grid Import & Export Energy
1. **KPI name:** Grid Import and Export Energy
2. **Utility/module:** Electricity
3. **Business purpose:** Separate imported utility grid energy from exported generation (solar/cogen/captive export) for net-metering and billing verification.
4. **Formula / methodology:** Sum/difference of dedicated import register (`energy_import_kwh`) and export register (`energy_export_kwh`); `Net Grid = Import - Export` **`[REQUIRES STAKEHOLDER APPROVAL]`**.
5. **Unit:** `kWh` / `kVAh`
6. **Required input parameters:** `energy_import_kwh`, `energy_export_kwh` (or `kvah`), `timestamp`, `quality_status`.
7. **Required data source:** Utility billing / grid incomer meters mapped in `electricity_meters`.
8. **Calculation frequency:** 15-min / hourly.
9. **Reporting frequency:** Daily, Monthly.
10. **Recommended visualization:** Dual-bar or waterfall chart (Import vs. Export vs. Net).
11. **Alert / threshold logic:** Flag unexpected export when captive generation is offline, or missing export channel.
12. **Dependencies & assumptions:** Bidirectional metering capability and utility billing export tariff rules **`[REQUIRES STAKEHOLDER APPROVAL]`**.
13. **Implementable with current data model?** **Partial** — `electricity_measurements` can store distinct `parameter` names, but Meter Registry & aggregation API are missing.

#### 3. `ELC-03` DG Contribution (`kWh` & `%`)
1. **KPI name:** Diesel Generator (DG) Electrical Contribution
2. **Utility/module:** Electricity / Diesel-DG
3. **Business purpose:** Measure reliance on expensive backup DG power vs. grid power.
4. **Formula / methodology:** $E_{\text{DG}} = \sum_{m \in \text{dg\_incomer}} E_m$; $\text{DG Share (\%)} = \frac{E_{\text{DG}}}{E_{\text{Grid\_Import}} + E_{\text{DG}}} \times 100$ **`[REQUIRES STAKEHOLDER APPROVAL]`**.
5. **Unit:** `kWh`, `%`
6. **Required input parameters:** `energy_kwh` from `dg_incomer` and main `incomer` meters.
7. **Required data source:** `electricity_measurements` + `electricity_meters` (`meter_role = 'dg_incomer'`).
8. **Calculation frequency:** Hourly / end-of-run event.
9. **Reporting frequency:** Daily, Weekly, Monthly.
10. **Recommended visualization:** Stacked bar (Grid vs. DG) + KPI badge.
11. **Alert / threshold logic:** Alert if DG contribution `%` exceeds monthly reliability threshold **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Confirmed grid vs. DG separation rule.
13. **Implementable with current data model?** **No** — requires `meter_role` in meter registry.

#### 4. `ELC-04` Electricity Cost
1. **KPI name:** Electricity Energy & Demand Cost
2. **Utility/module:** Electricity / Cost & Budget
3. **Business purpose:** Quantify actual electricity bill exposure including time-of-use (TOU) slabs, demand charges, and PF surcharges/rebates.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   $\text{Cost} = \sum_{s \in \text{TOU slots}} (E_s \times \text{Rate}_s) + \text{Billing\_MD} \times \text{Demand\_Rate} + \text{Fixed\_Charges} + \text{PF/Tax\_Adjustments}$.
5. **Unit:** Currency (e.g., `INR`)
6. **Required input parameters:** TOU-bucketed `kWh`/`kVAh`, Billing `MD`, `PF`, approved utility tariff table.
7. **Required data source:** Electricity energy/MD engine + approved `electricity_tariffs` table.
8. **Calculation frequency:** Daily provisional, Monthly finalized.
9. **Reporting frequency:** Daily (estimated), Monthly (billing audit).
10. **Recommended visualization:** Cost breakdown stacked bar + KPI card.
11. **Alert / threshold logic:** Alert if peak-TOU share or demand penalty increases cost above budget threshold.
12. **Dependencies & assumptions:** Utility tariff structure (`kWh` vs. `kVAh` billing, TOU hours, fuel surcharge, tax) **`[REQUIRES STAKEHOLDER APPROVAL]`**.
13. **Implementable with current data model?** **No** — requires tariff & energy models.

#### 5. `ELC-05` Current Power Demand
1. **KPI name:** Current Power Demand
2. **Utility/module:** Electricity
3. **Business purpose:** Show near-real-time plant electrical load to prevent approaching Contract Demand limits.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   Sum of latest valid `active_power` (`kW`) or `apparent_power` (`kVA`) across authorized plant incomers where `(as_of - timestamp) <= power_freshness_seconds` and cross-incomer spread `<= max_incomer_skew_seconds`.
5. **Unit:** `kW` or `kVA`
6. **Required input parameters:** `active_power` (`kW`) or `apparent_power` (`kVA`), `timestamp`, `quality_status`.
7. **Required data source:** `electricity_measurements` + `electricity_meters` + `electricity_plant_configs`.
8. **Calculation frequency:** Near-real-time (per poll cycle, e.g., 15–60 s).
9. **Reporting frequency:** Live dashboard card.
10. **Recommended visualization:** KPI card + live demand gauge against contract limit.
11. **Alert / threshold logic:** Alert when demand approaches `warning_pct` / `critical_pct` of Contract Demand, or when incomer is stale/skewed **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Freshness threshold, skew tolerance, and partial-incomer policy (`null` vs. `partial`).
13. **Implementable with current data model?** **Partial** — single-meter `/latest` exists, but plant multi-incomer freshness/skew rules and config table do not.

#### 6. `ELC-06` Maximum Demand (MD) & Utilization %
1. **KPI name:** Maximum Demand (and Contract Demand Utilization %)
2. **Utility/module:** Electricity
3. **Business purpose:** Monitor peak integrated demand during billing cycle and prevent utility excess-demand penalties.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   $\text{MD} = \max_{t \in \text{billing window}} (\text{Integrated\_Demand}_t)$; $\text{Utilization (\%)} = \frac{\text{MD}}{\text{Contract\_Demand}} \times 100$; $\text{Headroom} = \text{Contract\_Demand} - \text{MD}$.
5. **Unit:** `kVA` (or `kW`), `%`
6. **Required input parameters:** Integrated demand series (`15-min` or `30-min` block/sliding) or billing meter `max_demand` register, `contract_demand`.
7. **Required data source:** `electricity_measurements` + `electricity_plant_configs`.
8. **Calculation frequency:** Per demand integration window (`15`/`30` min).
9. **Reporting frequency:** Live cycle-to-date, Daily, Monthly.
10. **Recommended visualization:** Demand monitoring panel (`ElectricalDemandMonitoring.jsx`) + threshold line chart.
11. **Alert / threshold logic:** Warning/Critical alert when rolling/completed demand utilization crosses approved `%` thresholds.
12. **Dependencies & assumptions:** `kVA` vs `kW`, 15 vs 30 min window, coincident vs single billing meter, billing cycle start day, approved contract demand.
13. **Implementable with current data model?** **No** — missing demand config and interval verification.

#### 7. `ELC-07` Average Power Factor
1. **KPI name:** Average Power Factor
2. **Utility/module:** Electricity
3. **Business purpose:** Measure reactive power efficiency and verify capacitor bank performance.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   Candidate A: Energy-weighted $\text{PF} = \frac{\text{Total\_kWh}}{\text{Total\_kVAh}}$ (when $\text{Total\_kVAh} > 0$).  
   Candidate B: Power-weighted mean $\frac{\sum (\text{PF}_i \times \text{kW}_i)}{\sum \text{kW}_i}$.  
   Candidate C: Primary utility billing incomer snapshot.
5. **Unit:** `ratio` (`0.00` to `1.00`, or signed `-1` to `+1` if lag/lead tracked)
6. **Required input parameters:** `energy_kwh` + `energy_kvah` (or `power_factor` + `active_power`).
7. **Required data source:** `electricity_measurements` + `electricity_meters`.
8. **Calculation frequency:** 15-min / hourly / period rollup.
9. **Reporting frequency:** Today, Week, Month.
10. **Recommended visualization:** KPI card + single-meter `ElectricalTrendChart`.
11. **Alert / threshold logic:** Alert when PF drops below utility threshold (e.g., penalty threshold **`[REQUIRES STAKEHOLDER APPROVAL]`**).
12. **Dependencies & assumptions:** Approved aggregation formula and lag/lead sign rule.
13. **Implementable with current data model?** **Partial** — single-meter raw trend & `/latest` work; plant/period aggregated KPI formula is unconfirmed.

#### 8. `ELC-08` Average Voltage
1. **KPI name:** Average Voltage
2. **Utility/module:** Electricity
3. **Business purpose:** Monitor supply voltage quality and equipment brownout/overvoltage stress.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   Mean of valid voltage readings across designated meter(s) within the **same nominal voltage tier** (`L-L` vs `L-N` must never be mixed).
5. **Unit:** `V` (or `kV`)
6. **Required input parameters:** `voltage` (or `v_ry`, `v_yb`, `v_br` / `v_rn`, `v_yn`, `v_bn`), `voltage_level_kv`.
7. **Required data source:** `electricity_measurements` + `electricity_meters`.
8. **Calculation frequency:** 1–15 min polling / hourly summary.
9. **Reporting frequency:** Live / Today / Week / Month.
10. **Recommended visualization:** Single-meter `ElectricalTrendChart` + KPI card (scoped to selected tier/incomer).
11. **Alert / threshold logic:** Alert outside nominal tolerance (`±%` around nominal `V` **`[REQUIRES STAKEHOLDER APPROVAL]`**).
12. **Dependencies & assumptions:** Phase convention (`L-L` vs `L-N`), voltage-tier grouping, missing-phase rule.
13. **Implementable with current data model?** **Partial** — raw trend works for 1 meter; plant KPI rule unconfirmed.

#### 9. `ELC-09` Average Current
1. **KPI name:** Average Current
2. **Utility/module:** Electricity
3. **Business purpose:** Monitor conductor/transformer ampacity loading and phase balance.
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   3-phase average of a single meter `(I_R + I_Y + I_B) / 3`, or sum across parallel same-voltage-tier incomers.
5. **Unit:** `A`
6. **Required input parameters:** `current` (or `i_r`, `i_y`, `i_b`), `voltage_level_kv`.
7. **Required data source:** `electricity_measurements` + `electricity_meters`.
8. **Calculation frequency:** 1–15 min / hourly.
9. **Reporting frequency:** Live / Today / Week / Month.
10. **Recommended visualization:** `ElectricalTrendChart` + meter table column.
11. **Alert / threshold logic:** Alert above rated transformer/breaker ampacity `%` or high phase imbalance **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Same-voltage-tier constraint and 3-phase missing rule.
13. **Implementable with current data model?** **Partial** — raw single-meter trend & `/latest` work; plant KPI formula unconfirmed.

#### 10. `ELC-10` Supply Frequency
1. **KPI name:** Supply Frequency
2. **Utility/module:** Electricity
3. **Business purpose:** Detect grid instability or DG governor drift affecting synchronous motors/drives.
4. **Formula / methodology:** Valid mean, min, and max of `frequency` over `[start, end)` from main incomer / active DG meter **`[REQUIRES STAKEHOLDER APPROVAL]`**.
5. **Unit:** `Hz`
6. **Required input parameters:** `frequency`, `timestamp`, `quality_status`.
7. **Required data source:** `electricity_measurements` + `electricity_meters`.
8. **Calculation frequency:** 1–15 min.
9. **Reporting frequency:** Live / Daily.
10. **Recommended visualization:** Line trend + min/max range badge (Utility detail page, not Overview).
11. **Alert / threshold logic:** Alert outside approved band around `50.0 Hz` **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Gateway acquisition of `frequency` parameter.
13. **Implementable with current data model?** **Partial** — `electricity_measurements` accepts `parameter="frequency"`, `unit="Hz"`, but no dedicated UI card or aggregation endpoint exists.

#### 11. `ELC-11` Electrical Load Factor
1. **KPI name:** Electrical Load Factor
2. **Utility/module:** Electricity
3. **Business purpose:** Show whether demand spikes are causing high MD charges relative to actual energy consumed (low load factor = peaky load).
4. **Formula / methodology:** **`[REQUIRES STAKEHOLDER APPROVAL]`**  
   $\text{Load Factor (\%)} = \frac{\text{Total\_Active\_Energy\_kWh}}{\text{Max\_Demand\_kW} \times \text{Hours\_in\_Period}} \times 100$ (or apparent basis `kVAh / (MD_kVA * Hours)`).
5. **Unit:** `%`
6. **Required input parameters:** `Total_Energy`, `Maximum_Demand` (same active/apparent basis), elapsed period `hours`.
7. **Required data source:** Derived from `ELC-01` + `ELC-06`.
8. **Calculation frequency:** Daily / Monthly.
9. **Reporting frequency:** Weekly, Monthly.
10. **Recommended visualization:** KPI card + monthly trend.
11. **Alert / threshold logic:** Informational drop below target load-factor benchmark **`[REQUIRES STAKEHOLDER APPROVAL]`**.
12. **Dependencies & assumptions:** Matching `kW`/`kWh` or `kVA`/`kVAh` basis.
13. **Implementable with current data model?** **No**.

#### 12. `ELC-12` Peak Demand Period
1. **KPI name:** Peak Demand Timestamp / Period
2. **Utility/module:** Electricity
3. **Business purpose:** Pinpoint which hour/shift/equipment startup drove the billing cycle Maximum Demand.
4. **Formula / methodology:** Timestamp (in `Asia/Kolkata`) and shift label of the interval achieving `ELC-06` (`Maximum Demand`).
5. **Unit:** Timestamp + `kVA`/`kW`
6. **Required input parameters:** Demand interval series (`ELC-06`), optional shift calendar.
7. **Required data source:** Electricity demand service.
8. **Calculation frequency:** Updated whenever cycle MD updates.
9. **Reporting frequency:** Daily, Monthly.
10. **Recommended visualization:** Callout badge inside `ElectricalDemandMonitoring` + Top-5 Peak Events table.
11. **Alert / threshold logic:** Triggers peak-event record when a new cycle high occurs.
12. **Dependencies & assumptions:** Same as `ELC-06`.
13. **Implementable with current data model?** **No**.

#### 13. `ELC-13` Area / Feeder-Wise Consumption
1. **KPI name:** Area / Feeder-Wise Electricity Consumption
2. **Utility/module:** Electricity
3. **Business purpose:** Allocate plant electricity across substations, areas, and production lines, and detect unmonitored balance (`Incomer - Sum(Subfeeders)`).
4. **Formula / methodology:** Normalized consumption per `sub_feeder` meter grouped by `area_name` / `feeder_name`. Unmetered balance = `Incomer_kWh - Sum(Direct_Child_Feeders_kWh)` **`[REQUIRES STAKEHOLDER APPROVAL]`**.
5. **Unit:** `kWh`, `%`
6. **Required input parameters:** `energy_kwh` per sub-feeder, meter hierarchy.
7. **Required data source:** `electricity_measurements` + `electricity_meters`.
8. **Calculation frequency:** Hourly / Daily.
9. **Reporting frequency:** Today, Week, Month.
10. **Recommended visualization:** Horizontal/vertical bar chart (`FeederConsumptionChart`) + drill-down tree.
11. **Alert / threshold logic:** Feeder baseline threshold breach; feeder reconciliation discrepancy warning.
12. **Dependencies & assumptions:** Verified meter hierarchy (`parent_meter_id`) and non-double-counting sub-feeder classification.
13. **Implementable with current data model?** **No**.

#### 14–17. `ELC-14` Intensity, `ELC-15` Budget vs. Actual, `ELC-16` Previous-Period Comparison, `ELC-17` Abnormal Consumption
*(See shared structure below; each preserves distinct units and approval dependencies):*
- **`ELC-14` Electricity Consumption per Production Unit** (`kWh / prod_unit`): `ELC-01 / PRD-01` over synchronized windows; requires Production data (`PRD-01`). **Not implementable yet.**
- **`ELC-15` Electricity Budget vs. Actual** (`kWh`, `INR`, `%`): `Actual - Budget` & `%` variance; requires `budgets` + `tariffs` tables and finance approval. **Not implementable yet.**
- **`ELC-16` Previous-Period Comparison** (`kWh`, `%`): `(Current - Prior) / Prior * 100` (`null` if prior missing or `0`); requires Energy Consumption API (`ELC-01`). **Not implementable yet.**
- **`ELC-17` Abnormal Electricity Consumption** (`kWh`, `% deviation`): Flag when period or off-shift consumption exceeds approved baseline/control band **`[REQUIRES STAKEHOLDER APPROVAL]`**; requires `electricity_baselines` + alerts engine. **Not implementable yet.**

---

### Module B — Water KPIs (`WAT-01` – `WAT-11`)

- **Shared Current Model Readiness:** **No** for all 11 KPIs (no backend water measurement model, meter registry, tariff table, or production feed exists).
- **Specifications:**
  - `WAT-01` **Total Water Consumption** (`KL`): Normalized sum of intake/source meters (register delta or interval sum); hourly/daily/monthly; `WaterConsumptionChart` + KPI card; **`[REQUIRES APPROVAL]`** intake boundary & reuse-exclusion rule so recycled water isn't double-counted into raw withdrawal.
  - `WAT-02` **Fresh Water Consumption** (`KL`): Sum of meters tagged `source_class = 'fresh'` (`municipal`, `borewell`, `tanker`); hourly/daily; KPI card + source split pie/bar; **`[REQUIRES APPROVAL]`** source meter classification.
  - `WAT-03` **Recycled Water Consumption & Reuse %** (`KL`, `%`): `Recycled_KL`; `Reuse % = Recycled_KL / (Fresh_KL + Recycled_KL) * 100` (or `/ Total_Process_Demand`); **`[REQUIRES APPROVAL]`** denominator definition (gross input vs. total plant demand).
  - `WAT-04` **Water Cost** (`INR`): $\sum (\text{Source\_Volume}_s \times \text{Source\_Tariff}_s)$ (+ optional ETP/RO operating rate); **`[REQUIRES APPROVAL]`** municipal/tanker/treatment tariff rates.
  - `WAT-05` **Water Balance & Unaccounted Loss** (`KL`, `%`): `Total_Input_KL - (Sum(Area_Submeters_KL) + Measured_Losses/Effluent_KL)` **`[REQUIRES APPROVAL]`** topology & allowable meter tolerance band (alert if unaccounted `> X%`).
  - `WAT-06` **Water Consumption by Area** (`KL`, `%`): Normalized sum grouped by plant area (`Cooling`, `Boiler`, `Process`, `Domestic`); bar/donut (`WaterSourceConsumptionChart`).
  - `WAT-07` **Water Consumption per Production Unit** (`KL / prod_unit`): `WAT-01 / PRD-01` (and Fresh Water Intensity `WAT-02 / PRD-01`) over **time-aligned** periods only; requires Production integration.
  - `WAT-08` **Minimum Night-Time Flow (MNF)** (`KL/hr`): Minimum or mean valid flow rate during approved non-production night window (e.g., `01:00–04:00 IST` **`[REQUIRES APPROVAL]`**); trend chart + night-leakage alert when `MNF > baseline_leak_threshold`.
  - `WAT-09` **Abnormal Water Consumption** (`KL`, `%`): Variance against area/plant baseline or elevated MNF; requires baselines & alert rules **`[REQUIRES APPROVAL]`**.
  - `WAT-10` **Month-on-Month Comparison** (`KL`, `%`): `(Current_Month - Prior_Month) / Prior_Month * 100`; `HistoricalConsumptionAnalytics`.
  - `WAT-11` **Water Budget vs. Actual** (`KL`, `INR`, `%`): Requires monthly water volume & cost budget table **`[REQUIRES APPROVAL]`**.

---

### Module C — Compressed Air KPIs (`AIR-01` – `AIR-13`)

- **Shared Current Model Readiness:** **No** for all 13 KPIs (no backend compressed-air measurement, compressor-state, or meter-registry tables exist).
- **Specifications:**
  - `AIR-01` **Total Compressed-Air Consumption** (`Nm³`): Normalized sum of main header / totalized compressor flow meters (keeping `Nm³` vs `SCFM` vs `m³` distinct); **`[REQUIRES APPROVAL]`** header vs. sum-of-compressors source rule.
  - `AIR-02` **Air Flow Rate** (`Nm³/hr` or `Nm³/min`): Fresh sum of active compressor/header flow transmitters; live/trend chart.
  - `AIR-03` **Header Pressure** (`bar`): Mean/min/max of main distribution header pressure sensors (separate from compressor internal discharge pressure); low/high pressure alert **`[REQUIRES APPROVAL]`**.
  - `AIR-04` **Compressor Electricity Consumption** (`kWh`): Normalized electricity used by compressor + dryer feeder sub-meters (`electricity_meters` tagged `system = 'compressed_air'`).
  - `AIR-05` **Compressor Running Hours** (`hours`): Integrated duration where compressor status = `Running` (or motor current > idle threshold **`[REQUIRES APPROVAL]`**).
  - `AIR-06` **Loaded Hours & Load Ratio** (`hours`, `%`): Integrated duration in `Loaded` state; `Loaded % = Loaded_Hours / Running_Hours * 100`; requires PLC load/unload digital or pressure-band signal **`[REQUIRES APPROVAL]`**.
  - `AIR-07` **Unloaded Hours & Unloaded Energy Waste** (`hours`, `kWh`): `Running_Hours - Loaded_Hours` and `kWh` consumed during unloaded intervals; flags sequencing inefficiency when unloaded `% > threshold`.
  - `AIR-08` **Specific Power Consumption (SPC)** (`kWh / Nm³` or `kW / (Nm³/min)`): Period energy ratio `Compressor_kWh / Total_Air_Delivered_Nm³` (requires paired valid energy & flow); **`[REQUIRES APPROVAL]`** benchmark target & dryer inclusion rule.
  - `AIR-09` **Compressor Efficiency & Availability Indicators** (`%`): `Availability = (Running + Standby) / Total_Scheduled_Hours * 100`; efficiency deviation `(Actual_SPC - OEM_Rated_SPC) / OEM_Rated_SPC * 100` **`[REQUIRES APPROVAL]`**.
  - `AIR-10` **Leakage Indicators** (`Nm³/hr`, `%`): Flow recorded during scheduled non-production / plant-shut windows (`Idle_Flow / Avg_Prod_Flow * 100`) or isolated header pressure-decay test **`[REQUIRES APPROVAL]`**.
  - `AIR-11` **Air Consumption per Production Unit** (`Nm³ / prod_unit`): `AIR-01 / PRD-01` over aligned windows; requires Production data.
  - `AIR-12` **Cost of Compressed Air** (`INR`, `INR / Nm³`): `AIR-04 * Effective_Electricity_Rate` (memo/unit-cost metric; excluded from `CST-01` sum to avoid double-counting electricity **`[REQUIRES APPROVAL]`**).
  - `AIR-13` **Abnormal Pressure & Consumption** (`bar`, `Nm³/hr`): Low header pressure alert (`< P_min`), over-pressure energy waste alert (`> P_max`), and off-shift consumption spike **`[REQUIRES APPROVAL]`**.

---

### Module D — Gas KPIs (`GAS-01` – `GAS-08`)

- **Shared Current Model Readiness:** **No** (no gas models/APIs exist; per-plant `gas_type` & canonical unit config required).
- **Specifications:**
  - `GAS-01` **Total Gas Consumption** (`SCM`, `Nm³`, or `kg` per plant config): Normalized sum across gas incomers; never auto-converted without approved calorific/density/PTZ compensation rules **`[REQUIRES APPROVAL]`**.
  - `GAS-02` **Gas Cost** (`INR`): `Total_Gas * Approved_Tariff` (or `Energy_MMBTU * Rate` when GCV billing applies **`[REQUIRES APPROVAL]`**).
  - `GAS-03` **Instantaneous Flow & Pressure** (`unit/hr`, `bar`): Fresh telemetry across gas flow/pressure sensors; safety pressure threshold alert **`[REQUIRES APPROVAL]`**.
  - `GAS-04` **Area / Process-Wise Gas Consumption** (`unit`, `%`): Sub-meter consumption by furnace/boiler/line.
  - `GAS-05` **Gas Consumption per Production Unit** (`gas_unit / prod_unit`): `GAS-01 / PRD-01` aligned; requires Production feed.
  - `GAS-06` **Consumption Trends (PoP / MoM)** (`unit`, `%`): Daily/monthly series + prior-period delta.
  - `GAS-07` **Abnormal Gas Consumption** (`unit`, `%`): Deviation from baseline or unexpected burner/pilot flow during shutdown **`[REQUIRES APPROVAL]`**.
  - `GAS-08` **Gas Budget vs. Actual** (`unit`, `INR`, `%`): Requires monthly gas budget table **`[REQUIRES APPROVAL]`**.

---

### Module E — Diesel / DG KPIs (`DSL-01` – `DSL-09`)

- **Shared Current Model Readiness:** **No** (UI placeholder only; requires tank/flow/run-hour/generation models).
- **Specifications:**
  - `DSL-01` **Diesel Consumption** (`L`): Direct fuel flow-meter delta (`Supply - Return` for dual-line DG meters!) or reconciled tank inventory depletion `Opening + Refills - Closing` **`[REQUIRES APPROVAL]`**.
  - `DSL-02` **Diesel Cost** (`INR`): `Diesel_Consumed_L * Approved_Fuel_Price` (FIFO or weighted average inventory price **`[REQUIRES APPROVAL]`**).
  - `DSL-03` **Diesel Stock & Days/Hours of Autonomy** (`L`, `%`, `hours`): Latest valid tank level sensor volume vs. tank capacity; `Autonomy = Usable_Stock / Burn_Rate` **`[REQUIRES APPROVAL]`** minimum reserve alert.
  - `DSL-04` **Fuel Refill Records & Reconciliation** (`L`, count): Logged receipts vs. measured tank volume step change; flag variance `> tolerance` **`[REQUIRES APPROVAL]`**.
  - `DSL-05` **DG Running Hours** (`hours`): Cumulative run-hour meter delta or integrated `DG_Running` status.
  - `DSL-06` **DG Energy Generation** (`kWh` / `kVAh`): Normalized energy from `dg_incomer` meters.
  - `DSL-07` **Specific Fuel Consumption (SFC)** (`L / kWh` or `kWh / L`): Synchronized `DG_Fuel_Consumed_L / DG_Energy_Generated_kWh` during DG run windows **`[REQUIRES APPROVAL]`**.
  - `DSL-08` **DG Efficiency & Load % Indicators** (`%`): `Avg_DG_kW / Rated_DG_kW * 100` (flags underloading `< 30%` / overload `> 85%` **`[REQUIRES APPROVAL]`**) + SFC vs. OEM curve.
  - `DSL-09` **Diesel Budget vs. Actual** (`L`, `INR`, `%`): Actual vs. approved backup-fuel budget **`[REQUIRES APPROVAL]`**.

---

### Module F — Production KPIs (`PRD-01` – `PRD-07`)

- **Domain Classification:** Operational Output & Physical Efficiency (distinct from commercial Sales).
- **Shared Current Model Readiness:** **No** (no production model, ERP/MES connector, or shift calendar exists).
- **Specifications:**
  - `PRD-01` **Total Production** (`units`/`MT`/`kg` per plant product metric): Sum of approved production entries aligned to plant reporting boundaries **`[REQUIRES APPROVAL]`**.
  - `PRD-02` / `PRD-03` / `PRD-04` **Production by Line, Shift & Product**: Grouped aggregation of `production_records` (`line_id`, `shift_id`, `product_code`); enables mix-adjusted energy benchmarking.
  - `PRD-05` **Production Trends & Operating Hours** (`units`, `hours`): Time-series output + active vs. idle line hours.
  - `PRD-06` **Utility Consumption per Unit Produced** (`kWh/unit`, `KL/unit`, `Nm³/unit`, `gas_unit/unit`): Calculated only when utility consumption and production quantity cover the **exact same time window** and `Production > 0` **`[REQUIRES APPROVAL]`**.
  - `PRD-07` **Utility Cost per Unit Produced** (`INR / unit`): `CST-01 / PRD-01` over synchronized period.

---

### Module G — Sales vs. Consumption KPIs (`SLS-01` – `SLS-05`)

- **Domain Classification:** Commercial & Financial Performance (never conflated with physical machine efficiency).
- **Shared Current Model Readiness:** **No** (requires ERP/sales feed and finance approval).
- **Specifications:**
  - `SLS-01` **Sales Quantity & Sales Value** (`units`, `INR`): Approved invoiced/dispatched sales inside reporting period **`[REQUIRES APPROVAL]`**.
  - `SLS-02` **Production vs. Sales Ratio** (`ratio`, `%`): `PRD-01 / Sales_Qty` — explains whether inventory build/draw skews sales-based utility ratios.
  - `SLS-03` **Utility Consumption vs. Production** (Physical Efficiency): Correlation / elasticity trend of physical utility use vs. physical output.
  - `SLS-04` **Utility Cost vs. Sales & Utility Cost as % of Sales** (`INR`, `%`): `Total_Utility_Cost / Net_Sales_Value * 100` **`[REQUIRES APPROVAL]`**.
  - `SLS-05` **Sales vs. Utility Cost Trends**: Monthly dual-axis financial comparison.

---

### Module H — Cost and Budget KPIs (`CST-01` – `CST-07`)

- **Shared Current Model Readiness:** **No** (requires tariff, surcharge, and monthly budget tables).
- **Specifications:**
  - `CST-01` **Total Utility Cost** (`INR`): `ELC-04 + WAT-04 + GAS-02 + DSL-02` (strictly excludes memo `AIR-12`).
  - `CST-02` **Utility-Wise Cost** (`INR`, `%`): Breakdown by purchased utility + internal memo cost for Compressed Air.
  - `CST-03` **Actual vs. Budget (Amount & % Variance)** (`INR`, `%`): `Actual - Budget` and `(Actual - Budget) / Budget * 100` **`[REQUIRES APPROVAL]`**.
  - `CST-04` **Cost per Production Unit** (`INR / unit`): `CST-01 / PRD-01`.
  - `CST-05` **Month-on-Month Cost Trend** (`INR`, `%`): Monthly cost time-series + MoM `%`.
  - `CST-06` **Forecast Month-End Cost** (`INR`): `MTD_Actual + Projected_Remaining_Cost` **`[REQUIRES APPROVAL]`** forecasting method (linear run-rate vs. fixed-demand + variable-rate model).
  - `CST-07` **Tariff Impact** (`INR`): Separates volume-driven cost change `(Actual_Qty - Prior_Qty) * Prior_Rate` from tariff-rate impact `(New_Rate - Prior_Rate) * Actual_Qty` **`[REQUIRES APPROVAL]`**.

---

### Module I — Alerts and Monitoring KPIs (`ALT-01` – `ALT-07`)

- **Shared Current Model Readiness:** **No** (no backend `alerts` / `alert_rules` / notification services exist).
- **Specifications:**
  - `ALT-01` **Open Alerts by Severity & Utility** (`count`): Counts persisted open/acknowledged alerts (`Critical`, `Warning`, `Informational`).
  - `ALT-02` **High / Abnormal Consumption Alerts** (`count`): Period/hourly consumption > baseline warning/critical threshold **`[REQUIRES APPROVAL]`**.
  - `ALT-03` **Pressure / Voltage Threshold Alerts** (`count`): Sustained out-of-band readings beyond hysteresis delay **`[REQUIRES APPROVAL]`**.
  - `ALT-04` **Offline Meter & Stale Data Alerts** (`count`): Watchdog detects silence `> offline_seconds` or `> stale_seconds` **`[REQUIRES APPROVAL]`**.
  - `ALT-05` **Budget Threshold Alerts** (`count`): MTD actual or forecast > approved budget `%` **`[REQUIRES APPROVAL]`**.
  - `ALT-06` **Leakage Indicator Alerts** (`count`): Elevated water MNF or off-shift compressed-air base flow **`[REQUIRES APPROVAL]`**.
  - `ALT-07` **Alert Acknowledgement & Closure Metrics** (`% Ack`, `MTTA`, `MTTR`): Average `(acknowledged_at - triggered_at)` and `(resolved_at - triggered_at)` over closed alerts.

---

### Module J — Data Quality and System Health KPIs (`DQL-01` – `DQL-05`)

- **Shared Current Model Readiness:** `DQL-03` & `DQL-04` are **Implementable Today** for Electricity raw measurements (`GET /api/v1/electricity/measurements`, `/meters`); `DQL-01`, `DQL-02`, `DQL-05` require registry/expected-interval config and other utility models.
- **Specifications:**
  - `DQL-01` **Data Availability %** (`%`): `Valid_Intervals / Expected_Intervals * 100` per plant/utility/meter **`[REQUIRES APPROVAL]`**.
  - `DQL-02` **Meter Communication Uptime %** (`%`): `(Expected_Cycles - Offline_Cycles) / Expected_Cycles * 100`.
  - `DQL-03` **Missing / Stale / Invalid Reading Counts** (`count`, `%`): Breakdown of non-valid `quality_status` rows + `unresolved_measurements`.
  - `DQL-04` **Last Successful Communication** (`timestamp`, silent meter count): Latest `last_communication_at` per meter.
  - `DQL-05` **Data Completeness by Utility** (`%`): Utility-level rollup summarizing trust level for all 5 utilities on Management Overview & Reports.

