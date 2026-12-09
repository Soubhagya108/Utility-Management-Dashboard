import test from "node:test";
import assert from "node:assert/strict";
import {
  getApplicableDemandConfigurationForMeter,
  getDemandMeters,
  getIllustrativeDemandSeries,
  selectDemandRange,
} from "./demandAnalytics.js";

test("demand meter options are derived from plant meter and kVA snapshot configuration", () => {
  const chakanMeters = getDemandMeters("Chakan");
  const puneMeters = getDemandMeters("Pune");

  assert.ok(chakanMeters.length > 1);
  assert.notEqual(chakanMeters[0].meterId, puneMeters[0].meterId);
  assert.equal(chakanMeters.find((meter) => meter.isIncoming)?.name, "Incoming supply meter");
  assert.deepEqual(
    new Set(chakanMeters.map((meter) => meter.measurementIntervalMinutes)),
    new Set([15, 30, 60]),
  );
});

test("plant contract demand applies only to the incoming meter unless explicitly meter-scoped", () => {
  const meters = getDemandMeters("Chakan");
  const incomer = meters.find((meter) => meter.isIncoming);
  const feeder = meters.find((meter) => !meter.isIncoming);
  const plantConfiguration = {
    plant: "Chakan",
    status: "Approved",
    effectiveStartDate: "2026-01-01",
    contractDemandKva: 5_000,
  };
  const meterConfiguration = {
    ...plantConfiguration,
    meterId: feeder.meterId,
    contractDemandKva: 1_200,
  };

  assert.equal(
    getApplicableDemandConfigurationForMeter(
      [plantConfiguration],
      "Chakan",
      incomer,
      "2026-12-02",
    ).contractDemandKva,
    5_000,
  );
  assert.equal(
    getApplicableDemandConfigurationForMeter(
      [plantConfiguration],
      "Chakan",
      feeder,
      "2026-12-02",
    ),
    null,
  );
  assert.equal(
    getApplicableDemandConfigurationForMeter(
      [plantConfiguration, meterConfiguration],
      "Chakan",
      feeder,
      "2026-12-02",
    ).contractDemandKva,
    1_200,
  );
});

test("demand demo series preserves each meter's configured interval and quality", () => {
  const meters = getDemandMeters("Chakan");
  const incoming = meters.find((meter) => meter.isIncoming);
  const warehouse = meters.find((meter) => meter.qualityStatus === "offline");
  const incomingSeries = getIllustrativeDemandSeries("Chakan", incoming.meterId);
  const warehouseSeries = getIllustrativeDemandSeries("Chakan", warehouse.meterId);

  assert.equal(incomingSeries.data.at(-1).value, incoming.snapshotValue);
  assert.equal(incomingSeries.data.at(-1).qualityStatus, "valid");
  assert.equal(
    incomingSeries.data.at(-1).measurementIntervalMinutes,
    incoming.measurementIntervalMinutes,
  );
  assert.equal(warehouseSeries.data.every((reading) => reading.value === null), true);
  assert.equal(warehouseSeries.data.every((reading) => reading.qualityStatus === "offline"), true);
});

test("2h, 6h and 24h demand ranges filter by selected interval without resampling", () => {
  const meter = getDemandMeters("Chakan").find((item) => item.isIncoming);
  const series = getIllustrativeDemandSeries("Chakan", meter.meterId);
  const anchor = series.snapshotTimestamp;

  assert.equal(selectDemandRange(series.data, "2h", anchor).length, 8);
  assert.equal(selectDemandRange(series.data, "6h", anchor).length, 24);
  assert.equal(selectDemandRange(series.data, "24h", anchor).length, 96);
  assert.equal(selectDemandRange(series.data, "6h", anchor)[0].measurementIntervalMinutes, 15);
});
