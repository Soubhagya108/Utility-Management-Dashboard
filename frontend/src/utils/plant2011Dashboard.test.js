import assert from "node:assert/strict";
import test from "node:test";
import { PLANT_2011_HISTORICAL_WINDOW } from "../api/telemetry.js";
import {
  buildMultiMeterComparisonRows,
  buildPlant2011KpiCards,
  filterMetersByQuery,
  formatHistoricalWindowSummary,
  formatUtcInputValue,
  parseUtcInputValue,
  toggleMeterSelection,
  UNAVAILABLE_ENGINEERING_ITEMS,
  validateHistoricalWindowSelection,
} from "./plant2011Dashboard.js";
import {
  buildMultiSeriesChartData,
  buildSingleSeriesChartData,
  computeYAxisDomain,
  formatTelemetryValue,
} from "./telemetryChart.js";

test("computeYAxisDomain preserves negative values without clamping lower bound to zero", () => {
  const mixedDomain = computeYAxisDomain([-103.1062, 12.5, 88.117]);
  assert.ok(mixedDomain[0] < -103.1062);
  assert.ok(mixedDomain[1] > 88.117);

  const smallNegativeDomain = computeYAxisDomain([-0.0329, 0.0, 7.4103]);
  assert.ok(smallNegativeDomain[0] < -0.0329);

  const allNegativeConstant = computeYAxisDomain([-0.85, -0.85]);
  assert.ok(allNegativeConstant[0] < -0.85);
  assert.ok(allNegativeConstant[1] > -0.85);

  const allPositiveDomain = computeYAxisDomain([49.89, 50.09]);
  assert.ok(allPositiveDomain[0] >= 0);
  assert.deepEqual(computeYAxisDomain([]), ["auto", "auto"]);
});

test("formatTelemetryValue preserves small negative numbers and keeps missing as Unavailable", () => {
  assert.equal(formatTelemetryValue(-0.0329, "active_power"), "-0.0329");
  assert.equal(formatTelemetryValue(-0.8512, "power_factor"), "-0.8512");
  assert.equal(formatTelemetryValue(-103.1062, "reactive_power"), "-103.11");
  assert.equal(formatTelemetryValue(null, "active_power"), "Unavailable");
  assert.equal(formatTelemetryValue(undefined, "frequency"), "Unavailable");
});

test("buildSingleSeriesChartData breaks line across outage gaps without misleading interpolation", () => {
  const result = buildSingleSeriesChartData([
    { timestampUtc: "2026-12-20T18:00:00Z", value: 7.1, qualityStatus: "valid" },
    { timestampUtc: "2026-12-20T19:00:00Z", value: -0.0329, qualityStatus: "valid" },
    // 6 hours missing (20:00Z..01:00Z)
    { timestampUtc: "2026-12-21T02:00:00Z", value: 7.4, qualityStatus: "valid" },
  ]);

  assert.equal(result.hasValues, true);
  assert.equal(result.hasNegativeValues, true);
  assert.ok(result.yDomain[0] < -0.0329);
  assert.equal(result.rows.length, 4);
  const gapRow = result.rows[2];
  assert.equal(gapRow.isGapPlaceholder, true);
  assert.equal(gapRow.plotValue, null);
  assert.equal(gapRow.qualityStatus, "missing");
});

test("buildMultiSeriesChartData aligns multiple meters cleanly and tracks missing timestamps per meter", () => {
  const result = buildMultiSeriesChartData([
    {
      seriesKey: "meter_2",
      meterId: "2",
      label: "#2 Plant_SSC_1",
      points: [
        { timestampUtc: "2026-12-20T19:00:00Z", value: 120.5, qualityStatus: "valid" },
        { timestampUtc: "2026-12-20T20:00:00Z", value: 118.2, qualityStatus: "valid" },
      ],
    },
    {
      seriesKey: "meter_16",
      meterId: "16",
      label: "#16 WBL_1_Coil_Feed_Line",
      points: [
        { timestampUtc: "2026-12-20T19:00:00Z", value: -0.0329, qualityStatus: "valid" },
      ],
    },
  ]);

  assert.equal(result.seriesMeta.length, 2);
  assert.equal(result.hasNegativeValues, true);
  assert.ok(result.yDomain[0] < -0.0329);
  assert.equal(result.rows.length, 2);
  assert.equal(result.rows[0].meter_2, 120.5);
  assert.equal(result.rows[0].meter_16, -0.0329);
  assert.equal(result.rows[1].meter_2, 118.2);
  assert.equal(result.rows[1].meter_16, null);
  assert.equal(result.rows[1].qualityBySeries.meter_16, "missing");
});

