import assert from "node:assert/strict";
import test from "node:test";
import {
  assessWaterSelectionDoubleCounting,
  buildWaterComparisonRows,
  buildWaterKpiCardsData,
  estimateWaterSeriesPoints,
  formatWaterValue,
  isSimulatedWaterPlant,
  resolveWaterCohortIds,
  sortWaterMeters,
  SYNTHETIC_WATER_PLANT_ID,
  validateWaterWindowSelection,
} from "./waterDashboard.js";

const SAMPLE_METERS = [
  {
    meterId: "SIM-WTR-M02",
    meterName: "Sim_Borewell_Fresh_Intake",
    scopeType: "plant",
    meterRole: "fresh_incomer",
    parentMeterId: null,
    includeInPlantTotal: true,
  },
  {
    meterId: "SIM-WTR-M04",
    meterName: "Sim_Cooling_Tower_Makeup",
    scopeType: "area",
    meterRole: "area_consumer",
    parentMeterId: null,
    includeInPlantTotal: false,
  },
  {
    meterId: "SIM-WTR-M06",
    meterName: "Sim_ETP_Treated_Reuse_Supply",
    scopeType: "area",
    meterRole: "sub_feeder",
    parentMeterId: "SIM-WTR-M04",
    includeInPlantTotal: false,
  },
  {
    meterId: "SIM-WTR-M01",
    meterName: "Sim_Municipal_Fresh_Intake",
    scopeType: "plant",
    meterRole: "fresh_incomer",
    parentMeterId: null,
    includeInPlantTotal: true,
  },
  {
    meterId: "SIM-WTR-M05",
    meterName: "Sim_Other_Utility_Consumer",
    scopeType: "area",
    meterRole: "area_consumer",
    parentMeterId: null,
    includeInPlantTotal: false,
  },
  {
    meterId: "SIM-WTR-M03",
    meterName: "Sim_Process_Water_Consumer",
    scopeType: "area",
    meterRole: "area_consumer",
    parentMeterId: null,
    includeInPlantTotal: false,
  },
];

const METERS_BY_ID = Object.fromEntries(
  SAMPLE_METERS.map((m) => [m.meterId, m]),
);

test("sortWaterMeters and cohort shortcuts order M01..M06 deterministically", () => {
  assert.equal(isSimulatedWaterPlant(SYNTHETIC_WATER_PLANT_ID), true);
  assert.equal(isSimulatedWaterPlant("2011"), false);

  const sorted = sortWaterMeters(SAMPLE_METERS);
  assert.deepEqual(
    sorted.map((m) => m.meterId),
    [
      "SIM-WTR-M01",
      "SIM-WTR-M02",
      "SIM-WTR-M03",
      "SIM-WTR-M04",
      "SIM-WTR-M05",
      "SIM-WTR-M06",
    ],
  );

  assert.deepEqual(
    resolveWaterCohortIds(SAMPLE_METERS, "fresh_incomers"),
    ["SIM-WTR-M01", "SIM-WTR-M02"],
  );
  assert.deepEqual(
    resolveWaterCohortIds(SAMPLE_METERS, "gross_consumers"),
    ["SIM-WTR-M03", "SIM-WTR-M04", "SIM-WTR-M05"],
  );
});

