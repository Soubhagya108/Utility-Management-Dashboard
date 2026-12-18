from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.meter import (
    MeterCreate,
    MeterDetailResponse,
    MeterEquipmentLinksUpdate,
    MeterFilters,
    MeterListResponse,
    MeterParameterCreate,
    MeterParameterDetailResponse,
    MeterParameterListResponse,
    MeterParameterMappingCreate,
    MeterParameterMappingListResponse,
    MeterParameterMappingResponse,
    MeterParameterMappingUpdate,
    MeterParameterUpdate,
    MeterUpdate,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)
from app.services.meters import (
    create_meter,
    create_meter_parameter,
    create_meter_parameter_mapping,
    get_meter,
    list_meter_parameter_mappings,
    list_meter_parameters,
    list_meters,
    replace_meter_equipment_links,
    update_meter,
    update_meter_parameter,
    update_meter_parameter_mapping,
)


router = APIRouter(prefix="/meters", tags=["master-data"])


@router.post(
    "",
    response_model=MeterDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_meter_record(
    payload: MeterCreate,
    db: Session = Depends(get_db),
) -> MeterDetailResponse:
    try:
        return create_meter(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=MeterListResponse)
def list_meter_records(
    filters: Annotated[MeterFilters, Query()],
    db: Session = Depends(get_db),
) -> MeterListResponse:
    try:
        return list_meters(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{meter_id}", response_model=MeterDetailResponse)
def read_meter_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> MeterDetailResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return get_meter(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{meter_id}", response_model=MeterDetailResponse)
def patch_meter_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: MeterUpdate,
    db: Session = Depends(get_db),
) -> MeterDetailResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return update_meter(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.put("/{meter_id}/equipment", response_model=MeterDetailResponse)
def put_meter_equipment_links(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: MeterEquipmentLinksUpdate,
    db: Session = Depends(get_db),
) -> MeterDetailResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return replace_meter_equipment_links(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.post(
    "/{meter_id}/parameters",
    response_model=MeterParameterDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_meter_parameter_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: MeterParameterCreate,
    db: Session = Depends(get_db),
) -> MeterParameterDetailResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return create_meter_parameter(db, meter_id=normalized, payload=payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{meter_id}/parameters", response_model=MeterParameterListResponse)
def list_meter_parameter_records(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    is_active: bool | None = None,
    db: Session = Depends(get_db),
) -> MeterParameterListResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return list_meter_parameters(db, meter_id=normalized, is_active=is_active)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch(
    "/{meter_id}/parameters/{meter_parameter_id}",
    response_model=MeterParameterDetailResponse,
)
def patch_meter_parameter_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    meter_parameter_id: Annotated[int, Path(ge=1)],
    payload: MeterParameterUpdate,
    db: Session = Depends(get_db),
) -> MeterParameterDetailResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return update_meter_parameter(
            db,
            meter_id=normalized,
            meter_parameter_id=meter_parameter_id,
            payload=payload,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.post(
    "/{meter_id}/parameters/{meter_parameter_id}/mappings",
    response_model=MeterParameterMappingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_meter_parameter_mapping_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    meter_parameter_id: Annotated[int, Path(ge=1)],
    payload: MeterParameterMappingCreate,
    db: Session = Depends(get_db),
) -> MeterParameterMappingResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return create_meter_parameter_mapping(
            db,
            meter_id=normalized,
            meter_parameter_id=meter_parameter_id,
            payload=payload,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get(
    "/{meter_id}/parameters/{meter_parameter_id}/mappings",
    response_model=MeterParameterMappingListResponse,
)
def list_meter_parameter_mapping_records(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    meter_parameter_id: Annotated[int, Path(ge=1)],
    is_active: bool | None = None,
    db: Session = Depends(get_db),
) -> MeterParameterMappingListResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return list_meter_parameter_mappings(
            db,
            meter_id=normalized,
            meter_parameter_id=meter_parameter_id,
            is_active=is_active,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch(
    "/{meter_id}/parameters/{meter_parameter_id}/mappings/{mapping_id}",
    response_model=MeterParameterMappingResponse,
)
def patch_meter_parameter_mapping_record(
    meter_id: Annotated[str, Path(min_length=1, max_length=100)],
    meter_parameter_id: Annotated[int, Path(ge=1)],
    mapping_id: Annotated[int, Path(ge=1)],
    payload: MeterParameterMappingUpdate,
    db: Session = Depends(get_db),
) -> MeterParameterMappingResponse:
    normalized = require_nonempty_path_id(meter_id, "meter_id")
    try:
        return update_meter_parameter_mapping(
            db,
            meter_id=normalized,
            meter_parameter_id=meter_parameter_id,
            mapping_id=mapping_id,
            payload=payload,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
