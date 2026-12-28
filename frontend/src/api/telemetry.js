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
export const CUMULATIVE_ENERGY_PARAMETER_CODE = "energy_consumption";
export const DEFAULT_CUMULATIVE_LEDGER_LIMIT = 100;

export const PLANT_2011_CUMULATIVE_ARCHIVE_SPAN = Object.freeze({
  startTimeUtc: "2026-12-20T08:00:00Z",
  endTimeUtc: "2026-12-21T07:08:26Z",
  ledgerEndTimeUtc: "2026-12-21T07:08:27Z",
  durationSeconds: 83306,
  defaultReferenceDateLocal: "2026-12-21",
});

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

function parseNullableDecimal(rawValue) {
  if (rawValue === null || rawValue === undefined) {
    return null;
  }
  return parseMeasurementValue(rawValue);
}

function normalizePeriodConsumptionBody(record) {
  if (!record || typeof record !== "object") {
    throw new ApiError("Unexpected response format from period consumption API.");
  }

  const normalizedStatus = String(record.status ?? "unavailable");
  const isUnavailable = normalizedStatus === "unavailable";
  const rawGenericValue = isUnavailable
    ? null
    : record.consumption_value !== undefined
      ? record.consumption_value
      : record.consumption_kwh;
  const rawLegacyKwh = isUnavailable ? null : record.consumption_kwh;

  return {
    meterId: String(record.meter_id ?? ""),
    meterName: String(record.meter_name ?? ""),
    meterParameterId: record.meter_parameter_id ?? null,
    unitCode: record.unit_code ?? null,
    unitSymbol: record.unit_symbol ?? record.unit_code ?? null,
    status: normalizedStatus,
    consumptionValue: parseNullableDecimal(rawGenericValue),
    consumptionValueRaw:
      rawGenericValue === null || rawGenericValue === undefined
        ? null
        : String(rawGenericValue),
    consumptionKwh: parseNullableDecimal(rawLegacyKwh),
    consumptionKwhRaw:
      rawLegacyKwh === null || rawLegacyKwh === undefined
        ? null
        : String(rawLegacyKwh),
    actualStartUtc: record.actual_start_utc ?? null,
    actualEndUtc: record.actual_end_utc ?? null,
    actualStartLocal: record.actual_start_local ?? null,
    actualEndLocal: record.actual_end_local ?? null,
    coveredSeconds:
      typeof record.covered_seconds === "number" ? record.covered_seconds : 0,
    coverageRatio: parseNullableDecimal(record.coverage_ratio) ?? 0,
    latestAvailableSampleUtc: record.latest_available_sample_utc ?? null,
    expectedIntervalSeconds: record.expected_interval_seconds ?? null,
    cadenceStatus: record.cadence_status ?? "unconfigured",
    isContinuousVerified: Boolean(record.is_continuous_verified),
    hasGapIntervals: Boolean(record.has_gap_intervals),
    gapIntervalCount:
      typeof record.gap_interval_count === "number"
        ? record.gap_interval_count
        : 0,
    gapSecondsTotal:
      typeof record.gap_seconds_total === "number"
        ? record.gap_seconds_total
        : 0,
    hasIntermediateInvalidSkipped: Boolean(
      record.has_intermediate_invalid_skipped,
    ),
    skippedInvalidSampleCount:
      typeof record.skipped_invalid_sample_count === "number"
        ? record.skipped_invalid_sample_count
        : 0,
    unverifiedSkippedSeconds:
      typeof record.unverified_skipped_seconds === "number"
        ? record.unverified_skipped_seconds
        : 0,
    unresolvedIntervalCount:
      typeof record.unresolved_interval_count === "number"
        ? record.unresolved_interval_count
        : 0,
    computedIntervalCount:
      typeof record.computed_interval_count === "number"
        ? record.computed_interval_count
        : 0,
    intervalCount:
      typeof record.interval_count === "number" ? record.interval_count : 0,
    qualityWarnings: Array.isArray(record.quality_warnings)
      ? record.quality_warnings.map((w) => String(w))
      : [],
    diagnosticCode: String(record.diagnostic_code ?? ""),
    reason: String(record.reason ?? ""),
    startingSampleId: record.starting_sample_id ?? null,
    endingSampleId: record.ending_sample_id ?? null,
    startingObservationId: record.starting_observation_id ?? null,
    endingObservationId: record.ending_observation_id ?? null,
    startingReadingValue: parseNullableDecimal(record.starting_reading_value),
    endingReadingValue: parseNullableDecimal(record.ending_reading_value),
    ingestionJobIds: Array.isArray(record.ingestion_job_ids)
      ? record.ingestion_job_ids
      : [],
  };
}

