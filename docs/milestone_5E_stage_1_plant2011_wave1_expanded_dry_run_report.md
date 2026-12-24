# Milestone 5E — Stage 1: Plant 2011 Wave 1 Expanded Historical Ingestion Dry-Run Report

- **Date:** 2026-12-23
- **Git Branch & Checkpoint:** `main` (`6dcb583`, uncommitted changes only)
- **Target Database (`read-only`):** `utility_dashboard_test` (`0006_telemetry_persistence`)
- **Isolated Integration Test DB:** `utility_dashboard_telemetry_test` (cleaned back to `0` rows)
- **Safety Recommendation:** **SAFE TO PROCEED** to a separately approved Wave 1 persistence stage

---

## 1. Preflight & Git Status

- **Branch & Base HEAD:** `main` (`6dcb583 feat(telemetry): add read-only FastAPI telemetry query endpoints`).
- **Modified Tracked Files (`git status --short`):**
  - [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) (`+204 / -38` lines; `git diff --stat`: `237 insertions(+), 32 deletions(-)`)
  - [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py) (`+198` lines)
- **Untracked Files:** `docs/milestone_5C_plant2011_data_expansion_assessment.md`, `docs/milestone_5D_plant2011_wave1_master_data_registration_report.md`, `docs/milestone_5E_stage_1_plant2011_wave1_expanded_dry_run_report.md` (this report), plus preserved pre-existing `docs/phase-0-stabilization-report.md` and the Plant 2011 dataset directory.
- **Unmodified Areas:** Database schema/migrations, application APIs/services (`telemetry_csv_replay.py`, `telemetry_queries.py`, `telemetry_persistence.py`, `telemetry_normalization.py`), React frontend, `.env`, and CSV/JSON source files.

---

## 2. Database & Source-File Verification

| Check | Verified Detail | Status |
|---|---|---|
| **PostgreSQL Database** | `SELECT current_database()` = `utility_dashboard_test`, Alembic `0006_telemetry_persistence` | **PASS** |
| **Registered Scope (Milestone 5D)** | `31` active meters, `155` `meter_parameters`, `155` active `verified` mappings | **PASS** |
| **Mapping Resolution Check** | All `155` `meter_parameter_id` records resolved cleanly at `2026-12-20T12:00:00Z` via `resolve_mapping_for_timestamp()` | **PASS** |
| **Existing Pilot Baseline** | `telemetry_ingestion_jobs=1`, `telemetry_source_observations=470`, `normalized_telemetry_samples=470`, `cumulative_register_intervals=0`, `quarantined_telemetry_records=0` | **PASS** |
| **Source CSV & JSON SHA-256** | CSV `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7` (`30,359` rows); JSON `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4` | **PASS** |

---

## 3. Code Changes Made

Minimal, backward-compatible updates in [run_plant_2011_historical_ingestion.py](../backend/scripts/run_plant_2011_historical_ingestion.py) and [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py):

1. Added `WAVE1_METER_NAMES` (`31` clean meters: `2..30`, `95`, `98`), `EXPECTED_WAVE1_OBSERVATION_COUNT = 3320`, `IngestionScope = Literal["pilot", "wave1"]`, and `resolve_scope_meters(scope)`.
2. Parameterized `verify_database_preflight(...)`, `filter_pilot_series_lookup(...)`, `_split_quarantined_for_pilot_policy(...)`, `execute_pilot_ingestion(...)`, and CLI `--scope {pilot,wave1}` (preserving `--scope pilot` and `--mode dry-run` as defaults).
3. In `dry-run` mode ONLY, allowed execution against a non-empty persistence baseline (`require_empty_persistence_tables` defaults to `mode == "persist"`) without requiring `--allow-replay`, while read-only comparing normalized keys `(meter_id, parameter_code, timestamp_utc)` against existing `normalized_telemetry_samples` to report `already_persisted_sample_count` (`470`) vs `new_eligible_sample_count` (`2,850`).
4. Did not enforce artificial expected counts for `wave1` (`enforce_expected_pilot_counts` defaults to `scope == "pilot"`) so any real-data discrepancies appear transparently.
5. Added Wave 1 test `test_wave1_dry_run_supports_31_meters_preserves_pilot_and_never_persists` in [test_plant_2011_ingestion_runner.py](../backend/tests/test_plant_2011_ingestion_runner.py).

