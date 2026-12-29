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
  evaluateOverviewElectricityConsumption,
  formatOverviewParameterRange,
  resolveOverviewElectricityPeriodQuery,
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

  // Default idle/blocked state puts kWh consumption in primary KPI and keeps meter count visible
  const cardProps = buildOverviewElectricityKpiCard({
    status: "success",
    plantLabel: "Plant 2011 (ID: 2011)",
    summary,
    consumptionStatus: "success",
    consumptionData: {
      plantTotalValue: null,
      plantTotalKwh: null,
      plantTotalStatus: "blocked_pending_sld",
      selectedMetersTotalValue: 99999,
      selectedMetersTotalKwh: 99999,
      selectedMetersTotalStatus: "complete",
      unavailableCount: 0,
      partialCount: 0,
      unitSymbol: "kWh",
    },
    periodLabel: "Today (IST)",
  });
  assert.equal(cardProps.value, "Unavailable");
  assert.equal(cardProps.unit, "kWh · Pending SLD");
  assert.equal(cardProps.stats[0].label, "Meters");
  assert.equal(cardProps.stats[0].value, "2 / 3 reporting");
  assert.equal(cardProps.stats[1].label, "Meter kW");
  assert.equal(cardProps.stats[2].label, "SLD status");
  assert.equal(cardProps.stats[2].value, "Blocked · Pending SLD");
  assert.match(cardProps.reportingPeriod, /Today \(IST\) · Plant total blocked pending SLD/);
  assert.equal(cardProps.stats[1].value.includes("194.22"), false);
  assert.equal(String(cardProps.value).includes("99,999"), false);
});

