# Synthetic Water Pilot Dataset — Stage S2 Validation Report

**Dataset:** `synthetic_water_pilot_v1` (Seed: `20261125`)  
**Plant / Source Labels:** `SIM-PLANT-WATER-01` / `SRC-SYNTHETIC-WATER-SIM` (`is_synthetic = true`)  
**Window (UTC):** `2026-11-24T18:30:00Z` (inclusive) to `2026-12-24T18:30:00Z` (exclusive)  

---

## 1. Generated Artifacts, Row Counts & SHA-256 Checksums
| Artifact | Rows / Items | SHA-256 |
|---|---:|---|
| `water_telemetry.csv` | 34560 data rows | `574675e1b7de4d466e927b4b4a7fd73f8ca24351925ff47a15d5ee1344d2ad3b` |
| `water_telemetry_anomalies.csv` | 24 data rows | `a0b264dbb65c5405c314198c3a3699c03147633eff859385fd9410ace3fd9cbe` |
| `water_meters.json` | 6 synthetic meters | `c06ebf5bcef17d82767199628e10c98ddbdd04aa9cc050cd7e770734e08b1a4c` |
| `water_manifest.json` | 1 manifest | `88c4bd0c9df76b79fbc744ed5fffd5cef19bc3db54a17c2d7b218ff5070e04b4` |

---

## 2. Mathematical Flow-to-Totalizer Validation
- **Intervals validated:** `17274` (`6` meters x `2,879` intervals) — **PASS**
- **Max trapezoidal discrepancy:** `0.000 KL` (`0.000 KL` exact match)
- **30-day per-meter net volumes (`V_end - V_start`):**
  - `SIM-WTR-M01` (`Sim_Municipal_Fresh_Intake`): `7944.169 KL`
  - `SIM-WTR-M02` (`Sim_Borewell_Fresh_Intake`): `3641.092 KL`
  - `SIM-WTR-M03` (`Sim_Process_Water_Consumer`): `6545.970 KL`
  - `SIM-WTR-M04` (`Sim_Cooling_Tower_Makeup`): `6355.989 KL`
  - `SIM-WTR-M05` (`Sim_Other_Utility_Consumer`): `2189.494 KL`
  - `SIM-WTR-M06` (`Sim_ETP_Treated_Reuse_Supply`): `3788.820 KL`

---

## 3. Water-Balance, Anti-Double-Counting & Quantization Difference Report
- **External Fresh-Water Intake (`M01 + M02`):** `11585.261 KL` — **PASS**
- **Gross End-Use Consumption (`M03 + M04 + M05`, excluding `M06`):** `15091.453 KL` — **PASS**
- **Internal Reused-Water Supply (`M06`, feeds `M04`):** `3788.820 KL`
- **Derived Fresh Cooling Makeup (`M04 - M06`):** `2567.169 KL`
- **Net Fresh Consumer Demand (`M03 + (M04 - M06) + M05`):** `11302.633 KL`
- **Max flow-rate balance residual (`(Q1+Q2) - (Q3+Q4-Q6+Q5+Q_loss)`):** `0.000 KL/hr` — **PASS**
- **Cooling hierarchy lower bounds:** `min(Q_M04 - Q_M06) = 0.000 KL/hr`, `min(dV_M04 - dV_M06) = 0.000 KL` — **PASS**
- **Cumulative-Volume Balance vs. Loss Quantization Difference (reported separately, unadjusted):**
  - Implied totalizer loss `(V_M01 + V_M02) - (V_M03 + V_M04 - V_M06 + V_M05)`: `282.628 KL`
  - Sum of independent trapezoidal `delta_V_loss`: `282.726 KL`
  - Net 30-day cumulative quantization difference: `-0.098 KL` (max single-interval rounding delta: `0.002 KL`)
- **Double-counting metadata checks:** `include_in_plant_total=true` strictly on `['SIM-WTR-M01', 'SIM-WTR-M02']`; `SIM-WTR-M06.parent_meter_id == 'SIM-WTR-M04'` — **PASS**

---

## 4. Planned Shutdown Boundary Validation (`2026-12-13`)
- **Zero-flow timestamps (`Q = 0.000 KL/hr`):** `33` consecutive timestamps (`00:30:00Z` through `08:30:00Z`) — **PASS**
- **Fully zero-flow flat intervals per meter:** `32` consecutive intervals (`00:30Z -> 00:45Z` .. `08:15Z -> 08:30Z`), all `delta_V = 0.000 KL` — **PASS**
- **Transition boundary intervals (`00:15Z -> 00:30Z` and `08:30Z -> 08:45Z`):**

