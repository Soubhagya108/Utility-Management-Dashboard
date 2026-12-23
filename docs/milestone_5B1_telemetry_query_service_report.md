# Milestone 5B1 — Database-Backed Telemetry Query Service Report

- **Date:** 2026-12-23
- **Database Verified (`read-only`):** `utility_dashboard_test` (`0006_telemetry_persistence`, `470` canonical samples untouched)
- **Isolated Integration Test DB:** `utility_dashboard_telemetry_test` (cleaned back to `0` data rows)
- **Git Branch / Base Commit:** `main` (`5cbf44f`, uncommitted additions only)

---

## 1. Files Created & Modified

### Created
- [telemetry_query.py (schemas)](../backend/app/schemas/telemetry_query.py) — Pydantic v2 DTO contracts (`TelemetrySamplePoint`, `TelemetryTimeSeriesResult`, `MeterTelemetrySeriesItem`, `MultiMeterTelemetrySeriesResult`).
- [telemetry_queries.py (service)](../backend/app/services/telemetry_queries.py) — Database-backed read-only telemetry query service.
- [test_telemetry_queries.py](../backend/tests/test_telemetry_queries.py) — Focused unit and isolated PostgreSQL query tests.
- [milestone_5B1_telemetry_query_service_report.md](./milestone_5B1_telemetry_query_service_report.md) — This report.

### Existing Application Files Modified
- **None.** Zero FastAPI routes, SQLAlchemy models, Alembic migrations, frontend files, `.env`, master data, mappings, or ingested telemetry records were modified.

---

## 2. Query Methods Implemented

Defined in [telemetry_queries.py](../backend/app/services/telemetry_queries.py):

1. **`get_latest_telemetry_reading(db, *, plant_id, meter_id, parameter_code) -> TelemetrySamplePoint | None`**
   - Retrieves the latest KPI-eligible canonical reading ordered by `NormalizedTelemetrySample.timestamp_utc DESC LIMIT 1`.
   - Returns `None` when the meter does not track `parameter_code` or no eligible reading exists (never fabricates `0`).
2. **`get_telemetry_time_series(db, *, plant_id, meter_id, parameter_code, start_time_utc, end_time_utc, limit=1000) -> TelemetryTimeSeriesResult`**
   - Retrieves chronologically ordered (`timestamp_utc ASC`) KPI-eligible canonical samples within the half-open UTC range `[start_time_utc, end_time_utc)`.
   - Enforces `1 <= limit <= 5000` and reports `returned_count` and `has_more` via a `limit + 1` fetch.
3. **`get_multi_meter_telemetry_series(db, *, plant_id, parameter_code, start_time_utc, end_time_utc, meter_ids=None, limit=1000) -> MultiMeterTelemetrySeriesResult`**
   - Retrieves chronological KPI-eligible canonical samples across specified meters (or all configured meters under `plant_id` when `meter_ids=None`), grouped by `meter_id` while preserving chronological ordering and per-meter engineering metadata.

---

## 3. Database Relationships, Validation & Filtering Logic

- **Master-Data Join Path:** `_load_meter_parameter_metadata()` joins `MeterParameter` → `Meter` → `EngineeringUnit` filtered by `(Plant.plant_id, Meter.meter_id, MeasurementParameter.parameter_code)` and enriches each `TelemetrySamplePoint` with `plant_id`, `plant_name`, `meter_id`, `meter_name`, `parameter_code`, `parameter_display_name`, `unit_code`, `unit_symbol`, `timestamp_utc` (restoring explicit UTC offset across SQLite & PostgreSQL), `quality_status`, `resolution_status`, `is_conflicted`, `is_usable_for_official_kpi`, `source_id`, and `last_job_id`.
- **Official KPI Eligibility Predicate (`_official_kpi_sample_filter`):**
  - `NormalizedTelemetrySample.is_usable_for_official_kpi.is_(True)`
  - `NormalizedTelemetrySample.quality_status == "valid"`
  - `NormalizedTelemetrySample.is_conflicted.is_(False)`
  - `NormalizedTelemetrySample.resolution_status.in_(("canonical_selected", "superseded_override"))`
  - `NormalizedTelemetrySample.normalized_value.is_not(None)`
  - Superseded candidates exist only in `telemetry_source_observations` and never appear in `normalized_telemetry_samples`.
  - Negative active power (such as `-0.0329` kW) is never filtered out.
