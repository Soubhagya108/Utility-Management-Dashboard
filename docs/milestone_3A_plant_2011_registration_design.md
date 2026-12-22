# MILESTONE 3A — PLANT 2011 MASTER-DATA REGISTRATION DESIGN (READ-ONLY)

- **Design Date:** `2026-12-22`
- **Target Architecture:** Utility Management Dashboard Backend (PostgreSQL Revision `0005_meter_registry`)
- **Mode:** Strictly Read-Only Design (`zero database writes, zero seed runs, zero code/migration/Git changes`)
- **Status Labels Used:**
  - **CONFIRMED** — Verified directly in repository files, database schema, Plant 2011 CSV/JSON export, or approved engineering rules.
  - **PROPOSED** — Technical registration/mapping design aligned to existing ORM/schema rules, pending Milestone 3B execution approval.
  - **PENDING** — Missing engineering, operational, or SLD information that must not be guessed or activated until confirmed.

---

## 1. Existing Architecture Findings (**CONFIRMED**)

Inspection of `backend/app/models/`, `backend/app/schemas/`, `backend/app/services/`, `backend/app/api/v1/endpoints/`, and `backend/app/services/telemetry_csv_replay.py`:

### Master-Data Entity Hierarchy & Relationships
```text
EngineeringUnit (PK: unit_code VARCHAR(32))
  ├── MeasurementParameter (PK: parameter_code VARCHAR(100), FK default_unit_code)
  ├── Equipment (FK rated_capacity_unit)
  └── MeterParameter / MeterParameterMapping (FK target_unit_code, source_unit_code)

Plant (PK: plant_id VARCHAR(100), UQ: plant_code)
  ├── Area (PK: area_id VARCHAR(100), FK plant_id, self-FK parent_area_id)
  ├── Equipment (PK: equipment_id VARCHAR(100), FK plant_id, FK area_id)
  └── Meter (PK: meter_id VARCHAR(100), UQ(plant_id, meter_code), FK plant_id, FK area_id, self-FK parent_meter_id)
        ├── MeterEquipmentLink (PK(meter_id, equipment_id), FK meter_id, FK equipment_id)
        └── MeterParameter (PK: id INT, UQ(meter_id, parameter_code), FK meter_id, FK parameter_code, FK target_unit_code)
              └── MeterParameterMapping (PK: id INT, FK meter_parameter_id, FK source_id, FK source_unit_code)

TelemetrySource (PK: source_id VARCHAR(100), UQ: source_name)
  └── MeterParameterMapping (FK source_id)
```

*(Note: Every master-data foreign key across `0003`–`0005` enforces `ON DELETE RESTRICT`. Existing database tables remain untouched except `engineering_units` (`29` rows) and `measurement_parameters` (`24` rows) seeded in Milestone 2C.)*

