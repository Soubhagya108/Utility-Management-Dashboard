# Milestone 6 — Stage 3: Voltage (`voltage_p2n` & `voltage_p2p`) Canonical Backend Integration & Safeguard Report

- **Date:** 2026-12-24
- **Git Branch & Base Commit:** `feat/plant2011-current-integration` (`67d7856`, uncommitted Stage 3 preparation only)
- **Target Database Verified:** `utility_dashboard_test` (Alembic `0006_telemetry_persistence`, **unmodified**)
- **Mode:** Code, Catalog Seed Definition & Regression Test Preparation (**Zero historical persistence, zero DB writes, zero frontend edits, zero commits**)
- **Status:** **PASS**

---

## 1. Executive Summary

Backend canonical support has been prepared for the two distinct Plant 2011 average voltage measurements without merging them into the legacy generic `voltage` parameter or mutating existing database telemetry:

1. **Phase-to-Neutral Voltage (`voltage_p2n`):** maps `VoltageP2NAVG` (`V`, `instantaneous`, `min_valid_value = 0`, `conversion_factor = 1`, `conversion_offset = 0`).
2. **Phase-to-Phase Voltage (`voltage_p2p`):** maps `VoltageP2PAVG` (`V`, `instantaneous`, `min_valid_value = 0`, `conversion_factor = 1`, `conversion_offset = 0`).

To enforce the **Meter 22 (`Shade_Light`) Exception** (where Y-phase sensing loss `VoltageP2NY = 0.0432–0.0824 V` collapses `VoltageP2NAVG` to `150.41–160.92 V` and `VoltageP2PAVG` to `281.76–300.30 V`), `run_plant_2011_historical_ingestion.py` adds `--scope wave1_voltage` strictly scoped to the **`30` clean meters (`1,278` observations: `639` P2N + `639` P2P)**, explicitly excluding Meter `22` (`50` abnormal voltage observations) while preserving full diagnostic traceability paths for engineering sign-off.

---

## 2. Files Inspected & Changed

### 2.1 Files Inspected (Read-Only)

| Area | Files Inspected |
|---|---|
| Catalog & Migrations | `backend/app/models/measurement_parameter.py`, `backend/app/models/meter.py`, `backend/alembic/versions/0003_create_master_data_core.py`, `backend/scripts/seed_reference_catalogs.py` |
| Normalization & Persistence | `backend/app/services/telemetry_normalization.py`, `backend/app/services/telemetry_ingestion_pipeline.py`, `backend/app/services/telemetry_persistence.py`, `backend/app/services/telemetry_csv_replay.py`, `backend/app/models/telemetry_persistence.py`, `backend/app/schemas/telemetry_sample.py` |
| Queries, Hierarchy & APIs | `backend/app/services/telemetry_queries.py`, `backend/app/services/measurement_parameters.py`, `backend/app/api/v1/endpoints/telemetry.py`, `backend/app/schemas/hierarchy_aggregation.py` |
| Tests | `backend/tests/test_master_data_models.py`, `backend/tests/test_plant_2011_ingestion_runner.py`, `backend/tests/test_telemetry_queries.py`, `backend/tests/test_telemetry_queries_api.py` |

### 2.2 Files Changed (`6` Source/Test Files + Report)

