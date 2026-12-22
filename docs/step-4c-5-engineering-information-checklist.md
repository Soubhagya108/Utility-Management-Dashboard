# Step 4C.5 – Plant 2011 Engineering Information Request Checklist

**Facility Scope:** Plant `2011` (`companyId = JBMGroup`, InfluxDB bucket `NMPL_COMPLEX_EMS`, measurement `ENERGY_DATA/2011`)  
**Purpose:** Formal information request for electrical, utility, and controls engineering prior to registering Plant `2011` meters, parameters, units, and mappings in the Utility Management Dashboard backend.  
**Rule:** Information observed in the 24-hour CSV export is kept strictly separate from engineering approvals required before database configuration or KPI activation.

---

## 1. Equipment, Metering Hardware & Scaling

| ID | Topic | What Is Observed in Export / Repo | Information Required from Electrical / Utility Engineering | Impact on Backend Configuration |
|---|---|---|---|---|
| **ENG-01** | **Meter Make and Model** | Not present in CSV or JSON manifest (`32` logical IDs `1–30`, `95`, `98` only). | Exact make, model, and firmware of every meter (`1–30`, `95`, `98`), plus whether meters are homogeneous or mixed. | Determines register precision, 4-quadrant PF encoding, and rollover behavior. |
| **ENG-02** | **CT Ratios** | Not present. Peak `CurrentAVG` reaches `386.2583` (`CurrentB` `399.969`). | Installed Current Transformer (CT) primary/secondary ratio per meter (`1–30`, `95`, `98`), and whether any CT ratio changes occurred historically. | Required if raw InfluxDB values need `conversion_factor` scaling or capacity validation. |
| **ENG-03** | **PT / VT Ratios** | Not present. `VoltageP2NAVG` averages `225.47` (max `244.95`); `VoltageP2PAVG` averages `391.29` (max `424.26`). | Potential/Voltage Transformer (PT) ratio per meter (direct 415 V LT sensing vs HT PT ratio). | Determines whether voltage and power readings are already primary-referred. |
| **ENG-04** | **Raw vs. Scaled Values** | All `30,334` meter values are decimal floats; no `conversion_factor` or unit tags exist in export. | Confirm whether Node-RED / Modbus already applies CT/PT multipliers and register multipliers before writing to `ENERGY_DATA/2011`, or emits raw secondary/register counts. | Sets `MeterParameterMapping.conversion_factor` (default `1` vs scaled factor) and `source_unit_code`. |
| **ENG-05** | **Engineering Units** | No unit metadata in CSV or JSON (`0` unit tags). Backend `seed_reference_catalogs.py` uses `kWh`, `kW`, `kVA`, `V`, `A`, `ratio`, `Hz`. | Confirm exact engineering unit for each of the `44` numeric fields (`EnergyConsumption`, `ActivePower*`, `ApparentPower*`, `ReactivePower*`, `Voltage*`, `Current*`, `MDI`, `THD_*`, `PhaseAngle*`, `Temperature`). | Required before assigning `source_unit_code`, `target_unit_code`, and unit scaling. |

---

## 2. Energy, Demand (`MDI`) & Register Semantics

| ID | Topic | What Is Observed in Export / Repo | Information Required from Electrical / Utility Engineering | Impact on Backend Configuration |
|---|---|---|---|---|
| **ENG-06** | **Energy Register Semantics (`EnergyConsumption`)** | Present on all `32` meters (`689` rows, `57,486.85–5,275,248.0`, `0` decreases across `657` observed consecutive transitions). | Confirm `EnergyConsumption` is a true cumulative active energy register (`kWh` vs `Wh` vs `kVAh`), and whether it represents import-only or net energy. | Governs `MeterParameter.reading_mode` (`cumulative_register`) and whether `cumulative_register.py` can compute consumption deltas. |
| **ENG-07** | **Counter Reset & Rollover Behavior** | No resets or rollovers occurred within the 24-hour slice (`0` negative deltas). Static `199517.8` on `1 (APFC_Slitting)`. | Confirm maximum register rollover value (`999999.9`, `99999999`, 32-bit float, etc.) per meter model, and whether PLC/meter resets can clear counters back to zero. | Required to configure `MeterParameter.reset_policy` (`flag_unavailable` vs `rollover_wrap`), `register_max_value`, and `rollover_threshold_ratio`. |
| **ENG-08** | **`MDI` Field Definition & Anomalies** | `707` rows with cumulative-scale values (`0.0` to `2,490,627.75`), `56` zero dropouts (`10` meters), `6` meters emitting `0.0` `MDI` while core fields drop offline, `23 (EH_1)` alternating `~1.888M` vs `69,373.5/69,382.75`, and `25` rows tagged `(1, WBL_1_Coil_Feed_Line)` = `240301.7969`. | Clarify what physical register `MDI` reads (e.g., cumulative `kVAh`, secondary `kWh`, or misnamed register — why not typical instantaneous kVA demand?), explain the `0.0` dropouts and `EH_1` dual-value oscillation, and confirm the true owner of `(1, WBL_1_Coil_Feed_Line)` `MDI`. | Blocks any `MDI` mapping (`maximum_demand` vs `apparent_energy`) until resolved; conflicting `(1, WBL_1_Coil_Feed_Line)` rows stay quarantined. |

