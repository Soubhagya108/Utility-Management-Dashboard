import {
  MAX_TELEMETRY_SERIES_LIMIT,
  summarizeTelemetrySeries,
} from "../api/telemetry.js";
import { formatNumber, formatTimestamp } from "./formatters.js";
import { normalizePlantId } from "./plantSelection.js";

export const SYNTHETIC_WATER_PLANT_ID = "SIM-PLANT-WATER-01";
export const WATER_FLOW_RATE_PARAMETER_CODE = "water_flow_rate";
export const WATER_TOTAL_VOLUME_PARAMETER_CODE = "total_volume";

export const WATER_PARAMETER_CODES = Object.freeze([
  WATER_FLOW_RATE_PARAMETER_CODE,
  WATER_TOTAL_VOLUME_PARAMETER_CODE,
]);

export const WATER_PARAMETERS = Object.freeze([
  {
    parameterCode: WATER_FLOW_RATE_PARAMETER_CODE,
    label: "Water Flow Rate",
    unitCode: "KL/hr",
    unitSymbol: "KL/hr",
    color: "#0e8a99",
    tone: "cyan",
  },
  {
    parameterCode: WATER_TOTAL_VOLUME_PARAMETER_CODE,
    label: "Totalizer Volume",
    unitCode: "KL",
    unitSymbol: "KL",
    color: "#0284c7",
    tone: "blue",
  },
]);

export const WATER_SYNTHETIC_SPAN = Object.freeze({
  startTimeUtc: "2026-11-24T18:30:00Z",
  endTimeUtc: "2026-12-24T18:30:00Z",
  firstSampleUtc: "2026-11-24T18:30:00Z",
  lastSampleUtc: "2026-12-24T18:15:00Z",
  completeConsumptionEndUtc: "2026-12-24T18:15:00Z",
  defaultReferenceDateLocal: "2026-12-24",
  completeReferenceDateLocal: "2026-12-23",
  samplingIntervalSeconds: 900,
});

export const WATER_FRESH_INCOMER_IDS = Object.freeze([
  "SIM-WTR-M01",
  "SIM-WTR-M02",
]);

export const WATER_GROSS_CONSUMER_IDS = Object.freeze([
  "SIM-WTR-M03",
  "SIM-WTR-M04",
  "SIM-WTR-M05",
]);

export const WATER_WINDOW_PRESETS = Object.freeze([
  {
    id: "latest_24h",
    label: "Latest IST day (24h)",
    startTimeUtc: "2026-12-23T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    multiMeterSafe: true,
  },
  {
    id: "last_7d",
    label: "Last 7 days",
    startTimeUtc: "2026-12-17T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    multiMeterSafe: true,
  },
  {
    id: "full_30d",
    label: "Full 30d (single meter)",
    startTimeUtc: "2026-11-24T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    multiMeterSafe: false,
  },
  {
    id: "custom",
    label: "Custom UTC",
    startTimeUtc: null,
    endTimeUtc: null,
    multiMeterSafe: true,
  },
]);

export const WATER_CUMULATIVE_PERIOD_OPTIONS = Object.freeze([
  {
    id: "archive_30d_complete",
    label: "Full 30d span (complete)",
    periodType: "custom",
    defaultBoundaryMode: "strict",
    startTimeUtc: WATER_SYNTHETIC_SPAN.startTimeUtc,
    endTimeUtc: WATER_SYNTHETIC_SPAN.completeConsumptionEndUtc,
    ledgerEndTimeUtc: WATER_SYNTHETIC_SPAN.endTimeUtc,
    description:
      "All 2,879 verified 15-minute intervals ending at the final stored reading (2026-12-24T18:15:00Z / 23:45 IST).",
  },
  {
    id: "yesterday",
    label: "Yesterday (IST)",
    periodType: "yesterday",
    defaultBoundaryMode: "strict",
    description:
      "Complete 24-hour Asia/Kolkata calendar day prior to the selected reference date (default: 2026-12-23 IST).",
  },
  {
    id: "today",
    label: "Today (IST)",
    periodType: "today",
    defaultBoundaryMode: "observed_span",
    description:
      "Selected Asia/Kolkata calendar day; on 2026-12-24 the final sample is at 23:45 IST so observed_span shows partial coverage while strict requires 00:00 next-day boundary.",
  },
  {
    id: "current_month",
    label: "Current month (IST)",
    periodType: "current_month",
    defaultBoundaryMode: "observed_span",
    description: "Calendar month bounds in Asia/Kolkata.",
  },
  {
    id: "previous_month",
    label: "Previous month (IST)",
    periodType: "previous_month",
    defaultBoundaryMode: "observed_span",
    description: "Prior calendar month bounds in Asia/Kolkata.",
  },
  {
    id: "custom",
    label: "Custom UTC",
    periodType: "custom",
    defaultBoundaryMode: "strict",
    description: "Explicit inclusive start and exclusive end UTC timestamps.",
  },
]);

