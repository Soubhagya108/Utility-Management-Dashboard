# Utility Management Dashboard Backend

This is the initial FastAPI service foundation. It provides welcome and health
routes, centralized application settings, configurable CORS, application
logging, and a versioned `/api/v1` router. It does not connect to a database or
provide utility data endpoints.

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

The readiness endpoint currently reports `database: not_configured`; it does
not claim that PostgreSQL is installed or reachable.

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
- `DATABASE_URL` reserved for the future PostgreSQL integration

Never place real credentials in `.env.example` or commit `.env`. The database
setting is intentionally not used until database connectivity is implemented.

## CORS configuration

The API allows `http://localhost:5173` by default. Override it with a
comma-separated environment variable or `.env` value:

```powershell
$env:CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
```

## Package layout

- `app/main.py` creates the FastAPI application, CORS middleware, lifecycle
  logging, and backward-compatible routes.
- `app/core/` contains centralized settings and logging.
- `app/api/v1/` contains versioned API routers.
- `app/models/`, `app/schemas/`, `app/services/`, and
  `app/database/` are package boundaries reserved for future backend modules.
- `tests/` contains backend tests.
- `requirements.txt` lists runtime and test dependencies.
- `.env.example` documents environment configuration without containing
  secrets.
