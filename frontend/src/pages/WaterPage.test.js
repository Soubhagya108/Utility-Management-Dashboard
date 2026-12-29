import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import {
  createPlantMetersController,
  createPlantTelemetryController,
} from "../hooks/usePlantTelemetry.js";
import {
  createCumulativeIntervalsController,
  createPeriodConsumptionController,
} from "../hooks/useCumulativeEnergy.js";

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

function buildSyntheticWaterMetersFixture() {
  // Intentionally scrambled order to verify deterministic M01..M06 sorting
  return [
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M06",
      meterName: "ETP Treated Water Reuse Supply (Synthetic)",
      utilityType: "water",
      meterRole: "sub_feeder",
      parentMeterId: "SIM-WTR-M04",
      includeInPlantTotal: false,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M04",
      meterName: "Cooling Tower Gross Makeup (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M01",
      meterName: "Municipal Fresh-Water Incomer (Synthetic)",
      utilityType: "water",
      meterRole: "fresh_incomer",
      parentMeterId: null,
      includeInPlantTotal: true,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M02",
      meterName: "Borewell Fresh-Water Incomer (Synthetic)",
      utilityType: "water",
      meterRole: "fresh_incomer",
      parentMeterId: null,
      includeInPlantTotal: true,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M05",
      meterName: "Other Utility & Domestic Water Consumption (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
    {
      plantId: "SIM-PLANT-WATER-01",
      meterId: "SIM-WTR-M03",
      meterName: "Process Water Consumption (Synthetic)",
      utilityType: "water",
      meterRole: "area_consumer",
      parentMeterId: null,
      includeInPlantTotal: false,
      readingType: "synthetic_water_simulation",
      isActive: true,
    },
  ];
}