test("Overview Electricity kWh KPI handles valid total, unavailable consumption, incomplete period, missing meters, and period mapping", async () => {
  const fullSummary = {
    totalRegisteredMeters: 3,
    reportingMeterCount: 3,
    latestTimestampUtc: "2026-12-21T07:08:26Z",
    parameterRanges: {
      active_power: {
        parameterCode: "active_power",
        unit: "kW",
        hasValues: true,
        min: 10,
        max: 100,
      },
    },
  };

  // 1. Valid verified plant consumption (SLD approved)
  const validCard = buildOverviewElectricityKpiCard({
    status: "success",
    plantLabel: "Plant X (ID: X)",
    summary: fullSummary,
    consumptionStatus: "success",
    consumptionData: {
      plantTotalValue: 14250.5,
      plantTotalKwh: 14250.5,
      plantTotalStatus: "complete",
      selectedMetersTotalStatus: "complete",
      unavailableCount: 0,
      partialCount: 0,
      unitSymbol: "kWh",
    },
    periodLabel: "Month (IST)",
  });
  assert.equal(validCard.value, "14,250.5");
  assert.equal(validCard.unit, "kWh");
  assert.equal(validCard.stats[0].value, "3 / 3 reporting");
  assert.equal(validCard.stats[2].value, "Verified SLD total");
  assert.match(validCard.reportingPeriod, /Month \(IST\) · Verified SLD total/);

  // 2. No available consumption
  const emptyConsumption = evaluateOverviewElectricityConsumption({
    consumptionStatus: "empty",
    summary: fullSummary,
    periodLabel: "Today (IST)",
  });
  assert.equal(emptyConsumption.value, "Unavailable");
  assert.equal(emptyConsumption.unit, "kWh");
  assert.match(emptyConsumption.reportingNote, /No consumption data available/);

  // 3. Incomplete reporting period (strict missing bounds & unprorated partial)
  const strictIncomplete = evaluateOverviewElectricityConsumption({
    consumptionStatus: "success",
    summary: fullSummary,
    consumptionData: {
      plantTotalStatus: "unavailable",
      plantTotalValue: null,
      plantTotalKwh: null,
      boundaryMode: "strict",
      selectedMetersTotalStatus: "unavailable",
      unavailableCount: 0,
      partialCount: 0,
      unitSymbol: "kWh",
    },
    periodLabel: "Today (IST)",
  });
  assert.equal(strictIncomplete.value, "Unavailable");
  assert.match(strictIncomplete.reportingNote, /Incomplete reporting period/);

  const partialPeriod = evaluateOverviewElectricityConsumption({
    consumptionStatus: "success",
    summary: fullSummary,
    consumptionData: {
      plantTotalStatus: "partial",
      plantTotalValue: 512.25,
      plantTotalKwh: 512.25,
      boundaryMode: "observed_span",
      unavailableCount: 0,
      partialCount: 2,
      unitSymbol: "kWh",
    },
    periodLabel: "Week (7d IST)",
  });
  assert.equal(partialPeriod.value, "512.25");
  assert.equal(partialPeriod.unit, "kWh (Partial · Unprorated)");
  assert.match(partialPeriod.reportingNote, /Incomplete reporting period \(unprorated\)/);

  // 4. Missing meter readings (refuses to invent total even when plantTotalStatus is not blocked)
  const missingMetersCard = buildOverviewElectricityKpiCard({
    status: "success",
    plantLabel: "Plant X (ID: X)",
    summary: { ...fullSummary, reportingMeterCount: 2 },
    consumptionStatus: "success",
    consumptionData: {
      plantTotalStatus: "unavailable",
      plantTotalValue: null,
      plantTotalKwh: null,
      unavailableCount: 1,
      partialCount: 0,
      unitSymbol: "kWh",
    },
    periodLabel: "Today (IST)",
  });
  assert.equal(missingMetersCard.value, "Unavailable");
  assert.equal(missingMetersCard.stats[0].value, "2 / 3 reporting");
  assert.match(missingMetersCard.reportingPeriod, /Missing meter readings/);

  // 5. Period query anchoring in Asia/Kolkata for Today / Week / Month
  const todayQ = resolveOverviewElectricityPeriodQuery({
    selectedPeriod: "Today",
    latestTimestampUtc: "2026-12-21T07:08:26Z",
    timezone: "Asia/Kolkata",
  });
  assert.equal(todayQ.periodType, "today");
  assert.equal(todayQ.boundaryMode, "strict");
  assert.equal(todayQ.referenceDateLocal, "2026-12-21");

  const weekQ = resolveOverviewElectricityPeriodQuery({
    selectedPeriod: "Week",
    latestTimestampUtc: "2026-12-21T07:08:26Z",
    timezone: "Asia/Kolkata",
  });
  assert.equal(weekQ.periodType, "custom");
  assert.equal(weekQ.boundaryMode, "strict");
  assert.equal(weekQ.startTimeUtc, "2026-12-14T18:30:00.000Z");
  assert.equal(weekQ.endTimeUtc, "2026-12-21T18:30:00.000Z");

  const monthQ = resolveOverviewElectricityPeriodQuery({
    selectedPeriod: "Month",
    latestTimestampUtc: "2026-12-21T07:08:26Z",
    timezone: "Asia/Kolkata",
  });
  assert.equal(monthQ.periodType, "current_month");
  assert.equal(monthQ.referenceDateLocal, "2026-12-21");

  // 6. SSR integration for DashboardPage OverviewElectricityCard
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });
  try {
    const { OverviewElectricityCard } = await vite.ssrLoadModule(
      "/src/pages/DashboardPage.jsx",
    );
    const blockedProps = buildOverviewElectricityKpiCard({
      status: "success",
      plantLabel: "Plant 2011 (ID: 2011)",
      summary: { ...fullSummary, totalRegisteredMeters: 31, reportingMeterCount: 31 },
      consumptionStatus: "success",
      consumptionData: {
        plantTotalStatus: "blocked_pending_sld",
        plantTotalValue: null,
        plantTotalKwh: null,
        selectedMetersTotalKwh: 8888,
        unavailableCount: 1,
        unitSymbol: "kWh",
      },
      periodLabel: "Today (IST)",
    });

    const html = renderToStaticMarkup(
      React.createElement(OverviewElectricityCard, {
        cardProps: blockedProps,
        selectedPlantId: "2011",
        onOpenElectricity: () => {},
      }),
    );
    assert.match(html, /<strong>Unavailable<\/strong><span>kWh · Pending SLD<\/span>/);
    assert.match(html, /31 \/ 31 reporting/);
    assert.match(html, /Blocked · Pending SLD/);
    assert.match(html, /Open Electricity monitoring/);
    assert.equal(html.includes("8,888"), false);
  } finally {
    await vite.close();
  }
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
