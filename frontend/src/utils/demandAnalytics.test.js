import test from "node:test";
import assert from "node:assert/strict";
import { calculateDemandUtilization } from "./energyIntelligence.js";
import {
  getDemandCategory,
  getDemandCategoryColor,
  getLocalDateKey,
  summarizeDemand,
} from "./demandAnalytics.js";

test("demand utilization uses kVA values and returns remaining headroom", () => {
  assert.deepEqual(calculateDemandUtilization(4_000, 5_000), {
    utilization: 80,
    headroom: 1_000,
  });
  assert.deepEqual(calculateDemandUtilization(4_000, null), {
    utilization: null,
    headroom: null,
  });
});

test("demand categories honor the stated utilization boundaries", () => {
  assert.equal(getDemandCategory(299, 1_000), "underutilized");
  assert.equal(getDemandCategory(300, 1_000), "normal");
  assert.equal(getDemandCategory(799, 1_000), "normal");
  assert.equal(getDemandCategory(800, 1_000), "high");
  assert.equal(getDemandCategory(1_000, 1_000), "high");
  assert.equal(getDemandCategory(1_001, 1_000), "exceeded");
  assert.equal(getDemandCategory(500, null), "unconfigured");
  assert.equal(getDemandCategory(500, 1_000, "stale"), "stale");
  assert.equal(getDemandCategory(null, 1_000, "missing"), "missing");
  assert.equal(getDemandCategoryColor("exceeded"), "#c94b46");
});

test("demand summary excludes stale and missing blocks from peak and utilization", () => {
  const readings = [
    { timestamp: "2026-12-02T03:30:00.000Z", value: 700, qualityStatus: "valid" },
    { timestamp: "2026-12-02T04:00:00.000Z", value: 1_300, qualityStatus: "stale" },
    { timestamp: "2026-12-02T04:15:00.000Z", value: null, qualityStatus: "missing" },
    { timestamp: "2026-12-02T04:30:00.000Z", value: 900, qualityStatus: "valid" },
  ];
  const summary = summarizeDemand(readings, 1_000, "2026-12-02");

  assert.equal(summary.latestReading.value, 900);
  assert.equal(summary.latestUtilization, 90);
  assert.equal(summary.todayPeakReading.value, 900);
  assert.equal(summary.intervalsAboveContract, 0);
  assert.equal(summary.staleIntervalCount, 1);
  assert.equal(summary.missingIntervalCount, 1);
});

test("a stale latest interval stays visible but cannot produce current utilization", () => {
  const summary = summarizeDemand(
    [
      { timestamp: "2026-12-02T03:30:00.000Z", value: 700, qualityStatus: "valid" },
      { timestamp: "2026-12-02T04:00:00.000Z", value: 1_300, qualityStatus: "stale" },
    ],
    1_000,
    "2026-12-02",
  );

  assert.equal(summary.latestReading.qualityStatus, "stale");
  assert.equal(summary.latestReading.value, 1_300);
  assert.equal(summary.latestUtilization, null);
  assert.equal(summary.todayPeakReading.value, 700);
});

test("demand summary separates unavailable contracts and local reporting dates", () => {
  const readings = [
    { timestamp: "2026-12-01T18:29:00.000Z", value: 500, qualityStatus: "valid" },
    { timestamp: "2026-12-01T18:30:00.000Z", value: 600, qualityStatus: "valid" },
  ];
  const summary = summarizeDemand(readings, null, "2026-12-02");

  assert.equal(getLocalDateKey(readings[1].timestamp), "2026-12-02");
  assert.equal(summary.todayPeakReading.value, 600);
  assert.equal(summary.latestUtilization, null);
  assert.equal(summary.intervalsAboveContract, null);
});
