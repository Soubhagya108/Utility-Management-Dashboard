# MILESTONE 2C — REFERENCE CATALOG PREPARATION REPORT

- **Report Date:** `2026-12-22`
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`, `postgresql+psycopg`)
- **Alembic Revision:** `0005_meter_registry` (`VERIFIED`)
- **Out-of-Scope Confirmation:** Zero plants, areas, equipment, telemetry sources, meters, or parameter mappings created; zero CSV rows imported; zero `0006` migrations created; zero frontend/API/auth changes made; zero Git commits or pushes executed.

---

## 1. Initial Catalog & Database State (**VERIFIED**)

Before Milestone 2C changes or seeding, PostgreSQL `utility_dashboard_test` was inspected read-only at revision `0005_meter_registry`:

- `engineering_units`: `0` rows
- `measurement_parameters`: `0` rows
- `plants`, `areas`, `equipment`, `telemetry_sources`, `meters`, `meter_equipment_links`, `meter_parameters`, `meter_parameter_mappings`: `0` rows each
- Legacy `electricity_measurements`: `1` row | `electricity_readings`: `0` rows

---

## 2. Existing Implementation Inspected (**VERIFIED**)

| Component | Path | Findings |
|---|---|---|
| **Unit ORM Model** | [engineering_unit.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/engineering_unit.py) | PK `unit_code` (`String(32)`), `display_symbol` (`String(32)`), `quantity_type` (`String(32)`), `is_active`, non-empty check constraints |
| **Parameter ORM Model** | [measurement_parameter.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/measurement_parameter.py) | PK `parameter_code` (`String(100)`), `default_unit_code` (`FK -> engineering_units.unit_code ON DELETE RESTRICT`), nullable `min_valid_value` / `max_valid_value` (`Numeric(24,8)`), `valid_value_bounds_ordered` check (`NULL` bounds permitted) |
| **Catalog Seed Script** | [seed_reference_catalogs.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py) | Standalone CLI (no FastAPI startup auto-seeding). Initially held `27` `STANDARD_UNITS` and `22` `STANDARD_PARAMETERS` (`seed_reference_catalogs()` checks `db.get(Model, pk) is None`, so it is insert-missing-only and never overwrites existing rows) |
| **Normalization Impact** | [telemetry_normalization.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_normalization.py) | `min_valid_value` / `max_valid_value` determine `BELOW_MIN_VALID_VALUE` / `ABOVE_MAX_VALID_VALUE` (`quality_status = "invalid"`, `is_usable_for_official_kpi = False`) while keeping `raw_value`/`normalized_value` signed |
| **Hierarchy Aggregation Impact** | [hierarchy_aggregation.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/hierarchy_aggregation.py) | `DEFAULT_NON_ADDITIVE_QUANTITY_TYPES` already includes `"dimensionless"`, `"power_factor"`, `"ratio"`, `"frequency"`, `"voltage"` |

### Pre-Existing Seed Conflicts Found & Documented
1. Missing required pilot units: `kVAr` and `unitless` were absent from `STANDARD_UNITS`.
2. Missing required pilot parameters: `reactive_power` (`kVAr`) and `mdi` (`unitless`) were absent from `STANDARD_PARAMETERS`.
3. `power_factor` in `STANDARD_PARAMETERS` had `min_valid_value = Decimal("0")` (`max_valid_value = Decimal("1")`), conflicting with confirmed `-1` to `+1` range.
4. `active_power`, `apparent_power`, and `energy_consumption` in `STANDARD_PARAMETERS` had `min_valid_value = Decimal("0")`, imposing unconfirmed non-negative lower bounds that would mark signed readings (such as `ActivePowerAVG = -0.0329`) as `invalid` during normalization. *(Because `utility_dashboard_test` had `0` rows prior to Milestone 2C, updating `seed_reference_catalogs.py` before running the seed populated clean rows without touching pre-existing data.)*

---

## 3. Failures, Root Causes & Preserved Outputs (**VERIFIED**)

### Failure 1: `Run reference catalog seed dry-run` (Attempt 1 in Sandbox — Exit Code `1`)
- **Command:** `.\.venv\Scripts\python.exe -m scripts.seed_reference_catalogs --dry-run` (standard restricted sandbox)
- **Preserved Error Output:**
  ```text
  sqlalchemy.exc.OperationalError: (psycopg.OperationalError) connection failed: connection to server at "::1", port 5432 failed: Permission denied (0x0000271D/10013)
  	Is the server running on that host and accepting TCP/IP connections?
  Multiple connection attempts failed. All failures were:
  - host: 'localhost', port: 5432, hostaddr: '127.0.0.1': connection failed: connection to server at "127.0.0.1", port 5432 failed: Permission denied (0x0000271D/10013)
  - host: 'localhost', port: 5432, hostaddr: '::1': connection failed: connection to server at "::1", port 5432 failed: Permission denied (0x0000271D/10013)
  ```
- **Root Cause:** Standard sandbox mode blocks outbound local TCP sockets to PostgreSQL (`localhost:5432`). Raised at `seed_reference_catalogs.py:281` (`db.get(...)`) with zero database modifications.
- **Resolution:** Re-executed outside sandbox (`BypassSandbox: true`) -> **`Dry run complete: 29 units inserted, 24 parameters inserted.`** (`exit code 0`).

### Failure 2: `Execute seed twice and verify PostgreSQL catalogs` (Exit Code `1` After Both Seeds Succeeded)
- **Preserved Command Output:**
  ```text
  Seed complete: 29 units inserted, 24 parameters inserted.
  Seed complete: 0 units inserted, 0 parameters inserted.
    File "<string>", line 1
      import sqlalchemy as sa; ... SELECT unit_code display_symbol quantity_type is_active FROM engineering_units WHERE unit_code IN kWh kW kVAr kVA ratio Hz unitless ORDER BY unit_code\)).fetchall());
                                                                                                                                                                                                  ^
  SyntaxError: unterminated string literal (detected at line 1)
  ```
- **Root Cause:** Both chained seed executions (`python -m scripts.seed_reference_catalogs`) completed and committed cleanly (`29 units, 24 parameters` on Run 1; `0 units, 0 parameters` on Run 2). Only the third inline `python -c` read-only SQL query failed because PowerShell stripped the nested escaped quotes before Python parsed `-c`.
- **Resolution:** Replaced the inline SQL query with an ORM read-only inspection (`select(EngineeringUnit)` / `select(MeasurementParameter)`), exiting with code `0` without rerunning seeds.

### Canceled Background Test Task: `task-1919` (`tests/test_master_data_api.py`)
- **Command:** `.\.venv\Scripts\pytest.exe tests/test_database.py tests/test_master_data_models.py tests/test_master_data_api.py tests/test_telemetry_normalization.py -v` (`27` collected)
- **Preserved Partial Log (`task-1919.log`):**
  - `tests/test_database.py`: `10 passed`
  - `tests/test_master_data_models.py`: `4 passed`, `1 skipped` (`test_postgresql_master_data_schema_and_constraints_when_configured`, skipped due to sandbox TCP block)
  - Stalled upon entering `tests/test_master_data_api.py::test_engineering_units_crud_and_deactivation_guard` (uses `TestClient(app)` on Python 3.14 Windows) and canceled cleanly (`No background tasks are currently running.`).

---

## 4. Source Code Changes & Safety Assessment (**VERIFIED**)

Only two repository files were modified:

1. **`backend/scripts/seed_reference_catalogs.py`** ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py))
   - Added `kVAr` (`quantity_type="reactive_power"`) and `unitless` (`quantity_type="dimensionless"`) to `STANDARD_UNITS` (`27 -> 29` entries).
   - Added `reactive_power` (`kVAr`, `instantaneous`, `min=None`, `max=None`) and `mdi` (`unitless`, `instantaneous`, `min=None`, `max=None`) to `STANDARD_PARAMETERS` (`22 -> 24` entries).
   - Updated `power_factor`: `min_valid_value` changed from `Decimal("0")` to `Decimal("-1")` (`max_valid_value=Decimal("1")` preserved).
   - Updated `energy_consumption`, `active_power`, and `apparent_power`: `min_valid_value` changed from `Decimal("0")` to `None`.
   - Left `frequency` (`min=Decimal("0")`, `max=None`), `voltage`, `current`, `apparent_energy`, `maximum_demand`, and all non-electricity items untouched.
   - **Safety Assessment:** Safe. Existing Pydantic schemas and `MeasurementParameter` DB constraints permit `NULL` or negative `min_valid_value`; `cumulative_register.py` (`_check_counter_validity`) still independently rejects negative cumulative counter readings during interval calculation regardless of `min_valid_value = None`; `"dimensionless"` prevents `mdi` from accidental plant summation in `hierarchy_aggregation.py`. Note shared validation scope: `telemetry_normalization.py` no longer marks negative `active_power`, `apparent_power`, or `energy_consumption` as `BELOW_MIN_VALID_VALUE` / `invalid` automatically.

2. **`backend/tests/test_master_data_models.py`** ([file](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/tests/test_master_data_models.py))
   - Added `test_seed_catalogs_cover_electricity_pilot_units_and_bounds()` asserting the 7 required pilot units, `reactive_power`/`dimensionless` quantity types, default units, and exact min/max bounds.

*(No migration files were modified or created.)*

---

## 5. Seed Execution, Idempotency & Current PostgreSQL Catalog State (**VERIFIED**)

### Idempotency Results
- **Dry Run:** `Dry run complete: 29 units inserted, 24 parameters inserted.`
- **Seed Run 1:** `Seed complete: 29 units inserted, 24 parameters inserted.`
- **Seed Run 2:** `Seed complete: 0 units inserted, 0 parameters inserted.` (zero duplicates; primary keys `unit_code` and `parameter_code` unique)

### Pilot Units Verified in `engineering_units` (`29` total rows, `0` duplicates)

| Target Unit | `unit_code` | `display_symbol` | `quantity_type` | `is_active` | Action |
|---|---|---|---|---|---|
| `kWh` | `kWh` | `kWh` | `energy` | `True` | Reused |
| `kW` | `kW` | `kW` | `power` | `True` | Reused |
| `kVAr` | `kVAr` | `kVAr` | `reactive_power` | `True` | **Added** |
| `kVA` | `kVA` | `kVA` | `apparent_power` | `True` | Reused |
| `ratio` | `ratio` | `ratio` | `power_factor` | `True` | Reused |
| `Hz` | `Hz` | `Hz` | `frequency` | `True` | Reused |
| `unitless` | `unitless` | `unitless` | `dimensionless` | `True` | **Added** |

*(All `22` other standard units in `STANDARD_UNITS` are active and present without duplicates.)*

### Pilot Measurement Parameters Verified in `measurement_parameters` (`24` total rows, `0` duplicates)

| Source Field | `parameter_code` | `utility_type` | `default_unit_code` | `value_semantics` | `min_valid_value` | `max_valid_value` | `is_active` | Action |
|---|---|---|---|---|---|---|---|---|
| `EnergyConsumption` | `energy_consumption` | `electricity` | `kWh` | `cumulative_register` | `None` | `None` | `True` | Reused + lower bound cleared |
| `ActivePowerAVG` | `active_power` | `electricity` | `kW` | `instantaneous` | `None` | `None` | `True` | Reused + lower bound cleared |
| `ReactivePowerAVG` | `reactive_power` | `electricity` | `kVAr` | `instantaneous` | `None` | `None` | `True` | **Added** |
| `ApparentPowerAVG` | `apparent_power` | `electricity` | `kVA` | `instantaneous` | `None` | `None` | `True` | Reused + lower bound cleared |
| `PowerFactorAVG` | `power_factor` | `electricity` | `ratio` | `instantaneous` | `-1.00000000` | `1.00000000` | `True` | Reused + `min` updated `-1` |
| `Frequency` | `frequency` | `electricity` | `Hz` | `instantaneous` | `0.00000000` (`0E-8`) | `None` | `True` | Reused unchanged |
| `MDI` | `mdi` | `electricity` | `unitless` | `instantaneous` | `None` | `None` | `True` | **Added** |

*(All `17` other standard parameters in `STANDARD_PARAMETERS` are active and present without duplicates, including `apparent_energy`, `maximum_demand`, `voltage`, `current`, and non-electricity utility/production parameters.)*

---

## 6. Database Row Counts Before vs After (**VERIFIED**)

| Table | Before Seed | After Seed Runs 1 & 2 | Post-Verification Status |
|---|---:|---:|---|
| `engineering_units` | `0` | `29` | Populated (`0` duplicates) |
| `measurement_parameters` | `0` | `24` | Populated (`0` duplicates) |
| `plants` | `0` | `0` | Unchanged |
| `areas` | `0` | `0` | Unchanged |
| `equipment` | `0` | `0` | Unchanged |
| `telemetry_sources` | `0` | `0` | Unchanged |
| `meters` | `0` | `0` | Unchanged |
| `meter_equipment_links` | `0` | `0` | Unchanged |
| `meter_parameters` | `0` | `0` | Unchanged |
| `meter_parameter_mappings` | `0` | `0` | Unchanged |
| `electricity_measurements` | `1` | `1` | Unchanged |
| `electricity_readings` | `0` | `0` | Unchanged |

---

## 7. Automated Test Results (**VERIFIED**)

1. **Completed Run (`pytest tests/test_database.py tests/test_master_data_models.py tests/test_telemetry_normalization.py -v`):**
   - Result: **`21 passed, 1 skipped, 1 warning in 1.94s`**
   - Covered: all `10` database/migration tests, `4` master-data model/seed tests (including new `test_seed_catalogs_cover_electricity_pilot_units_and_bounds`), and all `7` normalization engine tests (`1` PostgreSQL temp-schema test skipped in sandbox).
2. **Canceled Extended Run (`task-1919` including `tests/test_master_data_api.py`):**
   - Reached `14 passed, 1 skipped`, then stalled at `tests/test_master_data_api.py::test_engineering_units_crud_and_deactivation_guard` (`TestClient` under Python 3.14 Windows) and was canceled; zero background tasks remain running.

---

## 8. Remaining Engineering Decisions & Problems

1. **`TestClient(app)` Hanging in Windows Sandbox (`tests/test_master_data_api.py`, `tests/test_main.py`):** Non-blocking database/model/normalization tests execute rapidly (`1.94s`), while `starlette.testclient.TestClient` API tests under Python 3.14 Windows hang during execution and require separate diagnosis before relying on full API suite automation here.
2. **Pre-Seeded Environment Behavior:** Because `seed_reference_catalogs()` is insert-missing-only (`if db.get(...) is None`), any external database already seeded before Milestone 2C would keep older bounds (`power_factor min = 0`, `active_power min = 0`) unless explicitly updated via `PATCH /api/v1/parameters/{parameter_code}`.
3. **Engineering Confirmation Still Pending Before Mappings / KPIs:**
   - `EnergyConsumption`: whether `ENERGY_DATA/2011` stores cumulative registers or hourly interval deltas, plus reset/rollover policy.
   - `ActivePowerAVG`: physical cause of `-0.0329` kW on meter `16` and whether a negative fault bound exists.
   - `MDI`: operational reset/window definition (`unitless` preserved cleanly).
   - `Voltage`: selection of `VoltageP2NAVG` vs `VoltageP2PAVG`.
   - `kVAh`: remains unavailable (zero derivation from kWh/PF).
   - Plant 2011 SLD & approved pilot meter list (`1`, `2`, `4`, `16`, `21`).

---

*Milestone 2C catalog preparation is verified in `utility_dashboard_test`. Stopping here for review; not proceeding to Plant 2011 registration.*
