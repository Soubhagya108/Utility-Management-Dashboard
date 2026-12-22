from fastapi import APIRouter

from app.api.v1.endpoints.areas import router as areas_router
from app.api.v1.endpoints.electricity import router as electricity_router
from app.api.v1.endpoints.electricity_measurements import (
    router as electricity_measurements_router,
)
from app.api.v1.endpoints.electricity_meters import (
    router as electricity_meters_router,
)
from app.api.v1.endpoints.equipment import router as equipment_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.meters import router as meters_router
from app.api.v1.endpoints.parameters import router as parameters_router
from app.api.v1.endpoints.plants import router as plants_router
from app.api.v1.endpoints.telemetry import router as telemetry_router
from app.api.v1.endpoints.telemetry_sources import router as telemetry_sources_router
from app.api.v1.endpoints.units import router as units_router


router = APIRouter()
router.include_router(health_router)
router.include_router(electricity_router)
router.include_router(electricity_measurements_router)
router.include_router(electricity_meters_router)
router.include_router(units_router)
router.include_router(parameters_router)
router.include_router(plants_router)
router.include_router(areas_router)
router.include_router(equipment_router)
router.include_router(telemetry_sources_router)
router.include_router(meters_router)
router.include_router(telemetry_router)
