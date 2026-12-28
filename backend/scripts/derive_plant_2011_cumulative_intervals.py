"""Controlled Step D cumulative interval derivation script for Plant 2011."""

import argparse
from dataclasses import dataclass
import json
import logging
from typing import Sequence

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
    DEFAULT_CUMULATIVE_INTERVAL_POLICY,
    sync_cumulative_intervals_for_meter_parameters,
)


logger = logging.getLogger("scripts.derive_plant_2011_cumulative_intervals")

EXPECTED_DB_NAME = "utility_dashboard_test"
EXPECTED_ALEMBIC_REVISION = "0006_telemetry_persistence"
EXPECTED_PLANT_ID = "2011"
EXPECTED_SOURCE_ID = "SRC-PLANT2011-INFLUX-HIST"
ENERGY_PARAMETER_CODE = "energy_consumption"
ENERGY_UNIT_CODE = "kWh"
CONFIRMATION_TOKEN = "DERIVE-PLANT-2011-CUMULATIVE"
EXPECTED_CLEAN_METER_COUNT = 30
EXPECTED_ENERGY_SAMPLE_COUNT = 639

APPROVED_ENERGY_METER_IDS: tuple[str, ...] = (
    "2", "3", "4", "5", "6", "7", "8", "9", "10", "11",
    "12", "13", "14", "15", "16", "17", "18", "19", "20", "21",
    "23", "24", "25", "26", "27", "28", "29", "30", "95", "98",
)
EXCLUDED_METER_IDS: tuple[str, ...] = ("1", "22")


class CumulativeDerivationPreflightError(RuntimeError):
    """Raised when preflight safety checks block cumulative derivation."""


class CumulativeDerivationSummary(BaseModel):
    """Machine-readable audit summary for Step D execution."""

    model_config = ConfigDict(extra="forbid")

    mode: str
    database_name: str
    alembic_revision: str
    plant_id: str
    source_id: str
    approved_meter_count: int
    energy_sample_count: int
    excluded_meter_energy_samples: int
    max_gap_seconds: int
    persisted_to_database: bool
    persistence_result: MultiMeterCumulativePersistenceResult
    cumulative_intervals_total_after: int
    traceable_fk_intervals_after: int
    excluded_meter_intervals_after: int
    warnings: list[str]


@dataclass(frozen=True)
class _PreflightState:
    database_name: str
    alembic_revision: str
    meter_parameter_ids: list[int]
    energy_sample_count: int


def _verify_preflight(
    db: Session,
    *,
    expected_db_name: str,
    require_postgres: bool,
) -> _PreflightState:
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    if require_postgres and dialect != "postgresql":
        raise CumulativeDerivationPreflightError(
            f"Refusing execution on dialect '{dialect}'; PostgreSQL is required."
        )

    if dialect == "postgresql":
        db_name = str(db.execute(text("SELECT current_database()")).scalar_one())
        if db_name != expected_db_name:
            raise CumulativeDerivationPreflightError(
                f"Refusing execution against database '{db_name}'; expected '{expected_db_name}'."
            )
        alembic_rev = str(
            db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        )
        if alembic_rev != EXPECTED_ALEMBIC_REVISION:
            raise CumulativeDerivationPreflightError(
                f"Refusing execution at Alembic revision '{alembic_rev}'; "
                f"expected '{EXPECTED_ALEMBIC_REVISION}'."
            )
    else:
        db_name = expected_db_name
        alembic_rev = EXPECTED_ALEMBIC_REVISION

    plant = db.get(Plant, EXPECTED_PLANT_ID)
    if plant is None or not plant.is_active:
        raise CumulativeDerivationPreflightError(
            f"Plant '{EXPECTED_PLANT_ID}' must exist and be active."
        )

    source = db.get(TelemetrySource, EXPECTED_SOURCE_ID)
    if source is None or not source.is_active:
        raise CumulativeDerivationPreflightError(
            f"TelemetrySource '{EXPECTED_SOURCE_ID}' must exist and be active."
        )

    energy_mps = list(
        db.execute(
            select(MeterParameter)
            .join(Meter, Meter.meter_id == MeterParameter.meter_id)
            .where(
                Meter.plant_id == EXPECTED_PLANT_ID,
                MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
            )
            .order_by(MeterParameter.id.asc())
        )
        .scalars()
        .all()
    )
    found_meter_ids = {mp.meter_id for mp in energy_mps}
    expected_set = set(APPROVED_ENERGY_METER_IDS)
    if len(energy_mps) != EXPECTED_CLEAN_METER_COUNT or found_meter_ids != expected_set:
        raise CumulativeDerivationPreflightError(
            f"Approved energy_consumption cohort mismatch: expected {sorted(expected_set)}, "
            f"found {sorted(found_meter_ids)}."
        )

    for mp in energy_mps:
        if (
            mp.target_unit_code != ENERGY_UNIT_CODE
            or mp.reading_mode != "cumulative_register"
            or mp.reset_policy != "flag_unavailable"
            or not mp.is_active
        ):
            raise CumulativeDerivationPreflightError(
                f"MeterParameter {mp.id} ({mp.meter_id}) drifted from cumulative contract."
            )

    excluded_mps = (
        db.execute(
            select(func.count(MeterParameter.id)).where(
                MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
                MeterParameter.meter_id.in_(EXCLUDED_METER_IDS),
            )
        ).scalar_one()
    )
    if int(excluded_mps) != 0:
        raise CumulativeDerivationPreflightError(
            f"Excluded meters {EXCLUDED_METER_IDS} unexpectedly have energy_consumption rows."
        )

    mp_ids = [mp.id for mp in energy_mps]
    energy_sample_cnt = int(
        db.execute(
            select(func.count(NormalizedSampleModel.id)).where(
                NormalizedSampleModel.meter_parameter_id.in_(mp_ids)
            )
        ).scalar_one()
    )
    if energy_sample_cnt != EXPECTED_ENERGY_SAMPLE_COUNT:
        raise CumulativeDerivationPreflightError(
            f"Expected {EXPECTED_ENERGY_SAMPLE_COUNT} stored energy_consumption samples, "
            f"found {energy_sample_cnt}."
        )

    return _PreflightState(
        database_name=db_name,
        alembic_revision=alembic_rev,
        meter_parameter_ids=mp_ids,
        energy_sample_count=energy_sample_cnt,
    )


