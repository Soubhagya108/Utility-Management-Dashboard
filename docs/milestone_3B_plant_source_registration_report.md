# MILESTONE 3B — PLANT 2011 AND HISTORICAL TELEMETRY SOURCE REGISTRATION REPORT

- **Execution Date:** `2026-12-22`
- **Target Database:** `utility_dashboard_test` (`localhost:5432`, PostgreSQL `19.0`, `postgresql+psycopg`)
- **Alembic Revision:** `0005_meter_registry` (`VERIFIED`)
- **Scope:** Strictly limited to idempotent registration and verification of `Plant` (`2011`) and `TelemetrySource` (`SRC-PLANT2011-INFLUX-HIST`) using existing Pydantic schemas and master-data service functions (`create_plant`, `create_telemetry_source`).

---

## 1. Preflight Findings (**VERIFIED**)

Inspected PostgreSQL `utility_dashboard_test` read-only prior to registration:

| Check Item | Verified Result |
|---|---|
| Target DB & Driver | `utility_dashboard_test` on `localhost:5432` (`postgresql+psycopg`, PostgreSQL `19.0`) |
| Alembic Revision | `0005_meter_registry` |
| Reference Catalogs | `engineering_units = 29`, `measurement_parameters = 24` |
| Existing `plants` | `0` rows |
| Existing `telemetry_sources` | `0` rows |
| Other Master-Data Tables | `areas = 0`, `equipment = 0`, `meters = 0`, `meter_parameters = 0`, `meter_parameter_mappings = 0` |
| Existing Legacy Tables | `electricity_measurements = 1`, `electricity_readings = 0` |

*Conflict Pre-Check:* Zero existing `plants` or `telemetry_sources` conflicted with `plant_id="2011"`, `plant_code="2011"`, `source_id="SRC-PLANT2011-INFLUX-HIST"`, or `source_name="Plant 2011 Historical InfluxDB Simulator"`.

---

## 2. Exact Records Registered (**VERIFIED**)

Both records were validated via `PlantCreate` ([plant.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/plant.py)) and `TelemetrySourceCreate` ([telemetry_source.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/schemas/telemetry_source.py)) and persisted through `create_plant()` ([plants.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/plants.py)) and `create_telemetry_source()` ([telemetry_sources.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/services/telemetry_sources.py)).

### A. Plant Record (`plants`)
| Column | Registered Value |
|---|---|
| `plant_id` | `'2011'` |
| `plant_code` | `'2011'` *(available & unique)* |
| `plant_name` | `'Plant 2011'` |
| `timezone` | `'Asia/Kolkata'` |
| `location` | `None` (`NULL`) |
| `is_active` | `True` |
| `created_at` / `updated_at` | `2026-12-22 15:19:35.355452+05:30` |

### B. Telemetry Source Record (`telemetry_sources`)
| Column | Registered Value |
|---|---|
| `source_id` | `'SRC-PLANT2011-INFLUX-HIST'` |
| `source_name` | `'Plant 2011 Historical InfluxDB Simulator'` |
| `source_type` | `'manual'` |
| `influx_bucket` | `'NMPL_COMPLEX_EMS'` *(accepted cleanly by `TelemetrySourceCreate` and `telemetry_sources` check constraints)* |
| `influx_org` | `None` (`NULL`) |
| `default_timezone` | `'UTC'` |
| `connection_profile_key` | `None` (`NULL`) |
| `is_active` | `True` |
| `notes` | `'Historical hourly-last export from InfluxDB bucket NMPL_COMPLEX_EMS, measurement ENERGY_DATA/2011. Data is replayed through the existing provider-independent telemetry adapter contract. This is not a live InfluxDB connection.'` |
| `created_at` / `updated_at` | `2026-12-22 15:19:35.370803+05:30` |

---

## 3. Database & Constraint Verification (**VERIFIED**)

- Direct SQLAlchemy read-back via `Session.get(Plant, '2011')` and `Session.get(TelemetrySource, 'SRC-PLANT2011-INFLUX-HIST')` matched every field above identically.
- PostgreSQL inspector verified active key & uniqueness enforcement:
  - `plants`: PK `['plant_id']`, Unique `[['plant_code']]`
  - `telemetry_sources`: PK `['source_id']`, Unique `[['source_name']]`
