import { ApiError, requestJson } from "./client.js";
import {
  parseMeasurementValue,
  SUPPORTED_QUALITY_STATUSES,
} from "./electricityMeasurements.js";

export const PLANT_2011_ID = "2011";
export const METERS_PATH = "/api/v1/meters";
export const TELEMETRY_BASE_PATH = "/api/v1/telemetry";

export const DEFAULT_METERS_PAGE_SIZE = 100;
export const MAX_METERS_PAGE_SIZE = 500;
export const DEFAULT_METERS_MAX_PAGES = 20;

export const DEFAULT_TELEMETRY_SERIES_LIMIT = 1000;
export const MAX_TELEMETRY_SERIES_LIMIT = 5000;

/**
 * Approved Wave 1 historical dataset bounds for Plant 2011:
 * Observations span 2026-12-20T08:00:00Z through 2026-12-21T07:08:26Z.
 * Because the series API uses half-open bounds [start_time_utc, end_time_utc),
 * endTimeUtc is 2026-12-21T07:08:27Z so the final snapshot is included.
 */
export const PLANT_2011_HISTORICAL_WINDOW = Object.freeze({
  startTimeUtc: "2026-12-20T07:08:26Z",
  endTimeUtc: "2026-12-21T07:08:27Z",
  firstSampleUtc: "2026-12-20T08:00:00Z",
  lastSampleUtc: "2026-12-21T07:08:26Z",
});

export const APPROVED_PLANT_2011_PARAMETERS = Object.freeze([
  {
    parameterCode: "active_power",
    label: "Active Power",
    unitCode: "kW",
    unitSymbol: "kW",
  },
  {
    parameterCode: "reactive_power",
    label: "Reactive Power",
    unitCode: "kVAr",
    unitSymbol: "kVAr",
  },
  {
    parameterCode: "apparent_power",
    label: "Apparent Power",
    unitCode: "kVA",
    unitSymbol: "kVA",
  },
  {
    parameterCode: "power_factor",
    label: "Power Factor",
    unitCode: "ratio",
    unitSymbol: "ratio",
  },
  {
    parameterCode: "frequency",
    label: "Frequency",
    unitCode: "Hz",
    unitSymbol: "Hz",
  },
  {
    parameterCode: "current",
    label: "Current",
    unitCode: "A",
    unitSymbol: "A",
  },
  {
    parameterCode: "voltage_p2n",
    label: "Phase-to-Neutral Voltage",
    unitCode: "V",
    unitSymbol: "V",
  },
  {
    parameterCode: "voltage_p2p",
    label: "Phase-to-Phase Voltage",
    unitCode: "V",
    unitSymbol: "V",
  },
]);

export const APPROVED_PLANT_2011_PARAMETER_CODES = Object.freeze(
  APPROVED_PLANT_2011_PARAMETERS.map((item) => item.parameterCode),
);

function requireNonEmptyText(rawValue, label) {
  const cleaned = typeof rawValue === "string" ? rawValue.trim() : "";
  if (!cleaned) {
    throw new Error(`${label} is required.`);
  }
  return cleaned;
}

function requireValidIsoTimestamp(rawValue, label) {
  const cleaned = requireNonEmptyText(rawValue, label);
  const parsedMs = Date.parse(cleaned);
  if (Number.isNaN(parsedMs)) {
    throw new RangeError(`${label} must be a valid ISO-8601 timestamp.`);
  }
  return { iso: cleaned, ms: parsedMs };
}

function validateWindowBounds(startTimeUtc, endTimeUtc) {
  const start = requireValidIsoTimestamp(startTimeUtc, "startTimeUtc");
  const end = requireValidIsoTimestamp(endTimeUtc, "endTimeUtc");
  if (start.ms >= end.ms) {
    throw new RangeError("startTimeUtc must precede endTimeUtc.");
  }
  return {
    startTimeUtc: start.iso,
    endTimeUtc: end.iso,
  };
}

