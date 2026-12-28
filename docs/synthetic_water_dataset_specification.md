# Stage S1 — Synthetic Water Dataset Specification

**Status:** Specification Only (Stage S1 — Pending Review & Approval)  
**Prerequisite Reference:** [water_management_implementation_plan.md](./water_management_implementation_plan.md)  
**System Baseline:** Branch `feat/plant2011-current-integration` @ `fcf570349d04ae948b6aa50cd0782cfc194a1ea3` | Alembic `0006_telemetry_persistence`

> [!IMPORTANT]
> **STRICT SYNTHETIC & NON-PRODUCTION NOTICE**
> - All meters, measurements, hierarchy relationships, totalizer offsets, and quality scenarios defined in this document are **100% synthetic simulation assumptions** created solely for development and testing.
> - They do **NOT** represent the company's actual plant SLD, meter inventory, pulse factors, SCADA/InfluxDB tags, or engineering specifications.
> - **No dataset files, database records, PostgreSQL meter registrations, ingestion jobs, or application code changes** are performed in Stage S1.

---

## 1. Compatibility Inspection of Existing Telemetry Architecture

Inspection of the existing Plant 2011 Electricity dataset, `CsvTelemetryReplayAdapter`, ingestion pipeline, and cumulative-register engine establishes the exact contract that the synthetic Water dataset must follow:

1. **Existing Plant 2011 CSV & Manifest Format:**
   - Located at `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`:
     - Manifest (`*.json`, 1,349 bytes): `plant_id`, `bucket` (`"NMPL_COMPLEX_EMS"`), `measurement` (`"ENERGY_DATA/2011"`), `aggregation`, `start_utc_inclusive`, `end_utc_exclusive`, `row_count`, `meter_count`, `fields`, `csv_columns`.
     - CSV (`*.csv`, 3,913,388 bytes): 7 required columns (`REQUIRED_CSV_COLUMNS` in `backend/app/services/telemetry_csv_replay.py`):
       `time_utc,measurement,meter_id,meter_name,field,value,other_tags_json`.
   - Observed populated rows use UTC `Z` timestamps (`2026-12-20T08:00:00Z`), finite decimal strings (`148.766`), and valid JSON objects in `other_tags_json`.
2. **CSV Replay Adapter Contract (`CsvTelemetryReplayAdapter`):**
   - Streams rows incrementally, enforces the 7 required headers, parses `time_utc` via `datetime.fromisoformat(...)` to aware UTC, parses `value` cleanly into finite `Decimal` (preserving `0`, negative numbers, empty strings `""` as `None`, and raw non-numeric / `NaN` / `Inf` strings for pipeline error classification), and parses `other_tags_json` as `dict[str, str]`.
   - Detects duplicate CSV observations across `(ts_utc, measurement, csv_meter_id, csv_meter_name, field_name, canonical_other_tags)` regardless of mapping status.
   - Enforces 1:1 `meter_id` ↔ `meter_name` identity consistency against `expected_meter_names`.
3. **Normalization & Cumulative-Register Engine Compatibility:**
   - Active PostgreSQL `measurement_parameters` (`utility_type='water'`) already define:
     - `water_flow_rate` (`default_unit_code='KL/hr'`, `value_semantics='instantaneous'`, `min_valid_value=0`, `max_valid_value=NULL`)
     - `total_volume` (`default_unit_code='KL'`, `value_semantics='cumulative_register'`, `min_valid_value=0`, `max_valid_value=NULL`)
   - `telemetry_normalization.py` flags values `< min_valid_value` (`BELOW_MIN_VALID_VALUE`, `quality_status='invalid'`). Because `max_valid_value` is `NULL` on `water_flow_rate`, **positive flow spikes remain `valid` unless bounded or checked separately**.
   - `cumulative_register.py` rejects conflicted/non-KPI-usable/invalid/missing points as cumulative baselines, marks long-gap intervals (`gap_seconds > max_gap_seconds`) as `gap_computed` without interpolating across missing periods, computes `0` delta as `computed` (`ZERO_INCREMENT`), and under `reset_policy='flag_unavailable'` emits `unresolved` (`NEGATIVE_DELTA_UNRESOLVED`, `consumption_delta=NULL`) whenever a register drops without an authorized `MeterResetEvent`.

---

## 2. Proposed Simulation Scope & Baseline Parameters

