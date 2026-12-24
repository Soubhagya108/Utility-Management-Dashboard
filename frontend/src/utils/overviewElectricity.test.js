import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { ApiError } from "../api/client.js";
import {
  createPlantMetersController,
  createPlantTelemetryController,
} from "../hooks/usePlantTelemetry.js";
import {
  buildOverviewElectricityKpiCard,
  buildOverviewElectricitySummary,
  formatOverviewParameterRange,
  resolveOverviewElectricityStatus,
} from "./overviewElectricity.js";

test("buildOverviewElectricitySummary computes meter-level metrics without cross-meter sums and keeps missing as Unavailable", () => {
  const registeredMeters = [
    { meterId: "2", meterName: "Plant_SSC_1" },
    { meterId: "16", meterName: "WBL_1_Coil_Feed_Line" },
    { meterId: "24", meterName: "MBL" },
  ];

  const telemetryData = {
    mode: "multi_meter",
    window: {
      startTimeUtc: "2026-12-20T07:08:26Z",
      endTimeUtc: "2026-12-21T07:08:27Z",
    },
    seriesByParameter: {
      active_power: {
        meters: [
          {
            meterId: "2",
            unitSymbol: "kW",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: 194.257,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
          {
            meterId: "16",
            unitSymbol: "kW",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: -0.0329,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
        ],
      },
      reactive_power: {
        meters: [
          {
            meterId: "2",
            unitSymbol: "kVAr",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: 78.613,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
        ],
      },
      apparent_power: { meters: [] },
      power_factor: {
        meters: [
          {
            meterId: "16",
            unitSymbol: "ratio",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: -0.999,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
        ],
      },
      frequency: {
        meters: [
          {
            meterId: "2",
            unitSymbol: "Hz",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: 49.887,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
        ],
      },
    },
  };

  const summary = buildOverviewElectricitySummary({ registeredMeters, telemetryData });
  assert.equal(summary.totalRegisteredMeters, 3);
  assert.equal(summary.reportingMeterCount, 2);
  assert.equal(summary.latestTimestampUtc, "2026-12-21T07:08:26Z");
  assert.equal(summary.parameterRanges.active_power.min, -0.0329);
  assert.equal(summary.parameterRanges.active_power.max, 194.257);
  assert.equal(summary.parameterRanges.power_factor.min, -0.999);
  assert.equal(summary.parameterRanges.apparent_power.hasValues, false);
  assert.equal(formatOverviewParameterRange(summary.parameterRanges.apparent_power), "Unavailable");
  assert.equal(formatOverviewParameterRange(summary.parameterRanges.active_power), "-0.0329 to 194.26 kW");

  const m16 = summary.meterRows.find((r) => r.meterId === "16");
  assert.equal(m16.activePower, -0.0329);
  assert.equal(m16.powerFactor, -0.999);
  assert.equal(m16.reactivePower, null);
  assert.equal(m16.apparentPower, null);

  const cardProps = buildOverviewElectricityKpiCard({
    status: "success",
    plantLabel: "Plant 2011 (ID: 2011)",
    summary,
  });
  assert.equal(cardProps.value, "2 / 3");
  assert.equal(cardProps.unit, "reporting meters");
  assert.equal(cardProps.stats[1].value, "Pending");
  assert.equal(cardProps.stats[2].value, "Pending");
  assert.equal(cardProps.stats[0].value.includes("194.22"), false);
});

test("resolveOverviewElectricityStatus transitions cleanly across loading, unconfigured, empty, error, and retry", async () => {
  assert.equal(
    resolveOverviewElectricityStatus({ plantsStatus: "loading" }),
    "loading",
  );
  assert.equal(
    resolveOverviewElectricityStatus({
      plantsStatus: "success",
      selectedPlantId: "2012",
      metersStatus: "empty",
      summary: { totalRegisteredMeters: 0, reportingMeterCount: 0 },
    }),
    "unconfigured",
  );
  assert.equal(
    resolveOverviewElectricityStatus({
      plantsStatus: "success",
      selectedPlantId: "2012",
      metersStatus: "success",
      telemetryStatus: "empty",
      summary: { totalRegisteredMeters: 2, reportingMeterCount: 0 },
    }),
    "empty",
  );

  // Simulated plant switch & error + retry recovery through existing controllers
  let failOnce = true;
  const states = [];
  const metersCtrl = createPlantMetersController({
    loadMeters: async ({ plantId }) => {
      if (plantId === "2012") {
        return { plantId: "2012", items: [], total: 0, hasMore: false };
      }
      if (failOnce) {
        failOnce = false;
        throw new ApiError("Database unavailable", { status: 503 });
      }
      return {
        plantId: "2011",
        items: [{ meterId: "2", meterName: "Plant_SSC_1" }],
        total: 1,
        hasMore: false,
      };
    },
    onStateChange: (s) => states.push(s),
  });

  await metersCtrl.run({ plantId: "2011" });
  assert.equal(states[states.length - 1].status, "error");

  // Retry succeeds
  await metersCtrl.run({ plantId: "2011" });
  assert.equal(states[states.length - 1].status, "success");
  assert.equal(states[states.length - 1].data.items.length, 1);

  // Switching to Plant 2012 returns empty instead of Plant 2011 meters
  await metersCtrl.run({ plantId: "2012" });
  assert.equal(states[states.length - 1].status, "empty");
  assert.equal(states[states.length - 1].data.items.length, 0);

  // Single-meter telemetry controller resolves cleanly without leaking multi-plant data
  const tStates = [];
  const tCtrl = createPlantTelemetryController({
    loadSingleSeries: async ({ plantId, parameterCode }) => ({
      plantId,
      meterId: "2",
      meterName: "Plant_SSC_1",
      parameterCode,
      unitSymbol: "kW",
      points: [],
      summary: {
        latestPoint: null,
        latestValue: null,
        average: null,
        minimum: null,
        maximum: null,
        validCount: 0,
      },
    }),
    onStateChange: (s) => tStates.push(s),
  });
  await tCtrl.run({ plantId: "2012", meterIds: ["2"], parameterCodes: ["active_power"] });
  assert.equal(tStates[tStates.length - 1].status, "empty");
});

test("OverviewElectricitySection SSR renders live meter table, negative values, Unavailable cells, and error/empty/unconfigured states", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const { default: OverviewElectricitySection } = await vite.ssrLoadModule(
      "/src/components/overview/OverviewElectricitySection.jsx",
    );

    const summary = buildOverviewElectricitySummary({
      registeredMeters: [
        { meterId: "2", meterName: "Plant_SSC_1" },
        { meterId: "16", meterName: "WBL_1_Coil_Feed_Line" },
      ],
      telemetryData: {
        mode: "multi_meter",
        seriesByParameter: {
          active_power: {
            meters: [
              {
                meterId: "2",
                unitSymbol: "kW",
                points: [
                  {
                    timestampUtc: "2026-12-21T07:08:26Z",
                    timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                    value: 194.257,
                    qualityStatus: "valid",
                    isUsableForOfficialKpi: true,
                  },
                ],
              },
              {
                meterId: "16",
                unitSymbol: "kW",
                points: [
                  {
                    timestampUtc: "2026-12-21T07:08:26Z",
                    timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                    value: -0.0329,
                    qualityStatus: "valid",
                    isUsableForOfficialKpi: true,
                  },
                ],
              },
            ],
          },
          power_factor: {
            meters: [
              {
                meterId: "16",
                unitSymbol: "ratio",
                points: [
                  {
                    timestampUtc: "2026-12-21T07:08:26Z",
                    timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                    value: -0.999,
                    qualityStatus: "valid",
                    isUsableForOfficialKpi: true,
                  },
                ],
              },
            ],
          },
        },
      },
    });

    const successHtml = renderToStaticMarkup(
      React.createElement(OverviewElectricitySection, {
        status: "success",
        plantId: "2011",
        plantLabel: "Plant 2011",
        summary,
        onRetry: () => {},
        onOpenElectricity: () => {},
      }),
    );
    assert.match(successHtml, /Meter-level electrical telemetry \(Plant 2011\)/);
    assert.match(successHtml, /#16 · WBL_1_Coil_Feed_Line/);
    assert.match(successHtml, /-0\.0329/);
    assert.match(successHtml, /-0\.999/);
    assert.match(successHtml, /Unavailable/);
    assert.match(successHtml, /Pending validation/);
    assert.match(successHtml, /2026-12-21T07:08:26Z/);
    assert.equal(successHtml.includes("194.22"), false);

    const errorHtml = renderToStaticMarkup(
      React.createElement(OverviewElectricitySection, {
        status: "error",
        plantId: "2011",
        plantLabel: "Plant 2011",
        error: new Error("Telemetry query timed out"),
        onRetry: () => {},
      }),
    );
    assert.match(errorHtml, /Unable to load electricity telemetry/);
    assert.match(errorHtml, /Retry/);

    const unconfiguredHtml = renderToStaticMarkup(
      React.createElement(OverviewElectricitySection, {
        status: "unconfigured",
        plantId: "2012",
        plantLabel: "Plant 2012",
      }),
    );
    assert.match(unconfiguredHtml, /Electricity telemetry not configured/);
    assert.match(unconfiguredHtml, /Plant 2012/);
    assert.equal(unconfiguredHtml.includes("WBL_1_Coil_Feed_Line"), false);
  } finally {
    await vite.close();
  }
});
