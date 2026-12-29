import { APPROVED_PLANT_2011_PARAMETERS } from "../api/telemetry.js";
import { formatConsumptionKwh } from "./cumulativeEnergyDashboard.js";
import { formatTimestamp } from "./formatters.js";
import { buildMultiMeterComparisonRows } from "./plant2011Dashboard.js";
import { formatTelemetryValue } from "./telemetryChart.js";

function formatYmdInTimezone(dateObj, timezone = "Asia/Kolkata") {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(dateObj);
  } catch {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(dateObj);
  }
}

function getZonedDateTimeParts(epochMs, timezone = "Asia/Kolkata") {
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    hour12: false,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  const parts = Object.fromEntries(
    formatter.formatToParts(new Date(epochMs)).map((p) => [p.type, p.value]),
  );
  const hour = Number(parts.hour === "24" ? "00" : parts.hour);
  return Date.UTC(
    Number(parts.year),
    Number(parts.month) - 1,
    Number(parts.day),
    hour,
    Number(parts.minute),
    Number(parts.second),
  );
}

function resolveZonedMidnightUtc(ymd, timezone = "Asia/Kolkata") {
  const [year, month, day] = ymd.split("-").map(Number);
  const targetUtcGuess = Date.UTC(year, month - 1, day, 0, 0, 0);
  const firstPassLocal = getZonedDateTimeParts(targetUtcGuess, timezone);
  let resolvedMs = targetUtcGuess - (firstPassLocal - targetUtcGuess);
  const secondPassLocal = getZonedDateTimeParts(resolvedMs, timezone);
  resolvedMs -= secondPassLocal - targetUtcGuess;
  return new Date(resolvedMs).toISOString();
}

