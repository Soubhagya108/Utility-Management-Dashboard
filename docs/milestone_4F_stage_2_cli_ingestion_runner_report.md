# Milestone 4F — Stage 2: Controlled Historical Ingestion Runner Report

- **Date:** 2026-12-23
- **Target Database (`utility_dashboard_test`):** Untouched (`0` rows across all 5 persistence tables)
- **Isolated Test Database (`utility_dashboard_telemetry_test`):** Used for PostgreSQL Stage 2 integration/replay tests; cleaned back to `0` rows across all 17 data tables
- **Git Branch / Base Commit:** `main` (`5cbf44f`, uncommitted Stage 2 files only)

---

## 1. Files Created & Modified

### Created
- [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) — Dedicated CLI runner connecting `CsvTelemetryReplayAdapter` -> `process_raw_telemetry_batch` -> `persist_telemetry_batches` with strict safeguards.
- [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py) — Focused unit, safeguard, boundary, rollback, and isolated PostgreSQL integration/replay tests.
- [milestone_4F_stage_2_cli_ingestion_runner_report.md](./milestone_4F_stage_2_cli_ingestion_runner_report.md) — This report.

### Existing Application, Frontend, Migration & Source Files Modified
- **None.** Existing services, migrations (`0001`–`0006`), API routes, React frontend, `.env`, master data, mappings, and the Plant 2011 CSV/JSON source files remain unmodified.

---

## 2. Runner Architecture & Safeguards

```text
Plant 2011 CSV + JSON Manifest
  -> verify_source_integrity() [SHA-256 + row count = 30,359]
  -> verify_database_preflight() [DB name, Alembic 0006, 4 meters, 20 MPs, 20 verified mappings, 0-row baseline]
  -> filter_pilot_series_lookup() [meters {2,4,16,21} x fields {ActivePowerAVG, ReactivePowerAVG, ApparentPowerAVG, PowerFactorAVG, Frequency}]
  -> CsvTelemetryReplayAdapter.iter_batches([2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z))
  -> process_raw_telemetry_batch() [mapping + signed normalization + quality checks]
  -> [dry-run -> summary & rollback] OR [persist (--confirm INGEST-PLANT-2011-PILOT) -> persist_telemetry_batches()]
```

### Database & Confirmation Safeguards
- **Default `dry-run` mode:** Refuses any write unless both `--mode persist` AND `--confirm INGEST-PLANT-2011-PILOT` are passed explicitly.
- **Database identity guard:** Verifies `SELECT current_database()` equals `--expected-db` (`utility_dashboard_test` by default), Alembic revision equals `0006_telemetry_persistence`, all 5 persistence tables exist with `0` baseline rows (unless `--allow-replay`), and Plant `2011`, source `SRC-PLANT2011-INFLUX-HIST`, all 4 pilot meters (`include_in_plant_total=False`), and all 20 verified mappings exist.
- **Refuses wrong DB / non-PostgreSQL:** CLI always sets `require_postgres=True`.

### Source Integrity Checks
Verified before opening write transactions:
- CSV SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7`
- JSON SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`
- Manifest `bucket == "NMPL_COMPLEX_EMS"`, `measurement == "ENERGY_DATA/2011"`, and exact CSV data row count `30,359`.

### Filtering, Time-Window & Quarantine Policy
- **Strict filtering:** `filter_pilot_series_lookup()` restricts candidate resolution to approved meters (`2`, `4`, `16`, `21`), approved measurement parameters (`active_power`, `reactive_power`, `apparent_power`, `power_factor`, `frequency`), and approved source fields, even if extra meters or parameters (e.g. `CurrentAVG`, `EnergyConsumption`) exist in DB. Per-record runtime assertions double-check every submitted batch item.
- **Half-open window `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)`:** Exclusive upper bound `07:08:27Z` captures the final CSV hour rows at `07:08:26Z`. If a caller supplies `07:08:26Z`, mapped count drops to `450` and `execute_pilot_ingestion` raises `RunnerPreflightError` (`Pilot record count mismatch: expected 470, got 450`) rather than silently passing an incomplete pilot.
- **Quarantine separation:** Excluded out-of-scope records (`unmapped_meter`, `unmapped_field`, `conflicting_meter_identity`, `missing_meter_identity`) are counted only in diagnostics and withheld from `quarantined_telemetry_records`; genuine errors inside approved pilot series are preserved and quarantined.

---

## 3. Live Non-Persistent Dry-Run Output (`utility_dashboard_test`)

