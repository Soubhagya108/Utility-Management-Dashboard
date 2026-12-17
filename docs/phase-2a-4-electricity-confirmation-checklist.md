# Phase 2A.4 — Electricity Requirements & Confirmation Pack

**Project:** Industrial Utility Management IoT Dashboard  
**Document Purpose:** Business, electrical, data-quality, and security confirmation checklist required before implementing Phase 2A.4 (Electricity Master Data, Energy Aggregation, and KPI Calculations).  
**Status:** Draft for Stakeholder Review (`Pending` sign-off)  
**Target Timezone Reference:** Display/business reporting in `Asia/Kolkata` (`UTC+05:30`); backend database storage in UTC.

---

## Context & How to Use This Document

The technical foundation currently in the repository supports:
- Storing and querying individual raw electrical parameter readings (`electricity_measurements`) with timezone-aware timestamps, engineering units preserved without silent conversion, and data-quality tags (`valid`, `stale`, `missing`, `invalid`, `offline`).
- Discovering active `meter_id` values present in measurement history and viewing their latest snapshot readings (`Voltage`, `Current`, `Power Factor`) in the React dashboard.

**Why this confirmation pack is required:**  
Raw meter readings alone do not tell the software how meters relate electrically, whether energy values are running meter counters or interval totals, how multiple incomers combine, or which plant/billing rules govern Maximum Demand and KPIs. **No proposed technical rule is treated as approved until confirmed below.** Implementation of Phase 2A.4 calculation logic will remain paused until mandatory items in this pack are signed off.

> **Instructions for reviewers:** Check the applicable option `[x]` or fill in the blank response fields for each item. Do not leave assumptions unstated; if a rule varies by plant or meter, note the variation in the Remarks column or in the Meter Master Sheet.

---

## A. Meter Reading Type

> *Technical note:* A **cumulative energy register** acts like a vehicle odometer—it keeps increasing over time (for example, `10,000 kWh` -> `10,250 kWh`), so consumption over a period is the end reading minus the start reading. An **interval energy reading** reports only the energy consumed inside one fixed block of time (for example, `60 kWh` during `10:00–10:15`), so period consumption is the sum of intervals. Mixing the two directly produces large calculation errors.

### A.1 Reported Energy Measurement Mode
How do plant electricity meters report energy (`kWh` and `kVAh`)?
- [ ] **Cumulative energy register** (`kWh` / `kVAh` totalizer) on all meters
- [ ] **Interval energy consumption** (`kWh` / `kVAh` delta per fixed interval) on all meters
- [ ] **Both, depending on meter or parameter** (must be specified per meter in `docs/templates/electricity-meter-master-template.csv`)

Confirm separate `kWh` vs. `kVAh` availability:
- Do meters report `kWh` only, `kVAh` only, or both independently? ______________________________
- Should `kWh` and `kVAh` always remain separate (never converted or derived without an approved power-factor/apparent-energy rule)?  
  - [ ] Yes, keep `kWh` and `kVAh` strictly separate  
  - [ ] Other / Specify rule: ______________________________

### A.2 Meter Resets (Cumulative Registers)
What happens when a cumulative register drops (`End Reading < Start Reading`) due to a meter reset, battery/firmware reset, or meter replacement?
- [ ] Mark the affected reporting period as **Unavailable (`null`)** and flag `"Register reset detected"` for manual review
- [ ] Compute pre-reset + post-reset consumption only if a recorded replacement/offset event exists
- [ ] Other policy: ______________________________

### A.3 Meter Rollover (Cumulative Registers)
What happens if a cumulative register reaches its maximum display limit (`register_max_value`, e.g., `999999.9`) and wraps back to zero?
- [ ] Apply rollover formula `(register_max_value - start_reading) + end_reading` using each meter's confirmed `register_max_value` (only if `register_max_value` is populated in the Master Sheet)
- [ ] Treat rollover identically to a reset and flag the period **Unavailable** for manual confirmation
- [ ] Meters do not roll over within expected plant life (still require behavior on unexpected wrap: ____________)

