# Milestone W1A — Backend Utility-Neutral Cumulative Value Fields Report

**Status:** Implemented & Verified (Stopped after W1A; awaiting review before W1B)  
**Approved Plan:** [milestone_W1_water_foundations_implementation_plan.md](./milestone_W1_water_foundations_implementation_plan.md) (Stage W1A only)  
**System Baseline:** Branch `feat/plant2011-current-integration` @ `eda20855e13e2082841f04526613876778e816af`

---

## 1. Files Modified

1. `backend/app/schemas/telemetry_query.py` — Added utility-neutral schema fields while preserving legacy `*_kwh` fields under `ConfigDict(extra="forbid")`.
2. `backend/app/services/cumulative_queries.py` — Populated utility-neutral value/unit fields, gated `*_kwh` population strictly on `unit_code == "kWh"`, and updated multi-meter sum checks to operate on `consumption_value`.
3. `backend/app/api/v1/endpoints/telemetry.py` — Updated route docstrings/summaries for single-meter and multi-meter `/consumption` endpoints.
4. `backend/tests/test_cumulative_queries.py` — Added `test_water_total_volume_kl_single_and_multi_meter_with_mixed_units_and_safeguards` (parameterizing `_ingest_points` cleanly for custom units/sources).
5. `backend/tests/test_cumulative_queries_api.py` — Added `consumption_value`/`selected_meters_total_value`/`plant_total_value` assertions on existing Electricity tests plus `test_water_total_volume_kl_endpoints_and_mixed_unit_serialization`.

No frontend files, ingestion services, Alembic migrations, synthetic CSV/JSON files, database records, or Git commits/pushes were modified.

---

## 2. Exact Response Field Changes

### 2.1 Single-Meter & Per-Meter Item Body (`_MeterPeriodConsumptionBodyBase` -> `MeterPeriodConsumptionResult` & `MultiMeterPeriodConsumptionItem`)
- **Added:** `consumption_value: Decimal | None = None` (`max_digits=24, decimal_places=8, allow_inf_nan=False`) alongside existing `consumption_kwh: Decimal | None = None`.
- **Unit Metadata:** Existing `unit_code` and `unit_symbol` continue resolving dynamically from `MeterParameter.target_unit_code` and `EngineeringUnit.display_symbol`.
- **Compatibility Rule (`_kwh_compat_value`):**
  - When `unit_code == "kWh"`: `consumption_value` and `consumption_kwh` hold identical `Decimal` values.
  - When `unit_code != "kWh"` (e.g., `"KL"`): `consumption_value` holds the calculated `Decimal`, `unit_code`/`unit_symbol` report `"KL"`, and `consumption_kwh` is `None`.

### 2.2 Multi-Meter Envelope (`MultiMeterPeriodConsumptionResult`)
- **Added:**
  - `unit_code: str | None = None` and `unit_symbol: str | None = None` (populated when all configured items share a single unit; `None` when unit-mismatched or no configured items exist).
  - `plant_total_value: Decimal | None = None` (remains `None` alongside `plant_total_kwh = None`, `plant_total_status = "blocked_pending_sld"`).
  - `selected_meters_total_value: Decimal | None = None` (sum of `consumption_value` under uniform units when no meter is unavailable; `None` on unavailable or mixed-unit selections).
- **Preserved Legacy Fields:** `plant_total_kwh` (`None`) and `selected_meters_total_kwh` (populated only when `unit_code == "kWh"`, otherwise `None`).

---

## 3. Electricity Compatibility Results

- All existing Electricity cumulative service tests in `backend/tests/test_cumulative_queries.py` passed unchanged (`12` passed, `1` PostgreSQL test skipped due to unset `TEST_POSTGRES_URL`).
- All existing Electricity API handler & OpenAPI tests in `backend/tests/test_cumulative_queries_api.py` passed with added assertions confirming `consumption_value == consumption_kwh`, `selected_meters_total_value == selected_meters_total_kwh`, `unit_code == "kWh"`, `unit_symbol == "kWh"`, `plant_total_value is None`, and `plant_total_kwh is None` (`4` passed).

---

## 4. Water `KL` Test Results

