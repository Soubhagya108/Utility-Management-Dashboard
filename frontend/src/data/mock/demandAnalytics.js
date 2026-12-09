import {
  DEMO_SNAPSHOT_TIMESTAMP,
  electricityMeters,
  electricityReadings,
} from "./electricityData.js";
import { getApplicableDemandConfiguration } from "./baselineData.js";

const DAY_IN_MINUTES = 24 * 60;
const MINUTE_IN_MS = 60_000;

function getSnapshotDemandReading(meterId) {
  return electricityReadings.find(
    (reading) =>
      reading.meterId === meterId &&
      reading.scope === "snapshot" &&
      reading.parameter === "maximumDemand" &&
      reading.unit === "kVA",
  );
}

export function getDemandMeters(plantId) {
  return electricityMeters
    .filter((meter) => meter.plantId === plantId)
    .flatMap((meter) => {
      const demand = getSnapshotDemandReading(meter.meterId);
      if (!demand) return [];

      return [{
        meterId: meter.meterId,
        plantId: meter.plantId,
        name: meter.name,
        feederName: meter.feederName,
        feederId: meter.feederId,
        isIncoming: meter.feederName === "Incoming supply",
        unit: demand.unit,
        snapshotValue: demand.value,
        snapshotTimestamp: demand.timestamp,
        qualityStatus: demand.qualityStatus,
        measurementIntervalMinutes: meter.demoDemandIntervalMinutes ?? null,
        reportingStatus: "illustrative_demo",
      }];
    });
}

export function getApplicableDemandConfigurationForMeter(
  configurations,
  plantId,
  meter,
  date,
) {
  if (!meter) return null;
  const matchingMeterConfigurations = configurations.filter((configuration) =>
    configuration.meterId
      ? configuration.meterId === meter.meterId
      : meter.isIncoming,
  );
  return getApplicableDemandConfiguration(
    matchingMeterConfigurations,
    plantId,
    date,
  );
}

function intervalQualityStatus(sourceStatus, index) {
  if (sourceStatus === "stale" || sourceStatus === "offline") {
    return sourceStatus;
  }
  if (sourceStatus !== "valid") {
    return sourceStatus;
  }
  if (index > 0 && index % 37 === 12) {
    return "missing";
  }
  if (index > 0 && index % 23 === 8) {
    return "stale";
  }
  return "valid";
}

function illustrativeDemandValue(baseValue, index, intervalCount, phase) {
  if (index === intervalCount - 1) return baseValue;
  const progress = index / Math.max(intervalCount - 1, 1);
  const wave = Math.sin(progress * Math.PI * 5 + phase) * 0.16;
  const drift = Math.cos(progress * Math.PI * 2 + phase) * 0.07;
  return Math.round(baseValue * (0.94 + wave + drift) * 10) / 10;
}

export function getIllustrativeDemandSeries(plantId, meterId) {
  const meter = getDemandMeters(plantId).find(
    (candidate) => candidate.meterId === meterId,
  );
  if (!meter) {
    return {
      meter: null,
      unit: "kVA",
      snapshotTimestamp: DEMO_SNAPSHOT_TIMESTAMP,
      measurementIntervalMinutes: null,
      reportingStatus: "illustrative_demo",
      data: [],
    };
  }

  const { measurementIntervalMinutes } = meter;
  const validInterval =
    Number.isInteger(measurementIntervalMinutes) &&
    measurementIntervalMinutes > 0;
  const intervalCount = validInterval
    ? Math.floor(DAY_IN_MINUTES / measurementIntervalMinutes)
    : 0;
  const demand = getSnapshotDemandReading(meterId);
  const snapshotTimestamp = demand?.timestamp ?? DEMO_SNAPSHOT_TIMESTAMP;
  const snapshotTime = new Date(snapshotTimestamp).getTime();
  const data = intervalCount
    ? Array.from({ length: intervalCount }, (_, index) => {
        const timestamp = new Date(
          snapshotTime -
            (intervalCount - index - 1) *
              measurementIntervalMinutes *
              MINUTE_IN_MS,
        );
        const intervalStart = new Date(
          timestamp.getTime() - measurementIntervalMinutes * MINUTE_IN_MS,
        );
        const qualityStatus = intervalQualityStatus(demand.qualityStatus, index);
        const value =
          Number.isFinite(demand?.value) &&
          ["valid", "stale"].includes(qualityStatus)
          ? illustrativeDemandValue(
              demand.value,
              index,
              intervalCount,
              meter.feederId.length,
            )
          : null;

        return {
          meterId,
          timestamp: timestamp.toISOString(),
          intervalStart: intervalStart.toISOString(),
          intervalEnd: timestamp.toISOString(),
          value,
          unit: "kVA",
          measurementIntervalMinutes,
          qualityStatus,
          reportingStatus: "illustrative_demo",
        };
      })
    : [];

  return {
    meter,
    unit: "kVA",
    snapshotTimestamp,
    measurementIntervalMinutes: validInterval
      ? measurementIntervalMinutes
      : null,
    reportingStatus: "illustrative_demo",
    data,
  };
}

export function selectDemandRange(readings, range, anchorTimestamp) {
  const durationMinutes = {
    "2h": 2 * 60,
    "6h": 6 * 60,
    "24h": 24 * 60,
  }[range];
  const anchor = new Date(anchorTimestamp).getTime();
  if (!durationMinutes || !Number.isFinite(anchor)) return [];

  const cutoff = anchor - durationMinutes * MINUTE_IN_MS;
  return readings.filter((reading) => {
    const timestamp = new Date(reading.timestamp).getTime();
    return Number.isFinite(timestamp) && timestamp > cutoff && timestamp <= anchor;
  });
}
