# MILESTONE 2B — CONTROLLED DATABASE BACKUP & MIGRATION REPORT

- **Report Date:** `2026-12-22`
- **Project:** Utility Management Dashboard
- **Execution Mode:** Controlled backup and schema upgrade (`0002_electricity_measurements` -> `0005_meter_registry`)
- **Out-of-Scope Confirmation:** Zero reference catalog seeds executed, zero Plant 2011 / meter / mapping records created, zero CSV data imported, zero `0006` migration created, zero application code or auth changes made, and zero Git commits/pushes executed.

---

## 1. Target Database Verification (**VERIFIED**)

| Parameter | Expected | Actual Verified |
|---|---|---|
| Engine & Driver | PostgreSQL (`postgresql+psycopg`) | `postgresql+psycopg` (`psycopg` v3), PostgreSQL `19.0` |
| Host & Port | `localhost:5432` | `localhost:5432` |
| Database Name | `utility_dashboard_test` | `utility_dashboard_test` |
| Role Privileges | Non-superuser check | `is_superuser = off`, `rolcreatedb = False` |

*(No passwords or connection strings were exposed.)*

---

## 2. Pre-Migration Alembic Revision (**VERIFIED**)

- **Live Connected DB Revision:** `0002_electricity_measurements`
- **Alembic Head Revision:** `0005_meter_registry (head)` (single linear head; migrations `0003`, `0004`, `0005` pending)
- **Pre-Migration Table Row Baseline:**
  - `electricity_measurements`: `1`
  - `electricity_readings`: `0`
  - `alembic_version`: `1` (`[('0002_electricity_measurements',)]`)

---

## 3. Backup Filename, Location, Size & Verification Result (**VERIFIED**)

| Attribute | Result |
|---|---|
| **Tool** | `C:\Program Files\PostgreSQL\19\bin\pg_dump.exe` (`format=custom`, gzip compressed) |
| **Filename** | `utility_dashboard_test_pre_migration_20261222.dump` |
| **Location** | `C:\Users\soubhagya.vashistha\Documents\PROJECTS\db_backups\utility_management_dashboard\utility_dashboard_test_pre_migration_20261222.dump` (outside application source directories) |
| **Exit Code & File Size** | `pg_dump rc = 0`, exists = `True`, size = `11,082` bytes |
| **Archive Verification (`pg_restore --list`)** | `rc = 0`; valid custom archive (`Dump Version: 1.16-0`, PostgreSQL `19.0`) containing `25` TOC entries covering `alembic_version`, `electricity_measurements`, `electricity_readings`, sequences, defaults, table data, PK constraints, and all 4 pre-migration indexes |

---

## 4. Restore Verification Status (**VERIFIED NOT PERFORMED — PRIVILEGE CONSTRAINT**)

- Live restore into a separate temporary database was **not performed** because the configured role (`utility_app`) has `rolcreatedb = False` (`is_superuser = off`), preventing creation of a temporary verification database without elevated credentials.
- Archive structural readability and object completeness were verified via `pg_restore --list` (`rc = 0`, 25 TOC entries), and no restore was ever executed over `utility_dashboard_test`.

---

## 5. Exact Migrations Executed (**VERIFIED**)

### Attempt 1 — Restricted Sandbox (Failed Before Connecting)
- **Command:** `alembic upgrade head` (run in standard network-restricted sandbox)
- **Result:** Exit code `1` (`sqlalchemy.exc.OperationalError` / `psycopg.OperationalError`)
- **Preserved Error:**
  - `connection failed: connection to server at "::1", port 5432 failed: Permission denied (0x0000271D/10013)`
  - Failed on both `127.0.0.1:5432` and `::1:5432` due to sandbox outbound local TCP socket restriction before reaching PostgreSQL. Zero database state or Alembic revisions were modified.