test("filterMetersByQuery and toggleMeterSelection support all 31 meters, single, multi, and clearing", () => {
  const sampleMeters = [
    { meterId: "2", meterName: "Plant_SSC_1" },
    { meterId: "10", meterName: "Lighiting_Panel" },
    { meterId: "14", meterName: "MMC_2_Panel+OSL_Shear_Panel" },
    { meterId: "16", meterName: "WBL_1_Coil_Feed_Line" },
  ];

  assert.equal(filterMetersByQuery(sampleMeters, "lighiting").length, 1);
  assert.equal(filterMetersByQuery(sampleMeters, "14")[0].meterName, "MMC_2_Panel+OSL_Shear_Panel");

  assert.deepEqual(
    toggleMeterSelection({ currentIds: ["2"], meterId: "16", mode: "single" }),
    ["16"],
  );
  assert.deepEqual(
    toggleMeterSelection({ currentIds: ["2"], meterId: "16", mode: "multi" }),
    ["2", "16"],
  );
  assert.deepEqual(
    toggleMeterSelection({ currentIds: ["2", "16"], meterId: "2", mode: "multi" }),
    ["16"],
  );
});

test("buildPlant2011KpiCards and buildMultiMeterComparisonRows compute per-meter stats without plant summation", () => {
  const cards = buildPlant2011KpiCards({
    focusMeterId: "16",
    mode: "single_meter",
    seriesByParameter: {
      active_power: {
        unitSymbol: "kW",
        points: [
          {
            timestampUtc: "2026-12-20T08:00:00Z",
            timestampMs: Date.parse("2026-12-20T08:00:00Z"),
            value: -0.0329,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
          {
            timestampUtc: "2026-12-21T07:08:26Z",
            timestampMs: Date.parse("2026-12-21T07:08:26Z"),
            value: 7.4103,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
        ],
      },
      reactive_power: {
        unitSymbol: "kVAr",
        points: [],
      },
    },
  });

  const activeCard = cards.find((c) => c.parameterCode === "active_power");
  assert.equal(activeCard.isAvailable, true);
  assert.equal(activeCard.latestValue, 7.4103);
  assert.equal(activeCard.minimum, -0.0329);
  assert.equal(activeCard.maximum, 7.4103);
  assert.equal(activeCard.validCount, 2);

  const reactiveCard = cards.find((c) => c.parameterCode === "reactive_power");
  assert.equal(reactiveCard.isAvailable, false);
  assert.equal(reactiveCard.latestValue, null);
  assert.equal(reactiveCard.average, null);

  const comparison = buildMultiMeterComparisonRows({
    selectedMeterIds: ["2", "16"],
    metersById: {
      2: { meterId: "2", meterName: "Plant_SSC_1" },
      16: { meterId: "16", meterName: "WBL_1_Coil_Feed_Line" },
    },
    mode: "multi_meter",
    seriesByParameter: {
      active_power: {
        meters: [
          {
            meterId: "2",
            unitSymbol: "kW",
            points: [
              {
                timestampUtc: "2026-12-20T08:00:00Z",
                timestampMs: Date.parse("2026-12-20T08:00:00Z"),
                value: 100,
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
                timestampUtc: "2026-12-20T08:00:00Z",
                timestampMs: Date.parse("2026-12-20T08:00:00Z"),
                value: -0.0329,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
        ],
      },
    },
  });

  assert.equal(comparison.length, 2);
  assert.equal(comparison[0].parameters.active_power.latestValue, 100);
  assert.equal(comparison[1].parameters.active_power.latestValue, -0.0329);
});

test("validateHistoricalWindowSelection enforces historical bounds and rejects current-date assumptions", () => {
  const validFull = validateHistoricalWindowSelection(
    formatUtcInputValue(PLANT_2011_HISTORICAL_WINDOW.startTimeUtc),
    formatUtcInputValue(PLANT_2011_HISTORICAL_WINDOW.endTimeUtc),
  );
  assert.equal(validFull.isValid, true);
  assert.equal(validFull.wasClamped, false);

  const outsideToday = validateHistoricalWindowSelection(
    "2026-12-23T00:00:00",
    "2026-12-23T12:00:00",
  );
  assert.equal(outsideToday.isValid, false);
  assert.match(outsideToday.error, /supported Plant 2011 historical window/i);

  const inverted = validateHistoricalWindowSelection(
    "2026-12-21T05:00:00",
    "2026-12-20T10:00:00",
  );
  assert.equal(inverted.isValid, false);
  assert.match(inverted.error, /strictly earlier/i);

  assert.equal(parseUtcInputValue("2026-12-20T08:00:00"), "2026-12-20T08:00:00.000Z");

  const label = formatHistoricalWindowSummary(
    PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
  );
  assert.match(label.utcRange, /2026-12-20T07:08:26Z/);
  assert.match(label.istRange, /IST/);
  assert.equal(UNAVAILABLE_ENGINEERING_ITEMS.length, 4);
  assert.match(
    UNAVAILABLE_ENGINEERING_ITEMS[1].detail,
    /kWh is available via cumulative register intervals/i,
  );
});

test("Stage 5 current, voltage_p2n, and voltage_p2p KPI cards and Meter 22 exclusion preserve backend quality status", () => {
  const cleanCards = buildPlant2011KpiCards({
    focusMeterId: "2",
    mode: "single_meter",
    seriesByParameter: {
      current: {
        unitSymbol: "A",
        points: [
          {
            timestampUtc: "2026-12-21T07:08:26Z",
            timestampMs: Date.parse("2026-12-21T07:08:26Z"),
            value: 142.35,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
        ],
      },
      voltage_p2n: {
        unitSymbol: "V",
        points: [
          {
            timestampUtc: "2026-12-21T07:08:26Z",
            timestampMs: Date.parse("2026-12-21T07:08:26Z"),
            value: 239.8,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
        ],
      },
      voltage_p2p: {
        unitSymbol: "V",
        points: [
          {
            timestampUtc: "2026-12-21T07:08:26Z",
            timestampMs: Date.parse("2026-12-21T07:08:26Z"),
            value: 415.4,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
        ],
      },
    },
  });

  assert.equal(cleanCards.length, 8);
  const currentCard = cleanCards.find((c) => c.parameterCode === "current");
  const p2nCard = cleanCards.find((c) => c.parameterCode === "voltage_p2n");
  const p2pCard = cleanCards.find((c) => c.parameterCode === "voltage_p2p");
  assert.equal(currentCard.unit, "A");
  assert.equal(currentCard.latestValue, 142.35);
  assert.equal(p2nCard.label, "Phase-to-Neutral Voltage");
  assert.equal(p2nCard.unit, "V");
  assert.equal(p2nCard.latestValue, 239.8);
  assert.equal(p2pCard.label, "Phase-to-Phase Voltage");
  assert.equal(p2pCard.unit, "V");
  assert.equal(p2pCard.latestValue, 415.4);

  // Meter 22 (Shade_Light): current is usable while excluded invalid voltage points return empty arrays
  const meter22Cards = buildPlant2011KpiCards({
    focusMeterId: "22",
    mode: "single_meter",
    seriesByParameter: {
      current: {
        unitSymbol: "A",
        points: [
          {
            timestampUtc: "2026-12-21T07:08:26Z",
            timestampMs: Date.parse("2026-12-21T07:08:26Z"),
            value: 6.12,
            qualityStatus: "valid",
            isUsableForOfficialKpi: true,
          },
        ],
      },
      voltage_p2n: { unitSymbol: "V", points: [] },
      voltage_p2p: { unitSymbol: "V", points: [] },
    },
  });
  const m22Current = meter22Cards.find((c) => c.parameterCode === "current");
  const m22P2n = meter22Cards.find((c) => c.parameterCode === "voltage_p2n");
  const m22P2p = meter22Cards.find((c) => c.parameterCode === "voltage_p2p");
  assert.equal(m22Current.isAvailable, true);
  assert.equal(m22Current.latestValue, 6.12);
  assert.equal(m22P2n.isAvailable, false);
  assert.equal(m22P2n.latestValue, null);
  assert.equal(m22P2p.isAvailable, false);
  assert.equal(m22P2p.latestValue, null);

  const comparison = buildMultiMeterComparisonRows({
    selectedMeterIds: ["2", "22"],
    metersById: {
      2: { meterId: "2", meterName: "Plant_SSC_1" },
      22: { meterId: "22", meterName: "Shade_Light" },
    },
    mode: "multi_meter",
    seriesByParameter: {
      voltage_p2n: {
        meters: [
          {
            meterId: "2",
            unitSymbol: "V",
            points: [
              {
                timestampUtc: "2026-12-21T07:08:26Z",
                timestampMs: Date.parse("2026-12-21T07:08:26Z"),
                value: 239.8,
                qualityStatus: "valid",
                isUsableForOfficialKpi: true,
              },
            ],
          },
          {
            meterId: "22",
            unitSymbol: "V",
            points: [],
          },
        ],
      },
    },
  });
  assert.equal(comparison[0].parameters.voltage_p2n.latestValue, 239.8);
  assert.equal(comparison[0].parameters.voltage_p2n.unit, "V");
  assert.equal(comparison[1].parameters.voltage_p2n.validCount, 0);
  assert.equal(comparison[1].parameters.voltage_p2n.latestValue, null);
});
