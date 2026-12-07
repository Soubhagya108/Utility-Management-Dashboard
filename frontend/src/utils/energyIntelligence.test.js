import assert from "node:assert/strict";
import test from "node:test";
import {
  averageValidReadings,
  baselinePeriodForReportingPeriod,
  calculateBaselineComparison,
  calculateDemandUtilization,
  getThresholdStatus,
  sumValidPeriodReadings,
} from "./energyIntelligence.js";
import {
  approveBaselineDraft,
  createBaselineRevision,
  getApplicableBaseline,
  saveBaselineDraft,
} from "../data/mock/baselineData.js";
import { serializeCsv } from "./csv.js";

test("lower-is-better comparisons report variance and threshold state", () => {
  const result = calculateBaselineComparison(
    112,
    100,
    "lower",
    { warning: 110, critical: 120 },
  );

  assert.equal(result.absoluteVariance, 12);
  assert.equal(result.percentageVariance, 12);
  assert.equal(result.direction, "Unfavourable");
  assert.equal(result.thresholdStatus, "Warning");
});

test("consumption utilization changes status only at configured thresholds", () => {
  const thresholds = { warning: 90, critical: 110 };
  assert.equal(
    calculateBaselineComparison(72, 100, "lower", thresholds).targetUtilization,
    72,
  );
  assert.equal(
    calculateBaselineComparison(72, 100, "lower", thresholds).thresholdStatus,
    "Normal",
  );
  assert.equal(
    calculateBaselineComparison(92, 100, "lower", thresholds).thresholdStatus,
    "Warning",
  );
  assert.equal(
    calculateBaselineComparison(115, 100, "lower", thresholds).thresholdStatus,
    "Critical",
  );
});

test("higher-is-better comparisons apply inverse threshold direction", () => {
  const result = calculateBaselineComparison(
    65,
    100,
    "higher",
    { warning: 80, critical: 70 },
  );

  assert.equal(result.direction, "Unfavourable");
  assert.equal(result.thresholdStatus, "Critical");
  assert.equal(getThresholdStatus(110, { warning: 80, critical: 70 }, "higher"), "Normal");
  assert.equal(
    calculateBaselineComparison(0.992, 0.95, "higher", {
      warning: 0.93,
      critical: 0.9,
    }).targetUtilization,
    (0.992 / 0.95) * 100,
  );
});

test("zero baselines and unavailable readings do not produce ratios", () => {
  const zeroBaseline = calculateBaselineComparison(12, 0);
  const negativeBaseline = calculateBaselineComparison(12, -10);
  const nonNumericBaseline = calculateBaselineComparison(12, Number.NaN);
  const missingActual = calculateBaselineComparison(null, 10);

  assert.equal(zeroBaseline.status, "Baseline invalid (zero)");
  assert.equal(zeroBaseline.percentageVariance, null);
  assert.equal(zeroBaseline.targetUtilization, null);
  assert.equal(negativeBaseline.status, "Baseline invalid");
  assert.equal(negativeBaseline.targetUtilization, null);
  assert.equal(nonNumericBaseline.status, "Baseline invalid");
  assert.equal(nonNumericBaseline.targetUtilization, null);
  assert.equal(missingActual.status, "Actual unavailable");
  assert.equal(missingActual.absoluteVariance, null);
  assert.equal(calculateBaselineComparison(12, null).status, "Baseline not configured");
  assert.equal(
    calculateBaselineComparison(10, 10).thresholdStatus,
    "Thresholds not configured",
  );
});

test("period totals include valid readings only and preserve missing periods", () => {
  const readings = [
    { scope: "hourly", parameter: "energy", value: 8, qualityStatus: "valid", timestamp: "2026-12-01T10:00:00Z" },
    { scope: "hourly", parameter: "energy", value: 12, qualityStatus: "stale", timestamp: "2026-12-01T11:00:00Z" },
    { scope: "hourly", parameter: "energy", value: null, qualityStatus: "offline", timestamp: "2026-12-01T12:00:00Z" },
    { scope: "daily", parameter: "energy", value: 99, qualityStatus: "valid", timestamp: "2026-12-01T00:00:00Z" },
  ];

  assert.deepEqual(sumValidPeriodReadings(readings, "Today", "energy"), {
    value: 8,
    effectiveDate: "2026-12-01",
    qualityStatus: "stale",
    staleCount: 1,
  });
  assert.deepEqual(
    sumValidPeriodReadings(
      readings.filter((reading) => reading.qualityStatus !== "valid"),
      "Today",
      "energy",
    ),
    {
      value: null,
      effectiveDate: "2026-12-01",
      qualityStatus: "stale",
      staleCount: 1,
    },
  );
});

