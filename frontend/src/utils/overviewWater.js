import { formatTimestamp } from "./formatters.js";
import {
  buildWaterComparisonRows,
  formatWaterValue,
  isSimulatedWaterPlant,
  sortWaterMeters,
} from "./waterDashboard.js";

/**
 * Resolve the Overview Water card lifecycle status without ever substituting
 * synthetic or demo figures when a plant has no registered Water meters.
 */
export function resolveOverviewWaterStatus({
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
 * Derive an engineering-safe Overview Water summary from backend meters and
 * persisted water_flow_rate / total_volume telemetry.
 *
 * Safeguards:
 * - Never sums all registered Water meters together (M06 feeds M04, and supply
 *   incomers overlap with area consumers).
 * - Calculates fresh-incomer flow strictly from meters flagged with
 *   includeInPlantTotal=true, and returns null when any fresh incomer is missing.
 */
export function buildOverviewWaterSummary({
  registeredMeters = [],
  telemetryData = null,
} = {}) {
  const sortedMeters = sortWaterMeters(registeredMeters);
  const totalRegisteredMeters = sortedMeters.length;
  const selectedMeterIds = sortedMeters.map((meter) => meter.meterId);
  const metersById = Object.fromEntries(
    sortedMeters.map((meter) => [meter.meterId, meter]),
  );

  const rawRows = telemetryData
    ? buildWaterComparisonRows({
        selectedMeterIds,
        metersById,
        seriesByParameter: telemetryData.seriesByParameter ?? {},
        mode: telemetryData.mode ?? "multi_meter",
      })
    : [];

  let latestTimestampUtc = null;
  let latestTimestampMs = -Infinity;
  let reportingMeterCount = 0;

  const meterRows = rawRows.map((row) => {
    const hasTelemetry =
      row.validFlowCount > 0 || row.latestTotalVolume !== null;
    if (hasTelemetry) {
      reportingMeterCount += 1;
    }
    if (row.latestTimestampUtc) {
      const tsMs = Date.parse(row.latestTimestampUtc);
      if (!Number.isNaN(tsMs) && tsMs > latestTimestampMs) {
        latestTimestampMs = tsMs;
        latestTimestampUtc = row.latestTimestampUtc;
      }
    }
    return {
      ...row,
      hasTelemetry,
    };
  });

  const freshIncomerMeters = sortedMeters.filter(
    (meter) => meter.includeInPlantTotal === true,
  );
  const freshIncomerIds = freshIncomerMeters.map((meter) => meter.meterId);
  const rowsById = Object.fromEntries(
    meterRows.map((row) => [row.meterId, row]),
  );

  let freshIncomerReportingCount = 0;
  let freshIncomerSum = 0;
  let flowUnit = "KL/hr";

  for (const incomerId of freshIncomerIds) {
    const row = rowsById[incomerId];
    if (
      row &&
      typeof row.latestFlowRate === "number" &&
      Number.isFinite(row.latestFlowRate)
    ) {
      freshIncomerReportingCount += 1;
      freshIncomerSum += row.latestFlowRate;
      if (row.flowUnit) {
        flowUnit = row.flowUnit;
      }
    }
  }

  const hasCompleteFreshIncomerFlow =
    freshIncomerIds.length > 0 &&
    freshIncomerReportingCount === freshIncomerIds.length;

  return {
    totalRegisteredMeters,
    reportingMeterCount,
    freshIncomerCount: freshIncomerIds.length,
    freshIncomerReportingCount,
    freshIncomerIds,
    freshIncomerFlowRate: hasCompleteFreshIncomerFlow
      ? Number(freshIncomerSum.toFixed(6))
      : null,
    flowUnit,
    latestTimestampUtc,
    window: telemetryData?.window ?? null,
    meterRows,
  };
}

/**
 * Build props for the Operations Overview Water KPI card with honest
 * unavailability, strict Plant 2011 isolation, and clear synthetic disclosure.
 */
export function buildOverviewWaterKpiCard({
  status,
  plantId,
  plantLabel,
  summary,
} = {}) {
  const isSimulated = isSimulatedWaterPlant(plantId);
  const subtitle = plantLabel
    ? isSimulated
      ? `${plantLabel} · Simulated telemetry`
      : `${plantLabel} · Meter-level telemetry`
    : "Meter-level telemetry";

  if (status === "loading") {
    return {
      subtitle,
      value: "Loading…",
      unit: "",
      stats: [
        { label: "Reporting", value: "Pending" },
        { label: "Fresh incomers", value: "Pending" },
        { label: "Source", value: isSimulated ? "Simulated" : "Backend" },
      ],
      latestTimestamp: null,
      reportingPeriod: "Checking water telemetry…",
    };
  }

  if (status === "error") {
    return {
      subtitle,
      value: "Error",
      unit: "",
      stats: [
        { label: "Reporting", value: "Unavailable" },
        { label: "Fresh incomers", value: "Unavailable" },
        { label: "Source", value: isSimulated ? "Simulated" : "Backend" },
      ],
      latestTimestamp: null,
      reportingPeriod: "Unable to load water telemetry",
    };
  }

  if (status === "success" && summary) {
    const hasFreshFlow =
      typeof summary.freshIncomerFlowRate === "number" &&
      Number.isFinite(summary.freshIncomerFlowRate);

    return {
      subtitle,
      value: hasFreshFlow
        ? formatWaterValue(summary.freshIncomerFlowRate, "", 3)
        : "Unavailable",
      unit: hasFreshFlow ? summary.flowUnit || "KL/hr" : "",
      stats: [
        {
          label: "Reporting",
          value: `${summary.reportingMeterCount} / ${summary.totalRegisteredMeters} meters`,
        },
        {
          label: "Fresh incomers",
          value: `${summary.freshIncomerReportingCount} / ${summary.freshIncomerCount}`,
        },
        {
          label: "Source",
          value: isSimulated ? "Simulated dataset" : "Persisted",
        },
      ],
      latestTimestamp: summary.latestTimestampUtc
        ? formatTimestamp(summary.latestTimestampUtc)
        : null,
      reportingPeriod: isSimulated
        ? "Simulated 15m data · Fresh incomers only (not real plant data)"
        : "Persisted 15m telemetry · Fresh incomers only",
    };
  }

  const hasRegisteredMeters = (summary?.totalRegisteredMeters ?? 0) > 0;

  return {
    subtitle,
    value: "Unavailable",
    unit: "",
    stats: hasRegisteredMeters
      ? [
          {
            label: "Reporting",
            value: `0 / ${summary.totalRegisteredMeters} meters`,
          },
          {
            label: "Fresh incomers",
            value: `0 / ${summary.freshIncomerCount ?? 0}`,
          },
          {
            label: "Source",
            value: isSimulated ? "Simulated dataset" : "Backend",
          },
        ]
      : undefined,
    latestTimestamp: null,
    reportingPeriod:
      status === "unconfigured"
        ? "No water meters registered"
        : status === "empty"
          ? "No water telemetry readings available"
          : "Select a registered plant",
  };
}
