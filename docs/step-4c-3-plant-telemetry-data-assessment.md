# Step 4C.3 – Plant 2011 Telemetry Data Assessment and Profiling Report

**Assessment Date:** 2026-12-21  
**Assessment Scope:** Strictly read-only profiling of actual Plant `2011` InfluxDB export (`CSV` + metadata `JSON`) against existing backend master-data and telemetry contracts.  
**Live InfluxDB Status:** Not connected, not queried, and **not validated**.

---

## 1. Executive Summary

This report documents a programmatic, read-only assessment of a 24-hour `hourly_last_per_field_and_tag_set` export from InfluxDB bucket `NMPL_COMPLEX_EMS` (measurement `ENERGY_DATA/2011`, plant `2011`) spanning `2026-12-20T08:00:00Z` through `2026-12-21T07:08:26Z`.

Key findings:

- **Dataset Integrity & Format:** The CSV contains **30,359 data rows** across **25 UTC timestamps** (`24` whole-hour slots plus the partial `07:08:26Z` end boundary) and **45 distinct `field` names**, matching the companion JSON metadata (`row_count = 30359`, `fields` length `45`, `csv_columns` length `7`) with zero schema discrepancies, zero timestamp parse errors, and zero duplicate `(time_utc, meter_id, field)` keys. The JSON file is a `1,349`-byte metadata manifest, not a row-level export.
- **Meter Identity & Raw Export Tag Hygiene:** Applying the confirmed identification (`meter_id = 1` → `APFC_Slitting`; `meter_id = 16` → `WBL_1_Coil_Feed_Line`), the dataset represents **32 logical meters** (`1–30`, `95`, `98`). However, raw export tags exhibit two artifacts requiring engineering confirmation before automated mapping:
  1. `25` rows carry blank `meter_id`, blank `meter_name`, `field = "value"`, empty `value`, and `{}` tags.
  2. `25` rows for field `MDI` (`240301.7969` constant) carry `meter_id = "1"` combined with `meter_name = "WBL_1_Coil_Feed_Line"`, leaving `(1, APFC_Slitting)` with 43 fields (no `MDI`), while `(16, WBL_1_Coil_Feed_Line)` carries all 44 fields including its own `MDI` series (`927064.8125–927211.4375`, dropping to `0.0` during `19:00Z–01:00Z`).
- **Continuity & Nighttime Gaps:** Only **17** of the 32 logical meters emit core electrical fields at all 25 timestamps. **15** meters (`5`, `8–15`, `16–20`, `24`, `28`) show contiguous multi-hour telemetry absences clustered inside `2026-12-20T17:00Z–2026-12-21T01:00Z` (and `08:00Z–09:00Z` for meters `8–15`). On meters `16–20` and `28`, `MDI` continues emitting `0.0` rows while all other 43 fields stop emitting rows altogether.
- **`EnergyConsumption` Behavior:** Present on all 32 logical meters (`689` rows, `0` nulls, `0` zeros, `0` negatives) and monotonically non-decreasing (`0` negative deltas across `657` consecutive transitions). Unit scaling (`kWh` vs `Wh` vs unscaled CT/PT), cumulative register semantics, and official KPI calculation rules remain **unconfirmed** and must not be assumed before engineering sign-off.
- **Backend Compatibility Gaps:** Existing seeded `MeasurementParameter` definitions cover aggregate electricity concepts (`energy_consumption`, `active_power`, `apparent_power`, `maximum_demand`, `voltage`, `current`, `power_factor`, `frequency`), whereas real plant data includes **signed negative `PowerFactor*` readings (`981` non-`-1.0` rows across `21` meters)** that would be rejected by the current seeded `power_factor` `min_valid_value = 0`, anomalous cumulative-scale `MDI` values (up to `2,490,627.75`, with `0.0` dropouts and dual-series jumps on `EH_1`), negative `ActivePower*`/`ReactivePower*`, high low-load `THD_*`, and unseeded per-phase / reactive / phase-angle / harmonic / temperature parameters. Furthermore, **no parent-child electrical topology or plant-total inclusion rules exist in the export**.

---

## 2. Dataset Overview

### 2.1 Source Files & Structural Comparison

| Artifact | Path (relative to repo root) | Size | Role | Schema Match vs CSV |
|---|---|---:|---|---|
| Data CSV | `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv` | 3,913,388 bytes | Hourly-last time-series rows (`30,360` lines = `1` header + `30,359` rows) | Authoritative row data |
| Metadata JSON | `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json` | 1,349 bytes | Export manifest (`plant_id`, `bucket`, `measurement`, `aggregation`, `row_count`, `meter_count`, `fields`, `csv_columns`) | **Exact match** on `row_count` (`30359`), `fields` (`45`), and `csv_columns` (`7`) |

Supporting meter-by-field availability CSV generated alongside this report: [step-4c-3-meter-field-availability.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-3-meter-field-availability.csv).

### 2.2 Aggregate Metrics

| Metric | Observed Value | Notes |
|---|---:|---|
| Total CSV data rows | `30,359` | Matches JSON `row_count: 30359` |
| Total meter-identified rows | `30,334` | `meter_id` non-empty and `meter_name` non-empty |
| Records missing `meter_id` / `meter_name` | `25` | All `field = "value"`, empty `value`, `other_tags_json = "{}"`, one per timestamp |
| Distinct non-empty `meter_id` values | `32` | `1–30`, `95`, `98` |
| Distinct non-empty `meter_name` values | `32` | Consistent 1:1 logical mapping with clarified IDs `1` and `16`, subject to the 25 `MDI` tag-anomaly rows noted in Section 3 |
| JSON `meter_count` manifest value | `33` | Reflects `33` non-empty `(meter_id, meter_name)` tag sets (or `32` IDs + blank/tag split) in the export |
| Distinct `field` names | `45` | `44` numeric telemetry fields + `1` blank-row placeholder field named `"value"` |
| Distinct `measurement` values | `1` | `ENERGY_DATA/2011` (`30,359` rows) |
| Distinct `time_utc` timestamps | `25` | `0` unparseable timestamps; `100%` UTC `Z`-suffixed ISO-8601 |
| Earliest `time_utc` | `2026-12-20T08:00:00Z` | Export query `start_utc_inclusive` is `2026-12-20T07:08:26Z` |
| Latest `time_utc` | `2026-12-21T07:08:26Z` | Export query `end_utc_exclusive` is `2026-12-21T07:08:26Z` (`506s` after `07:00:00Z`) |
| Duplicate `(time_utc, meter_id, field)` keys | `0` | Also `0` duplicates on full tag tuple `(time_utc, measurement, meter_id, meter_name, field, other_tags_json)` |

### 2.3 Measurement & Tag Structure

- **InfluxDB Bucket (from JSON manifest):** `NMPL_COMPLEX_EMS`
- **Measurement:** `ENERGY_DATA/2011` on every row (`30,359 / 30,359`).
- **CSV Columns:** `time_utc`, `measurement`, `meter_id`, `meter_name`, `field`, `value`, `other_tags_json`.
- **`other_tags_json` Payloads:**
  - `30,334` rows: `{"companyId": "JBMGroup", "plantId": "2011"}`
  - `25` rows (unidentified rows): `{}`