function buildPeriodConsumptionQuery({
  periodType,
  boundaryMode = "strict",
  referenceDateLocal,
  useLiveClock = false,
  startTimeUtc,
  endTimeUtc,
}) {
  const cleanPeriodType = requireNonEmptyText(periodType, "periodType");
  const cleanBoundaryMode = requireNonEmptyText(boundaryMode, "boundaryMode");

  if (cleanPeriodType === "custom") {
    const bounds = validateWindowBounds(startTimeUtc, endTimeUtc);
    return {
      period_type: "custom",
      boundary_mode: cleanBoundaryMode,
      start_time_utc: bounds.startTimeUtc,
      end_time_utc: bounds.endTimeUtc,
    };
  }

  const cleanRef =
    typeof referenceDateLocal === "string" && referenceDateLocal.trim()
      ? referenceDateLocal.trim()
      : undefined;
  if (!cleanRef && !useLiveClock) {
    throw new Error(
      "referenceDateLocal is required for relative period presets unless useLiveClock is true.",
    );
  }

  return {
    period_type: cleanPeriodType,
    boundary_mode: cleanBoundaryMode,
    reference_date_local: cleanRef,
    use_live_clock: useLiveClock ? true : undefined,
  };
}

/**
 * Retrieve single-meter cumulative energy consumption (Step E1).
 */
