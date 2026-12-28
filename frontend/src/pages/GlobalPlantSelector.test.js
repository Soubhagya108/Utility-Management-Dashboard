import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("Stage 2 global plant selector, shared state, unsupported plants, error/empty states, and non-mock page safety", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [
      { PlantSelectionContext },
      { default: DashboardPage },
      { default: ElectricityPage },
      { default: WaterPage },
      { default: CompressedAirPage },
      { default: GasPage },
      { DieselPage, ProductionPage, PlantDrilldownPage, AlertsPage, ReportsPage },
      { BaselineManagementPage },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/context/plantSelectionContext.js"),
      vite.ssrLoadModule("/src/pages/DashboardPage.jsx"),
      vite.ssrLoadModule("/src/pages/ElectricityPage.jsx"),
      vite.ssrLoadModule("/src/pages/WaterPage.jsx"),
      vite.ssrLoadModule("/src/pages/CompressedAirPage.jsx"),
      vite.ssrLoadModule("/src/pages/GasPage.jsx"),
      vite.ssrLoadModule("/src/pages/OperationsPages.jsx"),
      vite.ssrLoadModule("/src/pages/ManagementPages.jsx"),
    ]);

    function renderWithPlantState(contextValue, element) {
      return renderToStaticMarkup(
        React.createElement(
          PlantSelectionContext.Provider,
          { value: contextValue },
          element,
        ),
      );
    }

    // 1. Registered backend plants populate the global selector without mock options
    const successCtx = {
      plants: [
        { plantId: "2011", plantName: "Plant 2011", timezone: "Asia/Kolkata", isActive: true },
        { plantId: "2012", plantName: "Plant 2012", timezone: "UTC", isActive: true },
      ],
      plantsStatus: "success",
      plantsError: null,
      selectedPlantId: "2011",
      selectedPlant: { plantId: "2011", plantName: "Plant 2011", timezone: "Asia/Kolkata", isActive: true },
      selectPlant: () => {},
      setSelectedPlantId: () => {},
      refetchPlants: () => {},
    };
    const dashboardSuccessHtml = renderWithPlantState(
      successCtx,
      React.createElement(DashboardPage),
    );
    assert.match(dashboardSuccessHtml, /<option value="2011" selected="">Plant 2011<\/option>/);
    assert.match(dashboardSuccessHtml, /<option value="2012">Plant 2012<\/option>/);
    assert.match(dashboardSuccessHtml, /Plant 2011 \(ID: 2011\)/);
    assert.equal(dashboardSuccessHtml.includes("Chakan"), false);
    assert.equal(dashboardSuccessHtml.includes("Vithalapur"), false);
    assert.equal(dashboardSuccessHtml.includes("Pune"), false);

    // 2. Loading state does not crash and does not substitute mock plants
    const loadingHtml = renderWithPlantState(
      {
        ...successCtx,
        plants: [],
        plantsStatus: "loading",
        selectedPlantId: null,
        selectedPlant: null,
      },
      React.createElement(DashboardPage),
    );
    assert.match(loadingHtml, /Loading plants…/);
    assert.match(loadingHtml, /Loading registered plants/);
    assert.equal(loadingHtml.includes("Chakan"), false);

    // 3. Empty state renders cleanly without falling back to mock plants
    const emptyHtml = renderWithPlantState(
      {
        ...successCtx,
        plants: [],
        plantsStatus: "empty",
        selectedPlantId: null,
        selectedPlant: null,
      },
      React.createElement(DashboardPage),
    );
    assert.match(emptyHtml, /No registered plants available/);
    assert.equal(emptyHtml.includes("Chakan"), false);

    // 4. API error state surfaces Retry without falling back to mock plants or Plant 2011
    const errorCtx = {
      ...successCtx,
      plants: [],
      plantsStatus: "error",
      plantsError: new Error("Plant registry unavailable"),
      selectedPlantId: null,
      selectedPlant: null,
    };
    const dashboardErrorHtml = renderWithPlantState(
      errorCtx,
      React.createElement(DashboardPage),
    );
    assert.match(dashboardErrorHtml, /Unable to load registered plants/);
    assert.match(dashboardErrorHtml, /Retry/);
    assert.equal(dashboardErrorHtml.includes("Chakan"), false);

    const electricityPlantErrorHtml = renderWithPlantState(
      errorCtx,
      React.createElement(ElectricityPage),
    );
    assert.match(electricityPlantErrorHtml, /Plant selection required/);
    assert.equal(electricityPlantErrorHtml.includes("Plant 2011 (ID: 2011)"), false);

    // 5. Selecting an unsupported registered plant never displays Plant 2011 archive data under its name
    const plant2012Ctx = {
      ...successCtx,
      selectedPlantId: "2012",
      selectedPlant: { plantId: "2012", plantName: "Plant 2012", timezone: "UTC", isActive: true },
    };
    const electricity2012Html = renderWithPlantState(
      plant2012Ctx,
      React.createElement(ElectricityPage),
    );
    assert.match(electricity2012Html, /Plant 2012 \(ID: 2012\)/);
    assert.match(electricity2012Html, /No Wave 1 historical archive presets are configured for Plant 2012/);
    assert.equal(electricity2012Html.includes("Plant 2011 (ID: 2011)"), false);
    assert.equal(electricity2012Html.includes("Supported Wave 1 telemetry spans"), false);

    // 6. Switching to Plant 2011 uses centralized state cleanly
    const electricity2011Html = renderWithPlantState(
      successCtx,
      React.createElement(ElectricityPage),
    );
    assert.match(electricity2011Html, /Plant 2011 \(ID: 2011\)/);
    assert.match(electricity2011Html, /Supported Wave 1 telemetry spans/);

    // 6b. Switching to WaterPage uses centralized plant state without mock Water data
    const waterSuccessHtml = renderWithPlantState(
      successCtx,
      React.createElement(WaterPage),
    );
    assert.match(waterSuccessHtml, /Plant 2011 \(ID: 2011\)/);
    assert.match(waterSuccessHtml, /Loading Plant 2011 water meters/);
    assert.equal(waterSuccessHtml.includes("Chakan"), false);
    assert.equal(waterSuccessHtml.includes("DEMO SNAPSHOT"), false);

    const waterNoPlantHtml = renderWithPlantState(
      errorCtx,
      React.createElement(WaterPage),
    );
    assert.match(waterNoPlantHtml, /Plant selection required/);

    // 7. All remaining legacy dashboard pages render safely without crashing when selectedPlant is not in mock plantData
    for (const element of [
      React.createElement(CompressedAirPage, { selectedPlant: "Plant 2011", reportingPeriod: "Today" }),
      React.createElement(GasPage, { selectedPlant: "Plant 2011", reportingPeriod: "Today" }),
      React.createElement(DieselPage, { selectedPlant: "Plant 2011" }),
      React.createElement(ProductionPage, { selectedPlant: "Plant 2011" }),
      React.createElement(PlantDrilldownPage, {
        selectedPlant: "Plant 2011",
        reportingPeriod: "Today",
        onNavigate: () => {},
      }),
      React.createElement(AlertsPage, { selectedPlant: "Plant 2011", reportingPeriod: "Today" }),
      React.createElement(ReportsPage, { selectedPlant: "Plant 2011", reportingPeriod: "Today" }),
      React.createElement(BaselineManagementPage, {
        selectedPlant: "Plant 2011",
        baselineRecords: [],
        demandConfigurations: [],
      }),
    ]) {
      const rendered = renderToStaticMarkup(element);
      assert.ok(rendered.length > 0);
      assert.equal(rendered.includes("Chakan"), false);
      assert.equal(rendered.includes("Vithalapur"), false);
      assert.equal(rendered.includes("Pune"), false);
    }
  } finally {
    await vite.close();
  }
});
