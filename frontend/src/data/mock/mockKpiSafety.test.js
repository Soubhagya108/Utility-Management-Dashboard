import assert from "node:assert/strict";
import test from "node:test";
import { getElectricityKpis } from "./electricityData.js";
import { getWaterKpis } from "./waterData.js";
import { getCompressedAirKpis } from "./compressedAirData.js";

test("electricity mock KPIs exclude downstream sub-feeders and leave unapproved Power Factor unavailable", () => {
  const kpis = getElectricityKpis("Chakan");
  const byTitle = Object.fromEntries(kpis.map((item) => [item.title, item]));

  assert.equal(byTitle["Total Energy Consumption"].value, 4800);
  assert.equal(byTitle["Current Power Demand"].value, 720);
  assert.equal(byTitle["Maximum Demand"].value, 910);
  assert.equal(byTitle["Power Factor"].value, null);
});

test("water mock KPIs keep Water Consumption Intensity unavailable without aligned production data", () => {
  const kpis = getWaterKpis("Chakan");
  const byTitle = Object.fromEntries(kpis.map((item) => [item.title, item]));

  assert.ok(Number.isFinite(byTitle["Total Water Consumption"].value));
  assert.equal(byTitle["Water Consumption Intensity"].value, null);
});

test("compressed air mock KPIs keep Header Pressure unavailable without distinct header bands", () => {
  const kpis = getCompressedAirKpis("Chakan", "Today");
  const byTitle = Object.fromEntries(kpis.map((item) => [item.title, item]));

  assert.ok(Number.isFinite(byTitle["Total Air Consumption"].value));
  assert.equal(byTitle["Header Pressure"].value, null);
});