| Property | Proposed Simulation Value (Assumption) |
|---|---|
| Synthetic Plant Scope Identifier | `SIM-PLANT-WATER-01` (explicit synthetic label; isolated from real Plant `2011`) |
| Synthetic Telemetry Source Identifier | `SRC-SYNTHETIC-WATER-SIM` |
| Synthetic Influx Measurement / Bucket | `measurement = "SYNTHETIC_WATER_DATA/SIM"`, `bucket = "SYNTHETIC_WATER_SIM"` |
| Reporting Timezone Convention | Stored in UTC (`...Z`); modeled against `Asia/Kolkata` (`UTC+05:30`) plant shifts |
| Simulation Window (30 full IST days) | `2026-11-24T18:30:00Z` (inclusive) to `2026-12-24T18:30:00Z` (exclusive) — aligns on `:00/:15/:30/:45` in both UTC and `Asia/Kolkata` |
| Sampling Cadence | **15 minutes** (`900` seconds; `96` samples/day × `30` days = **`2,880` timestamps/meter/parameter**) |
| Clean Baseline Row Count | `6` meters × `2` parameters × `2,880` timestamps = **`34,560` rows** in `water_telemetry.csv` |
| Primary Parameters & Units | 1. `water_flow_rate` (source field: `WaterFlowRate`, unit: `KL/hr`, `instantaneous`)<br>2. `total_volume` (source field: `TotalVolume`, unit: `KL`, `cumulative_register`) |

---

## 3. Simulated Meter Inventory & Anti-Double-Counting Rules

All six meters carry `SIM-WTR-` prefixes and `utility_type = "water"`. Metadata aligns with existing `Meter` model constraints (`scope_type`, `meter_role`, `parent_meter_id`, `include_in_plant_total`).

| Meter ID | Meter Name | Classification | `scope_type` | `meter_role` (Synthetic) | `parent_meter_id` | `include_in_plant_total` (Fresh Intake) | Boundary & Physical Meaning |
|---|---|---|---|---|---|---|---|
| `SIM-WTR-M01` | `Sim_Municipal_Fresh_Intake` | Source (Fresh Intake) | `plant` | `fresh_incomer` | `null` | `true` | Municipal utility fresh-water supply entering plant storage/header |
| `SIM-WTR-M02` | `Sim_Borewell_Fresh_Intake` | Source (Fresh Intake) | `plant` | `fresh_incomer` | `null` | `true` | Captive borewell fresh-water supply entering plant storage/header |
| `SIM-WTR-M03` | `Sim_Process_Water_Consumer` | Consumer (End Use) | `area` | `area_consumer` | `null` *(downstream of merged M01+M02 fresh header)* | `false` | Fresh water consumed by manufacturing/process washing lines |
| `SIM-WTR-M04` | `Sim_Cooling_Tower_Makeup` | Consumer (End Use, Blended Header) | `area` | `area_consumer` | `null` *(receives fresh top-up + reused M06)* | `false` | **Total** cooling-tower makeup water (Fresh top-up + Reused ETP water `M06`) |
| `SIM-WTR-M05` | `Sim_Other_Utility_Consumer` | Consumer (End Use) | `area` | `area_consumer` | `null` *(downstream of merged M01+M02 fresh header)* | `false` | Domestic, sanitation, boiler feed makeup, and general plant utilities (fresh-fed) |
| `SIM-WTR-M06` | `Sim_ETP_Treated_Reuse_Supply` | Reused Supply Sub-Stream | `area` | `sub_feeder` | `SIM-WTR-M04` | `false` | ETP-treated reclaimed water pumped specifically into the cooling-tower makeup header (`M04`) |

### 3.1 Explicit Identification of Overlapping Parent and Sub-Meter Readings
1. **Tier 1 (Intake) vs. Tier 2 (Downstream Consumers) Overlap:**
   - `SIM-WTR-M01` + `SIM-WTR-M02` meter fresh water **entering** the plant.
   - `SIM-WTR-M03`, `SIM-WTR-M05`, and the fresh-makeup fraction of `SIM-WTR-M04` (`M04 - M06`) meter the **same fresh water downstream**.
   - **Why `parent_meter_id` is `null` on `M03`/`M04`/`M05`:** A single-valued `parent_meter_id` FK cannot reference two merging source incomers (`M01` and `M02`); nonetheless, `M03`, `M04` (fresh portion), and `M05` physically overlap with `M01 + M02`.
