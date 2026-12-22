# Step 4C.6 – Database Migration & Seed Readiness Report (`0003`–`0005`)

**Assessment Date:** 2026-12-21  
**Current PostgreSQL Database Revision (`alembic current`):** `0002_electricity_measurements`  
**Target Codebase Head (`alembic heads`):** `0005_meter_registry`  
**Action Taken:** Read-only code and database inspection only (**no migrations or seed scripts executed**).

---

## 1. Current Configured PostgreSQL Database State (Verified Read-Only)

| Existing Table | Current Row Count | Migration Origin | Impact from `0003`–`0005` |
|---|---:|---|---|
| `alembic_version` | `1` (`0002_electricity_measurements`) | Alembic internal | Updated to `0005_meter_registry` upon upgrade |
| `electricity_measurements` | `1` | `0002_electricity_measurements` | **Untouched** (no columns, constraints, FKs, or rows altered) |
| `electricity_readings` | `0` | `0001_electricity_readings` | **Untouched** (no columns, constraints, FKs, or rows altered) |

Because `0003`, `0004`, and `0005` are strictly additive (`op.create_table` and `op.create_index` only), **zero existing tables or rows are modified or dropped during `upgrade()`.**

---

## 2. Migration Dependency Chain, Tables & Relationships (`0003`–`0005`)

```text
0002_electricity_measurements (current live DB)
  └─> 0003_master_data_core
        └─> 0004_equipment_registry
              └─> 0005_meter_registry (head)
```

### Revision 1: `0003_master_data_core` (`0003_create_master_data_core.py`)
- **Depends on:** `0002_electricity_measurements`
- **Tables Introduced:**
  1. `engineering_units` (`PK: unit_code`, `display_symbol`, `quantity_type`, `is_active`, `created_at`) + index `ix_engineering_units_quantity_active`.
  2. `measurement_parameters` (`PK: parameter_code`, `FK default_unit_code -> engineering_units.unit_code ON DELETE RESTRICT`, `utility_type` check constraint, `value_semantics` check constraint, `min_valid_value <= max_valid_value` check constraint) + indexes `ix_measurement_parameters_utility_active`, `ix_measurement_parameters_default_unit_code`.
  3. `plants` (`PK: plant_id`, `UQ: plant_code`, `timezone` default `'Asia/Kolkata'`) + index `ix_plants_is_active`.
  4. `areas` (`PK: area_id`, `FK plant_id -> plants.plant_id ON DELETE RESTRICT`, `FK parent_area_id -> areas.area_id ON DELETE RESTRICT`, no-self-parent check) + two partial unique indexes (`uq_areas_plant_root_name` where `parent_area_id IS NULL`; `uq_areas_plant_parent_name` where `parent_area_id IS NOT NULL`) + indexes `ix_areas_plant_active`, `ix_areas_parent_area_id`.

### Revision 2: `0004_equipment_registry` (`0004_create_equipment_registry.py`)
- **Depends on:** `0003_master_data_core` (requires `plants`, `areas`, `engineering_units`).
- **Tables Introduced:**
  1. `equipment` (`PK: equipment_id`, `FK plant_id -> plants.plant_id ON DELETE RESTRICT`, `FK area_id -> areas.area_id ON DELETE RESTRICT`, `FK rated_capacity_unit -> engineering_units.unit_code ON DELETE RESTRICT`, `UQ (plant_id, equipment_code)`, paired `rated_capacity_value` / `rated_capacity_unit` & positive checks) + 6 indexes (`ix_equipment_plant_active`, `ix_equipment_area_id`, `ix_equipment_type`, `ix_equipment_utility_domain`, `ix_equipment_is_active`, `ix_equipment_rated_capacity_unit`).