---

## 4. Expanded Scope & Mapping Verification

- **Meters Included (`31`):** `2..30`, `95`, `98` (`include_in_plant_total=False`, `parent_meter_id=None`, `scope_type="area"`).
- **Fields Mapped (`5` per meter = `155` targets):** `ActivePowerAVG` -> `active_power` (`kW`), `ReactivePowerAVG` -> `reactive_power` (`kVAr`), `ApparentPowerAVG` -> `apparent_power` (`kVA`), `PowerFactorAVG` -> `power_factor` (`ratio`), `Frequency` -> `frequency` (`Hz`).
- **Time Window:** `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)`.
- **Explicitly Excluded:** Meter `'1'` (`APFC_Slitting` + mislabeled `WBL_1_Coil_Feed_Line`), blank `""` (`value=""`), and unapproved fields (`EnergyConsumption`, `MDI`, `Current*`, `Voltage*`, phase `R/Y/B`, `THD_*`, `PhaseAngle*`, `Temperature`).

---

## 5. Dry-Run Execution Summary

Executed in non-persistent default dry-run mode (without `--mode persist` or `--allow-replay`):
```powershell
.\.venv\Scripts\python.exe -m scripts.run_plant_2011_historical_ingestion --scope wave1
```
- **Exit Code:** `0` (`persisted_to_database = false`, `persistence_job = null`)
- **CSV Rows Scanned:** `30,359` across `16` batches (`batch_size = 2000`; `outside_window_rows = 0`)
- **Approved Observations Mapped (`pilot_records_submitted`):** `3,320` (`expected_planning_count = 3320`, discrepancy = `0`)
- **Normalized & KPI-Usable (`pilot_normalized_count` / `pilot_usable_count`):** `3,320` / `3,320` (`pilot_unusable_count = 0`)
- **Already Persisted Pilot Samples Matched:** `470`
- **Eligible Net-New Samples for Future Persistence:** `2,850`
- **Preserved Valid Negative Active Power Readings:** `30` (`16: WBL_1_Coil_Feed_Line` `1` row `-0.0329` kW; `29: NBL_01` `13` rows `>= -0.0010` kW; `30: CTL` `16` rows `>= -0.0014` kW)
- **Mapping Resolution Failures / Duplicates / Genuine Pilot Quarantine:** `0` / `0` / `0`
- **Compatibility Check (`--scope pilot` default dry-run):** Also executed (`470` normalized, `470` already persisted, `0` new eligible, `persistence_job = null`).

---

## 6. Per-Meter Record Counts (`3,320` Total Across `31` Meters)