### Mandatory Fields & Critical Schema Constraints
| Entity | Mandatory Creation Fields | Key Validation / Invariants | API Endpoint Prefix |
|---|---|---|---|
| **EngineeringUnit** | `unit_code`, `display_symbol`, `quantity_type` | `is_active=True` required before binding parameters | `/api/v1/units` |
| **MeasurementParameter** | `parameter_code`, `display_name`, `utility_type`, `default_unit_code`, `value_semantics` | `min_valid_value <= max_valid_value` when both set; bounds nullable | `/api/v1/parameters` |
| **Plant** | `plant_id`, `plant_name` (`timezone` defaults `'Asia/Kolkata'`) | Valid IANA timezone; `plant_code` globally unique when set | `/api/v1/plants` |
| **Area** | `area_id`, `area_name` (+ path `plant_id`) | Optional (`meter.area_id` nullable); sibling-scoped name uniqueness | `/api/v1/plants/{plant_id}/areas`, `/api/v1/areas/{area_id}` |
| **Equipment** | `equipment_id`, `equipment_name`, `plant_id`, `equipment_type` | Optional for meters; `rated_capacity_value` & `unit` must be paired | `/api/v1/equipment` |
| **TelemetrySource** | `source_id`, `source_name`, `source_type` (`default_timezone='UTC'`) | `source_type IN ('influxdb_v2','influxdb_v3','postgresql_measurements','manual')`. **`influxdb_v2` requires both `influx_org` and `influx_bucket`; `influxdb_v3` requires `influx_bucket`** | `/api/v1/telemetry-sources` |
| **Meter** | `meter_id`, `meter_name`, `utility_type`, `scope_type`, `plant_id` | `utility_type <> 'production'`; `scope_type IN ('plant','area','equipment','multi_equipment','virtual')`; `plant` scope forbids `area_id`; `equipment`/`multi_equipment` forbid `include_in_plant_total=True` | `/api/v1/meters` |
| **MeterParameter** | `parameter_code`, `target_unit_code`, `reading_mode` (+ path `meter_id`) | `reading_mode` must match `MeasurementParameter.value_semantics` compatibility (`cumulative_register` allows `cumulative_register`/`interval_delta`; `instantaneous` only `instantaneous`); `rollover_wrap` requires `register_max_value` | `/api/v1/meters/{meter_id}/parameters` |
| **MeterParameterMapping** | `source_id`, plus completeness fields if non-draft | `draft` allows partial fields (`build_csv_series_lookup_from_db` excludes `draft` by default); `mapped`/`verified` require `source_measurement`, `source_field`, and `source_unit_code` (numeric). Partial unique index `uq_mpm_active_open_end` on `(meter_parameter_id, priority)` when `is_active` and `effective_to IS NULL` | `/api/v1/meters/{meter_id}/parameters/{id}/mappings` |

### Key CSV Adapter Integration Constraint (**CONFIRMED**)
In `_match_candidates_for_row()` ([telemetry_csv_replay.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_csv_replay.py)):
- The Plant 2011 CSV places `meter_id` in its own dedicated column (`meter_id`), while `other_tags_json` contains only `{"companyId": "JBMGroup", "plantId": "2011"}`.
- Because `source_tag_filters` only inspects `other_tags_json`, `_match_candidates_for_row` enforces `cand.meter_id == csv_meter_id` whenever `"meter_id"` is absent from `source_tag_filters`.
- **Implication (**PROPOSED**):** Registering the four PostgreSQL `Meter.meter_id` values identically to the source IDs (`"2"`, `"4"`, `"16"`, `"21"`) makes DB mappings immediately compatible with `CsvTelemetryReplayAdapter` without modifying adapter code.

---

## 2. Verified Four-Meter Identities (**CONFIRMED** from Source Files)

Inspected directly against [plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv) (`30,359` total rows, measurement `ENERGY_DATA/2011`, bucket `NMPL_COMPLEX_EMS`) and its metadata [JSON](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json):

