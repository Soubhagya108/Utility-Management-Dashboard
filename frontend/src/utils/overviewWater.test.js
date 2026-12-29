import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import {
  buildOverviewWaterKpiCard,
  buildOverviewWaterSummary,
  resolveOverviewWaterStatus,
} from "./overviewWater.js";

function buildSixSyntheticWaterMeters() {
  return [
    {
      meterId: "SIM-WTR-M06",
      meterName: "ETP Treated Water Reuse Supply (Synthetic)",
      utilityType: "water",
      meterRole: "sub_feeder",
      parentMeterId: "SIM-WTR-M04",
      includeInPlantTotal: false,
    },
    {
      meterId: "SIM-WTR-M04",
      meterName: "Cooling Tower Gross Makeup (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
    },
    {
      meterId: "SIM-WTR-M01",
      meterName: "Municipal Fresh-Water Incomer (Synthetic)",
      utilityType: "water",
      meterRole: "fresh_incomer",
      parentMeterId: null,
      includeInPlantTotal: true,
    },
    {
      meterId: "SIM-WTR-M02",
      meterName: "Borewell Fresh-Water Incomer (Synthetic)",
      utilityType: "water",
      meterRole: "fresh_incomer",
      parentMeterId: null,
      includeInPlantTotal: true,
    },
    {
      meterId: "SIM-WTR-M03",
      meterName: "Process Water Consumption (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
    },
    {
      meterId: "SIM-WTR-M05",
      meterName: "Other Utility & Domestic Water Consumption (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
    },
  ];
}

function point(ts, value, unitCode = "KL/hr") {
  return {
    timestampUtc: ts,
    timestampMs: Date.parse(ts),
    value,
    unitCode,
    unitSymbol: unitCode,
    qualityStatus: "valid",
    isUsableForOfficialKpi: true,
  };
}

test("buildOverviewWaterSummary sums only includeInPlantTotal fresh incomers and excludes M03-M06", () => {
  const registeredMeters = buildSixSyntheticWaterMeters();
  const tsLatest = "2026-12-24T18:15:00Z";

  const summary = buildOverviewWaterSummary({
    registeredMeters,
    telemetryData: {
      mode: "multi_meter",
      seriesByParameter: {
        water_flow_rate: {
          meters: [
            { meterId: "SIM-WTR-M01", unitSymbol: "KL/hr", points: [point(tsLatest, 11.25)] },
            { meterId: "SIM-WTR-M02", unitSymbol: "KL/hr", points: [point(tsLatest, 8.75)] },
            { meterId: "SIM-WTR-M03", unitSymbol: "KL/hr", points: [point(tsLatest, 10.5)] },
            { meterId: "SIM-WTR-M04", unitSymbol: "KL/hr", points: [point(tsLatest, 6.2)] },
            { meterId: "SIM-WTR-M05", unitSymbol: "KL/hr", points: [point(tsLatest, 3.3)] },
            { meterId: "SIM-WTR-M06", unitSymbol: "KL/hr", points: [point(tsLatest, 2.1)] },
          ],
        },
        total_volume: {
          meters: [
            { meterId: "SIM-WTR-M01", unitSymbol: "KL", points: [point(tsLatest, 1000.5, "KL")] },
          ],
        },
      },
    },
  });

  // Only M01 (11.25) + M02 (8.75) = 20.0; M03-M06 are NOT summed
  assert.equal(summary.freshIncomerFlowRate, 20);
  assert.equal(summary.freshIncomerCount, 2);
  assert.equal(summary.freshIncomerReportingCount, 2);
  assert.equal(summary.reportingMeterCount, 6);
  assert.equal(summary.totalRegisteredMeters, 6);
  assert.equal(summary.latestTimestampUtc, tsLatest);
  assert.deepEqual(summary.meterRows.map((r) => r.meterId), [
    "SIM-WTR-M01",
    "SIM-WTR-M02",
    "SIM-WTR-M03",
    "SIM-WTR-M04",
    "SIM-WTR-M05",
    "SIM-WTR-M06",
  ]);
});

