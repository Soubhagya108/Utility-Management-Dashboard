import {
  APPROVED_PLANT_2011_PARAMETERS,
  PLANT_2011_HISTORICAL_WINDOW,
  summarizeTelemetrySeries,
} from "../api/telemetry.js";
import { formatTimestamp } from "./formatters.js";

const ARCHIVE_START_MS = Date.parse(PLANT_2011_HISTORICAL_WINDOW.startTimeUtc);
const ARCHIVE_END_MS = Date.parse(PLANT_2011_HISTORICAL_WINDOW.endTimeUtc);

export const PARAMETER_VISUAL_META = Object.freeze({
  active_power: {
    tone: "blue",
    color: "#3478d6",
    axisUnit: "kW",
  },
  reactive_power: {
    tone: "amber",
    color: "#c17a21",
    axisUnit: "kVAr",
  },
  apparent_power: {
    tone: "violet",
    color: "#7863c8",
    axisUnit: "kVA",
  },
  power_factor: {
    tone: "cyan",
    color: "#1593a2",
    axisUnit: "",
  },
  frequency: {
    tone: "slate",
    color: "#2e8b57",
    axisUnit: "Hz",
  },
  current: {
    tone: "cyan",
    color: "#0f766e",
    axisUnit: "A",
  },
  voltage_p2n: {
    tone: "blue",
    color: "#0284c7",
    axisUnit: "V",
  },
  voltage_p2p: {
    tone: "violet",
    color: "#9333ea",
    axisUnit: "V",
  },
});

export const HISTORICAL_WINDOW_PRESETS = Object.freeze([
  {
    id: "full_24h",
    label: "Full archive (24h)",
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
  },
  {
    id: "last_12h",
    label: "Last 12h",
    startTimeUtc: "2026-12-20T19:08:26Z",
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
  },
  {
    id: "last_6h",
    label: "Last 6h",
    startTimeUtc: "2026-12-21T01:08:26Z",
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
  },
  {
    id: "custom",
    label: "Custom UTC",
    startTimeUtc: null,
    endTimeUtc: null,
  },
]);

export const UNAVAILABLE_ENGINEERING_ITEMS = Object.freeze([
  {
    title: "Plant-level electrical totals & SLD",
    status: "Unavailable — awaiting confirmed SLD topology",
    detail:
      "All 31 clean meters keep include_in_plant_total=false with parent_meter_id=null; summations across meters are suppressed.",
  },
  {
    title: "Apparent energy (kVAh) & shift consumption",
    status: "Unavailable — shift & kVAh policy pending",
    detail:
      "Per-meter kWh is available via cumulative register intervals above; kVAh integration, \"7 to 7\" shift boundaries, and rollover wrapping remain deferred.",
  },
  {
    title: "MDI & contract demand utilization",
    status: "Unavailable — pending demand validation",
    detail:
      "Apparent power (kVA) is tracked per meter but is never relabeled as MDI or compared against unconfigured contract demand limits.",
  },
  {
    title: "Energy per production unit",
    status: "Unavailable — no production telemetry linked",
    detail:
      "Utility intensity ratios remain disabled until verified energy (kWh) and aligned production quantities exist.",
  },
]);

export function formatUtcInputValue(isoUtc) {
  const parsedMs = typeof isoUtc === "string" ? Date.parse(isoUtc) : NaN;
  if (Number.isNaN(parsedMs)) {
    return "";
  }
  return new Date(parsedMs).toISOString().slice(0, 19);
}

export function parseUtcInputValue(inputValue) {
  const cleaned = typeof inputValue === "string" ? inputValue.trim() : "";
  if (!cleaned) {
    return null;
  }
  const normalized = cleaned.endsWith("Z")
    ? cleaned
    : cleaned.length === 16
      ? `${cleaned}:00Z`
      : `${cleaned}Z`;
  const parsedMs = Date.parse(normalized);
  if (Number.isNaN(parsedMs)) {
    return null;
  }
  return new Date(parsedMs).toISOString();
}

/**
 * Validate a custom UTC time window against the supported Plant 2011 historical dataset.
 * Never assumes readings exist for today's clock date.
 */
export function validateHistoricalWindowSelection(startTimeUtc, endTimeUtc) {
  const startIso = parseUtcInputValue(startTimeUtc);
  const endIso = parseUtcInputValue(endTimeUtc);

  if (!startIso || !endIso) {
    return {
      isValid: false,
      error: "Both UTC start and end timestamps are required.",
    };
  }

  const startMs = Date.parse(startIso);
  const endMs = Date.parse(endIso);

  if (startMs >= endMs) {
    return {
      isValid: false,
      error: "Start timestamp must be strictly earlier than end timestamp.",
    };
  }

  if (endMs <= ARCHIVE_START_MS || startMs >= ARCHIVE_END_MS) {
    return {
      isValid: false,
      error:
        `Selected range falls outside the supported Plant 2011 historical window ` +
        `(${PLANT_2011_HISTORICAL_WINDOW.startTimeUtc} to ${PLANT_2011_HISTORICAL_WINDOW.endTimeUtc}).`,
    };
  }

  const clampedStartMs = Math.max(startMs, ARCHIVE_START_MS);
  const clampedEndMs = Math.min(endMs, ARCHIVE_END_MS);

  return {
    isValid: true,
    startTimeUtc: new Date(clampedStartMs).toISOString(),
    endTimeUtc: new Date(clampedEndMs).toISOString(),
    wasClamped: clampedStartMs !== startMs || clampedEndMs !== endMs,
    error: null,
  };
}

