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
- `app/models/` and `app/schemas/` contain the electricity reading ORM model
  and Pydantic request/response types.
- `alembic/` contains the migration environment and version history.
- `tests/` contains backend tests using an isolated in-memory SQLite database.
- `app/services/` remains available for future domain services.
- `requirements.txt` lists runtime and test dependencies.
- `.env.example` documents environment configuration without containing
  secrets.
