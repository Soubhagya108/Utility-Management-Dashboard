"""Standalone idempotent seed script for standard engineering units and parameters.

Run from the backend directory after applying Alembic migrations:
    .\\.venv\\Scripts\\python.exe -m scripts.seed_reference_catalogs
"""

from __future__ import annotations

import argparse
from decimal import Decimal
import sys

from sqlalchemy.orm import Session

from app.database.session import dispose_engine, get_engine
from app.models.engineering_unit import EngineeringUnit
from app.models.measurement_parameter import MeasurementParameter


STANDARD_UNITS: tuple[dict[str, object], ...] = (
    {"unit_code": "kWh", "display_symbol": "kWh", "quantity_type": "energy"},
    {"unit_code": "Wh", "display_symbol": "Wh", "quantity_type": "energy"},
    {"unit_code": "kVAh", "display_symbol": "kVAh", "quantity_type": "apparent_energy"},
    {"unit_code": "kW", "display_symbol": "kW", "quantity_type": "power"},
    {"unit_code": "W", "display_symbol": "W", "quantity_type": "power"},
    {"unit_code": "kVAr", "display_symbol": "kVAr", "quantity_type": "reactive_power"},
    {"unit_code": "kVA", "display_symbol": "kVA", "quantity_type": "apparent_power"},
    {"unit_code": "V", "display_symbol": "V", "quantity_type": "voltage"},
    {"unit_code": "A", "display_symbol": "A", "quantity_type": "current"},
    {"unit_code": "Hz", "display_symbol": "Hz", "quantity_type": "frequency"},
    {"unit_code": "ratio", "display_symbol": "ratio", "quantity_type": "power_factor"},
    {"unit_code": "unitless", "display_symbol": "unitless", "quantity_type": "dimensionless"},
    {"unit_code": "KL", "display_symbol": "KL", "quantity_type": "volume"},
    {"unit_code": "KL/hr", "display_symbol": "KL/hr", "quantity_type": "volume_flow_rate"},
    {"unit_code": "Nm3", "display_symbol": "Nm³", "quantity_type": "normalized_volume"},
    {"unit_code": "Nm3/hr", "display_symbol": "Nm³/hr", "quantity_type": "normalized_flow_rate"},
    {"unit_code": "Nm3/min", "display_symbol": "Nm³/min", "quantity_type": "normalized_flow_rate"},
    {"unit_code": "SCM", "display_symbol": "SCM", "quantity_type": "standard_volume"},
    {"unit_code": "SCM/hr", "display_symbol": "SCM/hr", "quantity_type": "standard_flow_rate"},
    {"unit_code": "kg", "display_symbol": "kg", "quantity_type": "mass"},
    {"unit_code": "kg/hr", "display_symbol": "kg/hr", "quantity_type": "mass_flow_rate"},
    {"unit_code": "L", "display_symbol": "L", "quantity_type": "volume"},
    {"unit_code": "L/hr", "display_symbol": "L/hr", "quantity_type": "volume_flow_rate"},
    {"unit_code": "L/min", "display_symbol": "L/min", "quantity_type": "volume_flow_rate"},
    {"unit_code": "bar", "display_symbol": "bar", "quantity_type": "pressure"},
    {"unit_code": "kPa", "display_symbol": "kPa", "quantity_type": "pressure"},
    {"unit_code": "hours", "display_symbol": "hrs", "quantity_type": "duration"},
    {"unit_code": "%", "display_symbol": "%", "quantity_type": "percentage"},
    {"unit_code": "units", "display_symbol": "units", "quantity_type": "count"},
)


