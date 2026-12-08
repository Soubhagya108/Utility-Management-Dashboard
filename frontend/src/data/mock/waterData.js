import { Activity, Droplet, Gauge, RefreshCw } from "lucide-react";
import { plantData } from "./plantData.js";

export const WATER_DEMO_SNAPSHOT_TIMESTAMP = "2026-12-02T05:30:00.000Z";

const plants = [
  { plantId: "Chakan", code: "CHK", scale: 1 },
  { plantId: "Vithalapur", code: "VIT", scale: 1.3 },
  { plantId: "Pune", code: "PUN", scale: 0.82 },
];

const meterDefinitions = [
  {
    suffix: "001",
    name: "Sample water meter 01",
    sourceId: "source-a",
    sourceName: "Illustrative source A",
    area: "Illustrative area A",
    share: 0.35,
    qualityStatus: "valid",
  },
  {
    suffix: "002",
    name: "Sample water meter 02",
    sourceId: "source-b",
    sourceName: "Illustrative source B",
    area: "Illustrative area B",
    share: 0.27,
    qualityStatus: "valid",
  },
  {
    suffix: "003",
    name: "Sample water meter 03",
    sourceId: "source-c",
    sourceName: "Illustrative source C",
    area: "Illustrative area C",
    share: 0.16,
    qualityStatus: "stale",
  },
  {
    suffix: "004",
    name: "Sample reuse meter 01",
    sourceId: "reuse-sample",
    sourceName: "Illustrative reuse source",
    area: "Illustrative area D",
    share: 0.12,
    qualityStatus: "valid",
    measuresReuse: true,
  },
  {
    suffix: "005",
    name: "Sample water meter 05",
    sourceId: "source-d",
    sourceName: "Illustrative source D",
    area: "Illustrative area E",
    share: 0.1,
    qualityStatus: "missing",
  },
  {
    suffix: "006",
    name: "Sample water meter 06",
    sourceId: "source-e",
    sourceName: "Illustrative source E",
    area: "Illustrative area F",
    share: 0.08,
    qualityStatus: "invalid",
  },
  {
    suffix: "007",
    name: "Sample water meter 07",
    sourceId: "source-f",
    sourceName: "Illustrative source F",
    area: "Illustrative area G",
    share: 0.05,
    qualityStatus: "offline",
  },
];

const qualityPriority = {
  valid: 0,
  stale: 1,
  missing: 2,
  invalid: 3,
  offline: 4,
};

const readingParameters = [
  { parameter: "totalVolume", unit: "KL" },
  { parameter: "flowRate", unit: "KL/hr" },
];

function round(value, places = 1) {
  return Number(value.toFixed(places));
}

function timestampMinutesBefore(timestamp, minutes) {
  return new Date(new Date(timestamp).getTime() - minutes * 60_000).toISOString();
}

function timestampForPeriod(period, index, count) {
  const snapshot = new Date(WATER_DEMO_SNAPSHOT_TIMESTAMP);

  if (period === "monthly") {
    return new Date(
      Date.UTC(
        snapshot.getUTCFullYear(),
        snapshot.getUTCMonth() - (count - index - 1),
        snapshot.getUTCDate(),
        snapshot.getUTCHours(),
        snapshot.getUTCMinutes(),
      ),
    ).toISOString();
  }

  const interval =
    period === "daily" ? 24 * 60 * 60 * 1000 : 60 * 60 * 1000;
  return new Date(
    snapshot.getTime() - (count - index - 1) * interval,
  ).toISOString();
}

function qualityForSeries(period, index) {
  const markers = {
    hourly: { stale: 6, missing: 10, invalid: 15, offline: 19 },
    daily: { stale: 2, missing: 3, invalid: 5 },
    monthly: { stale: 2, missing: 5, invalid: 8, offline: 10 },
    performance: { stale: 6, missing: 10, invalid: 15, offline: 19 },
  };

  return (
    Object.keys(markers[period]).find(
      (status) => markers[period][status] === index,
    ) ?? "valid"
  );
}

function createReading({
  plantId,
  meterId,
  sourceId,
  sourceName,
  area,
  parameter,
  value,
  unit,
  timestamp,
  qualityStatus,
  scope,
}) {
  const unavailable = ["missing", "invalid", "offline"].includes(qualityStatus);

  return {
    plantId,
    meterId,
    utility: "water",
    parameter,
    value: unavailable ? null : value,
    unit,
    timestamp,
    qualityStatus,
    scope,
    ...(sourceId ? { sourceId } : {}),
    ...(sourceName ? { sourceName } : {}),
    ...(area ? { area } : {}),
  };
}