2. **Parent vs. Child Overlap Between `SIM-WTR-M04` and `SIM-WTR-M06`:**
   - `SIM-WTR-M06` (`Sim_ETP_Treated_Reuse_Supply`) discharges directly into the cooling-tower makeup header metered at `SIM-WTR-M04`.
   - Therefore, **`M06` is a strict sub-component included inside `M04`**, with `parent_meter_id = "SIM-WTR-M04"` and `M04 >= M06` at every valid interval.
   - Fresh-water makeup to the cooling tower is derived, not directly metered: $Q_{\text{CT,fresh}} = Q_{\text{M04}} - Q_{\text{M06}}$.

### 3.2 Mandatory Anti-Double-Counting Water Balance Rules & Terminology
Use these exact definitions across all balance equations, validation checks, and downstream KPIs:
- **External Fresh-Water Intake** $= \text{M01} + \text{M02}$ (municipal + borewell fresh water entering from outside the plant boundary; sum only meters with `include_in_plant_total = true`). **Internally reused water (`M06`) must never be classified as external fresh-water intake.**
- **Internal Reused-Water Supply** $= \text{M06}$ (ETP-treated water recirculated inside the plant boundary into cooling makeup).
- **Gross Cooling Makeup** $= \text{M04}$ (total cooling-tower makeup water combining fresh top-up and internal ETP reuse).
- **Fresh Cooling Makeup (Derived)** $= \text{M04} - \text{M06}$ (external fresh-water portion feeding the cooling tower; never directly metered).
- **Total End-Use Consumption (Gross)** $= \text{M03} + \text{M04} + \text{M05}$ (**must exclude `M06`** because `M06` is already measured inside `M04`, and must never add `M01 + M02`).
- **Retained Reused-Water Share KPIs (with explicit denominators):**
  - **Cooling-Tower Reused-Water Fraction** $= \dfrac{\text{M06}}{\text{M04}}$ (denominator is **Gross Cooling Makeup (`M04`)**; measures the fraction of cooling-tower makeup met by internal ETP reuse).
  - **Plant Reuse Share of Gross Water Supply** $= \dfrac{\text{M06}}{\text{M01} + \text{M02} + \text{M06}}$ (denominator $\text{M01} + \text{M02} + \text{M06}$ is **Gross Water Supply Input** = External Fresh-Water Intake + Internal Reused-Water Supply; measures reclaimed circulation relative to total water supplied to plant consumers, without misclassifying `M06` as external fresh intake).
- **Fresh-Water Mass Balance Closure Check:**
  $$(V_{\text{M01}} + V_{\text{M02}}) - \bigl(V_{\text{M03}} + (V_{\text{M04}} - V_{\text{M06}}) + V_{\text{M05}}\bigr) = V_{\text{unmetered\_loss}} \ge 0$$
- **Strict Prohibition:** Never compute `M01 + M02 + M03 + M04 + M05 + M06`. In database registration (`Meter`), `M03..M06` must keep `include_in_plant_total = false`, enforced by `_DISALLOWED_PLANT_TOTAL_ROLES` and hierarchy exclusivity rules.

---

## 4. Conceptual Water-Flow Hierarchy (Synthetic Model)

```text
[SYNTHETIC TOPOLOGY ONLY — NOT ACTUAL PLANT SLD]

  (Fresh Intake: include_in_plant_total = true)
  +------------------------------+      +------------------------------+
  | SIM-WTR-M01                  |      | SIM-WTR-M02                  |
  | Sim_Municipal_Fresh_Intake   |      | Sim_Borewell_Fresh_Intake    |
  +--------------+---------------+      +---------------+--------------+
                 |                                      |
                 +------------------+-------------------+
                                    |
                                    v
                   (Conceptual Fresh Distribution Header)
                      +-------------+-------------+--------------------+
                      |                           |                    |
                      v                           v                    v
        +-------------+-----------+   +-----------+----------+   +-----+------------------------+
        | SIM-WTR-M03             |   | SIM-WTR-M05          |   | Fresh Top-up Leg             |
        | Sim_Process_Water_      |   | Sim_Other_Utility_   |   | (Unmetered = M04 - M06)      |
        | Consumer                |   | Consumer             |   +-----+------------------------+
        +-------------+-----------+   +-----------+----------+         |
                      |                           |                    v
                      +-------------+-------------+      +-------------+--------------+
                                    |                    | SIM-WTR-M04 (Parent)       |
                                    |                    | Sim_Cooling_Tower_Makeup   |
                                    v                    +-------------+--------------+
                        (Wastewater / ETP Return)                      ^
                                    |                                  | feeds into M04
                                    v                    +-------------+--------------+
                        [Synthetic ETP Treatment] -----> | SIM-WTR-M06 (Child)        |
                                                         | Sim_ETP_Treated_Reuse_Supply
                                                         | (parent_meter_id: M04)     |
                                                         +----------------------------+
```

