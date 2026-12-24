# Milestone 5C — Plant 2011 Data Expansion Assessment (READ-ONLY)

- **Assessment Date:** 2026-12-23
- **Git Branch & Checkpoint:** `main` (`6dcb583`)
- **Database Inspected (`read-only`):** `utility_dashboard_test` (`0006_telemetry_persistence`, `470` canonical pilot samples untouched)
- **Mode:** Strictly Read-Only (zero database writes, zero migrations, zero code edits, zero CSV/JSON modifications, zero commits/pushes)

---

## 1. Executive Summary

The Plant 2011 historical InfluxDB export (`NMPL_COMPLEX_EMS` / `ENERGY_DATA/2011`) contains **`30,359` observations** across **`25` timestamps** (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`), **`33` distinct `meter_id` values** (`34` distinct `(meter_id, meter_name)` pairs), and **`45` distinct source fields**.

Of those `33` `meter_id` values:
- **`31` meters (`2..30`, `95`, `98`)** have clean, unambiguous identities (`664` meter-hour observation windows total, accounting for **`29,234` rows** including `MDI`, or **`28,552` rows** excluding `MDI`).
- **`4` pilot meters (`2`, `4`, `16`, `21`)** × **`5` AVG parameters** (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`) are already registered (`20` mappings) and persisted (`470` canonical samples).
- **Immediate Expansion Target (Wave 1):** Extending the **same `5` already engineering-validated parameters** to the remaining **`27` clean unregistered meters** adds **`135` meter-parameter mappings** and **`2,850` additional KPI-eligible observations** (bringing 5-parameter coverage across all `31` clean meters to **`3,320` observations**), requiring **zero new catalog parameters or unit changes**.
- **Secondary Expansion Target (Wave 2 — Pending Engineering Confirmation):** Adding `EnergyConsumption` (`kWh`), `CurrentAVG` (`A`), `VoltageP2NAVG` (`V`), and `VoltageP2PAVG` (`V`) across all **`31` clean meters** adds **`2,656` observations** once cumulative reset/rollover policy and distinct P2N/P2P voltage parameter codes are confirmed.
- **Excluded / Quarantined (`1,807` rows):**
  - `682` clean-meter **`MDI`** rows exhibit severe register anomalies (drops to `0.0`, identity with `EnergyConsumption` on `PBL_1`, multi-million values, erratic flips on `EH_1`, and reporting during comms outages).
  - `1,075` rows for **`('1', 'APFC_Slitting')`** show permanently de-energized/frozen readings (`0.0` frequency/voltage/current/power, constant `199517.8` kWh, `PF=-1.0`).
  - `25` rows for **`('1', 'WBL_1_Coil_Feed_Line')`** reflect a misattributed `MDI` tag collision with meter `16`.
  - `25` rows with blank `meter_id=""`, `meter_name=""`, `field="value"`, `value=""` are an InfluxDB export schema artifact.

**First-Release Recommendation:** Approve **Wave 1** first (register the `27` clean meters and map the `5` validated AVG parameters without modifying `include_in_plant_total=False`), while resolving Wave 2 engineering confirmations (`EnergyConsumption` reset/rollover rules, P2N vs P2P voltage parameter naming, plant SLD hierarchy, and `MDI` hardware register investigation) in parallel.

---

## 2. Dataset Inventory

### 2.1 Manifest & Global Coverage
Inspected from the Plant 2011 JSON manifest and full CSV (`30,359` rows):
- **Bucket / Measurement:** `NMPL_COMPLEX_EMS` / `ENERGY_DATA/2011` (`plantId="2011"`, `companyId="JBMGroup"` on `30,334` rows; `{}` on `25` blank rows).
- **Manifest Aggregation & Bounds:** `"last reading per field and tag set in each UTC hour"`, `start_utc_inclusive="2026-12-20T07:08:26Z"`, `end_utc_exclusive="2026-12-21T07:08:26Z"`, `meter_count=33`, `fields=45`, `row_count=30,359`.
- **Actual CSV Timestamps (`25` distinct):** Hourly on the hour from `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z`, plus final snapshot `2026-12-21T07:08:26Z`. *(Note: Replay queries with half-open `[start, end)` bounds must use `2026-12-21T07:08:27Z` as exclusive upper bound to retain the `07:08:26Z` snapshot.)*
- **Units in Source:** Not stored inside CSV or JSON; all numeric fields represent primary-side engineering values (per project engineering confirmations, CT/PT multipliers must not be re-applied).
- **Non-Numeric Values:** Exactly `25` rows (`field="value"`, empty string `""`); `0` `NaN`/`Infinity` values across all `30,334` numeric rows.

