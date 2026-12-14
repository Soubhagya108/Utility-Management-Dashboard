import { ApiError, requestJson } from "./client.js";

const DISPLAY_TIME_ZONE = "Asia/Kolkata";
const DAY_IN_MS = 24 * 60 * 60 * 1000;

export const ELECTRICITY_MEASUREMENTS_PATH = "/api/v1/electricity/measurements";
export const MAX_PAGE_SIZE = 500;
export const DEFAULT_MAX_PAGES = 20;

export const SUPPORTED_QUALITY_STATUSES = new Set([
  "valid",
  "stale",
  "missing",
  "invalid",
  "offline",
]);

export const PERFORMANCE_TREND_SPECS = {
  voltage: {
    key: "voltage",
    parameter: "voltage",
    unit: "V",
    title: "Voltage trend",
  },
  current: {
    key: "current",
    parameter: "current",
    unit: "A",
    title: "Current trend",
  },
  powerFactor: {
    key: "powerFactor",
    // Backend uses snake_case parameter keys (e.g., active_power, power_factor).
    parameter: "power_factor",
    unit: "ratio",
    title: "Power factor trend",
  },
};

function getKolkataDateParts(now) {
  const date = now instanceof Date ? now : new Date(now);
  if (Number.isNaN(date.getTime())) {
    throw new RangeError("Invalid reference timestamp for reporting period.");
  }

  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);

  const byType = Object.fromEntries(
    parts.filter((part) => part.type !== "literal").map((part) => [part.type, part.value]),
  );

  return {
    year: byType.year,
    month: byType.month,
    day: byType.day,
    now: date,
  };
}

export function getReportingPeriodRange(reportingPeriod, now = new Date()) {
  const { year, month, day, now: referenceDate } = getKolkataDateParts(now);
  const todayStartMs = Date.parse(`${year}-${month}-${day}T00:00:00+05:30`);
  const endTime = referenceDate.toISOString();

  if (reportingPeriod === "Today") {
    return {
      startTime: new Date(todayStartMs).toISOString(),
      endTime,
    };
  }

  if (reportingPeriod === "Week") {
    return {
      startTime: new Date(todayStartMs - 6 * DAY_IN_MS).toISOString(),
      endTime,
    };
  }

  if (reportingPeriod === "Month") {
    return {
      startTime: new Date(`${year}-${month}-01T00:00:00+05:30`).toISOString(),
      endTime,
    };
  }

  throw new RangeError(`Unsupported reporting period: ${reportingPeriod}`);
}

export function parseMeasurementValue(rawValue) {
  if (rawValue === null || rawValue === undefined) {
    return null;
  }
  if (typeof rawValue === "boolean") {
    return null;
  }
  if (typeof rawValue === "string" && rawValue.trim() === "") {
    return null;
  }

  const parsed = typeof rawValue === "number" ? rawValue : Number(rawValue);
  return Number.isFinite(parsed) ? parsed : null;
}

export function normalizeElectricityMeasurement(record) {
  if (!record || typeof record !== "object") {
    throw new TypeError("Measurement record must be an object.");
  }

  const timestampMs = Date.parse(record.timestamp);
  if (typeof record.timestamp !== "string" || Number.isNaN(timestampMs)) {
    throw new TypeError("Measurement record must include a valid ISO timestamp.");
  }

  const hasRawNumeric = record.value !== null && record.value !== undefined;
  const parsedValue = parseMeasurementValue(record.value);
  const isInvalidNumeric = hasRawNumeric && parsedValue === null;

  const rawQuality = record.quality_status;
  const qualityStatus = isInvalidNumeric
    ? "invalid"
    : SUPPORTED_QUALITY_STATUSES.has(rawQuality)
      ? rawQuality
      : "invalid";

  return {
    id: record.id ?? null,
    plantId: record.plant_id ?? null,
    equipmentId: record.equipment_id ?? null,
    meterId: record.meter_id ?? null,
    scope: record.scope ?? null,
    parameter: record.parameter ?? "",
    value: parsedValue,
    rawValue: record.value ?? null,
    unit: record.unit ?? "",
    timestamp: record.timestamp,
    timestampMs,
    qualityStatus,
    lastCommunicationAt: record.last_communication_at ?? null,
    source: record.source ?? null,
    createdAt: record.created_at ?? null,
    isInvalidNumeric,
  };
}