---

## 5. Data-Generation Model & Mathematical Consistency

### 5.1 Time Grid & Deterministic Seeding
- Timestamp grid: $t_k = t_0 + k \cdot 900\text{ s}$ for $k \in \{0, 1, \dots, 2879\}$ where $t_0 = \text{2026-11-24T18:30:00Z}$ (`2026-11-25T00:00:00+05:30`), $\Delta t = 0.25\text{ hr}$.
- Fixed PRNG seed (e.g., `seed = 20261125`) ensures byte-reproducible regeneration across runs.
- Values are quantized cleanly (`ROUND_HALF_UP`) to `3` decimal places for `water_flow_rate` (`KL/hr`) and `3` decimal places for `total_volume` (`KL`) — comfortably inside `Numeric(24, 8)`.

### 5.2 Operating, Weekly, & Shutdown Flow Patterns (Consumer-Driven)
To guarantee physical mass balance, **consumers and reuse are generated first**, and **fresh intakes (`M01`, `M02`) reconcile total fresh demand plus small unmetered distribution losses**:

1. **Operating Hours (`Asia/Kolkata` local time $h \in [0, 24)$):**
   - **Active production shifts (`06:00 <= h < 22:00` IST):** Process (`M03`, baseline ~`14.0 KL/hr`), Cooling Tower (`M04`, baseline ~`11.5 KL/hr`), Other Utility (`M05`, baseline ~`4.2 KL/hr`), and ETP Reuse (`M06`, supplying ~55–65% of `M04`, e.g., ~`7.0 KL/hr`, strictly clamped so $Q_{\text{M06}}(t_k) \le 0.80 \cdot Q_{\text{M04}}(t_k)$).
   - **Night / non-operating hours (`22:00 <= h < 06:00` IST):** Process drops to minimal purge/idle (~`1.5 KL/hr`), Cooling Tower drops to low night cooling load (~`3.8 KL/hr`) with proportional ETP reuse (~`2.0 KL/hr`), Other Utility drops to domestic/baseline (~`1.2 KL/hr`).
2. **Daily & Weekly Variation:**
   - Mild weekday profile factor (higher cooling demand midday `11:00–17:00 IST`).
   - **Sunday reduced operation** (every Sunday in IST): production lines off (`M03` idle ~`0.4 KL/hr`), reduced cooling/utility/reuse demand.
3. **Planned Plant Zero-Flow Shutdown Window & Boundary Behavior:**
   - A synthetic planned maintenance shutdown sets **$Q_i(t_k) = 0.000\text{ KL/hr}$** across all 6 meters for **`33` consecutive timestamps** from `2026-12-13T00:30:00Z` (`06:00 IST`) through `2026-12-13T08:30:00Z` (`14:00 IST`) inclusive, with positive flow restarting at `2026-12-13T08:45:00Z` (`14:15 IST`).
   - Under the unchanged trapezoidal integration equation (Section 5.3), shutdown boundary and interior intervals behave distinctly with **no artificial totalizer correction or unexplained consumption**:
     - **Transition into shutdown (`00:15:00Z` $\to$ `00:30:00Z`):** $Q_i(00:15Z) > 0$ drops to $Q_i(00:30Z) = 0.000\text{ KL/hr}$, yielding a positive ramp-down/drain increment $\Delta V_i(00:30Z) = \operatorname{round}_3\!\left(\frac{Q_i(00:15Z) + 0.000}{2} \times 0.25\right) > 0$.
     - **Fully zero-flow shutdown intervals (`00:30:00Z` $\to$ `00:45:00Z` through `08:15:00Z` $\to$ `08:30:00Z`, `32` intervals = `8.0` hours):** Because **both** consecutive endpoint flow readings equal `0.000 KL/hr`, $\Delta V_i(t_k) = 0.000\text{ KL}$ and totalizers remain **strictly flat**, validating `ZERO_INCREMENT` handling in `cumulative_register.py`.
     - **Transition out of shutdown (`08:30:00Z` $\to$ `08:45:00Z`):** $Q_i(08:30Z) = 0.000\text{ KL/hr}$ restarts to $Q_i(08:45Z) > 0$, yielding a positive ramp-up/line-fill increment $\Delta V_i(08:45Z) = \operatorname{round}_3\!\left(\frac{0.000 + Q_i(08:45Z)}{2} \times 0.25\right) > 0$.