### A.4 Missing Boundary Readings (Cumulative Registers)
If the start or end boundary register reading for an hour, day, or month is missing (`null`, `offline`, or `invalid`):
- Search tolerance window allowed around exact period boundaries (e.g., `±5 minutes`, `±15 minutes`, `None / exact only`): ______________________________
- If no valid reading exists within the tolerance window:
  - [ ] Return consumption as **Unavailable (`null`)** — never substitute `0`
  - [ ] Carry forward next available valid boundary and adjust next period (explain operational preference): ______________________________

---

## B. Interval Reading Rules

### B.1 Interval Timestamp Convention
For interval-based readings (energy deltas or demand blocks), what does the recorded `timestamp` represent?
- [ ] **Interval End** (example: timestamp `10:15` covers `10:00` to `10:15`)
- [ ] **Interval Start** (example: timestamp `10:00` covers `10:00` to `10:15`)
- [ ] Varies by gateway/meter (specify in remarks): ______________________________

### B.2 Reporting Interval Duration
What fixed interval length(s) do interval meters or gateways publish?
- [ ] `15 minutes`
- [ ] `30 minutes`
- [ ] `60 minutes`
- [ ] Other / Varies by meter (must populate `energy_interval_minutes` per meter): ______________________________

### B.3 Intervals Crossing Midnight in `Asia/Kolkata` (`UTC+05:30`)
> *Technical note:* Because India Standard Time (`Asia/Kolkata`) is offset by `+05:30` from UTC, 15-minute and 30-minute intervals align cleanly with `00:00 IST` (`18:30 UTC`). However, a 60-minute interval aligned to top-of-hour UTC (such as `18:00–19:00 UTC` = `23:30–00:30 IST`) **straddles midnight** between two calendar days.

If an interval crosses an hourly, daily (`00:00 IST`), or monthly boundary, how should the system assign its energy without double-counting between adjacent days?
- [ ] **Strict Alignment (Do Not Split):** Require intervals to align cleanly with IST boundaries; flag any straddling interval bucket as **Unavailable / Unaligned** rather than splitting energy
- [ ] **Assign 100% to Interval-End Bucket:** Place the entire interval in the day/hour where the interval ends (prevents double-counting; shifts cross-midnight energy to the ending day)
- [ ] **Assign 100% to Interval-Start Bucket:** Place the entire interval in the day/hour where the interval starts
- [ ] **Time-Proportional Split (Proration):** Split energy proportionally by minutes falling in each day/hour (assumes constant load across the interval)

### B.4 Interval Completeness & Partial Totals
- Minimum completeness threshold required to report an interval-summed total for an hour / day / month (e.g., `100%` of expected intervals required, or `>= 95%`): ______________________________
- When one or more intervals in a reporting period are missing, `invalid`, or `offline`:
  - [ ] Return **`null` ("Data Incomplete")** — do not show a partial energy number
  - [ ] Display the **partial sum** of valid intervals clearly tagged as **Partial / Incomplete** alongside completeness percentage (e.g., `92% of intervals received`)
  - [ ] Show `null` on official KPI cards, while allowing partial visibility with warning badges on detailed charts

---

## C. Plant-Level Consumption

> *Technical note:* The current database allows measurements tagged either at `scope="plant"` (pre-aggregated plant feed) or `scope="meter"` (individual meter feeds). Summing both together would count the same electricity twice.

### C.1 Plant Total Data Source & Precedence
Where should plant-level electricity consumption (`Total Energy`) come from?
- [ ] **Sum of designated Incomer Meters (`incomer_meters_sum`)** — ignore `scope="plant"` rows for totalization
- [ ] **Dedicated Plant-Scope Aggregate Feed (`plant_scope_only`)** — use only `scope="plant"` measurements
- [ ] **Plant-Scope Aggregate with Incomer Sum Fallback** — use `scope="plant"` when fresh and valid; otherwise fall back to summing incomers (never combining both in the same window)
- [ ] Differs per plant (must be configured per `plant_id`): ______________________________