Executed in default `dry-run` mode:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion
```

- **Exit code:** `0` (`persisted_to_database: false`, `persistence_job: null`)
- **Database target verified:** `utility_dashboard_test`
- **CSV rows read / outside window:** `30,359` / `0` (`16` batches at `batch_size=2000`)
- **Pilot observations mapped & normalized:** `470` (`470` usable, `0` unusable, `0` genuine pilot quarantine)
- **Per-meter breakdown:** `'2': 125`, `'4': 125`, `'16': 95`, `'21': 125`
- **Per-parameter breakdown:** `'active_power': 94`, `'apparent_power': 94`, `'frequency': 94`, `'power_factor': 94`, `'reactive_power': 94`
- **Excluded out-of-scope diagnostics (`29,889`):** `unmapped_meter: 26,167`, `unmapped_field: 3,672`, `conflicting_meter_identity: 25`, `missing_meter_identity: 25`

---

## 4. Automated Test Results

### A. Stage 2 Runner + Persistence Service (`utility_dashboard_telemetry_test`)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plant_2011_ingestion_runner.py tests/test_telemetry_persistence_service.py -v
```
- **Result:** **16 passed, 0 failed, 0 skipped** (`6.31s`):
  - `tests/test_plant_2011_ingestion_runner.py`: **4 passed** (covering CLI default dry-run, missing/bad confirmation refusal, wrong DB refusal on PostgreSQL, CSV/JSON/row-count integrity guards, extra DB meter/field exclusion, bad upper bound `07:08:26Z` rejection vs `07:08:27Z` 470 inclusion, out-of-scope quarantine exclusion + genuine pilot error preservation, mid-batch failure rollback, and isolated PostgreSQL 470-row persist + `-0.0329` preservation + zero cumulative writes + idempotent replay deduplication).
  - `tests/test_telemetry_persistence_service.py`: **12 passed** (9 SQLite + 3 PostgreSQL tests).

### B. Regression Suites (Stage 2 Section 9)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_csv_replay.py tests/test_telemetry_ingestion_pipeline.py tests/test_telemetry_mapping_resolver.py tests/test_telemetry_normalization.py tests/test_telemetry_freshness.py -v
```
- **Result:** **35 passed, 0 failed, 0 skipped** (`2.70s`):
  - `test_telemetry_csv_replay.py`: **6 passed**
  - `test_telemetry_ingestion_pipeline.py`: **7 passed**
  - `test_telemetry_mapping_resolver.py`: **9 passed**
  - `test_telemetry_normalization.py`: **7 passed**
  - `test_telemetry_freshness.py`: **6 passed**

**Combined Stage 2 Total:** **51 passed, 0 failed, 0 skipped**.

---

## 5. Stop-Condition Verification (Database, Hashes, Git)

1. **`utility_dashboard_test` target DB:** **Zero actual pilot telemetry inserted.** Verified all 5 persistence tables remain `0` rows (`telemetry_ingestion_jobs=0`, `telemetry_source_observations=0`, `normalized_telemetry_samples=0`, `cumulative_register_intervals=0`, `quarantined_telemetry_records=0`); master data unchanged (`plants=1`, `meters=4`, `meter_parameters=20`, `meter_parameter_mappings=20`, `engineering_units=29`, `measurement_parameters=24`, `telemetry_sources=1`, `electricity_measurements=1`, `electricity_readings=0`).
2. **`utility_dashboard_telemetry_test` isolated DB:** Cleaned back to `0` rows across all 17 data tables (`alembic_version=1`).
3. **Source file SHA-256 hashes:** Unchanged (`2AB25BF472AAEC6B0B1D45553E3DE48575B456BC8BA92E3E702CC65A374979E7` and `C8A9EF381F96DD9CF53F86B1707ABC374DD3E76C8D76FE26962541BA1854F9A4`).
4. **Git working tree (`git status --short`):** Only the new Stage 2 files (`backend/scripts/run_plant_2011_historical_ingestion.py`, `backend/tests/test_plant_2011_ingestion_runner.py`, `docs/milestone_4F_stage_2_cli_ingestion_runner_report.md`) plus the pre-existing excluded paths (`docs/phase-0-stabilization-report.md`, `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`); nothing committed or pushed.

---

## 6. Known Limitations & Exact Future Stage 3 Command

- **Limitations:**
  - `enforce_expected_pilot_counts=True` is tailored to the exact verified Plant 2011 470-observation dataset distribution (`2:125, 4:125, 16:95, 21:125`).
  - Re-running the script after the initial persistence requires passing `--allow-replay`.
  - Under multi-batch persistence (`batch_size < 470`), each completed batch commits atomically; if a later batch fails, that failing batch rolls back completely while earlier committed batches remain (per `persist_telemetry_batches` design, with no automatic delete). At default `--batch-size 2000`, all `470` mapped records fit in one atomic batch.
- **Exact Command for Future Approved Stage 3 Execution** *(run from `backend/` ONLY after Stage 3 approval and pre-ingestion backup)*:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --mode persist --confirm INGEST-PLANT-2011-PILOT
```

*Stage 2 complete. Zero pilot telemetry was persisted into `utility_dashboard_test`. Stopped and awaiting review before Stage 3.*