- **Absent Metadata:** No tags or attributes exist in the export for utility type, voltage tier, panel/feeder hierarchy (`parent_meter_id`), area/department, equipment asset ID, CT/PT ratio, engineering units, or meter role (`plant_total` vs sub-feeder).

---

## 3. Meter Inventory

### 3.1 Clarified Identity Rule & Raw Tag-Set Observation

Per confirmed project clarification:

- **`meter_id = 1`** identifies **`APFC_Slitting`**.
- **`meter_id = 16`** identifies **`WBL_1_Coil_Feed_Line`**.

These are two distinct logical meters (`1` and `16`), **not** a duplicate-ID conflict.

At the raw InfluxDB tag level, however, an export tag anomaly exists specifically on field `MDI`:

- `(meter_id="1", meter_name="APFC_Slitting")` emits `43` fields across `25` timestamps (`1,075` rows) and **omits `MDI`**.
- `(meter_id="1", meter_name="WBL_1_Coil_Feed_Line")` appears on **25 rows exclusively for `field="MDI"`** with a constant value of `240301.7969`.
- `(meter_id="16", meter_name="WBL_1_Coil_Feed_Line")` emits `43` core fields across `19` timestamps (`817` rows) **plus its own `MDI` series** across `25` timestamps (`927064.8125–927211.4375`, `0.0` during `19:00Z–01:00Z`, totaling `842` rows).

Because `(1, WBL_1_Coil_Feed_Line)` carries `MDI = 240301.7969` while `(16, WBL_1_Coil_Feed_Line)` carries `MDI = 927064.8125–927211.4375`, ingestion mapping must NOT guess which logical meter owns that `240301.7969` `MDI` series without engineering verification of the InfluxDB tag writer (e.g., Node-RED/Modbus mapping).

### 3.2 Complete Logical Meter Inventory (32 Meters + 1 Unidentified Blank Group)

