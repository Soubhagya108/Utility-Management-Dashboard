from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.equipment import (
    EquipmentCreate,
    EquipmentFilters,
    EquipmentListResponse,
    EquipmentResponse,
    EquipmentUpdate,
)
from app.services.equipment import (
    create_equipment,
    get_equipment,
    list_equipment,
    update_equipment,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)


router = APIRouter(prefix="/equipment", tags=["master-data"])


@router.post(
    "",
    response_model=EquipmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_equipment_record(
    payload: EquipmentCreate,
    db: Session = Depends(get_db),
) -> EquipmentResponse:
    try:
        return create_equipment(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=EquipmentListResponse)
def list_equipment_records(
    filters: Annotated[EquipmentFilters, Query()],
    db: Session = Depends(get_db),
) -> EquipmentListResponse:
    try:
        return list_equipment(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{equipment_id}", response_model=EquipmentResponse)
def read_equipment_record(
    equipment_id: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> EquipmentResponse:
    normalized = require_nonempty_path_id(equipment_id, "equipment_id")
    try:
        return get_equipment(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{equipment_id}", response_model=EquipmentResponse)
def patch_equipment_record(
    equipment_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: EquipmentUpdate,
    db: Session = Depends(get_db),
) -> EquipmentResponse:
    normalized = require_nonempty_path_id(equipment_id, "equipment_id")
    try:
        return update_equipment(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