### C.2 Mixed-Mode Normalization Within a Plant
If a plant has multiple incomers where some report cumulative registers and others report interval deltas:
- [ ] Approve normalizing each incomer's consumption into the reporting window (`hour` / `day` / `month`) first before summing at the plant level
- [ ] Not applicable — all plant incomers use the same mode (`cumulative_register` or `interval_delta`)
- If one incomer fails normalization (missing boundary or missing intervals), should the plant total be:
  - [ ] **Unavailable (`null`)** (strict accuracy)
  - [ ] **Partial sum** explicitly listing which incomer meter(s) are missing

### C.3 Diesel Generator (DG) Incomers vs. Grid Electricity
- Should **DG incomer** energy/demand be included in **Grid Electricity Total** or reported separately?
  - [ ] **Report separately** (Grid Total = utility main incomers only; DG Generation = DG incomers only; optionally display Combined Plant Electrical Consumption as a separate metric)
  - [ ] **Combine into a single Plant Total** (`Grid + DG`)
  - [ ] Not applicable / No DG incomer meters monitored at this stage

---

## D. Meter Hierarchy

Confirm all meter roles and parent-child rules so downstream meters are never double-counted into plant totals:

| Meter Role | Intended Meaning | Allowed Parent Role | Can Contribute to Plant Total (`include_in_plant_total`)? | Stakeholder Confirmation |
|---|---|---|---|---|
| `incomer` | Main grid utility incoming feeder meter(s) | None (Root level) | [ ] Yes  [ ] Specify condition: ______ | [ ] Confirmed |
| `dg_incomer` | Diesel Generator main incomer meter(s) | None (or DG Bus) | [ ] No (separate DG metric)  [ ] Yes | [ ] Confirmed |
| `sub_feeder` | Distribution panel / transformer / area feeder downstream of an incomer | `incomer`, `dg_incomer`, or parent `sub_feeder` | [ ] **No (Must remain `FALSE` to prevent double-counting)** | [ ] Confirmed |
| `equipment` | Machine / chiller / compressor / line-level sub-meter | `incomer`, `dg_incomer`, `sub_feeder`, or parent `equipment` | [ ] **No (Must remain `FALSE` to prevent double-counting)** | [ ] Confirmed |

Additional hierarchy confirmations:
- Are there **parallel incomers** feeding a shared bus, **main + standby/backup incomers**, or **bus-coupler switches**? Explain how active incomers should be summed: ______________________________
- Must a sub-feeder's readings ever be used as a fallback if its parent incomer is offline?  
  - [ ] No — never estimate missing incomer energy from sub-feeders  
  - [ ] Other policy (requires explicit engineering rule): ______________________________
- Are there non-subtractive / virtual meters in the plant? If yes, list how they are handled: ______________________________

---

## E. Electrical KPIs

Each KPI below currently uses placeholder/mock behavior on the dashboard or remains unconfirmed. **No formula is assumed approved.** Please supply the required decisions for each KPI:

### E.1 Total Electricity Consumption
- **What is needed to approve:** Confirmed reading mode(s) (Section A), plant-total precedence (Section C), Grid vs. DG separation (Section C.3), and partial/missing rules (Section B.4).
- **Primary displayed unit:** `[ ] kWh`   `[ ] kVAh`   `[ ] User toggle (kWh and kVAh kept strictly separate)`
- **Stakeholder notes / formula sign-off:** ______________________________

### E.2 Current Power Demand
- **What is needed to approve:** Parameter (`active_power` in `kW` vs. `apparent_power` in `kVA`), whether "Current Power Demand" is latest instantaneous power or latest completed demand-window reading, freshness cutoff, and multi-incomer timestamp synchronization tolerance.
- **Parameter & unit:** `[ ] Active Power (kW)`   `[ ] Apparent Power (kVA)`   `[ ] Other: ______`
- **Maximum reading age (`power_freshness_seconds`)** before a reading is considered `stale` (not live): __________ seconds/minutes
- **Maximum time difference (`max_incomer_skew_seconds`)** allowed across multiple incomers being summed together: __________ seconds
- **When one incomer is stale/offline or skew exceeds limit:**
  - [ ] Show **Unavailable (`null`)** and indicate which incomer is offline/stale
  - [ ] Show **Partial** sum with explicit missing-incomer warning