### 2.2 Complete Meter Inventory (`33` IDs / `34` Pairs)

| `meter_id` | `meter_name` | Total Rows | Fields | Timestamps Present | Missing Timestamp Windows (of 25) | Status / Identity |
|---|---|---:|---:|---:|---|---|
| `1` | `APFC_Slitting` | `1,075` | `43` (no `MDI`) | `25/25` | None | Conflict on `meter_id=1`; permanently `0.0`/frozen |
| `1` | `WBL_1_Coil_Feed_Line` | `25` | `1` (`MDI` only) | `25/25` | None | **Conflict** with meter `16` (`WBL_1_Coil_Feed_Line`) |
| `2` | `Plant_SSC_1` | `1,100` | `44` | `25/25` | None | Clean (**Pilot registered**) |
| `3` | `Slitting_Line` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `4` | `EOT-5/6/7` | `1,100` | `44` | `25/25` | None | Clean (**Pilot registered**) |
| `5` | `PBL_2` | `924` | `44` | `21/25` | `22:00Z..01:00Z` (`4` missing) | Clean (Unregistered) |
| `6` | `PBL_1` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `7` | `New_office_light` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `8` | `Piler_Magnet_1&2` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `9` | `Unico_Drive_System` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `10` | `Lighiting_Panel` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered; exact spelling preserved) |
| `11` | `EOT-08` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `12` | `Press_400_Ton` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `13` | `MCC_1_Panel` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered; exact spelling preserved) |
| `15` | `Uncoiler+Leveller` | `748` | `44` | `17/25` | `08:00Z..09:00Z`, `20:00Z..01:00Z` (`8`) | Clean (Unregistered) |
| `16` | `WBL_1_Coil_Feed_Line` | `842` | `44` (`19` non-MDI, `25` MDI) | `19/25` (fields), `25/25` (`MDI`) | `20:00Z..01:00Z` (`6` missing on 43 fields) | Clean (**Pilot registered**; name collision on `1`) |
| `17` | `WBL_1_Press_500T` | `842` | `44` (`19` non-MDI, `25` MDI) | `19/25` (fields), `25/25` (`MDI`) | `20:00Z..01:00Z` (`6` missing on 43 fields) | Clean (Unregistered) |
| `18` | `WBL_1_Feeder` | `842` | `44` (`19` non-MDI, `25` MDI) | `19/25` (fields), `25/25` (`MDI`) | `20:00Z..01:00Z` (`6` missing on 43 fields) | Clean (Unregistered) |
| `19` | `WBL_AC_Panel` | `842` | `44` (`19` non-MDI, `25` MDI) | `19/25` (fields), `25/25` (`MDI`) | `20:00Z..01:00Z` (`6` missing on 43 fields) | Clean (Unregistered) |
| `20` | `WBL_Magnetic_stacker` | `842` | `44` (`19` non-MDI, `25` MDI) | `19/25` (fields), `25/25` (`MDI`) | `20:00Z..01:00Z` (`6` missing on 43 fields) | Clean (Unregistered) |
| `21` | `Tool_Room` | `1,100` | `44` | `25/25` | None | Clean (**Pilot registered**) |
| `22` | `Shade_Light` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `23` | `EH_1` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `24` | `MBL` | `688` | `43` (no `MDI`) | `16/25` | `17:00Z..01:00Z` (`9` missing) | Clean (Unregistered) |
| `25` | `NBL_02` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `26` | `EOT-2/4` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `27` | `EOT-1/3` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `28` | `Air_Compressor_(SSC-1)` | `928` | `44` (`21` non-MDI, `25` MDI) | `21/25` (fields), `25/25` (`MDI`) | `22:00Z..01:00Z` (`4` missing on 43 fields) | Clean (Unregistered) |
| `29` | `NBL_01` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `30` | `CTL` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `95` | `Utility_SSC_2` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `98` | `Utility_SSC_1` | `1,100` | `44` | `25/25` | None | Clean (Unregistered) |
| `""` | `""` | `25` | `1` (`value`) | `25/25` | None | Export artifact (`value=""`, `{}`) |

