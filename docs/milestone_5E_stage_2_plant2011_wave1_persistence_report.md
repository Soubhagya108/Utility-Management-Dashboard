# Milestone 5E — Stage 2: Plant 2011 Wave 1 Controlled Historical Persistence Report

- **Date:** 2026-12-23
- **Git Branch & Base Checkpoint:** `main` (`6dcb583`, uncommitted changes only)
- **Target Database:** `utility_dashboard_test` (`0006_telemetry_persistence`)
- **Isolated Integration Test DB:** `utility_dashboard_telemetry_test` (cleaned back to `0` rows)
- **Final Completion Status:** **PASS**

---

## 1. Git & Database Preflight

| Check | Verified Detail | Status |
|---|---|---|
| **Git Branch & HEAD** | `main` (`6dcb583 feat(telemetry): add read-only FastAPI telemetry query endpoints`) | **PASS** |
| **Database & Migration** | `SELECT current_database()` = `utility_dashboard_test`, Alembic `0006_telemetry_persistence` | **PASS** |
| **Registered Scope (5D)** | `31` meters (`2..30`, `95`, `98`), `155` `meter_parameters`, `155` verified mappings | **PASS** |
| **Pre-Ingestion Baseline** | `1` ingestion job, `470` source observations (`occurrence_count = 1`), `470` canonical samples, `0` cumulative intervals, `0` quarantine rows | **PASS** |
| **Pre-Persistence Pilot Hashes** | Observations SHA-256 `0e322a0184455e5178b304f2145f659b12bcfca8ca4e0c03b0a5547dfce9fc3f`; Samples SHA-256 `790ef717bb4d2b32c06c69d05cf8cc42c428736b101043ae1972d35e2a446c8d` | **PASS** |

---

## 2. Fresh PostgreSQL Backup Details

- **Backup Filename:** `utility_dashboard_test_pre_5e_stage2_20261223_065540Z.dump` (custom-format `pg_dump -Fc`, stored alongside prior backups without overwriting any previous archive)
- **Backup Size:** `149,486` bytes
- **`pg_restore --list` Result:** Exit code `0`, `193` non-comment TOC entries verified
- **Important Caveat:** Running `pg_restore --list` verifies archive readability and table-of-contents integrity; it is **not** equivalent to executing a full restore test into a clean database instance.

---

## 3. Net-New-Only Selection Implementation

Updated [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) (`net_new_only: bool = False`, CLI flag `--net-new-only`, plus `--expected-net-new-count`) without modifying `telemetry_persistence.py` or relaxing any deduplication/transaction safeguard:

1. Refuses combining `--net-new-only` with `--allow-replay` or `require_empty_persistence_tables=True`.
2. Loads existing `TelemetrySourceObservation.observation_fingerprint` values and existing `NormalizedTelemetrySample.(meter_parameter_id, timestamp_utc)` canonical keys read-only from PostgreSQL.
3. For each CSV chunk streamed by `CsvTelemetryReplayAdapter.iter_batches(...)`, evaluates raw records through `process_raw_telemetry_batch()` and computes the exact deterministic observation fingerprint via `_build_observation_fields()` (`compute_observation_fingerprint(...)` from [telemetry_persistence.py](../backend/app/services/telemetry_persistence.py)).
4. Excludes any observation whose `observation_fingerprint` OR `(meter_parameter_id, timestamp_utc)` key already exists (`470` original pilot rows), checks intra-run uniqueness, re-evaluates `selected_records`, and asserts `0` fingerprint collisions, `0` canonical-key collisions, and exact match to `--expected-net-new-count` (`2,850`) before submitting batches to `persist_telemetry_batches()`.

Added unit coverage `test_wave1_net_new_only_persists_2850_without_touching_470_pilot` in [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py).

---

## 4. Final Non-Persistent Pre-Ingestion Dry-Run Results

