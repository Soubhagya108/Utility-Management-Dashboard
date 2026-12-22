# Step 4C.6 – Plant 2011 Pilot Engineering Review Questionnaire

**Target Audience:** Electrical Engineering, Utility Operations, Controls/SCADA Team, Project Manager  
**Pilot Candidate Scope:** `4` meters × `6–7` core fields from `NMPL_COMPLEX_EMS` / `ENERGY_DATA/2011`  
**Important Rule:** Do **not** treat candidate parameters or tentative unit assumptions as approved until signed off below.

---

## Part A – Pilot Meter & Parameter Review Questions (`11` Topics)

### 1. Meter Identity & Physical Installation
- **Observed:** Confirmed IDs `16 = WBL_1_Coil_Feed_Line`, plus candidate IDs `2 = Plant_SSC_1`, `4 = EOT-5/6/7`, `21 = Tool_Room`. Physical area, electrical panel, feeder hierarchy, and connected equipment are **absent** from the export.
- **Questions for Engineering:**
  1. Confirm the exact physical meter name, panel location, and plant area/department for IDs `2`, `4`, `21`, and `16`.
  2. Which physical asset(s)/equipment does each meter monitor (e.g., EOT cranes 5/6/7, Tool Room feeder, WBL-1 Coil Feed Line, SSC-1 feeder/bus)?
  3. On the verified Single Line Diagram (SLD), what is each pilot meter's `scope_type` (`plant`, `area`, `equipment`, `multi_equipment`), `parent_meter_id`, and `include_in_plant_total` status? *(Plant totals will remain disabled in the pilot unless verified.)*

### 2. Meter Make & Model
- **Observed:** No meter hardware metadata exists in the CSV or JSON manifest.
- **Questions for Engineering:**
  1. Provide the manufacturer, model number, and firmware/protocol (e.g., Modbus RTU/TCP) for meters `2`, `4`, `21`, and `16`.
  2. Are all four meters the same model/register map, or do they use mixed vendor register conventions?

### 3. CT / PT Ratios
- **Observed:** `Plant_SSC_1` (`2`) reaches `CurrentAVG = 373.4997` and `VoltageP2PAVG = 419.628`; `EOT-5/6/7` (`4`) reaches `22.001`; `Tool_Room` (`21`) `2.6977`; `WBL_1_Coil_Feed_Line` (`16`) `19.9919`.
- **Questions for Engineering:**
  1. What are the installed CT primary/secondary ratios (e.g., `400/5`, `800/5`, `100/5`) and PT ratios (if any) on meters `2`, `4`, `21`, and `16`?
  2. Are CTs programmed inside the meter hardware, applied in Node-RED/SCADA before InfluxDB ingestion, or unapplied?

### 4. Raw vs. Scaled Values
- **Observed:** All values in `ENERGY_DATA/2011` are decimal floats (`10^0` to `10^6`). Notice `VoltageP2NAVG` (`~227–243`) and `VoltageP2PAVG` (`~394–421`) already look like primary LT volts (`230 V` / `400 V`).
- **Questions for Engineering:**
  1. Confirm whether every pilot field in `ENERGY_DATA/2011` is already scaled to primary engineering values (`conversion_factor = 1`), or whether any meter/field requires a multiplier or divisor (`Wh -> kWh`, `W -> kW`, or CT multiplier).

### 5. Engineering Units
- **Observed:** Zero unit strings exist in the CSV or JSON export.
- **Questions for Engineering:**
  Confirm the exact raw unit in InfluxDB for each pilot field:
  - `EnergyConsumption`: `kWh` / `Wh` / `kVAh` / other?
  - `ActivePowerAVG`: `kW` / `W` / other?
  - `ApparentPowerAVG`: `kVA` / `VA` / other?
  - `CurrentAVG`: `A` / `mA` / other?
  - `VoltageP2NAVG` & `VoltageP2PAVG`: `V` / `kV`?
  - `PowerFactorAVG`: dimensionless `ratio` (`-1..+1`) / `%`?

### 6. `EnergyConsumption` Semantics & Register Behavior
- **Observed:** Strictly monotonic non-decreasing across the 24-hour slice for all 4 pilot meters (`0` drops):
  - `2 (Plant_SSC_1)`: `5,273,382.0 -> 5,275,248.0` (`+1,866.0`, `24` positive deltas)
  - `4 (EOT-5/6/7)`: `64,119.95 -> 64,167.13` (`+47.18`, `24` positive deltas)
  - `21 (Tool_Room)`: `70,729.45 -> 70,734.85` (`+5.40`, `16` positive + `8` zero deltas)
  - `16 (WBL_1_Coil_Feed_Line)`: `611,385.19 -> 611,523.63` (`+138.44` across `19` samples with a 6-hour gap)
- **Questions for Engineering:**
  1. Confirm `EnergyConsumption` is a true cumulative totalizer (`cumulative_register`) for active energy (import-only vs net) rather than an hourly-resetting interval delta.
  2. What is the maximum register rollover value (`register_max_value`) per meter model, and can maintenance/power cycling reset the register to zero (`reset_policy`: `flag_unavailable` vs `rollover_wrap`)?