| Meter ID | Exact CSV `meter_name` | Identity Consistency | Total Rows | Distinct Fields | Observations / Field | Common Tag JSON | Quality & Anomaly Observations |
|---|---|---|---:|---:|---:|---|---|
| **`2`** | `Plant_SSC_1` | **Unambiguous** (`1,100/1,100` rows use `Plant_SSC_1`) | `1,100` | `44` | `25` on all `44` fields (`2026-12-20T08:00:00Z` to `2026-12-21T07:08:26Z`) | `{"companyId": "JBMGroup", "plantId": "2011"}` | Complete hourly coverage; `0` empty/non-numeric values; `MDI` has `3` zero values (`0.0–5858.882`); `EnergyConsumption`: `5273382.0–5275248.0`; negative `PowerFactorR` (`-0.999`) & `ReactivePowerR` (`-0.013`) observed |
| **`4`** | `EOT-5/6/7` | **Unambiguous** (`1,100/1,100` rows use `EOT-5/6/7`) | `1,100` | `44` | `25` on all `44` fields | `{"companyId": "JBMGroup", "plantId": "2011"}` | Complete hourly coverage; `0` empty/non-numeric values; `EnergyConsumption`: `64119.95–64167.13`; `ActivePowerAVG`: `0.3485–15.0118`; `PowerFactorAVG` has `4` negative values (`-0.995..0.999`); `ReactivePowerAVG` has `4` negative values (`-0.137..1.1475`) |
| **`16`** | `WBL_1_Coil_Feed_Line` | **Consistent on `meter_id=16`, BUT name collides on `meter_id=1`** *(see conflict below)* | `842` | `44` | **`19`** on `43` fields; **`25`** on `MDI` | `{"companyId": "JBMGroup", "plantId": "2011"}` | Missing `6` consecutive hours (`2026-12-20T20:00:00Z`..`2026-12-21T01:00:00Z`) on `43` telemetry fields while `MDI` spans all `25` timestamps (`0.0–927211.4375`); `ActivePowerAVG` has **`1` negative reading `-0.0329`** (`ActivePowerB` `-0.1925`); `PowerFactorAVG` has `3` negative (`-0.999..0.999`); `ReactivePowerAVG` has `4` negative (`-6.993..2.4178`) |
| **`21`** | `Tool_Room` | **Unambiguous** (`1,100/1,100` rows use `Tool_Room`) | `1,100` | `44` | `25` on all `44` fields | `{"companyId": "JBMGroup", "plantId": "2011"}` | Complete hourly coverage; `0` empty/non-numeric values; `ActivePowerAVG` includes `6` zeros (`0.0–1.8815`, with `ActivePowerB` `-0.0014` & `ActivePowerY` `-0.0001`); `PowerFactorAVG` has `12` negative (`-0.953..1.0`); `ReactivePowerAVG` has `12` negative (`-0.1181..0.363`) |

### Identity Conflict Warning Involving Meter `16` (**CONFIRMED**)
- **`25` separate CSV rows** carry `meter_id = "1"`, `meter_name = "WBL_1_Coil_Feed_Line"`, `field = "MDI"` (`240301.7969`), whereas confirmed identities are `1 = APFC_Slitting` and `16 = WBL_1_Coil_Feed_Line`.
- `CsvTelemetryReplayAdapter` (`PLANT_2011_CLARIFIED_METER_IDENTITIES` + `_check_meter_identity`) flags these `25` rows as `conflicting_meter_identity`. **They must remain quarantined and must never be reassigned to Meter `16` or Meter `1` without engineering confirmation.**
- **All `44` CSV Fields Present on Each Pilot Meter:** `ActivePower{AVG,B,R,Y}`, `ApparentPower{AVG,B,R,Y}`, `Current{AVG,B,R,Y}`, `EnergyConsumption`, `Frequency`, `MDI`, `PhaseAngle{12,23,31}`, `PowerFactor{AVG,B,R,Y}`, `ReactivePower{AVG,B,R,Y}`, `THD_Current{B,R,Y}`, `THD_Power{B,R,Y}`, `THD_Voltage{B,R,Y}`, `Temperature`, `VoltageP2N{AVG,B,R,Y}`, `VoltageP2P{AVG,B,R,Y}` (note: metadata JSON lists 45 fields globally because blank-ID rows use field `value`).

---

## 3. Proposed Plant and Telemetry Source Records

### Plant Record (`plants`)
| Field | Value | Status | Justification |
|---|---|---|---|
| `plant_id` | `"2011"` | **PROPOSED** (`plantId` tag `"2011"` **CONFIRMED**) | Matches CSV tag `plantId = "2011"` and export `measurement = "ENERGY_DATA/2011"` |
| `plant_code` | `"2011"` | **PROPOSED** (or `None` pending ERP plant code) | Short identifier `<= 32` chars; `None` is allowed if distinct code pending |
| `plant_name` | `"Plant 2011"` | **PROPOSED** | Source dataset does not contain a formal facility display name (`companyId = "JBMGroup"`, official site name **PENDING**) |
| `timezone` | `"Asia/Kolkata"` | **PROPOSED** (DB schema default) | Confirm physical plant local timezone (`PENDING`, while source CSV timestamps are UTC) |
| `location` | `None` | **PENDING** | Physical site address not present in export |
| `is_active` | `True` | **PROPOSED** | Active pilot plant |

