from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.area import AreaCreate, AreaFilters, AreaListResponse, AreaResponse
from app.schemas.plant import (
    PlantCreate,
    PlantFilters,
    PlantListResponse,
    PlantResponse,
    PlantUpdate,
)
from app.services.areas import create_area, list_plant_areas
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)
from app.services.plants import create_plant, get_plant, list_plants, update_plant


router = APIRouter(prefix="/plants", tags=["master-data"])


@router.post(
    "",
    response_model=PlantResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_plant_record(
    payload: PlantCreate,
    db: Session = Depends(get_db),
) -> PlantResponse:
    try:
        return create_plant(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=PlantListResponse)
def list_plant_records(
    filters: Annotated[PlantFilters, Query()],
    db: Session = Depends(get_db),
) -> PlantListResponse:
    try:
        return list_plants(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{plant_id}", response_model=PlantResponse)
def read_plant_record(
    plant_id: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> PlantResponse:
    normalized = require_nonempty_path_id(plant_id, "plant_id")
    try:
        return get_plant(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{plant_id}", response_model=PlantResponse)
def patch_plant_record(
    plant_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: PlantUpdate,
    db: Session = Depends(get_db),
) -> PlantResponse:
    normalized = require_nonempty_path_id(plant_id, "plant_id")
    try:
        return update_plant(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.post(
    "/{plant_id}/areas",
    response_model=AreaResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_plant_area_record(
    plant_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: AreaCreate,
    db: Session = Depends(get_db),
) -> AreaResponse:
    normalized_plant_id = require_nonempty_path_id(plant_id, "plant_id")
    try:
        return create_area(db, plant_id=normalized_plant_id, payload=payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{plant_id}/areas", response_model=AreaListResponse)
def list_plant_area_records(
    plant_id: Annotated[str, Path(min_length=1, max_length=100)],
    filters: Annotated[AreaFilters, Query()],
    db: Session = Depends(get_db),
) -> AreaListResponse:
    normalized_plant_id = require_nonempty_path_id(plant_id, "plant_id")
    try:
        return list_plant_areas(db, plant_id=normalized_plant_id, filters=filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
