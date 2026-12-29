"""Controlled W2C cumulative water volume interval derivation script.

Reuses ``app.services.cumulative_persistence.sync_cumulative_intervals_for_meter_parameters``
with explicit 15-minute cadence policy ``CumulativeDeltaPolicy(max_gap_seconds=900)``
for ONLY the six registered synthetic Water ``total_volume`` cumulative-register
parameters (``SIM-WTR-M01`` through ``SIM-WTR-M06``).

Never processes ``water_flow_rate`` or Plant 2011 meters.
Defaults strictly to ``--mode dry-run`` (zero database writes).
Persistence requires ``--mode persist --confirm DERIVE-SYNTHETIC-WATER-CUMULATIVE``.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import logging
import sys

from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.database.session import dispose_engine, get_database_url
from app.models.meter import Meter, MeterParameter
from app.models.plant import Plant
from app.models.telemetry_persistence import (
    CumulativeRegisterInterval,
    NormalizedTelemetrySample as NormalizedSampleModel,
)
from app.models.telemetry_source import TelemetrySource
from app.schemas.cumulative_consumption import (
    CumulativeDeltaPolicy,
    MultiMeterCumulativePersistenceResult,
)
from app.services.cumulative_persistence import (
    sync_cumulative_intervals_for_meter_parameters,
)


logger = logging.getLogger("scripts.derive_synthetic_water_cumulative_intervals")

EXPECTED_DB_NAME = "utility_dashboard_test"
EXPECTED_ALEMBIC_REVISION = "0006_telemetry_persistence"
EXPECTED_PLANT_ID = "SIM-PLANT-WATER-01"
EXPECTED_SOURCE_ID = "SRC-SYNTHETIC-WATER-SIM"
WATER_CUMULATIVE_PARAMETER_CODE = "total_volume"
WATER_FLOW_PARAMETER_CODE = "water_flow_rate"
WATER_CUMULATIVE_UNIT_CODE = "KL"
EXPECTED_CADENCE_SECONDS = 900
PLANT_2011_ID = "2011"
CONFIRMATION_TOKEN = "DERIVE-SYNTHETIC-WATER-CUMULATIVE"

APPROVED_WATER_METER_IDS: tuple[str, ...] = (
    "SIM-WTR-M01",
    "SIM-WTR-M02",
    "SIM-WTR-M03",
    "SIM-WTR-M04",
    "SIM-WTR-M05",
    "SIM-WTR-M06",
)

# Explicit 900-second (15-minute) gap threshold — never falls back to 3600s default.
WATER_CUMULATIVE_INTERVAL_POLICY = CumulativeDeltaPolicy(
    max_gap_seconds=EXPECTED_CADENCE_SECONDS
)


class WaterCumulativeDerivationPreflightError(RuntimeError):
    """Raised when preflight or isolation invariants block W2C execution."""


class WaterCumulativeDerivationSummary(BaseModel):
    """Machine-readable audit summary for W2C cumulative Water interval derivation."""

    model_config = ConfigDict(extra="forbid")

    mode: str
    persisted_to_database: bool
    database_name: str
    alembic_revision: str | None
    plant_id: str
    source_id: str
    parameter_code: str
    unit_code: str
    approved_meter_count: int
    total_volume_sample_count: int
    max_gap_seconds: int
    expected_interval_seconds: int
    water_intervals_total_before: int
    water_intervals_total_after: int
    flow_rate_intervals_after: int
    traceable_fk_intervals_after: int
    plant_2011_intervals_before: int
    plant_2011_intervals_after: int
    persistence_result: MultiMeterCumulativePersistenceResult
    warnings: list[str]


def _verify_preflight(
    db: Session,
    *,
    expected_db_name: str,
    require_postgres: bool,
) -> tuple[str, str | None, list[int], int]:
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    if require_postgres and dialect != "postgresql":
        raise WaterCumulativeDerivationPreflightError(
            f"Refusing execution on dialect '{dialect}'; PostgreSQL is required."
        )

    if dialect == "postgresql":
        db_name = str(db.execute(text("SELECT current_database()")).scalar_one())
        if db_name != expected_db_name:
            raise WaterCumulativeDerivationPreflightError(
                f"Refusing execution against database '{db_name}'; expected '{expected_db_name}'."
            )
        alembic_rev_raw = db.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
        alembic_rev = str(alembic_rev_raw) if alembic_rev_raw is not None else None
        if alembic_rev != EXPECTED_ALEMBIC_REVISION:
            raise WaterCumulativeDerivationPreflightError(
                f"Refusing execution at Alembic revision '{alembic_rev}'; "
                f"expected '{EXPECTED_ALEMBIC_REVISION}'."
            )
    else:
        db_name = "sqlite"
        alembic_rev = None

    plant = db.get(Plant, EXPECTED_PLANT_ID)
    if plant is None or not plant.is_active:
        raise WaterCumulativeDerivationPreflightError(
            f"Synthetic Water plant '{EXPECTED_PLANT_ID}' must exist and be active."
        )

    source = db.get(TelemetrySource, EXPECTED_SOURCE_ID)
    if source is None or not source.is_active:
        raise WaterCumulativeDerivationPreflightError(
            f"Synthetic Water source '{EXPECTED_SOURCE_ID}' must exist and be active."
        )

    water_total_mps = list(
        db.scalars(
            select(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                Meter.utility_type == "water",
                MeterParameter.parameter_code == WATER_CUMULATIVE_PARAMETER_CODE,
            )
            .order_by(MeterParameter.id.asc())
        ).all()
    )
    found_mids = {mp.meter_id for mp in water_total_mps}
    expected_set = set(APPROVED_WATER_METER_IDS)
    if len(water_total_mps) != len(APPROVED_WATER_METER_IDS) or found_mids != expected_set:
        raise WaterCumulativeDerivationPreflightError(
            f"Approved Water total_volume cohort mismatch: expected {sorted(expected_set)}, "
            f"found {sorted(found_mids)}."
        )

    for mp in water_total_mps:
        if (
            not mp.is_active
            or mp.target_unit_code != WATER_CUMULATIVE_UNIT_CODE
            or mp.reading_mode != "cumulative_register"
            or mp.reset_policy != "flag_unavailable"
            or mp.expected_interval_seconds != EXPECTED_CADENCE_SECONDS
        ):
            raise WaterCumulativeDerivationPreflightError(
                f"MeterParameter {mp.id} ({mp.meter_id}.{mp.parameter_code}) "
                "does not match 900s KL cumulative_register contract."
            )

    # Confirm water_flow_rate parameters remain strictly instantaneous (never derived here).
    flow_mps = list(
        db.scalars(
            select(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                MeterParameter.parameter_code == WATER_FLOW_PARAMETER_CODE,
            )
        ).all()
    )
    for fmp in flow_mps:
        if fmp.reading_mode != "instantaneous":
            raise WaterCumulativeDerivationPreflightError(
                f"Unexpected non-instantaneous reading_mode '{fmp.reading_mode}' on water_flow_rate."
            )

    mp_ids = [mp.id for mp in water_total_mps]
    total_volume_samples = int(
        db.scalar(
            select(func.count(NormalizedSampleModel.id)).where(
                NormalizedSampleModel.meter_parameter_id.in_(mp_ids)
            )
        )
        or 0
    )
    if total_volume_samples == 0:
        raise WaterCumulativeDerivationPreflightError(
            "No persisted total_volume normalized telemetry samples found for synthetic Water meters."
        )

    return db_name, alembic_rev, mp_ids, total_volume_samples


def _count_water_intervals(db: Session, mp_ids: Sequence[int]) -> int:
    return int(
        db.scalar(
            select(func.count(CumulativeRegisterInterval.id)).where(
                CumulativeRegisterInterval.meter_parameter_id.in_(mp_ids)
            )
        )
        or 0
    )


def _count_flow_rate_intervals(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(CumulativeRegisterInterval.id))
            .join(
                MeterParameter,
                MeterParameter.id == CumulativeRegisterInterval.meter_parameter_id,
            )
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                MeterParameter.parameter_code == WATER_FLOW_PARAMETER_CODE,
            )
        )
        or 0
    )


def _count_plant_2011_intervals(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(CumulativeRegisterInterval.id))
            .join(
                MeterParameter,
                MeterParameter.id == CumulativeRegisterInterval.meter_parameter_id,
            )
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(Meter.plant_id == PLANT_2011_ID)
        )
        or 0
    )


def execute_synthetic_water_cumulative_derivation(
    db: Session,
    *,
    mode: str = "dry-run",
    confirm: str | None = None,
    expected_db_name: str = EXPECTED_DB_NAME,
    policy: CumulativeDeltaPolicy | None = None,
    require_postgres: bool = True,
) -> WaterCumulativeDerivationSummary:
    """Validate and derive cumulative `total_volume` intervals for synthetic Water meters."""
    if mode not in ("dry-run", "persist"):
        raise WaterCumulativeDerivationPreflightError(
            f"Unsupported mode '{mode}'; expected 'dry-run' or 'persist'."
        )
    if mode == "persist" and confirm != CONFIRMATION_TOKEN:
        raise WaterCumulativeDerivationPreflightError(
            f"Persist mode requires --confirm {CONFIRMATION_TOKEN}."
        )

    active_policy = policy if policy is not None else WATER_CUMULATIVE_INTERVAL_POLICY
    if active_policy.max_gap_seconds != EXPECTED_CADENCE_SECONDS:
        raise WaterCumulativeDerivationPreflightError(
            f"Synthetic Water cumulative derivation requires max_gap_seconds={EXPECTED_CADENCE_SECONDS}, "
            f"got {active_policy.max_gap_seconds!r}."
        )

    db_name, alembic_rev, mp_ids, total_volume_samples = _verify_preflight(
        db,
        expected_db_name=expected_db_name,
        require_postgres=require_postgres,
    )

    water_intervals_before = _count_water_intervals(db, mp_ids)
    plant_2011_before = _count_plant_2011_intervals(db)

    result = sync_cumulative_intervals_for_meter_parameters(
        db,
        meter_parameter_ids=mp_ids,
        policy=active_policy,
        dry_run=(mode == "dry-run"),
    )

    water_intervals_after = _count_water_intervals(db, mp_ids)
    flow_rate_intervals_after = _count_flow_rate_intervals(db)
    plant_2011_after = _count_plant_2011_intervals(db)

    if flow_rate_intervals_after != 0:
        raise WaterCumulativeDerivationPreflightError(
            f"Instantaneous water_flow_rate unexpectedly produced {flow_rate_intervals_after} intervals."
        )
    if plant_2011_after != plant_2011_before:
        raise WaterCumulativeDerivationPreflightError(
            f"Plant 2011 interval count changed unexpectedly ({plant_2011_before} -> {plant_2011_after})."
        )

    traceable_after = int(
        db.scalar(
            select(func.count(CumulativeRegisterInterval.id)).where(
                CumulativeRegisterInterval.meter_parameter_id.in_(mp_ids),
                CumulativeRegisterInterval.current_sample_id.is_not(None),
                CumulativeRegisterInterval.current_observation_id.is_not(None),
                CumulativeRegisterInterval.ingestion_job_id.is_not(None),
            )
        )
        or 0
    )

    warnings: list[str] = []
    gap_count = result.status_counts.get("gap_computed", 0)
    if gap_count > 0:
        warnings.append(
            f"LONG_DATA_GAP_SPAN: {gap_count} interval(s) exceeded max_gap_seconds={EXPECTED_CADENCE_SECONDS} "
            "and were marked 'gap_computed' without interpolation."
        )
    no_baseline_count = result.status_counts.get("no_baseline", 0)
    if no_baseline_count > 0:
        warnings.append(
            f"FIRST_READING_NO_BASELINE: {no_baseline_count} earliest reading(s) "
            "recorded with consumption_delta=NULL."
        )
    unresolved_count = result.status_counts.get("unresolved", 0)
    if unresolved_count > 0:
        warnings.append(
            f"UNRESOLVED_CUMULATIVE_INTERVALS: {unresolved_count} interval(s) marked 'unresolved' "
            "(for example reset/negative delta without authorized reset event)."
        )

    return WaterCumulativeDerivationSummary(
        mode=mode,
        persisted_to_database=(mode == "persist"),
        database_name=db_name,
        alembic_revision=alembic_rev,
        plant_id=EXPECTED_PLANT_ID,
        source_id=EXPECTED_SOURCE_ID,
        parameter_code=WATER_CUMULATIVE_PARAMETER_CODE,
        unit_code=WATER_CUMULATIVE_UNIT_CODE,
        approved_meter_count=len(mp_ids),
        total_volume_sample_count=total_volume_samples,
        max_gap_seconds=active_policy.max_gap_seconds,
        expected_interval_seconds=EXPECTED_CADENCE_SECONDS,
        water_intervals_total_before=water_intervals_before,
        water_intervals_total_after=water_intervals_after,
        flow_rate_intervals_after=flow_rate_intervals_after,
        traceable_fk_intervals_after=traceable_after,
        plant_2011_intervals_before=plant_2011_before,
        plant_2011_intervals_after=plant_2011_after,
        persistence_result=result,
        warnings=warnings,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Controlled W2C cumulative Water volume interval calculation and persistence. "
            "Uses CumulativeDeltaPolicy(max_gap_seconds=900). Defaults to dry-run."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("dry-run", "persist"),
        default="dry-run",
        help="Execution mode (default: dry-run).",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        help=f"Confirmation token required for --mode persist ({CONFIRMATION_TOKEN}).",
    )
    parser.add_argument(
        "--expected-db",
        default=EXPECTED_DB_NAME,
        help=f"Expected target PostgreSQL database name (default: {EXPECTED_DB_NAME}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = build_arg_parser().parse_args(argv)
    if args.mode == "persist" and args.confirm != CONFIRMATION_TOKEN:
        parser = build_arg_parser()
        parser.error(f"--mode persist requires --confirm {CONFIRMATION_TOKEN}")

    engine: Engine | None = None
    try:
        db_url = get_database_url()
        engine = create_engine(db_url, pool_pre_ping=True)
        with Session(bind=engine, expire_on_commit=False) as db:
            summary = execute_synthetic_water_cumulative_derivation(
                db,
                mode=args.mode,
                confirm=args.confirm,
                expected_db_name=args.expected_db,
                require_postgres=True,
            )
        print(summary.model_dump_json(indent=2))
        return 0
    except WaterCumulativeDerivationPreflightError as exc:
        logger.error("Preflight safeguard blocked execution: %s", exc)
        return 2
    except Exception as exc:
        logger.error("Water cumulative derivation failed (%s): %s", type(exc).__name__, exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