*Areas & Equipment:* **Not proposed in Milestone 3B** — Area hierarchy and physical equipment associations depend on the **PENDING** Plant 2011 SLD / asset register (`meter.area_id` is nullable and `meter_equipment_links` is optional).

### Telemetry Source Record (`telemetry_sources`)
| Field | Value | Status | Justification / Schema Constraint |
|---|---|---|---|
| `source_id` | `"SRC-PLANT2011-INFLUX-HIST"` | **PROPOSED** | Stable natural string PK (`<= 100` chars) distinct from future live InfluxDB source |
| `source_name` | `"Plant 2011 Historical InfluxDB Simulator"` | **PROPOSED** | Descriptive unique name; uses `TelemetrySourceAdapter` contract (`CsvTelemetryReplayAdapter`) |
| `source_type` | `"influxdb_v2"` *(blocked on `influx_org`)* OR `"influxdb_v3"` / `"manual"` | **PENDING decision** | **Constraint Alert:** `influxdb_v2` requires both `influx_org` and `influx_bucket`. JSON confirms `influx_bucket = "NMPL_COMPLEX_EMS"` (**CONFIRMED**), but `influx_org` is **PENDING** (absent from export metadata). Use `"influxdb_v3"` (requires only `influx_bucket`, `influx_org=None`) or `"manual"` (`notes` documents bucket/measurement) if `influx_org` is unavailable before Milestone 3B—never invent `influx_org` |
| `influx_org` | `None` | **PENDING** | Not in CSV/JSON export; confirm actual InfluxDB org from infra team |
| `influx_bucket` | `"NMPL_COMPLEX_EMS"` | **CONFIRMED** | Verified directly in Plant 2011 JSON metadata |
| `default_timezone` | `"UTC"` | **CONFIRMED** | All CSV `time_utc` timestamps carry `Z` (`UTC`) |
| `connection_profile_key` | `None` | **PROPOSED** | Simulator/CSV replay requires no live InfluxDB credential profile |
| `notes` | `"Historical hourly-last export from ENERGY_DATA/2011 (companyId=JBMGroup); adapter=TelemetrySourceAdapter"` | **PROPOSED** | Clear provenance tracking |
| `is_active` | `True` | **PROPOSED** | Required active before mappings can resolve |

---

## 4. Proposed Pilot Meter Registration Records (`meters`)

All four pilot meters follow verified identity, neutral pre-SLD classification (`scope_type = "area"` with `area_id = None` so future SLD promotion does not conflict with `plant_scope_no_area` or `plant_total_scope_guard`), and strict non-aggregation safety:

| `meter_id` | `meter_code` | `meter_name` | `utility_type` | `scope_type` | `meter_role` | `plant_id` | `area_id` | `parent_meter_id` | `include_in_plant_total` | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `"2"` (**CONFIRMED**) | `None` (**PENDING**) | `"Plant_SSC_1"` (**CONFIRMED**) | `"electricity"` (**CONFIRMED**) | `"area"` (**PROPOSED**) | `None` (**PENDING SLD**) | `"2011"` (**PROPOSED**) | `None` (**PENDING SLD**) | `None` (**PENDING SLD**) | **`False`** (**CONFIRMED**) | Active |
| `"4"` (**CONFIRMED**) | `None` (**PENDING**) | `"EOT-5/6/7"` (**CONFIRMED**) | `"electricity"` (**CONFIRMED**) | `"area"` (**PROPOSED**) | `None` (**PENDING SLD**) | `"2011"` (**PROPOSED**) | `None` (**PENDING SLD**) | `None` (**PENDING SLD**) | **`False`** (**CONFIRMED**) | Active |
| `"16"` (**CONFIRMED**) | `None` (**PENDING**) | `"WBL_1_Coil_Feed_Line"` (**CONFIRMED**) | `"electricity"` (**CONFIRMED**) | `"area"` (**PROPOSED**) | `None` (**PENDING SLD**) | `"2011"` (**PROPOSED**) | `None` (**PENDING SLD**) | `None` (**PENDING SLD**) | **`False`** (**CONFIRMED**) | Active |
| `"21"` (**CONFIRMED**) | `None` (**PENDING**) | `"Tool_Room"` (**CONFIRMED**) | `"electricity"` (**CONFIRMED**) | `"area"` (**PROPOSED**) | `None` (**PENDING SLD**) | `"2011"` (**PROPOSED**) | `None` (**PENDING SLD**) | `None` (**PENDING SLD**) | **`False`** (**CONFIRMED**) | Active |