### E.3 Maximum Demand
- *Completed via Section F below.*

### E.4 Average Voltage
- **What is needed to approve:** Measurement type (Line-to-Line $V_{RY}, V_{YB}, V_{BR}$ vs. Line-to-Neutral $V_{RN}, V_{YN}, V_{BN}$ vs. meter-computed `voltage_avg`), which meters/voltage class are averaged (cannot average `11 kV` HT incomers with `415 V` LT feeders), and handling when one phase is missing/offline.
- **Confirmed voltage basis:** `[ ] Line-to-Line (V)`   `[ ] Line-to-Neutral (V)`   `[ ] Pre-computed meter parameter`   `[ ] Defer KPI`
- **Meter scope included in KPI:** `[ ] Selected primary incomer only`   `[ ] Same-voltage-tier incomers`   `[ ] Specific meter(s): ______`
- **Missing-phase rule:** `[ ] Require all 3 phases`   `[ ] Average available valid phases with warning`
- **Stakeholder formula notes:** ______________________________

### E.5 Average Current
- **What is needed to approve:** Clarify whether the plant KPI card represents **total incomer load current** (sum of incomers on the same voltage tier) or **3-phase average current** of a primary incomer, voltage-tier scope, and missing-phase handling.
- **Confirmed meaning & formula:** `[ ] 3-phase average of primary incomer`   `[ ] Sum of same-tier incomers' phase averages`   `[ ] Defer KPI`   `[ ] Other: ______`
- **Meter scope / voltage tier:** ______________________________
- **Missing-phase rule:** ______________________________

### E.6 Power Factor
- **What is needed to approve:** Preferred physical aggregation method over a reporting period (`Today` / `Week` / `Month`), meter scope, and sign convention (0–1 unsigned vs. signed lagging/leading).
- **Preferred aggregation method:**
  - [ ] **Energy-weighted Power Factor** ($\text{kWh} / \text{kVAh}$ over the reporting period — requires valid `kWh` and `kVAh`)
  - [ ] **Power-weighted mean** ($\sum (\text{PF}_i \times \text{kW}_i) / \sum \text{kW}_i$)
  - [ ] **Latest valid snapshot** from primary/utility billing incomer
  - [ ] **Arithmetic mean** of valid snapshot readings (note: physically imprecise under fluctuating loads)
  - [ ] **Defer KPI** until billing/meter setup is confirmed
- **Sign/range convention:** `[ ] 0.00 to 1.00 unsigned`   `[ ] Signed (-1 to +1)`   `[ ] Lagging/leading separate flag`

---

## F. Maximum Demand

Confirm all utility-billing and demand-monitoring parameters:

- **Maximum Demand Parameter & Unit:**
  - [ ] Apparent Demand (`kVA`)
  - [ ] Active Demand (`kW`)
  - [ ] Both tracked separately
- **Demand Integration Interval:**
  - [ ] `15-minute` block window
  - [ ] `30-minute` block window
  - [ ] Sliding / rolling window (specify window & step): ______________________________
  - [ ] Provided directly by utility billing meter's internal Maximum Demand (`MD`) register
- **Multi-Incomer Plant Demand Method:**
  - [ ] **Coincident demand** across main incomers (align intervals by timestamp, sum incomer demand per interval, then take period maximum)
  - [ ] **Single utility billing meter** (specify meter role/ID rule): ______________________________
  - [ ] **Non-coincident sum** (not standard for billing — confirm only if specifically required)
- **Billing Cycle & Reset Boundary:**
  - Calendar month (`1st` of month, `00:00 Asia/Kolkata`) or custom utility billing day?  
    - [ ] Calendar month (Day `1`)  
    - [ ] Custom billing start day of month: Day ______ at ______ time (`Asia/Kolkata`)