4. **External Fresh Intake Allocation (`M01` & `M02`):**
   - Required external fresh demand at step $k$:
     $$Q_{\text{fresh,demand}}(t_k) = Q_{\text{M03}}(t_k) + \bigl(Q_{\text{M04}}(t_k) - Q_{\text{M06}}(t_k)\bigr) + Q_{\text{M05}}(t_k) + Q_{\text{loss}}(t_k)$$
     where $Q_{\text{loss}}(t_k) \approx 2.5\% \pm 0.5\%$ of net fresh consumer load (`0.000 KL/hr` when all consumers are `0.000 KL/hr`).
   - Split cleanly between Municipal (`M01`, ~65–72% share) and Borewell (`M02`, remaining share), ensuring non-negative values and exact system balance.

### 5.3 Exact Flow Rate to Cumulative Totalizer Equation
Let $Q_i(t_k) \ge 0$ (`KL/hr`) be the generated instantaneous flow rate at timestamp $t_k$, and $\Delta t = 0.25\text{ hr}$. To make cumulative totalizers **mathematically consistent** with generated flow readings:
- Starting pre-existing register value at $t_0$: deterministic non-zero initial counter $V_i(t_0) > 0$ (e.g., `12450.000` KL for `M01`, etc., rounded to `0.001 KL`).
- For every interval $(t_{k-1}, t_k]$ ($k \ge 1$) — including normal, transition-into-shutdown, fully zero-flow, and transition-out-of-shutdown intervals without exception:
  $$\Delta V_i(t_k) = \operatorname{round}_{3}\!\left(\frac{Q_i(t_{k-1}) + Q_i(t_k)}{2} \times 0.25\right)$$
  $$V_i(t_k) = V_i(t_{k-1}) + \Delta V_i(t_k)$$
- **Zero-increment condition:** $\Delta V_i(t_k) = 0.000\text{ KL}$ and $V_i(t_k) = V_i(t_{k-1})$ hold **only** when both consecutive endpoint flow readings are zero ($Q_i(t_{k-1}) = Q_i(t_k) = 0.000\text{ KL/hr}$), or when a positive sub-threshold transition rounds below `0.0005 KL` (prevented in shutdown transitions because pre-shutdown and post-shutdown positive flow rates exceed `0.01 KL/hr`).
- **Exact reconciliation check:** Over any full window $[t_a, t_b]$, $\sum_{k=a+1}^{b} \Delta V_i(t_k) = V_i(t_b) - V_i(t_a)$ to exact `Decimal("0.001")` precision with zero drift.

#### Numerical Example (Shutdown Transition Consistency on `SIM-WTR-M03`)
| Timestamp (UTC) | State / Interval Type | $Q(t_k)$ (`KL/hr`) | Trapezoidal Calculation | $\Delta V(t_k)$ (`KL`) | $V(t_k)$ (`KL`) |
|---|---|---:|---|---:|---:|
| `2026-12-13T00:15:00Z` | Last pre-shutdown positive sample | `0.800` | — *(prior baseline)* | `—` | `4512.400` |
| `2026-12-13T00:30:00Z` | **Transition into shutdown** (`00:15Z → 00:30Z`) | `0.000` | $\operatorname{round}_3((0.800 + 0.000)/2 \times 0.25)$ | `0.100` | `4512.500` |
| `2026-12-13T00:45:00Z` | **Fully zero-flow interval #1** (`00:30Z → 00:45Z`) | `0.000` | $\operatorname{round}_3((0.000 + 0.000)/2 \times 0.25)$ | `0.000` | `4512.500` |
| `...` | *Interior zero-flow intervals #2..#31* | `0.000` | $\operatorname{round}_3((0.000 + 0.000)/2 \times 0.25)$ | `0.000` | `4512.500` |
| `2026-12-13T08:30:00Z` | **Fully zero-flow interval #32** (`08:15Z → 08:30Z`) | `0.000` | $\operatorname{round}_3((0.000 + 0.000)/2 \times 0.25)$ | `0.000` | `4512.500` |
| `2026-12-13T08:45:00Z` | **Transition out of shutdown** (`08:30Z → 08:45Z`) | `1.600` | $\operatorname{round}_3((0.000 + 1.600)/2 \times 0.25)$ | `0.200` | `4512.700` |

