# Milestone W2B — Synthetic Water Telemetry Ingestion Report (Dry-Run Only)

**Status:** Dry-Run Verified & Ready for Persist Authorization (Zero PostgreSQL writes executed; W2C not run; dataset/frontend untouched; zero Git commits or pushes)  
**Source Artifacts:**  
- Clean CSV: [water_telemetry.csv](../synthetic_data/water_pilot_v1/water_telemetry.csv)  
- Manifest: [water_manifest.json](../synthetic_data/water_pilot_v1/water_manifest.json)  
- Meter Specs: [water_meters.json](../synthetic_data/water_pilot_v1/water_meters.json)  
- Excluded Anomaly CSV: [water_telemetry_anomalies.csv](../synthetic_data/water_pilot_v1/water_telemetry_anomalies.csv) *(strictly blocked)*  
**Target Database:** `utility_dashboard_test` (Alembic revision `0006_telemetry_persistence`)

---

## 1. Phase 1 Read-Only Audit Summary

- **Reused Pipeline:** Reuses `build_csv_series_lookup_from_db`, `CsvTelemetryReplayAdapter` ([telemetry_csv_replay.py](../backend/app/services/telemetry_csv_replay.py)), `process_raw_telemetry_batch` ([telemetry_ingestion_pipeline.py](../backend/app/services/telemetry_ingestion_pipeline.py)), and `persist_telemetry_batches` ([telemetry_persistence.py](../backend/app/services/telemetry_persistence.py)) directly without duplicating normalization or persistence logic.
- **Registered W2A Baseline Verified:** `SIM-PLANT-WATER-01` (`Asia/Kolkata`), `SRC-SYNTHETIC-WATER-SIM` (`SYNTHETIC_WATER_SIM`, `UTC`), `6` Water meters (`SIM-WTR-M01..M06`), `12` active `MeterParameter`s (`water_flow_rate` in `KL/hr` instantaneous; `total_volume` in `KL` cumulative_register with `expected_interval_seconds=900`), and `12` verified `MeterParameterMapping`s.
- **Anomaly Exclusion:** `water_telemetry_anomalies.csv` (`24` rows) carries `"dataset": "synthetic_water_pilot_v1_anomalies"` and `"synthetic_scenario"` tags, whereas registered W2A `source_tag_filters` strictly match `"dataset": "synthetic_water_pilot_v1"`. The W2B runner additionally enforces explicit filename exclusion (`*anomal*`) and per-record tag verification.

---

## 2. Phase 2 Deliverables Created

1. **[run_synthetic_water_ingestion.py](../backend/scripts/run_synthetic_water_ingestion.py)**  
   Controlled ingestion CLI runner supporting `--mode dry-run` (default) and `--mode persist --confirm INGEST-SYNTHETIC-WATER-PILOT` with:
   - Streaming SHA-256 verification of `water_telemetry.csv` against `water_manifest.json` (`clean_dataset.sha256` & `row_count`)
   - Explicit anomaly CSV exclusion (filename + tag checks)
   - Strict `1 <= batch_size <= 2000` bound (`18` batches of `<= 2,000` rows for `34,560` rows)
   - Preflight verification of all `6` Water meters, `12` parameters (`water_flow_rate` `KL/hr`, `total_volume` `KL` `900s`), `12` mappings, and rejection of any unexpected meters/parameters/units/duplicates/quarantined rows
   - Preserved UTC storage timestamps alongside `Asia/Kolkata` window reporting (`2026-11-25T00:00:00+05:30` to `2026-12-25T00:00:00+05:30`)
   - Read-only in-memory cumulative interval preview (`CumulativeDeltaPolicy(max_gap_seconds=900)`) in dry-run without writing `cumulative_register_intervals`
   - Idempotent repeat persistence via `persist_telemetry_batches` with `TelemetryJobMetadata` provenance (`job_type="csv_replay"`, `source_reference`, `source_checksum_sha256`, window bounds) and Plant `2011` sample-count protection

2. **[test_synthetic_water_ingestion.py](../backend/tests/test_synthetic_water_ingestion.py)**  
   Automated tests (`7` test functions) verifying:
   - Checksum mismatch rejection (`test_checksum_mismatch_rejected`)
   - Missing DB meter and unexpected CSV meter rejection (`test_missing_and_unexpected_meter_rejected`)
   - Invalid parameter/unit rejection (`test_invalid_parameter_or_unit_rejected`)
   - Duplicate CSV row rejection (`test_duplicate_csv_rows_rejected`)
   - Anomaly CSV and `synthetic_scenario`-tagged row exclusion (`test_anomaly_csv_explicitly_excluded`)
   - Dry-run non-persistence + persist + strict repeat-run idempotency (`test_dry_run_writes_zero_rows_and_persist_is_idempotent`)
   - CLI default `--mode dry-run`, `--confirm` guard, and `batch_size <= 2000` enforcement (`test_cli_guards_dry_run_default_confirmation_and_batch_limit`)

