from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.measurement_parameter import (
    MeasurementParameterCreate,
    MeasurementParameterFilters,
    MeasurementParameterListResponse,
    MeasurementParameterResponse,
    MeasurementParameterUpdate,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)
from app.services.measurement_parameters import (
    create_parameter,
    get_parameter,
    list_parameters,
    update_parameter,
)


router = APIRouter(prefix="/parameters", tags=["master-data"])


@router.post(
    "",
    response_model=MeasurementParameterResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_measurement_parameter(
    payload: MeasurementParameterCreate,
    db: Session = Depends(get_db),
) -> MeasurementParameterResponse:
    try:
        return create_parameter(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=MeasurementParameterListResponse)
def list_measurement_parameters(
    filters: Annotated[MeasurementParameterFilters, Query()],
    db: Session = Depends(get_db),
) -> MeasurementParameterListResponse:
    try:
        return list_parameters(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{parameter_code}", response_model=MeasurementParameterResponse)
def read_measurement_parameter(
    parameter_code: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> MeasurementParameterResponse:
    normalized = require_nonempty_path_id(parameter_code, "parameter_code")
    try:
        return get_parameter(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{parameter_code}", response_model=MeasurementParameterResponse)
def patch_measurement_parameter(
    parameter_code: Annotated[str, Path(min_length=1, max_length=100)],
    payload: MeasurementParameterUpdate,
    db: Session = Depends(get_db),
) -> MeasurementParameterResponse:
    normalized = require_nonempty_path_id(parameter_code, "parameter_code")
    try:
        return update_parameter(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