| Meter ID | Meter Name | Role | Candidate Rows | Timestamp Hours Present |
|---|---|---|---:|---:|
| `2` | `Plant_SSC_1` | Pilot (existing `125`) | `125` | `25` |
| `3` | `Slitting_Line` | Wave 1 (`+125`) | `125` | `25` |
| `4` | `EOT-5/6/7` | Pilot (existing `125`) | `125` | `25` |
| `5` | `PBL_2` | Wave 1 (`+105`) | `105` | `21` (`22:00Z..01:00Z` missing) |
| `6` | `PBL_1` | Wave 1 (`+125`) | `125` | `25` |
| `7` | `New_office_light` | Wave 1 (`+125`) | `125` | `25` |
| `8` | `Piler_Magnet_1&2` | Wave 1 (`+85`) | `85` | `17` (`08..09Z`, `20..01Z` missing) |
| `9` | `Unico_Drive_System` | Wave 1 (`+85`) | `85` | `17` |
| `10` | `Lighiting_Panel` | Wave 1 (`+85`) | `85` | `17` |
| `11` | `EOT-08` | Wave 1 (`+85`) | `85` | `17` |
| `12` | `Press_400_Ton` | Wave 1 (`+85`) | `85` | `17` |
| `13` | `MCC_1_Panel` | Wave 1 (`+85`) | `85` | `17` |
| `14` | `MMC_2_Panel+OSL_Shear_Panel` | Wave 1 (`+85`) | `85` | `17` |
| `15` | `Uncoiler+Leveller` | Wave 1 (`+85`) | `85` | `17` |
| `16` | `WBL_1_Coil_Feed_Line` | Pilot (existing `95`) | `95` | `19` (`20..01Z` missing) |
| `17` | `WBL_1_Press_500T` | Wave 1 (`+95`) | `95` | `19` |
| `18` | `WBL_1_Feeder` | Wave 1 (`+95`) | `95` | `19` |
| `19` | `WBL_AC_Panel` | Wave 1 (`+95`) | `95` | `19` |
| `20` | `WBL_Magnetic_stacker` | Wave 1 (`+95`) | `95` | `19` |
| `21` | `Tool_Room` | Pilot (existing `125`) | `125` | `25` |
| `22` | `Shade_Light` | Wave 1 (`+125`) | `125` | `25` |
| `23` | `EH_1` | Wave 1 (`+125`) | `125` | `25` |
| `24` | `MBL` | Wave 1 (`+80`) | `80` | `16` (`17:00Z..01:00Z` missing) |
| `25` | `NBL_02` | Wave 1 (`+125`) | `125` | `25` |
| `26` | `EOT-2/4` | Wave 1 (`+125`) | `125` | `25` |
| `27` | `EOT-1/3` | Wave 1 (`+125`) | `125` | `25` |
| `28` | `Air_Compressor_(SSC-1)` | Wave 1 (`+105`) | `105` | `21` (`22..01Z` missing) |
| `29` | `NBL_01` | Wave 1 (`+125`) | `125` | `25` |
| `30` | `CTL` | Wave 1 (`+125`) | `125` | `25` |
| `95` | `Utility_SSC_2` | Wave 1 (`+125`) | `125` | `25` |
| `98` | `Utility_SSC_1` | Wave 1 (`+125`) | `125` | `25` |
| **Total** | **`31` meters (`4` pilot + `27` Wave 1)** | | **`3,320`** | `470` existing + `2,850` new |

---

## 7. Per-Parameter Record Counts (`3,320` Total)

| Canonical Parameter | Source Field | Unit | Candidate Rows | Existing Pilot | Eligible New |
|---|---|---|---:|---:|---:|
| `active_power` | `ActivePowerAVG` | `kW` | `664` | `94` | `570` |
| `reactive_power` | `ReactivePowerAVG` | `kVAr` | `664` | `94` | `570` |
| `apparent_power` | `ApparentPowerAVG` | `kVA` | `664` | `94` | `570` |
| `power_factor` | `PowerFactorAVG` | `ratio` | `664` | `94` | `570` |
| `frequency` | `Frequency` | `Hz` | `664` | `94` | `570` |
| **Total** | | | **`3,320`** | **`470`** | **`2,850`** |

---

## 8. Validation & Exclusion Breakdown

- **Approved & Normalized:** `3,320` (`3,320` `valid`, `is_usable_for_official_kpi=True`, `0` invalid/out-of-range).
- **Excluded Out-of-Scope Rows (`27,039` total; withheld from persistence/quarantine):**
  - `unmapped_field`: `25,914` rows (`39` non-Wave-1 fields across the `31` clean meters, including `EnergyConsumption`, `MDI`, `Current*`, `Voltage*`, phase `R/Y/B`, `THD_*`, `PhaseAngle*`, `Temperature`)
  - `unmapped_meter`: `1,075` rows (`('1', 'APFC_Slitting')` × `43` fields × `25` timestamps)
  - `conflicting_meter_identity`: `25` rows (`('1', 'WBL_1_Coil_Feed_Line')` `MDI` tag collision with meter `16`)
  - `missing_meter_identity`: `25` rows (`meter_id=""`, `meter_name=""`, `field="value"`, `value=""`)
- **Accounting Identity:** `3,320 + 27,039 = 30,359` total CSV rows.

---

## 9. Timestamp Coverage

