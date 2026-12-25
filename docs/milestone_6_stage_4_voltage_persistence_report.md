# Milestone 6 — Stage 4: Controlled Voltage (`voltage_p2n` & `voltage_p2p`) Persistence Report

- **Date:** 2026-12-24
- **Git Branch & Base Checkpoint:** `feat/plant2011-current-integration` (`67d7856`, uncommitted Stage 3 + Stage 4 backend/doc changes only)
- **Target Database:** `utility_dashboard_test` (`0006_telemetry_persistence`)
- **Dataset Source:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z`
- **Status:** **PASS**

---

## 1. Executive Summary & Meter 22 Safeguard Inspection

Prior to any database changes, the existing `source_quality_status = "invalid"` path across `telemetry_ingestion_pipeline.py`, `telemetry_normalization.py`, `telemetry_persistence.py` (Subcase 1B), and `telemetry_queries.py` (`_official_kpi_sample_filter`) was inspected and verified to satisfy every safeguard natively without bypassing validation rules:

1. Preserves exact raw and normalized values (`raw_value`, `normalized_value`) on `normalized_telemetry_samples` (`conversion_factor = 1`, `conversion_offset = 0`).
2. Sets `quality_status = "invalid"` and `is_usable_for_official_kpi = False` (enforced by PostgreSQL check constraint `ck_normalized_telemetry_samples_kpi_usable_requires_valid_unconflicted`).
3. Appends `validation_flags = ["SOURCE_MARKED_INVALID"]`, marks `telemetry_source_observations.resolution_status = "rejected_invalid"`, and writes audit rows to `quarantined_telemetry_records` (`reason_code = "SOURCE_MARKED_INVALID"`, `reprocess_eligible = False`).
4. Automatically excludes all `is_usable_for_official_kpi = False` / `quality_status != "valid"` records from `get_latest_telemetry_reading`, `get_telemetry_time_series`, `get_multi_meter_telemetry_series`, and FastAPI `/api/v1/telemetry/...` query responses.

---

## 2. Database Backup Details (Pre-Stage-4)

- **Archive Filename:** `utility_dashboard_test_pre_6_4_voltage_20261224.dump` (`pg_dump -Fc`, stored outside the repository)
- **Archive Size:** `419,798` bytes
- **Verification Command:** `pg_restore --list utility_dashboard_test_pre_6_4_voltage_20261224.dump` -> exit code `0`, `193` non-comment TOC entries.
- **Caveat:** `pg_restore --list` confirms archive readability and table-of-contents integrity; it does not execute a full test restore into a separate database instance.

---

## 3. Catalog & Master-Data Registration Summary

### 3.1 Catalog Seeding (`seed_reference_catalogs.py`)

Executed `python -m scripts.seed_reference_catalogs` against `utility_dashboard_test`:
- Output: `Seed complete: 0 units inserted, 2 parameters inserted.`
- Added:
  - `voltage_p2n`: `"Phase-to-Neutral Voltage"`, `electricity`, unit `V`, `instantaneous`, `min_valid_value = 0`, `is_active = true`
  - `voltage_p2p`: `"Phase-to-Phase Voltage"`, `electricity`, unit `V`, `instantaneous`, `min_valid_value = 0`, `is_active = true`
- Preserved: legacy `voltage` (`"Line / Phase Voltage"`, unit `V`, `instantaneous`, `min_valid_value = 0`, `is_active = true`).
- Total catalog counts after seeding: `29` `engineering_units`, `26` `measurement_parameters` (`+2`).

### 3.2 Meter-Parameter & Source Mapping Registration (`+62` Parameters, `+62` Mappings)

Registered via existing validated service functions (`create_meter_parameter` + `create_meter_parameter_mapping`) for all `31` registered Plant 2011 meters (`2..30`, `95`, `98`), resulting in `meter_parameter_id` `187–248` and `mapping_id` `187–248` (including Meter `22` `Shade_Light` at `mp_id = 227` [`voltage_p2n`] and `mp_id = 228` [`voltage_p2p`]):

- `VoltageP2NAVG` -> `voltage_p2n` (`V`, `float`, `conversion_factor = 1`, `conversion_offset = 0`)
- `VoltageP2PAVG` -> `voltage_p2p` (`V`, `float`, `conversion_factor = 1`, `conversion_offset = 0`)
- Common settings: `source_id = "SRC-PLANT2011-INFLUX-HIST"`, `source_measurement = "ENERGY_DATA/2011"`, `source_tag_filters = {"companyId": "JBMGroup", "plantId": "2011"}`, `priority = 1`, `mapping_status = "verified"`, `timestamp_convention = "point_in_time"`, `source_timestamp_tz = "UTC"`, `dedup_policy = "latest_wins"`.
- Verified all `62 / 62` mappings resolve cleanly at `2026-12-20T12:00:00Z` via `resolve_mapping_for_timestamp`.

---

## 4. Pre-Persistence Dry-Run Results

Added `--scope wave1_voltage_all` to [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py), which selects all `31` meters for `VoltageP2NAVG` and `VoltageP2PAVG` while explicitly flagging Meter `22` records with `source_quality_status = "invalid"` via `resolve_scope_diagnostic_invalid_meters("wave1_voltage_all")`.

Command executed prior to persistence:

```powershell
python -m scripts.run_plant_2011_historical_ingestion --scope wave1_voltage_all --net-new-only --expected-net-new-count 1328
```

- **Exit Code:** `0` (`persisted_to_database = false`, `persistence_job = null`)
- **Total CSV Rows Scanned:** `30,359` (`outside_window_rows = 0`)
- **Net-New Voltage Candidates Submitted:** `1,328` (`voltage_p2n = 664`, `voltage_p2p = 664`)
- **Usable Valid (`30` clean meters):** `1,278` (`639` P2N + `639` P2P)
- **Diagnostic Invalid (Meter `22`):** `50` (`25` P2N + `25` P2P)
- **Collisions & Failures:** `fingerprint_collisions = 0`, `canonical_key_collisions = 0`, `mapping_resolution_failures = 0`, `excluded_existing_count = 0`
- **Out-of-Scope Rows Excluded:** `29,031` (`unmapped_field: 27,906`, `unmapped_meter: 1,075`, `conflicting_meter_identity: 25`, `missing_meter_identity: 25`)

---

## 5. Controlled Persistence Execution & Observation Counts

Executed against `utility_dashboard_test`:

```powershell
python -m scripts.run_plant_2011_historical_ingestion --mode persist --scope wave1_voltage_all --net-new-only --expected-net-new-count 1328 --confirm INGEST-PLANT-2011-PILOT
```

- **Exit Code:** `0` (`persisted_to_database = true`)
- **Persistence Job ID:** **`job_id = 4`**
  - `source_id = "SRC-PLANT2011-INFLUX-HIST"`, `plant_id = "2011"`, `job_type = "csv_replay"`, `ingestion_mode = "persist"`
  - `status = "completed_with_errors"` (reflecting accepted valid cohort + rejected diagnostic Meter `22` cohort)
  - `started_at_utc = 2026-12-24T11:09:38.112942Z`, `completed_at_utc = 2026-12-24T11:09:42.326395Z`
  - `retry_attempts = 0`, `error_summary = null`
- **Job `4` Persistence Counts:**
  - `total_records_scanned = 1,328`
  - `observations_inserted = 1,328`, `observations_deduplicated = 0`
  - `canonical_inserted = 1,328`, `canonical_updated = 0`, `canonical_conflicted = 0`
  - `accepted_count = 1,278`, `rejected_count = 50`, `quarantined_inserted = 50`
  - `locked_meter_parameter_ids = [187..248]` (`62` voltage IDs only; `[1..186]` untouched)

### Per-Parameter Observation & Canonical Sample Breakdown

| `parameter_code` | Total Samples | Valid KPI-Usable | Diagnostic Invalid (M22) | Valid Min (`V`) | Valid Max (`V`) | M22 Diagnostic Min (`V`) | M22 Diagnostic Max (`V`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `voltage_p2n` | `664` | **`639`** | **`25`** | `225.61580000` | `244.95040000` | `150.41140000` | `160.92190000` |
| `voltage_p2p` | `664` | **`639`** | **`25`** | `390.77240000` | `424.25980000` | `281.75730000` | `300.29810000` |

---

## 6. Meter 22 Diagnostic & Official KPI Exclusion Verification

Verified directly against PostgreSQL after `job_id = 4` completed:
- **Diagnostic Sample Integrity (`m22_v_mismatch = 0`):** All `50` Meter `22` rows in `normalized_telemetry_samples` (`25` `voltage_p2n`, `25` `voltage_p2p`) have `tso.raw_value == nts.normalized_value`, `target_unit_code = 'V'`, `quality_status = 'invalid'`, `is_usable_for_official_kpi = False`, `resolution_status = 'canonical_selected'`, and `validation_flags = ["SOURCE_MARKED_INVALID"]`.
- **Source Observation & Quarantine Audit:** All `50` Meter `22` rows in `telemetry_source_observations` have `resolution_status = 'rejected_invalid'` (`ingestion_job_id = 4`), and `quarantined_telemetry_records` holds `50` corresponding rows (`25` `voltage_p2n`, `25` `voltage_p2p`, `reason_code = "SOURCE_MARKED_INVALID"`, `resolution_status = "open"`, `reprocess_eligible = False`).
- **Official KPI Query Service Isolation:**
  - `get_multi_meter_telemetry_series(..., plant_id="2011", parameter_code="voltage_p2n")` returned **`639` points** across `30` clean meters and **`0` points** for Meter `22`; `get_latest_telemetry_reading(..., meter_id="22", parameter_code="voltage_p2n")` returned **`None`** (and `m98` returned `237.73570000 V`).
  - `get_multi_meter_telemetry_series(..., plant_id="2011", parameter_code="voltage_p2p")` returned **`639` points** across `30` clean meters and **`0` points** for Meter `22`; `get_latest_telemetry_reading(..., meter_id="22", parameter_code="voltage_p2p")` returned **`None`** (and `m98` returned `411.77640000 V`).
- **Database Integrity Checks (`30` clean meters & full tables):**
  - `dup_fp = 0`, `dup_ck = 0`, `orphan_obs = 0`, `clean_v_mismatch = 0`, `m22_v_mismatch = 0`.

---

## 7. Before / After Database Counts (`utility_dashboard_test`)

| Table | Before Stage 4 | After Stage 4 | Delta |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `24` | **`26`** | **`+2`** (`voltage_p2n`, `voltage_p2p`) |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `186` | **`248`** | **`+62`** |
| `meter_parameter_mappings` | `186` | **`248`** | **`+62`** |
| `telemetry_ingestion_jobs` | `3` | **`4`** | **`+1`** |
| `telemetry_source_observations` | `3,984` | **`5,312`** | **`+1,328`** |
| `normalized_telemetry_samples` | `3,984` | **`5,312`** | **`+1,328`** (`664` × 8 params) |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `0` | **`50`** | **`+50`** (Meter `22` invalid voltage) |
| `electricity_measurements` (legacy) | `1` | `1` | `0` |
| `electricity_readings` (legacy) | `0` | `0` | `0` |

---

## 8. Preservation of Wave 1 + Current Data & Idempotency Verification

- **Prior `3,984` Wave 1 & Current Records Unchanged (`job_id` `1, 2, 3`):**
  - Pre-Stage-4 ordered SHA-256 across `telemetry_source_observations` (`3,984` rows: `c3e0ece677e8320fcfd6095454ce2ec7e2acc234aec30cc80924ee69101f3053`) and `normalized_telemetry_samples` (`3,984` rows: `002bb569dd5cea7e9d5bd20660d27dd47e3ca0f048434fed46ef6164e99640c5`) re-verified post-persistence -> **`OBS_MATCH = True`**, **`SAMP_MATCH = True`**.
  - All `6` existing parameters (`active_power`, `apparent_power`, `current`, `frequency`, `power_factor`, `reactive_power`) retain exact `664` usable / `0` unusable rows each.
- **Second Dry-Run Idempotency Confirmation:**
  ```powershell
  python -m scripts.run_plant_2011_historical_ingestion --scope wave1_voltage_all --net-new-only --expected-net-new-count 0
  ```
  - Exit code `0`, `excluded_existing_count = 1,328`, `pilot_records_submitted = 0`, `new_eligible_sample_count = 0`, `fingerprint_collisions = 0`, `canonical_key_collisions = 0`.
- **Source Dataset Integrity (Unchanged):**
  - CSV SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`
  - JSON SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`

---

## 9. Regression Test Results (`62 passed, 7 skipped, 0 failed`)

Added `test_wave1_voltage_all_persists_1278_valid_and_50_m22_invalid_diagnostics_idempotently` in [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py) without relaxing any existing assertions.

| Execution Group | Suites Covered | Passed | Skipped | Failed | Duration |
|---|---|---:|---:|---:|---:|
| Core / Domain / Runner (`task-3936`, sandboxed) | `test_master_data_models.py`, `test_plant_2011_ingestion_runner.py`, `test_telemetry_csv_replay.py`, `test_telemetry_mapping_resolver.py`, `test_telemetry_persistence_service.py`, `test_telemetry_queries.py`, `test_meter_hierarchy_aggregation.py` | `47` | `6` | `0` | `38.42s` |
| FastAPI Query & Meter APIs (outside sandbox for `TestClient` loopback socket) | `test_telemetry_queries_api.py`, `test_meter_api.py` | `15` | `1` | `0` | `3.67s` |
| **Combined Total (`9` Suites, `69` Tests)** | | **`62`** | **`7`** | **`0`** | — |

All `7` skipped tests are PostgreSQL-specific integration tests gated on unconfigured `TEST_POSTGRES_URL` or sandboxed `DATABASE_URL`.

---

## 10. Unresolved Engineering Concerns

1. **Meter `22` (`Shade_Light`) Field Maintenance:** Physical Y-phase potential sensing inspection/repair (`VoltageP2NY ≈ 0.06 V`) is required on site before removing Meter `22`'s `SOURCE_MARKED_INVALID` diagnostic hold on voltage (and reviewing whether its historical `active_power`/`EnergyConsumption` records should also carry a partial-phase warning badge).
2. **Quarantine Audit Table Retention vs Diagnostic Surface:** Meter `22`'s `50` fault rows currently reside both in `normalized_telemetry_samples` (`quality_status='invalid'`, `is_usable_for_official_kpi=False`) and `quarantined_telemetry_records` (`SOURCE_MARKED_INVALID`, `open`). A dedicated diagnostic/maintenance endpoint would be needed if operators should view invalid voltage trends directly without opening official KPI endpoints.
3. **Phase-Level Channels & Nominal Operating Bounds:** `VoltageP2NR/Y/B` and `VoltageP2PR/Y/B` remain unmapped, and per-meter nominal operating voltage bounds remain future enhancements.
4. **Frontend UI & Git Checkpoints Deferred:** Frontend code was not modified (`APPROVED_PLANT_2011_PARAMETERS` remains Wave 1 only), and no Git commits or pushes were executed.