export function isSimulatedWaterPlant(plantId) {
  return normalizePlantId(plantId) === SYNTHETIC_WATER_PLANT_ID;
}

export function sortWaterMeters(meters = []) {
  if (!Array.isArray(meters)) {
    return [];
  }
  return [...meters].sort((left, right) => {
    const leftId = String(left?.meterId ?? "");
    const rightId = String(right?.meterId ?? "");
    return leftId.localeCompare(rightId, undefined, {
      numeric: true,
      sensitivity: "base",
    });
  });
}

export function resolveWaterCohortIds(registeredMeters = [], cohortType) {
  const sorted = sortWaterMeters(registeredMeters);
  if (sorted.length === 0) {
    return [];
  }

  if (cohortType === "fresh_incomers") {
    const explicit = sorted
      .filter(
        (meter) =>
          meter.meterRole === "fresh_incomer" ||
          meter.includeInPlantTotal === true,
      )
      .map((meter) => meter.meterId);
    if (explicit.length > 0) {
      return explicit;
    }
    return sorted
      .filter((meter) => WATER_FRESH_INCOMER_IDS.includes(meter.meterId))
      .map((meter) => meter.meterId);
  }

  if (cohortType === "gross_consumers") {
    const explicit = sorted
      .filter(
        (meter) =>
          meter.meterRole === "area_consumer" &&
          meter.meterRole !== "sub_feeder" &&
          !meter.parentMeterId,
      )
      .map((meter) => meter.meterId);
    if (explicit.length > 0) {
      return explicit;
    }
    return sorted
      .filter((meter) => WATER_GROSS_CONSUMER_IDS.includes(meter.meterId))
      .map((meter) => meter.meterId);
  }

  return [];
}

/**
 * Detect hierarchy / cross-tier overlaps in a multi-meter Water selection
 * so the dashboard never silently presents double-counted totals.
 */
export function assessWaterSelectionDoubleCounting({
  selectedMeterIds = [],
  metersById = {},
} = {}) {
  const ids = Array.isArray(selectedMeterIds)
    ? Array.from(new Set(selectedMeterIds.map((id) => String(id).trim()).filter(Boolean)))
    : [];

  if (ids.length <= 1) {
    return {
      hasOverlap: false,
      hasParentChildOverlap: false,
      hasCrossTierOverlap: false,
      overlappingPairs: [],
      title: "",
      message: "",
    };
  }

  const selectedSet = new Set(ids);
  const overlappingPairs = [];
  const hasIncomer = ids.some((id) => {
    const meter = metersById[id];
    return (
      meter?.meterRole === "fresh_incomer" ||
      meter?.includeInPlantTotal === true
    );
  });
  const hasDownstream = ids.some((id) => {
    const meter = metersById[id];
    return (
      meter?.meterRole === "area_consumer" ||
      meter?.meterRole === "sub_feeder" ||
      (meter?.scopeType === "area" && meter?.includeInPlantTotal === false)
    );
  });

  for (const id of ids) {
    const meter = metersById[id];
    const parentId = meter?.parentMeterId ? String(meter.parentMeterId) : "";
    if (parentId && selectedSet.has(parentId)) {
      overlappingPairs.push([id, parentId]);
    }
  }

  const hasParentChildOverlap = overlappingPairs.length > 0;
  const hasCrossTierOverlap = hasIncomer && hasDownstream;
  const hasOverlap = hasParentChildOverlap || hasCrossTierOverlap;

  if (!hasOverlap) {
    return {
      hasOverlap: false,
      hasParentChildOverlap: false,
      hasCrossTierOverlap: false,
      overlappingPairs: [],
      title: "",
      message: "",
    };
  }

  const reasons = [];
  if (hasParentChildOverlap) {
    const pairsText = overlappingPairs
      .map(([child, parent]) => `#${child} feeds #${parent}`)
      .join(", ");
    reasons.push(
      `Parent/child overlap detected (${pairsText}): sub-feeder volume is already measured inside its parent meter.`,
    );
  }
  if (hasCrossTierOverlap) {
    reasons.push(
      "Cross-tier overlap detected: fresh incomers (supply side) and downstream consumers measure the same plant water twice if summed together.",
    );
  }

  return {
    hasOverlap: true,
    hasParentChildOverlap,
    hasCrossTierOverlap,
    overlappingPairs,
    title: "Double-counting safeguard active",
    message: reasons.join(" "),
  };
}