export function formatHistoricalWindowSummary(startTimeUtc, endTimeUtc) {
  const cleanStart = startTimeUtc ?? PLANT_2011_HISTORICAL_WINDOW.startTimeUtc;
  const cleanEnd = endTimeUtc ?? PLANT_2011_HISTORICAL_WINDOW.endTimeUtc;
  return {
    utcRange: `${cleanStart} to ${cleanEnd}`,
    istRange: `${formatTimestamp(cleanStart)} – ${formatTimestamp(cleanEnd)}`,
  };
}

export function filterMetersByQuery(meters = [], searchQuery = "") {
  const query = typeof searchQuery === "string" ? searchQuery.trim().toLowerCase() : "";
  if (!query) {
    return Array.isArray(meters) ? meters : [];
  }
  return (Array.isArray(meters) ? meters : []).filter((meter) => {
    const idText = String(meter?.meterId ?? "").toLowerCase();
    const nameText = String(meter?.meterName ?? "").toLowerCase();
    return idText.includes(query) || nameText.includes(query);
  });
}

export function toggleMeterSelection({
  currentIds = [],
  meterId,
  mode = "single",
}) {
  const cleanId =
    meterId === null || meterId === undefined ? "" : String(meterId).trim();
  if (!cleanId) {
    return Array.isArray(currentIds) ? currentIds : [];
  }

  if (mode === "single") {
    return [cleanId];
  }

  const existing = Array.isArray(currentIds) ? currentIds : [];
  if (existing.includes(cleanId)) {
    return existing.filter((id) => id !== cleanId);
  }
  return [...existing, cleanId];
}

function getMeterSeriesEntry(seriesByParameter, parameterCode, focusMeterId, mode) {
  const paramResult = seriesByParameter?.[parameterCode];
  if (!paramResult) {
    return null;
  }

  if (mode === "multi_meter" || Array.isArray(paramResult.meters)) {
    const targetMeter = (paramResult.meters ?? []).find(
      (meter) => String(meter.meterId) === String(focusMeterId),
    );
    if (!targetMeter) {
      return {
        points: [],
        summary: summarizeTelemetrySeries([]),
        unitSymbol: null,
      };
    }
    return {
      points: targetMeter.points ?? [],
      summary: targetMeter.summary ?? summarizeTelemetrySeries(targetMeter.points),
      unitSymbol: targetMeter.unitSymbol ?? targetMeter.unitCode ?? null,
    };
  }

  return {
    points: paramResult.points ?? [],
    summary: paramResult.summary ?? summarizeTelemetrySeries(paramResult.points),
    unitSymbol: paramResult.unitSymbol ?? paramResult.unitCode ?? null,
  };
}

/**
 * Derive the 5 approved per-meter KPI cards using summarizeTelemetrySeries() semantics.
 * Never sums across meters and never substitutes zeros for missing data.
 */
export function buildPlant2011KpiCards({
  seriesByParameter = {},
  focusMeterId = "",
  mode = "single_meter",
} = {}) {
  return APPROVED_PLANT_2011_PARAMETERS.map((param) => {
    const visual = PARAMETER_VISUAL_META[param.parameterCode] ?? {
      tone: "blue",
      color: "#3478d6",
      axisUnit: param.unitSymbol,
    };
    const entry = focusMeterId
      ? getMeterSeriesEntry(seriesByParameter, param.parameterCode, focusMeterId, mode)
      : null;
    const summary = entry?.summary ?? summarizeTelemetrySeries([]);
    const hasSamples = summary.validCount > 0 && summary.latestValue !== null;

    return {
      parameterCode: param.parameterCode,
      label: param.label,
      unit: entry?.unitSymbol || param.unitSymbol,
      tone: visual.tone,
      color: visual.color,
      axisUnit: visual.axisUnit,
      latestValue: hasSamples ? summary.latestValue : null,
      average: hasSamples ? summary.average : null,
      minimum: hasSamples ? summary.minimum : null,
      maximum: hasSamples ? summary.maximum : null,
      validCount: summary.validCount,
      latestTimestampUtc: summary.latestPoint?.timestampUtc ?? null,
      latestQualityStatus: summary.latestPoint?.qualityStatus ?? null,
      isAvailable: hasSamples,
    };
  });
}

/**
 * Build per-meter comparison table rows across selected meters without fabricating plant totals.
 */
export function buildMultiMeterComparisonRows({
  selectedMeterIds = [],
  metersById = {},
  seriesByParameter = {},
  mode = "multi_meter",
} = {}) {
  return (Array.isArray(selectedMeterIds) ? selectedMeterIds : []).map((meterId) => {
    const meterRecord = metersById[meterId] ?? null;
    const parameters = {};

    for (const param of APPROVED_PLANT_2011_PARAMETERS) {
      const entry = getMeterSeriesEntry(
        seriesByParameter,
        param.parameterCode,
        meterId,
        mode,
      );
      const summary = entry?.summary ?? summarizeTelemetrySeries([]);
      parameters[param.parameterCode] = {
        latestValue: summary.latestValue,
        average: summary.average,
        minimum: summary.minimum,
        maximum: summary.maximum,
        validCount: summary.validCount,
        latestTimestampUtc: summary.latestPoint?.timestampUtc ?? null,
        unit: entry?.unitSymbol || param.unitSymbol,
      };
    }

    return {
      meterId,
      meterName: meterRecord?.meterName ?? `Meter ${meterId}`,
      parameters,
    };
  });
}
