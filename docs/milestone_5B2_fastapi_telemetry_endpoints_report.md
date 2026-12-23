# Milestone 5B2 — FastAPI Database-Backed Telemetry Endpoints Report

## 1. Objective & Scope
Expose the Milestone 5B1 database-backed telemetry query service (`backend/app/services/telemetry_queries.py` and `backend/app/schemas/telemetry_query.py`) through read-only, OpenAPI-documented FastAPI `GET` endpoints under `/api/v1/telemetry/...`, without duplicating query logic, altering legacy `/api/v1/electricity/*` routes, modifying database schemas/migrations, writing to `utility_dashboard_test`, or starting frontend integration.

---

## 2. Implemented Endpoints
Added three read-only endpoints to `backend/app/api/v1/endpoints/telemetry.py` (mounted under `/api/v1/telemetry` in `backend/app/api/v1/router.py`):

1. **`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest`** (`read_latest_telemetry_reading`)
   - Response model: `TelemetrySamplePoint` (`200 OK`)
   - Delegates directly to `get_latest_telemetry_reading(db, plant_id=..., meter_id=..., parameter_code=...)`.
   - Raises HTTP `404` when `sample is None` (no eligible canonical telemetry reading exists; never substitutes zero).

2. **`GET /api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series`** (`read_telemetry_time_series`)
   - Query parameters:
     - `start_time_utc: datetime` (timezone-aware ISO-8601, inclusive)
     - `end_time_utc: datetime` (timezone-aware ISO-8601, exclusive)
     - `limit: int` (`ge=1`, `le=5000`, default `1000`)
   - Response model: `TelemetryTimeSeriesResult` (`200 OK`)
   - Delegates directly to `get_telemetry_time_series(db, plant_id=..., meter_id=..., parameter_code=..., start_time_utc=..., end_time_utc=..., limit=...)`.
   - Returns HTTP `200` with `points: []` and `returned_count: 0` when no readings exist in an otherwise valid plant/meter/parameter window.

3. **`GET /api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series`** (`read_multi_meter_telemetry_series`)
   - Query parameters:
     - `start_time_utc: datetime` (timezone-aware ISO-8601, inclusive)
     - `end_time_utc: datetime` (timezone-aware ISO-8601, exclusive)
     - `meter_ids: list[str] | None` (optional repeated query parameter, e.g., `?meter_ids=2&meter_ids=16`; omitted selects all active plant meters configured for the parameter)
     - `limit: int` (`ge=1`, `le=5000`, default `1000`)
   - Response model: `MultiMeterTelemetrySeriesResult` (`200 OK`)
   - Delegates directly to `get_multi_meter_telemetry_series(db, plant_id=..., parameter_code=..., start_time_utc=..., end_time_utc=..., meter_ids=..., limit=...)`.

### Shared Validation, Error Mapping, & Existing Route Preservation
- Path identifiers (`plant_id`, `meter_id`, `parameter_code`) are normalized via `require_nonempty_path_id(...)`.
- `MasterDataServiceError` exceptions raised by `require_nonempty_path_id` or `telemetry_queries` map through `http_exception_for_service_error(exc)`:
  - `MasterDataNotFoundError` → HTTP `404`
  - `MasterDataValidationError` → HTTP `422` (wrong-plant meter, naive/reversed/oversized timestamps, invalid `meter_ids`, invalid `limit`)
  - `MasterDataDatabaseError` → HTTP `503` (database unavailable, with `get_db` session cleanup in `finally`)
- Negative values (e.g., `-0.0329`) are preserved verbatim from PostgreSQL without transformation.
- `POST /api/v1/telemetry/evaluate`, `/api/v1/telemetry-sources`, and `/api/v1/electricity/*` routes remain intact.

---

## 3. OpenAPI & Route Verification
Verified via `app.openapi()` paths under `/api/v1/telemetry`:
- `/api/v1/telemetry-sources`: `['get', 'post']`
- `/api/v1/telemetry-sources/{source_id}`: `['get', 'patch']`
- `/api/v1/telemetry/evaluate`: `['post']`
- `/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest`: `['get']`
- `/api/v1/telemetry/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series`: `['get']`
- `/api/v1/telemetry/plants/{plant_id}/parameters/{parameter_code}/series`: `['get']`

