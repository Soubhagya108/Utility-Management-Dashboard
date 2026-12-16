from fastapi import APIRouter

from app.api.v1.endpoints.electricity import router as electricity_router
from app.api.v1.endpoints.electricity_measurements import (
    router as electricity_measurements_router,
)
from app.api.v1.endpoints.electricity_meters import (
    router as electricity_meters_router,
)
from app.api.v1.endpoints.health import router as health_router


router = APIRouter()
router.include_router(health_router)
router.include_router(electricity_router)
router.include_router(electricity_measurements_router)
router.include_router(electricity_meters_router)