- **Contract Demand & Thresholds (per plant):**
  - Will Contract Demand values and `%` warning/critical thresholds be supplied per plant?  
    - [ ] Yes (values attached / entered per plant)  
    - [ ] No — leave Contract Demand `"Not configured"` initially

| Plant Name / ID | Approved Contract Demand Value | Unit (`kVA` / `kW`) | Warning Threshold (`%`) | Critical Threshold (`%`) | Effective Date |
|---|---|---|---|---|---|
| | | | | | |
| | | | | | |

---

## G. Data Quality and Duplicates

### G.1 Duplicate Reading Handling (Interval & Cumulative Measurements)
If the edge gateway or Node-RED sends more than one row with the same `(meter_id, parameter, timestamp)`:
- [ ] **Reject duplicates at ingestion (`409 Conflict`)** — enforce strict interval uniqueness so retries never create duplicate rows
- [ ] **Keep latest identical reading & flag anomalies** — deduplicate identical retries, emit a duplicate-warning counter, and **quarantine conflicting numeric values** at the same timestamp as `ambiguous_duplicate` (requiring manual review rather than guessing)
- [ ] **Allow explicit administrative correction/revision** via a dedicated revision/overwrite workflow (specify audit requirement): ______________________________

### G.2 Stale Reading Policy
- After how many seconds/minutes without fresh communication should a meter reading be considered **stale**?  
  - Live power/voltage/current telemetry threshold: __________ seconds/minutes  
  - Energy interval telemetry threshold: __________ minutes/hours
- When a reading carries `quality_status = "stale"`:
  - [ ] Show on trend charts with a `stale` visual indicator, **exclude** from official KPI/energy totals
  - [ ] Include in totals only with an explicit `"Includes stale data"` warning
  - [ ] Exclude from both charts and totals

### G.3 Offline Meter Policy
- After what duration of missed communication does a meter transition to **`offline`**? ______________________________
- Should the backend automatically run a communication watchdog to detect silent/offline meters, or does the edge gateway (e.g., Node-RED) report `quality_status = "offline"` rows?  
  - [ ] Gateway reports `offline` status  
  - [ ] Backend watchdog expected (specify polling expectation)  
  - [ ] Both
- Impact on plant aggregation when an incomer is `offline`:
  - [ ] Mark plant KPI/total for that period **Unavailable (`null`)** and raise offline notice
  - [ ] Show partial total with missing-meter warning

### G.4 Invalid Reading Policy
- Validation bounds per parameter (e.g., negative `kWh` deltas, `PF > 1.0`, out-of-range voltage/frequency): ______________________________
- When a reading is flagged `invalid`:
  - [ ] Exclude from all calculations and chart lines (show gap); never coerce to `0`
  - [ ] Retain quarantined row in database with `quality_status = "invalid"` for audit/diagnostics

### G.5 Partial Totals Policy
- Summary confirmation: Under any partial condition (missing intervals in a day/month, or one incomer offline in a multi-incomer plant), is displaying a **flagged partial total** acceptable anywhere on the dashboard?
  - [ ] **No (Strict):** Always display `Unavailable / Incomplete` (`null`) until data is complete
  - [ ] **Yes, with mandatory visual warning** (partial badge + completeness `%` + excluded meter list)
  - [ ] Strict (`null`) on KPI summary cards & reports; flagged partial allowed only on analytical charts

---

## H. Security

> *Current baseline in repository:* The frontend login screen (`LoginPage.jsx`) provides client-side input format validation and a `"Preview dashboard"` bypass button (`"Authentication is not connected yet."`). The backend API routes (`/api/v1/*`) currently have no user authentication, session tokens, or role-based access control (RBAC).

Confirm the security requirements before introducing Master-Data Write APIs (registering/updating/deactivating meters, updating plant configurations, approving baselines):