| File | Summary of Change |
|---|---|
| [seed_reference_catalogs.py](../backend/scripts/seed_reference_catalogs.py) | Added canonical `voltage_p2n` ("Phase-to-Neutral Voltage", `V`, `instantaneous`, `min=0`) and `voltage_p2p` ("Phase-to-Phase Voltage", `V`, `instantaneous`, `min=0`) alongside untouched legacy `voltage`. |
| [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) | Added `VOLTAGE_EXCLUDED_METER_IDS = frozenset({"22"})`, `VOLTAGE_CLEAN_METER_NAMES` (`30` meters), `VOLTAGE_FIELD_TO_PARAMETER`, `EXPECTED_WAVE1_VOLTAGE_CLEAN_OBSERVATION_COUNT = 1278`, and `--scope wave1_voltage` without modifying `pilot`, `wave1`, or `wave1_current`. |
| [test_master_data_models.py](../backend/tests/test_master_data_models.py) | Asserted coexistence and unit/semantics/bounds definitions for `voltage`, `voltage_p2n`, and `voltage_p2p` in `STANDARD_PARAMETERS`. |
| [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py) | Added `test_wave1_voltage_scope_preserves_distinct_p2n_p2p_and_excludes_meter_22` verifying `uq_meter_parameters_meter_param` collision prevention on legacy `voltage`, coexisting `voltage_p2n`/`voltage_p2p`, isolation of `30` clean meters (`1,278` obs), exclusion of Meter `22` (`unmapped_meter`), and preservation of Wave 1 (`3,320`). |
| [test_telemetry_queries.py](../backend/tests/test_telemetry_queries.py) | Added `test_distinct_voltage_p2n_and_p2p_series_and_meter_22_invalid_exclusion` verifying separated query series for `voltage_p2n`/`voltage_p2p` and KPI exclusion of `source_quality_status="invalid"` Meter `22` records (`QuarantinedTelemetryRecord` + preserved diagnostic sample). |
| [test_telemetry_queries_api.py](../backend/tests/test_telemetry_queries_api.py) | Added `test_distinct_voltage_p2n_and_p2p_endpoints_preserve_identity_and_exclude_meter_22` verifying distinct FastAPI `/latest` and `/series` responses (`unit_code="V"`) and `404`/empty KPI exclusion for abnormal Meter `22`. |

---

## 3. Schema, Catalog Constraints & Migration Impact

- **Alembic Schema Migration Required:** **None (`0` migrations needed).**
  - In Alembic `0003_master_data_core`, `measurement_parameters.parameter_code` is `VARCHAR(100)` `PRIMARY KEY` constrained only to non-empty strings (`ck_measurement_parameters_parameter_code_nonempty`).
  - `utility_type = 'electricity'` and `value_semantics = 'instantaneous'` are permitted by existing `CHECK` constraints.
  - `default_unit_code = 'V'` references existing active `engineering_units.unit_code = 'V'` (`quantity_type = 'voltage'`).
  - Why generic `voltage` cannot be reused for both fields: `meter_parameters` enforces `UniqueConstraint("meter_id", "parameter_code", name="uq_meter_parameters_meter_param")`, making separate `voltage_p2n` and `voltage_p2p` rows mandatory.
- **Proposed Database Catalog Delta (Not Yet Applied to `utility_dashboard_test`):**
  - Executing `python -m scripts.seed_reference_catalogs --dry-run` against `utility_dashboard_test` confirmed:
    `Dry run complete: 0 units inserted, 2 parameters inserted.`
  - Existing `29` units and `24` catalog parameters remain completely unmodified until Stage 4 authorization.

---

## 4. Backward Compatibility with Existing `voltage` Functionality

1. **Legacy Parameter (`measurement_parameters.voltage`):** Preserved intact (`display_name = "Line / Phase Voltage"`, `default_unit_code = "V"`, `min_valid_value = 0`), ensuring any existing tests or future generic voltage mappings remain valid.
2. **Hierarchy Non-Additive Protection (`meter_hierarchy_aggregation`):** `DEFAULT_NON_ADDITIVE_QUANTITY_TYPES` in [hierarchy_aggregation.py](../backend/app/schemas/hierarchy_aggregation.py) rejects `"voltage"` by **`EngineeringUnit.quantity_type`** (`V -> quantity_type = 'voltage'`), not solely by `parameter_code`. Therefore both `voltage_p2n` and `voltage_p2p` inherit automatic non-additive protection automatically.
3. **Legacy Tables & Endpoints (`electricity_measurements`, `electricity_readings`):** Separate models and schemas; unaffected.
4. **Canonical Query Service & FastAPI Telemetry Routes:** Parameter-agnostic lookups by `(plant_id, meter_id, parameter_code)` preserve strict separation between `voltage_p2n` and `voltage_p2p` across `/latest`, `/series`, and `/parameters/{parameter_code}/series`.