Total volume across `[00:15Z, 08:45Z]` equals $4512.700 - 4512.400 = 0.300\text{ KL} = 0.100 + (32 \times 0.000) + 0.200\text{ KL}$, reconciling the flow curve and totalizer exactly without ad-hoc clamping.

---

## 6. Isolated Data-Quality Scenario Design

To prevent silent corruption of the clean 30-day dataset, **`water_telemetry.csv` stays 100% clean**, while all six data-quality scenarios are generated into an **isolated companion CSV (`water_telemetry_anomalies.csv`)** spanning targeted non-overlapping meter windows, with every row tagged in `other_tags_json` (`"synthetic_scenario": "<scenario_id>"`, `"expected_outcome": "<outcome>"`):

| # | Scenario Tag | Target Meter & Window (Synthetic) | Exact Anomaly Mechanism | Expected Backend Pipeline / Cumulative Behavior |
|---|---|---|---|---|
| 1 | `comm_outage` | `SIM-WTR-M03`, 4 hours (`16` omitted timestamps, e.g., `2026-12-03T04:00:00Z`–`07:45:00Z`) | Omit `WaterFlowRate` & `TotalVolume` rows for `16` consecutive slots; `08:00:00Z` resumes with true accumulated `TotalVolume` | Cumulative engine (`max_gap_seconds = 1800`) classifies the 4h span as `gap_computed` (`LONG_DATA_GAP`) — **never interpolates** missing slots |
| 2 | `missing_value` | `SIM-WTR-M01`, `3` isolated slots (`2026-12-06T09:15:00Z`, etc.) | Emit CSV rows with `value=""` (empty string) | `CsvTelemetryReplayAdapter` passes `None`; normalizer emits `MISSING_RAW_VALUE` (`quality_status="missing"`); cumulative engine skips point as baseline |
| 3 | `invalid_flow` | `SIM-WTR-M05`, `4` slots (`2026-12-08T10:00:00Z`–`10:45:00Z`) | Mix negative values (`-3.450` KL/hr) and fault string (`"SENSOR_ERR"`, `"NaN"`) | Negative -> `['BELOW_MIN_VALID_VALUE']` (`invalid`); `"SENSOR_ERR"` -> `['SOURCE_DATA_TYPE_MISMATCH', 'NON_NUMERIC_RAW_VALUE']` (`invalid`); `"NaN"` -> `['SOURCE_DATA_TYPE_MISMATCH', 'NON_FINITE_VALUE']` (`invalid`) |
| 4 | `duplicate_record` | `SIM-WTR-M02`, `2` timestamps (`2026-12-10T06:30:00Z`, `06:45:00Z`) | Emit duplicate CSV lines: (a) identical value, (b) conflicting value | Replay emits `CsvDuplicateObservation`; pipeline routes through `MeterParameter.dedup_policy` (`latest_wins` vs `flag_conflict`) |
| 5 | `totalizer_reset` | `SIM-WTR-M04` `TotalVolume`, from `2026-12-15T05:00:00Z` onward | Register drops abruptly (e.g., `24180.500 KL` -> `12.750 KL`) with no registered `MeterResetEvent` | Under `reset_policy="flag_unavailable"`, transition interval is `unresolved` (`NEGATIVE_DELTA_UNRESOLVED`, `consumption_delta=NULL`), post-reset increments compute normally |
| 6 | `abnormal_flow_spike` | `SIM-WTR-M01` `WaterFlowRate`, `2` slots (`2026-12-18T11:30:00Z`, `11:45:00Z`) | Inject sudden `185.000 KL/hr` (~6× normal peak) without changing `total_volume` | **Compatibility check:** With `max_valid_value=NULL` on `water_flow_rate`, ingestion accepts it as `valid`; tests threshold/visual alerting rather than silent dropping |

*(Reconciliation note: An earlier Stage S1 shorthand listed `"SENSOR_ERR" -> SOURCE_DATA_TYPE_MISMATCH` and `"NaN" -> NON_FINITE_NUMERIC`. Direct execution against `app.services.telemetry_normalization.normalize_telemetry_batch` confirmed the actual diagnostic arrays are `['SOURCE_DATA_TYPE_MISMATCH', 'NON_NUMERIC_RAW_VALUE']` for `"SENSOR_ERR"` and `['SOURCE_DATA_TYPE_MISMATCH', 'NON_FINITE_VALUE']` for `"NaN"`.)*  
*(Note: `water_telemetry_anomalies.csv` is structured as isolated self-contained scenario patches/windows so test suites can validate each scenario deterministically without polluting clean baseline queries.)*