### H.1 Development-Only Write Access
- During local single-developer/isolated testing (`utility_dashboard_test`), how should administrative Master-Data Write APIs be protected before full login/RBAC is built?
  - [ ] Guard admin write endpoints behind an explicit environment-configured admin API key / dev-only toggle (disabled by default in non-dev environments)
  - [ ] Defer implementing administrative write HTTP endpoints until user authentication & RBAC are implemented (manage initial seed data via reviewed migration/scripts only)

### H.2 Admin and User Roles
Confirm planned application roles for shared/production environments:
- [ ] **Viewer** — Read-only access to dashboards, trends, and non-sensitive reports
- [ ] **Operator** — Read access + operational alert acknowledgement/resolution (once Alerts backend is built)
- [ ] **Engineering / Plant Admin** — Register/update/deactivate meters, update plant configs, create/approve baselines & contract demand
- [ ] **Super Admin** — User/role management and global system configuration
- Additional plant-level scoping required (e.g., user restricted to assigned `plant_id`)? `[ ] Yes`  `[ ] No`  `[ ] Later phase`

### H.3 Gateway Authentication (Edge / Node-RED Ingestion)
- How should edge gateways (`POST /api/v1/electricity/measurements`) authenticate separately from human dashboard users?
  - [ ] Dedicated per-gateway API Key / Service Token (scoped strictly to measurement ingestion — cannot read/modify user or plant admin settings)
  - [ ] Mutual TLS (mTLS) / VPN / Private OT-IT DMZ network isolation + service token
  - [ ] To be finalized during Phase 4 Industrial IoT architecture review

### H.4 Authorization Gate for Shared / Staging / Production Deployment
- Confirm policy: **No shared, staging, or production deployment may expose unauthenticated write endpoints or unauthenticated dashboard access.**
  - [ ] **Confirmed — Real backend authentication & RBAC is mandatory before shared/staging/production deployment**

---

## How to Fill the Electricity Meter Master Template

Companion CSV template: [`docs/templates/electricity-meter-master-template.csv`](templates/electricity-meter-master-template.csv)

The electrical/maintenance team should populate **one row per physical or virtual electricity meter** intended for monitoring (do not include fictional or demo meters). Keep IDs stable—display names can change later, but `plant_id` and `meter_id` become permanent database identifiers.

| Column | Required? | Allowed Values / Format | Guidance for Electrical Team |
|---|---|---|---|
| `plant_id` | Yes | Stable uppercase/lowercase slug (e.g., internal plant code; no spaces) | Official plant identifier used across backend & gateways. Do not use informal display names if a plant code exists. |
| `plant_name` | Yes | Plain text | Human-readable plant name shown in dashboard dropdowns. |
| `meter_id` | Yes | Unique stable ID (no spaces; match gateway tag if possible) | Unique meter code across the system. |
| `meter_name` | Yes | Plain text | Clear operational name (e.g., `Main HT Incomer 1`, `Compressor Panel Feeder`). |
| `area_name` | Recommended | Plain text | Plant zone/building/utility room (e.g., `Main Substation`, `Utility Block`, `Line 2`). |
| `feeder_name` | Recommended | Plain text | Switchboard/feeder label matching single-line diagram (SLD). |
| `meter_role` | Yes | `incomer`, `dg_incomer`, `sub_feeder`, `equipment` | Defines electrical level for double-counting prevention. |
| `parent_meter_id` | Conditional | Existing `meter_id` in same plant, or blank | Leave **blank** for `incomer` / `dg_incomer`. Enter upstream feeder/incomer `meter_id` for `sub_feeder` / `equipment`. |
| `include_in_plant_total` | Yes | `true` or `false` | Set `true` **only** for active billing/main incomers counted in plant totals. **Must be `false` for all `sub_feeder` and `equipment` meters.** |
| `energy_reading_mode` | Yes | `cumulative_register`, `interval_delta`, `none` | How this meter reports `kWh`/`kVAh`. Use `none` only for V/A/PF-only meters with no energy channel. |
| `energy_interval_minutes` | Conditional | Positive integer (e.g., `15`, `30`, `60`) or blank | **Required** if `energy_reading_mode = interval_delta`; leave blank for `cumulative_register` or `none`. |
| `register_max_value` | Conditional | Positive number or blank | Maximum register value before meter counter rollover (for `cumulative_register` meters, if known). |
| `voltage_level_kv` | Recommended | Positive decimal (e.g., `11`, `33`, `0.415`) | Nominal line voltage in `kV` (prevents averaging HT and LT meters together). |
| `unit` | Yes | Primary energy unit (`kWh`, `kVAh`, or comma-separated supported energy units) | Confirm exact engineering unit(s) configured in the meter. |
| `communication_protocol` | Recommended | e.g., `Modbus TCP`, `Modbus RTU (RS-485)`, `Pulse`, `Unknown` | Field protocol used by the meter/gateway. |
| `communication_address` | Optional | IP/Port, Modbus Slave ID, or gateway tag reference | Reference needed later for Phase 4 Node-RED/gateway commissioning. |
| `is_active` | Yes | `true` or `false` | `true` for active meters in service; `false` for decommissioned/spare meters. |
| `remarks` | Optional | Plain text | Note CT/PT ratios, standby/backup status, shared bus conditions, or missing parameters. |

