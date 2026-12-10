import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_v1_router
from app.core.config import settings
from app.core.logging import configure_logging


configure_logging(settings.environment)
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    logger.info(
        "Starting %s v%s in %s environment",
        settings.app_name,
        settings.app_version,
        settings.environment,
    )
    yield
    logger.info("Stopping %s", settings.app_name)

app = FastAPI(
    title=settings.app_name,
    description=(
        "Initial API foundation for the Utility Management Dashboard. "
        "Database integration and utility data endpoints are not configured yet."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Welcome to the Utility Management Dashboard API"}


@app.get("/health")
def read_health() -> dict[str, str]:
    return {"status": "healthy"}
