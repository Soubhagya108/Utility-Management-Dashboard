# Step 4C.6 – Consolidated Plant 2011 Pilot Engineering Review & Approval Report

**Preparation Date:** 2026-12-21  
**Scope:** Engineering and Project Management approval package for the Plant `2011` (`NMPL_COMPLEX_EMS` / `ENERGY_DATA/2011`) pilot configuration.  
**Current Execution State:** Strictly read-only preparation (**no DB writes, no migrations `0003`–`0005`, no seed runs, no live InfluxDB connection, and no automatic mappings created**).

---

## 1. Pilot Review Package Contents

| Deliverable | Path | Contents |
|---|---|---|
| **Pilot Approval Matrix CSV** | [step-4c-6-pilot-approval-matrix.csv](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-6-pilot-approval-matrix.csv) | `28` candidate rows (`4` pilot meters × `7` candidate fields including both `VoltageP2NAVG` & `VoltageP2PAVG`), exact CSV min/max/counts/availability/negative/zero counts, scaling state, and missing approvals. |
| **Engineering Review Questionnaire** | [step-4c-6-engineering-review-questionnaire.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-6-engineering-review-questionnaire.md) | `11` structured technical approval questions + separate unresolved `MDI` blocker section (explicitly excluding `MDI` from Pilot Wave 1). |
| **Pilot Acceptance Criteria** | [step-4c-6-pilot-acceptance-criteria.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-6-pilot-acceptance-criteria.md) | Measurable pass/fail criteria across `9` validation areas, distinguishing CSV-testable behavior from live/engineering-dependent criteria. |
| **Database Migration Readiness Report** | [step-4c-6-database-migration-readiness.md](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/docs/step-4c-6-database-migration-readiness.md) | Table/FK/constraint audit of migrations `0003`–`0005`, legacy data impact (`0002` DB untouched), `seed_reference_catalogs.py` dependencies, backup, rollback, and ordered execution checklist. |

---

## 2. Pilot Candidate Metrics Overview (`4` Meters × `7` Fields = `28` Series)

| Meter | Availability | `EnergyConsumption` (`min..max`) | `ActivePowerAVG` (`min..max`, `neg/zero`) | `PowerFactorAVG` (`min..max`, `neg`) | Key Pilot Role in Testing |
|---|---|---|---|---|---|
| `2` (`Plant_SSC_1`) | `25/25` (`100.0%`) | `5273382.0 .. 5275248.0` (`+1866.0`) | `5.576 .. 245.567` (`0 / 0`) | `0.839 .. 0.999` (`0`) | Clean full-continuity baseline |
| `4` (`EOT-5/6/7`) | `25/25` (`100.0%`) | `64119.95 .. 64167.13` (`+47.18`) | `0.3485 .. 15.0118` (`0 / 0`) | `-0.995 .. 0.999` (`4`) | Continuous load + occasional negative PF |
| `21` (`Tool_Room`) | `25/25` (`100.0%`) | `70729.45 .. 70734.85` (`+5.40`) | `0.0 .. 1.8815` (`0 / 6`) | `-0.953 .. 1.0` (`12`) | Zero-load periods + idle PF behavior |
| `16` (`WBL_1_Coil_Feed_Line`) | `19/25` (`76.0%`, missing `20:00Z–01:00Z`) | `611385.19 .. 611523.63` (`+138.44`) | `-0.0329 .. 13.3167` (`1 / 0`) | `-0.999 .. 0.999` (`3`) | `6h` outage stress-test + minor negative power + confirmed ID vs `(1, WBL_1_Coil_Feed_Line)` `MDI` exclusion |

---

## 3. Ready vs. Blocked & Required Decision Gates

### Ready for Engineering / PM Review Today
- Complete backend pipeline (normalization, mapping resolver, ingestion pipeline, freshness, cumulative register engine, hierarchy validation/aggregation, orchestrator, and `CsvTelemetryReplayAdapter`).
- Complete Plant `2011` telemetry profile (`32` meters, `45` fields, `1,408` readiness rows) and isolated 4-meter pilot metrics (`28` series).
- Audited migration & seed plan (`0002` -> `0003` -> `0004` -> `0005` + `seed_reference_catalogs.py`) with zero destructive impact on legacy tables (`electricity_measurements`, `electricity_readings`).

### Blocked Until Explicit Approval
1. **Engineering Decisions Required:**
   - **DEC-01 (Identity & Assets):** Physical location, equipment links, make/model for meters `2`, `4`, `21`, `16`.
   - **DEC-02 (Units & CT/PT Scaling):** Confirmed raw InfluxDB engineering units and CT/PT/multiplier factors for all `6–7` pilot fields.
   - **DEC-03 (`EnergyConsumption` Contract):** Confirmation of `cumulative_register` active energy semantics, `register_max_value`, and `reset_policy`.
   - **DEC-04 (`PowerFactorAVG` & Negative `ActivePowerAVG`):** Approval of signed `[-1, 1]` bounds vs `[0, 1]` on `power_factor`, plus handling of minor negative `ActivePowerAVG` (`-0.0329`).
   - **DEC-05 (Voltage Choice):** Select `VoltageP2NAVG`, `VoltageP2PAVG`, or both (requiring additive parameter definition if both).
   - **DEC-06 (Cadence & Freshness):** Confirm raw InfluxDB scan interval (`expected_interval_seconds`), `timestamp_convention`, `freshness_stale_seconds`, `offline_timeout_seconds`, and cause of `16`'s `20:00Z–01:00Z` outage.
   - **DEC-07 (SLD Topology & `MDI` Exclusion):** Confirm Pilot Wave 1 runs with `include_in_plant_total=False` (no plant totals) and excludes `MDI` (`(1, WBL_1_Coil_Feed_Line)` stays quarantined).
2. **Project Manager / Ops Approvals Required:**
   - **PM-01 (Pilot Scope Sign-Off):** Approve Pilot Wave 1 (`2`, `4`, `21`, `16` × core AVG fields, excluding `MDI` and secondary phase/THD/reactive/angle/`Temperature` fields).
   - **PM-02 (Database Migration Window):** Authorize database backup (`pg_dump`) and execution of `alembic upgrade head` (`0003`–`0005`) + `seed_reference_catalogs.py` on target staging/PostgreSQL environment.
   - **PM-03 (Live InfluxDB Provisioning):** Provide InfluxDB version (`v2` vs `v3`), URL, `influx_org`, and read-only token when ready to test Column B live criteria.