function validateSeriesLimit(limit) {
  if (
    typeof limit !== "number" ||
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > MAX_TELEMETRY_SERIES_LIMIT
  ) {
    throw new RangeError(
      `limit must be an integer between 1 and ${MAX_TELEMETRY_SERIES_LIMIT}.`,
    );
  }
  return limit;
}

function normalizeQualityStatus(rawStatus) {
  return SUPPORTED_QUALITY_STATUSES.has(rawStatus) ? rawStatus : "unknown";
}

function compareMeterIds(leftId, rightId) {
  return String(leftId).localeCompare(String(rightId), undefined, {
    numeric: true,
    sensitivity: "base",
  });
}

export function buildHistoricalWindowFromLatest(latestTimestampUtc, hours = 24) {
  const cleaned = requireNonEmptyText(
    latestTimestampUtc,
    "latestTimestampUtc",
  );
  const latestMs = Date.parse(cleaned);
  if (Number.isNaN(latestMs)) {
    throw new RangeError("latestTimestampUtc must be a valid ISO-8601 timestamp.");
  }
  if (typeof hours !== "number" || !Number.isFinite(hours) || hours <= 0) {
    throw new RangeError("hours must be a positive number.");
  }

  const endMs = latestMs + 1000;
  const startMs = latestMs - hours * 60 * 60 * 1000;
  return {
    startTimeUtc: new Date(startMs).toISOString(),
    endTimeUtc: new Date(endMs).toISOString(),
  };
}

export function normalizeRegisteredMeter(record) {
  if (
    !record ||
    typeof record !== "object" ||
    typeof record.meter_id !== "string" ||
    typeof record.meter_name !== "string"
  ) {
    throw new ApiError("Unexpected meter record format from meters API.");
  }

  return {
    meterId: record.meter_id,
    meterCode: record.meter_code ?? null,
    meterName: record.meter_name,
    utilityType: record.utility_type ?? "electricity",
    scopeType: record.scope_type ?? "area",
    meterRole: record.meter_role ?? null,
    plantId: record.plant_id,
    areaId: record.area_id ?? null,
    parentMeterId: record.parent_meter_id ?? null,
    includeInPlantTotal: Boolean(record.include_in_plant_total),
    isActive: Boolean(record.is_active),
    createdAt: record.created_at ?? null,
    updatedAt: record.updated_at ?? null,
  };
}

export function normalizeTelemetrySamplePoint(point) {
  if (!point || typeof point !== "object") {
    throw new ApiError("Unexpected telemetry sample format from telemetry API.");
  }

  const timestampMs = Date.parse(point.timestamp_utc);
  if (typeof point.timestamp_utc !== "string" || Number.isNaN(timestampMs)) {
    throw new ApiError("Telemetry sample is missing a valid timestamp_utc.");
  }

  const hasRawValue = point.value !== null && point.value !== undefined;
  const numericValue = parseMeasurementValue(point.value);
  const isInvalidNumeric = hasRawValue && numericValue === null;

  return {
    sampleId: point.sample_id ?? null,
    meterParameterId: point.meter_parameter_id ?? null,
    plantId: point.plant_id ?? "",
    plantName: point.plant_name ?? "",
    meterId: point.meter_id ?? "",
    meterName: point.meter_name ?? "",
    parameterCode: point.parameter_code ?? "",
    parameterDisplayName: point.parameter_display_name ?? "",
    value: numericValue,
    rawValueText:
      point.value === null || point.value === undefined
        ? null
        : String(point.value),
    unitCode: point.unit_code ?? "",
    unitSymbol: point.unit_symbol ?? point.unit_code ?? "",
    timestampUtc: point.timestamp_utc,
    timestampMs,
    qualityStatus: isInvalidNumeric
      ? "invalid"
      : normalizeQualityStatus(point.quality_status),
    resolutionStatus: point.resolution_status ?? "",
    isConflicted: Boolean(point.is_conflicted),
    isUsableForOfficialKpi: Boolean(point.is_usable_for_official_kpi) && !isInvalidNumeric,
    sourceId: point.source_id ?? "",
    lastJobId: point.last_job_id ?? null,
  };
}

