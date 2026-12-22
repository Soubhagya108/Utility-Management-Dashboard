# MILESTONE 3E — PLANT 2011 HISTORICAL SOURCE FIELD MAPPING REPORT

- **Execution Date:** `2026-12-22`
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`, `postgresql+psycopg`)
- **Alembic Revision:** `0005_meter_registry` (`VERIFIED`)
- **Scope:** Atomic, idempotent creation and verification of the `20` source-field mappings (`4` pilot meters × `5` electricity fields) from Plant `2011` (`ENERGY_DATA/2011`) to `SRC-PLANT2011-INFLUX-HIST`, with zero telemetry ingestion or replay executed.

---

## 1. Preflight & Actual Dataset Inspection (**VERIFIED**)

### Database & Master-Data Preflight
| Check Item | Verified Result |
|---|---|
| Target DB & Alembic Revision | `utility_dashboard_test` (`localhost:5432`), revision `0005_meter_registry` |
| Reference Catalog | `engineering_units = 29`, `measurement_parameters = 24` |
| Plant & Source | `Plant('2011', is_active=True)`, `TelemetrySource('SRC-PLANT2011-INFLUX-HIST', is_active=True)` |
| Registered Pilot Meters (`4`) | `'2'` (`Plant_SSC_1`), `'4'` (`EOT-5/6/7`), `'16'` (`WBL_1_Coil_Feed_Line`), `'21'` (`Tool_Room`) |
| Registered Meter Parameters (`20`) | IDs `1..20` (`5` approved parameters per pilot meter) |
| Existing Source Mappings | `0` rows |

### Actual Export & Manifest Paths Located
- **CSV Path:** [plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv)
- **Manifest JSON Path:** [plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json)
- **Manifest Metadata:** `plant_id='2011'`, `bucket='NMPL_COMPLEX_EMS'`, `measurement='ENERGY_DATA/2011'`, `aggregation='last reading per field and tag set in each UTC hour'`, `start_utc_inclusive='2026-12-20T07:08:26Z'`, `end_utc_exclusive='2026-12-21T07:08:26Z'`, `row_count=30359`, `meter_count=33`.

### Source Field Availability by Pilot Meter (Direct CSV Verification)
Zero mismatched meter names (`bad_ident = []`) were found under IDs `2`, `4`, `16`, or `21`; every row for those IDs carries `measurement='ENERGY_DATA/2011'` and `other_tags_json='{"companyId": "JBMGroup", "plantId": "2011"}'`:

| Meter ID | Exact CSV `meter_name` | `ActivePowerAVG` | `ReactivePowerAVG` | `ApparentPowerAVG` | `PowerFactorAVG` | `Frequency` |
|---|---|---:|---:|---:|---:|---:|
| `'2'` | `Plant_SSC_1` | `25` | `25` | `25` | `25` | `25` |
| `'4'` | `EOT-5/6/7` | `25` | `25` | `25` | `25` | `25` |
| `'16'` | `WBL_1_Coil_Feed_Line` | `19` | `19` | `19` | `19` | `19` |
| `'21'` | `Tool_Room` | `25` | `25` | `25` | `25` | `25` |

---

## 2. Mapping Model, Rules & Constraint Findings (**VERIFIED**)

Inspected [meter.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/meter.py#L345-L501), [services/meters.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/meters.py#L1010-L1090), and [telemetry_csv_replay.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_csv_replay.py):

- **Partial Unique & Check Constraints (`meter_parameter_mappings`):** `uq_mpm_active_open_end` enforces uniqueness on `(meter_parameter_id, priority)` where `is_active IS true AND effective_to IS NULL`; FKs `ON DELETE RESTRICT` to `meter_parameters.id`, `telemetry_sources.source_id`, and `engineering_units.unit_code`.
- **Chosen Configuration Rationale (No Invented Rules):**
  - `priority = 1`, `effective_from = None`, `effective_to = None`: Single historical source open-ended mapping (`priority >= 1`).
  - `source_measurement = 'ENERGY_DATA/2011'`, exact `source_field`: Verified against manifest & CSV.
  - `source_tag_filters = {'companyId': 'JBMGroup', 'plantId': '2011'}`: Exact contents of CSV `other_tags_json`. Because `meter_id` is stored in its own CSV column (not inside `other_tags_json`), omitting `'meter_id'` from `source_tag_filters` lets `_match_candidates_for_row()` match `Meter.meter_id == csv_meter_id` cleanly.
  - `source_data_type = 'float'`, `source_unit_code = <target_unit_code>`: Required non-null for numeric promoted mappings by `validate_mapping_completeness()`.
  - `conversion_factor = Decimal('1')`, `conversion_offset = Decimal('0')`: Sign-preserving identity mapping; no CT/PT multipliers applied.
  - `timestamp_convention = 'point_in_time'`, `source_timestamp_tz = 'UTC'`: Matches UTC `Z` hourly-last export timestamps without inventing interval integration bounds.
  - `mapping_status = 'verified'`, `is_active = True`: Promoted non-draft active status verified against actual CSV series & milestone engineering rules.

---

## 3. All 20 Intended Mappings Registered & Verified (**VERIFIED**)

Registered atomically inside a single transaction (`with db.begin():`) after running schema completeness, active source/unit, unit-compatibility, and overlap checks:

| Mapping ID | `meter_parameter_id` | Meter (`meter_id` / `meter_name`) | `source_field` | `parameter_code` | Unit (`source`/`target`) | Status | Verification |
|---:|---:|---|---|---|---|---|---|
| `1` | `1` | `'2'` (`Plant_SSC_1`) | `ActivePowerAVG` | `active_power` | `kW` / `kW` | `verified` | SQL + API `200` + Resolver |
| `2` | `2` | `'2'` (`Plant_SSC_1`) | `ReactivePowerAVG` | `reactive_power` | `kVAr` / `kVAr` | `verified` | SQL + API `200` + Resolver |
| `3` | `3` | `'2'` (`Plant_SSC_1`) | `ApparentPowerAVG` | `apparent_power` | `kVA` / `kVA` | `verified` | SQL + API `200` + Resolver |
| `4` | `4` | `'2'` (`Plant_SSC_1`) | `PowerFactorAVG` | `power_factor` | `ratio` / `ratio` | `verified` | SQL + API `200` + Resolver |
| `5` | `5` | `'2'` (`Plant_SSC_1`) | `Frequency` | `frequency` | `Hz` / `Hz` | `verified` | SQL + API `200` + Resolver |
| `6` | `6` | `'4'` (`EOT-5/6/7`) | `ActivePowerAVG` | `active_power` | `kW` / `kW` | `verified` | SQL + API `200` + Resolver |
| `7` | `7` | `'4'` (`EOT-5/6/7`) | `ReactivePowerAVG` | `reactive_power` | `kVAr` / `kVAr` | `verified` | SQL + API `200` + Resolver |
| `8` | `8` | `'4'` (`EOT-5/6/7`) | `ApparentPowerAVG` | `apparent_power` | `kVA` / `kVA` | `verified` | SQL + API `200` + Resolver |
| `9` | `9` | `'4'` (`EOT-5/6/7`) | `PowerFactorAVG` | `power_factor` | `ratio` / `ratio` | `verified` | SQL + API `200` + Resolver |
| `10` | `10` | `'4'` (`EOT-5/6/7`) | `Frequency` | `frequency` | `Hz` / `Hz` | `verified` | SQL + API `200` + Resolver |
| `11` | `11` | `'16'` (`WBL_1_Coil_Feed_Line`) | `ActivePowerAVG` | `active_power` | `kW` / `kW` | `verified` | SQL + API `200` + Resolver |
| `12` | `12` | `'16'` (`WBL_1_Coil_Feed_Line`) | `ReactivePowerAVG` | `reactive_power` | `kVAr` / `kVAr` | `verified` | SQL + API `200` + Resolver |
| `13` | `13` | `'16'` (`WBL_1_Coil_Feed_Line`) | `ApparentPowerAVG` | `apparent_power` | `kVA` / `kVA` | `verified` | SQL + API `200` + Resolver |
| `14` | `14` | `'16'` (`WBL_1_Coil_Feed_Line`) | `PowerFactorAVG` | `power_factor` | `ratio` / `ratio` | `verified` | SQL + API `200` + Resolver |
| `15` | `15` | `'16'` (`WBL_1_Coil_Feed_Line`) | `Frequency` | `frequency` | `Hz` / `Hz` | `verified` | SQL + API `200` + Resolver |
| `16` | `16` | `'21'` (`Tool_Room`) | `ActivePowerAVG` | `active_power` | `kW` / `kW` | `verified` | SQL + API `200` + Resolver |
| `17` | `17` | `'21'` (`Tool_Room`) | `ReactivePowerAVG` | `reactive_power` | `kVAr` / `kVAr` | `verified` | SQL + API `200` + Resolver |
| `18` | `18` | `'21'` (`Tool_Room`) | `ApparentPowerAVG` | `apparent_power` | `kVA` / `kVA` | `verified` | SQL + API `200` + Resolver |
| `19` | `19` | `'21'` (`Tool_Room`) | `PowerFactorAVG` | `power_factor` | `ratio` / `ratio` | `verified` | SQL + API `200` + Resolver |
| `20` | `20` | `'21'` (`Tool_Room`) | `Frequency` | `frequency` | `Hz` / `Hz` | `verified` | SQL + API `200` + Resolver |

---

## 4. Created vs Already-Registered Counts & Idempotency (**VERIFIED**)

- **Run 1:** `created = 20`, `already_registered = 0`, `total = 20`
- **Run 2 (Idempotency Re-Check):** `created = 0`, `already_registered = 20`, `total = 20`

Zero duplicate mappings created and zero existing rows modified.

---

## 5. Read-Only Mapping Resolver & API Verification Results (**VERIFIED**)

All checks ran read-only without ingesting or persisting any telemetry samples:

1. **`resolve_mapping_for_timestamp(db, meter_parameter_id=1..20, timestamp='2026-12-20T15:00:00Z', source_id='SRC-PLANT2011-INFLUX-HIST')`:**
   - **Result:** `20/20 PASSED` — every parameter returned its exact `mapping_id`, `source_field`, `source_unit_code`, `conversion_factor == 1`, and `conversion_offset == 0`.
2. **`CsvSeriesLookup.resolve_series(...)` (built from DB via `build_csv_series_lookup_from_db()`):**
   - **All 20 Pilot Pairs:** `20/20 PASSED` -> returned exact `meter_parameter_id` `1..20`.
   - **Deferred Fields Check (`EnergyConsumption`, `MDI`, `VoltageP2NAVG`, `CurrentAVG`):** Confirmed unmapped (`None`, `unmapped_field`).
3. **GET Mapping APIs (`TestClient(app)`):**
   - `GET /api/v1/meters/{meter_id}/parameters/{meter_parameter_id}/mappings`: **`20/20 PASSED (HTTP 200)`**, each returning `total = 1` with matching mapping `id`.

---

## 6. Meter 1 / Meter 16 Identity-Conflict Handling (**VERIFIED**)

- Confirmed `25` conflicting rows in the source CSV have `meter_id='1'`, `meter_name='WBL_1_Coil_Feed_Line'` (`MDI` field).
- Meter `'1'` was **not** registered and **not** mapped to Meter `'16'`. Source CSV observations remain unmodified.
- Read-only verification confirmed both `_check_meter_identity(csv_meter_id='1', csv_meter_name='WBL_1_Coil_Feed_Line', ...)` -> **`conflicting_meter_identity`** AND `lookup.resolve_series(csv_meter_id='1', csv_meter_name='WBL_1_Coil_Feed_Line', field_name='ActivePowerAVG', ...)` -> **`(None, 'unmapped_meter')`** (zero cross-meter leakage onto ID `16`).

---

## 7. Final Database Counts & Alembic Revision (**VERIFIED**)

| Table | Before Milestone 3E | After Milestone 3E | Status |
|---|---:|---:|---|
| `alembic_version` | `1` | `1` | `0005_meter_registry` |
| `engineering_units` | `29` | `29` | Unchanged |
| `measurement_parameters` | `24` | `24` | Unchanged |
| `plants` | `1` | `1` | Unchanged (`'2011'`) |
| `telemetry_sources` | `1` | `1` | Unchanged (`'SRC-PLANT2011-INFLUX-HIST'`) |
| `meters` | `4` | `4` | Unchanged (`'2'`, `'4'`, `'16'`, `'21'`) |
| `meter_parameters` | `20` | `20` | Unchanged (IDs `1..20`) |
| `meter_parameter_mappings` | `0` | **`20`** | Verified active mappings (IDs `1..20`) |
| `areas` | `0` | `0` | Unchanged |
| `equipment` | `0` | `0` | Unchanged |
| `meter_equipment_links` | `0` | `0` | Unchanged |
| `electricity_measurements` | `1` | `1` | Unchanged |
| `electricity_readings` | `0` | `0` | Unchanged |

---

## 8. Blockers, Unresolved Issues & Explicit Out-of-Scope Confirmation

- **Blockers / Errors During Mapping Registration:** None (`0` errors; minor `StarletteDeprecationWarning` on `TestClient` only).
- **Remaining Unresolved Decisions (Deferred Outside Milestone 3E):** `EnergyConsumption` register vs delta semantics, `MDI` physical reset semantics, `Voltage` (`P2N` vs `P2P`) selection, `CurrentAVG` pilot confirmation, `-0.0329` kW physical root cause on Meter `16`, Plant `2011` SLD hierarchy, and telemetry persistence schema (`Migration 0006`).
- **Explicit Telemetry / Scope Confirmation:**
  - **Zero CSV readings imported or replayed.**
  - **Zero telemetry observations, normalized samples, or quarantine rows created.**
  - **Zero changes to meters, meter parameters, reference catalogs, migrations, backend/frontend code, InfluxDB connectivity, or Git state** (`docs/milestone_3E_plant2011_historical_field_mapping_report.md` created as requested deliverable only).

*Milestone 3E complete. Stopping here pending review; not proceeding to telemetry ingestion.*