---

## 3. Phase 3 Automated Test Results

- Command (`backend/`):
  ```powershell
  .\.venv\Scripts\python.exe -m pytest tests/test_synthetic_water_ingestion.py tests/test_synthetic_water_registration.py tests/test_plant_2011_ingestion_runner.py -v
  ```
- Result: **`22 passed, 1 skipped, 0 failed`** (`36.38s`):
  - `tests/test_synthetic_water_ingestion.py`: **`7 passed, 0 failed`**
  - `tests/test_synthetic_water_registration.py`: **`6 passed, 0 failed`**
  - `tests/test_plant_2011_ingestion_runner.py`: **`9 passed, 1 skipped`** (`test_postgres_runner_wrong_db_persist_470_and_idempotent_replay` skipped per existing env-gated PostgreSQL fixture policy)

---

## 4. Phase 4 Dry-Run Verification Results (`utility_dashboard_test`)

Command executed (`backend/`):
```powershell
.\.venv\Scripts\python.exe -m scripts.run_synthetic_water_ingestion
```
- **Exit Code:** `0` (`mode: "dry-run"`, `persisted_to_database: false`)
- **Target:** `utility_dashboard_test` (`alembic_revision: "0006_telemetry_persistence"`)
- **Source Checksums Verified:**
  - `water_telemetry.csv` SHA-256: `574675e1b7de4d466e927b4b4a7fd73f8ca24351925ff47a15d5ee1344d2ad3b` (matches manifest)
  - `water_manifest.json` SHA-256: `88c4bd0c9df76b79fbc744ed5fffd5cef19bc3db54a17c2d7b218ff5070e04b4`
- **Window & Cadence:**
  - `window_utc`: `["2026-11-24T18:30:00+00:00", "2026-12-24T18:30:00+00:00"]`
  - `window_local_ist` (`Asia/Kolkata`): `["2026-11-25T00:00:00+05:30", "2026-12-25T00:00:00+05:30"]`
  - `sampling_interval_seconds`: `900` (`15` minutes, `30` days)
- **Batch & Mapping Metrics:**
  - `batch_size`: `2000` | `batches_executed`: `18`
  - `total_csv_rows_read`: **`34,560`** | `outside_window_rows`: **`0`**
  - `records_mapped`: **`34,560`** | `normalized_count`: **`34,560`** | `usable_count`: **`34,560`** | `unusable_count`: **`0`**
  - `already_persisted_sample_count`: **`0`** | `new_eligible_sample_count`: **`34,560`**
  - `duplicate_rows_count`: **`0`** | `quarantined_rows_count`: **`0`** | `anomaly_rows_detected`: **`0`** | `mapping_resolution_failures`: **`0`**
- **Per-Meter / Per-Parameter / Per-Unit Breakdown:**
  - `per_meter_counts`: `5,760` each across `SIM-WTR-M01` through `SIM-WTR-M06`
  - `per_parameter_counts`: `total_volume: 17,280`, `water_flow_rate: 17,280`
  - `per_unit_counts`: `KL: 17,280`, `KL/hr: 17,280`
- **Read-Only Cumulative Preview (`900s` policy):** `computed: 17,274`, `no_baseline: 6`
- **PostgreSQL Post-Dry-Run Non-Modification Check:**
  - `plants`: `2` | `telemetry_sources`: `2` | `meters`: `37` | `meter_parameters`: `290` | `meter_parameter_mappings`: `290`
  - `telemetry_ingestion_jobs`: `5` | `telemetry_source_observations`: `5,951` | `normalized_telemetry_samples`: `5,951` | `cumulative_register_intervals`: `639` | `quarantined_telemetry_records`: `50`
  - `plant_2011_samples_before` / `after`: `5,951` / `5,951`

---

## 5. Pending Next Step (Requires Explicit Approval)

When ready to persist the `34,560` clean synthetic Water samples (after taking a fresh `pg_dump` backup):
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.run_synthetic_water_ingestion --mode persist --confirm INGEST-SYNTHETIC-WATER-PILOT
```
