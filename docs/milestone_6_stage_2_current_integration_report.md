# Milestone 6 — Stage 2: Current (`current` / `CurrentAVG`) Master-Data Registration and Historical Ingestion Report

- **Date:** 2026-12-24
- **Git Branch & Base Checkpoint:** `main` (`b24f88e`, uncommitted backend runner/test/report updates only)
- **Target Database:** `utility_dashboard_test` (`0006_telemetry_persistence`)
- **Dataset Source:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z`
- **Status:** **PASS**

---

## 1. What Was Registered

### 1.1 Existing Parameter & Unit Catalog Confirmation (Unmodified)

Verified directly in `utility_dashboard_test` prior to registration:

- `measurement_parameters.parameter_code = "current"`: `display_name = "Line Current"`, `utility_type = "electricity"`, `default_unit_code = "A"`, `value_semantics = "instantaneous"`, `min_valid_value = 0`, `max_valid_value = NULL`, `is_active = true`.
- `engineering_units.unit_code = "A"`: `display_symbol = "A"`, `quantity_type = "current"`, `is_active = true`.
- Zero `meter_parameters` rows existed for `parameter_code = "current"` prior to Stage 2.

### 1.2 Master-Data Registration (`+31` Meter Parameters, `+31` Verified Mappings)

Registered via existing validated service functions (`app.services.meters.create_meter_parameter` + `create_meter_parameter_mapping`) across all `31` clean active meters of `Plant 2011`:

| Property | Configured Value |
|---|---|
| `parameter_code` | `"current"` (`target_unit_code = "A"`) |
| `reading_mode` | `"instantaneous"` |
| `reset_policy` / `dedup_policy` | `"flag_unavailable"` / `"latest_wins"` |
| `expected_interval_seconds` / `freshness_stale_seconds` / `offline_timeout_seconds` | `NULL` (preserving Wave 1 convention) |
| `source_id` | `"SRC-PLANT2011-INFLUX-HIST"` |
| `source_measurement` | `"ENERGY_DATA/2011"` |
| `source_field` | `"CurrentAVG"` |
| `source_tag_filters` | `{"companyId": "JBMGroup", "plantId": "2011"}` |
| `priority` / `mapping_status` / `is_active` | `1` / `"verified"` / `true` |
| `source_data_type` / `source_unit_code` | `"float"` / `"A"` |
| `conversion_factor` / `conversion_offset` | `1` / `0` (identity scaling verified physically in Stage 1) |
| `source_timestamp_tz` / `timestamp_convention` | `"UTC"` / `"point_in_time"` |

Post-registration verification using `resolve_mapping_for_timestamp(..., timestamp=2026-12-20T12:00:00Z, source_id="SRC-PLANT2011-INFLUX-HIST")` resolved all **`31 / 31`** new `meter_parameter_id` records cleanly to `source_field = "CurrentAVG"`.

### 1.3 Ingestion Runner Extension

Updated [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) to add `--scope wave1_current` (`CURRENT_FIELD_TO_PARAMETER = {"CurrentAVG": "current"}`, `EXPECTED_WAVE1_CURRENT_OBSERVATION_COUNT = 664`) without changing existing `pilot` (`470`) or `wave1` (`3,320`) scope definitions or behavior.

---

## 2. Meter-Wise Mapping & Persisted Sample Summary

All `31` registered meters (`meter_parameter_id` `156–186`, `mapping_id` `156–186`) received `664` valid canonical `current` (`A`) samples (`0` missing, `0` quarantined, `0` negative):

| Meter ID | Meter Name | `meter_parameter_id` | `mapping_id` | Samples | Min (`A`) | Max (`A`) |
|---:|---|---:|---:|---:|---:|---:|
| `2` | `Plant_SSC_1` | `156` | `156` | `25` | `7.87230000` | `373.49970000` |
| `3` | `Slitting_Line` | `157` | `157` | `25` | `0.07820000` | `203.51520000` |
| `4` | `EOT-5/6/7` | `158` | `158` | `25` | `0.64580000` | `22.00100000` |
| `5` | `PBL_2` | `159` | `159` | `21` | `2.34060000` | `24.77920000` |
| `6` | `PBL_1` | `160` | `160` | `25` | `0.93140000` | `68.60660000` |
| `7` | `New_office_light` | `161` | `161` | `25` | `0.82570000` | `2.59240000` |
| `8` | `Piler_Magnet_1&2` | `162` | `162` | `17` | `7.72150000` | `8.91730000` |
| `9` | `Unico_Drive_System` | `163` | `163` | `17` | `0.99620000` | `6.64650000` |
| `10` | `Lighiting_Panel` | `164` | `164` | `17` | `0.81320000` | `3.47550000` |
| `11` | `EOT-08` | `165` | `165` | `17` | `0.40720000` | `5.78520000` |
| `12` | `Press_400_Ton` | `166` | `166` | `17` | `0.42960000` | `26.08360000` |
| `13` | `MCC_1_Panel` | `167` | `167` | `17` | `2.16550000` | `27.11980000` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | `168` | `168` | `17` | `0.59280000` | `12.76490000` |
| `15` | `Uncoiler+Leveller` | `169` | `169` | `17` | `0.00320000` | `16.47950000` |
| `16` | `WBL_1_Coil_Feed_Line` | `170` | `170` | `19` | `7.99100000` | `19.99190000` |
| `17` | `WBL_1_Press_500T` | `171` | `171` | `19` | `0.94290000` | `33.73400000` |
| `18` | `WBL_1_Feeder` | `172` | `172` | `19` | `4.78030000` | `9.00530000` |
| `19` | `WBL_AC_Panel` | `173` | `173` | `19` | `0.52010000` | `0.54510000` |
| `20` | `WBL_Magnetic_stacker` | `174` | `174` | `19` | `0.70370000` | `20.47310000` |
| `21` | `Tool_Room` | `175` | `175` | `25` | `0.00050000` | `2.69770000` |
| `22` | `Shade_Light` | `176` | `176` | `25` | `0.93030000` | `11.33030000` |
| `23` | `EH_1` | `177` | `177` | `25` | `0.31170000` | `1.37100000` |
| `24` | `MBL` | `178` | `178` | `16` | `0.37320000` | `28.01400000` |
| `25` | `NBL_02` | `179` | `179` | `25` | `0.04570000` | `6.09110000` |
| `26` | `EOT-2/4` | `180` | `180` | `25` | `0.22020000` | `16.72420000` |
| `27` | `EOT-1/3` | `181` | `181` | `25` | `0.27120000` | `7.03820000` |
| `28` | `Air_Compressor_(SSC-1)` | `182` | `182` | `21` | `4.90050000` | `56.19810000` |
| `29` | `NBL_01` | `183` | `183` | `25` | `0.00080000` | `29.87980000` |
| `30` | `CTL` | `184` | `184` | `25` | `0.00560000` | `92.63540000` |
| `95` | `Utility_SSC_2` | `185` | `185` | `25` | `1.63270000` | `78.85600000` |
| `98` | `Utility_SSC_1` | `186` | `186` | `25` | `7.93930000` | `386.25830000` |
| **Total** | **`31` Meters** | `156–186` | `156–186` | **`664`** | `0.00050000` | `386.25830000` |

Meter ID `'1'` (`APFC_Slitting` / `WBL_1_Coil_Feed_Line`) and blank `""` identities remain excluded and unregistered.

---

## 3. Dry-Run Results

Executed prior to persistence:

```powershell
python -m scripts.run_plant_2011_historical_ingestion --scope wave1_current --net-new-only --expected-net-new-count 664
```

- **Exit Code:** `0` (`persisted_to_database = false`, `persistence_job = null`)
- **Total CSV Rows Read:** `30,359` (`outside_window_rows = 0`)
- **Eligible Records Submitted:** `664` across `31` meters (`per_parameter_counts = {"current": 664}`)
- **Normalized / KPI-Usable:** `664 / 664` (`pilot_unusable_count = 0`)
- **Collisions & Failures:** `fingerprint_collisions = 0`, `canonical_key_collisions = 0`, `mapping_resolution_failures = 0`, `pilot_duplicate_rows = 0`, `pilot_genuine_quarantined_count = 0`
- **Out-of-Scope Rows Excluded:** `29,695` (`unmapped_field: 28,570`, `unmapped_meter: 1,075`, `conflicting_meter_identity: 25`, `missing_meter_identity: 25`)

---

## 4. Persistence Results

Executed with explicit confirmation guard:

```powershell
python -m scripts.run_plant_2011_historical_ingestion --mode persist --scope wave1_current --net-new-only --expected-net-new-count 664 --confirm INGEST-PLANT-2011-PILOT
```

- **Exit Code:** `0` (`persisted_to_database = true`)
- **Created Job (`job_id = 3`):**
  - `source_id = "SRC-PLANT2011-INFLUX-HIST"`, `plant_id = "2011"`, `job_type = "csv_replay"`, `ingestion_mode = "persist"`, `status = "completed"`
  - `started_at_utc = 2026-12-24T10:39:23.546532Z`, `completed_at_utc = 2026-12-24T10:39:26.174287Z`
  - `retry_attempts = 0`, `error_summary = null`
- **Persistence Counts:**
  - `total_records_scanned = 664`
  - `observations_inserted = 664`, `observations_deduplicated = 0`
  - `canonical_inserted = 664`, `canonical_updated = 0`, `canonical_conflicted = 0`
  - `accepted_count = 664`, `rejected_count = 0`, `quarantined_inserted = 0`
  - `locked_meter_parameter_ids = [156..186]` (`31` `current` parameter IDs only; `[1..155]` untouched)
- **Post-Persistence Integrity & Query Verification:**
  - Duplicate `observation_fingerprint` across `3,984` observations: `0`
  - Duplicate `(meter_parameter_id, timestamp_utc)` across `3,984` samples: `0`
  - Orphan `winning_observation_id` rows: `0`
  - Identity-scaling / status mismatches across all `664` `current` rows (`tso.raw_value IS DISTINCT FROM nts.normalized_value`, `target_unit_code <> 'A'`, `is_usable_for_official_kpi IS NOT TRUE`, `resolution_status <> 'canonical_selected'`, `job_id <> 3`, `occurrence_count <> 1`): `0`
  - Database query-service smoke test (`get_multi_meter_telemetry_series(..., plant_id="2011", parameter_code="current", ...)`): returned **`31` meters** and **`664` points**; `get_latest_telemetry_reading(..., meter_id="98", parameter_code="current")` returned `sample_id=3984`, `value=287.84570000 A` at `2026-12-21T07:08:26Z`.

---

## 5. Before / After Database Counts (`utility_dashboard_test`)

| Table | Before Stage 2 | After Stage 2 | Delta |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `155` | **`186`** | **`+31`** |
| `meter_parameter_mappings` | `155` | **`186`** | **`+31`** |
| `telemetry_ingestion_jobs` | `2` | **`3`** | **`+1`** |
| `telemetry_source_observations` | `3,320` | **`3,984`** | **`+664`** |
| `normalized_telemetry_samples` | `3,320` | **`3,984`** | **`+664`** |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `0` | `0` | `0` |
| `electricity_measurements` (legacy) | `1` | `1` | `0` |
| `electricity_readings` (legacy) | `0` | `0` | `0` |

Persisted sample totals by `parameter_code`: `active_power = 664`, `apparent_power = 664`, `current = 664`, `frequency = 664`, `power_factor = 664`, `reactive_power = 664` (combined `3,984`).

---

## 6. Regression Test Results

Added unit coverage `test_wave1_current_dry_run_and_net_new_persist_preserves_wave1` in [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py).

| Suite / Command Execution | Passed | Skipped | Failed | Duration | Notes |
|---|---:|---:|---:|---:|---|
| Core ingestion, replay, mapping, persistence, query services (`test_plant_2011_ingestion_runner.py`, `test_telemetry_csv_replay.py`, `test_telemetry_mapping_resolver.py`, `test_telemetry_persistence_service.py`, `test_telemetry_queries.py`) | `33` | `5` | `0` | `21.79s` | Executed in sandbox; `5` skipped tests are PostgreSQL integration tests gated on `TEST_POSTGRES_URL` being unset. |
| FastAPI endpoint suites (`test_telemetry_queries_api.py`, `test_meter_api.py`) | `14` | `1` | `0` | `3.17s` | Initial sandboxed run (`task-3738`) stalled at `TestClient` initialization (Windows `socketpair()` blocked inside network-disabled sandbox); clean rerun outside sandbox passed with `1` skipped PostgreSQL integration test (`TEST_POSTGRES_URL` unset). |
| **Combined Total (All 7 Suites)** | **`47`** | **`6`** | **`0`** | — | **Zero failures; all `6` skips are unconfigured `TEST_POSTGRES_URL` PostgreSQL integration tests:** `test_postgres_runner_wrong_db_persist_470_and_idempotent_replay`, `test_postgresql_for_update_locking_sql_when_configured`, `test_postgresql_concurrent_same_and_different_meter_parameters`, `test_postgresql_supersession_conflicts_rollback_and_retry`, `test_postgres_query_service_canonical_filtering_negative_and_multi_meter`, `test_postgresql_telemetry_api_end_to_end_isolated`. |

---

## 7. Pre-Persistence Database Backup Details

- **Archive Filename:** `utility_dashboard_test_pre_6_2_current_20261224.dump` (`pg_dump -Fc`, stored outside the repository)
- **Archive Size:** `366,371` bytes
- **Verification Command:** `pg_restore --list utility_dashboard_test_pre_6_2_current_20261224.dump` -> exit code `0`, `193` non-comment TOC entries.
- **Caveat:** `pg_restore --list` confirms archive readability and table-of-contents integrity; it does not execute a full test restore into a separate instance.

---

## 8. Preservation of Existing Wave 1 Data & Source Integrity

- **Canonical Wave 1 Hash Verification:**
  - Computed ordered SHA-256 across all `3,320` `telemetry_source_observations WHERE ingestion_job_id IN (1, 2)` before Stage 2 (`ba627939d575e5bfe37e57361aac5403f60d1a88647e25376b85c814433cc9e5`) and after Stage 2 persistence -> **`OBS_MATCH = True` (`3,320` rows unchanged)**.
  - Computed ordered SHA-256 across all `3,320` `normalized_telemetry_samples WHERE last_job_id IN (1, 2)` before Stage 2 (`b8fd4a6b1a20899bdace57572241c74dcf4d111627f2a27998cbca6df6e40475`) and after Stage 2 persistence -> **`SAMP_MATCH = True` (`3,320` rows unchanged)**.
- **Existing Wave 1 Scope Guard Check:**
  - Re-ran `python -m scripts.run_plant_2011_historical_ingestion --scope wave1` (dry-run) after registering and ingesting `current`: exited `0`, confirming `scope="wave1"` still filters strictly to the 5 Wave 1 parameters (`pilot_records_submitted = 3,320`, `already_persisted_sample_count = 3,320`, `new_eligible_sample_count = 0`).
- **Source Dataset Checksums (Unchanged):**
  - CSV SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`
  - JSON SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`

---

## 9. Issues & Deviations

- **Mapping Verification Script Resume:** During master-data registration, meter `'2'` (`mp_id=156`, `map_id=156`) committed cleanly before an inline check raised `TypeError` on `resolve_mapping_for_timestamp`'s keyword argument (`meter_id` vs `meter_parameter_id`). The registration pass was immediately updated to check for existing `meter_parameters` idempotently (`existing` on meter `2`, `created` on the remaining `30` meters) and verified all `31/31` via `resolve_mapping_for_timestamp(meter_parameter_id=...)`.
- **Verification Query Column Typo:** Initial post-persistence check referenced `tso.raw_value_numeric`; corrected read-only query to `tso.raw_value` per `TelemetrySourceObservation` schema, completing with `0` mismatches.
- **API Test Suite Sandbox Timeout (`task-3738`):** `pytest tests/test_telemetry_queries_api.py tests/test_meter_api.py` initially stalled in the network-disabled Windows sandbox at `TestClient` startup (`anyio` `BlockingPortal` / `socketpair()`) and was canceled; rerunning the identical command outside the sandbox completed in `3.17s` with `14 passed, 1 skipped, 0 failed`.
- **Scope Containment:** Only `CurrentAVG` -> `current` (`A`) was registered and persisted. No voltage, energy consumption, peak calculations, frontend files, or Alembic migrations were touched.