test("buildOverviewWaterSummary withholds incomplete fresh-incomer sum when one incomer has no valid flow reading", () => {
  const registeredMeters = buildSixSyntheticWaterMeters();
  const tsLatest = "2026-12-24T18:15:00Z";

  const summary = buildOverviewWaterSummary({
    registeredMeters,
    telemetryData: {
      mode: "multi_meter",
      seriesByParameter: {
        water_flow_rate: {
          meters: [
            { meterId: "SIM-WTR-M01", unitSymbol: "KL/hr", points: [point(tsLatest, 11.25)] },
            // M02 has no valid reading
            { meterId: "SIM-WTR-M03", unitSymbol: "KL/hr", points: [point(tsLatest, 10.5)] },
          ],
        },
      },
    },
  });

  assert.equal(summary.freshIncomerFlowRate, null);
  assert.equal(summary.freshIncomerCount, 2);
  assert.equal(summary.freshIncomerReportingCount, 1);
  assert.equal(summary.reportingMeterCount, 2);

  const card = buildOverviewWaterKpiCard({
    status: "success",
    plantId: "SIM-PLANT-WATER-01",
    plantLabel: "Synthetic Water Pilot Plant 01 (ID: SIM-PLANT-WATER-01)",
    summary,
  });
  assert.equal(card.value, "Unavailable");
  assert.equal(card.unit, "");
  assert.match(card.reportingPeriod, /Simulated 15m data/);
});

test("resolveOverviewWaterStatus & buildOverviewWaterKpiCard handle Plant 2011 unconfigured, loading, empty, error, and SIM-PLANT-WATER-01 states cleanly", () => {
  assert.equal(
    resolveOverviewWaterStatus({
      plantsStatus: "success",
      selectedPlantId: "2011",
      metersStatus: "empty",
      telemetryStatus: "idle",
      summary: { totalRegisteredMeters: 0, reportingMeterCount: 0 },
    }),
    "unconfigured",
  );

  const plant2011Card = buildOverviewWaterKpiCard({
    status: "unconfigured",
    plantId: "2011",
    plantLabel: "Plant 2011 (ID: 2011)",
    summary: { totalRegisteredMeters: 0, reportingMeterCount: 0 },
  });
  assert.equal(plant2011Card.value, "Unavailable");
  assert.equal(plant2011Card.reportingPeriod, "No water meters registered");
  assert.equal(plant2011Card.subtitle, "Plant 2011 (ID: 2011) · Meter-level telemetry");

  const loadingCard = buildOverviewWaterKpiCard({
    status: "loading",
    plantId: "SIM-PLANT-WATER-01",
    plantLabel: "Synthetic Water Pilot Plant 01 (ID: SIM-PLANT-WATER-01)",
  });
  assert.equal(loadingCard.value, "Loading…");
  assert.equal(loadingCard.reportingPeriod, "Checking water telemetry…");

  const errorCard = buildOverviewWaterKpiCard({
    status: "error",
    plantId: "SIM-PLANT-WATER-01",
    plantLabel: "Synthetic Water Pilot Plant 01 (ID: SIM-PLANT-WATER-01)",
  });
  assert.equal(errorCard.value, "Error");
  assert.equal(errorCard.reportingPeriod, "Unable to load water telemetry");

  const emptyCard = buildOverviewWaterKpiCard({
    status: "empty",
    plantId: "SIM-PLANT-WATER-01",
    plantLabel: "Synthetic Water Pilot Plant 01 (ID: SIM-PLANT-WATER-01)",
    summary: { totalRegisteredMeters: 6, freshIncomerCount: 2, reportingMeterCount: 0 },
  });
  assert.equal(emptyCard.value, "Unavailable");
  assert.equal(emptyCard.reportingPeriod, "No water telemetry readings available");
});

