import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { resolveSelectedPlantId } from "./plantSelection.js";
import {
  ACTIVE_PAGE_STORAGE_KEY,
  DEFAULT_DASHBOARD_PAGE,
  normalizeSavedDashboardPage,
  PREVIEW_ACCESS_STORAGE_KEY,
  readPreviewAccess,
  readSavedDashboardPage,
  readSavedPlantId,
  SELECTED_PLANT_STORAGE_KEY,
  writePreviewAccess,
  writeSavedDashboardPage,
  writeSavedPlantId,
} from "./previewWorkspaceStorage.js";

function createMemoryStorage(initialEntries = {}) {
  const map = new Map(Object.entries(initialEntries));
  return {
    getItem(key) {
      return map.has(key) ? map.get(key) : null;
    },
    setItem(key, value) {
      map.set(key, String(value));
    },
    removeItem(key) {
      map.delete(key);
    },
  };
}

test("previewWorkspaceStorage persists preview access, clears on return to login, and sanitizes page and plant IDs", () => {
  const storage = createMemoryStorage();

  // Initial fresh tab -> Login screen (preview=false), default Overview page, null plant
  assert.equal(readPreviewAccess(storage), false);
  assert.equal(readSavedDashboardPage(storage), DEFAULT_DASHBOARD_PAGE);
  assert.equal(readSavedPlantId(storage), null);

  // Entering dashboard preview persists preview flag + active page + plant
  writePreviewAccess(true, storage);
  writeSavedDashboardPage("Water", storage);
  writeSavedPlantId("SIM-PLANT-WATER-01", storage);

  assert.equal(storage.getItem(PREVIEW_ACCESS_STORAGE_KEY), "true");
  assert.equal(storage.getItem(ACTIVE_PAGE_STORAGE_KEY), "Water");
  assert.equal(storage.getItem(SELECTED_PLANT_STORAGE_KEY), "SIM-PLANT-WATER-01");

  // Simulated reload using the same tab sessionStorage restores preview, page, and plant
  assert.equal(readPreviewAccess(storage), true);
  assert.equal(readSavedDashboardPage(storage), "Water");
  assert.equal(readSavedPlantId(storage), "SIM-PLANT-WATER-01");

  // Invalid / tampered saved page falls back safely to Overview
  storage.setItem(ACTIVE_PAGE_STORAGE_KEY, "UnknownRemovedPage");
  assert.equal(readSavedDashboardPage(storage), "Overview");
  assert.equal(normalizeSavedDashboardPage(null), "Overview");

  // Returning to login clears preview access
  writePreviewAccess(false, storage);
  assert.equal(readPreviewAccess(storage), false);
  assert.equal(storage.getItem(PREVIEW_ACCESS_STORAGE_KEY), null);
});

test("saved plant ID is restored when valid and falls back safely to default when invalid or deleted", () => {
  const storage = createMemoryStorage();
  const availablePlants = [
    { plantId: "2011", plantName: "Plant 2011", isActive: true },
    { plantId: "SIM-PLANT-WATER-01", plantName: "Synthetic Water Pilot Plant 01", isActive: true },
  ];

  // Valid saved plant survives reload
  writeSavedPlantId("SIM-PLANT-WATER-01", storage);
  const restoredPlantId = resolveSelectedPlantId({
    requestedPlantId: readSavedPlantId(storage),
    plants: availablePlants,
    plantsStatus: "success",
  });
  assert.equal(restoredPlantId, "SIM-PLANT-WATER-01");

  // Deleted / unknown saved plant falls back to first active registered plant ("2011")
  writeSavedPlantId("DELETED-PLANT-999", storage);
  const fallbackPlantId = resolveSelectedPlantId({
    requestedPlantId: readSavedPlantId(storage),
    plants: availablePlants,
    plantsStatus: "success",
  });
  assert.equal(fallbackPlantId, "2011");
});

test("App, DashboardPage, and PlantSelectionProvider restore preview access, page, and plant across simulated reloads", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  const previousWindow = globalThis.window;
  const previousSessionStorage = globalThis.sessionStorage;

  try {
    const storage = createMemoryStorage();
    globalThis.window = {
      sessionStorage: storage,
      localStorage: createMemoryStorage(),
    };
    globalThis.sessionStorage = storage;

    const [
      { default: App },
      { default: DashboardPage },
      { default: PlantSelectionProvider },
      { usePlantSelection },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/App.jsx"),
      vite.ssrLoadModule("/src/pages/DashboardPage.jsx"),
      vite.ssrLoadModule("/src/context/PlantSelectionProvider.jsx"),
      vite.ssrLoadModule("/src/context/plantSelectionContext.js"),
    ]);

    // 1. Without preview flag in sessionStorage, App renders LoginPage
    const loginHtml = renderToStaticMarkup(React.createElement(App, { storage }));
    assert.match(loginHtml, /Sign in to your account/);
    assert.match(loginHtml, /View dashboard preview/);

    // 2. Persist preview access + Water page + SIM-PLANT-WATER-01 (simulating active workspace before reload)
    writePreviewAccess(true, storage);
    writeSavedDashboardPage("Water", storage);
    writeSavedPlantId("SIM-PLANT-WATER-01", storage);

    // Simulated reload of App -> restores DashboardPage directly (not LoginPage) and exposes Return to login action
    const restoredAppHtml = renderToStaticMarkup(React.createElement(App, { storage }));
    assert.match(restoredAppHtml, /Water Management/);
    assert.match(restoredAppHtml, /Return to login/);
    assert.equal(restoredAppHtml.includes("Sign in to your account"), false);

    // 3. Simulated reload of DashboardPage + PlantSelectionProvider restores selected plant and page
    function SelectedPlantProbe() {
      const { selectedPlantId } = usePlantSelection();
      return React.createElement("span", { "data-testid": "restored-plant" }, selectedPlantId || "none");
    }

    const restoredWorkspaceHtml = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, storage },
        React.createElement(
          "div",
          null,
          React.createElement(SelectedPlantProbe),
          React.createElement(DashboardPage, { storage, onReturnToLogin: () => {} }),
        ),
      ),
    );
    assert.match(restoredWorkspaceHtml, /SIM-PLANT-WATER-01/);
    assert.match(restoredWorkspaceHtml, /Water Management/);

    // 4. Returning to login clears preview access -> next App reload renders LoginPage again
    writePreviewAccess(false, storage);
    const loggedOutHtml = renderToStaticMarkup(React.createElement(App, { storage }));
    assert.match(loggedOutHtml, /Sign in to your account/);
  } finally {
    if (previousWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = previousWindow;
    }
    if (previousSessionStorage === undefined) {
      delete globalThis.sessionStorage;
    } else {
      globalThis.sessionStorage = previousSessionStorage;
    }
    await vite.close();
  }
});