test("assessWaterSelectionDoubleCounting flags parent-child (M04+M06) and cross-tier selections", () => {
  // Valid fresh-incomers cohort -> no overlap
  assert.equal(
    assessWaterSelectionDoubleCounting({
      selectedMeterIds: ["SIM-WTR-M01", "SIM-WTR-M02"],
      metersById: METERS_BY_ID,
    }).hasOverlap,
    false,
  );

  // Valid gross-consumers cohort (excludes M06) -> no overlap
  assert.equal(
    assessWaterSelectionDoubleCounting({
      selectedMeterIds: ["SIM-WTR-M03", "SIM-WTR-M04", "SIM-WTR-M05"],
      metersById: METERS_BY_ID,
    }).hasOverlap,
    false,
  );

  // Parent-child M04 + M06 -> explicit overlap warning
  const parentChild = assessWaterSelectionDoubleCounting({
    selectedMeterIds: ["SIM-WTR-M04", "SIM-WTR-M06"],
    metersById: METERS_BY_ID,
  });
  assert.equal(parentChild.hasOverlap, true);
  assert.equal(parentChild.hasParentChildOverlap, true);
  assert.deepEqual(parentChild.overlappingPairs, [["SIM-WTR-M06", "SIM-WTR-M04"]]);
  assert.match(parentChild.message, /SIM-WTR-M06 feeds #SIM-WTR-M04/);

  // Cross-tier M01 + M03 -> explicit cross-tier warning
  const crossTier = assessWaterSelectionDoubleCounting({
    selectedMeterIds: ["SIM-WTR-M01", "SIM-WTR-M03"],
    metersById: METERS_BY_ID,
  });
  assert.equal(crossTier.hasOverlap, true);
  assert.equal(crossTier.hasCrossTierOverlap, true);
});

test("estimateWaterSeriesPoints enforces 5,000-sample query limit awareness", () => {
  // 24h across 6 meters = 576 points <= 5000
  const oneDaySixMeters = estimateWaterSeriesPoints({
    startTimeUtc: "2026-12-23T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    meterCount: 6,
  });
  assert.equal(oneDaySixMeters.estimatedPoints, 576);
  assert.equal(oneDaySixMeters.exceedsLimit, false);

  // 7d across 6 meters = 4,032 points <= 5000
  const sevenDaySixMeters = estimateWaterSeriesPoints({
    startTimeUtc: "2026-12-17T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    meterCount: 6,
  });
  assert.equal(sevenDaySixMeters.estimatedPoints, 4032);
  assert.equal(sevenDaySixMeters.exceedsLimit, false);

  // 30d single meter = 2,880 points <= 5000
  const thirtyDayOneMeter = estimateWaterSeriesPoints({
    startTimeUtc: "2026-11-24T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    meterCount: 1,
  });
  assert.equal(thirtyDayOneMeter.estimatedPoints, 2880);
  assert.equal(thirtyDayOneMeter.exceedsLimit, false);

  // 30d across 6 meters = 17,280 > 5000
  const thirtyDaySixMeters = estimateWaterSeriesPoints({
    startTimeUtc: "2026-11-24T18:30:00Z",
    endTimeUtc: "2026-12-24T18:30:00Z",
    meterCount: 6,
  });
  assert.equal(thirtyDaySixMeters.estimatedPoints, 17280);
  assert.equal(thirtyDaySixMeters.exceedsLimit, true);
});

test("validateWaterWindowSelection and KPI/comparison builders preserve KL/hr and KL units", () => {
  const validRange = validateWaterWindowSelection(
    "2026-11-20T00:00:00Z",
    "2026-12-25T00:00:00Z",
    { clampToSyntheticSpan: true },
  );
  assert.equal(validRange.isValid, true);
  assert.equal(validRange.wasClamped, true);
  assert.equal(validRange.startTimeUtc, "2026-11-24T18:30:00.000Z");
  assert.equal(validRange.endTimeUtc, "2026-12-24T18:30:00.000Z");

  const seriesByParameter = {
    water_flow_rate: {
      parameterCode: "water_flow_rate",
      unitSymbol: "KL/hr",
      hasMore: true,
      points: [
        { timestampUtc: "2026-12-24T18:00:00Z", value: 2.5, qualityStatus: "valid" },
        { timestampUtc: "2026-12-24T18:15:00Z", value: 3.14, qualityStatus: "valid" },
      ],
      summary: {
        validCount: 2,
        latestValue: 3.14,
        average: 2.82,
        minimum: 2.5,
        maximum: 3.14,
        latestPoint: { timestampUtc: "2026-12-24T18:15:00Z", qualityStatus: "valid" },
      },
    },
    total_volume: {
      parameterCode: "total_volume",
      unitSymbol: "KL",
      hasMore: false,
      points: [
        { timestampUtc: "2026-12-24T18:15:00Z", value: 20394.169, qualityStatus: "valid" },
      ],
      summary: {
        validCount: 1,
        latestValue: 20394.169,
        average: 20394.169,
        minimum: 20394.169,
        maximum: 20394.169,
        latestPoint: { timestampUtc: "2026-12-24T18:15:00Z", qualityStatus: "valid" },
      },
    },
  };

  const kpis = buildWaterKpiCardsData({
    seriesByParameter,
    focusMeterId: "SIM-WTR-M01",
    mode: "single_meter",
  });
  assert.equal(kpis.latestFlow.value, 3.14);
  assert.equal(kpis.latestFlow.unit, "KL/hr");
  assert.equal(kpis.latestTotalizer.value, 20394.169);
  assert.equal(kpis.latestTotalizer.unit, "KL");
  assert.equal(kpis.hasTruncatedSeries, true);
  assert.equal(formatWaterValue(20394.169, "KL"), "20,394.169 KL");

  const rows = buildWaterComparisonRows({
    selectedMeterIds: ["SIM-WTR-M01"],
    metersById: METERS_BY_ID,
    seriesByParameter,
    mode: "single_meter",
  });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].latestFlowRate, 3.14);
  assert.equal(rows[0].latestTotalVolume, 20394.169);
});