test("Milestone W2D: WaterPageView and CumulativeWaterSection render synthetic provenance, deterministic M01..M06 order, double-counting alerts, 5000-sample warnings, KPIs, and KL controls", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [{ WaterPageView }, { default: CumulativeWaterSection }, { WATER_SYNTHETIC_SPAN }] =
      await Promise.all([
        vite.ssrLoadModule("/src/pages/WaterPage.jsx"),
        vite.ssrLoadModule("/src/components/water/CumulativeWaterSection.jsx"),
        vite.ssrLoadModule("/src/utils/waterDashboard.js"),
      ]);

    const registeredMeters = buildSyntheticWaterMetersFixture();
    const metersById = Object.fromEntries(registeredMeters.map((m) => [m.meterId, m]));

    const noop = () => {};

    // 1. Single-meter synthetic Water view with flow rate & totalizer KPIs
    const singleHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "SIM-PLANT-WATER-01",
        activePlantName: "Synthetic Water Pilot Plant 01",
        isSimulatedPlant: true,
        metersStatus: "success",
        registeredMeters,
        selectionMode: "single",
        selectedMeterIds: ["SIM-WTR-M03"],
        focusMeterId: "SIM-WTR-M03",
        onModeChange: noop,
        onMeterClick: noop,
        onSelectCohort: noop,
        onClearSelection: noop,
        onPresetSelect: noop,
        windowPresetId: "latest_24h",
        windowSummary: "Latest IST day (2026-12-24)",
        activeWindow: {
          label: "Latest IST day (2026-12-24)",
          startTimeUtc: "2026-12-23T18:30:00Z",
          endTimeUtc: "2026-12-24T18:15:00Z",
        },
        telemetryStatus: "success",
        telemetryData: {
          mode: "single_meter",
          seriesByParameter: {
            water_flow_rate: {
              parameterCode: "water_flow_rate",
              meterId: "SIM-WTR-M03",
              meterName: "Process Water Consumption (Synthetic)",
              unitCode: "KL/hr",
              unitSymbol: "KL/hr",
              hasMore: false,
              points: [
                {
                  timestampUtc: "2026-12-24T18:00:00Z",
                  timestampMs: Date.parse("2026-12-24T18:00:00Z"),
                  value: 18.25,
                  unitCode: "KL/hr",
                  qualityStatus: "valid",
                  isUsableForOfficialKpi: true,
                },
                {
                  timestampUtc: "2026-12-24T18:15:00Z",
                  timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                  value: 19.5,
                  unitCode: "KL/hr",
                  qualityStatus: "valid",
                  isUsableForOfficialKpi: true,
                },
              ],
            },
            total_volume: {
              parameterCode: "total_volume",
              meterId: "SIM-WTR-M03",
              meterName: "Process Water Consumption (Synthetic)",
              unitCode: "KL",
              unitSymbol: "KL",
              hasMore: false,
              points: [
                {
                  timestampUtc: "2026-12-24T18:00:00Z",
                  timestampMs: Date.parse("2026-12-24T18:00:00Z"),
                  value: 12495.125,
                  unitCode: "KL",
                  qualityStatus: "valid",
                  isUsableForOfficialKpi: true,
                },
                {
                  timestampUtc: "2026-12-24T18:15:00Z",
                  timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                  value: 12500.0,
                  unitCode: "KL",
                  qualityStatus: "valid",
                  isUsableForOfficialKpi: true,
                },
              ],
            },
          },
        },
        spanHours: 23.75,
        renderCumulativeSection: () =>
          React.createElement(CumulativeWaterSection, {
            plantId: "SIM-PLANT-WATER-01",
            plantName: "Synthetic Water Pilot Plant 01",
            isSimulatedPlant: true,
            selectedMeterIds: ["SIM-WTR-M03"],
            focusMeterId: "SIM-WTR-M03",
            metersById,
            metersStatus: "success",
          }),
      }),
    );

    // Provenance notice & cohort buttons
    assert.match(singleHtml, /SIMULATED DATASET/);
    assert.match(singleHtml, /Synthetic Water Pilot Plant 01/);
    assert.match(singleHtml, /Fresh Incomers \(M01 \+ M02\)/);
    assert.match(singleHtml, /Gross Consumers \(M03 \+ M04 \+ M05\)/);

    // Deterministic M01..M06 order in rendered cards
    const m01Idx = singleHtml.indexOf("#SIM-WTR-M01");
    const m02Idx = singleHtml.indexOf("#SIM-WTR-M02");
    const m03Idx = singleHtml.indexOf("#SIM-WTR-M03");
    const m04Idx = singleHtml.indexOf("#SIM-WTR-M04");
    const m05Idx = singleHtml.indexOf("#SIM-WTR-M05");
    const m06Idx = singleHtml.indexOf("#SIM-WTR-M06");
    assert.ok(
      m01Idx > -1 &&
        m01Idx < m02Idx &&
        m02Idx < m03Idx &&
        m03Idx < m04Idx &&
        m04Idx < m05Idx &&
        m05Idx < m06Idx,
      "Expected deterministic M01..M06 card order",
    );

    // KPI values & cumulative section controls
    assert.match(singleHtml, /<strong>19\.5<\/strong><span>KL\/hr<\/span>/);
    assert.match(singleHtml, /<strong>12,500<\/strong><span>KL<\/span>/);
    assert.match(singleHtml, /Strict boundaries/);
    assert.match(singleHtml, /Observed span \(partial\)/);
    assert.match(singleHtml, new RegExp(WATER_SYNTHETIC_SPAN.firstSampleUtc));
    assert.match(singleHtml, new RegExp(WATER_SYNTHETIC_SPAN.lastSampleUtc));
    assert.equal(singleHtml.includes("Double-counting safeguard active"), false);

    // 2. Multi-meter comparison with M04 + M06 double-counting + 5000-sample estimate + has_more=true truncation
    const multiHtml = renderToStaticMarkup(
      React.createElement(WaterPageView, {
        activePlantId: "SIM-PLANT-WATER-01",
        activePlantName: "Synthetic Water Pilot Plant 01",
        isSimulatedPlant: true,
        metersStatus: "success",
        registeredMeters,
        selectionMode: "multi",
        selectedMeterIds: ["SIM-WTR-M01", "SIM-WTR-M04", "SIM-WTR-M06"],
        focusMeterId: "SIM-WTR-M01",
        onModeChange: noop,
        onMeterClick: noop,
        onSelectCohort: noop,
        onClearSelection: noop,
        onPresetSelect: noop,
        windowPresetId: "full_30d",
        windowSummary: "Full 30-day synthetic window",
        activeWindow: {
          label: "Full 30-day synthetic window",
          startTimeUtc: WATER_SYNTHETIC_SPAN.firstSampleUtc,
          endTimeUtc: WATER_SYNTHETIC_SPAN.lastSampleUtc,
        },
        telemetryStatus: "success",
        telemetryData: {
          mode: "multi_meter",
          seriesByParameter: {
            water_flow_rate: {
              parameterCode: "water_flow_rate",
              unitCode: "KL/hr",
              unitSymbol: "KL/hr",
              hasMore: true,
              meters: [
                {
                  meterId: "SIM-WTR-M01",
                  meterName: "Municipal Fresh-Water Incomer (Synthetic)",
                  unitCode: "KL/hr",
                  unitSymbol: "KL/hr",
                  points: [
                    {
                      timestampUtc: "2026-12-24T18:15:00Z",
                      timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                      value: 11.2,
                      unitCode: "KL/hr",
                      qualityStatus: "valid",
                      isUsableForOfficialKpi: true,
                    },
                  ],
                },
                {
                  meterId: "SIM-WTR-M04",
                  meterName: "Cooling Tower Gross Makeup (Synthetic)",
                  unitCode: "KL/hr",
                  unitSymbol: "KL/hr",
                  points: [
                    {
                      timestampUtc: "2026-12-24T18:15:00Z",
                      timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                      value: 9.4,
                      unitCode: "KL/hr",
                      qualityStatus: "valid",
                      isUsableForOfficialKpi: true,
                    },
                  ],
                },
                {
                  meterId: "SIM-WTR-M06",
                  meterName: "ETP Treated Water Reuse Supply (Synthetic)",
                  unitCode: "KL/hr",
                  unitSymbol: "KL/hr",
                  points: [
                    {
                      timestampUtc: "2026-12-24T18:15:00Z",
                      timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                      value: 2.1,
                      unitCode: "KL/hr",
                      qualityStatus: "valid",
                      isUsableForOfficialKpi: true,
                    },
                  ],
                },
              ],
            },
            total_volume: {
              parameterCode: "total_volume",
              unitCode: "KL",
              unitSymbol: "KL",
              hasMore: false,
              meters: [
                {
                  meterId: "SIM-WTR-M01",
                  meterName: "Municipal Fresh-Water Incomer (Synthetic)",
                  unitCode: "KL",
                  unitSymbol: "KL",
                  points: [
                    {
                      timestampUtc: "2026-12-24T18:15:00Z",
                      timestampMs: Date.parse("2026-12-24T18:15:00Z"),
                      value: 18000.0,
                      unitCode: "KL",
                      qualityStatus: "valid",
                      isUsableForOfficialKpi: true,
                    },
                  ],
                },
              ],
            },
          },
        },
        spanHours: 719.75,
        renderCumulativeSection: () =>
          React.createElement(CumulativeWaterSection, {
            plantId: "SIM-PLANT-WATER-01",
            plantName: "Synthetic Water Pilot Plant 01",
            isSimulatedPlant: true,
            selectedMeterIds: ["SIM-WTR-M01", "SIM-WTR-M04", "SIM-WTR-M06"],
            focusMeterId: "SIM-WTR-M01",
            metersById,
            metersStatus: "success",
          }),
      }),
    );

    assert.match(multiHtml, /Double-counting safeguard active/);
    assert.match(multiHtml, /exceeds 5000-sample API limit/);
    assert.match(multiHtml, /Series truncated at 5000 samples/);
    assert.match(multiHtml, /Selected Water meters comparison/);
    assert.match(multiHtml, /11\.2 KL\/hr/);
    assert.match(multiHtml, /9\.4 KL\/hr/);
    assert.match(multiHtml, /2\.1 KL\/hr/);
  } finally {
    await vite.close();
  }
});