function compareMeasurementsAscending(left, right) {
  if (left.timestampMs !== right.timestampMs) {
    return left.timestampMs - right.timestampMs;
  }
  const leftId = Number.isFinite(left.id) ? left.id : 0;
  const rightId = Number.isFinite(right.id) ? right.id : 0;
  return leftId - rightId;
}

export async function fetchElectricityMeasurements({
  plantId,
  equipmentId,
  meterId,
  parameter,
  qualityStatus,
  scope,
  startTime,
  endTime,
  limit = MAX_PAGE_SIZE,
  maxPages = DEFAULT_MAX_PAGES,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const pageSize = Math.min(Math.max(1, Math.trunc(limit)), MAX_PAGE_SIZE);
  const pageLimit = Math.max(1, Math.trunc(maxPages));
  const normalizedItems = [];
  let offset = 0;
  let total;

  for (let page = 0; page < pageLimit; page += 1) {
    const response = await requestJson(ELECTRICITY_MEASUREMENTS_PATH, {
      query: {
        plant_id: plantId,
        equipment_id: equipmentId,
        meter_id: meterId,
        parameter,
        quality_status: qualityStatus,
        scope,
        start_time: startTime,
        end_time: endTime,
        limit: pageSize,
        offset,
      },
      signal,
      baseUrl,
      fetchImpl,
    });

    if (!response || !Array.isArray(response.items)) {
      throw new ApiError("Unexpected response format from electricity measurements API.");
    }

    total = typeof response.total === "number" ? response.total : response.items.length;
    for (const item of response.items) {
      normalizedItems.push(normalizeElectricityMeasurement(item));
    }

    if (!response.has_more || response.items.length === 0) {
      return {
        items: normalizedItems,
        total,
      };
    }

    offset += response.items.length;
  }

  throw new ApiError(
    `Measurement query exceeded the ${maxPages}-page client safety limit.`,
  );
}

function splitByExpectedUnit(measurements, expectedUnit) {
  const matching = [];
  let unitMismatchCount = 0;

  for (const item of measurements) {
    if (item.unit === expectedUnit) {
      matching.push(item);
    } else {
      unitMismatchCount += 1;
    }
  }

  matching.sort(compareMeasurementsAscending);
  return { matching, unitMismatchCount };
}

export async function fetchPerformanceTrends({
  plantId,
  meterId,
  reportingPeriod,
  now = new Date(),
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const normalizedMeterId = typeof meterId === "string" ? meterId.trim() : "";
  const normalizedPlantId =
    typeof plantId === "string" && plantId.trim() ? plantId.trim() : undefined;

  if (!normalizedMeterId) {
    throw new Error(
      "A valid meter ID is required to fetch electricity performance trends.",
    );
  }

  const { startTime, endTime } = getReportingPeriodRange(reportingPeriod, now);
  const entries = Object.entries(PERFORMANCE_TREND_SPECS);

  const results = await Promise.all(
    entries.map(([, spec]) =>
      fetchElectricityMeasurements({
        plantId: normalizedPlantId,
        meterId: normalizedMeterId,
        parameter: spec.parameter,
        startTime,
        endTime,
        limit: MAX_PAGE_SIZE,
        signal,
        baseUrl,
        fetchImpl,
      }),
    ),
  );

  const series = {};
  const totals = {};
  const unitMismatches = {};

  entries.forEach(([key, spec], index) => {
    const { items, total } = results[index];
    const { matching, unitMismatchCount } = splitByExpectedUnit(items, spec.unit);
    series[key] = matching;
    totals[key] = total;
    unitMismatches[key] = unitMismatchCount;
  });

  return {
    meterId: normalizedMeterId,
    plantId: normalizedPlantId ?? null,
    reportingPeriod,
    startTime,
    endTime,
    series,
    totals,
    unitMismatches,
  };
}
