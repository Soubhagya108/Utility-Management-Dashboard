import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.electricity_meter import (
    ElectricityMeterDiscoveryResponse,
    ElectricityMeterFilters,
    ElectricityMeterLatestFilters,
    ElectricityMeterLatestResponse,
)
from app.services.electricity_meters import (
    discover_electricity_meters,
    get_latest_meter_readings,
)


logger = logging.getLogger("app.api.electricity_meters")
router = APIRouter(prefix="/electricity/meters", tags=["electricity"])


@router.get(
    "",
    response_model=ElectricityMeterDiscoveryResponse,
)
def list_electricity_meters(
    filters: Annotated[ElectricityMeterFilters, Query()],
    db: Session = Depends(get_db),
) -> ElectricityMeterDiscoveryResponse:
    try:
        return discover_electricity_meters(db, plant_id=filters.plant_id)
    except SQLAlchemyError as exc:
        logger.error(
            "Electricity meter discovery query failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc


@router.get(
    "/{meter_id}/latest",
    response_model=ElectricityMeterLatestResponse,
)
def read_latest_electricity_meter_readings(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    filters: Annotated[ElectricityMeterLatestFilters, Query()],
    db: Session = Depends(get_db),
) -> ElectricityMeterLatestResponse:
    normalized_meter_id = meter_id.strip()
    if not normalized_meter_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="meter_id must not be blank.",
        )

    try:
        latest = get_latest_meter_readings(
            db,
            meter_id=normalized_meter_id,
            plant_id=filters.plant_id,
            equipment_id=filters.equipment_id,
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Electricity latest meter readings query failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc

    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No measurements found for the specified meter.",
        )

    return latest
