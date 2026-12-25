import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import {
  AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS,
  cloneGraphSettings,
  countSelectedAvailableGraphs,
  createDefaultGraphSettings,
  ELECTRICITY_GRAPH_PARAMETERS,
  getAppliedThresholds,
  toggleAllAvailableGraphs,
  toggleParameterThreshold,
  toggleParameterVisibility,
  updateParameterThresholdInput,
  validateGraphSettingsDraft,
} from "./electricityGraphSettings.js";
import {
  buildMultiSeriesChartData,
  buildSingleSeriesChartData,
  computeYAxisDomain,
} from "./telemetryChart.js";

test("ELECTRICITY_GRAPH_PARAMETERS lists all 10 parameters and blocks unavailable selection", () => {
  assert.equal(ELECTRICITY_GRAPH_PARAMETERS.length, 10);
  assert.equal(AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS.length, 8);

  const unavailableKeys = ["mdi", "peak_hour_consumption"];

  let settings = createDefaultGraphSettings();
  assert.equal(countSelectedAvailableGraphs(settings), 8);

  for (const key of unavailableKeys) {
    assert.equal(settings[key].visible, false);
    settings = toggleParameterVisibility(settings, key, true);
    settings = toggleParameterThreshold(settings, key, true);
    assert.equal(settings[key].visible, false);
    assert.equal(settings[key].thresholdEnabled, false);
  }

  for (const key of ["current", "voltage_p2n", "voltage_p2p"]) {
    assert.equal(settings[key].visible, true);
    settings = toggleParameterThreshold(settings, key, true);
    assert.equal(settings[key].thresholdEnabled, true);
  }

  settings = toggleParameterVisibility(settings, "active_power", false);
  assert.equal(settings.active_power.visible, false);
  assert.equal(countSelectedAvailableGraphs(settings), 7);

  settings = toggleAllAvailableGraphs(settings, false);
  assert.equal(countSelectedAvailableGraphs(settings), 0);

  settings = toggleAllAvailableGraphs(settings, true);
  assert.equal(countSelectedAvailableGraphs(settings), 8);
  for (const key of unavailableKeys) {
    assert.equal(settings[key].visible, false);
  }
});

test("threshold configuration is independent, validates numeric Low < High, and supports cancel discard", () => {
  const applied = createDefaultGraphSettings();
  let draft = cloneGraphSettings(applied);

  // Enable threshold independently without hiding graph
  draft = toggleParameterThreshold(draft, "active_power", true);
  assert.equal(draft.active_power.visible, true);
  assert.equal(draft.active_power.thresholdEnabled, true);
  assert.equal(draft.reactive_power.thresholdEnabled, false);

  // Reject incomplete range
  let validation = validateGraphSettingsDraft(draft);
  assert.equal(validation.isValid, false);
  assert.match(validation.errors.active_power, /Enter both Low and High/i);

  // Reject non-numeric input
  draft = updateParameterThresholdInput(draft, "active_power", "lowInput", "abc");
  draft = updateParameterThresholdInput(draft, "active_power", "highInput", "100");
  validation = validateGraphSettingsDraft(draft);
  assert.equal(validation.isValid, false);
  assert.match(validation.errors.active_power, /valid numbers/i);

  // Reject Low >= High
  draft = updateParameterThresholdInput(draft, "active_power", "lowInput", "100");
  draft = updateParameterThresholdInput(draft, "active_power", "highInput", "50");
  validation = validateGraphSettingsDraft(draft);
  assert.equal(validation.isValid, false);
  assert.match(validation.errors.active_power, /strictly less than High/i);

  draft = updateParameterThresholdInput(draft, "active_power", "lowInput", "50");
  validation = validateGraphSettingsDraft(draft);
  assert.equal(validation.isValid, false);

  // Cancel discards draft changes (applied remains untouched)
  assert.equal(getAppliedThresholds(applied, "active_power"), null);

  // Valid signed negative-to-positive thresholds pass
  draft = updateParameterThresholdInput(draft, "active_power", "lowInput", "-5");
  draft = updateParameterThresholdInput(draft, "active_power", "highInput", "200");
  draft = toggleParameterThreshold(draft, "power_factor", true);
  draft = updateParameterThresholdInput(draft, "power_factor", "lowInput", "-0.95");
  draft = updateParameterThresholdInput(draft, "power_factor", "highInput", "0.95");
  validation = validateGraphSettingsDraft(draft);
  assert.equal(validation.isValid, true);

  assert.deepEqual(getAppliedThresholds(draft, "active_power"), { low: -5, high: 200 });
  assert.deepEqual(getAppliedThresholds(draft, "power_factor"), { low: -0.95, high: 0.95 });

  // Disabling threshold keeps graph visible
  const disabledDraft = toggleParameterThreshold(draft, "active_power", false);
  assert.equal(disabledDraft.active_power.visible, true);
  assert.equal(getAppliedThresholds(disabledDraft, "active_power"), null);
});

