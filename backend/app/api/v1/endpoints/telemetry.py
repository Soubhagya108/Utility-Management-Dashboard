"""Read-only telemetry evaluation endpoint exposing the unified orchestrator.

SECURITY NOTICE (DEPLOYMENT BLOCKER):
No authentication, authorization/RBAC, or per-client rate limiting is
implemented yet. Do NOT expose this endpoint to plant or corporate networks
until authentication and authorization are enforced.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.database.session import get_db
from app.schemas.telemetry_ingestion import TelemetryBatchRequest
from app.schemas.telemetry_orchestration import (
    TelemetryEvaluationApiRequest,
    TelemetryEvaluationApiResponse,
    TelemetryEvaluationProvenance,
)
from app.schemas.telemetry_query import (
    MultiMeterTelemetrySeriesResult,
    TelemetrySamplePoint,
    TelemetryTimeSeriesResult,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    MasterDataValidationError,
    http_exception_for_service_error,
    require_nonempty_path_id,
)
from app.services.telemetry_ingestion_pipeline import TelemetrySourceAdapter
from app.services.telemetry_orchestrator import (
    fetch_and_orchestrate_telemetry,
    orchestrate_telemetry_batch,
)
from app.services.telemetry_queries import (
    DEFAULT_TELEMETRY_QUERY_LIMIT,
    MAX_TELEMETRY_QUERY_LIMIT,
    get_latest_telemetry_reading,
    get_multi_meter_telemetry_series,
    get_telemetry_time_series,
)


router = APIRouter(prefix="/telemetry", tags=["telemetry"])

_NON_LIVE_PROVENANCE_NOTICE = (
    "This endpoint evaluates caller-supplied or synthetic observations against "
    "registered database master data without persisting telemetry. It does not "
    "acquire or verify live plant telemetry from InfluxDB."
)


class TelemetryEvaluationProviderHook(Protocol):
    """Internal-only acquisition hook for controlled provider-layer integrations."""

    def build_acquisitions(
        self,
        payload: TelemetryEvaluationApiRequest,
    ) -> Sequence[tuple[TelemetrySourceAdapter, TelemetryBatchRequest]]:
        """Build bounded adapter requests for an internal acquisition layer."""
        ...


def get_telemetry_provider_hook() -> TelemetryEvaluationProviderHook | None:
    """Return None until an authenticated internal telemetry adapter is configured."""
    return None


def _validate_api_bounds(
    payload: TelemetryEvaluationApiRequest,
    *,
    config: Settings,
) -> None:
    """Enforce configurable, conservative synchronous HTTP API bounds."""
    evaluation = payload.evaluation
    max_span = timedelta(days=config.telemetry_api_max_span_days)

    if (evaluation.end_time_utc - evaluation.start_time_utc) > max_span:
        raise MasterDataValidationError(
            f"Evaluation time range exceeds API limit of "
            f"{config.telemetry_api_max_span_days} days."
        )

    if len(payload.raw_records) > config.telemetry_api_max_raw_records:
        raise MasterDataValidationError(
            f"raw_records count ({len(payload.raw_records)}) exceeds API limit of "
            f"{config.telemetry_api_max_raw_records}."
        )

    if len(evaluation.meter_ids) > config.telemetry_api_max_meter_ids:
        raise MasterDataValidationError(
            f"meter_ids count ({len(evaluation.meter_ids)}) exceeds API limit of "
            f"{config.telemetry_api_max_meter_ids}."
        )

    if (
        len(evaluation.target_meter_parameter_ids)
        > config.telemetry_api_max_parameter_ids
    ):
        raise MasterDataValidationError(
            f"target_meter_parameter_ids count "
            f"({len(evaluation.target_meter_parameter_ids)}) exceeds API limit of "
            f"{config.telemetry_api_max_parameter_ids}."
        )

    if len(evaluation.parameter_codes) > config.telemetry_api_max_parameter_ids:
        raise MasterDataValidationError(
            f"parameter_codes count ({len(evaluation.parameter_codes)}) exceeds API "
            f"limit of {config.telemetry_api_max_parameter_ids}."
        )

    if (
        len(evaluation.prior_cumulative_baselines)
        > config.telemetry_api_max_parameter_ids
    ):
        raise MasterDataValidationError(
            f"prior_cumulative_baselines count "
            f"({len(evaluation.prior_cumulative_baselines)}) exceeds API limit of "
            f"{config.telemetry_api_max_parameter_ids}."
        )

    if (
        len(evaluation.aggregation_windows)
        > config.telemetry_api_max_aggregation_windows
    ):
        raise MasterDataValidationError(
            f"aggregation_windows count ({len(evaluation.aggregation_windows)}) "
            f"exceeds API limit of {config.telemetry_api_max_aggregation_windows}."
        )

    for window in evaluation.aggregation_windows:
        if (window.end_time_utc - window.start_time_utc) > max_span:
            raise MasterDataValidationError(
                f"Aggregation window exceeds API limit of "
                f"{config.telemetry_api_max_span_days} days."
            )

    if (
        len(evaluation.instant_timestamps_utc)
        > config.telemetry_api_max_instant_timestamps
    ):
        raise MasterDataValidationError(
            f"instant_timestamps_utc count ({len(evaluation.instant_timestamps_utc)}) "
            f"exceeds API limit of {config.telemetry_api_max_instant_timestamps}."
        )


@router.post(
    "/evaluate",
    response_model=TelemetryEvaluationApiResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate telemetry batch (read-only preview/diagnostic endpoint)",
    description=(
        "Evaluates telemetry normalization, freshness, cumulative consumption, and "
        "hierarchy aggregation against registered database master data without "
        "persisting telemetry or modifying master data. Not for network exposure "
        "until authentication and authorization are implemented."
    ),
)
def evaluate_telemetry_endpoint(
    payload: TelemetryEvaluationApiRequest,
    db: Session = Depends(get_db),
    provider_hook: TelemetryEvaluationProviderHook | None = Depends(
        get_telemetry_provider_hook
    ),
) -> TelemetryEvaluationApiResponse:
    """Execute read-only telemetry orchestration and return provenance metadata."""
    try:
        _validate_api_bounds(payload, config=settings)
        if provider_hook is not None and not payload.raw_records:
            acquisitions = provider_hook.build_acquisitions(payload)
            result = fetch_and_orchestrate_telemetry(
                db,
                request=payload.evaluation,
                acquisitions=acquisitions,
            )
        else:
            result = orchestrate_telemetry_batch(
                db,
                request=payload.evaluation,
                raw_records=payload.raw_records,
            )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc

    provenance = TelemetryEvaluationProvenance(
        data_origin=payload.submission_origin,
        is_live_plant_telemetry=False,
        persisted_to_database=False,
        master_data_source="database_registry",
        notice=_NON_LIVE_PROVENANCE_NOTICE,
    )
    return TelemetryEvaluationApiResponse(
        provenance=provenance,
        result=result,
    )


@router.get(
    "/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/latest",
    response_model=TelemetrySamplePoint,
    summary="Get latest canonical telemetry reading",
    description=(
        "Return the latest official-KPI-eligible canonical normalized telemetry "
        "reading from PostgreSQL for a registered plant, meter, and parameter. "
        "Negative values are preserved without transformation; missing data "
        "returns HTTP 404 rather than substituting zero."
    ),
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Plant, meter, meter parameter, or eligible latest reading not found."
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid identifier or meter-plant mismatch."
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Database unavailable."
        },
    },
)
def read_latest_telemetry_reading(
    plant_id: Annotated[str, Path(min_length=1, description="Registered plant identifier.")],
    meter_id: Annotated[str, Path(min_length=1, description="Registered meter identifier.")],
    parameter_code: Annotated[
        str,
        Path(min_length=1, description="Canonical measurement parameter code."),
    ],
    db: Session = Depends(get_db),
) -> TelemetrySamplePoint:
    try:
        clean_plant_id = require_nonempty_path_id(plant_id, "plant_id")
        clean_meter_id = require_nonempty_path_id(meter_id, "meter_id")
        clean_parameter_code = require_nonempty_path_id(parameter_code, "parameter_code")
        sample = get_latest_telemetry_reading(
            db,
            plant_id=clean_plant_id,
            meter_id=clean_meter_id,
            parameter_code=clean_parameter_code,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc

    if sample is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No eligible telemetry reading found for plant '{clean_plant_id}', "
                f"meter '{clean_meter_id}', parameter '{clean_parameter_code}'."
            ),
        )
    return sample


@router.get(
    "/plants/{plant_id}/meters/{meter_id}/parameters/{parameter_code}/series",
    response_model=TelemetryTimeSeriesResult,
    summary="Get historical canonical telemetry time series",
    description=(
        "Return chronologically ordered official-KPI-eligible canonical normalized "
        "telemetry readings from PostgreSQL for one meter and parameter over the "
        "half-open UTC interval [start_time_utc, end_time_utc)."
    ),
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Plant, meter, or meter parameter not found."
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid identifier, timestamp bounds, limit, or meter-plant mismatch."
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Database unavailable."
        },
    },
)
def read_telemetry_time_series(
    plant_id: Annotated[str, Path(min_length=1, description="Registered plant identifier.")],
    meter_id: Annotated[str, Path(min_length=1, description="Registered meter identifier.")],
    parameter_code: Annotated[
        str,
        Path(min_length=1, description="Canonical measurement parameter code."),
    ],
    start_time_utc: Annotated[
        datetime,
        Query(description="Inclusive UTC start timestamp (timezone-aware ISO-8601)."),
    ],
    end_time_utc: Annotated[
        datetime,
        Query(description="Exclusive UTC end timestamp (timezone-aware ISO-8601)."),
    ],
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_TELEMETRY_QUERY_LIMIT,
            description=(
                f"Maximum number of samples to return (1-{MAX_TELEMETRY_QUERY_LIMIT})."
            ),
        ),
    ] = DEFAULT_TELEMETRY_QUERY_LIMIT,
    db: Session = Depends(get_db),
) -> TelemetryTimeSeriesResult:
    try:
        clean_plant_id = require_nonempty_path_id(plant_id, "plant_id")
        clean_meter_id = require_nonempty_path_id(meter_id, "meter_id")
        clean_parameter_code = require_nonempty_path_id(parameter_code, "parameter_code")
        return get_telemetry_time_series(
            db,
            plant_id=clean_plant_id,
            meter_id=clean_meter_id,
            parameter_code=clean_parameter_code,
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            limit=limit,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc


@router.get(
    "/plants/{plant_id}/parameters/{parameter_code}/series",
    response_model=MultiMeterTelemetrySeriesResult,
    summary="Get multi-meter canonical telemetry time series",
    description=(
        "Return chronologically ordered official-KPI-eligible canonical normalized "
        "telemetry readings from PostgreSQL grouped per meter for a plant and "
        "parameter over [start_time_utc, end_time_utc)."
    ),
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Plant, measurement parameter, or requested meter not found."
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid identifier, timestamp bounds, meter_ids, or limit."
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Database unavailable."
        },
    },
)
def read_multi_meter_telemetry_series(
    plant_id: Annotated[str, Path(min_length=1, description="Registered plant identifier.")],
    parameter_code: Annotated[
        str,
        Path(min_length=1, description="Canonical measurement parameter code."),
    ],
    start_time_utc: Annotated[
        datetime,
        Query(description="Inclusive UTC start timestamp (timezone-aware ISO-8601)."),
    ],
    end_time_utc: Annotated[
        datetime,
        Query(description="Exclusive UTC end timestamp (timezone-aware ISO-8601)."),
    ],
    meter_ids: Annotated[
        list[str] | None,
        Query(
            description=(
                "Optional repeated meter_id filters (e.g. ?meter_ids=2&meter_ids=4). "
                "Omit to query all active meters in the plant configured for the parameter."
            )
        ),
    ] = None,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_TELEMETRY_QUERY_LIMIT,
            description=(
                f"Maximum total samples across selected meters (1-{MAX_TELEMETRY_QUERY_LIMIT})."
            ),
        ),
    ] = DEFAULT_TELEMETRY_QUERY_LIMIT,
    db: Session = Depends(get_db),
) -> MultiMeterTelemetrySeriesResult:
    try:
        clean_plant_id = require_nonempty_path_id(plant_id, "plant_id")
        clean_parameter_code = require_nonempty_path_id(parameter_code, "parameter_code")
        return get_multi_meter_telemetry_series(
            db,
            plant_id=clean_plant_id,
            parameter_code=clean_parameter_code,
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            meter_ids=meter_ids,
            limit=limit,
        )
    except MasterDataServiceError as exc:
        raise http_exception_for_service_error(exc) from exc
