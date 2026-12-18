# Utility Management Dashboard Backend

This FastAPI service provides welcome and health routes, centralized
application settings, configurable CORS, application logging, and a versioned
`/api/v1` router. Electricity readings are stored in PostgreSQL using SQLAlchemy
2.x and Psycopg 3. Database configuration is optional while developing; the
application starts without a configured database, but database-backed
endpoints return a service-unavailable error until it is configured.

## Python environment setup on Windows

The backend is developed with Python 3.14 or a compatible supported Python
3 release. Create an isolated virtual environment in the backend directory:

```powershell
cd backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run the API

From the `backend` directory:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive Swagger
documentation is at `http://127.0.0.1:8000/docs`.

Test the health endpoint in a second PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

The response is `{"status":"healthy"}`. The root route at
`http://127.0.0.1:8000/` returns a welcome message.

Versioned routes are registered under `http://127.0.0.1:8000/api/v1`, including:

- `GET /api/v1/health`
- `GET /api/v1/readiness`
- `GET /api/v1/electricity/readings`
- `POST /api/v1/electricity/readings`
- `GET /api/v1/electricity/measurements`
- `POST /api/v1/electricity/measurements`
- `GET /api/v1/electricity/meters`
- `GET /api/v1/electricity/meters/{meter_id}/latest`

The readiness endpoint reports whether the database is unconfigured, ready, or
unavailable. The readings endpoints read and write database records; they do
not return hardcoded or mock readings.

## Environment configuration

Copy [`.env.example`](.env.example) to `.env` for local overrides:

```powershell
Copy-Item .env.example .env
```

Settings are loaded from environment variables first and then from `backend/.env`.
The supported settings are:

- `APP_NAME`
- `APP_VERSION`
- `ENVIRONMENT` (`development`, `testing`, or `production`)
- `CORS_ORIGINS` as a comma-separated origin list
- `DATABASE_URL` as a SQLAlchemy Psycopg URL, for example
  `postgresql+psycopg://utility_app:YOUR_PASSWORD@localhost:5432/utility_dashboard`

Set a real password only in your local, untracked `.env` or environment. Never
place real credentials in `.env.example` or commit `.env`. The database URL
must use the `postgresql+psycopg` driver.

## Database migrations

Tables are managed only through Alembic; the application does not create them
at startup. After configuring `DATABASE_URL` in `.env`, run commands from the
`backend` directory:

```powershell
.\.venv\Scripts\alembic.exe -c alembic.ini upgrade head
```

To roll back the latest migration:

```powershell
.\.venv\Scripts\alembic.exe -c alembic.ini downgrade -1
```

To generate a migration after changing ORM models:

```powershell
.\.venv\Scripts\alembic.exe -c alembic.ini revision --autogenerate -m "describe the change"
```

Review generated migrations before applying them. Migration commands connect to
the database selected by `DATABASE_URL`; tests do not use that URL.

## Industrial electricity measurements

Each `electricity_measurements` row represents one parameter at one timestamp.
`scope` is required and is one of `plant`, `equipment`, or `meter`. Plant scope
cannot include equipment or meter identifiers; equipment scope cannot include a
meter identifier. Identifiers remain nullable while master data or mappings are
unconfirmed. In particular, `scope="meter"` with a null `meter_id` means the
measurement is meter-scoped but its meter mapping is unresolved; `scope="plant"`
identifies an explicitly plant-level measurement.

Quality statuses are retained as reported: `valid` means accepted by applicable
checks but does not certify physical accuracy; `stale` means it exceeds a
freshness criterion (no threshold is defined here); `missing` means the value
is unavailable; `invalid` means it fails applicable validation; and `offline`
means the source or meter is unavailable. The project has not defined the exact
relationship between any status and nullable `value`, so no such combination is
enforced. A null value is never replaced with zero.

PostgreSQL stores the timestamp fields as timezone-aware values. SQLite does
not preserve timezone offsets when reading `DateTime(timezone=True)` columns,
so the `ElectricityMeasurementResponse` schema keeps validation strict while
the API endpoint restores UTC (`Z`) on records read from SQLite. Production
timestamp round-tripping must still be verified against PostgreSQL.

### Measurement API

`POST /api/v1/electricity/measurements` creates one parameter measurement and
returns the stored record with HTTP 201. `GET /api/v1/electricity/measurements`
returns a paginated response envelope containing matching records ordered by
measurement timestamp descending, then ID descending.

The GET endpoint accepts these optional query parameters:

- `plant_id`, `equipment_id`, `meter_id`
- `parameter`, `quality_status`, `scope`
- `start_time`, `end_time` as timezone-aware ISO 8601 timestamps (inclusive)
- `limit` (default 100, range 1–500) and `offset` (default 0, minimum 0)