1. **`test_water_total_volume_kl_single_and_multi_meter_with_mixed_units_and_safeguards` (`backend/tests/test_cumulative_queries.py`) — PASSED:**
   - Single-meter `complete` (`W1`, `total_volume`, `KL`): `consumption_value == Decimal("85.50000000")`, `unit_code == "KL"`, `unit_symbol == "KL"`, `consumption_kwh is None`, long-gap flag preserved (`has_gap_intervals=True`, `is_continuous_verified=False`).
   - Single-meter `strict` missing boundary (`W2`): `status == "unavailable"`, `consumption_value is None`, `consumption_kwh is None`.
   - Single-meter `observed_span` partial (`W2`): `status == "partial"`, `consumption_value == Decimal("40.25000000")`, `consumption_kwh is None`, `"PARTIAL_PERIOD_COVERAGE"` warning preserved.
   - Single-meter unannounced negative reset under `reset_policy="flag_unavailable"` (`W4`): `status == "unavailable"`, `diagnostic_code == "NEGATIVE_DELTA_UNRESOLVED"`, `consumption_value is None`, `consumption_kwh is None`.
   - Multi-meter uniform `KL` partial (`W1` + `W2`): `unit_code == "KL"`, `selected_meters_total_status == "partial"`, `selected_meters_total_value == Decimal("125.75000000")`, `selected_meters_total_kwh is None`, `plant_total_value is None`, `plant_total_kwh is None`.
   - Multi-meter with unavailable reset meter (`W1` + `W4`): fails closed to `selected_meters_total_status == "unavailable"`, `selected_meters_total_value is None`.
   - Multi-meter mixed incompatible units (`W1` in `KL` + `W3` in `L`): `unit_code is None`, `unit_symbol is None`, `selected_meters_total_status == "unavailable"`, `selected_meters_total_value is None`, `selected_meters_total_kwh is None`, `"UNIT_MISMATCH_ACROSS_SELECTED_METERS"` emitted while individual meter items keep their respective units (`KL` and `L`).
2. **`test_water_total_volume_kl_endpoints_and_mixed_unit_serialization` (`backend/tests/test_cumulative_queries_api.py`) — PASSED:**
   - Verified Pydantic JSON serialization (`model_dump(mode="json")`) for single-meter `/consumption`, multi-meter `/consumption` (uniform `KL` and mixed `KL`+`L`), and `/intervals` ledger (`unit_code="KL"`, `consumption_delta=Decimal("12.50000000")`).

---

## 5. Existing Safeguard & Suite Regression Results

Command executed from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_cumulative_queries.py tests/test_cumulative_queries_api.py tests/test_telemetry_queries.py tests/test_cumulative_register.py tests/test_cumulative_persistence.py -v
```
- **Result:** **`33 passed, 2 skipped, 1 warning in 11.44s`** (zero failures).
  - `tests/test_cumulative_queries.py`: `13 passed, 1 skipped` (`test_postgres_cumulative_period_consumption_query_when_configured` skipped because `TEST_POSTGRES_URL` is not configured).
  - `tests/test_cumulative_queries_api.py`: `5 passed`.
  - `tests/test_telemetry_queries.py`: `4 passed, 1 skipped` (`test_postgres_query_service_canonical_filtering_negative_and_multi_meter` skipped because `TEST_POSTGRES_URL` is not configured).
  - `tests/test_cumulative_register.py`: `6 passed`.
  - `tests/test_cumulative_persistence.py`: `5 passed`.
- **Skipped/Timed-Out Note on `test_telemetry_queries_api.py`:** An earlier combined run that included `tests/test_telemetry_queries_api.py` timed out after 60s on `test_latest_reading_endpoint_returns_latest_eligible_negative_sample_and_metadata` because FastAPI `TestClient` hangs in the Windows sandbox (cancelled via `manage_task`; W1A made no changes to `telemetry_queries.py` or the `/latest` / `/series` handlers covered by that file).

---

## 6. Database and Migration Status

- **Target Database Verified (Read-Only):** `utility_dashboard_test`
- **Alembic Revision:** `0006_telemetry_persistence` (no new migrations added)
- **Live Record Counts Unchanged:**
  - `plants`: `1`
  - `telemetry_sources`: `1`
  - `meters`: `31` (`0` water meters)
  - `meter_parameters`: `278`
  - `meter_parameter_mappings`: `278`
  - `telemetry_ingestion_jobs`: `5`
  - `telemetry_source_observations`: `5951`
  - `normalized_telemetry_samples`: `5951`
  - `cumulative_register_intervals`: `639`
  - `quarantined_telemetry_records`: `50`

---

## 7. Remaining Limitations

1. Live ASGI HTTP `TestClient` lifecycle tests remain blocked in the Windows sandbox (`test_cumulative_queries_api.py` verifies route registration, OpenAPI response models, FastAPI `HTTPException` handling, and Pydantic serialization in-process).
2. `TEST_POSTGRES_URL` integration tests in `test_cumulative_queries.py` and `test_telemetry_queries.py` were skipped in this environment (`0` SQLite failures; Water `KL` tests executed cleanly against SQLite).
3. Frontend normalizers (`telemetry.js`), hooks (`usePlantTelemetry.js`, `useCumulativeEnergy.js`), `DashboardPage.jsx`, and `WaterPage.jsx` remain at Stage W1B/W1C (pending approval after W1A review).