Executed prior to persistence:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1 --net-new-only --expected-net-new-count 2850
```
- **Exit Code:** `0` (`persisted_to_database = false`, `persistence_job = null`)
- **Candidates Selected (`pilot_records_submitted`):** `2,850` across all `27` Wave 1 meters (`3`, `5..15`, `17..20`, `22..30`, `95`, `98`) × `5` validated parameters (`570` per parameter)
- **Original Pilot Excluded (`excluded_existing_count`):** `470` (`0` pilot meter candidates selected)
- **Collisions:** `fingerprint_collisions = 0`, `canonical_key_collisions = 0`
- **Mapping Resolution Failures / Quarantine:** `0` / `0` (`excluded_out_of_scope_count = 27,039`)
- **Negative Active Power Candidates:** `29` (`13` on `29: NBL_01`, `16` on `30: CTL`)

---

## 5. Actual Controlled Persistence Execution

Executed against `utility_dashboard_test` without `--allow-replay`:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --mode persist --scope wave1 --net-new-only --expected-net-new-count 2850 --confirm INGEST-PLANT-2011-PILOT
```
- **Exit Code:** `0` (`persisted_to_database = true`)
- **Ingestion Job Created:** **`job_id = 2`**
  - `source_id = "SRC-PLANT2011-INFLUX-HIST"`, `plant_id = "2011"`
  - `job_type = "csv_replay"`, `ingestion_mode = "persist"`, `status = "completed"`
  - `started_at_utc = 2026-12-23T06:57:57.203221Z`, `completed_at_utc = 2026-12-23T06:58:03.261781Z`
  - `retry_attempts = 0`, `error_summary = null`
- **Persistence Counts:**
  - `total_records_scanned = 2,850`
  - `observations_inserted = 2,850`, `observations_deduplicated = 0`
  - `canonical_inserted = 2,850`, `canonical_updated = 0`, `canonical_conflicted = 0`
  - `accepted_count = 2,850`, `rejected_count = 0`, `quarantined_inserted = 0`
  - `locked_meter_parameter_ids = [21..155]` (`135` Wave 1 parameter rows locked via `FOR UPDATE`; pilot IDs `[1..20]` untouched)

---

## 6. Per-Meter & Per-Parameter Counts (`3,320` Total Persisted)

### Per-Meter Breakdown (All `31` Meters in `normalized_telemetry_samples`)

| Meter ID | Meter Name | Role / Job | Samples | Notes |
|---|---|---|---:|---|
| `2` | `Plant_SSC_1` | Pilot (`job_id=1`) | `125` | Original pilot untouched (`25`h) |
| `3` | `Slitting_Line` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `4` | `EOT-5/6/7` | Pilot (`job_id=1`) | `125` | Original pilot untouched (`25`h) |
| `5` | `PBL_2` | Wave 1 (`job_id=2`) | `105` | `21`h (`4` missing hours) |
| `6` | `PBL_1` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `7` | `New_office_light` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `8` | `Piler_Magnet_1&2` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `9` | `Unico_Drive_System` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `10` | `Lighiting_Panel` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `11` | `EOT-08` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `12` | `Press_400_Ton` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `13` | `MCC_1_Panel` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `15` | `Uncoiler+Leveller` | Wave 1 (`job_id=2`) | `85` | `17`h |
| `16` | `WBL_1_Coil_Feed_Line` | Pilot (`job_id=1`) | `95` | Original pilot untouched (`19`h, `-0.0329` kW preserved) |
| `17` | `WBL_1_Press_500T` | Wave 1 (`job_id=2`) | `95` | `19`h |
| `18` | `WBL_1_Feeder` | Wave 1 (`job_id=2`) | `95` | `19`h |
| `19` | `WBL_AC_Panel` | Wave 1 (`job_id=2`) | `95` | `19`h |
| `20` | `WBL_Magnetic_stacker` | Wave 1 (`job_id=2`) | `95` | `19`h |
| `21` | `Tool_Room` | Pilot (`job_id=1`) | `125` | Original pilot untouched (`25`h) |
| `22` | `Shade_Light` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `23` | `EH_1` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `24` | `MBL` | Wave 1 (`job_id=2`) | `80` | `16`h |
| `25` | `NBL_02` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `26` | `EOT-2/4` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `27` | `EOT-1/3` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `28` | `Air_Compressor_(SSC-1)` | Wave 1 (`job_id=2`) | `105` | `21`h |
| `29` | `NBL_01` | Wave 1 (`job_id=2`) | `125` | `25`h (`13` negative kW points preserved) |
| `30` | `CTL` | Wave 1 (`job_id=2`) | `125` | `25`h (`16` negative kW points preserved) |
| `95` | `Utility_SSC_2` | Wave 1 (`job_id=2`) | `125` | `25`h |
| `98` | `Utility_SSC_1` | Wave 1 (`job_id=2`) | `125` | `25`h |
| **Total** | **`31` Meters** | `4` pilot + `27` Wave 1 | **`3,320`** | `470` + `2,850` |

