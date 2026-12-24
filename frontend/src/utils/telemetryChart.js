import { formatNumber } from "./formatters.js";

const DISPLAY_TIME_ZONE = "Asia/Kolkata";
const ONE_HOUR_MS = 60 * 60 * 1000;
const GAP_MIN_STEP_MS = 5 * 60 * 1000;
const GAP_MULTIPLIER = 1.75;

export const METER_SERIES_COLORS = Object.freeze([
  "#3478d6",
  "#c17a21",
  "#7863c8",
  "#1593a2",
  "#2e8b57",
  "#b84a62",
  "#5a6b82",
  "#8b5cf6",
]);

function medianPositiveDeltaMs(timestampsMs) {
  const deltas = [];
  for (let index = 1; index < timestampsMs.length; index += 1) {
    const delta = timestampsMs[index] - timestampsMs[index - 1];
    if (Number.isFinite(delta) && delta > 0) {
      deltas.push(delta);
    }
  }
  if (deltas.length === 0) {
    return null;
  }
  deltas.sort((left, right) => left - right);
  return deltas[Math.floor((deltas.length - 1) / 2)];
}

/**
 * Compute Y-axis domain for Recharts without ever clamping negative readings to zero.
 * When any finite value is negative, the lower bound stays strictly below minimumValue.
 */
export function computeYAxisDomain(numericValues, thresholds = null) {
  const finiteValues = (Array.isArray(numericValues) ? numericValues : []).filter(
    (value) => typeof value === "number" && Number.isFinite(value),
  );
  const domainInputs = [...finiteValues];

  if (thresholds && typeof thresholds === "object") {
    if (typeof thresholds.low === "number" && Number.isFinite(thresholds.low)) {
      domainInputs.push(thresholds.low);
    }
    if (typeof thresholds.high === "number" && Number.isFinite(thresholds.high)) {
      domainInputs.push(thresholds.high);
    }
  }

  if (domainInputs.length === 0) {
    return ["auto", "auto"];
  }

  const minimumValue = Math.min(...domainInputs);
  const maximumValue = Math.max(...domainInputs);

  if (minimumValue === maximumValue) {
    const pad = Math.abs(maximumValue) * 0.05 || 1;
    const lower =
      minimumValue < 0
        ? minimumValue - pad
        : Math.max(0, minimumValue - pad);
    return [lower, maximumValue + pad];
  }

  const padding = (maximumValue - minimumValue) * 0.15;
  const lower =
    minimumValue < 0 ? minimumValue - padding : Math.max(0, minimumValue - padding);

  return [lower, maximumValue + padding];
}

export function formatTelemetryValue(value, parameterCode = "") {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Unavailable";
  }

  if (parameterCode === "power_factor") {
    return formatNumber(value, 4);
  }

  if (parameterCode === "frequency") {
    return formatNumber(value, 2);
  }

  if (value !== 0 && Math.abs(value) < 0.1) {
    return formatNumber(value, 4);
  }

  return formatNumber(value, 2);
}

export function formatTelemetryAxisTick(value, axisUnit = "") {
  if (!Number.isFinite(value)) {
    return "";
  }
  const abs = Math.abs(value);
  const digits = abs > 0 && abs < 2 ? 2 : abs < 10 ? 1 : 0;
  const formatted = formatNumber(value, digits);
  return axisUnit ? `${formatted} ${axisUnit}` : formatted;
}

export function formatTelemetryTickTime(value, spanHours = 24) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  const options =
    spanHours <= 36
      ? { hour: "2-digit", minute: "2-digit", hour12: false }
      : { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false };

  return new Intl.DateTimeFormat("en-GB", {
    ...options,
    timeZone: DISPLAY_TIME_ZONE,
  }).format(date);
}

function getNumericPlotValue(point) {
  const quality = point?.qualityStatus ?? point?.quality_status;
  const raw = point?.value;
  if (!["valid", "stale"].includes(quality)) {
    return null;
  }
  return typeof raw === "number" && Number.isFinite(raw) ? raw : null;
}

function extractPointTimestampMs(point) {
  if (typeof point?.timestampMs === "number" && Number.isFinite(point.timestampMs)) {
    return { timestampMs: point.timestampMs, timestamp: point.timestampUtc ?? point.timestamp };
  }
  const rawTs = point?.timestamp ?? point?.timestampUtc ?? point?.timestamp_utc;
  const parsedMs = typeof rawTs === "string" ? Date.parse(rawTs) : NaN;
  if (Number.isNaN(parsedMs)) {
    return null;
  }
  return { timestampMs: parsedMs, timestamp: rawTs };
}

/**
 * Build single-series Recharts rows from legacy readings or normalized Plant 2011 points.
 * Inserts explicit null gap placeholders across unusually wide timestamp gaps so Recharts
 * connectNulls={false} leaves visible breaks instead of interpolating across missing hours.
 */