- **25 Distinct UTC Timestamps Observed:** `2026-12-20T08:00:00Z` hourly through `2026-12-21T07:00:00Z`, plus `2026-12-21T07:08:26Z`.
- **Full Coverage (`25/25`):** `15` clean meters (`2, 3, 4, 6, 7, 21, 22, 23, 25, 26, 27, 29, 30, 95, 98`).
- **Partial Coverage (`16` clean meters):**
  - `5, 28`: `21/25` (missing `22:00Z..01:00Z`)
  - `16..20`: `19/25` (missing `20:00Z..01:00Z`)
  - `8..15`: `17/25` (missing `08:00Z..09:00Z` and `20:00Z..01:00Z`)
  - `24`: `16/25` (missing `17:00Z..01:00Z`)

---

## 10. Regression Test Results

Executed `pytest` across all 7 relevant ingestion, resolver, persistence, query, and replay suites (with `TEST_POSTGRES_URL` pointed solely to `utility_dashboard_telemetry_test`):
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plant_2011_ingestion_runner.py tests/test_telemetry_mapping_resolver.py tests/test_telemetry_persistence_models.py tests/test_telemetry_persistence_service.py tests/test_telemetry_queries.py tests/test_telemetry_queries_api.py tests/test_telemetry_csv_replay.py -v
```
- **Result:** **`47 passed, 0 failed, 0 skipped`** (`1` FastAPI `TestClient`/`httpx` deprecation warning) in `11.06s`:
  - `tests/test_plant_2011_ingestion_runner.py`: `5 passed` (including `test_wave1_dry_run_supports_31_meters_preserves_pilot_and_never_persists`)
  - `tests/test_telemetry_mapping_resolver.py`: `9 passed`
  - `tests/test_telemetry_persistence_models.py`: `2 passed`
  - `tests/test_telemetry_persistence_service.py`: `12 passed`
  - `tests/test_telemetry_queries.py`: `4 passed`
  - `tests/test_telemetry_queries_api.py`: `9 passed`
  - `tests/test_telemetry_csv_replay.py`: `6 passed`

---

## 11. Post-Run Database Invariance

Verified directly after both dry-runs and all test runs:
- **`utility_dashboard_test` (`0006_telemetry_persistence`):** `meters=31`, `meter_parameters=155`, `meter_parameter_mappings=155`, `telemetry_ingestion_jobs=1`, `telemetry_source_observations=470`, `normalized_telemetry_samples=470`, `cumulative_register_intervals=0`, `quarantined_telemetry_records=0`.
- **`utility_dashboard_telemetry_test` (`0006_telemetry_persistence`):** `0` rows across all checked tables.

---

## 12. Known Issues & Unresolved Engineering Assumptions

1. **Wave 1 Persistence Requires `--allow-replay`:** Because `utility_dashboard_test` already contains the `470` persisted pilot samples, the future Stage 2 persistence command (`--scope wave1 --mode persist --confirm INGEST-PLANT-2011-PILOT`) will require explicit `--allow-replay` (with backup) so the baseline safety guard authorizes additive persistence alongside idempotent deduplication of the `470` existing pilot observations.
2. **Deferred Parameters / Unresolved Items:** `EnergyConsumption` reset/rollover policy, `VoltageP2NAVG` vs `VoltageP2PAVG` canonical naming, corrupted `MDI` register semantics, `meter_id=1` (`APFC_Slitting` / `WBL_1` tag collision), `include_in_plant_total=False` pending Plant 2011 SLD, and `NULL` live freshness thresholds remain unchanged and deferred per Milestone 5C.
3. **CSV-Backed Batch Size:** `3,320` mapped records fit cleanly across `2,000`-row CSV scan chunks (`16` batches, max ~280 mapped records/batch), well below `MAX_RAW_RECORDS_PER_RUN`.

---

## 13. Recommendation

**SAFE TO PROCEED** to a separately approved **Milestone 5E — Stage 2 (Wave 1 Controlled Historical Persistence)** once reviewed:
- Dry-run confirmed exact `3,320 / 3,320` usable mappings across all `31` meters (`470` already persisted + `2,850` eligible new, `0` failures, `30` negative `ActivePowerAVG` values preserved).
- Waiting for explicit Stage 2 authorization before creating a fresh backup and running Wave 1 persistence.
