"""Read-only telemetry evaluation endpoint exposing the unified orchestrator.

SECURITY NOTICE (DEPLOYMENT BLOCKER):
No authentication, authorization/RBAC, or per-client rate limiting is
implemented yet. Do NOT expose this endpoint to plant or corporate networks
until authentication and authorization are enforced.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Protocol

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.database.session import get_db
from app.schemas.telemetry_ingestion import TelemetryBatchRequest
from app.schemas.telemetry_orchestration import (
    TelemetryEvaluationApiRequest,
    TelemetryEvaluationApiResponse,
    TelemetryEvaluationProvenance,
)
from app.services.master_data_common import (
    MasterDataServiceError,
    MasterDataValidationError,
    http_exception_for_service_error,
)
from app.services.telemetry_ingestion_pipeline import TelemetrySourceAdapter
from app.services.telemetry_orchestrator import (
    fetch_and_orchestrate_telemetry,
    orchestrate_telemetry_batch,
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
