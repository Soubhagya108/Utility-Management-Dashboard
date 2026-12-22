# MILESTONE 4A — PLANT 2011 HISTORICAL REPLAY DRY-RUN REPORT

- **Execution Date:** `2026-12-22`
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`, `postgresql+psycopg`)
- **Alembic Revision:** `0005_meter_registry` (`VERIFIED`)
- **Execution Mode:** Strictly Non-Persistent End-to-End Pipeline Dry-Run (`replay_csv_through_ingestion_pipeline` + `CsvTelemetryReplayAdapter` + `process_raw_telemetry_batch`)
- **Architecture Path Verified:** `Historical CSV Simulator (CsvTelemetryReplayAdapter)` -> `Source Identity Validation (_check_meter_identity)` -> `Mapping Resolver (CsvSeriesLookup & resolve_mapping_for_timestamp)` -> `Normalization Engine (normalize_telemetry_reading)` -> `Data Quality Validation` -> `Dry-Run Report`

---

## 1. Preflight Results & Source Integrity (**VERIFIED**)

### Database & Configuration Preflight
| Check Item | Verified Result |
|---|---|
| Database & Revision | `utility_dashboard_test` (`localhost:5432`), Alembic `0005_meter_registry` |
| Plant & Source | `Plant('2011', is_active=True)`, `TelemetrySource('SRC-PLANT2011-INFLUX-HIST', is_active=True)` |
| Pilot Meters (`4`) | `'2'` (`Plant_SSC_1`), `'4'` (`EOT-5/6/7`), `'16'` (`WBL_1_Coil_Feed_Line`), `'21'` (`Tool_Room`) |
| Registered Pilot Associations | `meter_parameters = 20`, `meter_parameter_mappings = 20` (`mapping_status='verified'`, `is_active=True`) |
| Reference Catalog | `engineering_units = 29`, `measurement_parameters = 24` |

### Input File Verification & Hash Integrity
| File | Resolved Path | Size (Bytes) | SHA-256 (Before & After Identical) |
|---|---|---:|---|
| **Historical CSV** | [plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv) | `3,913,388` | `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7` |
| **JSON Manifest** | [plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z/plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.json) | `1,349` | `c8a9ef381f96dd9cf53f86b1707abc374dd3e76c8d76fe26962541ba1854f9a4` |

### Key Manifest Timestamp Boundary Finding (**VERIFIED**)
- Manifest JSON lists `start_utc_inclusive = "2026-12-20T07:08:26Z"` and `end_utc_exclusive = "2026-12-21T07:08:26Z"`, `row_count = 30,359`, `bucket = "NMPL_COMPLEX_EMS"`, `measurement = "ENERGY_DATA/2011"`.
- Direct CSV timestamp inspection revealed **`1,408` CSV rows occur at `time_utc = 2026-12-21T07:08:26Z`** (inclusive upper bound across `25` distinct timestamps `2026-12-20T08:00:00Z .. 2026-12-21T07:08:26Z`).
- Because `CsvTelemetryReplayAdapter` uses half-open `[start_time_utc, end_time_utc)`, passing `start_time_utc = 2026-12-20T07:08:26Z` and `end_time_utc = 2026-12-21T07:08:27Z` (+1 second) captured all `30,359` rows cleanly (`outside_window_rows = 0`).

---

## 2. Dry-Run Processing & Mapping Resolution Summary (**VERIFIED**)

Executed `replay_csv_through_ingestion_pipeline()` across `16` streaming batches (`batch_size = 2,000`, `fallback_policy = "on_missing_primary"`, `include_draft = False`, `expected_meter_names = PLANT_2011_CLARIFIED_METER_IDENTITIES`):

### A. Overall Accounting (`30,359` Input Rows = `470` Mapped + `29,889` Out-of-Scope/Quarantined)
| Metric / Category | Count | Scope Classification |
|---|---:|---|
| `total_csv_rows_read` | `30,359` | Full historical CSV scanned |
| `outside_window_rows` | `0` | All rows covered by `[2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z)` |
| `mapped_records_submitted` | **`470`** | Selected pilot scope (`4` meters × `5` fields) |
| `unmapped_meter` | `26,167` | **Outside pilot scope** (other meters not in `{2, 4, 16, 21}`) |
| `unmapped_field` | `3,672` | **Outside pilot scope** (`39` deferred/unmapped fields on meters `2, 4, 16, 21`, including `EnergyConsumption`, `MDI`, phase/THD/voltage/current fields) |
| `conflicting_meter_identity` | `25` | **Isolated conflict** (`meter_id='1'`, `meter_name='WBL_1_Coil_Feed_Line'`, `MDI`) |
| `missing_meter_identity` | `25` | **Invalid source identity** (blank `meter_id`, blank `meter_name`, `field='value'`) |
| Pilot Mapping Failures | **`0`** | Every expected pilot observation resolved cleanly (`470 / 470`) |
| `duplicate_rows_count` / `duplicate_keys_count` | `0` / `0` | Zero duplicate CSV rows detected |

### B. Pilot Observation Breakdown by Meter (`470` Total = Expected `470`)
| Meter ID | Meter Name | Expected Observations | Normalized Observations | Valid / KPI-Usable | Invalid / Unusable | Missing Gap Note |
|---|---|---:|---:|---:|---:|---|
| `'2'` | `Plant_SSC_1` | `125` (`5 × 25`) | **`125`** | `125` | `0` | Complete (`25` hourly timestamps) |
| `'4'` | `EOT-5/6/7` | `125` (`5 × 25`) | **`125`** | `125` | `0` | Complete (`25` hourly timestamps) |
| `'16'` | `WBL_1_Coil_Feed_Line` | `95` (`5 × 19`) | **`95`** | `95` | `0` | Verified source gap: missing `6` hours `20:00Z–01:00Z` on these `5` fields |
| `'21'` | `Tool_Room` | `125` (`5 × 25`) | **`125`** | `125` | `0` | Complete (`25` hourly timestamps) |
| **Total** | — | **`470`** | **`470`** | **`470`** | **`0`** | Exact 100% pilot match |

---

## 3. Normalization & Data-Quality Findings (**VERIFIED**)

All `470` submitted pilot records returned `status = "normalized"`, `quality_status = "valid"`, `is_usable_for_official_kpi = True`, and `validation_flags = []` (`conversion_factor = 1`, `conversion_offset = 0`, `raw_value == normalized_value` for all `470` samples):

| Meter | Parameter (`Unit`) | Count | Valid | Min Observed (`raw` == `norm`) | Max Observed (`raw` == `norm`) | Negative Count | Zero Count |
|---|---|---:|---:|---|---|---:|---:|
| `'2'` (`Plant_SSC_1`) | `active_power` (`kW`) | `25` | `25` | `5.57600000` | `245.56700000` | `0` | `0` |
| `'2'` | `reactive_power` (`kVAr`) | `25` | `25` | `0.30400000` | `78.61300000` | `0` | `0` |
| `'2'` | `apparent_power` (`kVA`) | `25` | `25` | `5.70800000` | `259.82300000` | `0` | `0` |
| `'2'` | `power_factor` (`ratio`) | `25` | `25` | `0.83900000` | `0.99900000` | `0` | `0` |
| `'2'` | `frequency` (`Hz`) | `25` | `25` | `49.88700000` | `50.08500000` | `0` | `0` |
| `'4'` (`EOT-5/6/7`) | `active_power` (`kW`) | `25` | `25` | `0.34850000` | `15.01180000` | `0` | `0` |
| `'4'` | `reactive_power` (`kVAr`) | `25` | `25` | `-0.13700000` | `1.14750000` | `4` | `0` |
| `'4'` | `apparent_power` (`kVA`) | `25` | `25` | `0.45010000` | `15.27460000` | `0` | `0` |
| `'4'` | `power_factor` (`ratio`) | `25` | `25` | `-0.99500000` | `0.99900000` | `4` | `0` |
| `'4'` | `frequency` (`Hz`) | `25` | `25` | `49.89200000` | `50.08300000` | `0` | `0` |
| `'16'` (`WBL_1_Coil_Feed_Line`) | `active_power` (`kW`) | `19` | `19` | **`-0.03290000`** | `13.31670000` | **`1`** | `0` |
| `'16'` | `reactive_power` (`kVAr`) | `19` | `19` | `-6.99300000` | `2.41780000` | `4` | `0` |
| `'16'` | `apparent_power` (`kVA`) | `19` | `19` | `5.63060000` | `13.60740000` | `0` | `0` |
| `'16'` | `power_factor` (`ratio`) | `19` | `19` | `-0.99900000` | `0.99900000` | `3` | `0` |
| `'16'` | `frequency` (`Hz`) | `19` | `19` | `49.90600000` | `50.08000000` | `0` | `0` |
| `'21'` (`Tool_Room`) | `active_power` (`kW`) | `25` | `25` | `0E-8` (`0`) | `1.88150000` | `0` | **`6`** |
| `'21'` | `reactive_power` (`kVAr`) | `25` | `25` | `-0.11810000` | `0.36300000` | `12` | `0` |
| `'21'` | `apparent_power` (`kVA`) | `25` | `25` | `0.00030000` | `1.88930000` | `0` | `0` |
| `'21'` | `power_factor` (`ratio`) | `25` | `25` | `-0.95300000` | `1.00000000` | `12` | `0` |
| `'21'` | `frequency` (`Hz`) | `25` | `25` | `49.90400000` | `50.07800000` | `0` | `0` |

### Data Quality Tally (`470` Pilot Samples)
- **Valid:** `470` | **Invalid:** `0` | **Missing:** `0` | **Non-numeric/Non-finite:** `0` | **Out-of-range:** `0` | **Duplicates:** `0`

---

## 4. Special Engineering & Identity-Conflict Checks (**VERIFIED**)

1. **Negative `ActivePowerAVG` Preservation:** Meter `'16'` at `2026-12-20T15:00:00+00:00` produced `raw_value = "-0.0329"`, `normalized_value = "-0.03290000"` (`kW`), `quality_status = "valid"`, `is_usable_for_official_kpi = True`, `validation_flags = []` — preserved verbatim without clamping or zeroing. Zero values (`6` on Meter `'21'`) were likewise preserved faithfully without altering non-zero rows.
2. **`PowerFactorAVG` Validation Against `[-1, +1]`:** Across all `94` pilot PF samples (`19` negative), observed range is `[-0.99900000, +1.00000000]`; all passed validation cleanly.
3. **No KPI Derivation or Deferred Interpretation:** `EnergyConsumption` and `MDI` were quarantined as `unmapped_field` outside active pilot scope; zero `kVAh`, energy, or demand KPIs were computed.
4. **Meter `1` / Meter `16` Identity Conflict:** All `25` CSV rows carrying `meter_id='1'`, `meter_name='WBL_1_Coil_Feed_Line'`, `field='MDI'` were caught cleanly as `conflicting_meter_identity` (`"Conflicting meter identity: meter_id='1' expects meter_name='APFC_Slitting', got 'WBL_1_Coil_Feed_Line'; quarantined without reassigning."`), leaving Meter `'16'` strictly uncontaminated (`95` rows = `19 × 5`) and original files unmodified.

---

## 5. Strict Non-Persistence Proof (**VERIFIED**)

PostgreSQL `utility_dashboard_test` was snapshotted before and immediately after dry-run execution:

| Table | Before Dry-Run | After Dry-Run | Change |
|---|---:|---:|---|
| `alembic_version` | `1` (`0005_meter_registry`) | `1` (`0005_meter_registry`) | `0` |
| `engineering_units` | `29` | `29` | `0` |
| `measurement_parameters` | `24` | `24` | `0` |
| `plants` | `1` | `1` | `0` |
| `telemetry_sources` | `1` | `1` | `0` |
| `meters` | `4` | `4` | `0` |
| `meter_parameters` | `20` | `20` | `0` |
| `meter_parameter_mappings` | `20` | `20` | `0` |
| `areas` | `0` | `0` | `0` |
| `equipment` | `0` | `0` | `0` |
| `meter_equipment_links` | `0` | `0` | `0` |
| `electricity_measurements` | `1` | `1` | `0` |
| `electricity_readings` | `0` | `0` | `0` |

Zero telemetry persistence tables exist and zero application/source files were modified (`db_before == db_after == True`).

---

## 6. Acceptance Criteria Checklist

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | All `470` expected pilot observations accounted for | **PASS** | `125 + 125 + 95 + 125 = 470` normalized cleanly (`30,359` total CSV rows = `470 + 29,889` quarantined/out-of-scope) |
| 2 | Five approved parameters resolve via actual resolver | **PASS** | `resolve_mapping_for_timestamp` + `CsvSeriesLookup` bound all `20` DB mappings |
| 3 | Normalization uses approved units & identity scaling (`1`, `0`) | **PASS** | `raw_value == normalized_value` on all `470` samples |
| 4 | Invalid observations & identity conflicts reported transparently | **PASS** | `25` `(1, WBL_1_Coil_Feed_Line)` conflict + `25` blank-ID quarantined cleanly |
| 5 | No silent zeroing or cross-meter misassignment | **PASS** | `-0.0329` kW preserved signed on Meter `16`; Meter `1` excluded |
| 6 | Original CSV & JSON manifest unchanged | **PASS** | SHA-256 digests identical before and after |
| 7 | Zero telemetry persistence occurred | **PASS** | Zero DB changes (`db_unchanged = True`) |
| 8 | Existing master-data & mappings unchanged | **PASS** | Exact row parity across all `13` tables at `0005_meter_registry` |

## 7. Blockers & Notes

- **Blockers for Next Milestone (Persistence):** Database migration `0006` (`telemetry_ingestion_jobs`, `telemetry_source_observations`, `normalized_telemetry_samples`, `quarantined_telemetry_records`, `cumulative_register_intervals`) is not yet created/applied—no telemetry writes will occur until Milestone `0006` is approved and implemented.
- **Note on Manifest Window Label:** Live/historical batch callers querying Plant 2011 CSV must treat `2026-12-21T07:08:26Z` as inclusive (half-open `end_time_utc >= 2026-12-21T07:08:27Z`) to avoid dropping the final `1,408` rows.

*Milestone 4A complete. Stopping here pending review before telemetry persistence or the next milestone.*