| `meter_id` | Clarified `meter_name` | CSV Rows | Distinct Fields | Distinct Timestamps | Earliest Timestamp | Latest Timestamp | Coverage & Key Observations |
|---|---|---:|---:|---:|---|---|---|
| `1` | `APFC_Slitting` | `1,075` (+`25`* ) | `43` (+`MDI`*) | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | **Electrically frozen:** V/I/Hz/P/Q/S/Angle/THD all `0.0`, `PF* = -1.0`, `EnergyConsumption = 199517.8` constant; only `Temperature` (`24–31`) varies. *See `1 / WBL_1_Coil_Feed_Line` `MDI` anomaly above. |
| `2` | `Plant_SSC_1` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `MDI` drops to `0.0` at 3 timestamps (`16:00Z`, `05:00Z`, `07:00Z`). |
| `3` | `Slitting_Line` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; negative `PowerFactorAVG` (`24/25`) and negative `ReactivePower*`. |
| `4` | `EOT-5/6/7` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps. |
| `5` | `PBL_2` | `924` | `44` | `21` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Missing 4 consecutive hours (`2026-12-20T22:00Z–2026-12-21T01:00Z`). |
| `6` | `PBL_1` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `EnergyConsumption` and `MDI` share identical start/end values (`1743446.0–1743760.0`). |
| `7` | `New_office_light` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `PowerFactorAVG < 0` on `25/25` timestamps. |
| `8` | `Piler_Magnet_1&2` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `9` | `Unico_Drive_System` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `10` | `Lighiting_Panel` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps); note source spelling `"Lighiting_Panel"`. |
| `11` | `EOT-08` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `12` | `Press_400_Ton` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `13` | `MCC_1_Panel` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps); note `"MMC_2..."` source spelling. |
| `15` | `Uncoiler+Leveller` | `748` | `44` | `17` | `2026-12-20T10:00:00Z` | `2026-12-21T07:08:26Z` | Missing `08:00Z–09:00Z` and `20:00Z–01:00Z` (8 timestamps). |
| `16` | `WBL_1_Coil_Feed_Line` | `842` | `44` | `25` (`19` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `20:00Z–01:00Z` (6 slots); `MDI` present at all 25 slots (`0.0` at `19:00Z–01:00Z`). Plus 25 `MDI` rows mis-tagged `meter_id=1`. |
| `17` | `WBL_1_Press_500T` | `842` | `44` | `25` (`19` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `20:00Z–01:00Z` (6 slots); `MDI` at all 25 slots (`0.0` at `19:00Z–01:00Z`). |
| `18` | `WBL_1_Feeder` | `842` | `44` | `25` (`19` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `20:00Z–01:00Z` (6 slots); `MDI` at all 25 slots (`0.0` at `19:00Z–01:00Z`); max `THD_CurrentB = 1590.84`. |
| `19` | `WBL_AC_Panel` | `842` | `44` | `25` (`19` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `20:00Z–01:00Z` (6 slots); `MDI` at all 25 slots (`0.0` at `19:00Z–01:00Z`); `PowerFactorAVG < 0` on `19/19`. |
| `20` | `WBL_Magnetic_stacker` | `842` | `44` | `25` (`19` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `20:00Z–01:00Z` (6 slots); `MDI` at all 25 slots (`0.0` at `19:00Z–01:00Z`). |
| `21` | `Tool_Room` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps. |
| `22` | `Shade_Light` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps. |
| `23` | `EH_1` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `MDI` alternates with `69373.5`/`69382.75` and `0.0` (`11` zeros); `PowerFactorAVG < 0` on `25/25`. |
| `24` | `MBL` | `688` | `43` | `16` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Missing `MDI` completely (`43` fields); missing `17:00Z–01:00Z` (9 consecutive timestamps). |
| `25` | `NBL_02` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `PowerFactorAVG < 0` on `23/25`. |
| `26` | `EOT-2/4` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps. |
| `27` | `EOT-1/3` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps. |
| `28` | `Air_Compressor_(SSC-1)` | `928` | `44` | `25` (`21` core) | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Core 43 fields missing `22:00Z–01:00Z` (4 slots); `MDI` at all 25 slots (`0.0` at `21:00Z–01:00Z`). |
| `29` | `NBL_01` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; low negative `ActivePowerAVG` (`13/25`, min `-0.001`). |
| `30` | `CTL` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; negative `ActivePowerAVG` (`16/25`, min `-0.0014`). |
| `95` | `Utility_SSC_2` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `MDI` drops to `0.0` at `05:00Z`. |
| `98` | `Utility_SSC_1` | `1,100` | `44` | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Full 44 fields / 25 timestamps; `MDI` drops to `0.0` at `20:00Z`. |
| *(empty)* | *(empty)* | `25` | `1` (`value`) | `25` | `2026-12-20T08:00:00Z` | `2026-12-21T07:08:26Z` | Unidentified empty-tag rows (`field="value"`, `value=""`, `other_tags_json="{}"`). |

Total rows check: `1075 + 25 + 15*1100 + 924 + 8*748 + 5*842 + 688 + 928 + 25 = 30,359`.

---

## 4. Meter-Wise Parameter Availability Matrix

Because there are `32` meters × `45` fields, the full numeric matrix (row count per `(meter_id, meter_name)` × field) is exported in [step-4c-3-meter-field-availability.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-3-meter-field-availability.csv).

Summarized by availability tier:

| Tier | Meters Included | `43` Core Electrical Fields | `MDI` Field | `value` Field |
|---|---|---|---|---|
| **Tier A – Complete (`25/25` timestamps)** | `2, 3, 4, 6, 7, 21, 22, 23, 25, 26, 27, 29, 30, 95, 98` (15 meters) | `25/25` | `25/25` (with `0.0` dropouts on `2, 23, 95, 98`) | `0` |
| **Tier B – Complete core, missing `MDI`** | `1 (APFC_Slitting)` | `25/25` (electrically frozen except `Temperature`) | `0` under `APFC_Slitting` (`25` under `(1, WBL_1_Coil_Feed_Line)`) | `0` |
| **Tier C – Split `MDI` (`25`) vs Core (`21`)** | `28 (Air_Compressor_(SSC-1))` | `21/25` (absent `22:00Z–01:00Z`) | `25/25` (`0.0` at `21:00Z–01:00Z`) | `0` |
| **Tier D – Night gap (`21/25` all 44 fields)** | `5 (PBL_2)` | `21/25` (absent `22:00Z–01:00Z`) | `21/25` | `0` |
| **Tier E – Split `MDI` (`25`) vs Core (`19`)** | `16, 17, 18, 19, 20` (5 WBL meters) | `19/25` (absent `20:00Z–01:00Z`) | `25/25` (`0.0` at `19:00Z–01:00Z`) | `0` |
| **Tier F – Dual gap (`17/25` all 44 fields)** | `8, 9, 10, 11, 12, 13, 14, 15` (8 meters) | `17/25` (absent `08:00Z–09:00Z`, `20:00Z–01:00Z`) | `17/25` | `0` |
| **Tier G – Extended gap, no `MDI`** | `24 (MBL)` | `16/25` (absent `17:00Z–01:00Z`) | `0` | `0` |
| **Unidentified blank rows** | `(empty, empty)` | `0` | `0` | `25` empty values |

**Cross-meter totals:** Every one of the `43` non-`MDI` electrical/temperature fields appears on exactly **32 meters / 689 rows** (`15*25 + 1*25 + 1*21 + 1*21 + 5*19 + 8*17 + 1*16 = 689`). `MDI` appears on **707 rows** (`15*25 + 1*25 [mis-tagged] + 1*25 + 1*21 + 5*25 + 8*17 = 707`).

---

## 5. Parameter Classification & Numeric Profiling

No engineering units exist anywhere in the CSV or JSON manifest. Accordingly, **Observed Source Field**, **Candidate Backend Parameter**, and **Unverified Engineering Unit / Semantics** are kept strictly separate below.

All `30,334` non-empty rows parse cleanly as finite `Decimal` values (`0` non-numeric, `0` `NaN`/`Inf`). Only the `25` `field="value"` rows are empty strings.

| Group / Field Name | Rows | Meters | Zeros | Negatives | Distinct | Min | Max | Mean | Candidate Backend Concept & Evidence Note |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Energy & Demand** | | | | | | | | | |
| `EnergyConsumption` | 689 | 32 | 0 | 0 | 602 | `57486.85` | `5275248.0` | `783525.424978` | Candidate: `energy_consumption` (`kWh` vs `Wh` vs unscaled **unverified**). Monotonic register-like. |
| `MDI` | 707 | 31* | 56 | 0 | 570 | `0.0` | `2490627.75` | `677420.358315` | **Ambiguous:** Name suggests Maximum Demand Indicator, but magnitude (`10^3–2.49×10^6`) behaves like a cumulative energy/VAh counter with `0.0` dropouts. *31 logical meters + `(1, WBL_1_Coil_Feed_Line)`. |
| **Active Power** | | | | | | | | | |
| `ActivePowerAVG` | 689 | 32 | 31 | 30 | 629 | `-0.0329` | `263.387` | `11.902645` | Candidate: `active_power` (unit likely `kW` or `W` **unverified**; sum of `R+Y+B` ~ `AVG`). |
| `ActivePowerR` | 689 | 32 | 29 | 38 | 618 | `-0.0089` | `80.593` | `3.854818` | Phase R active power (no seeded per-phase parameter). |
| `ActivePowerY` | 689 | 32 | 56 | 81 | 569 | `-0.0208` | `92.186` | `4.070240` | Phase Y active power (no seeded per-phase parameter). |
| `ActivePowerB` | 689 | 32 | 45 | 54 | 600 | `-0.3763` | `90.607` | `3.977438` | Phase B active power (no seeded per-phase parameter). |
| **Apparent Power** | | | | | | | | | |
| `ApparentPowerAVG` | 689 | 32 | 25 | 0 | 644 | `0.0` | `279.414` | `13.678992` | Candidate: `apparent_power` (unit likely `kVA` **unverified**). |
| `ApparentPowerR` | 689 | 32 | 27 | 0 | 629 | `0.0` | `86.202` | `4.481017` | Phase R apparent power. |
| `ApparentPowerY` | 689 | 32 | 34 | 0 | 567 | `0.0` | `95.942` | `4.585992` | Phase Y apparent power. |
| `ApparentPowerB` | 689 | 32 | 30 | 0 | 612 | `0.0` | `97.564` | `4.637325` | Phase B apparent power. |
| **Reactive Power** | | | | | | | | | |
| `ReactivePowerAVG` | 689 | 32 | 26 | 274 | 633 | `-103.1062` | `88.117` | `4.528003` | No seeded parameter (`kVAr` **unverified**; bidirectional +/-). |
| `ReactivePowerR` | 689 | 32 | 31 | 297 | 628 | `-33.3919` | `29.09` | `1.490681` | No seeded parameter. |
| `ReactivePowerY` | 689 | 32 | 58 | 259 | 563 | `-34.2768` | `24.48` | `1.395522` | No seeded parameter. |
| `ReactivePowerB` | 689 | 32 | 35 | 259 | 605 | `-35.4374` | `34.546` | `1.642761` | No seeded parameter. |
| **Current** | | | | | | | | | |
| `CurrentAVG` | 689 | 32 | 25 | 0 | 651 | `0.0` | `386.2583` | `19.301317` | Candidate: `current` (unit likely `A` **unverified**). |
| `CurrentR` | 689 | 32 | 25 | 0 | 647 | `0.0` | `361.434` | `19.066822` | Phase R current. |
| `CurrentY` | 689 | 32 | 25 | 0 | 622 | `0.0` | `397.372` | `19.497381` | Phase Y current. |
| `CurrentB` | 689 | 32 | 25 | 0 | 638 | `0.0` | `399.969` | `19.339748` | Phase B current. |
| **Voltage (Phase-to-Neutral & Phase-to-Phase)** | | | | | | | | | |
| `VoltageP2NAVG` | 689 | 32 | 25 | 0 | 663 | `0.0` | `244.9504` | `225.468988` | Candidate: `voltage` (P2N ~230 V nominal; `0.0` exclusively on meter `1`). |
| `VoltageP2NR` | 689 | 32 | 25 | 0 | 664 | `0.0` | `244.2236` | `226.989300` | Phase R-N voltage. |
| `VoltageP2NY` | 689 | 32 | 25 | 0 | 662 | `0.0` | `245.6336` | `220.676455` | Phase Y-N voltage. |
| `VoltageP2NB` | 689 | 32 | 25 | 0 | 662 | `0.0` | `246.3657` | `228.742738` | Phase B-N voltage. |
| `VoltageP2PAVG` | 689 | 32 | 25 | 0 | 664 | `0.0` | `424.2598` | `391.291914` | Line-to-line voltage (~400–415 V nominal; distinct from P2N). |
| `VoltageP2PR` | 689 | 32 | 25 | 0 | 665 | `0.0` | `424.9198` | `388.585460` | Line-to-line voltage (R-Y / phase label per meter spec). |
| `VoltageP2PY` | 689 | 32 | 25 | 0 | 664 | `0.0` | `425.3268` | `390.307787` | Line-to-line voltage. |
| `VoltageP2PB` | 689 | 32 | 25 | 0 | 665 | `0.0` | `422.5327` | `394.982500` | Line-to-line voltage. |
| **Power Factor** | | | | | | | | | |
| `PowerFactorAVG` | 689 | 32 | 0 | 285 | 387 | `-1.0` | `1.0` | `0.172257` | Candidate: `power_factor` (`ratio` in `[-1, 1]`; signed convention conflicts with seeded `min=0`). |
| `PowerFactorR` | 689 | 32 | 0 | 321 | 418 | `-1.0` | `1.0` | `0.082961` | Phase R signed PF. |
| `PowerFactorY` | 689 | 32 | 0 | 227 | 368 | `-1.0` | `1.0` | `0.259916` | Phase Y signed PF. |
| `PowerFactorB` | 689 | 32 | 0 | 248 | 365 | `-1.0` | `1.0` | `0.251183` | Phase B signed PF. |
| **Frequency, Phase Angles, THD & Temperature** | | | | | | | | | |
| `Frequency` | 689 | 32 | 25 | 0 | 171 | `0.0` | `50.091` | `48.200152` | Candidate: `frequency` (~50 Hz nominal; `0.0` exclusively on meter `1`). |
| `PhaseAngle12` | 689 | 32 | 25 | 0 | 347 | `0.0` | `294.3831` | `137.526657` | No seeded parameter (`deg` **unverified**). |
| `PhaseAngle23` | 689 | 32 | 25 | 0 | 335 | `0.0` | `332.336` | `138.713620` | No seeded parameter (`deg` **unverified**). |
| `PhaseAngle31` | 689 | 32 | 25 | 0 | 351 | `0.0` | `240.9174` | `131.835754` | No seeded parameter (`deg` **unverified**). |
| `THD_CurrentR` | 689 | 32 | 79 | 0 | 582 | `0.0` | `396.65` | `37.933295` | No seeded parameter (`%` **unverified**; values >100% present). |
| `THD_CurrentY` | 689 | 32 | 138 | 0 | 531 | `0.0` | `344.51` | `37.391945` | No seeded parameter (`%` **unverified**; values >100% present). |
| `THD_CurrentB` | 689 | 32 | 122 | 0 | 548 | `0.0` | `1590.84` | `40.177533` | No seeded parameter (`%` **unverified**; max `1590.84`). |
| `THD_PowerR` | 689 | 32 | 181 | 0 | 225 | `0.0` | `53.5` | `0.926981` | No seeded parameter. |
| `THD_PowerY` | 689 | 32 | 213 | 0 | 234 | `0.0` | `242.85` | `3.196517` | No seeded parameter. |
| `THD_PowerB` | 689 | 32 | 229 | 0 | 211 | `0.0` | `303.04` | `1.631045` | No seeded parameter. |
| `THD_VoltageR` | 689 | 32 | 25 | 0 | 305 | `0.0` | `9.28` | `5.005239` | No seeded parameter (`%` **unverified**). |
| `THD_VoltageY` | 689 | 32 | 50 | 0 | 301 | `0.0` | `8.92` | `4.839637` | No seeded parameter (`%` **unverified**). |
| `THD_VoltageB` | 689 | 32 | 25 | 0 | 305 | `0.0` | `8.95` | `4.843701` | No seeded parameter (`%` **unverified**). |
| `Temperature` | 689 | 32 | 0 | 0 | 19 | `21.0` | `39.0` | `32.047896` | No seeded parameter (likely `degC` **unverified**). |
| **Structural Placeholder** | | | | | | | | | |
| `value` | 25 | 0 | 0 | 0 | 0 | — | — | — | `25` empty strings on blank-tag rows (`meter_id=""`). Not a physical sensor parameter. |

---

## 6. Timestamp & Continuity Assessment

### 6.1 Aggregation Semantics & Temporal Limits

- **Aggregation Type:** `hourly_last_per_field_and_tag_set` (`last reading per field and tag set in each UTC hour`).
- **Observed Timestamps:** `25` distinct UTC timestamps:
  - `24` top-of-hour points from `2026-12-20T08:00:00Z` through `2026-12-21T07:00:00Z` (consecutive delta = `3,600s` for `23` steps).
  - `1` partial trailing boundary point at `2026-12-21T07:08:26Z` (`506s` after `07:00:00Z`, aligning with `end_utc_exclusive = 2026-12-21T07:08:26Z`).
- **Timezone Consistency:** `30,359 / 30,359` timestamps end with `Z` (UTC). No naive timestamps or mixed timezone offsets occur.
- **Hidden Intra-Hour Behavior:** Because the export retains only the *last* sample per hour per `(field, tag set)`:
  - Underlying polling cadence (e.g., 1s, 10s, 1m, 5m) cannot be determined from this dataset.
  - Intra-hour communication dropouts, negative spikes, or meter resets occurring earlier in an hour are invisible unless they persisted at the final sample of that hour.
  - The exported timestamp reflects the *window/bucketed timestamp* (`08:00:00Z`, `09:00:00Z`, ..., except `07:08:26Z`), not necessarily the raw reading timestamp emitted by Modbus/Node-RED; `timestamp_convention` must be confirmed against raw InfluxDB records.

### 6.2 Continuity & Gap Profile Across the 25 Timestamps

Total CSV rows per UTC timestamp drop sharply during nighttime UTC hours (`20:00Z` to `01:00Z`):

- `08:00Z–09:00Z`: `1,056` rows/hour (meters `8–15` absent)
- `10:00Z–16:00Z`: `1,408` rows/hour (**peak attendance**, all 32 meters reporting)
- `17:00Z–19:00Z`: `1,365` rows/hour (`24 (MBL)` absent)
- `20:00Z–21:00Z`: `798` rows/hour (`8–15`, `16–20` core fields, and `24` absent)
- `22:00Z–01:00Z`: `711` rows/hour (`5`, `8–15`, `16–20` core fields, `24`, and `28` core fields absent)
- `02:00Z–07:08:26Z`: `1,408` rows/hour (full recovery across all 32 meters)

**Impact on `telemetry_freshness.py` (`expected_interval_seconds`, `freshness_stale_seconds`, `offline_timeout_seconds`):**

1. Using hourly-last exports makes sub-hourly freshness evaluation impossible; real `freshness_stale_seconds` and `offline_timeout_seconds` must be calibrated against raw InfluxDB ingestion cadence, not this hourly aggregate.
2. Notice meters `16–20` and `28`: `MDI` continues emitting `0.0` rows throughout `19:00Z–01:00Z` / `21:00Z–01:00Z` even while the other 43 fields stop reporting. If `MDI` zero-dropouts are treated as "valid" heartbeats without parameter-level validation, a stopped/disconnected meter parameter would appear `fresh` when core parameters are `offline`. Evaluating freshness *per `MeterParameter`* cleanly detects this split.

---

## 7. Data Quality Findings

1. **Unidentified Blank-Tag Records (`25` rows):** Every timestamp contains one row with `meter_id=""`, `meter_name=""`, `field="value"`, `value=""`, `other_tags_json="{}"`. These must be rejected/quarantined at adapter/mapping resolution rather than mapped to a meter.
2. **Zero Non-Numeric / Non-Finite Values (`0` rows):** Aside from the `25` empty `value` strings above, all `30,334` meter rows parse cleanly as finite `Decimal` values.
3. **Zero Duplicate Keys (`0` rows):** No duplicate `(time_utc, meter_id, field)` tuples occur.
4. **Frozen Electrical Register State on Meter `1` (`APFC_Slitting`):** Across all `25` timestamps, `APFC_Slitting` reports `0.0` for `Current*`, `Voltage*`, `Frequency`, `ActivePower*`, `ApparentPower*`, `ReactivePower*`, `PhaseAngle*`, and `THD_*`, `-1.0` for all `PowerFactor*` fields (`100` rows total = `4 × 25`), and a static `EnergyConsumption = 199517.8`, while `Temperature` varies from `24.0` to `31.0`. This indicates either an isolated/de-energized feeder or frozen electrical meter register with an active cabinet temperature sensor.
5. **Signed Negative Values (Retained Without Auto-Invalidation):**
   - **`PowerFactor*` (`1,081` negative rows total; `981` excluding `-1.0` on meter `1`):** `21` additional meters report negative power factors between `-1.0` and `0` (e.g., `Slitting_Line = -0.912`, `WBL_1_Feeder = -0.457`, `EH_1 = -0.444`, `WBL_AC_Panel = -0.495`). In industrial power meters, negative PF commonly denotes leading (capacitive) PF or 4-quadrant sign convention rather than a corrupted sensor. However, `seed_reference_catalogs.py` currently defines `power_factor` with `min_valid_value = 0` and `max_valid_value = 1`.
   - **`ActivePower*` (`203` negative rows across `AVG: 30, B: 54, R: 38, Y: 81`):** Values range down to `-0.3763` (`WBL_1_Feeder` `ActivePowerB`), with small negative magnitudes such as `-0.0001` to `-0.0329` (`WBL_1_Coil_Feed_Line`, `NBL_01`, `CTL`, `EH_1`, `EOT-1/3`, `EOT-2/4`, `Shade_Light`, etc.). Consistent with the project's signed-preservation rule, these must remain traceable rather than zeroed out.
   - **`ReactivePower*` (`1,089` negative rows across `27` meters, min `-103.1062`):** Expected physical behavior for capacitive/leading or APFC-compensated industrial feeders.
6. **`MDI` Register Dropouts, `EH_1` Dual-Series Jumps & `meter_id=1` Tag Split:**
   - `56` rows of `MDI = 0.0` occur across `10` meters (`2`, `16–20`, `23`, `28`, `95`, `98`), including during periods where core fields continue reading (`Plant_SSC_1`, `Utility_SSC_1`, `Utility_SSC_2`, and `EH_1` at `13:00Z`) and preceding/spanning nighttime gaps on `16–20` and `28`.
   - On `23 (EH_1)`, `MDI` jumps between `~1.888M` and much lower values (`69373.5` at `09:00Z`, `69382.75` at `03:00Z`) and `0.0` (`11` times). Because `69373.5 < 69382.75`, this suggests two interleaved register sources or an unverified tag/device collision on `MDI`, **not** a normal reset.
   - On `(1, WBL_1_Coil_Feed_Line)`, `25` rows emit `MDI = 240301.7969` under `meter_id=1`.
7. **Extreme `THD_Current*` / `THD_Power*` Values (`138` rows `> 100%`):** `THD_CurrentB` reaches `1590.84` on `18 (WBL_1_Feeder)` and `396.65` (`THD_CurrentR`) on `4 (EOT-5/6/7)`. Current THD percentages above 100% typically occur at near-zero fundamental load current, where measurement noise dominates the denominator.
8. **Zero Values Not Misclassified as Missing:** Zero `CurrentAVG`, `ActivePower*`, `ApparentPower*`, and `THD_*` values on non-offline meters are properly represented as explicit numeric `0.0` values distinct from absent timestamps.

---

## 8. Separate `EnergyConsumption` Analysis

> **Confirmation Guard:** Neither the engineering unit (`kWh`, `Wh`, `kVAh`, or unscaled CT/PT register counts) nor the authoritative reading mode / billing-grade status of `EnergyConsumption` is confirmed in the export. Therefore, this section reports **observed numerical behavior only** and **withholds unit assignment and KPI calculation approval**.

- **Overall Coverage:** `689` rows across all **32** logical meters (`0` nulls, `0` zeros, `0` negatives). Global value range: `57,486.85` (`23 / EH_1`) to `5,275,248.0` (`2 / Plant_SSC_1`).
- **Monotonicity:** Across all **657** consecutive intra-meter transitions present in the export, `EnergyConsumption` exhibits **0 negative deltas** (`0` decreases, `0` observed resets, `0` observed rollovers). Every transition is either strictly positive or unchanged (`delta = 0`).

### Meter-by-Meter `EnergyConsumption` Profile

| `meter_id` | `meter_name` | Samples | Start (`time_utc`) | End (`time_utc`) | Net (`End - Start`) | `+` Deltas | `0` Deltas | `-` Deltas | Continuity / Register Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `1` | `APFC_Slitting` | 25 | `199517.8` | `199517.8` | `0.0` | 0 | 24 | 0 | Completely static across entire window |
| `2` | `Plant_SSC_1` | 25 | `5273382.0` | `5275248.0` | `1866.0` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |
| `3` | `Slitting_Line` | 25 | `1552890.0` | `1553143.0` | `253.0` | 16 | 8 | 0 | Non-decreasing, idle flat periods |
| `4` | `EOT-5/6/7` | 25 | `64119.95` | `64167.13` | `47.18` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |
| `5` | `PBL_2` | 21 | `646059.0` | `646204.0` | `145.0` | 20 | 0 | 0 | Bridges 4-hour gap (`22:00Z–01:00Z`) |
| `6` | `PBL_1` | 25 | `1743446.0` | `1743760.0` | `314.0` | 22 | 2 | 0 | Non-decreasing, 25/25 timestamps |
| `7` | `New_office_light` | 25 | `241345.2` | `241366.11` | `20.91` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |
| `8` | `Piler_Magnet_1&2` | 17 | `253142.2` | `253215.61` | `73.41` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `9` | `Unico_Drive_System` | 17 | `90938.8` | `90964.0` | `25.2` | 15 | 1 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `10` | `Lighiting_Panel` | 17 | `140086.7` | `140118.0` | `31.3` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `11` | `EOT-08` | 17 | `157384.3` | `157405.0` | `20.7` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `12` | `Press_400_Ton` | 17 | `503861.5` | `504009.0` | `147.5` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `13` | `MCC_1_Panel` | 17 | `328299.5` | `328388.0` | `88.5` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | 17 | `280289.5` | `280359.5` | `70.0` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `15` | `Uncoiler+Leveller` | 17 | `302832.0` | `302906.0` | `74.0` | 16 | 0 | 0 | Starts `10:00Z`; bridges `20:00Z–01:00Z` |
| `16` | `WBL_1_Coil_Feed_Line` | 19 | `611385.19` | `611523.63` | `138.44` | 18 | 0 | 0 | Bridges 6-hour gap (`20:00Z–01:00Z`) |
| `17` | `WBL_1_Press_500T` | 19 | `561367.31` | `561496.81` | `129.50` | 18 | 0 | 0 | Bridges 6-hour gap (`20:00Z–01:00Z`) |
| `18` | `WBL_1_Feeder` | 19 | `246892.61` | `246934.61` | `42.00` | 18 | 0 | 0 | Bridges 6-hour gap (`20:00Z–01:00Z`) |
| `19` | `WBL_AC_Panel` | 19 | `448331.41` | `448334.5` | `3.09` | 18 | 0 | 0 | Bridges 6-hour gap (`20:00Z–01:00Z`) |
| `20` | `WBL_Magnetic_stacker` | 19 | `166816.2` | `166942.61` | `126.41` | 18 | 0 | 0 | Bridges 6-hour gap (`20:00Z–01:00Z`) |
| `21` | `Tool_Room` | 25 | `70729.45` | `70734.85` | `5.40` | 16 | 8 | 0 | Non-decreasing, 25/25 timestamps |
| `22` | `Shade_Light` | 25 | `550120.19` | `550192.44` | `72.25` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |
| `23` | `EH_1` | 25 | `57486.85` | `57494.0` | `7.15` | 23 | 1 | 0 | Cleanly monotonic unlike `EH_1` `MDI` |
| `24` | `MBL` | 16 | `1157711.0` | `1157824.0` | `113.0` | 14 | 1 | 0 | Bridges 9-hour gap (`17:00Z–01:00Z`) |
| `25` | `NBL_02` | 25 | `376800.91` | `376818.22` | `17.31` | 15 | 9 | 0 | Non-decreasing, 25/25 timestamps |
| `26` | `EOT-2/4` | 25 | `263682.81` | `263729.41` | `46.60` | 20 | 4 | 0 | Non-decreasing, 25/25 timestamps |
| `27` | `EOT-1/3` | 25 | `248482.8` | `248527.0` | `44.20` | 22 | 2 | 0 | Non-decreasing, 25/25 timestamps |
| `28` | `Air_Compressor_(SSC-1)` | 21 | `1488734.5` | `1489178.5` | `444.0` | 20 | 0 | 0 | Bridges 4-hour gap (`22:00Z–01:00Z`) |
| `29` | `NBL_01` | 25 | `1747160.5` | `1747209.5` | `49.0` | 12 | 12 | 0 | Non-decreasing, 25/25 timestamps |
| `30` | `CTL` | 25 | `830982.0` | `831171.0` | `189.0` | 9 | 15 | 0 | Non-decreasing, 25/25 timestamps |
| `95` | `Utility_SSC_2` | 25 | `573587.38` | `574195.81` | `608.43` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |
| `98` | `Utility_SSC_1` | 25 | `2317595.75` | `2319510.25` | `1914.50` | 24 | 0 | 0 | Strictly increasing, 25/25 timestamps |

**Cumulative Calculation Implications:**

- Visually and numerically, `EnergyConsumption` strongly resembles a monotonic cumulative odometer register (`value_semantics = cumulative_register`), with cumulative-like hourly differences of e.g. `~1,866` (`Plant_SSC_1`), `~1,914.5` (`Utility_SSC_1`), `~608.43` (`Utility_SSC_2`), `~444.0` (`Air_Compressor_(SSC-1)`), `~314.0` (`PBL_1`).
- However, on **15 meters**, missing hourly timestamps create multi-hour interval bridges (`4h`, `6h`, `8h`, `9h`), so `cumulative_register.py` cannot emit valid 1-hour deltas inside missing-slot intervals unless configured gap policies permit spanning multi-hour windows.
- Official unit (`kWh` vs `Wh` vs unscaled), rollover/max-register bounds (`register_max_value`), and billing-grade sign-off remain **unapproved**.

---

## 9. Backend Integration Readiness

### 9.1 Mapping Against Existing `MeasurementParameter` Definitions

From `backend/scripts/seed_reference_catalogs.py`:

| Seeded `parameter_code` | Seeded Unit & `value_semantics` | Seeded Bounds | Plant `2011` Mapping Readiness & Gaps |
|---|---|---|---|
| `energy_consumption` | `kWh`, `cumulative_register` | `min = 0` | Candidate for `EnergyConsumption` **once unit/scaling/rollover confirmed**. |
| `apparent_energy` | `kVAh`, `cumulative_register` | `min = 0` | No obvious `ApparentEnergy` field, unless `MDI` is proven to be cumulative `kVAh` (**unconfirmed**). |
| `active_power` | `kW`, `instantaneous` | `min = 0` | Candidate for `ActivePowerAVG` once unit confirmed; note `30` negative `ActivePowerAVG` values (`min -0.0329`) will be flagged `below_min` under `min = 0`. |
| `apparent_power` | `kVA`, `instantaneous` | `min = 0` | Candidate for `ApparentPowerAVG` once unit confirmed (`min = 0`, all positive). |
| `maximum_demand` | `kVA`, `interval_delta` | `min = 0` | **Do not map `MDI` automatically** — Plant `2011` `MDI` exhibits cumulative-register magnitudes (`~10^4–2.49×10^6`), incompatible with `interval_delta` `kVA` demand unless proven otherwise. |
| `voltage` | `V`, `instantaneous` | `min = 0` | Both `VoltageP2NAVG` (~230 V) and `VoltageP2PAVG` (~400 V) exist; requires explicit choice or separate canonical parameters (`voltage_p2n` vs `voltage_p2p`). |
| `current` | `A`, `instantaneous` | `min = 0` | Candidate for `CurrentAVG` once unit confirmed. |
| `power_factor` | `ratio`, `instantaneous` | `min = 0, max = 1` | **Conflict:** `PowerFactorAVG` spans `[-1.0, 1.0]` (`285/689` negative values). Under `min = 0`, `telemetry_normalization.py` marks negative PF readings as `suspect`/`out_of_range` (`is_usable_for_official_kpi = False`). Requires engineering confirmation on 4-quadrant signed PF bounds (`[-1, 1]`). |
| `frequency` | `Hz`, `instantaneous` | `min = 0` | Candidate for `Frequency` (`0.0` only on frozen meter `1`). |

**Unseeded Fields Requiring New `MeasurementParameter` / `EngineeringUnit` Decisions (if tracked):**

- Per-phase variants (`ActivePowerR/Y/B`, `ApparentPowerR/Y/B`, `CurrentR/Y/B`, `VoltageP2NR/Y/B`, `VoltageP2PR/Y/B`, `PowerFactorR/Y/B`) — `24` fields.
- `ReactivePowerAVG/R/Y/B` (`4` fields, requires `kVAr` unit & signed bounds).
- `PhaseAngle12/23/31` (`3` fields, requires `deg` unit).
- `THD_CurrentR/Y/B`, `THD_PowerR/Y/B`, `THD_VoltageR/Y/B` (`9` fields, requires `%` unit & upper-bound policy for >100% low-load noise).
- `Temperature` (`1` field, requires `degC` / temperature unit).

### 9.2 Required Master-Data & Mapping Records

To evaluate Plant `2011` through the existing Step 3–4C backend pipeline:

1. **`Plant`:** `plant_id = "2011"` (verified metadata).
2. **`TelemetrySource`:** One `influxdb_v2` or `influxdb_v3` record referencing `influx_bucket = "NMPL_COMPLEX_EMS"`, `default_timezone = "UTC"` (version & org **pending confirmation**).
3. **`Meter` (`32` records):** `meter_id` `"1".."30"`, `"95"`, `"98"`, `utility_type = "electricity"`, `plant_id = "2011"`, clarified `meter_name`, `scope_type`, `parent_meter_id`, and `include_in_plant_total`. Because `meters` enforces `plant_scope_no_area` and `plant_total_scope_guard`, assigning `scope_type`, `parent_meter_id`, and `include_in_plant_total` **cannot proceed safely without a verified Single Line Diagram (SLD)** (`Plant_SSC_1` vs `Utility_SSC_1` vs `Utility_SSC_2` vs feeders).
4. **`MeterParameter` & `MeterParameterMapping`:** One `MeterParameter` per tracked parameter per meter (e.g., `energy_consumption`, `active_power`, `voltage`, `current`, `power_factor`, `frequency`), backed by `MeterParameterMapping` with:
   - `source_measurement = "ENERGY_DATA/2011"`
   - `source_field = <InfluxDB field name>`
   - `source_tag_filters = {"meter_id": "<id>", "plantId": "2011", "companyId": "JBMGroup"}` (plus resolving whether `meter_name` filter is safe given `(1, WBL_1_Coil_Feed_Line)` `MDI` issue)
   - `source_unit_code`, `conversion_factor` (e.g., CT/PT or Wh→kWh scaling), `conversion_offset = 0`, `timestamp_convention`, `source_timestamp_tz = "UTC"`, `mapping_status = "verified"`.

### 9.3 Reusable Backend Components & Replay Readiness

All six provider-independent services + unified orchestrator already implemented in the repository are directly applicable once master-data mappings are configured:

- `telemetry_mapping_resolver.py` (`resolve_mapping_for_timestamp`, `try_resolve_mapping_for_timestamp`, `resolve_mappings_for_time_range`)
- `telemetry_normalization.py` (`RawTelemetryReading`, `normalize_telemetry_reading`, `normalize_telemetry_batch`) → produces `NormalizedTelemetrySample` preserving signed `raw_value` and `normalized_value` while separating `quality_status` from `validation_flags`
- `telemetry_ingestion_pipeline.py` (`TelemetrySourceAdapter`, `process_raw_telemetry_batch`, `fetch_and_process_telemetry_batches`)
- `telemetry_freshness.py` (`evaluate_parameter_freshness`, `evaluate_meter_parameters_health`)
- `cumulative_register.py` (`compute_cumulative_consumption`, `compute_meter_parameter_cumulative_consumption`)
- `meter_hierarchy_aggregation.py` (`validate_meter_hierarchy`, `aggregate_cumulative_intervals`, `aggregate_meter_contributions`, `aggregate_normalized_samples_at_instant`)
- `telemetry_orchestrator.py` (`orchestrate_telemetry_batch`, `fetch_and_orchestrate_telemetry`) and `POST /api/v1/telemetry/evaluate`

**Replay & Live Integration Gaps:**

- **Synchronous API Batch Cap:** `POST /api/v1/telemetry/evaluate` enforces `telemetry_api_max_raw_records = 2000` (service cap `MAX_RAW_RECORDS_PER_RUN = 10000`), whereas this 24-hour CSV contains `30,334` identified rows. Replaying the export requires chunking by meter/parameter/window (`<= 2,000` rows per HTTP request or service-level batching) and mapping CSV rows into `ProviderRawTelemetryRecord` (`meter_id` / `meter_parameter_id`, `source_id`, `raw_value`, `timestamp_utc`, `source_measurement`, `source_field`, `source_tags`).
- **Missing Live InfluxDB Layer:** No InfluxDB SDK, URL, auth token, org, version (`v2` Flux vs `v3` SQL/Flight), or adapter implementation exists in the backend; `get_telemetry_provider_hook()` returns `None`.
- **Security Blocker:** `telemetry.py` documents that authentication/RBAC and per-client rate limiting are not yet implemented.
- **No Topology Inference:** Hierarchy (`parent_meter_id`, `include_in_plant_total`) must come from engineering-verified SLD documentation, never from telemetry correlation in this CSV.

---

## 10. Engineering Clarification Checklist

### Confirmed Facts (Verified in Export & Prompt Clarification)
1. Plant ID is `2011`, company tag is `JBMGroup`, bucket is `NMPL_COMPLEX_EMS`, measurement is `ENERGY_DATA/2011`.
2. Clarified meter identity: `meter_id = 1` is `APFC_Slitting` and `meter_id = 16` is `WBL_1_Coil_Feed_Line`; `32` distinct logical meter IDs exist (`1–30`, `95`, `98`).
3. All `30,359` rows are UTC-formatted (`Z`), with `0` duplicates on `(time_utc, meter_id, field)` and `0` non-numeric/non-finite meter values.
4. `25` rows are blank-tag records (`field = "value"`, empty `meter_id`, `meter_name`, `value`).
5. `25` `MDI` rows (`240301.7969`) are tagged `(meter_id="1", meter_name="WBL_1_Coil_Feed_Line")`.
6. `EnergyConsumption` is non-decreasing across all `657` observed consecutive intra-meter transitions.

### Observed Anomalies & Patterns
1. `1 (APFC_Slitting)` reports `0.0` on all electrical instantaneous/THD/angle fields, `-1.0` on PF, and static `EnergyConsumption = 199517.8`, while `Temperature` varies `24–31`.
2. Nighttime/window telemetry absences (`17:00Z–01:00Z` / `20:00Z–01:00Z` / `22:00Z–01:00Z` and `08:00Z–09:00Z`) affect `15` meters (`5, 8–15, 16–20, 24, 28`).
3. `MDI` reports `0.0` (`56` rows across `10` meters) even when core fields are absent (`16–20, 28`) or while core fields continue updating (`2, 23, 95, 98`).
4. `23 (EH_1)` `MDI` alternates between `~1.888M`, `69373.5/69382.75`, and `0.0`.
5. `PowerFactor*` emits negative values on `22` meters (`981` non-`-1.0` values), `ActivePower*` emits small negatives down to `-0.3763`, `ReactivePower*` spans `-103.1062` to `+88.117`, and `THD_CurrentB` reaches `1590.84`.

### Working Hypotheses (Unverified — Do Not Implement Yet)
1. `EnergyConsumption` appears to be a cumulative meter register, likely in `kWh` (or `Wh`/scaled register), and nighttime gaps (`20:00Z–01:00Z` UTC = `01:30–06:30` IST if plant is in India) may reflect scheduled shutdowns, gateway downtime, or night-off breakers.
2. Negative `PowerFactor*` likely reflects signed leading/lagging PF or 4-quadrant metering rather than invalid readings; `THD_Current* > 100%` likely reflects idle low-current measurement noise.
3. `Plant_SSC_1`, `Utility_SSC_1`, and `Utility_SSC_2` may represent higher-level incomer/substation panels (`SSC`), while `1, 3..30` may be downstream feeders/equipment.

### Open Engineering Questions Required Before Integration
1. **Units & CT/PT Scaling:** What are the exact raw units of `EnergyConsumption`, `ActivePower*`, `ApparentPower*`, `ReactivePower*`, `Voltage*`, `Current*`, `MDI`, `THD_*`, and `Temperature`? Are CT/PT multipliers already applied before writing to InfluxDB, or must `conversion_factor` scale any meter?
2. **`EnergyConsumption` Semantics & Rollover:** Is `EnergyConsumption` an always-cumulative active energy register (`kWh`)? What is each meter's register maximum (`register_max_value`), reset policy, and precision?
3. **Meaning & Hygiene of `MDI`:** Why does `MDI` contain cumulative-scale values (`10^3–2.49×10^6`)? What engineering quantity is it (`kVAh` cumulative, `kWh` duplicate, or misnamed register)? Why does `EH_1` alternate between `~1.888M` and `~69k`, why does `MDI` emit `0.0` during outages on `16–20, 28`, and why are `25` `MDI` rows (`240301.7969`) tagged `meter_id=1` with `meter_name="WBL_1_Coil_Feed_Line"`?
4. **Power Factor & Signed Power Convention:** Should `power_factor` accept `[-1, 1]` (or leading/lagging quadrant convention), and how should minor negative `ActivePower*` readings (`-0.0001` to `-0.3763`) be classified (noise deadband vs reverse power vs suspect)?
5. **Timestamp & Acquisition Cadence:** In raw InfluxDB (before `hourly_last`), what is each meter's actual polling interval (`expected_interval_seconds`) and what `freshness_stale_seconds` / `offline_timeout_seconds` should trigger stale/offline alerts? Do InfluxDB timestamps represent point-in-time polls or interval boundaries?
6. **SLD Topology & `include_in_plant_total`:** Which meters are utility incomers vs sub-feeders vs individual machines? Provide the verified SLD mapping for `1–30, 95, 98` (specifically `Plant_SSC_1`, `Utility_SSC_1`, `Utility_SSC_2`, and `APFC_Slitting`).
7. **InfluxDB & Blank Tag Source:** Which InfluxDB version (`v2` vs `v3`) and `influx_org` host `NMPL_COMPLEX_EMS`? What Node-RED/telegraf path produces the blank-tag `field="value"` rows so it can be ignored or fixed?
8. **Scope of Secondary Parameters:** Should phase-level (`R/Y/B`), reactive power, phase angles, THD, and panel `Temperature` be stored/evaluated in Phase 1, or only `AVG`/aggregate electrical parameters?

---

## 11. Risks, Limitations, and Recommended Next Steps

### Key Risks & Limitations
- **Double-Counting Risk:** Without a verified SLD, registering `Plant_SSC_1`, `Utility_SSC_1`, `Utility_SSC_2`, and sub-meters with `include_in_plant_total=True` would catastrophically double-count plant consumption.
- **False Offline / False Healthy Alerts:** Using `MDI` as a meter-level heartbeat would fail to detect outages on `16–20` and `28` (`MDI` emits `0.0`), whereas evaluating `1` (`APFC_Slitting`) via `Temperature` alone would mask electrically dead/frozen channels.
- **Data Loss / Over-Rejection Risk:** Applying the unadjusted seeded `power_factor` `min_valid_value = 0` to Plant `2011` would flag `285/689` `PowerFactorAVG` readings as invalid for KPI use.
- **Assessment Scope Limits:** Only a single 24-hour `hourly_last` slice (electrical measurement `ENERGY_DATA/2011` only) was available; no water, compressed air, gas, diesel, or production telemetry was present, and no live InfluxDB queries were executed.

### Recommended Next Steps
1. **Submit Section 10 Questions to Plant/Controls Engineering:** Confirm units, CT/PT multipliers, `MDI` definition/tag-split (`1` vs `16`, `EH_1`), `PowerFactor*` bounds, and verified SLD hierarchy.
2. **Inspect Raw Sub-Hourly InfluxDB Sample:** Once InfluxDB credentials/connection details (`v2`/`v3`, `org`, URL) are securely provisioned, perform a read-only check of raw unaggregated records for `20–30` minutes across several meters (including `1`, `16`, `23`, `2`, `95`, `98`) to determine real polling cadence and whether `hourly_last` hides intermediate anomalies.
3. **Prepare Controlled Master-Data Seed / Synthetic Replay (After Confirmation):** Update `power_factor` validation / secondary parameters as approved, register the 32 Plant `2011` meters and verified `MeterParameterMapping` records, and replay chunked batches (`<= 2,000` records/call) through `POST /api/v1/telemetry/evaluate` or `orchestrate_telemetry_batch` in an isolated test DB before attempting live InfluxDB adapter implementation.
