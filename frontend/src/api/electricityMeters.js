import { ApiError, requestJson } from "./client.js";
import {
  parseMeasurementValue,
  SUPPORTED_QUALITY_STATUSES,
} from "./electricityMeasurements.js";

export const ELECTRICITY_METERS_PATH = "/api/v1/electricity/meters";

function normalizeQualityStatus(rawStatus) {
  return SUPPORTED_QUALITY_STATUSES.has(rawStatus) ? rawStatus : "unknown";
}

function normalizeMeterSummary(item) {
  if (!item || typeof item !== "object" || typeof item.meter_id !== "string") {
    throw new ApiError("Unexpected meter summary format from electricity meters API.");
  }

  return {
    meterId: item.meter_id,
    plantId: item.plant_id ?? null,
    equipmentId: item.equipment_id ?? null,
    parameters: Array.isArray(item.parameters) ? item.parameters : [],
    latestTimestamp: item.latest_timestamp ?? null,
    lastCommunicationAt: item.last_communication_at ?? null,
    qualityStatus: normalizeQualityStatus(item.quality_status),
  };
}

function normalizeLatestReading(item) {
  if (!item || typeof item !== "object") {
    throw new TypeError("Latest reading record must be an object.");
  }

  const hasRawNumeric = item.value !== null && item.value !== undefined;
  const parsedValue = parseMeasurementValue(item.value);
  const isInvalidNumeric = hasRawNumeric && parsedValue === null;

  return {
    id: item.id ?? null,
    parameter: item.parameter ?? "",
    value: parsedValue,
    unit: item.unit ?? "",
    timestamp: item.timestamp ?? null,
    qualityStatus: isInvalidNumeric
      ? "invalid"
      : normalizeQualityStatus(item.quality_status),
    lastCommunicationAt: item.last_communication_at ?? null,
    source: item.source ?? null,
    createdAt: item.created_at ?? null,
  };
}