- **Plant-to-Source Schema Relationship Check:** The `telemetry_sources` table ([telemetry_source.py](file:///c:/Users/soubhagya.vashistha/Documents/PROJECTS/Utility%20Management%20Dashboard/backend/app/models/telemetry_source.py)) intentionally has **no `plant_id` foreign-key column**. Logical sources can serve one or multiple plants; association between Plant `2011` and `SRC-PLANT2011-INFLUX-HIST` occurs through `Meter` (`plant_id`) -> `MeterParameter` (`meter_id`) -> `MeterParameterMapping` (`source_id`) when authorized in subsequent milestones. No custom relationship was invented.

---

## 4. API Verification (**VERIFIED**)

Executed `GET` requests via FastAPI `TestClient(app)` against live PostgreSQL `utility_dashboard_test`:

| Endpoint | HTTP Status | Verified Response Summary |
|---|---|---|
| `GET /api/v1/plants` | `200` | `total = 1`, `items[0].plant_id == '2011'`, `plant_code == '2011'`, `timezone == 'Asia/Kolkata'`, `location == None` |
| `GET /api/v1/plants/2011` | `200` | Exact matching `PlantResponse` for `'2011'` |
| `GET /api/v1/telemetry-sources` | `200` | `total = 1`, `items[0].source_id == 'SRC-PLANT2011-INFLUX-HIST'`, `source_type == 'manual'`, `influx_bucket == 'NMPL_COMPLEX_EMS'` |
| `GET /api/v1/telemetry-sources/SRC-PLANT2011-INFLUX-HIST` | `200` | Exact matching `TelemetrySourceResponse` for `'SRC-PLANT2011-INFLUX-HIST'` |

*(Note: `GET /api/v1/telemetry-sources` returned `total = 1`, `items = [ ... ]`, `limit = 100`, `offset = 0`, `has_more = False` matching `TelemetrySourceListResponse`.)*

---

## 5. Idempotency Results (**VERIFIED**)

Executed the scratch registration runner twice sequentially against `utility_dashboard_test`:

1. **Run 1:**
   - `plant=2011:registered`
   - `source=SRC-PLANT2011-INFLUX-HIST:registered`
2. **Run 2:**
   - `plant=2011:already_registered`
   - `source=SRC-PLANT2011-INFLUX-HIST:already_registered`

Zero duplicate rows were created and zero existing fields were overwritten.

---

## 6. Errors, Warnings or Schema Limitations

- **No errors encountered** during preflight, registration, idempotency verification, SQL inspection, or `GET` API checks.
- **Minor Test Warning:** `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` during `TestClient(app)` verification.
- **Observed Schema Notes:**
  1. `telemetry_sources` has no direct `plant_id` foreign key (links via `meters` -> `meter_parameters` -> `meter_parameter_mappings`).
  2. `source_type = 'manual'` preserves `influx_bucket = 'NMPL_COMPLEX_EMS'` and detailed notes cleanly without fabricating `influx_org` (`NULL`).

---

## 7. Final Database State (**VERIFIED**)

| Table | Before Milestone 3B | After Milestone 3B | Notes |
|---|---:|---:|---|
| `alembic_version` | `1` | `1` | `0005_meter_registry` |
| `engineering_units` | `29` | `29` | Unchanged |
| `measurement_parameters` | `24` | `24` | Unchanged |
| `plants` | `0` | **`1`** | Registered `2011` |
| `telemetry_sources` | `0` | **`1`** | Registered `SRC-PLANT2011-INFLUX-HIST` |
| `areas` | `0` | `0` | Unchanged |
| `equipment` | `0` | `0` | Unchanged |
| `meters` | `0` | `0` | Unchanged |
| `meter_equipment_links` | `0` | `0` | Unchanged |
| `meter_parameters` | `0` | `0` | Unchanged |
| `meter_parameter_mappings` | `0` | `0` | Unchanged |
| `electricity_measurements` | `1` | `1` | Unchanged |
| `electricity_readings` | `0` | `0` | Unchanged |

---

## 8. Out-of-Scope Compliance Confirmation

- **Meters / meter parameters / mappings:** None registered (`0` rows).
- **CSV replay / ingestion:** Not executed.
- **Alembic migrations / backend / frontend code:** Zero files modified in `backend/app/`, `backend/alembic/`, or `frontend/`.
- **Authentication / networking:** Unchanged; backend remains local development-only.
- **Git state:** No commits or pushes performed (`docs/milestone_3B_plant_source_registration_report.md` created as requested deliverable only).
