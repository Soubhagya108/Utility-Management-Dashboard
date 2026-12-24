import { APPROVED_PLANT_2011_PARAMETERS } from "../api/telemetry.js";
import { formatTimestamp } from "./formatters.js";
import { buildMultiMeterComparisonRows } from "./plant2011Dashboard.js";
import { formatTelemetryValue } from "./telemetryChart.js";

function computeFiniteRange(values) {
  const finite = values.filter((val) => typeof val === "number" && Number.isFinite(val));
  if (finite.length === 0) {
    return {
      min: null,
      max: null,
      count: 0,
      hasValues: false,
    };
  }
  return {
    min: Math.min(...finite),
    max: Math.max(...finite),
    count: finite.length,
    hasValues: true,
  };
}

export function formatOverviewParameterRange(range) {
  if (!range || !range.hasValues || range.min === null || range.max === null) {
    return "Unavailable";
  }
  const minText = formatTelemetryValue(range.min, range.parameterCode);
  const maxText = formatTelemetryValue(range.max, range.parameterCode);
  const unitText = range.unit ? ` ${range.unit}` : "";
  if (range.min === range.max) {
    return `${minText}${unitText}`;
  }
  return `${minText} to ${maxText}${unitText}`;
}

export function resolveOverviewElectricityStatus({
  plantsStatus,
  selectedPlantId,
  metersStatus,
  telemetryStatus,
  summary,
} = {}) {
  if (plantsStatus === "loading") {
    return "loading";
  }
  if (plantsStatus !== "success" || !selectedPlantId) {
    return "idle";
  }
  if (metersStatus === "error" || telemetryStatus === "error") {
    return "error";
  }
  if (metersStatus === "loading" || telemetryStatus === "loading") {
    return "loading";
  }
  if (metersStatus === "empty" || (summary?.totalRegisteredMeters ?? 0) === 0) {
    return "unconfigured";
  }
  if (telemetryStatus === "empty" || (summary?.reportingMeterCount ?? 0) === 0) {
    return "empty";
  }
  if (telemetryStatus === "success" && (summary?.reportingMeterCount ?? 0) > 0) {
    return "success";
  }
  return "loading";
}

/**
 * Derive an engineering-safe per-meter Electricity Overview summary from
 * registered backend meters and normalized telemetry series.
 *
 * Safeguards:
 * - Never sums meter readings into a fake plant-wide total.
 * - Never computes a plant-wide Power Factor average across meters.
 * - Never converts missing parameters into 0.
 * - Preserves negative active power, reactive power, and power factor values.
 */
