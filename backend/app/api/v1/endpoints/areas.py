from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.area import AreaResponse, AreaUpdate
from app.services.areas import get_area, update_area
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)


router = APIRouter(prefix="/areas", tags=["master-data"])


@router.get("/{area_id}", response_model=AreaResponse)
def read_area_record(
    area_id: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> AreaResponse:
    normalized = require_nonempty_path_id(area_id, "area_id")
    try:
        return get_area(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{area_id}", response_model=AreaResponse)
def patch_area_record(
    area_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: AreaUpdate,
    db: Session = Depends(get_db),
) -> AreaResponse:
    normalized = require_nonempty_path_id(area_id, "area_id")
    try:
        return update_area(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
