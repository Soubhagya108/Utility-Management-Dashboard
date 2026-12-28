# Milestone 6 — Stage 6 / Step A: Cumulative Energy Catalog Parity Report

- **Date:** 2026-12-25
- **Git Branch & Base Checkpoint:** `feat/plant2011-current-integration` (`fcf570349d04ae948b6aa50cd0782cfc194a1ea3`)
- **Mode:** Strictly Read-Only Audit (zero code edits, zero seed edits, zero DB writes/migrations, zero ingestion runs, zero Git operations)
- **Target Database Verified:** `utility_dashboard_test` (role `utility_app`, Alembic revision `0006_telemetry_persistence`)
- **Design Reference:** `docs/milestone_6_stage_6_cumulative_energy_implementation_design.md`

---

## 1. Files and Database Tables Inspected

### 1.1 Repository Files Inspected
- `backend/scripts/seed_reference_catalogs.py` (`STANDARD_UNITS`, `STANDARD_PARAMETERS`, `seed_reference_catalogs`)
- `backend/app/models/measurement_parameter.py` (`MeasurementParameter`)
- `backend/app/models/engineering_unit.py` (`EngineeringUnit`)
- `backend/app/schemas/measurement_parameter.py` (`MeasurementParameterCreate`, `MeasurementParameterUpdate`, `MeasurementParameterResponse`, `ValueSemantics`, `UtilityType`)
- `backend/app/schemas/engineering_unit.py` (`EngineeringUnitCreate`, `EngineeringUnitUpdate`, `EngineeringUnitResponse`)
- `backend/app/services/cumulative_register.py` (`_check_counter_validity`, `compute_cumulative_consumption`)
- `backend/app/services/telemetry_normalization.py` (`normalize_telemetry_reading`)
- `backend/tests/test_master_data_models.py` (`test_seed_reference_catalogs_is_idempotent_and_supports_dry_run`, `test_seed_catalogs_cover_electricity_pilot_units_and_bounds`)
- `backend/tests/test_cumulative_register.py`

### 1.2 PostgreSQL Tables Audited (Read-Only)
- `alembic_version`
- `engineering_units` (`29` rows)
- `measurement_parameters` (`26` rows)
- `meter_parameters` (`248` rows)
- `meter_parameter_mappings` (`248` rows)
- `normalized_telemetry_samples` (`5,312` rows)

---

## 2. Seed Catalog Values vs Actual PostgreSQL Values

Full automated comparison of every row in `STANDARD_UNITS` (`29` entries) against `engineering_units` and every row in `STANDARD_PARAMETERS` (`26` entries) against `measurement_parameters` in `utility_dashboard_test` returned:
- `units: db=29, seed=29, extra_in_db=[], missing_in_db=[], unit_diffs=[]`
- `params: db=26, seed=26, extra_in_db=[], missing_in_db=[], param_diffs=[]`
- `python -m scripts.seed_reference_catalogs --dry-run`: `Dry run complete: 0 units inserted, 0 parameters inserted.`

### 2.1 `kWh` Engineering Unit Parity

| Field | `STANDARD_UNITS` Seed (`seed_reference_catalogs.py`) | `utility_dashboard_test` (`engineering_units`) | Parity Status |
|---|---|---|---|
| `unit_code` | `"kWh"` | `"kWh"` | Exact Match |
| `display_symbol` | `"kWh"` | `"kWh"` | Exact Match |
| `quantity_type` | `"energy"` | `"energy"` | Exact Match |
| `is_active` | `True` (model default) | `True` | Exact Match |
| `created_at` | DB server default | `2026-12-22 14:40:06.334227+05:30` | Populated |

### 2.2 `energy_consumption` Parameter Parity

| Field | `STANDARD_PARAMETERS` Seed (`seed_reference_catalogs.py`) | `utility_dashboard_test` (`measurement_parameters`) | Parity Status |
|---|---|---|---|
| `parameter_code` | `"energy_consumption"` | `"energy_consumption"` | Exact Match |
| `display_name` | `"Active Energy Consumption"` | `"Active Energy Consumption"` | Exact Match |
| `utility_type` | `"electricity"` | `"electricity"` | Exact Match |
| `default_unit_code` | `"kWh"` (`quantity_type="energy"`) | `"kWh"` | Exact Match |
| `value_semantics` | `"cumulative_register"` | `"cumulative_register"` | Exact Match |
| `min_valid_value` | `None` | `None` | Exact Match |
| `max_valid_value` | `None` | `None` | Exact Match |
| `is_active` | `True` (model default) | `True` | Exact Match |

### 2.3 Existing Eight Electricity Parameters Verification

Querying `meter_parameters`, `meter_parameter_mappings`, and `normalized_telemetry_samples` confirmed all eight currently deployed Plant 2011 electricity parameters remain completely intact and unaffected (`0` `energy_consumption` rows registered yet):