### 7. Power Factor Sign Convention
- **Observed:** Negative `PowerFactorAVG` occurs on `3` of the `4` pilot meters (`4 / EOT-5/6/7`: `4/25` min `-0.995`; `21 / Tool_Room`: `12/25` min `-0.953`; `16 / WBL_1_Coil_Feed_Line`: `3/19` min `-0.999`; `2 / Plant_SSC_1`: `0/25` min `0.839`). However, `seed_reference_catalogs.py` currently enforces `min_valid_value = 0, max_valid_value = 1` on `power_factor`, which would flag those negative PF readings as invalid for official KPIs.
- **Questions for Engineering:**
  1. Does negative `PowerFactorAVG` represent leading/capacitive power factor in a `[-1, 1]` 4-quadrant meter convention?
  2. Should `power_factor` allow `[-1, 1]` (`min_valid_value = -1, max_valid_value = 1`), or should negative PF remain flagged for APFC/capacitive review?
  3. On `16 (WBL_1_Coil_Feed_Line)`, `ActivePowerAVG` also had `1` negative value (`-0.0329` at `15:00Z`) — is a small negative active power at low/idle load a CT polarity/offset artifact or regeneration?

### 8. Voltage Measurement Selection (`VoltageP2NAVG` vs. `VoltageP2PAVG`)
- **Observed:** Both `VoltageP2NAVG` (`227.47–242.83`) and `VoltageP2PAVG` (`393.97–420.59`) exist cleanly on all 4 pilot meters, whereas `seed_reference_catalogs.py` currently has only a single generic `voltage` parameter (`V`).
- **Questions for Engineering:**
  1. Which voltage parameter should map to canonical `voltage` in the pilot: `VoltageP2NAVG` (phase-to-neutral) or `VoltageP2PAVG` (line-to-line), or should both be persisted as separate `MeasurementParameter` definitions (e.g., `voltage_p2n` and `voltage_p2p`)?

### 9. Acquisition Interval (Raw InfluxDB Cadence)
- **Observed:** The exported CSV is `hourly_last_per_field_and_tag_set` (`1h` snapshots + trailing `07:08:26Z`), so underlying polling frequency is masked.
- **Questions for Engineering:**
  1. At what interval (e.g., `5s`, `15s`, `60s`, `5m`, `15m`) does Node-RED/SCADA write raw telemetry points for meters `2`, `4`, `21`, and `16` into `NMPL_COMPLEX_EMS`?
  2. Are all 7 pilot fields polled in the same Modbus scan cycle (`expected_interval_seconds`), or at different intervals?

### 10. Timestamp Convention
- **Observed:** Export timestamps end in `Z` (`UTC`) at exact top-of-hour marks (`08:00:00Z..07:00:00Z`) plus `07:08:26Z`.
- **Questions for Engineering:**
  1. In unaggregated InfluxDB points, is point `_time` the exact `point_in_time` SCADA poll timestamp (written in UTC), or an interval boundary (`interval_start` / `interval_end`)?

### 11. Expected Freshness Thresholds & Nighttime Gaps
- **Observed:** Meters `2`, `4`, and `21` present `25/25` timestamps, whereas `16 (WBL_1_Coil_Feed_Line)` is missing all core fields for `6` consecutive hours (`2026-12-20T20:00:00Z .. 2026-12-21T01:00:00Z`, i.e., `01:30–06:30 IST` if IST plant time).
- **Questions for Engineering:**
  1. Was the `20:00Z–01:00Z` absence on `16 (WBL_1_Coil_Feed_Line)` a planned equipment/breaker power-down, a communication/gateway outage, or an expected idle behavior?
  2. What `freshness_stale_seconds` and `offline_timeout_seconds` thresholds should classify a pilot meter parameter as `delayed`, `stale`, vs `offline` during live operation?

---

## Part B – Separate Unresolved `MDI` Issue (**Excluded from Pilot**)

`MDI` **must NOT be mapped or included in Pilot Wave 1** until controls and electrical engineering resolve four independent anomalies observed in `ENERGY_DATA/2011`:

1. **Tag Identity Split (`1` vs `16`):** `25` rows of `field="MDI"` (constant `240301.7969`) are tagged `(meter_id="1", meter_name="WBL_1_Coil_Feed_Line")`, while `(1, APFC_Slitting)` omits `MDI` and `(16, WBL_1_Coil_Feed_Line)` emits its own separate `MDI` series (`927064.8125–927211.4375`). Engineering must identify which Modbus slave/device actually owns `240301.7969` and fix/filter the InfluxDB tag writer before `MDI` can be mapped safely.
2. **Cumulative Magnitude vs Demand Label:** Across the plant, `MDI` values range from `5,856.844` (`Plant_SSC_1`) up to `2,490,627.75` (`Utility_SSC_1`) and increase monotonically over time like an energy/apparent-energy accumulator rather than a periodic Maximum Demand (`kW`/`kVA`) reading. What exact register is `MDI` polling?
3. **`0.0` Dropouts During Normal Operation & Outages:** `Plant_SSC_1 (2)` emits `MDI = 0.0` at `16:00Z`, `05:00Z`, and `07:00Z` while all other 43 fields update normally; `WBL_1_Coil_Feed_Line (16)` emits `MDI = 0.0` across `19:00Z–01:00Z` even while the other 43 fields stop reporting during `20:00Z–01:00Z`.
4. **Dual-Series Jumps (`23 / EH_1`):** Outside the pilot, `EH_1` `MDI` jumps between `~1.888M`, `69373.5/69382.75`, and `0.0`. Engineering should confirm whether multiple devices collide onto the same InfluxDB tag/field for `MDI`.