### Aggregation Safety (**CONFIRMED**)
- `include_in_plant_total = False` and `parent_meter_id = None` for all four pilot meters until Plant 2011 provides its verified Single Line Diagram (SLD).
- Physical installation / asset linkage (`meter_equipment_links`, `communication_protocol`, `communication_address`, panel numbers) remain `None` (**PENDING** engineering confirmation).

---

## 5. Parameter Registration Design (`meter_parameters`)

Reuses the Milestone 2C `measurement_parameters` catalog without creating duplicates (`0` new `MeasurementParameter` or `EngineeringUnit` entries required):

### Group A — Independently Confirmed Units & Semantics (Safe to Prepare as Active Contracts in 3B)
Applied to each of the four pilot meters (`"2"`, `"4"`, `"16"`, `"21"`):

| Catalog `parameter_code` | `target_unit_code` | `reading_mode` | `reset_policy` | `dedup_policy` | Freshness / Interval Config | Notes |
|---|---|---|---|---|---|---|
| `active_power` | `kW` (**CONFIRMED**) | `instantaneous` | `flag_unavailable` | `flag_conflict` (**PROPOSED**) | `expected_interval_seconds = 3600` *(historical CSV only; live target ~900s **PENDING**)*; `freshness_stale_seconds = None`, `offline_timeout_seconds = None` | Catalog `min_valid_value = None` preserves signed `-0.0329` kW cleanly without clamping/zeroing (**CONFIRMED**) |
| `reactive_power` | `kVAr` (**CONFIRMED**) | `instantaneous` | `flag_unavailable` | `flag_conflict` | Same (`3600s` for historical CSV or `None` **PENDING**) | Catalog `min_valid_value = None` preserves signed negative `kVAr` (**CONFIRMED**) |
| `apparent_power` | `kVA` (**CONFIRMED**) | `instantaneous` | `flag_unavailable` | `flag_conflict` | Same | Catalog `min_valid_value = None` preserves source value (**CONFIRMED**) |
| `power_factor` | `ratio` (**CONFIRMED**) | `instantaneous` | `flag_unavailable` | `flag_conflict` | Same | Catalog `min_valid_value = -1`, `max_valid_value = 1` (**CONFIRMED** `-1..+1`) |
| `frequency` | `Hz` (**CONFIRMED**) | `instantaneous` | `flag_unavailable` | `flag_conflict` | Same | Catalog `min_valid_value = 0` (**CONFIRMED**) |

### Group B — Unresolved / Pending Semantics (Hold Inactive / `draft` / Defer Until Engineering Confirmation)
| Catalog `parameter_code` | `target_unit_code` | `reading_mode` Compatibility | Why Held Separate / Not Activated |
|---|---|---|---|
| `energy_consumption` | `kWh` (**CONFIRMED** unit) | `measurement_parameters.value_semantics = 'cumulative_register'` allows `'cumulative_register'` OR `'interval_delta'` | Whether `ENERGY_DATA/2011` stores monotonic cumulative registers vs hourly deltas, plus reset/rollover policy (`flag_unavailable` vs `rollover_wrap`), is **PENDING** engineering sign-off. Do **not** activate mapping until confirmed |
| `mdi` | `unitless` (**CONFIRMED** unit) | `instantaneous` | Confirmed unitless and must **not** map to `kVA`, `kVAh`, or billing demand. Operational calculation/reset behavior is **PENDING**; hold mapping as `draft` / inactive |
| `voltage` | `V` (`V` in catalog; unit **CONFIRMED** as V conceptually, field selection **PENDING**) | `instantaneous` | Both `VoltageP2NAVG` (~`223–244 V`) and `VoltageP2PAVG` (~`393–422 V`) exist; canonical selection (Line-to-Neutral vs Line-to-Line, or separate parameters) is **PENDING** |
| `current` | `A` | `instantaneous` | `CurrentAVG` exists on all 4 meters (`A` in catalog), but formal confirmation of CT/primary-side scaling and pilot inclusion alongside `Active/Reactive/Apparent Power` is **PENDING** |
| `apparent_energy` (`kVAh`) | `kVAh` | **EXCLUDED** | **NOT AVAILABLE** in dataset; must **not** be created, mapped, or calculated from `kWh` and PF (**CONFIRMED**) |

