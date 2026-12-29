# Milestone W2A — Synthetic Water Master-Data Registration Report (Dry-Run Only)

**Status:** Dry-Run Verified & Ready for Persist Authorization (No PostgreSQL writes executed; no telemetry ingested; no dataset/frontend changes; no Git commit or push)  
**Source Metadata:**  
- [water_manifest.json](../synthetic_data/water_pilot_v1/water_manifest.json)  
- [water_meters.json](../synthetic_data/water_pilot_v1/water_meters.json)  
**Target Database:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)

---

## 1. Deliverables Created

1. **[register_synthetic_water_master_data.py](../backend/scripts/register_synthetic_water_master_data.py)**  
   Idempotent CLI registration script validating the synthetic Water JSON metadata and preparing atomic master-data registration for:
   - **Plant:** `SIM-PLANT-WATER-01` (`plant_code="SIM-WTR-01"`, `plant_name="Synthetic Water Pilot Plant (Simulated)"`, `timezone="Asia/Kolkata"`, `location="Simulated Water Dataset (Non-Production)"`)
   - **Telemetry Source:** `SRC-SYNTHETIC-WATER-SIM` (`source_name="Synthetic Water Pilot CSV Simulator"`, `source_type="manual"`, `influx_bucket="SYNTHETIC_WATER_SIM"`, `default_timezone="UTC"`)
   - **Meters (`6`):** `SIM-WTR-M01` through `SIM-WTR-M06` (`utility_type="water"`, parents inserted prior to child `SIM-WTR-M06`)
   - **Meter Parameters (`12`):** `water_flow_rate` (`KL/hr`, `instantaneous`, `expected_interval_seconds=None`) and `total_volume` (`KL`, `cumulative_register`, `reset_policy="flag_unavailable"`, `expected_interval_seconds=900`, `dedup_policy="latest_wins"`) on each of the 6 meters
   - **Source Parameter Mappings (`12`):** `source_measurement="SYNTHETIC_WATER_DATA/SIM"`, `source_field="WaterFlowRate"` / `"TotalVolume"`, `source_tag_filters={"dataset": "synthetic_water_pilot_v1", "is_synthetic": "true", "plant_id": "SIM-PLANT-WATER-01", "utility_type": "water"}`, `source_data_type="float"`, `conversion_factor=1`, `conversion_offset=0`, `mapping_status="verified"`

2. **[test_synthetic_water_registration.py](../backend/tests/test_synthetic_water_registration.py)**  
   Automated tests covering:
   - Real metadata parsing (`1` plant, `1` source, `6` meters, `12` parameters, `12` mappings, `M06 -> M04`, `M01`/`M02` fresh incomers)
   - Tampered metadata rejection (`is_synthetic != true`, consumer `include_in_plant_total=true`, missing `M06 -> M04` parent link)
   - Dry-run read-only verification (`0` rows written)
   - Single-transaction persist + repeat-run idempotency + CSV lookup compatibility (`build_csv_series_lookup_from_db`) + Plant `2011` non-interference
   - Conflict detection and full atomic transaction rollback on failure
   - CLI default `--mode dry-run` and mandatory `--confirm REGISTER-SYNTHETIC-WATER-PILOT` guard for `--mode persist`

---

## 2. Safeguards Implemented

- **CLI Mode Guard:** Defaults strictly to `--mode dry-run` (pure read-only verification with zero ORM mutations). Persistence requires `--mode persist --confirm REGISTER-SYNTHETIC-WATER-PILOT`.
- **Metadata & Anti-Double-Counting Validation (`load_synthetic_water_spec`):**
  - Verifies `is_synthetic=true` in both JSON artifacts and blocks targeting `plant_id="2011"`.
  - Validates exact 6 meters, `utility_type="water"`, `SIM-WTR-M06` -> `parent_meter_id="SIM-WTR-M04"` (`meter_role="sub_feeder"`), `include_in_plant_total=true` strictly on `SIM-WTR-M01` and `SIM-WTR-M02` (`scope_type="plant"`, `meter_role="fresh_incomer"`), and runs `validate_meter_hierarchy`.
  - Verifies exact units (`KL/hr`, `KL`), reading modes (`instantaneous`, `cumulative_register`), `reset_policy="flag_unavailable"`, and `expected_interval_seconds=900` on `total_volume`.