export function estimateWaterSeriesPoints({
  startTimeUtc,
  endTimeUtc,
  meterCount = 1,
  samplingIntervalSeconds = WATER_SYNTHETIC_SPAN.samplingIntervalSeconds,
} = {}) {
  const startMs = Date.parse(String(startTimeUtc ?? ""));
  const endMs = Date.parse(String(endTimeUtc ?? ""));
  const safeMeters = Math.max(0, Number(meterCount) || 0);
  if (
    Number.isNaN(startMs) ||
    Number.isNaN(endMs) ||
    endMs <= startMs ||
    safeMeters === 0
  ) {
    return {
      estimatedPoints: 0,
      exceedsLimit: false,
      limit: MAX_TELEMETRY_SERIES_LIMIT,
    };
  }
  const slots = Math.ceil((endMs - startMs) / (samplingIntervalSeconds * 1000));
  const estimatedPoints = slots * safeMeters;
  return {
    estimatedPoints,
    exceedsLimit: estimatedPoints > MAX_TELEMETRY_SERIES_LIMIT,
    limit: MAX_TELEMETRY_SERIES_LIMIT,
  };
}

export function formatWaterValue(value, unitSymbol = "", decimals = 3) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Unavailable";
  }
  const formatted = formatNumber(value, decimals);
  return unitSymbol ? `${formatted} ${unitSymbol}` : formatted;
}

export function formatWaterWindowSummary(startTimeUtc, endTimeUtc) {
  const cleanStart = startTimeUtc || WATER_SYNTHETIC_SPAN.startTimeUtc;
  const cleanEnd = endTimeUtc || WATER_SYNTHETIC_SPAN.endTimeUtc;
  return {
    utcRange: `${cleanStart} to ${cleanEnd}`,
    istRange: `${formatTimestamp(cleanStart)} – ${formatTimestamp(cleanEnd)}`,
  };
}

export function validateWaterWindowSelection(
  startTimeUtc,
  endTimeUtc,
  { clampToSyntheticSpan = false } = {},
) {
  const cleanStart = typeof startTimeUtc === "string" ? startTimeUtc.trim() : "";
  const cleanEnd = typeof endTimeUtc === "string" ? endTimeUtc.trim() : "";
  if (!cleanStart || !cleanEnd) {
    return {
      isValid: false,
      error: "Both UTC start and end timestamps are required.",
    };
  }

  const normalizeIso = (raw) =>
    raw.endsWith("Z")
      ? raw
      : raw.length === 16
        ? `${raw}:00Z`
        : `${raw}Z`;

  const startMs = Date.parse(normalizeIso(cleanStart));
  const endMs = Date.parse(normalizeIso(cleanEnd));
  if (Number.isNaN(startMs) || Number.isNaN(endMs)) {
    return {
      isValid: false,
      error: "Enter valid UTC ISO timestamps.",
    };
  }
  if (startMs >= endMs) {
    return {
      isValid: false,
      error: "Start timestamp must precede end timestamp.",
    };
  }

  if (!clampToSyntheticSpan) {
    return {
      isValid: true,
      startTimeUtc: new Date(startMs).toISOString(),
      endTimeUtc: new Date(endMs).toISOString(),
      wasClamped: false,
      error: null,
    };
  }

  const minMs = Date.parse(WATER_SYNTHETIC_SPAN.startTimeUtc);
  const maxMs = Date.parse(WATER_SYNTHETIC_SPAN.endTimeUtc);
  if (endMs <= minMs || startMs >= maxMs) {
    return {
      isValid: false,
      error: `Selected range is outside the synthetic Water span (${WATER_SYNTHETIC_SPAN.startTimeUtc} to ${WATER_SYNTHETIC_SPAN.endTimeUtc}).`,
    };
  }

  const clampedStart = Math.max(startMs, minMs);
  const clampedEnd = Math.min(endMs, maxMs);
  return {
    isValid: true,
    startTimeUtc: new Date(clampedStart).toISOString(),
    endTimeUtc: new Date(clampedEnd).toISOString(),
    wasClamped: clampedStart !== startMs || clampedEnd !== endMs,
    error: null,
  };
}