function addDaysToYmd(ymd, deltaDays) {
  const [year, month, day] = ymd.split("-").map(Number);
  const next = new Date(Date.UTC(year, month - 1, day + deltaDays));
  const y = next.getUTCFullYear();
  const m = String(next.getUTCMonth() + 1).padStart(2, "0");
  const d = String(next.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

/**
 * Map the Overview reporting period button ("Today", "Week", "Month") into
 * strict, unprorated cumulative consumption query parameters anchored on the
 * latest observed plant telemetry date when available.
 */
export function resolveOverviewElectricityPeriodQuery({
  selectedPeriod = "Today",
  latestTimestampUtc = null,
  timezone = "Asia/Kolkata",
} = {}) {
  const safeTimezone =
    typeof timezone === "string" && timezone.trim() ? timezone.trim() : "Asia/Kolkata";
  const parsedLatest =
    latestTimestampUtc && !Number.isNaN(Date.parse(latestTimestampUtc))
      ? new Date(latestTimestampUtc)
      : null;
  const referenceDateLocal = parsedLatest
    ? formatYmdInTimezone(parsedLatest, safeTimezone)
    : null;
  const effectiveYmd =
    referenceDateLocal ?? formatYmdInTimezone(new Date(), safeTimezone);

  if (selectedPeriod === "Week") {
    const startYmd = addDaysToYmd(effectiveYmd, -6);
    const endExclusiveYmd = addDaysToYmd(effectiveYmd, 1);
    return {
      periodType: "custom",
      boundaryMode: "strict",
      referenceDateLocal: undefined,
      useLiveClock: false,
      startTimeUtc: resolveZonedMidnightUtc(startYmd, safeTimezone),
      endTimeUtc: resolveZonedMidnightUtc(endExclusiveYmd, safeTimezone),
      periodLabel: "Week (7d IST)",
      anchorLabel: referenceDateLocal ? `${startYmd} to ${effectiveYmd}` : "Last 7 days",
    };
  }

  if (selectedPeriod === "Month") {
    return {
      periodType: "current_month",
      boundaryMode: "strict",
      referenceDateLocal: referenceDateLocal ?? undefined,
      useLiveClock: !referenceDateLocal,
      startTimeUtc: undefined,
      endTimeUtc: undefined,
      periodLabel: "Month (IST)",
      anchorLabel: referenceDateLocal ? referenceDateLocal.slice(0, 7) : "Current month",
    };
  }

  return {
    periodType: "today",
    boundaryMode: "strict",
    referenceDateLocal: referenceDateLocal ?? undefined,
    useLiveClock: !referenceDateLocal,
    startTimeUtc: undefined,
    endTimeUtc: undefined,
    periodLabel: "Today (IST)",
    anchorLabel: referenceDateLocal ?? "Today",
  };
}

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
 * Evaluate cumulative plant-level electricity consumption strictly from the
 * backend consumption response, enforcing SLD hierarchy and completeness rules.
 */
export function evaluateOverviewElectricityConsumption({
  consumptionStatus = "idle",
  consumptionData = null,
  consumptionError = null,
  summary = null,
  periodLabel = "Today (IST)",
} = {}) {
  if (consumptionStatus === "loading") {
    return {
      state: "loading",
      value: "Loading…",
      unit: "kWh",
      sldLabel: "Checking SLD",
      reportingNote: `${periodLabel} · Checking cumulative energy…`,
    };
  }

  if (consumptionStatus === "error") {
    return {
      state: "error",
      value: "Unavailable",
      unit: "kWh",
      sldLabel: "Query error",
      reportingNote:
        consumptionError?.message ||
        `${periodLabel} · Cumulative energy query failed`,
    };
  }

  if (consumptionStatus === "not_configured") {
    return {
      state: "not_configured",
      value: "Unavailable",
      unit: "kWh",
      sldLabel: "Not configured",
      reportingNote: `${periodLabel} · Energy consumption parameter not configured`,
    };
  }

  if (consumptionStatus !== "success" || !consumptionData) {
    return {
      state: "unavailable",
      value: "Unavailable",
      unit: "kWh",
      sldLabel: "Pending SLD",
      reportingNote: `${periodLabel} · No consumption data available`,
    };
  }

  // Never fall back to selectedMetersTotalKwh when plant-wide aggregation is blocked pending SLD.
  if (consumptionData.plantTotalStatus === "blocked_pending_sld") {
    return {
      state: "blocked_pending_sld",
      value: "Unavailable",
      unit: "kWh · Pending SLD",
      sldLabel: "Blocked · Pending SLD",
      reportingNote: `${periodLabel} · Plant total blocked pending SLD`,
    };
  }

  const verifiedPlantKwh =
    typeof consumptionData.plantTotalValue === "number" &&
    Number.isFinite(consumptionData.plantTotalValue)
      ? consumptionData.plantTotalValue
      : typeof consumptionData.plantTotalKwh === "number" &&
          Number.isFinite(consumptionData.plantTotalKwh)
        ? consumptionData.plantTotalKwh
        : null;

  const missingMeterCount = consumptionData.unavailableCount ?? 0;
  const partialMeterCount = consumptionData.partialCount ?? 0;
  const unitSymbol = consumptionData.unitSymbol || "kWh";

  if (missingMeterCount > 0) {
    return {
      state: "missing_meters",
      value: "Unavailable",
      unit: unitSymbol,
      sldLabel: `${missingMeterCount} meter(s) missing`,
      reportingNote: `${periodLabel} · Missing meter readings (${missingMeterCount} unavailable)`,
    };
  }

  if (verifiedPlantKwh === null) {
    const isIncomplete =
      partialMeterCount > 0 ||
      consumptionData.selectedMetersTotalStatus === "partial" ||
      consumptionData.boundaryMode === "strict";
    return {
      state: isIncomplete ? "incomplete_period" : "unavailable",
      value: "Unavailable",
      unit: unitSymbol,
      sldLabel: isIncomplete ? "Incomplete period" : "Unavailable",
      reportingNote: isIncomplete
        ? `${periodLabel} · Incomplete reporting period (strict boundaries)`
        : `${periodLabel} · No consumption data available`,
    };
  }

  if (partialMeterCount > 0) {
    return {
      state: "partial",
      value: formatConsumptionKwh(verifiedPlantKwh, ""),
      unit: `${unitSymbol} (Partial · Unprorated)`,
      sldLabel: "Partial · Unprorated",
      reportingNote: `${periodLabel} · Incomplete reporting period (unprorated)`,
    };
  }

  if (
    summary &&
    summary.totalRegisteredMeters > 0 &&
    summary.reportingMeterCount < summary.totalRegisteredMeters
  ) {
    return {
      state: "missing_meters",
      value: "Unavailable",
      unit: unitSymbol,
      sldLabel: "Incomplete meters",
      reportingNote: `${periodLabel} · Missing readings on registered meters`,
    };
  }

  return {
    state: "valid",
    value: formatConsumptionKwh(verifiedPlantKwh, ""),
    unit: unitSymbol,
    sldLabel: "Verified SLD total",
    reportingNote: `${periodLabel} · Verified SLD total`,
  };
}

/**
 * Build props for the Overview Electricity KPI card with kWh consumption as the
 * primary KPI and reporting meter count preserved as secondary information.
 */
export function buildOverviewElectricityKpiCard({
  status,
  plantLabel,
  summary,
  consumptionStatus = "idle",
  consumptionData = null,
  consumptionError = null,
  periodLabel = "Today (IST)",
} = {}) {
  const subtitle = plantLabel
    ? `${plantLabel} · Meter-level telemetry`
    : "Meter-level telemetry";

  if (status === "loading") {
    return {
      subtitle,
      value: "Loading…",
      unit: "kWh",
      stats: [
        { label: "Meters", value: "Pending" },
        { label: "Meter kW", value: "Pending" },
        { label: "SLD status", value: "Pending" },
      ],
      latestTimestamp: null,
      reportingPeriod: `${periodLabel} · Checking electricity telemetry…`,
    };
  }

  if (status === "error") {
    return {
      subtitle,
      value: "Error",
      unit: "",
      stats: [
        { label: "Meters", value: "Unavailable" },
        { label: "Meter kW", value: "Unavailable" },
        { label: "SLD status", value: "Unavailable" },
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

    const kwhEval = evaluateOverviewElectricityConsumption({
      consumptionStatus,
      consumptionData,
      consumptionError,
      summary,
      periodLabel,
    });

    return {
      subtitle,
      value: kwhEval.value,
      unit: kwhEval.unit,
      stats: [
        {
          label: "Meters",
          value: `${summary.reportingMeterCount} / ${summary.totalRegisteredMeters} reporting`,
        },
        { label: "Meter kW", value: activeText },
        { label: "SLD status", value: kwhEval.sldLabel },
      ],
      latestTimestamp: summary.latestTimestampUtc
        ? formatTimestamp(summary.latestTimestampUtc)
        : null,
      reportingPeriod: kwhEval.reportingNote,
    };
  }

  const hasRegisteredMeters = (summary?.totalRegisteredMeters ?? 0) > 0;

  return {
    subtitle,
    value: "Unavailable",
    unit: "kWh",
    stats: [
      {
        label: "Meters",
        value: hasRegisteredMeters
          ? `0 / ${summary.totalRegisteredMeters} reporting`
          : "0 / 0",
      },
      { label: "Meter kW", value: "Unavailable" },
      { label: "SLD status", value: "Pending" },
    ],
    latestTimestamp: null,
    reportingPeriod:
      status === "unconfigured"
        ? "No electricity meters registered"
        : status === "empty"
          ? `${periodLabel} · No historical readings available`
          : "Select a registered plant",
  };
}
