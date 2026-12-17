from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.engineering_unit import (
    EngineeringUnitCreate,
    EngineeringUnitFilters,
    EngineeringUnitListResponse,
    EngineeringUnitResponse,
    EngineeringUnitUpdate,
)
from app.services.engineering_units import (
    create_unit,
    get_unit,
    list_units,
    update_unit,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)


router = APIRouter(prefix="/units", tags=["master-data"])


@router.post(
    "",
    response_model=EngineeringUnitResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_engineering_unit(
    payload: EngineeringUnitCreate,
    db: Session = Depends(get_db),
) -> EngineeringUnitResponse:
    try:
        return create_unit(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=EngineeringUnitListResponse)
def list_engineering_units(
    filters: Annotated[EngineeringUnitFilters, Query()],
    db: Session = Depends(get_db),
) -> EngineeringUnitListResponse:
    try:
        return list_units(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{unit_code}", response_model=EngineeringUnitResponse)
def read_engineering_unit(
    unit_code: Annotated[str, Path(min_length=1, max_length=32)],
    db: Session = Depends(get_db),
) -> EngineeringUnitResponse:
    normalized = require_nonempty_path_id(unit_code, "unit_code")
    try:
        return get_unit(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{unit_code}", response_model=EngineeringUnitResponse)
def patch_engineering_unit(
    unit_code: Annotated[str, Path(min_length=1, max_length=32)],
    payload: EngineeringUnitUpdate,
    db: Session = Depends(get_db),
) -> EngineeringUnitResponse:
    normalized = require_nonempty_path_id(unit_code, "unit_code")
    try:
        return update_unit(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