test("period summaries keep daily, weekly and monthly scopes separate", () => {
  const readings = [
    { scope: "hourly", parameter: "energy", value: 3, qualityStatus: "valid", timestamp: "2026-12-02T10:00:00Z" },
    { scope: "daily", parameter: "energy", value: 12, qualityStatus: "valid", timestamp: "2026-12-02T00:00:00Z" },
    { scope: "monthly", parameter: "energy", value: 200, qualityStatus: "valid", timestamp: "2026-11-01T00:00:00Z" },
    { scope: "monthly", parameter: "energy", value: 225, qualityStatus: "valid", timestamp: "2026-12-01T00:00:00Z" },
  ];

  assert.equal(sumValidPeriodReadings(readings, "Today", "energy").value, 3);
  assert.equal(sumValidPeriodReadings(readings, "Week", "energy").value, 12);
  assert.equal(sumValidPeriodReadings(readings, "Month", "energy").value, 225);
  assert.deepEqual(
    ["Today", "Week", "Month"].map(baselinePeriodForReportingPeriod),
    ["Daily", "Weekly", "Monthly"],
  );
});

test("average actuals exclude stale readings but flag their presence", () => {
  const summary = averageValidReadings([
    { value: 0.992, qualityStatus: "valid", timestamp: "2026-12-02T10:00:00Z" },
    { value: 0.98, qualityStatus: "stale", timestamp: "2026-12-02T11:00:00Z" },
  ]);

  assert.equal(summary.value, 0.992);
  assert.equal(summary.qualityStatus, "stale");
  assert.equal(summary.staleCount, 1);
});

test("demand utilization rejects missing or invalid contract demand", () => {
  assert.deepEqual(calculateDemandUtilization(90, 100), {
    utilization: 90,
    headroom: 10,
  });
  assert.deepEqual(calculateDemandUtilization(90, 0), {
    utilization: null,
    headroom: null,
  });
});

test("baseline drafts require approval and revisions replace the effective version", () => {
  const effectiveDate = "2024-01-01";
  const draft = {
    plant: "Chakan",
    utilityCategory: "Electricity",
    kpiName: "Energy consumption",
    applicablePeriod: "Daily",
    engineeringUnit: "kWh",
    methodology: "Fixed baseline",
    area: "Plant-wide",
    equipment: null,
    baselineValue: 100,
    performanceDirection: "lower",
    effectiveStartDate: effectiveDate,
    effectiveEndDate: null,
    thresholds: { warning: 110, critical: 120 },
  };
  const saved = saveBaselineDraft([], draft);
  const beforeApproval = getApplicableBaseline({
    records: saved,
    plant: "Chakan",
    utilityCategory: "Electricity",
    kpiName: "Energy consumption",
    applicablePeriod: "Daily",
    engineeringUnit: "kWh",
    effectiveDate,
  });

  assert.equal(beforeApproval, null);

  const approved = approveBaselineDraft(saved, saved[0].baselineId);
  assert.equal(approved[0].status, "Approved");
  assert.equal(
    getApplicableBaseline({
      records: approved,
      plant: "Chakan",
      utilityCategory: "Electricity",
      kpiName: "Energy consumption",
      applicablePeriod: "Daily",
      engineeringUnit: "kWh",
      effectiveDate,
    }).baselineValue,
    100,
  );

  const revisionDraft = createBaselineRevision(approved, approved[0]);
  const revisionDate = revisionDraft[1].effectiveStartDate;
  const revisionApproved = approveBaselineDraft(
    revisionDraft,
    revisionDraft[1].baselineId,
  );
  const applicable = getApplicableBaseline({
    records: revisionApproved,
    plant: "Chakan",
    utilityCategory: "Electricity",
    kpiName: "Energy consumption",
    applicablePeriod: "Daily",
    engineeringUnit: "kWh",
    effectiveDate: revisionDate,
  });

  assert.equal(revisionApproved[0].status, "Retired");
  assert.equal(applicable.version, 2);
});

test("baseline lookup does not reuse targets from another reporting period", () => {
  const records = ["Daily", "Weekly", "Monthly"].map((applicablePeriod) => ({
    status: "Approved",
    plant: "Chakan",
    utilityCategory: "Electricity",
    kpiName: "Energy consumption",
    applicablePeriod,
    engineeringUnit: "kWh",
    methodology: "Fixed baseline",
    area: "Plant-wide",
    equipment: null,
    effectiveStartDate: "2026-01-01",
    baselineValue: applicablePeriod,
    version: 1,
  }));
  const lookup = (applicablePeriod) =>
    getApplicableBaseline({
      records,
      plant: "Chakan",
      utilityCategory: "Electricity",
      kpiName: "Energy consumption",
      applicablePeriod,
      engineeringUnit: "kWh",
      effectiveDate: "2026-12-01",
    });

  assert.equal(lookup("Daily").baselineValue, "Daily");
  assert.equal(lookup("Weekly").baselineValue, "Weekly");
  assert.equal(lookup("Monthly").baselineValue, "Monthly");
  assert.equal(lookup("Quarterly"), null);
});

test("CSV export preserves units and unavailable values without formula injection", () => {
  const csv = serializeCsv(
    ["Metric", "Value", "Unit", "Quality"],
    [["Energy", 123.5, "kWh", "valid"], ["=HYPERLINK(url)", null, "", "missing"]],
  );

  assert.equal(
    csv,
    '"Metric","Value","Unit","Quality"\r\n"Energy","123.5","kWh","valid"\r\n"\'=HYPERLINK(url)","","","missing"',
  );
});