function getSeriesEntryForMeter(seriesByParameter, parameterCode, meterId, mode) {
  const paramResult = seriesByParameter?.[parameterCode];
  if (!paramResult) {
    return {
      points: [],
      summary: summarizeTelemetrySeries([]),
      unitSymbol: null,
      hasMore: false,
    };
  }

  if (mode === "multi_meter" || Array.isArray(paramResult.meters)) {
    const match = (paramResult.meters ?? []).find(
      (item) => String(item.meterId) === String(meterId),
    );
    return {
      points: match?.points ?? [],
      summary: match?.summary ?? summarizeTelemetrySeries(match?.points),
      unitSymbol: match?.unitSymbol ?? match?.unitCode ?? null,
      hasMore: Boolean(paramResult.hasMore),
    };
  }

  return {
    points: paramResult.points ?? [],
    summary: paramResult.summary ?? summarizeTelemetrySeries(paramResult.points),
    unitSymbol: paramResult.unitSymbol ?? paramResult.unitCode ?? null,
    hasMore: Boolean(paramResult.hasMore),
  };
}

export function buildWaterKpiCardsData({
  seriesByParameter = {},
  focusMeterId = "",
  mode = "single_meter",
} = {}) {
  const flowEntry = focusMeterId
    ? getSeriesEntryForMeter(
        seriesByParameter,
        WATER_FLOW_RATE_PARAMETER_CODE,
        focusMeterId,
        mode,
      )
    : getSeriesEntryForMeter({}, WATER_FLOW_RATE_PARAMETER_CODE, "", mode);

  const volEntry = focusMeterId
    ? getSeriesEntryForMeter(
        seriesByParameter,
        WATER_TOTAL_VOLUME_PARAMETER_CODE,
        focusMeterId,
        mode,
      )
    : getSeriesEntryForMeter({}, WATER_TOTAL_VOLUME_PARAMETER_CODE, "", mode);

  const flowSum = flowEntry.summary;
  const volSum = volEntry.summary;

  return {
    latestFlow: {
      value: flowSum.latestValue,
      unit: flowEntry.unitSymbol || "KL/hr",
      timestampUtc: flowSum.latestPoint?.timestampUtc ?? null,
      qualityStatus: flowSum.latestPoint?.qualityStatus ?? null,
      validCount: flowSum.validCount,
    },
    flowWindowStats: {
      average: flowSum.average,
      minimum: flowSum.minimum,
      maximum: flowSum.maximum,
      unit: flowEntry.unitSymbol || "KL/hr",
      validCount: flowSum.validCount,
    },
    latestTotalizer: {
      value: volSum.latestValue,
      unit: volEntry.unitSymbol || "KL",
      timestampUtc: volSum.latestPoint?.timestampUtc ?? null,
      qualityStatus: volSum.latestPoint?.qualityStatus ?? null,
      validCount: volSum.validCount,
    },
    hasTruncatedSeries: Boolean(flowEntry.hasMore || volEntry.hasMore),
  };
}

export function buildWaterComparisonRows({
  selectedMeterIds = [],
  metersById = {},
  seriesByParameter = {},
  mode = "multi_meter",
} = {}) {
  return (Array.isArray(selectedMeterIds) ? selectedMeterIds : []).map((meterId) => {
    const meter = metersById[meterId] ?? null;
    const flow = getSeriesEntryForMeter(
      seriesByParameter,
      WATER_FLOW_RATE_PARAMETER_CODE,
      meterId,
      mode,
    );
    const vol = getSeriesEntryForMeter(
      seriesByParameter,
      WATER_TOTAL_VOLUME_PARAMETER_CODE,
      meterId,
      mode,
    );
    return {
      meterId,
      meterName: meter?.meterName ?? meterId,
      meterRole: meter?.meterRole ?? "",
      parentMeterId: meter?.parentMeterId ?? null,
      includeInPlantTotal: Boolean(meter?.includeInPlantTotal),
      latestFlowRate: flow.summary.latestValue,
      averageFlowRate: flow.summary.average,
      minFlowRate: flow.summary.minimum,
      maxFlowRate: flow.summary.maximum,
      flowUnit: flow.unitSymbol || "KL/hr",
      latestTotalVolume: vol.summary.latestValue,
      totalUnit: vol.unitSymbol || "KL",
      validFlowCount: flow.summary.validCount,
      latestTimestampUtc:
        flow.summary.latestPoint?.timestampUtc ??
        vol.summary.latestPoint?.timestampUtc ??
        null,
    };
  });
}

export function resolveWaterLedgerEndUtc(endTimeUtc) {
  if (endTimeUtc === WATER_SYNTHETIC_SPAN.completeConsumptionEndUtc) {
    return WATER_SYNTHETIC_SPAN.endTimeUtc;
  }
  return endTimeUtc;
}