---

## 5. Mapping & Validation Strategy (Including Meter 22 Exception)

### 5.1 Identity Mapping Configuration (For Future Clean-Meter Registration)

For all `30` clean operational meters (`2..21, 23..30, 95, 98`):
- Two `meter_parameters` rows per meter (`voltage_p2n` and `voltage_p2p`, both `target_unit_code = "V"`, `reading_mode = "instantaneous"`, `dedup_policy = "latest_wins"`).
- Two `verified` priority-`1` `meter_parameter_mappings` rows per meter (`source_measurement = "ENERGY_DATA/2011"`, `source_field = "VoltageP2NAVG"` -> `voltage_p2n`, `"VoltageP2PAVG"` -> `voltage_p2p`, `source_data_type = "float"`, `source_unit_code = "V"`, `conversion_factor = 1`, `conversion_offset = 0`, `source_tag_filters = {"companyId": "JBMGroup", "plantId": "2011"}`, `timestamp_convention = "point_in_time"`, `source_timestamp_tz = "UTC"`).
- Total clean-fleet dataset target: **`30` meters × `2` parameters = `60` mappings**, expecting **`639 + 639 = 1,278`** observations.

### 5.2 Inspection of Validation Mechanisms for Meter `22` (`Shade_Light`)

Three existing mechanisms were evaluated against `M22`'s readings (`VoltageP2NAVG = 150.41–160.92 V`, `VoltageP2PAVG = 281.76–300.30 V`):

| Mechanism in Codebase | Behavior on Meter `22` | Assessment & Recommendation |
|---|---|---|
| **Global Catalog `min_valid_value` / `max_valid_value`** (`measurement_parameters`) | Enforced in `normalize_telemetry_reading()` (`BELOW_MIN_VALID_VALUE -> quality_status = 'invalid'`). Applies globally across ALL plants/voltages. | **Do NOT encode Plant 2011 415V thresholds globally** (e.g., `180 V`), because de-energized `0 V` or lower-voltage circuits (110V) in other plants would fail validation. Keep `min_valid_value = 0`. |
| **Exclusion / `mapping_status = 'draft'` Guard** (`MeterParameterMapping` + `--scope wave1_voltage`) | `VOLTAGE_CLEAN_METER_NAMES` excludes `"22"` (and `draft` mappings are quarantined as `draft_mapping_only` when `allow_draft=False`). Prevents M22 voltage rows from entering verified KPI ingestion. | **Recommended Default Safe Quarantine Policy:** Keep `M22` excluded from `wave1_voltage` (or in `mapping_status = 'draft'`) until electrical engineering sign-off. Zero schema change; `1,278` clean observations ingest cleanly while existing `M22` Wave 1 + `current` records stay intact. |
| **Explicit Diagnostic Invalid Tagging** (`source_quality_status = 'invalid'` -> `telemetry_persistence` Subcase 1B) | Marks M22 observations `quality_status = 'invalid'`, `validation_flags = ['SOURCE_MARKED_INVALID']`, `is_usable_for_official_kpi = False`, preserving exact `150–161 V` / `281–300 V` numbers in `normalized_telemetry_samples` + audit entry in `quarantined_telemetry_records`. Official KPI queries automatically exclude them (`_official_kpi_sample_filter`). | **Recommended Optional Diagnostic Path:** Use only if engineers request M22's faulty voltage time series to be persisted in DB for historical fault traceability without counting toward KPIs (never as `valid`). |

---

## 6. Verification & Regression Test Results

### 6.1 Database Baseline & Catalog Dry-Run (`utility_dashboard_test`)

