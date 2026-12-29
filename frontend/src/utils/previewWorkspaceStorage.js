import { normalizePlantId } from "./plantSelection.js";

/**
 * Tab-scoped sessionStorage keys for development dashboard-preview persistence.
 * IMPORTANT: This preserves workspace navigation across browser reloads/tab discards.
 * It is NOT authentication or security and does not store credentials or tokens.
 */
export const PREVIEW_ACCESS_STORAGE_KEY = "utility-dashboard-preview-active";
export const ACTIVE_PAGE_STORAGE_KEY = "utility-dashboard-active-page";
export const SELECTED_PLANT_STORAGE_KEY = "utility-dashboard-selected-plant-id";

export const DEFAULT_DASHBOARD_PAGE = "Overview";

export const SUPPORTED_DASHBOARD_PAGES = Object.freeze([
  "Overview",
  "Production & efficiency",
  "Plant drill-down",
  "Electricity",
  "Water",
  "Compressed air",
  "Gas",
  "Diesel / DG",
  "Alerts",
  "Reports",
  "Admin",
]);

export function resolveSessionStorage(explicitStorage) {
  if (explicitStorage !== undefined) {
    return explicitStorage;
  }
  try {
    if (typeof window !== "undefined" && window.sessionStorage) {
      return window.sessionStorage;
    }
    if (typeof globalThis !== "undefined" && globalThis.sessionStorage) {
      return globalThis.sessionStorage;
    }
  } catch {
    return null;
  }
  return null;
}

export function normalizeSavedDashboardPage(rawPage) {
  if (typeof rawPage !== "string") {
    return DEFAULT_DASHBOARD_PAGE;
  }
  const trimmed = rawPage.trim();
  return SUPPORTED_DASHBOARD_PAGES.includes(trimmed)
    ? trimmed
    : DEFAULT_DASHBOARD_PAGE;
}

export function readPreviewAccess(explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return false;
  }
  try {
    return storage.getItem(PREVIEW_ACCESS_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function writePreviewAccess(enabled, explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return;
  }
  try {
    if (enabled) {
      storage.setItem(PREVIEW_ACCESS_STORAGE_KEY, "true");
    } else {
      storage.removeItem(PREVIEW_ACCESS_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota or sandbox restrictions.
  }
}

export function readSavedDashboardPage(explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return DEFAULT_DASHBOARD_PAGE;
  }
  try {
    return normalizeSavedDashboardPage(storage.getItem(ACTIVE_PAGE_STORAGE_KEY));
  } catch {
    return DEFAULT_DASHBOARD_PAGE;
  }
}

export function writeSavedDashboardPage(page, explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return;
  }
  const safePage = normalizeSavedDashboardPage(page);
  try {
    storage.setItem(ACTIVE_PAGE_STORAGE_KEY, safePage);
  } catch {
    // Ignore storage quota or sandbox restrictions.
  }
}

export function readSavedPlantId(explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return null;
  }
  try {
    return normalizePlantId(storage.getItem(SELECTED_PLANT_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function writeSavedPlantId(plantId, explicitStorage) {
  const storage = resolveSessionStorage(explicitStorage);
  if (!storage) {
    return;
  }
  const normalized = normalizePlantId(plantId);
  try {
    if (normalized) {
      storage.setItem(SELECTED_PLANT_STORAGE_KEY, normalized);
    } else {
      storage.removeItem(SELECTED_PLANT_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota or sandbox restrictions.
  }
}
