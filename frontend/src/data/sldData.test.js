import assert from "node:assert/strict";
import test from "node:test";
import { getPlantSldData } from "./sldData.js";

test("plant SLD topology is sourced from the selected plant's meter fixture", () => {
  const chakan = getPlantSldData("Chakan");
  const pune = getPlantSldData("Pune");

  assert.equal(chakan.incomer.plantId, "Chakan");
  assert.equal(chakan.feeders.length, 5);
  assert.notEqual(chakan.feeders[0].meterId, pune.feeders[0].meterId);
  assert.ok(chakan.feeders.every((feeder) => feeder.parentId === chakan.busbar.id));
  assert.equal(chakan.source, "illustrative_mock");
});

test("fixture does not invent downstream transformer or panel relationships", () => {
  const result = getPlantSldData("Chakan");

  assert.ok(result.feeders.every((feeder) => feeder.children.length === 0));
  assert.equal(result.sanctionedLoadKw, null);
  assert.equal(result.reconciliation.measurementsSynchronized, false);
});

test("offline and stale quality remain separate from numeric power values", () => {
  const { feeders } = getPlantSldData("Chakan");
  const stale = feeders.find((feeder) => feeder.feederId === "FDR-03");
  const offline = feeders.find((feeder) => feeder.feederId === "FDR-06");

  assert.equal(stale.activePowerStatus, "stale");
  assert.ok(Number.isFinite(stale.activePowerKw));
  assert.equal(offline.activePowerStatus, "offline");
  assert.equal(offline.activePowerKw, null);
});
