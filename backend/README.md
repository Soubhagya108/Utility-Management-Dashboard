# Utility Management Dashboard Backend

This is the initial FastAPI service foundation. It provides a welcome route, a
health check, and configurable CORS for the Vite development frontend. It does
not connect to a database or provide utility data endpoints.

## Set up on Windows

Open PowerShell in the `backend` directory and create a virtual environment:

```powershell
py -m venv .venv
```

Activate it and install the dependencies:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell prevents script activation, run the commands below with the
virtual environment's Python executable instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## Run the API

With the virtual environment activated:

```powershell
python -m uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive Swagger
documentation is at `http://127.0.0.1:8000/docs`.

Test the health endpoint in a second PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

The response is `{"status":"healthy"}`. The root route at
`http://127.0.0.1:8000/` returns a welcome message.

## CORS configuration

The API allows `http://localhost:5173` by default, Vite's standard local
development origin. Override it with a comma-separated environment variable
before starting the server:

```powershell
$env:CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
```

`.env.example` documents the setting; values are read from the process
environment and the example file is not loaded automatically.

## Package layout

- `app/main.py` creates the FastAPI application, CORS middleware, and initial
  routes.
- `app/api/`, `app/models/`, `app/schemas/`, `app/services/`, and
  `app/database/` are package boundaries reserved for future backend modules.
- `tests/` is reserved for backend tests.
- `requirements.txt` lists the initial runtime dependencies.
- `.env.example` documents environment configuration without containing
  secrets.