def execute_plant_2011_cumulative_derivation(
    db: Session,
    *,
    mode: str = "dry-run",
    confirm: str | None = None,
    expected_db_name: str = EXPECTED_DB_NAME,
    policy: CumulativeDeltaPolicy | None = None,
    require_postgres: bool = True,
) -> CumulativeDerivationSummary:
    """Validate and derive cumulative energy intervals for Plant 2011."""
    if mode not in ("dry-run", "persist"):
        raise CumulativeDerivationPreflightError(
            f"Unsupported mode '{mode}'; expected 'dry-run' or 'persist'."
        )
    if mode == "persist" and confirm != CONFIRMATION_TOKEN:
        raise CumulativeDerivationPreflightError(
            f"Persist mode requires --confirm {CONFIRMATION_TOKEN}."
        )

    active_policy = policy or DEFAULT_CUMULATIVE_INTERVAL_POLICY
    preflight = _verify_preflight(
        db,
        expected_db_name=expected_db_name,
        require_postgres=require_postgres,
    )

    excluded_samples = int(
        db.execute(
            select(func.count(NormalizedSampleModel.id))
            .join(
                MeterParameter,
                MeterParameter.id == NormalizedSampleModel.meter_parameter_id,
            )
            .where(
                MeterParameter.parameter_code == ENERGY_PARAMETER_CODE,
                MeterParameter.meter_id.in_(EXCLUDED_METER_IDS),
            )
        ).scalar_one()
    )

    result = sync_cumulative_intervals_for_meter_parameters(
        db,
        meter_parameter_ids=preflight.meter_parameter_ids,
        policy=active_policy,
        dry_run=(mode == "dry-run"),
    )

    total_after = int(
        db.execute(
            select(func.count(CumulativeRegisterInterval.id)).where(
                CumulativeRegisterInterval.meter_parameter_id.in_(
                    preflight.meter_parameter_ids
                )
            )
        ).scalar_one()
    )
    traceable_after = int(
        db.execute(
            select(func.count(CumulativeRegisterInterval.id)).where(
                CumulativeRegisterInterval.meter_parameter_id.in_(
                    preflight.meter_parameter_ids
                ),
                CumulativeRegisterInterval.current_sample_id.is_not(None),
                CumulativeRegisterInterval.current_observation_id.is_not(None),
                CumulativeRegisterInterval.ingestion_job_id.is_not(None),
            )
        ).scalar_one()
    )
    excluded_intervals_after = int(
        db.execute(
            select(func.count(CumulativeRegisterInterval.id))
            .join(
                MeterParameter,
                MeterParameter.id == CumulativeRegisterInterval.meter_parameter_id,
            )
            .where(MeterParameter.meter_id.in_(EXCLUDED_METER_IDS))
        ).scalar_one()
    )

    warnings: list[str] = []
    gap_count = result.status_counts.get("gap_computed", 0)
    if gap_count > 0:
        warnings.append(
            f"LONG_DATA_GAP_SPAN: {gap_count} multi-hour communication-gap intervals "
            "marked 'gap_computed' without interpolation or hourly distribution."
        )
    no_baseline_count = result.status_counts.get("no_baseline", 0)
    if no_baseline_count > 0:
        warnings.append(
            f"FIRST_READING_NO_BASELINE: {no_baseline_count} earliest readings "
            "anchored with consumption_delta=NULL."
        )

    return CumulativeDerivationSummary(
        mode=mode,
        database_name=preflight.database_name,
        alembic_revision=preflight.alembic_revision,
        plant_id=EXPECTED_PLANT_ID,
        source_id=EXPECTED_SOURCE_ID,
        approved_meter_count=len(preflight.meter_parameter_ids),
        energy_sample_count=preflight.energy_sample_count,
        excluded_meter_energy_samples=excluded_samples,
        max_gap_seconds=active_policy.max_gap_seconds or 3600,
        persisted_to_database=(mode == "persist"),
        persistence_result=result,
        cumulative_intervals_total_after=total_after,
        traceable_fk_intervals_after=traceable_after,
        excluded_meter_intervals_after=excluded_intervals_after,
        warnings=warnings,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Controlled Step D cumulative energy interval calculation and persistence "
            "for Plant 2011. Defaults to dry-run mode."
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

    engine: Engine | None = None
    try:
        db_url = get_database_url()
        logger.info(
            "Starting Plant 2011 cumulative derivation in mode=%s targeting %s.",
            args.mode,
            db_url.render_as_string(hide_password=True),
        )
        engine = create_engine(db_url, pool_pre_ping=True)
        with Session(bind=engine, expire_on_commit=False) as db:
            summary = execute_plant_2011_cumulative_derivation(
                db,
                mode=args.mode,
                confirm=args.confirm,
                expected_db_name=args.expected_db,
                require_postgres=True,
            )
        print(summary.model_dump_json(indent=2))
        return 0
    except CumulativeDerivationPreflightError as exc:
        logger.error("Preflight safeguard blocked execution: %s", exc)
        return 2
    except Exception as exc:
        logger.error("Cumulative derivation failed (%s): %s", type(exc).__name__, exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