### 2.3 Available Source Fields (`45` Distinct)
- **43 core electrical/temperature fields:** `689` rows each (`664` across `31` clean meters + `25` on `'1' APFC_Slitting`). Includes:
  - Powers (`ActivePowerAVG/R/Y/B`, `ReactivePowerAVG/R/Y/B`, `ApparentPowerAVG/R/Y/B`)
  - Power Factors (`PowerFactorAVG/R/Y/B`)
  - Voltages (`VoltageP2NAVG/R/Y/B`, `VoltageP2PAVG/R/Y/B`)
  - Currents (`CurrentAVG/R/Y/B`)
  - Energy (`EnergyConsumption`)
  - Frequency (`Frequency`), Phase Angles (`PhaseAngle12/23/31`), Harmonics (`THD_CurrentR/Y/B`, `THD_VoltageR/Y/B`, `THD_PowerR/Y/B`), and `Temperature`.
- **`MDI`:** `707` rows (`682` on `30` clean meters — absent on `'24' MBL` — plus `25` misattributed rows on `('1', 'WBL_1_Coil_Feed_Line')`, absent on `('1', 'APFC_Slitting')`).
- **`value`:** `25` blank rows on `("", "")`.

---

## 3. Existing PostgreSQL Registration Comparison (`utility_dashboard_test`)