Filters are combined with AND. `start_time` must not follow `end_time`. Naive
timestamps and invalid pagination values return HTTP 422. No matches return an
empty `items` list with `total: 0` and `has_more: false`.

The following IDs and measurement are illustrative only; they are not actual
plant data.

Example POST request:

```json
{
  "plant_id": "EXAMPLE-PLANT",
  "equipment_id": "EXAMPLE-EQUIPMENT",
  "meter_id": "EXAMPLE-METER",
  "scope": "meter",
  "parameter": "active_power",
  "value": "75.5000",
  "unit": "kW",
  "timestamp": "2026-12-14T08:30:00+00:00",
  "quality_status": "valid",
  "last_communication_at": "2026-12-14T08:29:00+00:00",
  "source": "illustrative source"
}
```

Example GET request:

```text
GET /api/v1/electricity/measurements?plant_id=EXAMPLE-PLANT&quality_status=valid&start_time=2026-12-14T08%3A00%3A00%2B00%3A00&end_time=2026-12-14T09%3A00%3A00%2B00%3A00&limit=50&offset=0
```

Example POST response (illustrative only; the ID is generated by the database):

```json
{
  "id": 1,
  "plant_id": "EXAMPLE-PLANT",
  "equipment_id": "EXAMPLE-EQUIPMENT",
  "meter_id": "EXAMPLE-METER",
  "scope": "meter",
  "parameter": "active_power",
  "value": "75.50000000",
  "unit": "kW",
  "timestamp": "2026-12-14T08:30:00Z",
  "quality_status": "valid",
  "last_communication_at": "2026-12-14T08:29:00Z",
  "source": "illustrative source",
  "created_at": "2026-12-14T08:30:01Z"
}
```

Example GET response (illustrative only):

```json
{
  "items": [
    {
      "id": 1,
      "plant_id": "EXAMPLE-PLANT",
      "equipment_id": "EXAMPLE-EQUIPMENT",
      "meter_id": "EXAMPLE-METER",
      "scope": "meter",
      "parameter": "active_power",
      "value": "75.50000000",
      "unit": "kW",
      "timestamp": "2026-12-14T08:30:00Z",
      "quality_status": "valid",
      "last_communication_at": "2026-12-14T08:29:00Z",
      "source": "illustrative source",
      "created_at": "2026-12-14T08:30:01Z"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0,
  "has_more": false
}
```

The API rejects unknown fields, unsupported scopes or quality statuses,
scope/identifier conflicts, non-finite numeric values, and timestamps without a
timezone. `value` is required but may explicitly be `null`; it is never
defaulted to zero. Units and quality statuses are retained without conversion
or automatic reinterpretation. Incoming timestamps are canonicalized to UTC
without changing their instant; SQLite responses are restored as UTC because
SQLite drops timezone offsets when reading timezone-aware columns.

## CORS configuration

The API allows `http://localhost:5173` by default. Override it with a
comma-separated environment variable or `.env` value:

```powershell
$env:CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
```

## Package layout

- `app/main.py` creates the FastAPI application, restricted CORS middleware,
  lifecycle logging, and backward-compatible routes.
- `app/core/` contains centralized settings and logging.
- `app/api/v1/` contains versioned API routers.
- `app/database/` contains the SQLAlchemy base, engine, and session dependency.
- `app/models/` and `app/schemas/` contain the legacy electricity reading and
  industrial electricity measurement models and Pydantic types.
- `alembic/` contains the migration environment and version history.
- `tests/` contains backend tests using an isolated in-memory SQLite database.
- `app/services/` remains available for future domain services.
- `requirements.txt` lists runtime and test dependencies.
- `.env.example` documents environment configuration without containing
  secrets.

## Security & Deployment Blockers

> **DEPLOYMENT BLOCKER — AUTHENTICATION & AUTHORIZATION REQUIRED:**
> Neither authentication nor role-based access control (RBAC) is currently
> implemented on any API endpoint (including legacy electricity endpoints and
> Phase 1 master-data/meter-registry endpoints). Do **not** expose this
> application to plant networks, OT/IT bridge interfaces, or corporate networks
> until authentication and authorization are implemented and verified.

## Known Technical Risks (Future Hardening)

- **Bounded-window mapping overlap concurrency:** Active open-ended mappings
  (`effective_to IS NULL`) are enforced atomically at the database level via the
  partial unique index `uq_mpm_active_open_end`. Overlapping bounded time windows
  (`effective_from`/`effective_to`) are currently validated in the service layer
  without row-level locking; future hardening should serialize updates against
  the parent `meter_parameters` row (`SELECT ... FOR UPDATE`) or add a
  PostgreSQL `EXCLUDE USING gist` range constraint before high-concurrency admin
  usage.