- **Validation Guards:** Blank IDs, naive timestamps, `start_time_utc >= end_time_utc`, > `366`-day spans, > `200` multi-meter lists, `limit < 1` or `> 5000`, and cross-plant meter mismatches raise `MasterDataValidationError`; unknown plant/meter/parameter identifiers raise `MasterDataNotFoundError`; database errors raise `MasterDataDatabaseError`.
- **Boundaries Respected:** Zero freshness calculations, zero cumulative kWh/kVAh/MDI calculations, and zero plant-total aggregation.

---

## 4. Test & Read-Only Pilot Verification Results

### A. Focused SQLite + Isolated PostgreSQL (`utility_dashboard_telemetry_test`) Suite
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_telemetry_queries.py tests/test_telemetry_persistence_models.py -v
```
- **Result:** **6 passed, 0 failed, 0 skipped** (`0.86s`)
  - `tests/test_telemetry_queries.py` (**4 passed**):
    1. `test_latest_reading_excludes_invalid_conflicted_and_preserves_negative` — PASSED
    2. `test_time_series_chronological_negative_limits_and_empty_results` — PASSED
    3. `test_multi_meter_retrieval_no_n_plus_1_and_validation_guards` — PASSED (verifies `query_count <= 5` with SQLAlchemy `before_cursor_execute`)
    4. `test_postgres_query_service_canonical_filtering_negative_and_multi_meter` (**PostgreSQL** `utility_dashboard_telemetry_test`) — PASSED (verifies supersession winner retrieval, conflicted sample exclusion, negative `-0.0329` latest/series retrieval, multi-meter query, and full cleanup)
  - `tests/test_telemetry_persistence_models.py`: **2 passed**

### B. Read-Only Query Verification Against Live Pilot Data (`utility_dashboard_test`)
- `get_latest_telemetry_reading(db, plant_id="2011", meter_id="16", parameter_code="active_power")` -> `2026-12-21T07:08:26+00:00`, `7.41030000 kW`, `is_usable_for_official_kpi=True`
- `get_telemetry_time_series(..., meter_id="16", parameter_code="active_power", [2026-12-20T07:08:26Z, 2026-12-21T07:08:27Z))` -> `19` points, `min = -0.03290000 kW` preserved
- `get_multi_meter_telemetry_series(..., plant_id="2011", parameter_code="active_power", ...)` -> `94` points across meters `'16'` (`19`), `'2'` (`25`), `'21'` (`25`), `'4'` (`25`)

---

## 5. Performance Considerations & Limitations

- **Index Alignment:** Single-parameter latest and range queries filter directly on leading columns `(meter_parameter_id, is_usable_for_official_kpi, timestamp_utc)` matching PostgreSQL index `ix_nts_param_kpi_timestamp`.
- **Constant Query Count (`<= 5` `SELECT` statements):** Multi-meter queries load metadata in 1 SQL join and fetch canonical samples across all `meter_parameter_id`s in 1 single SQL query, avoiding N+1 loops.
- **Limitations (Deferred to Milestone 5B2 / Future Engineering):**
  - Diagnostic/conflicted/quarantined sample inspection (`usable_only=False`), ingestion-job query helpers, and FastAPI `GET` routes are deferred until Milestone 5B2.
  - Under `get_multi_meter_telemetry_series(..., limit=...)`, a small global `limit` caps rows across `(timestamp_utc ASC, meter_parameter_id ASC)` rather than per-meter window partitioning.
  - Freshness health classification remains intentionally unimplemented because Plant 2011 `meter_parameters` timing thresholds are `NULL`.

---

## 6. Final Verification & Git Status

- **Target DB (`utility_dashboard_test`):** Unchanged (`1` job, `470` source observations, `470` canonical samples, `0` cumulative intervals, `0` quarantine rows; master data unchanged).
- **Isolated Test DB (`utility_dashboard_telemetry_test`):** Cleaned back to `0` rows across all 17 data tables.
- **Git Status (`git status --short`):** Untracked Milestone 4F + 5A + 5B1 files (`backend/app/schemas/telemetry_query.py`, `backend/app/services/telemetry_queries.py`, `backend/tests/test_telemetry_queries.py`, `docs/milestone_5B1_telemetry_query_service_report.md`), plus preserved pre-existing untracked files; zero commits, zero pushes, zero modifications to existing files.

*Milestone 5B1 complete. Stopped awaiting explicit approval before starting FastAPI endpoint implementation (Milestone 5B2).*