---

## Decision and Approval Register

All items start with Status = **`Pending`**. Do not populate individual names or dates until formally reviewed and approved.

| Decision ID | Topic | Confirmation Required | Responsible Department/Role | Status | Approved By | Approval Date | Remarks |
|---|---|---|---|---|---|---|---|
| `DEC-2A4-01` | Meter Reading Type | Confirm `cumulative_register` vs. `interval_delta` mode per meter and `kWh`/`kVAh` availability (Sec. A.1) | Electrical / Maintenance | `Pending` | | | |
| `DEC-2A4-02` | Reset & Rollover Policy | Confirm handling of cumulative register resets, rollovers (`register_max_value`), and missing boundaries (Sec. A.2–A.4) | Electrical / Maintenance & Energy Management | `Pending` | | | |
| `DEC-2A4-03` | Interval Timestamp & Boundaries | Confirm interval start vs. end timestamp, interval length, and `Asia/Kolkata` midnight-straddling rule (Sec. B.1–B.3) | Electrical / Maintenance & IT | `Pending` | | | |
| `DEC-2A4-04` | Interval Completeness & Partial Rule | Confirm acceptable completeness `%` and `null` vs. flagged partial consumption display (Sec. B.4, G.5) | Plant Operations & Energy Management | `Pending` | | | |
| `DEC-2A4-05` | Plant Total Precedence & Mixed Mode | Confirm `incomer_meters_sum` vs. `plant_scope_only` vs. fallback, and mixed-mode plant normalization rules (Sec. C.1–C.2) | Electrical / Maintenance & Energy Management | `Pending` | | | |
| `DEC-2A4-06` | Grid vs. DG Reporting | Confirm whether DG incomers are reported separately or combined into total electricity (Sec. C.3) | Plant Operations & Energy Management | `Pending` | | | |
| `DEC-2A4-07` | Meter Hierarchy & Master Sheet | Confirm roles (`incomer`, `dg_incomer`, `sub_feeder`, `equipment`), parent links, and submit filled CSV master sheet (Sec. D & Template) | Electrical / Maintenance & Plant Operations | `Pending` | | | |
| `DEC-2A4-08` | Total Consumption & Current Demand | Confirm Total Consumption unit (`kWh`/`kVAh`) and Current Demand (`kW`/`kVA`, freshness cutoff, incomer skew, partial rule) (Sec. E.1–E.2) | Electrical / Maintenance & Plant Operations | `Pending` | | | |
| `DEC-2A4-09` | Maximum Demand & Contract Demand | Confirm `kVA`/`kW` basis, 15/30-min interval, coincident vs. billing meter, billing cycle start day, and contract demand limits (Sec. F) | Electrical / Maintenance & Energy Management | `Pending` | | | |
| `DEC-2A4-10` | Voltage, Current & PF Formulas | Confirm or defer aggregation formulas for Average Voltage, Average Current, and Power Factor (Sec. E.4–E.6) | Electrical / Maintenance | `Pending` | | | |
| `DEC-2A4-11` | Data Quality & Duplicates Policy | Confirm duplicate timestamp policy (`409` vs. dedup + quarantine), `stale` cutoff/exclusion, `offline` threshold, and invalid bounds (Sec. G.1–G.4) | Electrical / Maintenance & IT | `Pending` | | | |
| `DEC-2A4-12` | Security & Authorization Boundary | Confirm dev-only write guard vs. deferred writes, RBAC roles, gateway ingestion auth, and staging/prod auth gate (Sec. H.1–H.4) | IT / Security & Plant Operations | `Pending` | | | |