export const waterMeters = plants.flatMap((plant) =>
  meterDefinitions.map((definition) => {
    const ageMinutes = {
      valid: 2,
      stale: 75,
      missing: 4,
      invalid: 3,
      offline: 120,
    }[definition.qualityStatus];

    return {
      meterId: `${plant.code}-WT-${definition.suffix}`,
      plantId: plant.plantId,
      name: definition.name,
      sourceId: definition.sourceId,
      sourceName: definition.sourceName,
      area: definition.area,
      share: definition.share,
      qualityStatus: definition.qualityStatus,
      measuresReuse: Boolean(definition.measuresReuse),
      lastCommunication: timestampMinutesBefore(
        WATER_DEMO_SNAPSHOT_TIMESTAMP,
        ageMinutes,
      ),
    };
  }),
);

const snapshotReadings = waterMeters.flatMap((meter) => {
  const plant = plants.find((item) => item.plantId === meter.plantId);
  const volume = round(8_500 * meter.share * plant.scale);
  const flowRate = round(48 * meter.share * plant.scale, 2);
  const readings = readingParameters.map(({ parameter, unit }) =>
    createReading({
      plantId: meter.plantId,
      meterId: meter.meterId,
      sourceId: meter.sourceId,
      sourceName: meter.sourceName,
      area: meter.area,
      parameter,
      value: parameter === "totalVolume" ? volume : flowRate,
      unit,
      timestamp: meter.lastCommunication,
      qualityStatus: meter.qualityStatus,
      scope: "snapshot",
    }),
  );

  if (meter.measuresReuse) {
    readings.push(
      createReading({
        plantId: meter.plantId,
        meterId: meter.meterId,
        sourceId: meter.sourceId,
        sourceName: meter.sourceName,
        area: meter.area,
        parameter: "reusedVolume",
        value: volume,
        unit: "KL",
        timestamp: meter.lastCommunication,
        qualityStatus: meter.qualityStatus,
        scope: "snapshot",
      }),
    );
  }

  return readings;
});

const consumptionReadings = plants.flatMap((plant) => {
  const aggregateMeter = waterMeters.find(
    (meter) => meter.plantId === plant.plantId && meter.meterId.endsWith("001"),
  );
  const periods = [
    { period: "hourly", count: 24, base: 37, swing: 8 },
    { period: "daily", count: 7, base: 790, swing: 105 },
    { period: "monthly", count: 12, base: 23_800, swing: 3_100 },
  ];

  return periods.flatMap(({ period, count, base, swing }) =>
    Array.from({ length: count }, (_, index) => {
      const qualityStatus = qualityForSeries(period, index);
      const value = round(
        (base +
          Math.sin(index * 0.68) * swing +
          Math.cos(index * 0.27) * swing * 0.2) *
          plant.scale,
      );

      return createReading({
        plantId: plant.plantId,
        meterId: aggregateMeter.meterId,
        sourceId: "all-sources",
        sourceName: "All illustrative sources",
        parameter: "totalVolume",
        value,
        unit: "KL",
        timestamp: timestampForPeriod(period, index, count),
        qualityStatus,
        scope: period,
      });
    }),
  );
});

const flowRateReadings = plants.flatMap((plant) =>
  waterMeters
    .filter((meter) => meter.plantId === plant.plantId)
    .flatMap((meter) =>
      Array.from({ length: 24 }, (_, index) => {
        const qualityStatus =
          index === 23
            ? meter.qualityStatus
            : qualityForSeries("performance", index);
        const value = round(
          (48 * meter.share +
            Math.sin(index * 0.43) * meter.share * 7) *
            plant.scale,
          2,
        );

        return createReading({
          plantId: plant.plantId,
          meterId: meter.meterId,
          sourceId: meter.sourceId,
          sourceName: meter.sourceName,
          area: meter.area,
          parameter: "flowRate",
          value,
          unit: "KL/hr",
          timestamp: timestampForPeriod("hourly", index, 24),
          qualityStatus,
          scope: "performance",
        });
      }),
    ),
);

export const waterReadings = [
  ...snapshotReadings,
  ...consumptionReadings,
  ...flowRateReadings,
];

function sumOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0)
    : null;
}

function getValidSnapshotValues(plantId, parameter) {
  return snapshotReadings
    .filter(
      (reading) =>
        reading.plantId === plantId &&
        reading.parameter === parameter &&
        reading.qualityStatus === "valid" &&
        Number.isFinite(reading.value),
    )
    .map((reading) => reading.value);
}

function getProductionUnits(plantId) {
  const production = plantData[plantId]?.production;
  const value =
    typeof production === "number"
      ? production
      : typeof production === "string"
        ? Number(production.replace(/,/g, ""))
        : NaN;
  return Number.isFinite(value) && value > 0 ? value : null;
}