export async function fetchDiscoveredElectricityMeters({
  plantId,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const normalizedPlantId =
    typeof plantId === "string" && plantId.trim() ? plantId.trim() : undefined;

  const response = await requestJson(ELECTRICITY_METERS_PATH, {
    query: {
      plant_id: normalizedPlantId,
    },
    signal,
    baseUrl,
    fetchImpl,
  });

  if (!response || !Array.isArray(response.items)) {
    throw new ApiError("Unexpected response format from electricity meters API.");
  }

  const items = response.items.map(normalizeMeterSummary);
  return {
    items,
    total: typeof response.total === "number" ? response.total : items.length,
    unresolvedMeasurements:
      typeof response.unresolved_measurements === "number"
        ? response.unresolved_measurements
        : 0,
  };
}

export async function fetchLatestMeterReadings(
  meterId,
  { plantId, equipmentId, signal, baseUrl, fetchImpl } = {},
) {
  const normalizedMeterId = typeof meterId === "string" ? meterId.trim() : "";
  if (!normalizedMeterId) {
    throw new Error("A valid meter ID is required to fetch latest readings.");
  }

  const normalizedPlantId =
    typeof plantId === "string" && plantId.trim() ? plantId.trim() : undefined;
  const normalizedEquipmentId =
    typeof equipmentId === "string" && equipmentId.trim()
      ? equipmentId.trim()
      : undefined;

  const response = await requestJson(
    `${ELECTRICITY_METERS_PATH}/${encodeURIComponent(normalizedMeterId)}/latest`,
    {
      query: {
        plant_id: normalizedPlantId,
        equipment_id: normalizedEquipmentId,
      },
      signal,
      baseUrl,
      fetchImpl,
    },
  );

  if (!response || !Array.isArray(response.readings)) {
    throw new ApiError("Unexpected response format from latest meter readings API.");
  }

  return {
    meterId: response.meter_id ?? normalizedMeterId,
    plantId: response.plant_id ?? null,
    equipmentId: response.equipment_id ?? null,
    latestTimestamp: response.latest_timestamp ?? null,
    lastCommunicationAt: response.last_communication_at ?? null,
    qualityStatus: normalizeQualityStatus(response.quality_status),
    readings: response.readings.map(normalizeLatestReading),
  };
}

function selectUsableParameterValue(readings, parameter, expectedUnit) {
  const match = readings.find(
    (reading) => reading.parameter === parameter && reading.unit === expectedUnit,
  );
  if (!match) {
    return null;
  }
  return ["valid", "stale"].includes(match.qualityStatus) &&
    Number.isFinite(match.value)
    ? match.value
    : null;
}

export function buildMeterTableRow(meterSummary, latestResponse = null) {
  const readings = latestResponse?.readings ?? [];

  return {
    meterId: meterSummary.meterId,
    // Backend does not store confirmed display names, areas, or energy rules yet.
    name: null,
    plantId: latestResponse?.plantId ?? meterSummary.plantId ?? null,
    equipmentId: latestResponse?.equipmentId ?? meterSummary.equipmentId ?? null,
    area: null,
    energyConsumption: null,
    voltage: selectUsableParameterValue(readings, "voltage", "V"),
    current: selectUsableParameterValue(readings, "current", "A"),
    powerFactor: selectUsableParameterValue(readings, "power_factor", "ratio"),
    lastCommunication:
      latestResponse?.lastCommunicationAt ??
      meterSummary.lastCommunicationAt ??
      null,
    latestTimestamp:
      latestResponse?.latestTimestamp ?? meterSummary.latestTimestamp ?? null,
    qualityStatus:
      latestResponse?.qualityStatus ?? meterSummary.qualityStatus ?? "unknown",
  };
}

export function formatMeterPlantArea(row) {
  if (row?.plantId && row?.area) {
    return `${row.plantId} / ${row.area}`;
  }
  if (row?.plantId) {
    return `${row.plantId} / Area unmapped`;
  }
  if (row?.area) {
    return row.area;
  }
  return "Unmapped";
}

export function getMeterTableBanner({
  status = "success",
  error = null,
  plantFilter = "",
}) {
  if (status === "loading") {
    return {
      kind: "loading",
      title: "Discovering electricity meters",
      message: `Loading discovered meters and latest parameter readings${plantFilter ? ` for plant ${plantFilter}` : ""}…`,
      showRetry: false,
    };
  }
  if (status === "error") {
    const isUnavailable = Boolean(
      error?.isServiceUnavailable || error?.isNetworkError,
    );
    return {
      kind: "error",
      title: isUnavailable ? "Backend unavailable" : "Unable to load meters",
      message: error?.message ?? "Failed to retrieve meter discovery data.",
      showRetry: true,
    };
  }
  if (status === "empty") {
    return {
      kind: "empty",
      title: "No discovered meters",
      message: `No meter-tagged measurements were found in the backend database${plantFilter ? ` for plant ${plantFilter}` : ""}.`,
      showRetry: false,
    };
  }
  return null;
}

export async function fetchElectricityMeterTableData({
  plantId,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const discovery = await fetchDiscoveredElectricityMeters({
    plantId,
    signal,
    baseUrl,
    fetchImpl,
  });

  if (discovery.items.length === 0) {
    return {
      rows: [],
      total: 0,
      unresolvedMeasurements: discovery.unresolvedMeasurements,
    };
  }

  const normalizedPlantId =
    typeof plantId === "string" && plantId.trim() ? plantId.trim() : undefined;

  const latestList = await Promise.all(
    discovery.items.map(async (meter) => {
      try {
        return await fetchLatestMeterReadings(meter.meterId, {
          plantId: normalizedPlantId,
          signal,
          baseUrl,
          fetchImpl,
        });
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          return null;
        }
        throw error;
      }
    }),
  );

  const rows = discovery.items.map((meter, index) =>
    buildMeterTableRow(meter, latestList[index]),
  );

  return {
    rows,
    total: discovery.total,
    unresolvedMeasurements: discovery.unresolvedMeasurements,
  };
}