### Per-Parameter Breakdown (`normalized_telemetry_samples`)

| Parameter Code | Observed Min | Observed Max | Pilot (`job 1`) | Wave 1 (`job 2`) | Total Samples |
|---|---|---|---:|---:|---:|
| `active_power` | `-0.03290000` | `263.38700000` | `94` | `570` | **`664`** |
| `apparent_power` | `0.00030000` | `279.41400000` | `94` | `570` | **`664`** |
| `frequency` | `49.88700000` | `50.09100000` | `94` | `570` | **`664`** |
| `power_factor` | `-0.99900000` | `1.00000000` | `94` | `570` | **`664`** |
| `reactive_power` | `-103.10620000` | `88.11700000` | `94` | `570` | **`664`** |
| **Total** | | | **`470`** | **`2,850`** | **`3,320`** |

Query-service smoke check (`get_multi_meter_telemetry_series()` across `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)`): returned all `31` meters and `664` points per parameter across all `5` parameters.

---

## 7. Before / After Database Counts (`utility_dashboard_test`)

| Table | Before (Stage 1 End) | After (Stage 2) | Change |
|---|---:|---:|---:|
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `meters` | `31` | `31` | `0` |
| `meter_parameters` | `155` | `155` | `0` |
| `meter_parameter_mappings` | `155` | `155` | `0` |
| `telemetry_ingestion_jobs` | `1` | **`2`** | **`+1`** |
| `telemetry_source_observations` | `470` | **`3,320`** | **`+2,850`** |
| `normalized_telemetry_samples` | `470` | **`3,320`** | **`+2,850`** |
| `cumulative_register_intervals` | `0` | `0` | `0` |
| `quarantined_telemetry_records` | `0` | `0` | `0` |
| `electricity_measurements` (legacy) | `1` | `1` | `0` |
| `electricity_readings` (legacy) | `0` | `0` | `0` |

---

## 8. Original Pilot Preservation Verification

- Querying `telemetry_source_observations WHERE ingestion_job_id = 1` returned **`470`** rows with `last_seen_job_id = 1`, `occurrence_count = 1`, and SHA-256 `0e322a0184455e5178b304f2145f659b12bcfca8ca4e0c03b0a5547dfce9fc3f` (`ORIG_OBS_SHA_MATCH = True`).
- Querying `normalized_telemetry_samples WHERE last_job_id = 1` returned **`470`** rows with SHA-256 `790ef717bb4d2b32c06c69d05cf8cc42c428736b101043ae1972d35e2a446c8d` (`ORIG_SAMP_SHA_MATCH = True`).
- All `2,850` newly added observations have `ingestion_job_id = 2`, `last_seen_job_id = 2`, `occurrence_count = 1`.

---

## 9. Data-Quality & Duplicate Verification

- Duplicate `observation_fingerprint` groups across `3,320` observations: **`0`**
- Duplicate `(meter_parameter_id, timestamp_utc)` groups across `3,320` samples: **`0`**
- Orphan `winning_observation_id` references: **`0`**
- Unscaled mismatches (`raw_value IS DISTINCT FROM normalized_value`): **`0`**
- Invalid / conflicted / non-KPI-usable rows among `3,320` canonical samples: **`0`** (`3,320` valid, `canonical_selected`, `is_usable_for_official_kpi = True`)
- Valid negative `active_power` samples preserved: **`30`** total (`16: 1 row @ -0.0329`, `29: 13 rows >= -0.0010`, `30: 16 rows >= -0.0014`).