---

## 7. Proposed File Structure & Sample CSV Rows

### 7.1 Target Synthetic Directory (`synthetic_data/water_pilot_v1/`)
All artifacts stay completely isolated from application source, `ENERGY_DATA/2011/`, and PostgreSQL:
- `synthetic_data/water_pilot_v1/water_meters.json` — Synthetic meter inventory, roles, `scope_type`, `parent_meter_id`, `include_in_plant_total`, parameters, and source mappings (`is_synthetic: true`).
- `synthetic_data/water_pilot_v1/water_telemetry.csv` — Clean 30-day, 15-minute CSV (`34,560` data rows + header).
- `synthetic_data/water_pilot_v1/water_telemetry_anomalies.csv` — Isolated, labelled exception rows covering all 6 data-quality scenarios.
- `synthetic_data/water_pilot_v1/water_manifest.json` — Manifest mirroring Plant 2011 metadata fields (`plant_id`, `bucket`, `measurement`, `aggregation`, `start_utc_inclusive`, `end_utc_exclusive`, `row_count`, `meter_count`, `fields`, `csv_columns`) plus `is_synthetic: true`, SHA-256 hashes, and anomaly section.
- `synthetic_data/water_pilot_v1/simulation_rules.md` — Concise reference of equations, shift profile, water-balance rules, and scenario timings.
- `synthetic_data/water_pilot_v1/generate_synthetic_water_dataset.py` — Deterministic Python generator script (writes all JSON/CSV/report outputs cleanly).
- `synthetic_data/water_pilot_v1/validation_report.md` — Automated generation & mathematical consistency check report.

### 7.2 Sample CSV Rows (Clean Baseline Format)
Exact 7-column layout required by `CsvTelemetryReplayAdapter`:
```csv
time_utc,measurement,meter_id,meter_name,field,value,other_tags_json
2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,WaterFlowRate,3.842,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,TotalVolume,12450.000,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
2026-11-24T18:45:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,WaterFlowRate,3.918,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
2026-11-24T18:45:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M01,Sim_Municipal_Fresh_Intake,TotalVolume,12450.970,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M04,Sim_Cooling_Tower_Makeup,WaterFlowRate,3.750,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
2026-11-24T18:30:00Z,SYNTHETIC_WATER_DATA/SIM,SIM-WTR-M06,Sim_ETP_Treated_Reuse_Supply,WaterFlowRate,2.100,"{""dataset"": ""synthetic_water_pilot_v1"", ""is_synthetic"": ""true"", ""utility_type"": ""water""}"
```

---

## 8. Compatibility Findings & Differences vs. Plant 2011 Electricity

| Dimension | Existing Plant 2011 Electricity | Synthetic Water Pilot (`water_pilot_v1`) | Impact / Compatibility |
|---|---|---|---|
| **CSV Schema** | 7 required columns (`REQUIRED_CSV_COLUMNS`) | Identical 7 columns | **100% compatible** with `CsvTelemetryReplayAdapter` |
| **Timestamp Format** | Aware UTC ISO-8601 (`...Z`) | Identical aware UTC (`...Z`) | **100% compatible** |
| **Source Metadata Tags** | `"companyId": "JBMGroup", "plantId": "2011"` | Synthetic tags (`"is_synthetic": "true"`, `"dataset": ...`) | **Compatible** (no company tag fabrication; parses cleanly as JSON dict) |
| **Measurement / Bucket** | `ENERGY_DATA/2011` / `NMPL_COMPLEX_EMS` | `SYNTHETIC_WATER_DATA/SIM` / `SYNTHETIC_WATER_SIM` | **Isolated** — cannot collide with Electricity series mappings |
| **Cadence & Horizon** | `3600s` (hourly last) × `24` hours | `900s` (15-min) × `30` days (`2,880` steps) | Compatible; cumulative `max_gap_seconds` in test/ingest configs should reflect 15-min (`1800s` vs `3600s`) |
| **Parameter Fields** | 45 raw Influx fields (`ActivePowerAVG`, `EnergyConsumption`, etc.) | 2 focused fields (`WaterFlowRate`, `TotalVolume`) | Compatible; maps directly to active DB catalog `water_flow_rate` & `total_volume` |
| **Identity Guard** | `PLANT_2011_CLARIFIED_METER_IDENTITIES` checks IDs `"1"`, `"16"` | `SIM-WTR-M01`..`M06` use synthetic `SIM-WTR-*` IDs | Safe — no overlap with Plant 2011 guard or numeric Electricity meter IDs |
| **Cumulative Field Naming** | `consumption_kwh`, `plant_total_kwh`, `selected_meters_total_kwh` | Target unit is `KL` (`water_flow_rate` in `KL/hr`) | Requires Phase W1 utility-neutral value aliases (`consumption_value`) before API exposure |