test("threshold domain expansion preserves negative telemetry values without clamping to zero", () => {
  const domainNegativeTelemetryPositiveThreshold = computeYAxisDomain(
    [-0.0329, 7.4103],
    { low: 2, high: 10 },
  );
  assert.ok(domainNegativeTelemetryPositiveThreshold[0] < -0.0329);
  assert.ok(domainNegativeTelemetryPositiveThreshold[1] > 10);

  const singleChart = buildSingleSeriesChartData(
    [
      { timestampUtc: "2026-12-20T08:00:00Z", value: -0.0329, qualityStatus: "valid" },
      { timestampUtc: "2026-12-20T09:00:00Z", value: 12.5, qualityStatus: "valid" },
    ],
    { low: -10, high: 20 },
  );
  assert.equal(singleChart.hasNegativeValues, true);
  assert.ok(singleChart.yDomain[0] < -10);
  assert.ok(singleChart.yDomain[1] > 20);
  assert.equal(singleChart.rows[0].plotValue, -0.0329);

  const multiChart = buildMultiSeriesChartData(
    [
      {
        seriesKey: "meter_3",
        meterId: "3",
        label: "#3 Slitting_Line",
        points: [{ timestampUtc: "2026-12-20T08:00:00Z", value: -103.1062, qualityStatus: "valid" }],
      },
    ],
    { low: -50, high: 50 },
  );
  assert.ok(multiChart.yDomain[0] < -103.1062);
  assert.ok(multiChart.yDomain[1] > 50);
  assert.equal(multiChart.rows[0].meter_3, -103.1062);
});

test("GraphThresholdSelector, ElectricalTrendChart thresholds, and ElectricityPage render cleanly in React SSR", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [
      { default: GraphThresholdSelector },
      { default: ElectricalTrendChart },
      { default: ElectricityPage },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/components/electricity/GraphThresholdSelector.jsx"),
      vite.ssrLoadModule("/src/components/charts/ElectricalTrendChart.jsx"),
      vite.ssrLoadModule("/src/pages/ElectricityPage.jsx"),
    ]);

    const defaultSettings = createDefaultGraphSettings();
    const closedHtml = renderToStaticMarkup(
      React.createElement(GraphThresholdSelector, {
        isOpen: false,
        onOpenChange: () => {},
        appliedSettings: defaultSettings,
        onApply: () => {},
      }),
    );
    assert.match(closedHtml, /Graphs &amp; Thresholds \(8\/8\)/);
    assert.match(closedHtml, /aria-expanded="false"/);
    assert.equal(closedHtml.includes('role="dialog"'), false);

    const openHtml = renderToStaticMarkup(
      React.createElement(GraphThresholdSelector, {
        isOpen: true,
        onOpenChange: () => {},
        appliedSettings: defaultSettings,
        onApply: () => {},
      }),
    );
    assert.match(openHtml, /aria-expanded="true"/);
    assert.match(openHtml, /role="dialog"/);
    assert.match(openHtml, /Show all available graphs/);
    assert.match(openHtml, /Current/);
    assert.match(openHtml, /Phase-to-Phase Voltage/);
    assert.match(openHtml, /Phase-to-Neutral Voltage/);
    assert.match(openHtml, /Maximum Demand Indicator/);
    assert.match(openHtml, /Peak Hour Consumption/);
    assert.match(openHtml, /disabled=""/);
    assert.match(openHtml, /Apply/);
    assert.match(openHtml, /Cancel/);

    const chartWithThresholdsHtml = renderToStaticMarkup(
      React.createElement(ElectricalTrendChart, {
        title: "Active Power",
        unit: "kW",
        parameterCode: "active_power",
        thresholds: { low: -1, high: 20 },
        seriesList: [
          {
            seriesKey: "meter_16",
            meterId: "16",
            label: "#16 WBL_1_Coil_Feed_Line",
            color: "#3478d6",
            points: [
              { timestampUtc: "2026-12-20T08:00:00Z", value: -0.0329, qualityStatus: "valid" },
            ],
          },
        ],
      }),
    );
    assert.match(chartWithThresholdsHtml, /Low threshold: -1 kW/);
    assert.match(chartWithThresholdsHtml, /High threshold: 20 kW/);
    assert.match(chartWithThresholdsHtml, /Includes negative values/);

    const pageHtml = renderToStaticMarkup(React.createElement(ElectricityPage));
    assert.match(pageHtml, /Graphs &amp; Thresholds \(8\/8\)/);
    assert.match(pageHtml, /Plant 2011 \(ID: 2011\)/);

    let customDraft = cloneGraphSettings(defaultSettings);
    customDraft = toggleParameterThreshold(customDraft, "current", true);
    customDraft = updateParameterThresholdInput(customDraft, "current", "lowInput", "10");
    customDraft = updateParameterThresholdInput(customDraft, "current", "highInput", "180");
    customDraft = toggleParameterThreshold(customDraft, "voltage_p2n", true);
    customDraft = updateParameterThresholdInput(customDraft, "voltage_p2n", "lowInput", "210");
    customDraft = updateParameterThresholdInput(customDraft, "voltage_p2n", "highInput", "250");
    const customValidation = validateGraphSettingsDraft(customDraft);
    assert.equal(customValidation.isValid, true);
    assert.deepEqual(getAppliedThresholds(customDraft, "current"), { low: 10, high: 180 });
    assert.deepEqual(getAppliedThresholds(customDraft, "voltage_p2n"), { low: 210, high: 250 });
  } finally {
    await vite.close();
  }
});