STANDARD_PARAMETERS: tuple[dict[str, object], ...] = (
    {
        "parameter_code": "energy_consumption",
        "display_name": "Active Energy Consumption",
        "utility_type": "electricity",
        "default_unit_code": "kWh",
        "value_semantics": "cumulative_register",
        "min_valid_value": None,
        "max_valid_value": None,
    },
    {
        "parameter_code": "apparent_energy",
        "display_name": "Apparent Energy Consumption",
        "utility_type": "electricity",
        "default_unit_code": "kVAh",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "active_power",
        "display_name": "Active Power Demand",
        "utility_type": "electricity",
        "default_unit_code": "kW",
        "value_semantics": "instantaneous",
        "min_valid_value": None,
        "max_valid_value": None,
    },
    {
        "parameter_code": "reactive_power",
        "display_name": "Reactive Power",
        "utility_type": "electricity",
        "default_unit_code": "kVAr",
        "value_semantics": "instantaneous",
        "min_valid_value": None,
        "max_valid_value": None,
    },
    {
        "parameter_code": "apparent_power",
        "display_name": "Apparent Power Demand",
        "utility_type": "electricity",
        "default_unit_code": "kVA",
        "value_semantics": "instantaneous",
        "min_valid_value": None,
        "max_valid_value": None,
    },
    {
        "parameter_code": "maximum_demand",
        "display_name": "Maximum Demand",
        "utility_type": "electricity",
        "default_unit_code": "kVA",
        "value_semantics": "interval_delta",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "mdi",
        "display_name": "Maximum Demand Indicator (MDI)",
        "utility_type": "electricity",
        "default_unit_code": "unitless",
        "value_semantics": "instantaneous",
        "min_valid_value": None,
        "max_valid_value": None,
    },
    {
        "parameter_code": "voltage",
        "display_name": "Line / Phase Voltage",
        "utility_type": "electricity",
        "default_unit_code": "V",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "voltage_p2n",
        "display_name": "Phase-to-Neutral Voltage",
        "utility_type": "electricity",
        "default_unit_code": "V",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "voltage_p2p",
        "display_name": "Phase-to-Phase Voltage",
        "utility_type": "electricity",
        "default_unit_code": "V",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "current",
        "display_name": "Line Current",
        "utility_type": "electricity",
        "default_unit_code": "A",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "power_factor",
        "display_name": "Power Factor",
        "utility_type": "electricity",
        "default_unit_code": "ratio",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("-1"),
        "max_valid_value": Decimal("1"),
    },
    {
        "parameter_code": "frequency",
        "display_name": "Supply Frequency",
        "utility_type": "electricity",
        "default_unit_code": "Hz",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "total_volume",
        "display_name": "Total Water Volume",
        "utility_type": "water",
        "default_unit_code": "KL",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "reused_volume",
        "display_name": "Reused Water Volume",
        "utility_type": "water",
        "default_unit_code": "KL",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "water_flow_rate",
        "display_name": "Water Flow Rate",
        "utility_type": "water",
        "default_unit_code": "KL/hr",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "air_delivery",
        "display_name": "Compressed Air Delivery",
        "utility_type": "compressed_air",
        "default_unit_code": "Nm3",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "air_flow_rate",
        "display_name": "Compressed Air Flow Rate",
        "utility_type": "compressed_air",
        "default_unit_code": "Nm3/hr",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "pressure",
        "display_name": "Line / Header Pressure",
        "utility_type": "common",
        "default_unit_code": "bar",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "gas_consumption",
        "display_name": "Gas Consumption",
        "utility_type": "gas",
        "default_unit_code": "SCM",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "gas_flow_rate",
        "display_name": "Gas Flow Rate",
        "utility_type": "gas",
        "default_unit_code": "SCM/hr",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "diesel_consumption",
        "display_name": "Diesel Consumption",
        "utility_type": "diesel",
        "default_unit_code": "L",
        "value_semantics": "interval_delta",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "tank_level",
        "display_name": "Diesel Tank Level",
        "utility_type": "diesel",
        "default_unit_code": "L",
        "value_semantics": "instantaneous",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "running_hours",
        "display_name": "Equipment Running Hours",
        "utility_type": "common",
        "default_unit_code": "hours",
        "value_semantics": "cumulative_register",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
    {
        "parameter_code": "operating_state",
        "display_name": "Equipment Operating State",
        "utility_type": "common",
        "default_unit_code": "%",
        "value_semantics": "state_flag",
        "min_valid_value": Decimal("0"),
        "max_valid_value": Decimal("100"),
    },
    {
        "parameter_code": "production_qty",
        "display_name": "Accepted Production Quantity",
        "utility_type": "production",
        "default_unit_code": "units",
        "value_semantics": "interval_delta",
        "min_valid_value": Decimal("0"),
        "max_valid_value": None,
    },
)


def seed_reference_catalogs(
    db: Session,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Insert missing standard units and parameters without overwriting existing rows."""
    units_inserted = 0
    for item in STANDARD_UNITS:
        if db.get(EngineeringUnit, item["unit_code"]) is None:
            units_inserted += 1
            if not dry_run:
                db.add(EngineeringUnit(**item))

    if not dry_run:
        db.flush()

    parameters_inserted = 0
    for item in STANDARD_PARAMETERS:
        if db.get(MeasurementParameter, item["parameter_code"]) is None:
            parameters_inserted += 1
            if not dry_run:
                db.add(MeasurementParameter(**item))

    if not dry_run:
        db.commit()

    return {
        "units_inserted": units_inserted,
        "parameters_inserted": parameters_inserted,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seed standard engineering units and measurement parameters."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report how many records would be inserted without modifying the database.",
    )
    args = parser.parse_args(argv)

    engine = get_engine()
    try:
        with Session(bind=engine, expire_on_commit=False) as session:
            result = seed_reference_catalogs(session, dry_run=args.dry_run)
    finally:
        dispose_engine()

    mode = "Dry run complete" if args.dry_run else "Seed complete"
    print(
        f"{mode}: {result['units_inserted']} units inserted, "
        f"{result['parameters_inserted']} parameters inserted."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
