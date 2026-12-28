import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("React SSR renders Plant 2011 ElectricityPage, KPI stats, negative-domain chart, and hides Chakan/Pune/Vithalapur mock data", async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    optimizeDeps: { noDiscovery: true },
  });

  try {
    const [
      { default: ElectricityPage },
      { default: DashboardPage },
      { default: ElectricalTrendChart },
      { default: KpiCard },
      { default: PlantSelectionProvider },
    ] = await Promise.all([
      vite.ssrLoadModule("/src/pages/ElectricityPage.jsx"),
      vite.ssrLoadModule("/src/pages/DashboardPage.jsx"),
      vite.ssrLoadModule("/src/components/charts/ElectricalTrendChart.jsx"),
      vite.ssrLoadModule("/src/components/cards/KpiCard.jsx"),
      vite.ssrLoadModule("/src/context/PlantSelectionProvider.jsx"),
    ]);

    const sharedContextHtml = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "3055" },
        React.createElement(ElectricityPage),
      ),
    );
    assert.match(sharedContextHtml, /Plant 3055 \(ID: 3055\)/);

    const overviewHtml = renderToStaticMarkup(
      React.createElement(
        PlantSelectionProvider,
        { enabled: false, initialPlantId: "2011" },
        React.createElement(DashboardPage),
      ),
    );
    assert.equal(
      overviewHtml.includes("Cumulative energy consumption &amp; interval ledger"),
      false,
    );

    const pageHtml = renderToStaticMarkup(React.createElement(ElectricityPage));
    assert.match(pageHtml, /Plant 2011 \(ID: 2011\)/);
    assert.match(pageHtml, /2026-12-20T07:08:26Z/);
    assert.match(pageHtml, /2026-12-21T07:08:27Z/);
    assert.match(pageHtml, /Cumulative energy consumption &amp; interval ledger/);
    assert.match(pageHtml, /Archive full span \(23h 08m\)/);
    assert.match(pageHtml, /Historical observed coverage · 23h 08m 26s \(Not a full calendar day\)/);
    assert.match(pageHtml, /2026-12-20T08:00:00Z to 2026-12-21T07:08:26Z/);
    assert.match(pageHtml, /Standard intervals only \(unavailable · NULL cadence\)/);
    assert.match(pageHtml, /Active Power/);
    assert.match(pageHtml, /Reactive Power/);
    assert.match(pageHtml, /Apparent Power/);
    assert.match(pageHtml, /Power Factor/);
    assert.match(pageHtml, /Frequency/);
    assert.match(pageHtml, /Current/);
    assert.match(pageHtml, /Phase-to-Neutral Voltage/);
    assert.match(pageHtml, /Phase-to-Phase Voltage/);
    assert.match(pageHtml, /Loading Plant 2011 meters/);
    assert.match(pageHtml, /Pending engineering validation/);
    assert.equal(pageHtml.includes("Chakan"), false);
    assert.equal(pageHtml.includes("Vithalapur"), false);
    assert.equal(pageHtml.includes("Pune"), false);

    const chartHtml = renderToStaticMarkup(
      React.createElement(ElectricalTrendChart, {
        title: "Reactive Power",
        unit: "kVAr",
        parameterCode: "reactive_power",
        seriesList: [
          {
            seriesKey: "meter_16",
            meterId: "16",
            label: "#16 WBL_1_Coil_Feed_Line",
            color: "#c17a21",
            points: [
              { timestampUtc: "2026-12-20T08:00:00Z", value: -103.1062, qualityStatus: "valid" },
              { timestampUtc: "2026-12-20T09:00:00Z", value: 15.2, qualityStatus: "valid" },
            ],
          },
        ],
      }),
    );
    assert.match(chartHtml, /Includes negative values/);
    assert.match(chartHtml, /#16 WBL_1_Coil_Feed_Line/);
    assert.match(chartHtml, /kVAr/);

    const emptyChartHtml = renderToStaticMarkup(
      React.createElement(ElectricalTrendChart, {
        title: "Active Power",
        unit: "kW",
        seriesList: [],
        emptyMessage: "No usable Active Power readings in this window.",
      }),
    );
    assert.match(emptyChartHtml, /No usable Active Power readings in this window/);

    const kpiHtml = renderToStaticMarkup(
      React.createElement(KpiCard, {
        title: "Active Power",
        subtitle: "#16 · WBL_1_Coil_Feed_Line",
        value: "-0.0329",
        unit: "kW",
        tone: "blue",
        icon: () => React.createElement("span", null, "icon"),
        stats: [
          { label: "Avg", value: "3.69" },
          { label: "Max", value: "7.41" },
          { label: "Min", value: "-0.0329" },
        ],
        reportingPeriod: "Full archive (24h) · 19 valid samples",
      }),
    );
    assert.match(kpiHtml, /-0\.0329/);
    assert.match(kpiHtml, /WBL_1_Coil_Feed_Line/);
    assert.match(kpiHtml, /Avg/);
    assert.match(kpiHtml, /Max/);
    assert.match(kpiHtml, /Min/);

    const currentChartHtml = renderToStaticMarkup(
      React.createElement(ElectricalTrendChart, {
        title: "Current",
        unit: "A",
        parameterCode: "current",
        seriesList: [
          {
            seriesKey: "meter_2",
            meterId: "2",
            label: "#2 Plant_SSC_1",
            color: "#0f766e",
            points: [
              { timestampUtc: "2026-12-20T08:00:00Z", value: 125.4, qualityStatus: "valid" },
            ],
          },
        ],
      }),
    );
    assert.match(currentChartHtml, /Current/);
    assert.match(currentChartHtml, /#2 Plant_SSC_1/);

    const m22EmptyVoltageHtml = renderToStaticMarkup(
      React.createElement(ElectricalTrendChart, {
        title: "Phase-to-Neutral Voltage",
        unit: "V",
        parameterCode: "voltage_p2n",
        seriesList: [],
        emptyMessage: "No usable Phase-to-Neutral Voltage readings returned for Meter #22 Shade_Light.",
      }),
    );
    assert.match(m22EmptyVoltageHtml, /Phase-to-Neutral Voltage/);
    assert.match(m22EmptyVoltageHtml, /No usable Phase-to-Neutral Voltage readings returned/);
  } finally {
    await vite.close();
  }
});