export function buildOverviewElectricitySummary({
  registeredMeters = [],
  telemetryData = null,
} = {}) {
  const metersList = Array.isArray(registeredMeters) ? registeredMeters : [];
  const totalRegisteredMeters = metersList.length;
  const selectedMeterIds = metersList.map((meter) => meter.meterId);
  const metersById = Object.fromEntries(
    metersList.map((meter) => [meter.meterId, meter]),
  );

  const rawRows = telemetryData
    ? buildMultiMeterComparisonRows({
        selectedMeterIds,
        metersById,
        seriesByParameter: telemetryData.seriesByParameter ?? {},
        mode: telemetryData.mode ?? "multi_meter",
      })
    : [];

  let latestTimestampUtc = null;
  let latestTimestampMs = -Infinity;

  const meterRows = rawRows.map((row) => {
    let meterLatestUtc = null;
    let meterLatestMs = -Infinity;
    let hasTelemetry = false;

    for (const param of APPROVED_PLANT_2011_PARAMETERS) {
      const entry = row.parameters[param.parameterCode];
      if (entry && entry.validCount > 0 && entry.latestValue !== null) {
        hasTelemetry = true;
        if (entry.latestTimestampUtc) {
          const tsMs = Date.parse(entry.latestTimestampUtc);
          if (!Number.isNaN(tsMs)) {
            if (tsMs > meterLatestMs) {
              meterLatestMs = tsMs;
              meterLatestUtc = entry.latestTimestampUtc;
            }
            if (tsMs > latestTimestampMs) {
              latestTimestampMs = tsMs;
              latestTimestampUtc = entry.latestTimestampUtc;
            }
          }
        }
      }
    }

    return {
      meterId: row.meterId,
      meterName: row.meterName,
      hasTelemetry,
      latestTimestampUtc: meterLatestUtc,
      activePower: row.parameters.active_power?.latestValue ?? null,
      reactivePower: row.parameters.reactive_power?.latestValue ?? null,
      apparentPower: row.parameters.apparent_power?.latestValue ?? null,
      powerFactor: row.parameters.power_factor?.latestValue ?? null,
      frequency: row.parameters.frequency?.latestValue ?? null,
      parameters: row.parameters,
    };
  });

  const reportingMeterRows = meterRows.filter((row) => row.hasTelemetry);

  const parameterRanges = Object.fromEntries(
    APPROVED_PLANT_2011_PARAMETERS.map((param) => {
      const latestValues = reportingMeterRows.map(
        (row) => row.parameters[param.parameterCode]?.latestValue ?? null,
      );
      return [
        param.parameterCode,
        {
          parameterCode: param.parameterCode,
          label: param.label,
          unit: param.unitSymbol,
          ...computeFiniteRange(latestValues),
        },
      ];
    }),
  );

  return {
    totalRegisteredMeters,
    reportingMeterCount: reportingMeterRows.length,
    latestTimestampUtc,
    window: telemetryData?.window ?? null,
    parameterRanges,
    meterRows: reportingMeterRows,
  };
}

/**
 * Build props for the Overview Electricity KPI card strictly from meter-level availability.
 */
export function buildOverviewElectricityKpiCard({
  status,
  plantLabel,
  summary,
} = {}) {
  const subtitle = plantLabel
    ? `${plantLabel} · Meter-level telemetry`
    : "Meter-level telemetry";

  if (status === "loading") {
    return {
      subtitle,
      value: "Loading…",
      unit: "",
      stats: [
        { label: "Total kWh", value: "Pending" },
        { label: "Plant PF", value: "Unavailable" },
        { label: "SLD", value: "Pending" },
      ],
      latestTimestamp: null,
      reportingPeriod: "Checking historical electricity telemetry…",
    };
  }

  if (status === "error") {
    return {
      subtitle,
      value: "Error",
      unit: "",
      stats: [
        { label: "Total kWh", value: "Pending" },
        { label: "Plant PF", value: "Unavailable" },
        { label: "SLD", value: "Pending" },
      ],
      latestTimestamp: null,
      reportingPeriod: "Unable to load electricity telemetry",
    };
  }

  if (status === "success" && summary) {
    const activeRange = summary.parameterRanges?.active_power;
    const activeText =
      activeRange && activeRange.hasValues
        ? activeRange.min === activeRange.max
          ? `${formatTelemetryValue(activeRange.min, "active_power")} kW`
          : `${formatTelemetryValue(activeRange.min, "active_power")}–${formatTelemetryValue(activeRange.max, "active_power")} kW`
        : "Unavailable";

    return {
      subtitle,
      value: `${summary.reportingMeterCount} / ${summary.totalRegisteredMeters}`,
      unit: "reporting meters",
      stats: [
        { label: "Meter kW", value: activeText },
        { label: "Total kWh", value: "Pending" },
        { label: "SLD / PF", value: "Pending" },
      ],
      latestTimestamp: summary.latestTimestampUtc
        ? formatTimestamp(summary.latestTimestampUtc)
        : null,
      reportingPeriod: "Historical meter snapshot · No plant sum",
    };
  }

  return {
    subtitle,
    value: "Unavailable",
    unit: "",
    stats: [
      { label: "Total kWh", value: "Pending" },
      { label: "Plant PF", value: "Unavailable" },
      { label: "SLD", value: "Pending" },
    ],
    latestTimestamp: null,
    reportingPeriod:
      status === "unconfigured"
        ? "No electricity meters registered"
        : status === "empty"
          ? "No historical readings available"
          : "Select a registered plant",
  };
}