---

## Implementation Readiness Gate (Conditions to Begin Phase 2A.4 Coding)

Phase 2A.4 backend implementation (**master-data tables, meter registry APIs, energy aggregation, and KPI endpoints**) **must not start** until the gate checks below are satisfied.

### Gate Verification Checklist

1. [ ] **Required electrical rules confirmed:** Reading mode (`cumulative_register` vs. `interval_delta`), reset/rollover policy, and `kWh` vs. `kVAh` separation (`DEC-2A4-01`, `DEC-2A4-02`).
2. [ ] **Initial plant and meter master data available:** Confirmed `plant_id` / `plant_name` list and a reviewed, populated copy of `electricity-meter-master-template.csv` for target rollout plant(s) (`DEC-2A4-07`).
3. [ ] **Meter hierarchy reviewed:** All `incomer`, `dg_incomer`, `sub_feeder`, and `equipment` roles, `parent_meter_id` links, and `include_in_plant_total` flags verified to avoid double-counting (`DEC-2A4-05`, `DEC-2A4-06`, `DEC-2A4-07`).
4. [ ] **Consumption calculation rules approved:** Interval timestamp anchor (`start` vs. `end`), `Asia/Kolkata` boundary/straddling policy, and completeness/`null`-vs-partial rules approved (`DEC-2A4-03`, `DEC-2A4-04`).
5. [ ] **KPI and maximum-demand rules decided (approved or explicitly deferred):** Decisions recorded for Current Power Demand, Maximum Demand, Voltage, Current, and Power Factor (`DEC-2A4-08`, `DEC-2A4-09`, `DEC-2A4-10`).
6. [ ] **Data-quality policies documented:** Duplicate interval handling, `stale` / `offline` thresholds, and invalid reading handling signed off (`DEC-2A4-11`).
7. [ ] **Security requirements agreed:** Administrative write protection for dev vs. staging/production and gateway ingestion auth boundary confirmed (`DEC-2A4-12`).

### Mandatory Blocking Decisions vs. Deferrable Decisions

| Classification | Decision IDs | Impact |
|---|---|---|
| **Mandatory Before Coding Phase 2A.4** *(Cannot safely implement Meter Registry or Energy Aggregation without these)* | `DEC-2A4-01`, `DEC-2A4-02`, `DEC-2A4-03`, `DEC-2A4-04`, `DEC-2A4-05`, `DEC-2A4-06`, `DEC-2A4-07`, `DEC-2A4-08` (Current Demand), `DEC-2A4-11`, `DEC-2A4-12` | Blocks Migration `0003`, Meter Registry API, `/plants`, `/consumption`, `/consumption/feeders`, and plant `Total Energy` / `Current Demand` KPIs. |
| **Can Remain Deferred Initially** *(Affected endpoints/KPIs stay explicitly `null` with `status: "unconfirmed_rule"` or `"not_configured"`)* | `DEC-2A4-09` (if contract demand / utility billing MD details are pending), `DEC-2A4-10` (plant-level Average Voltage, Average Current, Power Factor aggregation), plus Energy Baselines & Tariff Cost rules | Single-meter Voltage/Current/PF trends and `/latest` snapshots continue working; aggregated MD/PF/Voltage/Current KPI cards remain visibly `"Awaiting rule confirmation"` / `"Not configured"` until signed off. |