| `parameter_code` | `meter_parameters` Count | `meter_parameter_mappings` Count | `normalized_telemetry_samples` Count |
|---|---:|---:|---:|
| `active_power` | `31` | `31` | `664` |
| `apparent_power` | `31` | `31` | `664` |
| `current` | `31` | `31` | `664` |
| `frequency` | `31` | `31` | `664` |
| `power_factor` | `31` | `31` | `664` |
| `reactive_power` | `31` | `31` | `664` |
| `voltage_p2n` | `31` | `31` | `664` |
| `voltage_p2p` | `31` | `31` | `664` |
| **`energy_consumption`** | **`0`** | **`0`** | **`0`** |

---

## 3. Discrepancies

- **Seed vs PostgreSQL Catalog Discrepancies:** **None (`0` differences across all `29` units and `26` parameters).**
- **Schema/Constraint Parity:** Existing `MeasurementParameter` and `EngineeringUnit` SQLAlchemy `CHECK` and foreign-key constraints permit `"electricity"`, `"cumulative_register"`, `"kWh"`, and nullable bounds (`min_valid_value=NULL`, `max_valid_value=NULL`).

---

## 4. Existing Validation & Test Behavior

### 4.1 Negative Reading Rejection Independence (`cumulative_register.py` vs `telemetry_normalization.py`)
Inspecting both validation layers shows exact division of responsibility:
1. **Cumulative Register Engine (`backend/app/services/cumulative_register.py`, `_check_counter_validity`, lines 102–108):**
   - Independently checks `if val < Decimal("0"):` **regardless of whether `bounds.min_valid_value` is `None` or `0`**.
   - Returns `calculation_status="unresolved"`, `diagnostic_code="COUNTER_OUT_OF_BOUNDS"`, `diagnostic_flags=[..., "NEGATIVE_COUNTER_VALUE"]`, and `consumption_delta=None`.
2. **Telemetry Normalization Layer (`backend/app/services/telemetry_normalization.py`, lines 489–498):**
   - Enforces `measurement_parameter.min_valid_value` only when non-null (`BELOW_MIN_VALID_VALUE -> quality_status="invalid"`).
   - Because `STANDARD_PARAMETERS["energy_consumption"]["min_valid_value"]` is `None`—and `backend/tests/test_master_data_models.py` (`line 251`) explicitly asserts `assert params_by_code["energy_consumption"]["min_valid_value"] is None`—any negative register reading (`< 0`) would pass normalization into `normalized_telemetry_samples` as `quality_status="valid"` if ingested raw, and then be blocked by `_check_counter_validity` during cumulative interval calculation (`NEGATIVE_COUNTER_VALUE` / `unresolved`).
   - Verified Plant 2011 source safety: earlier Stage 1 CSV inspection confirmed `0` negative values across all `689` `EnergyConsumption` observations (minimum clean register value is `57,486.85 kWh`).

### 4.2 Existing Automated Test Verification (Read-Only)
Executed in `backend/`:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_master_data_models.py tests/test_cumulative_register.py -v
```
- **Result:** **`10 passed, 1 skipped, 0 failed`** in `1.10s`.
- The single skipped test is `test_postgresql_master_data_schema_and_constraints_when_configured` in `test_master_data_models.py` because `DATABASE_URL` was not exported in the sandboxed pytest process environment; all SQLite model, FK, seed-idempotency, catalog bound, and cumulative-engine unit tests passed cleanly.

---

## 5. Compatibility Verdict

**Verdict: `READY WITH NOTES`**

100% parity exists between `backend/scripts/seed_reference_catalogs.py` and PostgreSQL `utility_dashboard_test` (`0` missing entries, `0` discrepancies, `0` inserts required from `seed_reference_catalogs --dry-run`), and existing 8-parameter master data and telemetry remain completely intact.

**Technical Notes to Preserve for Step B–D:**
1. Keep `energy_consumption.min_valid_value = None` unchanged so `test_master_data_models.py` (`line 251`) and catalog parity remain unbroken; rely on `cumulative_register.py` (`NEGATIVE_COUNTER_VALUE`) plus pre-ingestion CSV validation to reject negative register values.
2. During future Step B registration (`meter_parameters`), enforce `reading_mode="cumulative_register"`, `target_unit_code="kWh"`, `reset_policy="flag_unavailable"`, `register_max_value=None`, and `dedup_policy="latest_wins"` on every meter parameter created for `energy_consumption`.

---

## 6. Recommended Next Action & Git Status Confirmation

- **Recommended Next Action:** Proceed (when authorized) to **Milestone 6 — Stage 6 / Step B: Master-Data Registration (`meter_parameters` and `meter_parameter_mappings` for `energy_consumption`)**, applying the confirmed `30`-meter official KPI cohort + Meter `22` (`Shade_Light`) diagnostic policy without modifying `include_in_plant_total` or `parent_meter_id`.
- **Git Verification:** Branch `feat/plant2011-current-integration` remains at `fcf570349d04ae948b6aa50cd0782cfc194a1ea3` with zero modified tracked files (`0` code/seed/migration changes).
