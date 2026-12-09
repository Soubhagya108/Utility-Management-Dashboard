import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


DEFAULT_CORS_ORIGINS = ["http://localhost:5173"]
cors_origins_setting = os.getenv("CORS_ORIGINS")
cors_origins = (
    [origin.strip() for origin in cors_origins_setting.split(",") if origin.strip()]
    if cors_origins_setting is not None
    else DEFAULT_CORS_ORIGINS
)

app = FastAPI(
    title="Utility Management Dashboard API",
    description=(
        "Initial API foundation for the Utility Management Dashboard. "
        "Database integration and utility data endpoints are not configured yet."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Welcome to the Utility Management Dashboard API"}


@app.get("/health")
def read_health() -> dict[str, str]:
    return {"status": "healthy"}
