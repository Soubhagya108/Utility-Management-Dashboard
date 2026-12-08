import assert from "node:assert/strict";
import test from "node:test";
import {
  getHistoricalConsumptionData,
  normalizeHistoricalConsumptionResponse,
} from "./historicalConsumptionData.js";

test("monthly demo history marks the incomplete month and exposes MTD", () => {
  const result = getHistoricalConsumptionData({
    plantId: "Chakan",
    utility: "Electricity",
    range: "12m",
  });

  assert.equal(result.data.length, 12);
  assert.equal(result.data.at(-1).period, "2026-12");
  assert.equal(result.data.at(-1).status, "month_to_date");
  assert.ok(Number.isFinite(result.comparison.currentConsumption));
  assert.equal(result.comparison.previousConsumption, null);
  assert.equal(result.comparison.percentChange, null);
  assert.ok(Number.isFinite(result.comparison.selectedRangeConsumption));
  assert.ok(result.comparison.unavailablePeriods > 0);
});

test("unsupported 30-day mock coverage stays unavailable instead of becoming zero", () => {
  const result = getHistoricalConsumptionData({
    plantId: "Chakan",
    utility: "Water",
    range: "30d",
  });

  assert.deepEqual(result.data, []);
  assert.equal(result.coverageStatus, "unavailable");
  assert.equal(result.data.some((item) => item.consumption === 0), false);
  assert.match(result.unavailableReason, /only 7 daily readings/);
});

test("Diesel history remains unavailable when no readings exist", () => {
  const result = getHistoricalConsumptionData({
    plantId: "Chakan",
    utility: "Diesel",
    range: "12m",
  });

  assert.deepEqual(result.data, []);
  assert.equal(result.comparison.currentConsumption, null);
  assert.equal(result.unit, "L");
});

test("API response normalization computes equivalent-period change and preserves gaps", () => {
  const result = normalizeHistoricalConsumptionResponse({
    utility: "electricity",
    unit: "kWh",
    period: "monthly",
    data: [
      { month: "2026-12", consumption: 679636, status: "month_to_date" },
      { month: "2026-11", consumption: null, status: "completed" },
    ],
    comparison: {
      currentConsumption: 679636,
      previousConsumption: 640443,
      currentPeriod: "Dec 1–8",
      previousPeriod: "Nov 1–8",
    },
  });

  assert.equal(result.data[1].consumption, null);
  assert.equal(result.comparison.currentConsumption, 679636);
  assert.equal(result.comparison.previousConsumption, 640443);
  assert.ok(Math.abs(result.comparison.percentChange - 6.12) < 0.01);
});