test("Milestone W2D: Water telemetry, cumulative KL consumption, and 100-row ledger controllers preserve utility-neutral contracts", async () => {
  // 1. Telemetry series controller for Water must NOT fall back to Plant 2011 archive windows
  const telemetryStates = [];
  const telemetryController = createPlantTelemetryController({
    onStateChange: (state) => telemetryStates.push(state),
  });

  await telemetryController.run({
    plantId: "SIM-PLANT-WATER-01",
    utilityType: "water",
    meterIds: ["SIM-WTR-M01"],
    parameterCodes: ["water_flow_rate", "total_volume"],
    allowElectricityArchiveFallback: false,
    startTimeUtc: "",
    endTimeUtc: "",
  });
  assert.equal(telemetryStates.at(-1).status, "empty");

  const seenTelemetryUrls = [];
  await telemetryController.run({
    plantId: "SIM-PLANT-WATER-01",
    utilityType: "water",
    meterIds: ["SIM-WTR-M01"],
    parameterCodes: ["water_flow_rate", "total_volume"],
    allowElectricityArchiveFallback: false,
    startTimeUtc: "2026-12-23T18:30:00Z",
    endTimeUtc: "2026-12-24T18:15:00Z",
    limit: 5000,
    fetchImpl: async (url) => {
      seenTelemetryUrls.push(String(url));
      const isFlow = String(url).includes("/parameters/water_flow_rate/");
      return new Response(
        JSON.stringify({
          plant_id: "SIM-PLANT-WATER-01",
          meter_id: "SIM-WTR-M01",
          parameter_code: isFlow ? "water_flow_rate" : "total_volume",
          unit_code: isFlow ? "KL/hr" : "KL",
          unit_symbol: isFlow ? "KL/hr" : "KL",
          has_more: false,
          returned_count: 1,
          points: [
            {
              timestamp_utc: "2026-12-24T18:15:00Z",
              value: isFlow ? 12.5 : 5400.125,
              unit_code: isFlow ? "KL/hr" : "KL",
              quality_flag: "valid",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    },
  });

  assert.equal(telemetryStates.at(-1).status, "success");
  assert.equal(seenTelemetryUrls.length, 2);
  assert.equal(
    telemetryStates.at(-1).data.seriesByParameter.water_flow_rate.unitSymbol,
    "KL/hr",
  );
  assert.equal(
    telemetryStates.at(-1).data.seriesByParameter.total_volume.unitSymbol,
    "KL",
  );

  // 2. Cumulative consumption controller in single-meter strict + multi-meter mode
  const consumptionStates = [];
  const consumptionController = createPeriodConsumptionController({
    onStateChange: (state) => consumptionStates.push(state),
  });

  const seenConsumptionUrls = [];
  await consumptionController.run({
    utilityType: "water",
    plantId: "SIM-PLANT-WATER-01",
    meterIds: ["SIM-WTR-M01"],
    parameterCode: "total_volume",
    periodType: "custom",
    boundaryMode: "strict",
    startTimeUtc: "2026-11-24T18:30:00Z",
    endTimeUtc: "2026-12-24T18:15:00Z",
    fetchImpl: async (url) => {
      seenConsumptionUrls.push(String(url));
      return new Response(
        JSON.stringify({
          plant_id: "SIM-PLANT-WATER-01",
          meter_id: "SIM-WTR-M01",
          parameter_code: "total_volume",
          period_type: "custom",
          boundary_mode: "strict",
          timezone: "Asia/Kolkata",
          consumption_value: "8100.250",
          consumption_kwh: null,
          unit_code: "KL",
          unit_symbol: "KL",
          status: "complete",
          is_continuous_verified: true,
          has_gap_intervals: false,
          expected_interval_seconds: 900,
          cadence_status: "configured",
          interval_count: 2879,
          computed_interval_count: 2879,
          gap_interval_count: 0,
          gap_seconds_total: 0,
          diagnostic_code: "OK",
          quality_warnings: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    },
  });

  const singleCum = consumptionStates.at(-1);
  assert.equal(singleCum.status, "success");
  assert.equal(singleCum.mode, "single_meter");
  assert.equal(singleCum.data.consumptionValue, 8100.25);
  assert.equal(singleCum.data.consumptionKwh, null);
  assert.equal(singleCum.data.unitSymbol, "KL");
  assert.equal(singleCum.data.expectedIntervalSeconds, 900);
  assert.match(seenConsumptionUrls[0], /parameters\/total_volume\/consumption/);
  assert.match(seenConsumptionUrls[0], /boundary_mode=strict/);

  // Multi-meter consumption preserves plant_total_status=blocked_pending_sld
  await consumptionController.run({
    utilityType: "water",
    plantId: "SIM-PLANT-WATER-01",
    meterIds: ["SIM-WTR-M01", "SIM-WTR-M02"],
    parameterCode: "total_volume",
    periodType: "yesterday",
    boundaryMode: "observed_span",
    referenceDateLocal: "2026-12-24",
    fetchImpl: async () =>
      new Response(
        JSON.stringify({
          plant_id: "SIM-PLANT-WATER-01",
          parameter_code: "total_volume",
          period_type: "yesterday",
          boundary_mode: "observed_span",
          timezone: "Asia/Kolkata",
          plant_total_kwh: null,
          plant_total_value: null,
          plant_total_status: "blocked_pending_sld",
          plant_total_reason: "Hierarchy confirmation required.",
          selected_meters_total_kwh: null,
          selected_meters_total_value: "640.500",
          unit_code: "KL",
          unit_symbol: "KL",
          selected_meters_total_status: "partial",
          selected_meters_is_continuous_verified: true,
          selected_meters_has_gap_intervals: false,
          selected_meters_total_note: "Explicit selected sum only.",
          selected_meters_quality_warnings: [],
          requested_meter_count: 2,
          complete_meter_count: 1,
          partial_meter_count: 1,
          unavailable_meter_count: 0,
          meters: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
  });

  const multiCum = consumptionStates.at(-1);
  assert.equal(multiCum.status, "success");
  assert.equal(multiCum.mode, "multi_meter");
  assert.equal(multiCum.data.plantTotalValue, null);
  assert.equal(multiCum.data.plantTotalStatus, "blocked_pending_sld");
  assert.equal(multiCum.data.selectedMetersTotalValue, 640.5);
  assert.equal(multiCum.data.selectedMetersTotalStatus, "partial");
  assert.equal(multiCum.data.unitCode, "KL");

  // 3. Cumulative interval ledger controller with standardIntervalsOnly=true & 100-row cursor loadMore()
  const ledgerStates = [];
  const ledgerController = createCumulativeIntervalsController({
    onStateChange: (state) => ledgerStates.push(state),
  });
  const seenLedgerUrls = [];

  await ledgerController.run({
    plantId: "SIM-PLANT-WATER-01",
    meterId: "SIM-WTR-M01",
    parameterCode: "total_volume",
    startTimeUtc: "2026-11-24T18:30:00Z",
    endTimeUtc: "2026-12-24T18:15:00Z",
    standardIntervalsOnly: true,
    limit: 100,
    fetchImpl: async (url) => {
      seenLedgerUrls.push(String(url));
      const hasCursor = String(url).includes("cursor=");
      return new Response(
        JSON.stringify({
          plant_id: "SIM-PLANT-WATER-01",
          meter_id: "SIM-WTR-M01",
          parameter_code: "total_volume",
          unit_code: "KL",
          unit_symbol: "KL",
          expected_interval_seconds: 900,
          cadence_status: "configured",
          standard_interval_filtering_supported: true,
          pagination_mode: "keyset_cursor",
          has_more: !hasCursor,
          next_cursor: hasCursor ? null : "cursor_page_2",
          returned_count: 1,
          intervals: [
            {
              interval_id: hasCursor ? 2 : 1,
              interval_start_utc: hasCursor
                ? "2026-11-24T19:00:00Z"
                : "2026-11-24T18:45:00Z",
              interval_end_utc: hasCursor
                ? "2026-11-24T19:15:00Z"
                : "2026-11-24T19:00:00Z",
              duration_seconds: 900,
              previous_value: "100.000",
              current_value: "103.500",
              consumption_delta: "3.500",
              unit_code: "KL",
              unit_symbol: "KL",
              interval_classification: "normal_interval",
              calculation_status: "computed",
              diagnostic_code: "NORMAL_INCREMENT",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    },
  });

  assert.equal(ledgerStates.at(-1).status, "success");
  assert.match(seenLedgerUrls[0], /standard_intervals_only=true/);
  assert.match(seenLedgerUrls[0], /limit=100/);
  assert.equal(ledgerStates.at(-1).data.hasMore, true);

  await ledgerController.loadMore();
  assert.equal(seenLedgerUrls.length, 2);
  assert.match(seenLedgerUrls[1], /cursor=cursor_page_2/);
  assert.equal(ledgerStates.at(-1).data.intervals.length, 2);
  assert.equal(ledgerStates.at(-1).data.hasMore, false);
});

test("Water Interval Ledger provides independent 500px scroll container with sticky header and external controls", () => {
  const sectionSource = fs.readFileSync(
    path.resolve("src/components/water/CumulativeWaterSection.jsx"),
    "utf8",
  );
  const cssSource = fs.readFileSync(
    path.resolve("src/pages/WaterPage.css"),
    "utf8",
  );

  // Controls, trace summary, and pagination footer remain outside .water-ledger-scroll
  const headerIdx = sectionSource.indexOf('className="water-panel-heading water-ledger-header"');
  const statusSelectIdx = sectionSource.indexOf(
    'aria-label="Filter Water interval ledger by calculation status"',
  );
  const standardToggleIdx = sectionSource.indexOf("Standard 900s intervals only");
  const cadenceSummaryIdx = sectionSource.indexOf(
    "Cadence: <code>{ledger.data.cadenceStatus}</code>",
  );
  const scrollContainerIdx = sectionSource.indexOf(
    'className="water-table-scroll water-ledger-scroll"',
  );
  const ledgerFooterIdx = sectionSource.indexOf('className="water-ledger-footer"');

  assert.ok(headerIdx > -1, "Expected ledger header");
  assert.ok(statusSelectIdx > headerIdx, "Expected status filter inside header");
  assert.ok(standardToggleIdx > statusSelectIdx, "Expected 900s checkbox inside header");
  assert.ok(cadenceSummaryIdx > standardToggleIdx, "Expected loaded/cadence summary above scroll box");
  assert.ok(scrollContainerIdx > cadenceSummaryIdx, "Expected .water-ledger-scroll after summary");
  assert.ok(ledgerFooterIdx > scrollContainerIdx, "Expected pagination footer outside .water-ledger-scroll");

  // CSS rules define independent 500px scroll box and opaque sticky table header
  assert.match(
    cssSource,
    /\.water-ledger-scroll\s*\{[^}]*max-height:\s*500px;[^}]*overflow-y:\s*auto;[^}]*overflow-x:\s*auto;/s,
  );
  assert.match(
    cssSource,
    /\.water-ledger-scroll\s+\.water-data-table\s+thead\s+th\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;[^}]*z-index:\s*2;[^}]*background:\s*#f6f9fc;/s,
  );
});

test("Water chart tooltip uses scoped light-theme styling without overriding Electricity chart tooltips", () => {
  const cssSource = fs.readFileSync(
    path.resolve("src/pages/WaterPage.css"),
    "utf8",
  );

  // Must not define unscoped .electricity-chart-tooltip in WaterPage.css
  assert.equal(/^\.electricity-chart-tooltip\b/m.test(cssSource), false);
  assert.equal(cssSource.includes("rgba(15, 23, 42, 0.94)"), false);

  // Scoped light-theme card, subtle border, soft shadow, readable dark text, pointer-events: none
  assert.match(
    cssSource,
    /\.water-trend-wrap\s+\.recharts-tooltip-wrapper\s*\{[^}]*pointer-events:\s*none;/s,
  );
  const tooltipRuleMatch = cssSource.match(
    /\.water-trend-wrap\s+\.electricity-chart-tooltip\s*\{([^}]*)\}/s,
  );
  assert.ok(tooltipRuleMatch, "Expected scoped .water-trend-wrap .electricity-chart-tooltip rule");
  const tooltipRuleBody = tooltipRuleMatch[1];
  assert.match(tooltipRuleBody, /background:\s*#ffffff;/);
  assert.match(tooltipRuleBody, /color:\s*#1e293b;/);
  assert.match(tooltipRuleBody, /border:\s*1px\s+solid\s+#dbe4ef;/);
  assert.match(tooltipRuleBody, /border-radius:\s*10px;/);
  assert.match(
    cssSource,
    /\.water-trend-wrap\s+\.tooltip-series-row\s+strong\s*\{[^}]*color:\s*#0f172a;[^}]*font-weight:\s*700;/s,
  );
});

test("Water flow-rate chart defines explicit non-zero .trend-chart-frame height independently of ElectricityPage.css", () => {
  const cssSource = fs.readFileSync(
    path.resolve("src/pages/WaterPage.css"),
    "utf8",
  );
  const waterPageSource = fs.readFileSync(
    path.resolve("src/pages/WaterPage.jsx"),
    "utf8",
  );

  // WaterPage must not import ElectricityPage.css
  assert.equal(waterPageSource.includes("ElectricityPage.css"), false);
  assert.match(waterPageSource, /className="water-trend-wrap"/);

  // WaterPage.css defines an explicit non-zero height for .water-trend-wrap .trend-chart-frame
  const frameRuleMatch = cssSource.match(
    /\.water-trend-wrap\s+\.trend-chart-frame\s*\{([^}]*)\}/s,
  );
  assert.ok(frameRuleMatch, "Expected scoped .water-trend-wrap .trend-chart-frame rule");
  const frameRuleBody = frameRuleMatch[1];
  assert.match(frameRuleBody, /width:\s*100%;/);
  const heightMatch = frameRuleBody.match(/height:\s*(\d+)px;/);
  assert.ok(heightMatch && Number(heightMatch[1]) > 0, "Expected explicit non-zero px height");
  assert.equal(Number(heightMatch[1]), 280);

  // Scoped trend heading & legend rules also exist independently of ElectricityPage.css
  assert.match(cssSource, /\.water-trend-wrap\s+\.trend-panel\s*\{/);
  assert.match(cssSource, /\.water-trend-wrap\s+\.trend-heading\s*\{/);
  assert.match(cssSource, /\.water-trend-wrap\s+\.trend-series-legend\s*\{/);
});