export function buildSingleSeriesChartData(readings = [], thresholds = null) {
  const parsed = [];
  for (const reading of Array.isArray(readings) ? readings : []) {
    const tsInfo = extractPointTimestampMs(reading);
    if (!tsInfo) {
      continue;
    }
    parsed.push({
      ...reading,
      timestamp: tsInfo.timestamp,
      timestampMs: tsInfo.timestampMs,
      qualityStatus: reading.qualityStatus ?? "unknown",
      plotValue: getNumericPlotValue(reading),
      isGapPlaceholder: false,
    });
  }

  parsed.sort((left, right) => left.timestampMs - right.timestampMs);

  const timestamps = parsed.map((item) => item.timestampMs);
  const medianStep = medianPositiveDeltaMs(timestamps);
  const gapThresholdMs =
    medianStep && medianStep >= GAP_MIN_STEP_MS
      ? Math.max(medianStep * GAP_MULTIPLIER, ONE_HOUR_MS * 1.5)
      : null;

  const rows = [];
  for (let index = 0; index < parsed.length; index += 1) {
    const current = parsed[index];
    if (index > 0 && gapThresholdMs) {
      const prev = parsed[index - 1];
      const deltaMs = current.timestampMs - prev.timestampMs;
      if (deltaMs > gapThresholdMs) {
        rows.push({
          timestamp: new Date(prev.timestampMs + medianStep).toISOString(),
          timestampMs: prev.timestampMs + medianStep,
          value: null,
          plotValue: null,
          qualityStatus: "missing",
          isGapPlaceholder: true,
        });
      }
    }
    rows.push(current);
  }

  const numericValues = rows
    .map((item) => item.plotValue)
    .filter((value) => typeof value === "number" && Number.isFinite(value));

  return {
    rows,
    numericValues,
    yDomain: computeYAxisDomain(numericValues, thresholds),
    hasValues: numericValues.length > 0,
    hasNegativeValues: numericValues.some((value) => value < 0),
  };
}

/**
 * Align multiple meter series onto a shared chronological timestamp grid with honest gap markers.
 */
export function buildMultiSeriesChartData(seriesList = [], thresholds = null) {
  const normalizedSeries = (Array.isArray(seriesList) ? seriesList : []).map(
    (series, index) => {
      const key = series.seriesKey ?? `meter_${series.meterId ?? index}`;
      const color = series.color ?? METER_SERIES_COLORS[index % METER_SERIES_COLORS.length];
      const pointByTs = new Map();

      for (const point of Array.isArray(series.points) ? series.points : []) {
        const tsInfo = extractPointTimestampMs(point);
        if (!tsInfo) {
          continue;
        }
        pointByTs.set(tsInfo.timestampMs, {
          timestamp: tsInfo.timestamp,
          timestampMs: tsInfo.timestampMs,
          plotValue: getNumericPlotValue(point),
          qualityStatus: point.qualityStatus ?? "unknown",
        });
      }

      return {
        seriesKey: key,
        meterId: String(series.meterId ?? index),
        label: series.label ?? `#${series.meterId ?? index}`,
        color,
        pointByTs,
      };
    },
  );

  const uniqueTimestampsMs = Array.from(
    new Set(
      normalizedSeries.flatMap((series) => Array.from(series.pointByTs.keys())),
    ),
  ).sort((left, right) => left - right);

  const medianStep = medianPositiveDeltaMs(uniqueTimestampsMs);
  const gapThresholdMs =
    medianStep && medianStep >= GAP_MIN_STEP_MS
      ? Math.max(medianStep * GAP_MULTIPLIER, ONE_HOUR_MS * 1.5)
      : null;

  const timelineSlots = [];
  for (let index = 0; index < uniqueTimestampsMs.length; index += 1) {
    const tsMs = uniqueTimestampsMs[index];
    if (index > 0 && gapThresholdMs) {
      const prevTsMs = uniqueTimestampsMs[index - 1];
      if (tsMs - prevTsMs > gapThresholdMs) {
        timelineSlots.push({ timestampMs: prevTsMs + medianStep, isGapPlaceholder: true });
      }
    }
    timelineSlots.push({ timestampMs: tsMs, isGapPlaceholder: false });
  }

  const numericValues = [];
  const rows = timelineSlots.map((slot) => {
    let isoLabel = new Date(slot.timestampMs).toISOString();
    const row = {
      timestamp: isoLabel,
      timestampMs: slot.timestampMs,
      isGapPlaceholder: slot.isGapPlaceholder,
      qualityBySeries: {},
    };

    for (const series of normalizedSeries) {
      if (slot.isGapPlaceholder) {
        row[series.seriesKey] = null;
        row.qualityBySeries[series.seriesKey] = "missing";
        continue;
      }

      const match = series.pointByTs.get(slot.timestampMs);
      if (match) {
        isoLabel = match.timestamp;
        row[series.seriesKey] = match.plotValue;
        row.qualityBySeries[series.seriesKey] = match.qualityStatus;
        if (match.plotValue !== null) {
          numericValues.push(match.plotValue);
        }
      } else {
        row[series.seriesKey] = null;
        row.qualityBySeries[series.seriesKey] = "missing";
      }
    }

    row.timestamp = isoLabel;
    return row;
  });

  return {
    rows,
    seriesMeta: normalizedSeries.map(({ seriesKey, meterId, label, color }) => ({
      seriesKey,
      meterId,
      label,
      color,
    })),
    numericValues,
    yDomain: computeYAxisDomain(numericValues, thresholds),
    hasValues: numericValues.length > 0,
    hasNegativeValues: numericValues.some((value) => value < 0),
  };
}
