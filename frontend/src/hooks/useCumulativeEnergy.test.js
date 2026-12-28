import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "../api/client.js";
import {
  createCumulativeIntervalsController,
  createPeriodConsumptionController,
  useCumulativeConsumption,
  usePeriodConsumption,
} from "./useCumulativeEnergy.js";

test("createPeriodConsumptionController routes single vs multi meter, distinguishes Meter 22 404, and drops stale responses", async () => {
  const states = [];
  const controller = createPeriodConsumptionController({
    onStateChange: (state) => states.push(state),
    loadSingle: async ({ meterId }) => {
      if (meterId === "22") {
        throw new ApiError("Meter 22 not configured.", { status: 404 });
      }
      if (meterId === "slow") {
        await new Promise((resolve) => setTimeout(resolve, 25));
      }
      return { meterId, status: "complete", consumptionKwh: 120 };
    },
    loadMulti: async ({ meterIds }) => ({
      requestedMeterIds: meterIds,
      plantTotalKwh: null,
      plantTotalStatus: "blocked_pending_sld",
      selectedMetersTotalStatus: "partial",
      selectedMetersTotalKwh: 200,
    }),
  });

  await controller.run({
    plantId: "2011",
    meterIds: [],
    periodType: "custom",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:26Z",
  });
  assert.equal(states.at(-1).status, "idle");

  await controller.run({
    plantId: "2011",
    meterIds: ["22"],
    periodType: "custom",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:26Z",
    isRegisteredMeter: true,
  });
  assert.equal(states.at(-1).status, "not_configured");

  // Rapid switch cancels slow earlier request
  const slowPromise = controller.run({
    plantId: "2011",
    meterIds: ["slow"],
    periodType: "custom",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:26Z",
  });
  const fastPromise = controller.run({
    plantId: "2011",
    meterIds: ["2", "24"],
    periodType: "custom",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:26Z",
  });
  await Promise.all([slowPromise, fastPromise]);
  assert.equal(states.at(-1).status, "success");
  assert.equal(states.at(-1).mode, "multi_meter");
  assert.equal(states.at(-1).data.selectedMetersTotalStatus, "partial");
});

test("createCumulativeIntervalsController appends 100-row keyset pages cleanly and handles 422 cadence errors", async () => {
  const states = [];
  const controller = createCumulativeIntervalsController({
    onStateChange: (state) => states.push(state),
    loadIntervals: async ({ cursor, standardIntervalsOnly, limit }) => {
      assert.equal(limit, 100);
      if (standardIntervalsOnly) {
        throw new ApiError(
          "EXPECTED_INTERVAL_UNCONFIGURED: cannot filter standard intervals.",
          { status: 422, isValidationError: true },
        );
      }
      if (!cursor) {
        return {
          cadenceStatus: "unconfigured",
          standardIntervalFilteringSupported: false,
          observedDurationsSeconds: [3600],
          qualityWarnings: ["EXPECTED_INTERVAL_UNCONFIGURED"],
          hasMore: true,
          nextCursor: "c2",
          returnedCount: 2,
          intervals: [{ intervalId: 1 }, { intervalId: 2 }],
        };
      }
      if (cursor === "c2") {
        return {
          cadenceStatus: "unconfigured",
          standardIntervalFilteringSupported: false,
          observedDurationsSeconds: [506, 3600],
          qualityWarnings: ["EXPECTED_INTERVAL_UNCONFIGURED", "NON_UNIFORM_INTERVAL_DURATION"],
          hasMore: false,
          nextCursor: null,
          returnedCount: 2,
          intervals: [
            { intervalId: 2 }, // overlapping tie-check deduplicated
            { intervalId: 3 },
          ],
        };
      }
      return { intervals: [], hasMore: false, nextCursor: null, returnedCount: 0 };
    },
  });

  await controller.run({
    plantId: "2011",
    meterId: "24",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:27Z",
  });
  assert.equal(states.at(-1).status, "success");
  assert.equal(states.at(-1).data.intervals.length, 2);

  await controller.loadMore();
  assert.equal(states.at(-1).data.intervals.map((i) => i.intervalId).join(","), "1,2,3");
  assert.equal(states.at(-1).data.hasMore, false);
  assert.equal(states.at(-1).data.observedDurationsSeconds.join(","), "506,3600");

  await controller.run({
    plantId: "2011",
    meterId: "24",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:27Z",
    standardIntervalsOnly: true,
  });
  assert.equal(states.at(-1).status, "cadence_unsupported");
});

test("W1B: useCumulativeConsumption is exported and Water controller calls avoid Electricity defaults", async () => {
  assert.equal(typeof useCumulativeConsumption, "function");
  assert.equal(typeof usePeriodConsumption, "function");

  const calls = [];
  const states = [];
  const ctrl = createPeriodConsumptionController({
    onStateChange: (s) => states.push(s),
    loadSingle: async (args) => {
      calls.push({ kind: "single", ...args });
      return { status: "complete", consumptionValue: 42.5, unitCode: "KL" };
    },
    loadMulti: async (args) => {
      calls.push({ kind: "multi", ...args });
      return {
        selectedMetersTotalStatus: "complete",
        selectedMetersTotalValue: 85.0,
        unitCode: "KL",
      };
    },
  });

  // Missing parameterCode for Water does NOT fall back to energy_consumption
  await ctrl.run({
    utilityType: "water",
    plantId: "2011",
    meterIds: ["W1"],
    periodType: "yesterday",
    referenceDateLocal: "2026-12-21",
  });
  assert.equal(states.at(-1).status, "idle");
  assert.equal(calls.length, 0);

  // Explicit Water parameter routes cleanly without altering Electricity defaults
  await ctrl.run({
    utilityType: "water",
    plantId: "2011",
    meterIds: ["W1", "W2"],
    parameterCode: "total_volume",
    periodType: "yesterday",
    referenceDateLocal: "2026-12-21",
  });
  assert.equal(states.at(-1).status, "success");
  assert.equal(calls.at(-1).parameterCode, "total_volume");

  // Electricity call with omitted parameterCode & plantId preserves Plant 2011 defaults
  await ctrl.run({
    meterIds: ["2"],
    periodType: "custom",
    startTimeUtc: "2026-12-20T08:00:00Z",
    endTimeUtc: "2026-12-21T07:08:26Z",
  });
  assert.equal(calls.at(-1).plantId, "2011");
  assert.equal(calls.at(-1).parameterCode, "energy_consumption");
});