---

## 3. Power Quality, Sign Conventions & Operational Behavior

| ID | Topic | What Is Observed in Export / Repo | Information Required from Electrical / Utility Engineering | Impact on Backend Configuration |
|---|---|---|---|---|
| **ENG-09** | **Power Factor Sign Convention** | `PowerFactor*` spans `[-1.0, 1.0]` (`1,081` negative rows across `22` meters; `981` non-`-1.0` rows across `21` meters; `-1.0` on `1 (APFC_Slitting)`). Seeded `power_factor` enforces `min_valid_value = 0`. | Confirm whether meters encode capacitive/leading PF as negative `[-1, 0)` (4-quadrant / IEC convention) and what `-1.0` on no-load `APFC_Slitting` means. | Without policy confirmation (`min_valid_value = -1` vs separate leading/lagging handling), signed negative PF values will be marked `invalid` for official KPIs. |
| **ENG-10** | **Reverse Power-Flow & Negative `ActivePower*`** | `ActivePower*` has `203` negative values down to `-0.3763` (`WBL_1_Feeder`), and `ReactivePower*` has `1,089` negative values down to `-103.1062`. | Confirm whether small negative `ActivePower*` values represent zero-load CT noise/offset, capacitive burden, or actual reverse generation/regeneration. Confirm `ReactivePower*` sign (`+` inductive vs `-` capacitive). | Preserved as signed raw values in backend; determines deadband/validity bounds for `active_power` and future `reactive_power` parameters. |
| **ENG-11** | **Meter `1 (APFC_Slitting)` State & `THD > 100%`** | Meter `1` electrical channels are all `0.0` (`PF=-1.0`, `EnergyConsumption=199517.8` fixed) while `Temperature` varies `24–31`. `THD_Current*` / `THD_Power*` exceed `100%` on `138` rows (max `1590.84` on `18`). | Confirm if `APFC_Slitting` breaker was open/disconnected or meter register is frozen, and confirm low-current THD saturation thresholds for alarm filtering. | Determines active/inactive commissioning status and quality-flag policies. |

---

## 4. Electrical Hierarchy, Acquisition & Timestamps

| ID | Topic | What Is Observed in Export / Repo | Information Required from Electrical / Utility Engineering | Impact on Backend Configuration |
|---|---|---|---|---|
| **ENG-12** | **Electrical Hierarchy, Equipment Links & Plant Totals** | **None in export.** No `parent_meter_id`, feeder diagram, area/department, equipment link, or utility incomer flag is exported. Names like `Plant_SSC_1`, `Utility_SSC_1`, `Utility_SSC_2` exist as labels only. | Provide an authoritative, engineering-verified **Single Line Diagram (SLD)** listing: each meter's `area_id`, connected `Equipment`, verified `parent_meter_id`, `scope_type`, `meter_role`, and which meters represent non-overlapping `include_in_plant_total=True` incomers. | **Strict blocker for plant-total aggregation.** Cannot set `parent_meter_id` or `include_in_plant_total=True` from meter names or reading correlations. |
| **ENG-13** | **Expected Acquisition Interval & Offline Gaps** | Export is `hourly_last_per_field_and_tag_set` (`25` timestamps). `15` meters show gaps (`08:00Z–09:00Z`, `17:00Z–01:00Z`, `20:00Z–01:00Z`, `22:00Z–01:00Z`). | Confirm raw SCADA/Node-RED polling cadence (seconds/minutes) in InfluxDB, expected `freshness_stale_seconds` / `offline_timeout_seconds`, and whether `20:00Z–01:00Z` gaps are planned night shutdowns or gateway outages. | Configures `expected_interval_seconds`, `freshness_stale_seconds`, and `offline_timeout_seconds` on `MeterParameter`. |
| **ENG-14** | **Data Timestamp Convention** | Export timestamps are UTC (`Z`) at exact hours plus end boundary `07:08:26Z`. Raw write timestamps are masked by `hourly_last`. | Confirm whether raw InfluxDB timestamps emitted by Modbus/Node-RED represent `point_in_time` polling instants, `interval_start`, or `interval_end`, and verify writer clock synchronization (UTC vs IST). | Sets `MeterParameterMapping.timestamp_convention` and `source_timestamp_tz`. |
| **ENG-15** | **Tag Hygiene & Secondary Field Scope** | `25` blank-tag `field="value"` rows (`{}`) exist; spellings `"Lighiting_Panel"` (`10`) and `"MMC_2_Panel+OSL_Shear_Panel"` (`14`) appear; `36` non-AVG/non-energy fields have no seeded `MeasurementParameter`. | Confirm origin of blank-tag `value` rows, confirm canonical display names vs source `meter_name` filter strings, and decide which secondary fields (`R/Y/B`, `ReactivePower`, `PhaseAngle`, `THD`, `Temperature`) are needed in Phase 1 vs deferred. | Finalizes `source_tag_filters` and any additive `EngineeringUnit` / `MeasurementParameter` seed expansions. |