### Verification Script Incident & Resolution (Initial Exit Code 1)
During post-ingestion inspection, the first read-only verification command (`Verify post-ingestion database state and pilot preservation`) exited with code `1` immediately after printing valid `POST_COUNTS` (`31` meters, `155` parameters/mappings, `2` jobs, `3,320` observations, `3,320` canonical samples):
- **Error:** `psycopg.errors.UndefinedColumn: column "observations_inserted" does not exist` on inline SQL `SELECT id, status, total_records_scanned, observations_inserted, canonical_inserted, quarantined_inserted FROM telemetry_ingestion_jobs ORDER BY id`.
- **Root Cause:** Verification-script defect only — `telemetry_ingestion_jobs` stores `total_records_scanned`, `accepted_count`, `rejected_count`, `quarantined_count`, `duplicate_count`, `superseded_count`, and `conflict_count` (whereas `observations_inserted`, `canonical_inserted`, and `quarantined_inserted` belong to the Pydantic `TelemetryPersistenceBatchCounts` summary object). There was **no** database invariant violation, checksum mismatch, pilot-preservation issue, or ingestion error.
- **Resolution & Independence:** Corrected only the inline read-only verification query to use the ORM model (`select(TelemetryIngestionJob).order_by(TelemetryIngestionJob.id)`) while keeping every expected count, SHA-256 pre-persistence digest check (`ORIG_OBS_SHA_MATCH`, `ORIG_SAMP_SHA_MATCH`), uniqueness/orphan/scaling check, and `get_multi_meter_telemetry_series()` check completely intact. The rerun exited `0` with all invariants confirmed.

---

## 10. Regression Test Results

Executed all 7 targeted suites (with `TEST_POSTGRES_URL` pointed strictly to `utility_dashboard_telemetry_test`):
- `tests/test_plant_2011_ingestion_runner.py`: `6 passed` (including `test_wave1_dry_run_supports_31_meters_preserves_pilot_and_never_persists` and `test_wave1_net_new_only_persists_2850_without_touching_470_pilot`)
- `tests/test_telemetry_mapping_resolver.py`: `9 passed`
- `tests/test_telemetry_persistence_models.py`: `2 passed`
- `tests/test_telemetry_persistence_service.py`: `12 passed`
- `tests/test_telemetry_queries.py`: `4 passed`
- `tests/test_telemetry_queries_api.py`: `9 passed`
- `tests/test_telemetry_csv_replay.py`: `6 passed`

**Combined Total:** **`48 passed, 0 failed, 0 skipped`** (`1` FastAPI `TestClient`/`httpx` deprecation warning) in `20.26s`.
Confirmed `utility_dashboard_telemetry_test` remains empty (`0` rows across all tables).

---

## 11. Source-File Integrity

- Plant 2011 CSV SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7` (unchanged)
- Plant 2011 JSON SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4` (unchanged)

---

## 12. Known Issues & Remaining Engineering Assumptions

- Meter `1` (`APFC_Slitting` / `WBL_1_Coil_Feed_Line`), blank `""`, `EnergyConsumption`, `MDI`, `Current*`, `Voltage*`, phase `R/Y/B`, `THD_*`, `PhaseAngle*`, and `Temperature` remain excluded pending engineering confirmation (Milestone 5C).
- `include_in_plant_total=False`, `parent_meter_id=None`, `scope_type="area"` remain unchanged pending Plant 2011 SLD.
- Freshness thresholds (`expected_interval_seconds`, `freshness_stale_seconds`, `offline_timeout_seconds`) remain `NULL`.

---

## 13. Final Completion Status

**MILESTONE 5E STAGE 2 COMPLETE — PASS.**
`3,320` validated historical telemetry observations and canonical samples across all `31` clean Plant 2011 meters are now safely persisted in `utility_dashboard_test`, with all `470` original pilot records intact, zero unapproved files modified/committed, and no frontend work started. Stopped awaiting review and next-stage approval.
