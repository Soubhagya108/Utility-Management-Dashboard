import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { createPlantMetersController } from "../hooks/usePlantTelemetry.js";

test("Milestone W1C: WaterPage integrates centralized plant selection, backend meter states, and excludes mock Water data", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [
      { default: WaterPage, WaterPageView },
      { default: DashboardPage },
      { default: PlantSelectionProvider },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/pages/WaterPage.jsx"),
      vite.ssrLoadModule("/src/pages/DashboardPage.jsx"),
      vite.ssrLoadModule("/src/context/PlantSelectionProvider.jsx"),
    ]);

    // 1. Plant selection propagation via PlantSelectionProvider (never defaults to mock Chakan/Pune/Vithalapur)
    const water2011Html = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "2011" },
        React.createElement(WaterPage),
      ),
    );
    assert.match(water2011Html, /Plant 2011 \(ID: 2011\)/);
    assert.match(water2011Html, /Loading Plant 2011 water meters/);
    assert.equal(water2011Html.includes("Chakan"), false);
    assert.equal(water2011Html.includes("Vithalapur"), false);
    assert.equal(water2011Html.includes("Pune"), false);
    assert.equal(water2011Html.includes("DEMO SNAPSHOT"), false);

    const water2012Html = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "2012" },
        React.createElement(WaterPage),
      ),
    );
    assert.match(water2012Html, /Plant 2012 \(ID: 2012\)/);
    assert.equal(water2012Html.includes("Plant 2011"), false);

    // 2. Overview remains unchanged (does not mark Water as configured)
    const overviewHtml = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "2011" },
        React.createElement(DashboardPage),
      ),
    );
    assert.match(overviewHtml, /Water/);
    assert.match(overviewHtml, /Backend telemetry not configured/);

    // 3. No plant selected state (asks user to select a plant instead of defaulting to 2011)
    const noPlantHtml = renderToStaticMarkup(React.createElement(WaterPage));
    assert.match(noPlantHtml, /No plant selected/);
    assert.match(noPlantHtml, /Plant selection required/);
    assert.equal(noPlantHtml.includes("Plant 2011"), false);

    // 4. Loading state
    const loadingHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "2011",
        activePlantName: "Plant 2011",
        metersStatus: "loading",
        registeredMeters: [],
      }),
    );
    assert.match(loadingHtml, /Loading Plant 2011 water meters/);
    assert.match(loadingHtml, /utility_type=water/);

    // 5. Error and retry state
    const errorHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "2011",
        activePlantName: "Plant 2011",
        metersStatus: "error",
        metersError: new Error("Water registry unavailable"),
        onRetry: () => {},
      }),
    );
    assert.match(errorHtml, /Unable to load Plant 2011 water meters/);
    assert.match(errorHtml, /Water registry unavailable/);
    assert.match(errorHtml, />Retry</);

    // 6. Empty inventory state (0 active meters; zero fake readings/charts/totals)
    const emptyHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "2011",
        activePlantName: "Plant 2011",
        metersStatus: "empty",
        registeredMeters: [],
      }),
    );
    assert.match(emptyHtml, /Zero active Water meters registered for Plant 2011/);
    assert.match(emptyHtml, /0 registered/);
    assert.equal(emptyHtml.includes("DEMO SNAPSHOT"), false);
    assert.equal(emptyHtml.includes("Chakan"), false);
    assert.equal(emptyHtml.includes("Hourly water consumption"), false);

    // 7. Registered meters state (displays real meters only; no invented readings)
    const successHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "2011",
        activePlantName: "Plant 2011",
        metersStatus: "success",
        registeredMeters: [
          {
            meterId: "WTR-MAIN-01",
            meterName: "Municipal_Intake_Header",
            utilityType: "water",
            scopeType: "plant",
            meterRole: "incomer",
            parentMeterId: null,
          },
          {
            meterId: "WTR-SUB-02",
            meterName: "Process_Line_Water",
            utilityType: "water",
            scopeType: "area",
            meterRole: "area_consumer",
            parentMeterId: "WTR-MAIN-01",
          },
        ],
      }),
    );
    assert.match(successHtml, /2 active/);
    assert.match(successHtml, /2 registered Water meters loaded/);
    assert.match(successHtml, /#WTR-MAIN-01/);
    assert.match(successHtml, /Municipal_Intake_Header/);
    assert.match(successHtml, /#WTR-SUB-02/);
    assert.match(successHtml, /Process_Line_Water/);
    assert.match(successHtml, /No meter readings are invented/);
    assert.equal(successHtml.includes("DEMO SNAPSHOT"), false);
  } finally {
    await vite.close();
  }
});

test("Milestone W1C: createPlantMetersController fetches utility_type=water through loading, error/retry, empty, and success", async () => {
  const seenUrls = [];
  const states = [];
  let mode = "empty";

  const controller = createPlantMetersController({
    onStateChange: (state) => states.push(state),
  });

  const mockFetch = async (url) => {
    seenUrls.push(String(url));
    if (mode === "error") {
      return {
        ok: false,
        status: 503,
        async text() {
          return JSON.stringify({ detail: "Database unavailable" });
        },
      };
    }
    if (mode === "empty") {
      return {
        ok: true,
        status: 200,
        async text() {
          return JSON.stringify({ total: 0, limit: 100, offset: 0, has_more: false, items: [] });
        },
      };
    }
    return {
      ok: true,
      status: 200,
      async text() {
        return JSON.stringify({
          total: 1,
          limit: 100,
          offset: 0,
          has_more: false,
          items: [
            {
              meter_id: "WTR-01",
              meter_name: "Plant_Fresh_Intake",
              utility_type: "water",
              scope_type: "plant",
              meter_role: "incomer",
              parent_meter_id: null,
              is_active: true,
            },
          ],
        });
      },
    };
  };

  // No plant selected -> idle, zero network requests
  await controller.run({ plantId: "", utilityType: "water", enabled: false, fetchImpl: mockFetch });
  assert.equal(states.at(-1).status, "idle");
  assert.equal(seenUrls.length, 0);

  // Empty water inventory -> empty state
  mode = "empty";
  await controller.run({ plantId: "2011", utilityType: "water", fetchImpl: mockFetch });
  assert.equal(states.at(-1).status, "empty");
  assert.deepEqual(states.at(-1).data.items, []);
  assert.match(seenUrls[0], /plant_id=2011/);
  assert.match(seenUrls[0], /utility_type=water/);

  // Error -> retry -> success
  mode = "error";
  await controller.run({ plantId: "2011", utilityType: "water", fetchImpl: mockFetch });
  assert.equal(states.at(-1).status, "error");

  mode = "success";
  await controller.run({ plantId: "2011", utilityType: "water", fetchImpl: mockFetch });
  assert.equal(states.at(-1).status, "success");
  assert.equal(states.at(-1).data.items.length, 1);
  assert.equal(states.at(-1).data.items[0].meterId, "WTR-01");
  assert.equal(states.at(-1).data.items[0].utilityType, "water");
});