---

## 9. Validation Criteria (Required for Stage S2 Generation Acceptance)

When Stage S2 executes the generator script, `validation_report.md` must verify **all** of the following programmatically:
1. **Schema & Replay Compatibility:** Both `water_telemetry.csv` and `water_telemetry_anomalies.csv` pass `CsvTelemetryReplayAdapter` header, UTC timestamp, `Decimal` parsing, `other_tags_json` JSON validation, and 1:1 `meter_id` ↔ `meter_name` identity checks.
2. **Row Count & Completeness (Clean Baseline):** Exactly `34,560` rows (`6` meters × `2` fields × `2,880` timestamps), zero duplicate `(time_utc, meter_id, field)` keys, zero missing/NaN/negative values.
3. **Exact Trapezoidal Flow-to-Totalizer Consistency:** Every `TotalVolume` interval across all `6` meters (`6 × 2,879 = 17,274` intervals) matches `V(t_k) - V(t_{k-1}) == round_3((Q(t_{k-1}) + Q(t_k)) / 2 * 0.25)` with `0.000 KL` discrepancy, and cumulative window sum equals `V(t_end) - V(t_start)`.
4. **Shutdown Transition & Fully Zero-Flow Flat-Totalizer Checks:**
   - All `6` meters hold `Q(t_k) = 0.000 KL/hr` across all `33` shutdown-window timestamps (`00:30:00Z` through `08:30:00Z` on `2026-12-13`).
   - **Transition intervals (`00:15Z → 00:30Z` and `08:30Z → 08:45Z`):** Verified distinct from zero-flow interior intervals; `delta_V > 0` matches exact trapezoidal endpoints with zero artificial totalizer adjustment.
   - **Fully zero-flow intervals (`00:30Z → 00:45Z` through `08:15Z → 08:30Z`, `32` intervals per meter):** Verified `Q(t_{k-1}) == Q(t_k) == 0.000 KL/hr` AND `delta_V == 0.000 KL` (strictly flat totalizers `V(t_k) == V(t_{k-1})`).
5. **Hierarchy Bounds, Non-Negative Fresh Demand & Water-Balance Closure:**
   - At every timestamp $t_k$, verify non-negative meter flows (`Q_M01..Q_M06 >= 0`), cooling-reuse bound **`M04 >= M06`** (`Q_M04(t_k) >= Q_M06(t_k)` and $\Delta V_{\text{M04}}(t_k) \ge \Delta V_{\text{M06}}(t_k)$), and non-negative derived fresh cooling makeup ($Q_{\text{M04}} - Q_{\text{M06}} \ge 0$).
   - Verify non-negative external fresh-water demand and exact water-balance closure at every timestamp: $(Q_{\text{M01}} + Q_{\text{M02}}) \ge Q_{\text{M03}} + (Q_{\text{M04}} - Q_{\text{M06}}) + Q_{\text{M05}}$, with `Q_loss >= 0` (`0.000 KL/hr` during zero-flow).
6. **No Accidental Double Counting:**
   - Verify `water_meters.json` enforces `include_in_plant_total == true` strictly on `M01` and `M02`, `include_in_plant_total == false` on `M03..M06`, and `parent_meter_id == "SIM-WTR-M04"` on `M06`.
   - Verify report KPIs separate **External Fresh-Water Intake (`M01 + M02`)**, **Gross End-Use Consumption (`M03 + M04 + M05`, excluding `M06`)**, and **Internal Reused-Water Supply (`M06`)**, confirming no validation total sums overlapping tiers.
7. **Anomaly Isolation:** Every data-quality scenario exists **only** in `water_telemetry_anomalies.csv` (verified zero anomalies inside `water_telemetry.csv`), with deterministic row counts and manifest SHA-256 checksums recorded.
8. **Repository & DB Non-Interference:** Confirm `git diff` touches zero existing application/Electricity files and PostgreSQL database row counts remain unchanged.