test("DashboardPage OverviewWaterCard and OverviewWaterSummaryItem render SIM-PLANT-WATER-01 metrics while keeping Plant 2011 isolated", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [
      { default: DashboardPage, OverviewWaterCard, OverviewWaterSummaryItem },
      { default: PlantSelectionProvider },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/pages/DashboardPage.jsx"),
      vite.ssrLoadModule("/src/context/PlantSelectionProvider.jsx"),
    ]);

    const registeredMeters = buildSixSyntheticWaterMeters();
    const tsLatest = "2026-12-24T18:15:00Z";
    const summary = buildOverviewWaterSummary({
      registeredMeters,
      telemetryData: {
        mode: "multi_meter",
        seriesByParameter: {
          water_flow_rate: {
            meters: [
              { meterId: "SIM-WTR-M01", unitSymbol: "KL/hr", points: [point(tsLatest, 11.25)] },
              { meterId: "SIM-WTR-M02", unitSymbol: "KL/hr", points: [point(tsLatest, 8.75)] },
              { meterId: "SIM-WTR-M03", unitSymbol: "KL/hr", points: [point(tsLatest, 10.5)] },
              { meterId: "SIM-WTR-M04", unitSymbol: "KL/hr", points: [point(tsLatest, 6.2)] },
              { meterId: "SIM-WTR-M05", unitSymbol: "KL/hr", points: [point(tsLatest, 3.3)] },
              { meterId: "SIM-WTR-M06", unitSymbol: "KL/hr", points: [point(tsLatest, 2.1)] },
            ],
          },
          total_volume: { meters: [] },
        },
      },
    });

    const simCardProps = buildOverviewWaterKpiCard({
      status: "success",
      plantId: "SIM-PLANT-WATER-01",
      plantLabel: "Synthetic Water Pilot Plant 01 (ID: SIM-PLANT-WATER-01)",
      summary,
    });

    const simWaterHtml = renderToStaticMarkup(
      React.createElement(
        "div",
        null,
        React.createElement(OverviewWaterCard, {
          cardProps: simCardProps,
          selectedPlantId: "SIM-PLANT-WATER-01",
          status: "success",
          onOpenWater: () => {},
        }),
        React.createElement(OverviewWaterSummaryItem, {
          overviewWaterStatus: "success",
          overviewWaterSummary: summary,
          selectedPlantId: "SIM-PLANT-WATER-01",
        }),
      ),
    );

    // Displays M01+M02 fresh-incomer flow (20 KL/hr), 6/6 reporting, timestamp, synthetic disclosure, and navigation action
    assert.match(simWaterHtml, /<strong>20<\/strong><span>KL\/hr<\/span>/);
    assert.match(simWaterHtml, /6 \/ 6 meters/);
    assert.match(simWaterHtml, /2 \/ 2/);
    assert.match(simWaterHtml, /Simulated dataset/);
    assert.match(simWaterHtml, /24 Dec 2026, 23:45 IST/);
    assert.match(simWaterHtml, /Open Water monitoring/);
    assert.match(simWaterHtml, /6 of 6 meters reporting/);
    assert.match(simWaterHtml, /sub-feeder #SIM-WTR-M06 excluded/);

    // Plant 2011 isolation on DashboardPage: zero synthetic Water leakage and Water stays separated from "Other utility streams"
    const plant2011CardProps = buildOverviewWaterKpiCard({
      status: "unconfigured",
      plantId: "2011",
      plantLabel: "Plant 2011 (ID: 2011)",
      summary: { totalRegisteredMeters: 0, reportingMeterCount: 0 },
    });

    const plant2011WaterHtml = renderToStaticMarkup(
      React.createElement(
        "div",
        null,
        React.createElement(OverviewWaterCard, {
          cardProps: plant2011CardProps,
          selectedPlantId: "2011",
          status: "unconfigured",
          onOpenWater: () => {},
        }),
        React.createElement(OverviewWaterSummaryItem, {
          overviewWaterStatus: "unconfigured",
          overviewWaterSummary: { totalRegisteredMeters: 0, reportingMeterCount: 0 },
          selectedPlantId: "2011",
        }),
      ),
    );

    assert.match(plant2011WaterHtml, /<strong>Unavailable<\/strong>/);
    assert.match(plant2011WaterHtml, /No water meters registered/);
    assert.match(plant2011WaterHtml, /Not configured/);
    assert.equal(plant2011WaterHtml.includes("SIM-WTR"), false);
    assert.equal(plant2011WaterHtml.includes("Simulated"), false);

    // Full DashboardPage SSR confirms "Other utility streams" no longer marks Water as unconfigured and Electricity card remains intact
    const dashboardHtml = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "2011" },
        React.createElement(DashboardPage),
      ),
    );
    assert.match(dashboardHtml, /Open Electricity monitoring/);
    assert.match(dashboardHtml, /Open Water monitoring/);
    assert.match(dashboardHtml, /Water telemetry/);
    assert.match(
      dashboardHtml,
      /Compressed air, gas, diesel, and production remain withheld/,
    );
  } finally {
    await vite.close();
  }
});
