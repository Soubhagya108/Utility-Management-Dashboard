# Step 4C.5 – Plant 2011 Master Data & Telemetry Mapping Readiness Report

**Assessment Date:** 2026-12-21  
**Scope:** Strictly read-only master-data and mapping readiness assessment for Plant `2011` (`NMPL_COMPLEX_EMS` / `ENERGY_DATA/2011`) against the current backend architecture, configured PostgreSQL database, Step 4C.3 profiling results, and Step 4C.4 CSV replay adapter.  
**Live Changes Made:** Zero database records, migrations, meters, parameters, mappings, or live InfluxDB connections were created or modified.

---

## 1. Executive Readiness Summary

While the backend codebase already implements the full Step 1–4C provider-independent pipeline (models, Alembic migrations `0003`–`0005`, reference seed script, mapping resolver, normalization engine, ingestion pipeline, freshness, cumulative register engine, hierarchy aggregation, unified orchestrator, and Step 4C.4 CSV replay adapter), **Plant `2011` currently has `0` configured meters, `0` telemetry sources, `0` parameters, and `0` mappings in PostgreSQL**:

1. **Configured PostgreSQL Revision (`alembic current`):** `0002_electricity_measurements` (only tables `alembic_version`, `electricity_measurements` [1 row], `electricity_readings` [0 rows] exist). Migrations `0003_create_master_data_core`, `0004_create_equipment_registry`, and `0005_create_meter_registry` are not yet applied.
2. **Plant `2011` Meter Inventory (`34` CSV rows):** `32` distinct logical meters (`1–30`, `95`, `98`), plus `2` raw export tag anomalies (`25` blank-tag `field="value"` rows and `25` `MDI` rows with conflicting identity `meter_id="1", meter_name="WBL_1_Coil_Feed_Line"`). Confirmed identities (`1 = APFC_Slitting`, `16 = WBL_1_Coil_Feed_Line`) are preserved verbatim.
3. **Source Field Inventory (`45` fields):** `44` numeric telemetry fields + `1` blank-row `"value"` artifact across `1,408` observed `(meter, field)` series (`30,359` total CSV rows).
4. **Mapping Readiness Status Breakdown (`1,408` series):**
   - **`256` series (`18.2%`):** `Missing configuration` / `Candidate – engineering review required` (`32` meters × `8` core AVG/energy fields matching `MeasurementParameter` concepts defined in `seed_reference_catalogs.py`).
   - **`1,151` series (`81.7%`):** `Missing configuration` / `Unresolved` (per-phase `R/Y/B`, reactive power, THD, phase angles, `Temperature`, `31` meters' `MDI`, and `1` blank-tag `value` series).
   - **`1` series (`0.1%`):** `Identity conflict` / `Identity conflict` (`meter_id="1", meter_name="WBL_1_Coil_Feed_Line", field="MDI"`, `25` rows).

---

## 2. Backend & Database Baseline Verification

| Layer | Repository Code Status | Configured PostgreSQL Database Status (Read-Only Verified) |
|---|---|---|
| **Reference Catalog (`EngineeringUnit`, `MeasurementParameter`)** | Implemented (`0003`); `27` units + `18` parameters (`9` electricity) defined in [seed_reference_catalogs.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py) | **Not present** (`engineering_units` and `measurement_parameters` tables do not exist at revision `0002`) |
| **Facility & Asset Hierarchy (`Plant`, `Area`, `Equipment`)** | Implemented (`0003`, `0004`) | **Not present** (`0` plants, `0` areas, `0` equipment) |
| **Telemetry & Meter Registry (`TelemetrySource`, `Meter`, `MeterParameter`, `MeterParameterMapping`)** | Implemented (`0005`); enforced via `meters` & `meter_parameter_mappings` constraints | **Not present** (`0` sources, `0` meters, `0` parameters, `0` mappings) |
| **Processing & Replay Services** | Mapping resolver, Step 4A normalization, ingestion pipeline, freshness, cumulative register, hierarchy aggregation, orchestrator, and `CsvTelemetryReplayAdapter` ([telemetry_csv_replay.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_csv_replay.py)) implemented | Validated via isolated in-memory SQLite suites (`58 passed`); Step 4C.4 dry replay of real `30,359`-row CSV confirmed `0` mapped, `30,359` safely quarantined without DB writes |

---

## 3. Meter Inventory Summary (`32` Logical Meters + `2` Anomaly Tag Sets)

Complete machine-readable inventory: [step-4c-5-plant-2011-meter-inventory.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-5-plant-2011-meter-inventory.csv).

- **Authoritatively Confirmed Identities (`2` meters):** `meter_id = "1"` (`APFC_Slitting`) and `meter_id = "16"` (`WBL_1_Coil_Feed_Line`).
- **Unambiguous in Export – Engineering Confirmation Required (`30` meters):** IDs `2–15`, `17–30`, `95`, `98`.
- **Identity Conflict (`1` raw tag-set anomaly, `25` rows):** `meter_id = "1"`, `meter_name = "WBL_1_Coil_Feed_Line"`, `field = "MDI"`, constant value `240301.7969`. Retained as `Identity conflict` and never reassigned to `16`.
- **Missing Identity Artifact (`1` raw tag-set anomaly, `25` rows):** empty `meter_id`, empty `meter_name`, `field = "value"`, empty `value`, `{}`.
- **Master-Data Completeness Across All `32` Logical Meters:**
  - `exists_in_current_db = False`
  - `equipment_association_exists = False`
  - `utility_classification_confirmed = False` (strong telemetry evidence of `electricity`, awaiting formal registration)
  - `meter_role_known = False` & `parent_relationship_verified = False` (zero topology in export; SLD required)
  - **`can_participate_in_aggregation = False`** across all `32` meters until hierarchy (`parent_meter_id`, `scope_type`, `include_in_plant_total`) is confirmed from an authoritative SLD.
- **Data Availability Tiers:** `17` logical meters report core fields at all `25` UTC timestamps (`16` of those also have `MDI` at `25/25`, while `1 / APFC_Slitting` has `43` core fields frozen electrically + varying `Temperature`). `15` meters (`5`, `8–15`, `16–20`, `24`, `28`) show multi-hour gaps (`16–21 / 25` core timestamps).

---

## 4. Field & Parameter Inventory Summary (`45` Distinct Source Fields)

Complete machine-readable field catalog: [step-4c-5-plant-2011-field-inventory.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-5-plant-2011-field-inventory.csv).

| Provisional Category | Source Fields (`45` total) | Seeded Catalog Coverage (`seed_reference_catalogs.py`) | Key Readiness & Compatibility Issues |
|---|---|---|---|
| **Energy** (`1`) | `EnergyConsumption` | Candidate: `energy_consumption` (`kWh`, `cumulative_register`, `min=0`) | Monotonically non-decreasing (`689` rows, `0` drops); raw unit (`kWh` vs `Wh` vs unscaled CT/PT) and rollover max unconfirmed. |
| **Active power** (`4`) | `ActivePowerAVG`, `ActivePowerR`, `ActivePowerY`, `ActivePowerB` | `ActivePowerAVG` → candidate `active_power` (`kW`); `R/Y/B` unseeded | Unit & scaling unconfirmed; `203` minor negative values (down to `-0.3763`) trigger `BELOW_MIN_VALID_VALUE` if `min_valid_value=0`. |
| **Apparent power** (`4`) | `ApparentPowerAVG`, `ApparentPowerR`, `ApparentPowerY`, `ApparentPowerB` | `ApparentPowerAVG` → candidate `apparent_power` (`kVA`); `R/Y/B` unseeded | Unit & scaling unconfirmed (`min=0.0`, all non-negative). |
| **Reactive power** (`4`) | `ReactivePowerAVG`, `ReactivePowerR`, `ReactivePowerY`, `ReactivePowerB` | **None** (`kVAr` unit & parameter not in seed catalog) | Bidirectional signed (`-103.1062` to `+88.117`); requires decision on scope & signed bounds. |
| **Voltage** (`8`) | `VoltageP2NAVG/R/Y/B`, `VoltageP2PAVG/R/Y/B` | `voltage` (`V`) — ambiguous between P2N (~230 V) and P2P (~400 V); `R/Y/B` unseeded | Must select canonical target (`voltage_p2n` vs `voltage_p2p` or single `voltage` parameter). |
| **Current** (`4`) | `CurrentAVG`, `CurrentR`, `CurrentY`, `CurrentB` | `CurrentAVG` → candidate `current` (`A`); `R/Y/B` unseeded | Unit & CT scaling unconfirmed (`0.0` to `399.969`). |
| **Power factor** (`4`) | `PowerFactorAVG`, `PowerFactorR`, `PowerFactorY`, `PowerFactorB` | `PowerFactorAVG` → candidate `power_factor` (`ratio`, **`min=0, max=1`**) | **Bound conflict:** `285/689` `PowerFactorAVG` rows are negative (`[-1, 0)`), failing `min_valid_value=0` unless 4-quadrant bounds are approved. |
| **Frequency** (`1`) | `Frequency` | Candidate: `frequency` (`Hz`, `min=0`) | `0.0` occurs strictly on `1 (APFC_Slitting)`; other meters ~`50 Hz`. |
| **Demand** (`1`) | `MDI` | `maximum_demand` (`kVA`, `interval_delta`) — **DO NOT AUTO-MAP** | **Unresolved:** Values behave like cumulative counters (`0.0–2,490,627.75`), exhibit `0.0` dropouts (`56` rows), alternate series on `23 (EH_1)`, and split tag `(1, WBL_1_Coil_Feed_Line)`. |
| **Harmonics and THD** (`9`) | `THD_CurrentR/Y/B`, `THD_PowerR/Y/B`, `THD_VoltageR/Y/B` | **None** | `%` unit exists in seed, but no THD parameters exist; `138` rows exceed `100%` (up to `1590.84`) during low load. |
| **Phase angles** (`3`) | `PhaseAngle12`, `PhaseAngle23`, `PhaseAngle31` | **None** (`deg` unit missing) | Out of seeded catalog scope unless engineering requests phase-angle telemetry. |
| **Temperature** (`1`) | `Temperature` | **None** (`degC` unit missing) | Observed `21.0–39.0`; only varying parameter on `1 (APFC_Slitting)`. |
| **Unknown or unresolved** (`1`) | `value` | **None** | `25` empty rows without `meter_id`/`meter_name`; quarantine only. |

---

## 5. Meter-to-Parameter Mapping Readiness Matrix

All `1,408` observed `(meter_id, meter_name, measurement, field)` series are inventoried with explicit readiness statuses, missing information, and recommended next actions in [step-4c-5-mapping-readiness-matrix.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-5-mapping-readiness-matrix.csv).

---

## 6. Engineering Information Request Checklist

The complete standalone engineering questionnaire covering hardware, CT/PT scaling, units, register semantics, rollover, `MDI`, signed power factor, reverse power flow, SLD hierarchy, acquisition cadence, and timestamp conventions is documented in [step-4c-5-engineering-information-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-5-engineering-information-checklist.md).

---

## 7. Prioritized Pilot Recommendation (Manageable Initial Subset)

Before attempting full 32-meter × 44-field configuration, configure and replay a focused **4-meter × 6-parameter pilot (`24` mappings)** in an isolated test database **only after obtaining engineering approvals**.

### Recommended Pilot Meters (`4` of `32`)

| Pilot Meter | Why Selected (Strictly Observed Data Criteria) | Specific Verification / Approval Required Before Mapping |
|---|---|---|
| **`2` (`Plant_SSC_1`)** | Complete `25/25` timestamp attendance (`1,100` rows, highest observed `EnergyConsumption` span `5,273,382.0–5,275,248.0`, `ActivePowerAVG` up to `263.387`, zero negative `ActivePowerAVG` or `PowerFactorAVG`). Ideal clean baseline meter without claiming incomer status. | Confirm units, CT/PT scaling, `EnergyConsumption` register limits, and whether it is a plant/substation feeder on the verified SLD. |
| **`4` (`EOT-5/6/7`)** | Complete `25/25` timestamp attendance with continuous hourly energy increments (`+24` positive deltas, `64,119.95–64,167.13`) plus `4/25` negative `PowerFactorAVG` occurrences (`-0.995..-0.978`). Tests normal continuous load + signed PF handling cleanly. | Confirm units, CT/PT scaling, `EnergyConsumption` rollover spec, and signed `power_factor` policy. |
| **`21` (`Tool_Room`)** | Complete `25/25` timestamps with intermittent active/idle behavior (`16` positive + `8` zero `EnergyConsumption` deltas, `12/25` negative `PowerFactorAVG` values). Exercises zero-delta cumulative intervals and idle-load PF edge cases. | Same unit/scaling/rollover + signed PF confirmation. |
| **`16` (`WBL_1_Coil_Feed_Line`)** | Confirmed identity (`16 = WBL_1_Coil_Feed_Line`), exhibits real operational **6-hour nighttime absence (`20:00Z–01:00Z`)**, minor negative `ActivePowerAVG` (`-0.0329`), and negative `PowerFactorAVG` (`-0.999`). Stress-tests freshness offline transitions, multi-hour gap handling in `cumulative_register.py`, and tag-conflict isolation (`(1, WBL_1_Coil_Feed_Line)` `MDI` must remain excluded). | Same approvals plus gap-handling expectations (`expected_interval_seconds`, `freshness_stale_seconds`, `offline_timeout_seconds`) and confirmation that `(1, WBL_1_Coil_Feed_Line)` `MDI` stays excluded. |

*Why exclude `1 (APFC_Slitting)` and `23 (EH_1)` from Pilot Wave 1?* Meter `1` has frozen electrical channels (`0.0` / `PF=-1.0`) and lacks `MDI` under `APFC_Slitting`, while `23 (EH_1)` has anomalous dual-series `MDI` jumps; both belong in **Wave 2** after controls engineering explains their field behavior.

### Recommended Pilot Parameters (`6` AVG / Core Fields — Exclude `MDI` & Secondary Fields in Wave 1)

| Export Field | Proposed Target Parameter | Required Pre-Configuration Engineering Approval |
|---|---|---|
| `EnergyConsumption` | `energy_consumption` | Unit (`kWh`/`Wh`/`kVAh`), scaling factor, `register_max_value`, `reset_policy` |
| `ActivePowerAVG` | `active_power` | Unit (`kW`/`W`), scaling factor, negative noise/reverse-power bound (`min_valid_value`) |
| `ApparentPowerAVG` | `apparent_power` | Unit (`kVA`/`VA`), scaling factor |
| `CurrentAVG` | `current` | Unit (`A`), CT scaling confirmation |
| `VoltageP2NAVG` *(or `VoltageP2PAVG`)* | `voltage` *(pending P2N vs P2P decision)* | Canonical voltage convention + PT scaling confirmation |
| `PowerFactorAVG` | `power_factor` | Explicit policy approval for signed `[-1, 1]` bounds vs `[0, 1]` |

> **Explicit Exclusion:** Do **not** include `MDI`, `ReactivePower*`, `THD_*`, `PhaseAngle*`, per-phase `R/Y/B`, `Temperature`, or `include_in_plant_total=True` aggregation in Pilot Wave 1 until engineering responses resolve them.

---

## 8. Sequence of Next Steps Before Live Replay

1. **Engineering Sign-Off:** Complete [step-4c-5-engineering-information-checklist.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-5-engineering-information-checklist.md) with electrical/controls engineering and obtain the verified SLD.
2. **Database Schema Alignment (When Approved):** Apply Alembic migrations `0003`–`0005` (`alembic upgrade head`) and run `seed_reference_catalogs.py` against a staging/target database (still unapplied in current PostgreSQL at `0002`).
3. **Policy & Catalog Updates (If Approved):** Update `power_factor` signed bounds (and add `kVAr`/`deg`/`degC`/per-phase parameters if approved).
4. **Pilot Replay Verification:** Register the 4-meter pilot (`include_in_plant_total=False`), configure `verified` `MeterParameterMapping` rows (`source_measurement="ENERGY_DATA/2011"`, `source_tag_filters={"meter_id": "<id>", "plantId": "2011", "companyId": "JBMGroup"}`), and replay the Plant `2011` CSV in bounded batches via `replay_csv_through_ingestion_pipeline`.