- `python -m scripts.seed_reference_catalogs --dry-run`: **`Dry run complete: 0 units inserted, 2 parameters inserted.`** (exit `0`).
- Post-stage database table counts verified unchanged:
  `plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=186`, `meter_parameter_mappings=186`, `telemetry_ingestion_jobs=3`, `telemetry_source_observations=3,984`, `normalized_telemetry_samples=3,984`, `cumulative_register_intervals=0`, `quarantined_telemetry_records=0`, `engineering_units=29`, `measurement_parameters=24`.

### 6.2 Regression Test Suites (`61 passed, 7 skipped, 0 failed`)

Note: During the first core run (`task-3869`), new test `test_wave1_voltage_scope_preserves_distinct_p2n_p2p_and_excludes_meter_22` failed on an assertion expecting `50` `unmapped_meter` exclusions instead of `200` (because `CsvTelemetryReplayAdapter` classifies all `25 timestamps × 8 fields = 200` rows of excluded Meter `22` as `unmapped_meter` prior to field filtering). The test assertion was corrected to `200` and the full 7-suite command passed on rerun (`task-3880`).

| Execution Group | Suites Covered | Passed | Skipped | Failed | Duration |
|---|---|---:|---:|---:|---:|
| Core / Domain / Runner (`task-3880`, sandboxed) | `test_master_data_models.py`, `test_plant_2011_ingestion_runner.py`, `test_telemetry_csv_replay.py`, `test_telemetry_mapping_resolver.py`, `test_telemetry_persistence_service.py`, `test_telemetry_queries.py`, `test_meter_hierarchy_aggregation.py` | `46` | `6` | `0` | `30.72s` |
| FastAPI Query & Meter APIs (`task-3870`, outside sandbox for `TestClient` loopback socket) | `test_telemetry_queries_api.py`, `test_meter_api.py` | `15` | `1` | `0` | `8.87s` |
| **Combined Total (`9` Suites, `68` Tests)** | | **`61`** | **`7`** | **`0`** | — |

All `7` skipped tests are PostgreSQL-specific integration tests gated on unconfigured `TEST_POSTGRES_URL` or sandboxed network isolation (`test_postgresql_master_data_schema_and_constraints_when_configured`, `test_postgres_runner_wrong_db_persist_470_and_idempotent_replay`, `test_postgresql_for_update_locking_sql_when_configured`, `test_postgresql_concurrent_same_and_different_meter_parameters`, `test_postgresql_supersession_conflicts_rollback_and_retry`, `test_postgres_query_service_canonical_filtering_negative_and_multi_meter`, `test_postgresql_telemetry_api_end_to_end_isolated`).

---

## 7. Explicit Unresolved Engineering Concerns

1. **Meter `22` (`Shade_Light`) Disposition Decision Required Before Persistence:** Confirm whether Stage 4 should **(a)** hold Meter `22` out of voltage registration / keep mappings in `draft` (persisting only the `1,278` clean readings across `30` meters), or **(b)** register `M22` and ingest its `50` fault rows strictly tagged `source_quality_status = "invalid"` (`is_usable_for_official_kpi = False`) for engineering fault visibility.
2. **Per-Meter Operating Voltage Bounds Gap:** `MeterParameter` does not currently store per-meter / per-plant nominal voltage limits (`min_valid_value` / `max_valid_value` exist only globally on `measurement_parameters`). Automated anomalous-undervoltage detection (`~154 V` on a `230 V` feeder or phase-loss ratio `V_P2P/V_P2N ≠ √3`) would require a future explicit bounds override or multi-phase validation rule.
3. **Individual Phase Channels (`VoltageP2NR/Y/B`, `VoltageP2PR/Y/B`):** Remaining `6` phase-specific voltage fields stay unmapped outside Stage 3 scope.
4. **Frontend UI Scope:** `APPROVED_PLANT_2011_PARAMETERS` on the frontend was intentionally left untouched until database catalog seeding and controlled Stage 4 persistence are approved.
