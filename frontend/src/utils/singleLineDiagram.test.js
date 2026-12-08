import assert from "node:assert/strict";
import test from "node:test";
import {
  calculateElectricalReconciliation,
  calculateLoadUtilization,
  filterZeroLoadNodes,
  findSldSearchMatches,
} from "./singleLineDiagram.js";

test("load utilization uses configured limits and preserves over-limit headroom", () => {
  assert.deepEqual(
    calculateLoadUtilization(780, 1000, {
      warningPercent: 80,
      criticalPercent: 95,
    }),
    {
      utilizationPercent: 78,
      headroomKw: 220,
      status: "normal",
    },
  );
  assert.equal(
    calculateLoadUtilization(1050, 1000, {
      warningPercent: 80,
      criticalPercent: 95,
    }).status,
    "critical",
  );
  assert.equal(
    calculateLoadUtilization(780, null).status,
    "unavailable",
  );
  assert.equal(
    calculateLoadUtilization(780, 1000).status,
    "thresholds_unconfigured",
  );
});

test("reconciliation refuses incomplete, stale, or unsynchronized measurements", () => {
  const incomer = {
    value: 100,
    unit: "kW",
    timestamp: "2026-12-02T10:00:00.000Z",
    qualityStatus: "valid",
  };
  const outgoing = [{
    value: 80,
    unit: "kW",
    timestamp: "2026-12-02T10:00:00.000Z",
    qualityStatus: "valid",
  }];

  assert.equal(
    calculateElectricalReconciliation({ incomer, outgoing }).status,
    "insufficient_data",
  );
  assert.equal(
    calculateElectricalReconciliation({
      incomer,
      outgoing,
      measurementsSynchronized: true,
      multipliersConfigured: true,
      directionsConfigured: true,
    }).differenceKw,
    20,
  );
  assert.equal(
    calculateElectricalReconciliation({
      incomer,
      outgoing: [{ ...outgoing[0], timestamp: "2026-12-02T10:01:00.000Z" }],
      measurementsSynchronized: true,
      multipliersConfigured: true,
      directionsConfigured: true,
    }).status,
    "insufficient_data",
  );
  assert.equal(
    calculateElectricalReconciliation({
      incomer,
      outgoing: [{ ...outgoing[0], unit: "kVA" }],
      measurementsSynchronized: true,
      multipliersConfigured: true,
      directionsConfigured: true,
    }).status,
    "insufficient_data",
  );
  assert.equal(
    calculateElectricalReconciliation({
      incomer: { ...incomer, qualityStatus: "stale" },
      outgoing,
      measurementsSynchronized: true,
      multipliersConfigured: true,
      directionsConfigured: true,
    }).differenceKw,
    null,
  );
});

test("search finds meter and equipment labels through nested hierarchy", () => {
  const nodes = [{
    id: "feeder-1",
    feederName: "Assembly line",
    meterId: "CHK-EL-002",
    children: [{ id: "panel-1", name: "Cooling panel", meterId: "CHK-EL-021" }],
  }];

  assert.deepEqual(findSldSearchMatches(nodes, "chk-el-021"), ["panel-1"]);
  assert.deepEqual(findSldSearchMatches(nodes, "assembly"), ["feeder-1"]);
  assert.deepEqual(findSldSearchMatches(nodes, "no match"), []);
});

test("search and filtering handle large equipment lists without a fixed card limit", () => {
  const nodes = Array.from({ length: 120 }, (_, index) => ({
    id: `meter-${index}`,
    meterId: `PLANT-${index}`,
    activePowerKw: index,
    qualityStatus: "valid",
  }));

  assert.equal(filterZeroLoadNodes(nodes, false).length, 120);
  assert.deepEqual(findSldSearchMatches(nodes, "PLANT-119"), ["meter-119"]);
});

test("zero-load hiding does not hide offline meters or nonzero readings", () => {
  const nodes = [
    { id: "zero", activePowerKw: 0, qualityStatus: "valid" },
    { id: "offline", activePowerKw: null, qualityStatus: "offline" },
    { id: "loaded", activePowerKw: 12, qualityStatus: "valid" },
    { id: "stale-zero", activePowerKw: 0, qualityStatus: "stale" },
  ];

  assert.deepEqual(
    filterZeroLoadNodes(nodes, true).map((node) => node.id),
    ["offline", "loaded", "stale-zero"],
  );
  assert.equal(filterZeroLoadNodes(nodes, false).length, 4);
});
