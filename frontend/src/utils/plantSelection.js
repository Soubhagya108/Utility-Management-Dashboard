/**
 * Pure plant selection helpers preserving plant identifiers strictly as strings.
 */

export function normalizePlantId(rawPlantId) {
  if (typeof rawPlantId === "string") {
    const trimmed = rawPlantId.trim();
    return trimmed || null;
  }
  if (typeof rawPlantId === "number" && Number.isFinite(rawPlantId)) {
    return String(rawPlantId);
  }
  return null;
}

export function pickDefaultRegisteredPlant(plants = []) {
  const list = Array.isArray(plants) ? plants : [];
  if (list.length === 0) {
    return null;
  }
  const firstActive = list.find((plant) => plant && plant.isActive && normalizePlantId(plant.plantId));
  if (firstActive) {
    return firstActive;
  }
  return list.find((plant) => plant && normalizePlantId(plant.plantId)) ?? null;
}

/**
 * Resolve the effective selectedPlantId from centralized selection state and fetched plants.
 *
 * - Preserves an explicit string selection when present in fetched plants (or while loading).
 * - Automatically initializes from the first active registered plant once fetched.
 * - Never substitutes hardcoded demo names (Chakan, Pune, Vithalapur).
 */
export function resolveSelectedPlantId({
  requestedPlantId = null,
  plants = [],
  plantsStatus = "idle",
} = {}) {
  const cleanRequested = normalizePlantId(requestedPlantId);
  const list = Array.isArray(plants) ? plants : [];

  if (list.length > 0) {
    if (
      cleanRequested &&
      list.some((plant) => normalizePlantId(plant?.plantId) === cleanRequested)
    ) {
      return cleanRequested;
    }
    return normalizePlantId(pickDefaultRegisteredPlant(list)?.plantId);
  }

  if (plantsStatus === "empty" || plantsStatus === "error") {
    return cleanRequested;
  }

  return cleanRequested;
}

export function findSelectedPlantRecord(plants = [], selectedPlantId = null) {
  const cleanId = normalizePlantId(selectedPlantId);
  if (!cleanId || !Array.isArray(plants)) {
    return null;
  }
  return plants.find((plant) => normalizePlantId(plant?.plantId) === cleanId) ?? null;
}