*(Design note on `expected_interval_seconds`: Do not hardcode live 15-min (`900s`) freshness thresholds on historical hourly-last (`3600s`) exports, because historical timestamps are 2026-12-20/21 hourly samples and live 15-min SLA thresholds are still **PENDING**.)*

---

## 6. Source-to-Parameter Mapping Proposal (`meter_parameter_mappings`)

Common settings for every row below unless noted:
- `source_id`: `"SRC-PLANT2011-INFLUX-HIST"` (**PROPOSED**)
- `source_measurement`: `"ENERGY_DATA/2011"` (**CONFIRMED**)
- `source_tag_filters`: `{"companyId": "JBMGroup", "plantId": "2011"}` (**CONFIRMED** across all 4 meters)
- `source_data_type`: `"float"` | `conversion_factor`: `Decimal("1")` (**CONFIRMED** — already primary engineering values; no CT/PT scaling) | `conversion_offset`: `Decimal("0")`
- `timestamp_convention`: `"point_in_time"` | `source_timestamp_tz`: `"UTC"` | `priority`: `1` | `effective_from`: `None` | `effective_to`: `None`

| Meter IDs | Meter Names | Source Field | Catalog Parameter | `source_unit_code` | Proposed 3B Status | Evidence / Reason | Pending Clarification |
|---|---|---|---|---|---|---|---|
| `2, 4, 16, 21` | `Plant_SSC_1`, `EOT-5/6/7`, `WBL_1_Coil_Feed_Line`, `Tool_Room` | `ActivePowerAVG` | `active_power` | `kW` | **PROPOSED: `draft` or `mapped`? -> Hold `draft` OR confirm sign rule first** *(Note below)* | `kW` confirmed; `-0.0329` on ID `16` is preserved signed (`min_valid_value=None`) | Physical interpretation of `-0.0329` kW on ID `16` (**PENDING** engineering note; safe to ingest signed without clamping) |
| `2, 4, 16, 21` | Same 4 | `ReactivePowerAVG` | `reactive_power` | `kVAr` | **PROPOSED (`mapped` / `verified` once 3B approved)** | Unit `kVAr` **CONFIRMED**; signed values (`-6.993`, `-0.137`, `-0.1181`) preserved | None blocking ingestion; quadrant convention note |
| `2, 4, 16, 21` | Same 4 | `ApparentPowerAVG` | `apparent_power` | `kVA` | **PROPOSED (`mapped` / `verified` once 3B approved)** | Unit `kVA` **CONFIRMED**; non-negative in 4 pilot meters | Confirm hourly-last excluded from 15-min peak demand KPI |
| `2, 4, 16, 21` | Same 4 | `PowerFactorAVG` | `power_factor` | `ratio` | **PROPOSED (`mapped` / `verified` once 3B approved)** | Range `-1` to `+1` **CONFIRMED**; matches observed `-0.999..1.0` | Lead/lag vs import/export sign meaning for UI labels |
| `2, 4, 16, 21` | Same 4 | `Frequency` | `frequency` | `Hz` | **PROPOSED (`mapped` / `verified` once 3B approved)** | Unit `Hz` **CONFIRMED** (`49.887–50.085 Hz`) | None blocking ingestion |
| `2, 4, 16, 21` | Same 4 | `EnergyConsumption` | `energy_consumption` | `kWh` | **HOLD: `draft` (`is_active=False`) — DO NOT ACTIVATE** | Unit `kWh` confirmed; values monotonically rise over 24h in sample, **but** register vs hourly-delta & rollover/reset rules unconfirmed | Confirm cumulative register vs interval delta + rollover max (`reading_mode` lock) |
| `2, 4, 16, 21` | Same 4 | `MDI` | `mdi` | `unitless` | **HOLD: `draft` (`is_active=False`) — DO NOT ACTIVATE** | Unit `unitless` confirmed; `25` conflict rows on ID `1` exist for same name `WBL_1_Coil_Feed_Line` | Confirm physical/reset meaning & keep `(1, WBL_1_Coil_Feed_Line)` quarantined |
| `2, 4, 16, 21` | Same 4 | `VoltageP2NAVG` / `VoltageP2PAVG` | `voltage` | `V` | **HOLD: `draft` (`is_active=False`) — DO NOT ACTIVATE** | Both fields exist (~`235 V` vs `408 V`); cannot bind both to single `voltage` parameter at same priority without conflict | Select P2N vs P2P (or separate parameter codes) |
| `2, 4, 16, 21` | Same 4 | `CurrentAVG` | `current` | `A` | **HOLD: `draft` / Defer** | Observed cleanly on all 4 meters | Confirm pilot inclusion & unscaled primary-A confirmation |
| *(None)* | *(None)* | *(Unavailable)* | `apparent_energy` (`kVAh`) | — | **UNMAPPED / UNAVAILABLE** | Absent from CSV (`44` fields) | Never infer or compute `kVAh` from `kWh / PF` |