---

## 4. Test Coverage & Verification Results
Created `backend/tests/test_telemetry_queries_api.py` covering HTTP API behavior (SQLite FK test engine), OpenAPI inspection, failure/cleanup paths, and an isolated end-to-end PostgreSQL `TestClient` integration test against `utility_dashboard_telemetry_test`.

Executed targeted pytest suite with `TEST_POSTGRES_URL` pointed to `utility_dashboard_telemetry_test`:
```powershell
cd backend; .\.venv\Scripts\python.exe -c "import os, sys, pytest; ..." # tests/test_telemetry_queries_api.py, tests/test_telemetry_queries.py, tests/test_telemetry_api.py
```
Result: **`18 passed, 0 failed, 0 skipped` (1 deprecation warning from FastAPI `TestClient`/`httpx`) in `2.84s`**:
- `tests/test_telemetry_queries_api.py`: `9 passed`
  - Latest reading with negative `-0.0329` preservation & metadata (`plant_name`, `meter_name`, `parameter_display_name`, `unit_code`, `unit_symbol`, `source_id`, `last_job_id`)
  - Single-meter time series chronological sorting, `superseded_override` support, `limit` / `has_more`
  - Multi-meter series with repeated `meter_ids` and omitted `meter_ids`
  - Empty window HTTP `200` (`points=[]`, `returned_count=0`, no zero-substitution)
  - Missing plant/meter/parameter/no-latest-reading HTTP `404`
  - Wrong-plant meter, whitespace identifier, naive/reversed/invalid/oversized timestamps, and invalid limits HTTP `422`
  - `SQLAlchemyError` -> HTTP `503` with verified `session.close()` cleanup
  - OpenAPI route & query parameter verification + legacy route preservation
  - Isolated PostgreSQL end-to-end `TestClient` verification on `utility_dashboard_telemetry_test` (with full reverse-FK cleanup)
- `tests/test_telemetry_queries.py`: `4 passed` (service unit + PostgreSQL integration tests)
- `tests/test_telemetry_api.py`: `5 passed` (existing `POST /api/v1/telemetry/evaluate` non-regression)

> **Environment Note (Windows Sandbox):** `starlette.testclient.TestClient` initializes `anyio` `BlockingPortal` (`asyncio.ProactorEventLoop._make_self_pipe` -> `socket._fallback_socketpair`), which blocks inside the restricted sandbox network boundary. Direct non-`TestClient` tests (e.g., `test_openapi_schema_includes_new_telemetry_get_routes_and_preserves_existing_routes`) run inside the sandbox, while `TestClient` and PostgreSQL socket tests execute outside the sandbox.

---

## 5. Database Safety & State Verification
Verified read-only PostgreSQL state after all test runs:
- **`utility_dashboard_test`** (untouched production-pilot dev database, Alembic revision `0006_telemetry_persistence`):
  - `engineering_units`: `29`
  - `measurement_parameters`: `24`
  - `plants`: `1`
  - `telemetry_sources`: `1`
  - `meters`: `4`
  - `meter_parameters`: `20`
  - `meter_parameter_mappings`: `20`
  - `telemetry_ingestion_jobs`: `1`
  - `telemetry_source_observations`: `470`
  - `normalized_telemetry_samples`: `470`
  - `cumulative_register_intervals`: `0`
  - `quarantined_telemetry_records`: `0`
- **`utility_dashboard_telemetry_test`** (isolated test database, Alembic revision `0006_telemetry_persistence`):
  - `0` rows remaining across all `12` queried master-data and telemetry tables.

---

## 6. Modified & Created Files (Milestone 5B2)
- Modified: `backend/app/api/v1/endpoints/telemetry.py`
- Created: `backend/tests/test_telemetry_queries_api.py`
- Created: `docs/milestone_5B2_fastapi_telemetry_endpoints_report.md`

No frontend files, ORM models, Alembic migrations, `telemetry_queries.py` service logic, `.env` configuration, or legacy `/api/v1/electricity/*` endpoints were modified.