export function summarizeTelemetrySeries(points = []) {
  const validPoints = (Array.isArray(points) ? points : []).filter(
    (point) =>
      point &&
      point.isUsableForOfficialKpi &&
      Number.isFinite(point.value),
  );

  if (validPoints.length === 0) {
    return {
      latestPoint: null,
      latestValue: null,
      average: null,
      minimum: null,
      maximum: null,
      validCount: 0,
    };
  }

  let latestPoint = validPoints[0];
  let sum = 0;
  let minimum = validPoints[0].value;
  let maximum = validPoints[0].value;

  for (const point of validPoints) {
    sum += point.value;
    if (point.value < minimum) {
      minimum = point.value;
    }
    if (point.value > maximum) {
      maximum = point.value;
    }
    if (point.timestampMs >= latestPoint.timestampMs) {
      latestPoint = point;
    }
  }

  return {
    latestPoint,
    latestValue: latestPoint.value,
    average: sum / validPoints.length,
    minimum,
    maximum,
    validCount: validPoints.length,
  };
}

/**
 * Retrieve registered meters for a plant from GET /api/v1/meters.
 */
export async function fetchPlantMeters({
  plantId = PLANT_2011_ID,
  utilityType = "electricity",
  isActive = true,
  limit = DEFAULT_METERS_PAGE_SIZE,
  maxPages = DEFAULT_METERS_MAX_PAGES,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanUtility =
    typeof utilityType === "string" && utilityType.trim()
      ? utilityType.trim()
      : undefined;
  const pageSize = Math.min(
    Math.max(1, Number.isInteger(limit) ? limit : DEFAULT_METERS_PAGE_SIZE),
    MAX_METERS_PAGE_SIZE,
  );

  const items = [];
  let offset = 0;
  let pageCount = 0;
  let hasMore;
  let total;

  do {
    const response = await requestJson(METERS_PATH, {
      query: {
        plant_id: cleanPlantId,
        utility_type: cleanUtility,
        is_active: isActive,
        limit: pageSize,
        offset,
      },
      signal,
      baseUrl,
      fetchImpl,
    });

    if (!response || !Array.isArray(response.items)) {
      throw new ApiError("Unexpected response format from meters API.");
    }

    items.push(...response.items.map(normalizeRegisteredMeter));
    total = typeof response.total === "number" ? response.total : items.length;
    hasMore = Boolean(response.has_more);
    offset += response.items.length;
    pageCount += 1;
  } while (hasMore && pageCount < maxPages && offset < total);

  items.sort((left, right) => compareMeterIds(left.meterId, right.meterId));

  return {
    plantId: cleanPlantId,
    items,
    total,
    hasMore,
  };
}

/**
 * Retrieve the latest official-KPI-eligible canonical reading for one meter and parameter.
 */
export async function fetchLatestTelemetryReading({
  plantId = PLANT_2011_ID,
  meterId,
  parameterCode,
  allowNotFound = false,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanMeterId = requireNonEmptyText(meterId, "meterId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/meters/${encodeURIComponent(cleanMeterId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/latest`;

  try {
    const response = await requestJson(path, {
      signal,
      baseUrl,
      fetchImpl,
    });
    return normalizeTelemetrySamplePoint(response);
  } catch (error) {
    if (allowNotFound && error instanceof ApiError && error.status === 404) {
      return null;
    }
    throw error;
  }
}

/**
 * Retrieve chronologically ordered historical telemetry for one meter and parameter.
 */
export async function fetchTelemetryTimeSeries({
  plantId = PLANT_2011_ID,
  meterId,
  parameterCode,
  startTimeUtc,
  endTimeUtc,
  limit = DEFAULT_TELEMETRY_SERIES_LIMIT,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanMeterId = requireNonEmptyText(meterId, "meterId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");
  const bounds = validateWindowBounds(startTimeUtc, endTimeUtc);
  const validatedLimit = validateSeriesLimit(limit);

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/meters/${encodeURIComponent(cleanMeterId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/series`;

  const response = await requestJson(path, {
    query: {
      start_time_utc: bounds.startTimeUtc,
      end_time_utc: bounds.endTimeUtc,
      limit: validatedLimit,
    },
    signal,
    baseUrl,
    fetchImpl,
  });

  if (!response || !Array.isArray(response.points)) {
    throw new ApiError("Unexpected response format from telemetry time-series API.");
  }

  const points = response.points
    .map(normalizeTelemetrySamplePoint)
    .sort((left, right) => left.timestampMs - right.timestampMs);

  return {
    plantId: response.plant_id ?? cleanPlantId,
    plantName: response.plant_name ?? "",
    meterId: response.meter_id ?? cleanMeterId,
    meterName: response.meter_name ?? "",
    parameterCode: response.parameter_code ?? cleanParamCode,
    parameterDisplayName: response.parameter_display_name ?? "",
    unitCode: response.unit_code ?? null,
    unitSymbol: response.unit_symbol ?? response.unit_code ?? null,
    startTimeUtc: response.start_time_utc ?? bounds.startTimeUtc,
    endTimeUtc: response.end_time_utc ?? bounds.endTimeUtc,
    limit: typeof response.limit === "number" ? response.limit : validatedLimit,
    returnedCount:
      typeof response.returned_count === "number"
        ? response.returned_count
        : points.length,
    hasMore: Boolean(response.has_more),
    points,
    summary: summarizeTelemetrySeries(points),
  };
}

/**
 * Retrieve chronologically ordered historical telemetry across multiple meters for one parameter.
 */
export async function fetchMultiMeterTelemetrySeries({
  plantId = PLANT_2011_ID,
  parameterCode,
  startTimeUtc,
  endTimeUtc,
  meterIds,
  limit = MAX_TELEMETRY_SERIES_LIMIT,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");
  const bounds = validateWindowBounds(startTimeUtc, endTimeUtc);
  const validatedLimit = validateSeriesLimit(limit);

  let normalizedMeterIds;
  if (Array.isArray(meterIds)) {
    const cleaned = Array.from(
      new Set(
        meterIds
          .map((item) => (item === null || item === undefined ? "" : String(item).trim()))
          .filter(Boolean),
      ),
    );
    normalizedMeterIds = cleaned.length > 0 ? cleaned : undefined;
  }

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/series`;

  const response = await requestJson(path, {
    query: {
      meter_ids: normalizedMeterIds,
      start_time_utc: bounds.startTimeUtc,
      end_time_utc: bounds.endTimeUtc,
      limit: validatedLimit,
    },
    signal,
    baseUrl,
    fetchImpl,
  });

  if (!response || !Array.isArray(response.meters)) {
    throw new ApiError(
      "Unexpected response format from multi-meter telemetry series API.",
    );
  }

  const meters = response.meters.map((item) => {
    const points = Array.isArray(item.points)
      ? item.points
          .map(normalizeTelemetrySamplePoint)
          .sort((left, right) => left.timestampMs - right.timestampMs)
      : [];
    return {
      meterId: item.meter_id,
      meterName: item.meter_name ?? "",
      meterParameterId: item.meter_parameter_id ?? null,
      unitCode: item.unit_code ?? null,
      unitSymbol: item.unit_symbol ?? item.unit_code ?? null,
      returnedCount:
        typeof item.returned_count === "number" ? item.returned_count : points.length,
      points,
      summary: summarizeTelemetrySeries(points),
    };
  });

  return {
    plantId: response.plant_id ?? cleanPlantId,
    plantName: response.plant_name ?? "",
    parameterCode: response.parameter_code ?? cleanParamCode,
    parameterDisplayName: response.parameter_display_name ?? "",
    startTimeUtc: response.start_time_utc ?? bounds.startTimeUtc,
    endTimeUtc: response.end_time_utc ?? bounds.endTimeUtc,
    limit: typeof response.limit === "number" ? response.limit : validatedLimit,
    totalReturned:
      typeof response.total_returned === "number"
        ? response.total_returned
        : meters.reduce((acc, m) => acc + m.points.length, 0),
    hasMore: Boolean(response.has_more),
    meters,
  };
}