*Selective Ingestion Principle:* Because `CsvSeriesLookup` (`include_draft=False`) activates only non-`draft` mappings, confirmed parameters (`ReactivePowerAVG`, `ApparentPowerAVG`, `PowerFactorAVG`, `Frequency`, plus `ActivePowerAVG` once negative-sign ingestion is signed off) can ingest cleanly in Milestone 3B/3C while `EnergyConsumption`, `MDI`, and `Voltage` stay strictly inactive (`draft`) and quarantine visibly without blocking the rest of the pipeline.

---

## 7. Unresolved Engineering Decisions (**PENDING**)

1. **`EnergyConsumption` Semantics:** Cumulative continuously incrementing register (`cumulative_register`) vs hourly reset/delta (`interval_delta`), plus register max value and rollover/reset rules.
2. **`ActivePowerAVG = -0.0329` kW (`meter_id=16`) & Negative Phase Powers (`Tool_Room`, `WBL_1`):** Whether negative kW reflects zero-load meter offset/noise, regenerative feedback, or CT polarity reversal (determines whether `active_power` promotes immediately to `mapped` or holds for sign review, though signed raw values are always preserved).
3. **`MDI` Operational Meaning:** What physical/integration quantity `MDI` resets on and how it should be displayed without conflating with `kVA`/`kVAh`.
4. **`Voltage` Target Mapping:** Choice of `VoltageP2NAVG` vs `VoltageP2PAVG` (or two distinct catalog parameters).
5. **Disposition of the `25` `(meter_id=1, meter_name="WBL_1_Coil_Feed_Line")` `MDI` Rows:** Confirm whether source tag in InfluxDB was misconfigured for Meter `1` or Meter `16`.
6. **InfluxDB `org` & Simulator `source_type` Choice:** Exact InfluxDB organization string for bucket `NMPL_COMPLEX_EMS` (needed if `source_type="influxdb_v2"`; otherwise choose `"influxdb_v3"` or `"manual"` for CSV/historical simulator).
7. **Plant 2011 SLD & Hierarchy:** Parent/child wiring (`parent_meter_id`), roles (`incomer`/`sub_feeder`/`dg`), `scope_type` refinement, and `include_in_plant_total` eligibility.
8. **Live Sampling & Freshness SLA:** Confirm live target interval (~`900s` / 15-min) and stale/offline thresholds for Phase 4+ live telemetry.

---

## 8. Risks and Recommendations

1. **Risk — Creating `influxdb_v2` `TelemetrySource` Without Real `influx_org`:** `TelemetrySourceCreate` rejects missing `influx_org` on `influxdb_v2`, and inventing a dummy string would pollute production metadata.
   - **Recommendation:** Obtain the real `influx_org` before Milestone 3B, OR explicitly approve `"influxdb_v3"` (requires only `influx_bucket="NMPL_COMPLEX_EMS"`, `influx_org=None`) / `"manual"` for the historical CSV simulator record.