### Attempt 2 — Unsandboxed Local DB Execution (Succeeded)
- **Command:** `alembic upgrade head` (executed outside sandbox against verified target `localhost:5432/utility_dashboard_test`)
- **Result:** Exit code `0`
- **Sequential Migrations Applied:**
  1. `0003_master_data_core` (`0003_create_master_data_core.py`)
  2. `0004_equipment_registry` (`0004_create_equipment_registry.py`)
  3. `0005_meter_registry` (`0005_create_meter_registry.py`)

---

## 6. Final Alembic Revision (**VERIFIED**)

- **`alembic current`:** `0005_meter_registry (head)`
- **`alembic heads`:** `0005_meter_registry (head)` (1 head, 0 pending migrations)
- **Live `alembic_version` query (including post-test recheck):** `[('0005_meter_registry',)]`

---

## 7. Tables, Keys & Constraints Created (**VERIFIED**)

All `10` expected master-data tables were inspected directly in PostgreSQL (`utility_dashboard_test`), each confirming `0` rows (unseeded):

| Table | Rows | Primary Key | Foreign Keys (`ON DELETE RESTRICT`) | Unique / Partial Unique Constraints & Indexes |
|---|---:|---|---|---|
| `engineering_units` | `0` | `['unit_code']` | — | `ix_engineering_units_quantity_active` (`['quantity_type', 'is_active']`) |
| `measurement_parameters` | `0` | `['parameter_code']` | `default_unit_code -> engineering_units.unit_code` | `ix_measurement_parameters_default_unit_code`, `ix_measurement_parameters_utility_active` |
| `plants` | `0` | `['plant_id']` | — | `uq_plants_plant_code` (`['plant_code']`), `ix_plants_is_active` |
| `areas` | `0` | `['area_id']` | `parent_area_id -> areas.area_id`, `plant_id -> plants.plant_id` | Partial uniques `uq_areas_plant_root_name` (`['plant_id', 'area_name']`), `uq_areas_plant_parent_name` (`['plant_id', 'parent_area_id', 'area_name']`); `ix_areas_parent_area_id`, `ix_areas_plant_active` |
| `equipment` | `0` | `['equipment_id']` | `area_id -> areas.area_id`, `plant_id -> plants.plant_id`, `rated_capacity_unit -> engineering_units.unit_code` | `uq_equipment_plant_equipment_code` (`['plant_id', 'equipment_code']`); `6` indexes (`ix_equipment_area_id`, `is_active`, `plant_active`, `rated_capacity_unit`, `type`, `utility_domain`) |
| `telemetry_sources` | `0` | `['source_id']` | — | `uq_telemetry_sources_source_name` (`['source_name']`), `ix_telemetry_sources_type_active` |
| `meters` | `0` | `['meter_id']` | `area_id -> areas.area_id`, `parent_meter_id -> meters.meter_id`, `plant_id -> plants.plant_id` | `uq_meters_plant_meter_code` (`['plant_id', 'meter_code']`); `4` indexes (`ix_meters_area_id`, `parent_meter_id`, `plant_active`, `utility_active`) |
| `meter_equipment_links` | `0` | `['meter_id', 'equipment_id']` | `equipment_id -> equipment.equipment_id`, `meter_id -> meters.meter_id` | `ix_meter_equipment_links_equipment_id` |
| `meter_parameters` | `0` | `['id']` | `meter_id -> meters.meter_id`, `parameter_code -> measurement_parameters.parameter_code`, `target_unit_code -> engineering_units.unit_code` | `uq_meter_parameters_meter_param` (`['meter_id', 'parameter_code']`); `3` indexes (`ix_meter_parameters_meter_active`, `parameter_code`, `target_unit_code`) |
| `meter_parameter_mappings` | `0` | `['id']` | `meter_parameter_id -> meter_parameters.id`, `source_id -> telemetry_sources.source_id`, `source_unit_code -> engineering_units.unit_code` | Partial unique `uq_mpm_active_open_end` (`['meter_parameter_id', 'priority']`); `3` indexes (`ix_mpm_param_priority_active`, `source_measurement`, `source_unit_code`) |

---

## 8. Before / After Legacy Row Counts (**VERIFIED**)