export function getWaterKpis(plantId) {
  const totalConsumption = sumOrMissing(
    getValidSnapshotValues(plantId, "totalVolume"),
  );
  const currentFlowRate = sumOrMissing(
    getValidSnapshotValues(plantId, "flowRate"),
  );
  const reusedVolume = sumOrMissing(
    getValidSnapshotValues(plantId, "reusedVolume"),
  );
  const productionUnits = getProductionUnits(plantId);

  return [
    {
      title: "Total Water Consumption",
      value: totalConsumption,
      unit: "KL",
      icon: Droplet,
      tone: "cyan",
      precision: 0,
    },
    {
      title: "Current Flow Rate",
      value: currentFlowRate,
      unit: "KL/hr",
      icon: Activity,
      tone: "blue",
      precision: 1,
    },
    {
      title: "Water Consumption Intensity",
      value:
        totalConsumption !== null && productionUnits !== null
          ? totalConsumption / productionUnits
          : null,
      unit: "KL/unit",
      icon: Gauge,
      tone: "violet",
      precision: 3,
    },
    {
      title: "Water Reuse Percentage",
      value:
        totalConsumption !== null &&
        totalConsumption > 0 &&
        reusedVolume !== null
          ? (reusedVolume / totalConsumption) * 100
          : null,
      unit: "%",
      icon: RefreshCw,
      tone: "amber",
      precision: 1,
    },
  ];
}

const periodByReport = {
  Today: "hourly",
  Week: "daily",
  Month: "monthly",
};

export function getWaterConsumptionReadings(plantId, reportingPeriod) {
  const scope = periodByReport[reportingPeriod] ?? "hourly";

  return waterReadings.filter(
    (reading) => reading.plantId === plantId && reading.scope === scope,
  );
}

export function getWaterFlowRateReadings(plantId, sourceId) {
  return waterReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.scope === "performance" &&
      reading.parameter === "flowRate" &&
      reading.sourceId === sourceId,
  );
}

function displayedValue(reading) {
  return ["valid", "stale"].includes(reading?.qualityStatus) &&
    Number.isFinite(reading.value)
    ? reading.value
    : null;
}

function qualityForReadings(readings) {
  return readings.reduce(
    (quality, reading) =>
      qualityPriority[reading.qualityStatus] > qualityPriority[quality]
        ? reading.qualityStatus
        : quality,
    "valid",
  );
}

export function getWaterMeterRows(plantId) {
  return waterMeters
    .filter((meter) => meter.plantId === plantId)
    .map((meter) => {
      const readings = snapshotReadings.filter(
        (reading) => reading.meterId === meter.meterId,
      );
      const readingFor = (parameter) =>
        readings.find((reading) => reading.parameter === parameter);

      return {
        meterId: meter.meterId,
        name: meter.name,
        plantId: meter.plantId,
        sourceId: meter.sourceId,
        sourceName: meter.sourceName,
        area: meter.area,
        totalVolume: displayedValue(readingFor("totalVolume")),
        flowRate: displayedValue(readingFor("flowRate")),
        lastCommunication: meter.lastCommunication,
        qualityStatus: qualityForReadings(readings),
      };
    });
}

export function getWaterSources(plantId) {
  const meterRows = getWaterMeterRows(plantId);
  const sourceMap = new Map();

  for (const row of meterRows) {
    const source = sourceMap.get(row.sourceId) ?? {
      sourceId: row.sourceId,
      sourceName: row.sourceName,
      area: row.area,
      meterId: row.meterId,
      meterName: row.name,
      flowRate: row.flowRate,
      lastCommunication: row.lastCommunication,
      qualityStatus: row.qualityStatus,
      values: [],
    };
    source.qualityStatus =
      qualityPriority[row.qualityStatus] > qualityPriority[source.qualityStatus]
        ? row.qualityStatus
        : source.qualityStatus;
    if (Number.isFinite(row.totalVolume)) {
      source.values.push(row.totalVolume);
    }
    sourceMap.set(row.sourceId, source);
  }

  const sources = [...sourceMap.values()].map(({ values, ...source }) => ({
    ...source,
    totalVolume: sumOrMissing(values),
  }));
  const availableTotal = sumOrMissing(
    sources
      .filter((source) => ["valid", "stale"].includes(source.qualityStatus))
      .map((source) => source.totalVolume)
      .filter(Number.isFinite),
  );

  return sources.map((source) => ({
    ...source,
    contributionPercent:
      source.totalVolume !== null && availableTotal > 0
        ? (source.totalVolume / availableTotal) * 100
        : null,
  }));
}