### Revision 3: `0005_meter_registry` (`0005_create_meter_registry.py`)
- **Depends on:** `0004_equipment_registry` (requires `equipment`, `plants`, `areas`, `measurement_parameters`, `engineering_units`).
- **Tables Introduced:**
  1. `telemetry_sources` (`PK: source_id`, `UQ: source_name`, `source_type IN ('influxdb_v2', 'influxdb_v3', 'postgresql_measurements', 'manual')`, `default_timezone` default `'UTC'`) + `ix_telemetry_sources_type_active`.
  2. `meters` (`PK: meter_id`, `UQ (plant_id, meter_code)`, FKs `plant_id -> plants.plant_id`, `area_id -> areas.area_id`, `parent_meter_id -> meters.meter_id`, all `ON DELETE RESTRICT`; guards `utility_type <> 'production'`, `scope_type` check, `plant_scope_no_area`, `plant_total_scope_guard`, `no_self_parent`) + 4 indexes.
  3. `meter_equipment_links` (`PK (meter_id, equipment_id)`, FKs to `meters` & `equipment` `ON DELETE RESTRICT`) + `ix_meter_equipment_links_equipment_id`.
  4. `meter_parameters` (`PK: id`, `UQ (meter_id, parameter_code)`, FKs to `meters`, `measurement_parameters`, `engineering_units` `ON DELETE RESTRICT`; checks for `reading_mode`, `reset_policy`, `dedup_policy`, positive thresholds, `offline_timeout_seconds >= freshness_stale_seconds`) + 3 indexes.
  5. `meter_parameter_mappings` (`PK: id`, FKs `meter_parameter_id -> meter_parameters.id`, `source_id -> telemetry_sources.source_id`, `source_unit_code -> engineering_units.unit_code` `ON DELETE RESTRICT`; checks for `priority >= 1`, `effective_from < effective_to`, `conversion_factor > 0`, `mapping_status`, `source_data_type`, `timestamp_convention`) + partial unique index `uq_mpm_active_open_end` (`is_active IS true AND effective_to IS NULL`) + 3 indexes.

---

## 3. Seed Script Dependencies & Considerations

- **Script:** [seed_reference_catalogs.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/scripts/seed_reference_catalogs.py)
- **Migration Dependency:** Requires **`0003_master_data_core`** (tables `engineering_units` and `measurement_parameters`) to exist before execution.
- **Behavior:** Idempotent insert-missing-only (`27` `STANDARD_UNITS` first, `flush()`, then `18` `STANDARD_PARAMETERS` including `9` electricity parameters). Existing rows are **not** overwritten on re-run.
- **Pilot Dependency Check:** `STANDARD_PARAMETERS` sets `power_factor.min_valid_value = Decimal("0")` and `max_valid_value = Decimal("1")`. If engineering approves `[-1, 1]` signed power factors for Plant `2011`, update `power_factor` (via approved admin API/seed adjustment) *after* seeding or before promoting pilot `PowerFactorAVG` mappings.

---

## 4. Backup, Rollback & Safe Execution Sequence

### Backup & Rollback Risks
1. **`ON DELETE RESTRICT` & Populated Tables:** Because every FK across `0003`–`0005` uses `ON DELETE RESTRICT`, once Plant `2011` or seeded records exist in `0003`–`0005` tables, running `alembic downgrade` cleanly drops those tables directly (`drop_table` removes table + constraints in strict child-to-parent order: `meter_parameter_mappings` -> `meter_parameters` -> `meter_equipment_links` -> `meters` -> `telemetry_sources` -> `equipment` -> `areas` -> `plants` -> `measurement_parameters` -> `engineering_units`). However, **`downgrade()` permanently destroys all rows inside `0003`–`0005` tables**, so any populated configuration must be backed up first.
2. **Concurrent Writes:** Apply migrations only during a maintenance window with backend API workers stopped to avoid partial schema visibility.

### Recommended Safe Application Sequence (When Approved)
1. **Pre-Flight Check:** Verify `.env` points to the intended target database (`alembic current` == `0002_electricity_measurements`) and backend API processes are stopped.
2. **Full Logical Backup:** Execute `pg_dump --format=custom --file=backup_pre_0003_<timestamp>.dump` against the target PostgreSQL database and verify the dump file is non-empty/readable.
3. **Offline SQL Inspection (Optional Audit):** Run `alembic upgrade 0002_electricity_measurements:0005_meter_registry --sql` (from `backend/` with valid PostgreSQL target dialect) to inspect generated DDL.
4. **Apply Migrations `0003` -> `0005`:** Run `alembic upgrade head` from `backend/`. Verify exit code `0` and `alembic current` reports `0005_meter_registry (head)`.
5. **Verify Existing Legacy Data Integrity:** Confirm `electricity_measurements` (`1` row) and `electricity_readings` (`0` rows) remain intact.
6. **Seed Dry-Run & Execution:** Run `.venv\Scripts\python.exe -m scripts.seed_reference_catalogs --dry-run` (expect `27 units, 18 parameters`), then run without `--dry-run` (`exit code 0`), then re-run `--dry-run` to confirm `0 units inserted, 0 parameters inserted`.
7. **Rollback Trigger:** If any step fails before pilot data entry, run `alembic downgrade 0002_electricity_measurements` (or restore from `backup_pre_0003_<timestamp>.dump`).