| Legacy Table | Pre-Migration Count | Post-Migration Count | Post-Test Recheck Count | Integrity |
|---|---:|---:|---:|---|
| `electricity_measurements` | `1` | `1` | `1` | **Unchanged / Intact** |
| `electricity_readings` | `0` | `0` | `0` | **Unchanged / Intact** |

---

## 9. Database & Application Verification Results (**VERIFIED**)

1. **Completed Database Tests (`tests/test_database.py`):**
   - Executed `.venv\Scripts\pytest.exe tests/test_database.py -v` post-migration: **`10 passed, 1 StarletteDeprecationWarning in 1.63s`**.
   - Covers `DATABASE_URL` validation, offline password masking, `0002`–`0005` SQLite roundtrips, session cleanup, and Decimal column verification.
2. **Backend Startup & Read-Only PostgreSQL API Check:**
   - FastAPI initialization (`from app.main import app`) succeeded cleanly.
   - Read-only `TestClient` calls against live upgraded `utility_dashboard_test`:
     - `GET /api/v1/readiness` -> `200 {"status": "ready", "database": {"status": "ready"}}`
     - `GET /api/v1/units` -> `200 {"items": [], "total": 0}`
3. **Subsequent Extended Model + App Test Run (`task-1868` — Canceled While Running `test_main.py`):**
   - Command: `pytest tests/test_database.py tests/test_master_data_models.py tests/test_equipment_models.py tests/test_meter_models.py tests/test_main.py -v` (`29` items collected).
   - Observed results prior to stall/cancellation (`task-1868.log`):
     - `tests/test_database.py`: `10 passed`
     - `tests/test_master_data_models.py`: `3 passed`, `1 skipped` (`test_postgresql_master_data_schema_and_constraints_when_configured`)
     - `tests/test_equipment_models.py`: `2 passed`, `1 skipped` (`test_postgresql_equipment_migration_and_constraints_when_configured`)
     - `tests/test_meter_models.py`: `3 passed`, `1 skipped` (`test_postgresql_meter_registry_migration_and_constraints_when_configured`)
     - `tests/test_main.py::test_application_starts`: stalled in the sandboxed Windows environment and the task was canceled (`Tool execution was canceled`).
   - Confirmed via task inspection (`manage_task list`) that no background test process remains active, and confirmed via post-test PostgreSQL query that `utility_dashboard_test` (`0005_meter_registry`, `13` tables, `electricity_measurements = 1`, `electricity_readings = 0`) was completely unaffected.

---

## 10. Errors or Warnings Observed

- **Sandbox TCP Permission Error (Attempt 1):** Standard sandbox mode blocked local TCP connection to `localhost:5432` (`WinError 10013` / `Permission denied`); resolved by running backup, migration, and read-only DB verification outside the sandbox against the verified target.
- **Test Deprecation Warning:** `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
- **Extended Test Batch Cancellation:** `task-1868` stalled after `18 passed, 3 skipped` when starting `tests/test_main.py::test_application_starts` and was terminated/canceled cleanly without restarting tests.
- **Restore Verification Limitation:** `rolcreatedb = False` prevented automated restore into a throwaway database; backup verified via `pg_restore --list`.

---

## 11. Final Status

**FINAL STATUS: `SUCCESS`**

- Target database `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`) verified pre- and post-migration.
- Custom-format PostgreSQL backup created outside the repo and verified readable (`11,082` bytes, `pg_restore --list` `rc = 0`, `25` TOC entries).
- Migrations `0003_master_data_core`, `0004_equipment_registry`, and `0005_meter_registry` applied cleanly in sequence (`alembic current == 0005_meter_registry (head)`).
- Legacy data preserved intact (`electricity_measurements = 1`, `electricity_readings = 0`) and all `10` new master-data tables verified with `0` rows.
- `tests/test_database.py` passed (`10 passed`), backend readiness against `0005_meter_registry` verified (`200 ready`), and all out-of-scope operations strictly avoided.

*Stopping here as instructed. Waiting for review and explicit approval before beginning Milestone 2C.*