2. **Risk — Activating Unconfirmed `EnergyConsumption` Mapping Prematurely:** Computing cumulative deltas or KPI totals before knowing whether `EnergyConsumption` resets or is cumulative risks misreporting plant energy.
   - **Recommendation:** Keep `EnergyConsumption`, `MDI`, and `Voltage` mappings `draft` (inactive) until written engineering sign-off arrives.
3. **Risk — Merging Meter `16` Conflicts (`meter_id=1`, `WBL_1_Coil_Feed_Line`):** Reassigning conflicting rows silently corrupts historical data.
   - **Recommendation:** Pass `PLANT_2011_CLARIFIED_METER_IDENTITIES` (`{"1": "APFC_Slitting", "16": "WBL_1_Coil_Feed_Line"}`) strictly to `CsvTelemetryReplayAdapter` so all `25` conflict rows quarantine under `conflicting_meter_identity`.
4. **Risk — Premature Hierarchy Aggregation:** Setting `include_in_plant_total=True` before seeing the Plant 2011 SLD risks double-counting `Plant_SSC_1` and downstream feeders.
   - **Recommendation:** Keep `include_in_plant_total=False` and `parent_meter_id=None` on all 4 pilot meters.
5. **Risk — Missing 6-Hour Window on Meter `16`:** Meter `16` lacks `20:00Z–01:00Z` across `43` fields while `MDI` continues.
   - **Recommendation:** Use gap-aware evaluation and surface Meter `16` missing windows in pilot QA rather than interpolating missing values.

---

## 9. Exact Next Steps for Milestone 3B (Registration Execution — Pending Approval)

Once Milestone 3A is reviewed and the source-type / `ActivePowerAVG` sign-off items are confirmed:

1. **Pre-check DB & Revision:** Verify `utility_dashboard_test` is at `0005_meter_registry` with `29` units, `24` parameters, and `0` plants/meters/sources.
2. **Register Plant & Telemetry Source:** Idempotently create `Plant(plant_id="2011")` and approved historical simulator `TelemetrySource(source_id="SRC-PLANT2011-INFLUX-HIST", influx_bucket="NMPL_COMPLEX_EMS")`.
3. **Register Pilot Meters Only (`"2"`, `"4"`, `"16"`, `"21"`):** Create exact verified meter identities with `scope_type="area"`, `area_id=None`, `parent_meter_id=None`, `include_in_plant_total=False`.
4. **Register `MeterParameter` & Approved Subset of `MeterParameterMapping`:**
   - Activate mappings ONLY for parameters with verified units & semantics (`ReactivePowerAVG`, `ApparentPowerAVG`, `PowerFactorAVG`, `Frequency`, and `ActivePowerAVG` if confirmed signed-valid).
   - Keep unresolved parameters (`EnergyConsumption`, `MDI`, `Voltage`) unmapped or `draft` (`is_active=False`).
5. **Dry-Run Validation Against CSV Adapter (Read-Only):** Build `CsvSeriesLookup` from DB via `build_csv_series_lookup_from_db()` and run `CsvTelemetryReplayAdapter` dry replay (before persistence) to confirm:
   - Confirmed pilot meters/fields normalize cleanly (`ActivePowerAVG = -0.0329` preserved signed, `PowerFactorAVG = -0.999` valid).
   - `25` `(1, WBL_1_Coil_Feed_Line)` rows and `25` blank-ID rows quarantine properly.
   - Unmapped / `draft` fields quarantine cleanly without blocking pilot ingestion.

---

## Execution Summary (Read-Only Compliance Confirmation)

- **Database changes made:** None (`0` inserts, updates, deletes, or migrations executed).
- **Seed scripts executed:** None.
- **Application code / Git state modified:** None (`docs/milestone_3A_plant_2011_registration_design.md` created as requested deliverable only).
- **CSV ingestion / mapping activation performed:** None.
