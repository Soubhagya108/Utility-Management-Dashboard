import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.electricity_reading import ElectricityReading
from app.schemas.electricity_reading import (
    ElectricityReadingCreate,
    ElectricityReadingResponse,
)


logger = logging.getLogger("app.api.electricity")
router = APIRouter(prefix="/electricity/readings", tags=["electricity"])


@router.get("", response_model=list[ElectricityReadingResponse])
def list_electricity_readings(
    db: Session = Depends(get_db),
) -> list[ElectricityReading]:
    try:
        statement = select(ElectricityReading).order_by(
            ElectricityReading.created_at.desc(),
            ElectricityReading.id.desc(),
        )
        return list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        logger.error("Electricity readings query failed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc


@router.post(
    "",
    response_model=ElectricityReadingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_electricity_reading(
    reading: ElectricityReadingCreate,
    db: Session = Depends(get_db),
) -> ElectricityReading:
    new_reading = ElectricityReading(**reading.model_dump())
    db.add(new_reading)

    try:
        db.commit()
        db.refresh(new_reading)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Electricity reading insert failed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is unavailable.",
        ) from exc

    return new_reading
