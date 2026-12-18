from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.telemetry_source import (
    TelemetrySourceCreate,
    TelemetrySourceFilters,
    TelemetrySourceListResponse,
    TelemetrySourceResponse,
    TelemetrySourceUpdate,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)
from app.services.telemetry_sources import (
    create_telemetry_source,
    get_telemetry_source,
    list_telemetry_sources,
    update_telemetry_source,
)


router = APIRouter(prefix="/telemetry-sources", tags=["master-data"])


@router.post(
    "",
    response_model=TelemetrySourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_telemetry_source_record(
    payload: TelemetrySourceCreate,
    db: Session = Depends(get_db),
) -> TelemetrySourceResponse:
    try:
        return create_telemetry_source(db, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("", response_model=TelemetrySourceListResponse)
def list_telemetry_source_records(
    filters: Annotated[TelemetrySourceFilters, Query()],
    db: Session = Depends(get_db),
) -> TelemetrySourceListResponse:
    try:
        return list_telemetry_sources(db, filters)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get("/{source_id}", response_model=TelemetrySourceResponse)
def read_telemetry_source_record(
    source_id: Annotated[str, Path(min_length=1, max_length=100)],
    db: Session = Depends(get_db),
) -> TelemetrySourceResponse:
    normalized = require_nonempty_path_id(source_id, "source_id")
    try:
        return get_telemetry_source(db, normalized)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.patch("/{source_id}", response_model=TelemetrySourceResponse)
def patch_telemetry_source_record(
    source_id: Annotated[str, Path(min_length=1, max_length=100)],
    payload: TelemetrySourceUpdate,
    db: Session = Depends(get_db),
) -> TelemetrySourceResponse:
    normalized = require_nonempty_path_id(source_id, "source_id")
    try:
        return update_telemetry_source(db, normalized, payload)
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