- **Database & Catalog Preflight (`_verify_database_and_catalogs`):** Confirms `current_database() == "utility_dashboard_test"`, `alembic_version == "0006_telemetry_persistence"`, and active `MeasurementParameter` / `EngineeringUnit` definitions for `water_flow_rate` (`KL/hr`) and `total_volume` (`KL`).
- **Conflict Detection & Atomic Transaction:** Existing matching records are preserved without overwrite; any attribute drift or unexpected extra meter/parameter/mapping raises `MasterDataConflictError` and rolls back the entire transaction cleanly.
- **Plant 2011 Protection:** Captures `plant_id="2011"` meter and parameter counts before and after execution (`31` meters, `278` parameters) and fails if they differ.

---

## 3. Dry-Run Verification Output (`utility_dashboard_test`)

Command executed:
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.register_synthetic_water_master_data
```

Observed JSON output:
- `mode`: `"dry-run"` (`dry_run: true`)
- `database_name`: `"utility_dashboard_test"`
- `alembic_revision`: `"0006_telemetry_persistence"`
- `plant_id`: `"SIM-PLANT-WATER-01"` (`plant_created: 1`, `plant_existing: 0`)
- `source_id`: `"SRC-SYNTHETIC-WATER-SIM"` (`source_created: 1`, `source_existing: 0`)
- `expected_meter_count`: `6` (`meters_created: 6`, `meters_existing: 0`)
- `registered_meter_ids`: `["SIM-WTR-M01", "SIM-WTR-M02", "SIM-WTR-M03", "SIM-WTR-M04", "SIM-WTR-M05", "SIM-WTR-M06"]`
- `fresh_incomer_meter_ids`: `["SIM-WTR-M01", "SIM-WTR-M02"]`
- `m06_parent_meter_id`: `"SIM-WTR-M04"`
- `expected_parameter_count`: `12` (`parameters_created: 12`, `parameters_existing: 0`)
- `expected_mapping_count`: `12` (`mappings_created: 12`, `mappings_existing: 0`)
- `hierarchy_valid`: `true`
- `plant_2011_meters_before` / `plant_2011_meters_after`: `31` / `31`
- `plant_2011_parameters_before` / `plant_2011_parameters_after`: `278` / `278`

---

## 4. Automated Test Results & Post-Dry-Run Database Integrity

1. **Pytest (`tests/test_synthetic_water_registration.py` + `tests/test_plant_2011_energy_registration.py`):**
   - Command: `.\.venv\Scripts\python.exe -m pytest tests/test_synthetic_water_registration.py tests/test_plant_2011_energy_registration.py -v`
   - Result: **`9 passed, 0 failed, 0 skipped`** (`1.30s`; `6` new W2A tests + `3` existing Plant 2011 registration tests).
2. **PostgreSQL Read-Only Post-Dry-Run Row Counts (`utility_dashboard_test`):**
   - `plants`: `1`
   - `telemetry_sources`: `1`
   - `meters`: `31`
   - `meter_parameters`: `278`
   - `meter_parameter_mappings`: `278`
   - `telemetry_ingestion_jobs`: `5`
   - `telemetry_source_observations`: `5,951`
   - `normalized_telemetry_samples`: `5,951`
   - `cumulative_register_intervals`: `639`
   - `quarantined_telemetry_records`: `50`
   - Confirmed zero PostgreSQL rows were added or modified by the dry-run.
3. **Non-Interference:** Synthetic dataset files, frontend files, and Git history remain untouched (`git status --short` shows only the new W2A script, test file, and this report alongside pre-existing untracked files).

---

## 5. Pending Next Step (Requires Explicit Approval)

To persist the validated master-data records in PostgreSQL (only after taking a fresh backup and authorizing `--mode persist`):
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.register_synthetic_water_master_data --mode persist --confirm REGISTER-SYNTHETIC-WATER-PILOT
```