| Meter ID | `Q(00:15Z)` (`KL/hr`) | `dV_into` (`KL`) | Flat `V` (`KL`) | `dV_out` (`KL`) | `Q(08:45Z)` (`KL/hr`) |
|---|---:|---:|---:|---:|---:|
| `SIM-WTR-M01` | 2.111 | 0.264 | 17348.275 | 0.411 | 3.289 |
| `SIM-WTR-M02` | 0.848 | 0.106 | 8368.410 | 0.177 | 1.415 |
| `SIM-WTR-M03` | 0.436 | 0.055 | 13879.938 | 0.053 | 0.422 |
| `SIM-WTR-M04` | 3.195 | 0.399 | 18195.863 | 0.639 | 5.115 |
| `SIM-WTR-M05` | 0.833 | 0.104 | 5260.590 | 0.188 | 1.500 |
| `SIM-WTR-M06` | 1.572 | 0.197 | 9973.544 | 0.308 | 2.460 |

---

## 5. Isolated Anomaly Scenario Counts & Pipeline Compatibility
| Scenario | Anomaly CSV Rows | Verified Behavior (`CsvTelemetryReplayAdapter` / Normalization / Cumulative) |
|---|---:|---|
| `comm_outage` | 4 | Cumulative engine -> `['no_baseline', 'gap_computed']` (`LONG_DATA_GAP`, no interpolation) |
| `missing_value` | 6 | Normalization -> all 3 flow rows flagged `['MISSING_RAW_VALUE']` (`quality_status='missing'`) |
| `invalid_flow` | 4 | Normalization -> 2x `['BELOW_MIN_VALID_VALUE']`, 1x `['SOURCE_DATA_TYPE_MISMATCH', 'NON_NUMERIC_RAW_VALUE']`, 1x `['SOURCE_DATA_TYPE_MISMATCH', 'NON_FINITE_VALUE']` |
| `duplicate_record` | 4 | `CsvTelemetryReplayAdapter` detected `2` `CsvDuplicateObservation` pairs |
| `totalizer_reset` | 4 | Cumulative engine -> `['no_baseline', 'unresolved', 'computed', 'computed']` (`NEGATIVE_DELTA_UNRESOLVED` on reset step) |
| `abnormal_flow_spike` | 2 | Normalization -> `['valid', 'valid']` (`max_valid_value=NULL` behavior confirmed) |

- **Clean CSV Replay Adapter Check:** `34560` mapped, `0` quarantined, `0` duplicates — **PASS**
- **Anomaly CSV Replay Adapter Check:** `24` mapped, `0` quarantined, `2` duplicates — **PASS**

---

## 6. Determinism, Git & Database Non-Interference Checks
- **Deterministic Reproducibility:** Second clean execution of `generate_synthetic_water_dataset.py` produced identical SHA-256 digests (`water_telemetry.csv`: `574675e1b7de4d466e927b4b4a7fd73f8ca24351925ff47a15d5ee1344d2ad3b`, `water_telemetry_anomalies.csv`: `a0b264dbb65c5405c314198c3a3699c03147633eff859385fd9410ace3fd9cbe`) — **PASS**
- **Plant 2011 Electricity Source Integrity:** `plant_2011_hourly_last_20261220T070826Z_to_20261221T070826Z.csv` SHA-256 verified unchanged at `2ab25bf472aaec6b0b1d45553e3de48575b456bc8ba92e3e702cc65a374979e7` — **PASS**
- **PostgreSQL Non-Interference (`utility_dashboard_test`, Alembic `0006_telemetry_persistence`):** Post-generation read-only query matched pre-generation counts identically (`plants=1`, `telemetry_sources=1`, `meters=31`, `meter_parameters=278`, `meter_parameter_mappings=278`, `telemetry_ingestion_jobs=5`, `telemetry_source_observations=5951`, `normalized_telemetry_samples=5951`, `cumulative_register_intervals=639`, `quarantined_telemetry_records=50`) — **PASS**
- **Git Non-Interference:** Only new untracked directory `synthetic_data/` created; zero Stage S2 modifications to application/backend/frontend/docs/Plant-2011 files, no commits, and no pushes — **PASS**