export async function fetchMeterPeriodConsumption({
  plantId = PLANT_2011_ID,
  meterId,
  parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE,
  periodType,
  boundaryMode = "strict",
  referenceDateLocal,
  useLiveClock = false,
  startTimeUtc,
  endTimeUtc,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanMeterId = requireNonEmptyText(meterId, "meterId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");
  const query = buildPeriodConsumptionQuery({
    periodType,
    boundaryMode,
    referenceDateLocal,
    useLiveClock,
    startTimeUtc,
    endTimeUtc,
  });

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/meters/${encodeURIComponent(cleanMeterId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/consumption`;

  const response = await requestJson(path, {
    query,
    signal,
    baseUrl,
    fetchImpl,
  });

  const body = normalizePeriodConsumptionBody(response);
  return {
    ...body,
    plantId: String(response.plant_id ?? cleanPlantId),
    plantName: String(response.plant_name ?? ""),
    timezone: String(response.timezone ?? ""),
    parameterCode: String(response.parameter_code ?? cleanParamCode),
    parameterDisplayName: String(response.parameter_display_name ?? ""),
    periodType: String(response.period_type ?? query.period_type),
    boundaryMode: String(response.boundary_mode ?? query.boundary_mode),
    periodAnchorSource: String(response.period_anchor_source ?? ""),
    referenceDateLocal: response.reference_date_local ?? null,
    requestedStartUtc: String(response.requested_start_utc ?? ""),
    requestedEndUtc: String(response.requested_end_utc ?? ""),
    requestedStartLocal: String(response.requested_start_local ?? ""),
    requestedEndLocal: String(response.requested_end_local ?? ""),
    expectedSeconds:
      typeof response.expected_seconds === "number"
        ? response.expected_seconds
        : 0,
  };
}

/**
 * Retrieve explicit multi-meter cumulative energy consumption (Step E2).
 * Keeps plant_total_kwh null (blocked_pending_sld).
 */
export async function fetchMultiMeterPeriodConsumption({
  plantId = PLANT_2011_ID,
  parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE,
  meterIds,
  periodType,
  boundaryMode = "strict",
  referenceDateLocal,
  useLiveClock = false,
  startTimeUtc,
  endTimeUtc,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");
  const normalizedMeterIds = Array.isArray(meterIds)
    ? Array.from(
        new Set(
          meterIds
            .map((id) => (id === null || id === undefined ? "" : String(id).trim()))
            .filter(Boolean),
        ),
      )
    : [];
  if (normalizedMeterIds.length === 0) {
    throw new Error("meterIds must contain at least one meter ID.");
  }

  const query = {
    ...buildPeriodConsumptionQuery({
      periodType,
      boundaryMode,
      referenceDateLocal,
      useLiveClock,
      startTimeUtc,
      endTimeUtc,
    }),
    meter_ids: normalizedMeterIds,
  };

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/consumption`;

  const response = await requestJson(path, {
    query,
    signal,
    baseUrl,
    fetchImpl,
  });

  if (!response || !Array.isArray(response.meters)) {
    throw new ApiError(
      "Unexpected response format from multi-meter period consumption API.",
    );
  }

  const normalizedMembers = response.meters.map(normalizePeriodConsumptionBody);
  const selectedTotalStatus = String(
    response.selected_meters_total_status ?? "unavailable",
  );
  const isSelectedTotalUnavailable = selectedTotalStatus === "unavailable";

  const hasExplicitUnitEnvelope = Object.prototype.hasOwnProperty.call(
    response,
    "unit_code",
  );
  let resolvedUnitCode = hasExplicitUnitEnvelope ? (response.unit_code ?? null) : null;
  let resolvedUnitSymbol = hasExplicitUnitEnvelope
    ? (response.unit_symbol ?? response.unit_code ?? null)
    : null;
  if (!hasExplicitUnitEnvelope) {
    const memberUnitCodes = Array.from(
      new Set(normalizedMembers.map((m) => m.unitCode).filter(Boolean)),
    );
    if (memberUnitCodes.length === 1) {
      resolvedUnitCode = memberUnitCodes[0];
      resolvedUnitSymbol =
        normalizedMembers.find((m) => m.unitCode === resolvedUnitCode)?.unitSymbol ??
        resolvedUnitCode;
    }
  }

  const rawPlantTotalValue =
    response.plant_total_value !== undefined
      ? response.plant_total_value
      : response.plant_total_kwh;
  const rawSelectedTotalValue = isSelectedTotalUnavailable
    ? null
    : response.selected_meters_total_value !== undefined
      ? response.selected_meters_total_value
      : response.selected_meters_total_kwh;
  const rawSelectedTotalKwh = isSelectedTotalUnavailable
    ? null
    : response.selected_meters_total_kwh;

  return {
    plantId: String(response.plant_id ?? cleanPlantId),
    plantName: String(response.plant_name ?? ""),
    timezone: String(response.timezone ?? ""),
    parameterCode: String(response.parameter_code ?? cleanParamCode),
    parameterDisplayName: String(response.parameter_display_name ?? ""),
    unitCode: resolvedUnitCode,
    unitSymbol: resolvedUnitSymbol,
    periodType: String(response.period_type ?? query.period_type),
    boundaryMode: String(response.boundary_mode ?? query.boundary_mode),
    periodAnchorSource: String(response.period_anchor_source ?? ""),
    referenceDateLocal: response.reference_date_local ?? null,
    requestedStartUtc: String(response.requested_start_utc ?? ""),
    requestedEndUtc: String(response.requested_end_utc ?? ""),
    requestedStartLocal: String(response.requested_start_local ?? ""),
    requestedEndLocal: String(response.requested_end_local ?? ""),
    expectedSeconds:
      typeof response.expected_seconds === "number"
        ? response.expected_seconds
        : 0,
    requestedMeterIds: Array.isArray(response.requested_meter_ids)
      ? response.requested_meter_ids.map((m) => String(m))
      : normalizedMeterIds,
    plantTotalValue: parseNullableDecimal(rawPlantTotalValue),
    plantTotalKwh: parseNullableDecimal(response.plant_total_kwh),
    plantTotalStatus: String(
      response.plant_total_status ?? "blocked_pending_sld",
    ),
    plantTotalReason: String(response.plant_total_reason ?? ""),
    selectedMetersTotalValue: parseNullableDecimal(rawSelectedTotalValue),
    selectedMetersTotalKwh: parseNullableDecimal(rawSelectedTotalKwh),
    selectedMetersTotalStatus: selectedTotalStatus,
    selectedMetersIsContinuousVerified: Boolean(
      response.selected_meters_is_continuous_verified,
    ),
    selectedMetersHasGapIntervals: Boolean(
      response.selected_meters_has_gap_intervals,
    ),
    selectedMetersHierarchyVerified: Boolean(
      response.selected_meters_hierarchy_verified,
    ),
    selectedMetersQualityWarnings: Array.isArray(
      response.selected_meters_quality_warnings,
    )
      ? response.selected_meters_quality_warnings.map((w) => String(w))
      : [],
    selectedMetersTotalNote: String(
      response.selected_meters_total_note ?? "",
    ),
    requestedMeterCount:
      typeof response.requested_meter_count === "number"
        ? response.requested_meter_count
        : response.meters.length,
    completeCount:
      typeof response.complete_count === "number"
        ? response.complete_count
        : 0,
    partialCount:
      typeof response.partial_count === "number" ? response.partial_count : 0,
    unavailableCount:
      typeof response.unavailable_count === "number"
        ? response.unavailable_count
        : 0,
    meters: normalizedMembers,
  };
}

export function normalizeCumulativeIntervalItem(item) {
  if (!item || typeof item !== "object") {
    throw new ApiError(
      "Unexpected interval item format from cumulative interval ledger API.",
    );
  }

  return {
    intervalId: item.interval_id,
    meterId: String(item.meter_id ?? ""),
    meterParameterId: item.meter_parameter_id ?? null,
    parameterCode: String(item.parameter_code ?? ""),
    intervalStartUtc: item.interval_start_utc ?? null,
    intervalEndUtc: String(item.interval_end_utc ?? ""),
    durationSeconds: item.duration_seconds ?? null,
    previousValue: parseNullableDecimal(item.previous_value),
    currentValue: parseNullableDecimal(item.current_value),
    consumptionDelta: parseNullableDecimal(item.consumption_delta),
    unitCode: String(item.unit_code ?? ""),
    unitSymbol: String(item.unit_symbol ?? item.unit_code ?? ""),
    calculationStatus: String(item.calculation_status ?? ""),
    intervalClassification: String(item.interval_classification ?? ""),
    diagnosticCode: String(item.diagnostic_code ?? ""),
    diagnosticFlags: Array.isArray(item.diagnostic_flags)
      ? item.diagnostic_flags.map((f) => String(f))
      : [],
    resetApplied: Boolean(item.reset_applied),
    rolloverApplied: Boolean(item.rollover_applied),
    isUsableForPeriodTotal: Boolean(item.is_usable_for_period_total),
    isUsableForRateKpi: Boolean(item.is_usable_for_rate_kpi),
    previousSampleId: item.previous_sample_id ?? null,
    currentSampleId: item.current_sample_id ?? null,
    previousObservationId: item.previous_observation_id ?? null,
    currentObservationId: item.current_observation_id ?? null,
    ingestionJobId: item.ingestion_job_id ?? null,
    reason: String(item.reason ?? ""),
  };
}

/**
 * Retrieve keyset-paginated persisted cumulative intervals for one meter (Step E2).
 */
export async function fetchCumulativeIntervals({
  plantId = PLANT_2011_ID,
  meterId,
  parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE,
  startTimeUtc,
  endTimeUtc,
  calculationStatuses,
  standardIntervalsOnly = false,
  cursor,
  limit = DEFAULT_CUMULATIVE_LEDGER_LIMIT,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyText(plantId, "plantId");
  const cleanMeterId = requireNonEmptyText(meterId, "meterId");
  const cleanParamCode = requireNonEmptyText(parameterCode, "parameterCode");
  const bounds = validateWindowBounds(startTimeUtc, endTimeUtc);
  const validatedLimit = validateSeriesLimit(limit);

  let normalizedStatuses;
  if (Array.isArray(calculationStatuses)) {
    const cleaned = Array.from(
      new Set(
        calculationStatuses
          .map((s) => (s === null || s === undefined ? "" : String(s).trim()))
          .filter(Boolean),
      ),
    );
    normalizedStatuses = cleaned.length > 0 ? cleaned : undefined;
  }

  const cleanCursor =
    typeof cursor === "string" && cursor.trim() ? cursor.trim() : undefined;

  const path =
    `${TELEMETRY_BASE_PATH}/plants/${encodeURIComponent(cleanPlantId)}` +
    `/meters/${encodeURIComponent(cleanMeterId)}` +
    `/parameters/${encodeURIComponent(cleanParamCode)}/intervals`;

  const response = await requestJson(path, {
    query: {
      start_time_utc: bounds.startTimeUtc,
      end_time_utc: bounds.endTimeUtc,
      calculation_statuses: normalizedStatuses,
      standard_intervals_only: standardIntervalsOnly ? true : undefined,
      cursor: cleanCursor,
      limit: validatedLimit,
    },
    signal,
    baseUrl,
    fetchImpl,
  });

  if (!response || !Array.isArray(response.intervals)) {
    throw new ApiError(
      "Unexpected response format from cumulative interval ledger API.",
    );
  }

  return {
    plantId: String(response.plant_id ?? cleanPlantId),
    plantName: String(response.plant_name ?? ""),
    timezone: String(response.timezone ?? ""),
    meterId: String(response.meter_id ?? cleanMeterId),
    meterName: String(response.meter_name ?? ""),
    meterParameterId: response.meter_parameter_id ?? null,
    parameterCode: String(response.parameter_code ?? cleanParamCode),
    parameterDisplayName: String(response.parameter_display_name ?? ""),
    unitCode: String(response.unit_code ?? ""),
    unitSymbol: String(response.unit_symbol ?? response.unit_code ?? ""),
    startTimeUtc: String(response.start_time_utc ?? bounds.startTimeUtc),
    endTimeUtc: String(response.end_time_utc ?? bounds.endTimeUtc),
    expectedIntervalSeconds: response.expected_interval_seconds ?? null,
    cadenceStatus: String(response.cadence_status ?? "unconfigured"),
    standardIntervalFilteringSupported: Boolean(
      response.standard_interval_filtering_supported,
    ),
    observedDurationsSeconds: Array.isArray(response.observed_durations_seconds)
      ? response.observed_durations_seconds
      : [],
    standardIntervalsOnly: Boolean(response.standard_intervals_only),
    calculationStatuses: Array.isArray(response.calculation_statuses)
      ? response.calculation_statuses
      : null,
    paginationMode: String(response.pagination_mode ?? "keyset_cursor"),
    limit: typeof response.limit === "number" ? response.limit : validatedLimit,
    returnedCount:
      typeof response.returned_count === "number"
        ? response.returned_count
        : response.intervals.length,
    hasMore: Boolean(response.has_more),
    nextCursor: response.next_cursor ?? null,
    qualityWarnings: Array.isArray(response.quality_warnings)
      ? response.quality_warnings.map((w) => String(w))
      : [],
    peakStandardIntervalDelta: parseNullableDecimal(
      response.peak_standard_interval_delta,
    ),
    peakStandardIntervalEndUtc: response.peak_standard_interval_end_utc ?? null,
    intervals: response.intervals.map(normalizeCumulativeIntervalItem),
  };
}
