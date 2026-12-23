# Milestone 4F — Stage 3: Actual Plant 2011 Historical Pilot Ingestion Report

- **Date:** 2026-12-23
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`)
- **Alembic Revision:** `0006_telemetry_persistence`
- **Final Assessment:** **PASS**

---

## 1. Pre-Execution Backup & Verification

| Check | Verified Detail | Status |
|---|---|---|
| **Backup Archive** | `utility_dashboard_test_pre_4f_stage3_20261223.dump` | **PASS** |
| **Backup Size** | `108,904` bytes (`pg_dump -Fc`) | **PASS** |
| **`pg_restore --list` Check** | Exit code `0`, `193` non-comment TOC entries verified | **PASS** |

---

## 2. Preflight & Target Database Verification

- **Git Branch & Base:** `main` (`5cbf44f`), Stage 2 runner files untracked, zero unintended edits.
- **Database Identity:** `SELECT current_database()` = `utility_dashboard_test` (`postgresql+psycopg://utility_app:***@localhost:5432/utility_dashboard_test`).
- **Alembic Revision:** `0006_telemetry_persistence`.
- **Pre-Ingestion Master Data & Baseline:** `plants=1`, `telemetry_sources=1`, `meters=4` (`2`, `4`, `16`, `21`), `meter_parameters=20`, `meter_parameter_mappings=20`, and all 5 persistence tables = `0` rows.
- **Source File Integrity Pre- & Post-Ingestion:**
  - CSV SHA-256: `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7` (`30,359` rows)
  - JSON SHA-256: `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4`

---

## 3. Approved Execution Command & Output

Executed from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --mode persist --confirm INGEST-PLANT-2011-PILOT
```
- **Exit Code:** `0` (`persisted_to_database = true`)
- **Window Scanned:** `[2026-12-20T07:08:26+00:00, 2026-12-21T07:08:27+00:00)` (`0` outside-window rows across `16` scanned CSV batches of size `2000`)
- **Ingestion Job (`id = 1`):**
  - `source_id = 'SRC-PLANT2011-INFLUX-HIST'`, `plant_id = '2011'`
  - `job_type = 'csv_replay'`, `ingestion_mode = 'persist'`, `status = 'completed'`
  - `started_at_utc = 2026-12-23T05:29:46.792557Z`, `completed_at_utc = 2026-12-23T05:29:47.974747Z`
  - `retry_attempts = 0`, `error_summary = null`
  - `locked_meter_parameter_ids = [1..20]`

---

## 4. Post-Ingestion PostgreSQL Database Verification

Verified directly via SQL queries against `utility_dashboard_test`:

| Table | Before Ingestion | After Ingestion | Expected | Status |
|---|---:|---:|---:|---|
| `telemetry_ingestion_jobs` | `0` | **`1`** | `1` | **PASS** |
| `telemetry_source_observations` | `0` | **`470`** | `470` | **PASS** |
| `normalized_telemetry_samples` | `0` | **`470`** | `470` | **PASS** |
| `cumulative_register_intervals` | `0` | **`0`** | `0` | **PASS** |
| `quarantined_telemetry_records` | `0` | **`0`** | `0` | **PASS** |
| `plants` | `1` | `1` | `1` | **PASS** |
| `telemetry_sources` | `1` | `1` | `1` | **PASS** |
| `meters` | `4` | `4` | `4` | **PASS** |
| `meter_parameters` | `20` | `20` | `20` | **PASS** |
| `meter_parameter_mappings` | `20` | `20` | `20` | **PASS** |
| `engineering_units` | `29` | `29` | `29` | **PASS** |
| `measurement_parameters` | `24` | `24` | `24` | **PASS** |
| `electricity_measurements` (legacy) | `1` | `1` | `1` | **PASS** |
| `electricity_readings` (legacy) | `0` | `0` | `0` | **PASS** |

### Per-Meter & Per-Parameter Canonical Distribution (`normalized_telemetry_samples`)

| Meter ID | Meter Name | Canonical Rows | Status |
|---|---|---:|---|
| `2` | `Plant_SSC_1` | `125` | **PASS** |
| `4` | `EOT-5/6/7` | `125` | **PASS** |
| `16` | `WBL_1_Coil_Feed_Line` | `95` | **PASS** |
| `21` | `Tool_Room` | `125` | **PASS** |
| **Total** | | **`470`** | **PASS** |

| Parameter Code | Target Unit | Canonical Rows | Observed Min | Observed Max | Status |
|---|---|---:|---:|---:|---|
| `active_power` | `kW` | `94` | `-0.03290000` | `245.56700000` | **PASS** |
| `apparent_power` | `kVA` | `94` | `0.00030000` | `259.82300000` | **PASS** |
| `frequency` | `Hz` | `94` | `49.88700000` | `50.08500000` | **PASS** |
| `power_factor` | `ratio` | `94` | `-0.99900000` | `1.00000000` | **PASS** |
| `reactive_power` | `kVAr` | `94` | `-6.99300000` | `78.61300000` | **PASS** |

### Data Quality, Negative Preservation & Exclusion Checks
- **Observation Ledger (`telemetry_source_observations`):** All `470` rows have `resolution_status = 'selected'`, `occurrence_count = 1`, and belong exclusively to `meter_id`s `{'2', '4', '16', '21'}`.
- **Canonical Quality & Lineage (`normalized_telemetry_samples`):** All `470` rows have `quality_status = 'valid'`, `resolution_status = 'canonical_selected'`, `is_conflicted = False`, `is_usable_for_official_kpi = True`, and `0` orphan `winning_observation_id` links.
- **Zero Extra Scaling (`raw_value == normalized_value`):** `0` mismatches across all `470` samples.
- **Signed Negative Preservation:** All `40` negative observations within pilot bounds persisted faithfully as `valid` and KPI-usable, including Meter `16` (`WBL_1_Coil_Feed_Line`) `active_power` sample `id=8` at `2026-12-20T15:00:00Z` (`raw_value = -0.03290000`, `normalized_value = -0.03290000`, `raw_value_text = '-0.0329'`).
- **Exclusions Confirmed:** `0` out-of-scope records (`29,889` excluded rows) entered `telemetry_source_observations`, `normalized_telemetry_samples`, or `quarantined_telemetry_records`.

---

## 5. Replay Protection & Final State

- **Replay Protection:** Not re-executed against `utility_dashboard_test` per Section 5. Baseline check (`require_empty_persistence_tables=True`) now blocks accidental duplicate `--mode persist` execution without `--allow-replay`, and explicit replay with `--allow-replay` reuses SHA-256 `observation_fingerprint` deduplication (verified on `utility_dashboard_telemetry_test` in Stage 2: `0` new observations, `470` deduplicated, `0` new canonical samples).
- **Warnings / Discrepancies:** None.
- **Git Status:** Uncommitted additions only (`backend/scripts/run_plant_2011_historical_ingestion.py`, `backend/tests/test_plant_2011_ingestion_runner.py`, `docs/milestone_4F_stage_2_cli_ingestion_runner_report.md`, `docs/milestone_4F_stage_3_pilot_ingestion_report.md`, plus pre-existing excluded untracked items `docs/phase-0-stabilization-report.md` and `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/`); nothing committed or pushed.

*Stage 3 complete and verified directly in PostgreSQL `utility_dashboard_test`. Stopped awaiting review.*
