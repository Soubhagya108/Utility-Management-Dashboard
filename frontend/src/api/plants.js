import { ApiError, requestJson } from "./client.js";

export const PLANTS_PATH = "/api/v1/plants";
export const DEFAULT_PLANTS_PAGE_SIZE = 100;
export const MAX_PLANTS_PAGE_SIZE = 500;
export const DEFAULT_PLANTS_MAX_PAGES = 20;

function comparePlantIds(leftId, rightId) {
  return String(leftId).localeCompare(String(rightId), undefined, {
    numeric: true,
    sensitivity: "base",
  });
}

function requireNonEmptyPlantId(rawPlantId) {
  const cleaned =
    rawPlantId === null || rawPlantId === undefined
      ? ""
      : String(rawPlantId).trim();
  if (!cleaned) {
    throw new Error("plantId is required.");
  }
  return cleaned;
}

/**
 * Normalize one backend PlantResponse object while preserving plantId strictly as a string.
 */
export function normalizeRegisteredPlant(record) {
  if (
    !record ||
    typeof record !== "object" ||
    typeof record.plant_id !== "string" ||
    !record.plant_id.trim() ||
    typeof record.plant_name !== "string" ||
    !record.plant_name.trim()
  ) {
    throw new ApiError("Unexpected plant record format from plants API.");
  }

  return {
    plantId: record.plant_id.trim(),
    plantCode:
      typeof record.plant_code === "string" && record.plant_code.trim()
        ? record.plant_code.trim()
        : null,
    plantName: record.plant_name.trim(),
    timezone:
      typeof record.timezone === "string" && record.timezone.trim()
        ? record.timezone.trim()
        : "UTC",
    location:
      typeof record.location === "string" && record.location.trim()
        ? record.location.trim()
        : null,
    isActive: Boolean(record.is_active),
    createdAt: record.created_at ?? null,
    updatedAt: record.updated_at ?? null,
  };
}

/**
 * Retrieve registered plants from GET /api/v1/plants with pagination support.
 */
export async function fetchPlants({
  isActive = true,
  limit = DEFAULT_PLANTS_PAGE_SIZE,
  maxPages = DEFAULT_PLANTS_MAX_PAGES,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const pageSize = Math.min(
    Math.max(1, Number.isInteger(limit) ? limit : DEFAULT_PLANTS_PAGE_SIZE),
    MAX_PLANTS_PAGE_SIZE,
  );

  const items = [];
  let offset = 0;
  let pageCount = 0;
  let hasMore;
  let total;

  do {
    const response = await requestJson(PLANTS_PATH, {
      query: {
        is_active: typeof isActive === "boolean" ? isActive : undefined,
        limit: pageSize,
        offset,
      },
      signal,
      baseUrl,
      fetchImpl,
    });

    if (!response || !Array.isArray(response.items)) {
      throw new ApiError("Unexpected response format from plants API.");
    }

    items.push(...response.items.map(normalizeRegisteredPlant));
    total = typeof response.total === "number" ? response.total : items.length;
    hasMore = Boolean(response.has_more);
    offset += response.items.length;
    pageCount += 1;

    if (response.items.length === 0) {
      break;
    }
  } while (hasMore && pageCount < maxPages && offset < total);

  items.sort((left, right) => comparePlantIds(left.plantId, right.plantId));

  return {
    items,
    total,
    hasMore,
  };
}

/**
 * Retrieve a single registered plant by ID from GET /api/v1/plants/{plant_id}.
 */
export async function fetchPlantById({
  plantId,
  signal,
  baseUrl,
  fetchImpl,
} = {}) {
  const cleanPlantId = requireNonEmptyPlantId(plantId);
  const response = await requestJson(
    `${PLANTS_PATH}/${encodeURIComponent(cleanPlantId)}`,
    {
      signal,
      baseUrl,
      fetchImpl,
    },
  );
  return normalizeRegisteredPlant(response);
}