Verified directly against PostgreSQL (`alembic_version = 0006_telemetry_persistence`):
- **Plant & Source:** Plant `2011` (`Plant 2011`, `Asia/Kolkata`, `is_active=True`), Source `SRC-PLANT2011-INFLUX-HIST` (`manual`, `influx_bucket="NMPL_COMPLEX_EMS"`, `default_timezone="UTC"`, `is_active=True`).
- **Registered Meters (`4` of `31` clean):** `2` (`Plant_SSC_1`), `4` (`EOT-5/6/7`), `16` (`WBL_1_Coil_Feed_Line`), `21` (`Tool_Room`) — all configured safely with `scope_type="area"`, `parent_meter_id=None`, `include_in_plant_total=False`, `is_active=True`.
- **Unregistered Clean Meters (`27`):** `3`, `5..15`, `17..20`, `22..30`, `95`, `98`.
- **Unregistered Problematic Pairs (`2`):** `('1', 'APFC_Slitting')`, `('1', 'WBL_1_Coil_Feed_Line')`, plus `("", "")`.
- **Registered Meter Parameters & Verified Mappings (`20` / `20`):** Each pilot meter (`2`, `4`, `16`, `21`) has `5` `meter_parameters` (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`) and `5` `verified` mappings (`ActivePowerAVG`, `ReactivePowerAVG`, `ApparentPowerAVG`, `PowerFactorAVG`, `Frequency`, `factor=1`, `offset=0`).
- **Reference Catalogs (`29` units, `24` parameters):**
  - Existing electricity parameters: `active_power` (`kW`, `instantaneous`, bounds `None/None`), `reactive_power` (`kVAr`, `instantaneous`, `None/None`), `apparent_power` (`kVA`, `instantaneous`, `None/None`), `power_factor` (`ratio`, `instantaneous`, `-1..1`), `frequency` (`Hz`, `instantaneous`, `min=0`), `energy_consumption` (`kWh`, `cumulative_register`, `None/None`), `apparent_energy` (`kVAh`, `cumulative_register`, `min=0`), `current` (`A`, `instantaneous`, `min=0`), `voltage` (`V`, `instantaneous`, `min=0`), `mdi` (`unitless`, `instantaneous`, `None/None`), `maximum_demand` (`kVA`, `interval_delta`, `min=0`).
  - **Metadata Gaps / Schema Constraints Found:**
    1. `UNIQUE(meter_id, parameter_code)` prevents mapping both `VoltageP2NAVG` and `VoltageP2PAVG` to the single generic `voltage` parameter code on the same meter. Separate canonical codes (`voltage_p2n`, `voltage_p2p`) or an approved primary selection rule is required.
    2. No phase-specific parameter codes (`active_power_r`, etc.), harmonic distortion (`thd_*` in `%`), phase angle (`deg` missing from `engineering_units`), or temperature (`degC` missing from `engineering_units`) exist in the catalog.
    3. Dataset meter spellings `10: Lighiting_Panel` and `14: MMC_2_Panel+OSL_Shear_Panel` contain source typos; `meter_name` in PostgreSQL should match source identity exactly (while any UI friendly label remains separate if added later).
    4. All `20` registered `meter_parameters` have `NULL` freshness thresholds (`expected_interval_seconds`, `freshness_stale_seconds`, `offline_timeout_seconds`); historical hourly data cannot define live polling SLAs.

---

## 4. Parameter Validation Classification

### Category A — Engineering-Validated & Eligible for Immediate Expansion
All `5` AVG parameters below are already confirmed by engineering and active in the 4-meter pilot (`factor=1`, `offset=0`, `reading_mode="instantaneous"`):

| Source Field | Target `parameter_code` | Unit | Clean-Meter Range (excl. meter `1`) | Validation Basis |
|---|---|---|---|---|
| `ActivePowerAVG` | `active_power` | `kW` | `-0.0329` to `263.3870` | Confirmed kW; signed negatives preserved cleanly |
| `ReactivePowerAVG` | `reactive_power` | `kVAr` | `-103.1062` to `88.1170` | Confirmed kVAr; inductive/capacitive sign preserved |
| `ApparentPowerAVG` | `apparent_power` | `kVA` | `0.0003` to `279.4140` | Confirmed kVA; distinct from MDI |
| `PowerFactorAVG` | `power_factor` | `ratio` | `-1.0000` to `1.0000` | Confirmed `[-1, +1]`; `0` values outside bounds on clean meters |
| `Frequency` | `frequency` | `Hz` | `49.8870` to `50.0910` | Confirmed 50 Hz nominal grid (`0.0` occurs only on `APFC_Slitting`) |

### Category B — Available & Physically Consistent, Requiring Engineering Confirmation
| Source Fields | Candidate Unit | Clean-Meter Range | Observations Needed Before Registration |
|---|---|---|---|
| `EnergyConsumption` | `kWh` | `57,486.85` to `5,275,248.0` (`0` decreases) | Confirm `cumulative_register` reset policy, `register_max_value` (or `monotonic_no_wrap`), and missing-gap handling; also confirm if `16`–`20` / `8`–`15` gaps yield delayed multi-hour deltas rather than hourly deltas. |
| `CurrentAVG` (and `CurrentR/Y/B`) | `A` | `0.0005` to `386.2583` (`R/Y/B` up to `399.969`) | Confirm mapping `CurrentAVG` -> `current` (`min=0`) and whether `R/Y/B` phase currents need separate catalog parameters. |
| `VoltageP2NAVG` (`R/Y/B`) & `VoltageP2PAVG` (`R/Y/B`) | `V` | P2N `150.41..246.37`; P2P `281.76..425.33` | Ratio `V_P2P / V_P2N = 1.7285..1.8732` (~$\sqrt{3}$); confirm whether to register distinct codes `voltage_p2n` and `voltage_p2p` (both AVG and/or phase-level). *(Note low 150.4V voltage sag on `22: Shade_Light` at `04:00Z`.)* |
| `ActivePowerR/Y/B`, `ReactivePowerR/Y/B`, `ApparentPowerR/Y/B`, `PowerFactorR/Y/B` | `kW`, `kVAr`, `kVA`, `ratio` | Per-phase powers & PF (`-1..+1`) | Confirm operational need for 3-phase breakdown parameters and canonical `parameter_code` naming convention. |
| `Temperature` | Unconfirmed (likely `°C`) | `21.0` to `39.0` | Confirm unit (`°C` missing from `engineering_units`), sensor meaning (meter/panel ambient), and operational usefulness. |
| `THD_VoltageR/Y/B` | Unconfirmed (likely `%`) | `0.0` to `9.28` | Physically consistent `%` harmonic distortion; requires parameter catalog creation and confirmation. |

### Category C — Suspicious, Conflicting, or Unsuitable for Official KPI Use
| Source Item | Observed Behavior / Anomaly | Classification Reason |
|---|---|---|
| `MDI` | `0..2,490,627.75`; identical to `EnergyConsumption` on `6: PBL_1`; drops to `0.0` on meters `2`, `16..20`, `23`, `28`, `95`, `98`; erratic drops (`1,888,060 -> 69,382.75`) on `23: EH_1`; reports `0.0` during outages on `16..20`, `28`; misattributed under `meter_id=1` (`WBL_1_Coil_Feed_Line`) | **Unsuitable / Suspected Register Corruption.** Meaning is contradictory across meters; must **not** be mapped to `mdi` or `maximum_demand` (`kVA`). |
| `THD_CurrentR/Y/B`, `THD_PowerR/Y/B` | `THD_CurrentB` reaches `1,590.84%` (`18: WBL_1_Feeder`), `>100%` across 12+ meters; `THD_PowerB` reaches `303.04%`, `THD_PowerY` reaches `242.85%` | Likely near-zero-current division artifacts during idle periods; requires engineering threshold/filtering rules before any diagnostic use, and unsuitable for official KPIs. |
| `PhaseAngle12/23/31` | `0.0` to `332.336` | Unit (`deg`) not in catalog; angular convention and dashboard necessity unconfirmed. |
| `value` (`meter_id=""`, `meter_name=""`) | `25` empty strings (`tags="{}"`) | Unidentifiable InfluxDB export artifact — permanently exclude. |
| Meter `('1', 'APFC_Slitting')` | `43` fields all `0.0` except `EnergyConsumption=199517.8` frozen, `PF=-1.0` frozen, `Temperature=24..26` | Appears de-energized/offline throughout the entire export window and shares `meter_id=1` with colliding `MDI` tag; keep excluded until meter status and ID conflict are verified. |

---

## 5. Data-Quality Findings

1. **Preserved Negative Readings:**
   - `ActivePowerAVG`: `30` negative values across `3` clean meters — `16: WBL_1_Coil_Feed_Line` (`1` row: `-0.0329` kW at `15:00Z`), `29: NBL_01` (`13` rows, min `-0.0010` kW), `30: CTL` (`16` rows, min `-0.0014` kW). All appear near-zero idle/standby measurements rather than solar/generation export, and are preserved untouched as valid signed telemetry (`min_valid_value=None`).
   - `ReactivePowerAVG`: `274` negative values (`min=-103.1062` kVAr) across meters with capacitive/leading load (e.g., APFC-compensated lines).
   - `PowerFactorAVG`: `285` negative values in `[-1.0, +1.0]` (`260` occur alongside `ActivePowerAVG > 0`; reactive and PF signs match in `649` of `663` non-zero reactive rows), indicating standard four-quadrant lead/lag PF sign convention.
2. **Zero & Frozen Readings:**
   - `('1', 'APFC_Slitting')` accounts for all `25` zero readings of `Frequency`, `VoltageP2NAVG`, `VoltageP2PAVG`, `CurrentAVG`, and `ApparentPowerAVG`, plus constant `EnergyConsumption = 199517.8` (`0.0` change over `23.14` h) and constant `PF = -1.0`.
   - `21: Tool_Room` has `6` legitimate `0.0` kW readings in `ActivePowerAVG` while remaining energized (`Voltage ~230V`, `Frequency ~50 Hz`, idle periods matching `8` zero-step hours in `EnergyConsumption`).
3. **Missing Timestamp Windows (Clean Meters):**
   - `18` clean meters have full `25/25` timestamps (`2`, `3`, `4`, `6`, `7`, `21`, `22`, `23`, `25`, `26`, `27`, `29`, `30`, `95`, `98` — plus `1: APFC_Slitting`).
   - `28: Air_Compressor_(SSC-1)` and `5: PBL_2` miss `4` timestamps (`22:00Z..01:00Z`).
   - `16..20` (`WBL_1` feeder group) miss `6` timestamps on 43 fields (`20:00Z..01:00Z`) while `MDI` erroneously logged `0.0` during that gap.
   - `8..15` miss `8` timestamps (`08:00Z..09:00Z`, `20:00Z..01:00Z`).
   - `24: MBL` misses `9` timestamps (`17:00Z..01:00Z`) and omits `MDI` entirely.
   - **Rule:** Missing timestamps must remain absent (`None`/empty points), never zero-filled.
4. **Cumulative Behavior (`EnergyConsumption`):**
   - Across all `31` clean meters (`664` rows), **`0` register decreases or rollovers** occur over the `23.14`-hour export window (`net` positive on every active meter, from `3.09` kWh on `19: WBL_AC_Panel` to `1,914.50` kWh on `98: Utility_SSC_1` and `1,866.00` kWh on `2: Plant_SSC_1`).
   - Cross-check against $\overline{P}_{\text{kW}} \times \Delta t$ matches physically across meters (e.g., `2: Plant_SSC_1` `1,866.00` vs `2,100.17`; `98: Utility_SSC_1` `1,914.50` vs `2,023.32`; `3: Slitting_Line` `253.00` vs `261.89`), confirming **`EnergyConsumption` is primary-side cumulative kWh**.
   - Zero-step idle periods (register unchanged between hours) occur cleanly on intermittent equipment (`30: CTL` `15` zero steps, `29: NBL_01` `12`, `25: NBL_02` `9`, `21: Tool_Room` `8`).
5. **Voltage Dip Check:**
   - `22: Shade_Light` records a minimum `VoltageP2NAVG` of `150.4114` V (`VoltageP2PAVG = 281.7573` V) at `04:00Z`; preserved as telemetry pending voltage threshold rules (`Voltage` `min_valid_value=0`).

---

## 6. Proposed Registration Matrix & Ingestion Readiness

All proposed new meters retain `include_in_plant_total=False`, `parent_meter_id=None`, `scope_type="area"` until the official Plant 2011 Single Line Diagram (SLD) is provided.

### 6.1 Summary by Wave & Validation Status

| Wave / Group | Scope | Mappings Count | Observations (`utility_dashboard_test`) | Status & Action |
|---|---|---:|---:|---|
| **Baseline (Pilot Complete)** | `4` meters (`2`, `4`, `16`, `21`) × `5` AVG fields | `20` | **`470`** *(already persisted)* | **Keep unchanged** (verified `valid` canonical samples) |
| **Wave 1 (Confirmed Expansion)** | `27` clean meters (`3`, `5..15`, `17..20`, `22..30`, `95`, `98`) × `5` AVG fields (`ActivePowerAVG`, `ReactivePowerAVG`, `ApparentPowerAVG`, `PowerFactorAVG`, `Frequency`) | `135` | **`+2,850`** | **Proposed — Ready after mapping approval** (total AVG5 = `3,320` across all `31` clean meters) |
| **Wave 2 (Pending Confirmations)** | All `31` clean meters × `EnergyConsumption` (`kWh`), `CurrentAVG` (`A`), `VoltageP2NAVG` (`V`), `VoltageP2PAVG` (`V`) | `124` | **`+2,656`** (`664` each) | **Proposed — Conditional on engineering sign-off** (reset policy + separate `voltage_p2n`/`voltage_p2p` codes) |
| **Wave 3 (Optional Diagnostics)** | All `31` clean meters × per-phase (`R/Y/B`), `THD_*`, `PhaseAngle*`, `Temperature` | Up to `1,054` | **`+22,576`** | **Deferred — Pending UI/diagnostic scope confirmation** |
| **Excluded / Unresolved** | `MDI` (`682` + `25`), `('1', 'APFC_Slitting')` (`1,075`), `""` `value` (`25`) | `0` | **`1,807`** excluded | **Do NOT ingest** (corrupted `MDI`, dead `APFC_Slitting`, ID conflict, blank rows) |
| **Dataset Total** | | | **`30,359`** | `470 + 2,850 + 2,656 + 22,576 + 1,807 = 30,359` exact |

### 6.2 Per-Meter Registration & Observation Matrix (All `34` Pairs)

*Notation: `AVG5` = `ActivePowerAVG -> active_power (kW)`, `ReactivePowerAVG -> reactive_power (kVAr)`, `ApparentPowerAVG -> apparent_power (kVA)`, `PowerFactorAVG -> power_factor (ratio)`, `Frequency -> frequency (Hz)`. `Wave2-4` = `EnergyConsumption -> energy_consumption (kWh)`, `CurrentAVG -> current (A)`, `VoltageP2NAVG -> voltage_p2n* (V)`, `VoltageP2PAVG -> voltage_p2p* (V)` (`*`proposed parameter codes).*

| Meter ID | Meter Name | Wave 1 (`AVG5`) Status & Obs | Wave 2 Core 4 Obs (`Energy/I/V`) | Wave 3 Phase/THD/Angle/Temp Obs | Excluded (`MDI` / Conflict / `value`) | Key Quality Notes & Recommended Action |
|---|---|---|---:|---:|---:|---|
| `2` | `Plant_SSC_1` | **Confirmed (`125` persisted)** | `100` (`25`×4) | `850` | `25` (`MDI`) | Keep `AVG5` mapped; propose Wave 2 (`MDI` has `3` drops to `0.0`) |
| `4` | `EOT-5/6/7` | **Confirmed (`125` persisted)** | `100` (`25`×4) | `850` | `25` (`MDI`) | Keep `AVG5` mapped; propose Wave 2 |
| `16` | `WBL_1_Coil_Feed_Line` | **Confirmed (`95` persisted)** | `76` (`19`×4) | `646` | `25` (`MDI`) | Keep `AVG5` mapped (`-0.0329` kW valid); `6`h gap `20:00Z..01:00Z`; `MDI` drops to `0.0` & collides with `id=1` |
| `21` | `Tool_Room` | **Confirmed (`125` persisted)** | `100` (`25`×4) | `850` | `25` (`MDI`) | Keep `AVG5` mapped (`6` legitimate `0.0` kW idle points) |
| `3` | `Slitting_Line` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; `THD_CurrentB` up to `127.3%` |
| `5` | `PBL_2` | Proposed Wave 1 (`105`) | `84` | `714` | `21` (`MDI`) | Register meter + map `AVG5`; `4`h gap `22:00Z..01:00Z` |
| `6` | `PBL_1` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; exclude `MDI` (identical copy of `EnergyConsumption`) |
| `7` | `New_office_light` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; healthy lighting panel (`net 20.91` kWh) |
| `8` | `Piler_Magnet_1&2` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; `8` missing timestamps (`08..09Z`, `20..01Z`) |
| `9` | `Unico_Drive_System` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; same `8`-hour gap |
| `10` | `Lighiting_Panel` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter (preserve exact source name) + map `AVG5`; same `8`-hour gap |
| `11` | `EOT-08` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; same `8`-hour gap |
| `12` | `Press_400_Ton` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; same `8`-hour gap |
| `13` | `MCC_1_Panel` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; same `8`-hour gap |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter (preserve exact source name) + map `AVG5`; same `8`-hour gap |
| `15` | `Uncoiler+Leveller` | Proposed Wave 1 (`85`) | `68` | `578` | `17` (`MDI`) | Register meter + map `AVG5`; same `8`-hour gap |
| `17` | `WBL_1_Press_500T` | Proposed Wave 1 (`95`) | `76` | `646` | `25` (`MDI`) | Register meter + map `AVG5`; `6`h gap (`20..01Z`); exclude `MDI` (`0.0` during gap) |
| `18` | `WBL_1_Feeder` | Proposed Wave 1 (`95`) | `76` | `646` | `25` (`MDI`) | Register meter + map `AVG5`; `6`h gap; `THD_CurrentB` spike `1590.84%` |
| `19` | `WBL_AC_Panel` | Proposed Wave 1 (`95`) | `76` | `646` | `25` (`MDI`) | Register meter + map `AVG5`; `6`h gap; exclude `MDI` |
| `20` | `WBL_Magnetic_stacker` | Proposed Wave 1 (`95`) | `76` | `646` | `25` (`MDI`) | Register meter + map `AVG5`; `6`h gap; exclude `MDI` |
| `22` | `Shade_Light` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; `V_P2N` dips to `150.41V` at `04:00Z` |
| `23` | `EH_1` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; exclude erratic `MDI` (`11` zeros + flips to `69,373.5`) |
| `24` | `MBL` | Proposed Wave 1 (`80`) | `64` | `544` | `0` (`MDI` absent) | Register meter + map `AVG5`; `9`h gap (`17..01Z`); no `MDI` field |
| `25` | `NBL_02` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5` |
| `26` | `EOT-2/4` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5` |
| `27` | `EOT-1/3` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5` |
| `28` | `Air_Compressor_(SSC-1)` | Proposed Wave 1 (`105`) | `84` | `714` | `25` (`MDI`) | Register meter + map `AVG5`; `4`h gap (`22..01Z`); exclude `MDI` (`0.0` during gap) |
| `29` | `NBL_01` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; `13` tiny negative `ActivePowerAVG` (`>= -0.0010` kW) |
| `30` | `CTL` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; `16` tiny negative `ActivePowerAVG` (`>= -0.0014` kW) |
| `95` | `Utility_SSC_2` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; `MDI` drops once to `0.0` (`05:00Z`) |
| `98` | `Utility_SSC_1` | Proposed Wave 1 (`125`) | `100` | `850` | `25` (`MDI`) | Register meter + map `AVG5`; highest load (`263.39` kW, `1,914.50` kWh); `MDI` drops once (`20:00Z`) |
| `1` | `APFC_Slitting` | **Excluded** | Excluded | Excluded | `1,075` (43 fields) | Permanently `0.0`/frozen (`PF=-1.0`, `199517.8` kWh) + ID `1` collision; verify field status |
| `1` | `WBL_1_Coil_Feed_Line` | **Excluded** | Excluded | Excluded | `25` (`MDI`) | Mislabeled `MDI` tag collision with meter `16`; reject/quarantine |
| `""` | `""` | **Excluded** | Excluded | Excluded | `25` (`value`) | Missing identity & empty `value=""`; permanently exclude |

---

## 7. Remaining Engineering Clarifications Required

Before moving beyond Wave 1 (`AVG5`) expansion, obtain written engineering sign-off on:
1. **Plant 2011 Electrical SLD & `include_in_plant_total`:** Which meters are main utility incomers (`Utility_SSC_1`, `Utility_SSC_2`, `Plant_SSC_1`?) vs sub-feeders/panel meters, so plant totals never double-count.
2. **Cumulative `EnergyConsumption` Rules:** Reset/rollover policy (`register_max_value` vs `monotonic_no_wrap`) and whether `cumulative_register_intervals` should compute multi-hour deltas across gaps (`5`, `8..15`, `16..20`, `24`, `28`) or mark bridged gaps.
3. **Voltage Parameter Selection:** Whether to register both `VoltageP2NAVG` and `VoltageP2PAVG` (requiring two `MeasurementParameter` codes such as `voltage_p2n` and `voltage_p2p`) or standardize on one.
4. **Phase-Level & Diagnostic Fields:** Operational necessity of `R/Y/B` phase currents/powers/voltages, `THD_*` (`%`), `PhaseAngle*` (`deg`), and `Temperature` (`°C`).
5. **`MDI` Register Investigation & Meter `1` Status:** Confirm what physical register `MDI` reads on these meter models, resolve the `meter_id=1` tag conflict (`APFC_Slitting` vs `WBL_1_Coil_Feed_Line`), and confirm whether `APFC_Slitting` is out of service.
6. **Live Polling Cadence & Thresholds:** Expected polling interval and `freshness_stale_seconds` / `offline_timeout_seconds` once live InfluxDB acquisition begins (currently `NULL` on all `meter_parameters`).

---

## 8. Recommended Next Implementation Stage

Execute expansion in two clean, controlled stages after your approval:
1. **Milestone 5D (Wave 1 Master Data & Controlled Ingestion — Pending Approval):**
   - Register the **`27` clean unregistered meters** under Plant `2011` (`include_in_plant_total=False`, `parent_meter_id=None`, `scope_type="area"`).
   - Register `135` `meter_parameters` and `135` verified `meter_parameter_mappings` for the `5` engineering-validated AVG parameters (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`).
   - Run controlled `--mode dry-run` then `--mode persist` (via explicit replay/expansion script) to ingest the **`2,850` additional observations** into `utility_dashboard_test` while leaving the existing `470` pilot observations deduplicated/intact (`total = 3,320` samples across `31` meters) and excluding `1,807` invalid/conflict/dead-meter rows plus unconfirmed Wave 2/3 fields.
2. **Milestone 5E / Frontend Integration (After Wave 1 Ingestion + Confirmations):**
   - Wire the existing React dashboard to the Milestone 5B2 `/api/v1/telemetry/...` endpoints for live Plant 2011 meter charts across all `31` active meters.
   - Add Wave 2 (`EnergyConsumption`, `CurrentAVG`, `VoltageP2N/P2PAVG`) once items #1–3 in Section 7 are confirmed.

---

## 9. Confirmation of Read-Only Execution

Confirmed directly against the repository and database:
- **Database (`utility_dashboard_test`):** Unmodified (`0006_telemetry_persistence`, `4` meters, `20` meter parameters, `20` mappings, `1` ingestion job, `470` source observations, `470` canonical samples, `0` cumulative intervals, `0` quarantine rows).
- **Application Code & API Routes:** Unmodified.
- **CSV & JSON Dataset Files:** Unmodified.
- **Git State:** Uncommitted deliverable created (`docs/milestone_5C_plant2011_data_expansion_assessment.md` only); zero commits or pushes performed.
