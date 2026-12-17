import { Activity, Gauge, Zap } from "lucide-react";

export const DEMO_SNAPSHOT_TIMESTAMP = "2026-12-02T05:30:00.000Z";

const plants = [
  { plantId: "Chakan", code: "CHK", scale: 1 },
  { plantId: "Vithalapur", code: "VIT", scale: 1.18 },
  { plantId: "Pune", code: "PUN", scale: 0.86 },
];

const meterDefinitions = [
  {
    suffix: "001",
    name: "Incoming supply meter",
    area: "Main substation",
    feederId: "FDR-01",
    feederName: "Incoming supply",
    demoDemandIntervalMinutes: 15,
    factor: 1,
    quality: "valid",
  },
  {
    suffix: "002",
    name: "Assembly line meter",
    area: "Assembly",
    feederId: "FDR-02",
    feederName: "Assembly line",
    demoDemandIntervalMinutes: 15,
    factor: 0.58,
    quality: "valid",
  },
  {
    suffix: "003",
    name: "Utilities block meter",
    area: "Utilities",
    feederId: "FDR-03",
    feederName: "Utilities block",
    demoDemandIntervalMinutes: 15,
    factor: 0.36,
    quality: "stale",
  },
  {
    suffix: "004",
    name: "Cooling plant meter",
    area: "Cooling plant",
    feederId: "FDR-04",
    feederName: "Cooling plant",
    demoDemandIntervalMinutes: 30,
    factor: 0.27,
    quality: "missing",
  },
  {
    suffix: "005",
    name: "Workshop meter",
    area: "Workshop",
    feederId: "FDR-05",
    feederName: "Workshop",
    demoDemandIntervalMinutes: 30,
    factor: 0.19,
    quality: "invalid",
  },
  {
    suffix: "006",
    name: "Warehouse meter",
    area: "Warehouse",
    feederId: "FDR-06",
    feederName: "Warehouse",
    demoDemandIntervalMinutes: 60,
    factor: 0.13,
    quality: "offline",
  },
];

const qualityPriority = {
  valid: 0,
  stale: 1,
  missing: 2,
  invalid: 3,
  offline: 4,
};

function timestampMinutesBefore(timestamp, minutes) {
  return new Date(new Date(timestamp).getTime() - minutes * 60_000).toISOString();
}

function timestampForPeriod(period, index, count) {
  const snapshot = new Date(DEMO_SNAPSHOT_TIMESTAMP);
  let timestamp;

  if (period === "hourly") {
    timestamp = new Date(
      snapshot.getTime() - (count - index - 1) * 60 * 60 * 1000,
    );
  } else if (period === "daily") {
    timestamp = new Date(
      snapshot.getTime() - (count - index - 1) * 24 * 60 * 60 * 1000,
    );
  } else {
    timestamp = new Date(
      Date.UTC(
        snapshot.getUTCFullYear(),
        snapshot.getUTCMonth() - (count - index - 1),
        snapshot.getUTCDate(),
        snapshot.getUTCHours(),
        snapshot.getUTCMinutes(),
      ),
    );
  }

  return timestamp.toISOString();
}

function qualityForSeries(period, index) {
  const markers = {
    hourly: { stale: 6, missing: 10, invalid: 15, offline: 19 },
    daily: { stale: 2, missing: 3, invalid: 5 },
    monthly: { stale: 2, missing: 5, invalid: 8, offline: 10 },
    performance: { stale: 6, missing: 10, invalid: 15, offline: 19 },
  };
  const periodMarkers = markers[period];
  return Object.keys(periodMarkers).find((status) => periodMarkers[status] === index) ?? "valid";
}

function createReading({
  meterId,
  plantId,
  parameter,
  value,
  unit,
  timestamp,
  qualityStatus,
  scope,
  feederId,
  feederName,
}) {
  const unavailable = ["missing", "invalid", "offline"].includes(qualityStatus);

  return {
    meterId,
    plantId,
    parameter,
    value: unavailable ? null : value,
    unit,
    timestamp,
    qualityStatus,
    scope,
    ...(feederId ? { feederId } : {}),
    ...(feederName ? { feederName } : {}),
  };
}

function meterQuality(definition, parameter) {
  if (definition.quality === "offline" || definition.quality === "stale") {
    return definition.quality;
  }
  if (definition.quality === "missing" && parameter === "energyConsumption") {
    return "missing";
  }
  if (
    definition.quality === "invalid" &&
    ["voltage", "current", "powerFactor"].includes(parameter)
  ) {
    return "invalid";
  }
  return "valid";
}

function round(value, places = 1) {
  return Number(value.toFixed(places));
}

const parameterDefinitions = [
  { parameter: "energyConsumption", unit: "kWh" },
  { parameter: "currentDemand", unit: "kW" },
  { parameter: "maximumDemand", unit: "kVA" },
  { parameter: "powerFactor", unit: "ratio" },
  { parameter: "voltage", unit: "V" },
  { parameter: "current", unit: "A" },
];

export const electricityMeters = plants.flatMap((plant) =>
  meterDefinitions.map((definition) => {
    const meterId = `${plant.code}-EL-${definition.suffix}`;
    const ageMinutes = {
      valid: 2,
      stale: 75,
      missing: 4,
      invalid: 3,
      offline: 120,
    }[definition.quality];

    return {
      meterId,
      plantId: plant.plantId,
      name: definition.name,
      area: definition.area,
      feederId: definition.feederId,
      feederName: definition.feederName,
      demoDemandIntervalMinutes: definition.demoDemandIntervalMinutes,
      factor: definition.factor,
      quality: definition.quality,
      lastCommunication: timestampMinutesBefore(DEMO_SNAPSHOT_TIMESTAMP, ageMinutes),
    };
  }),
);

const snapshotReadings = plants.flatMap((plant) =>
  meterDefinitions.flatMap((definition) => {
    const meter = electricityMeters.find(
      (candidate) =>
        candidate.plantId === plant.plantId &&
        candidate.meterId.endsWith(definition.suffix),
    );
    const multiplier = plant.scale * definition.factor;
    const values = {
      energyConsumption: round(4_800 * multiplier),
      currentDemand: round(720 * multiplier),
      maximumDemand: round(910 * multiplier),
      powerFactor: round(0.91 + definition.factor * 0.06, 2),
      voltage: round(412 + definition.factor * 7),
      current: round(1_150 * multiplier),
    };

    return parameterDefinitions.map(({ parameter, unit }) =>
      createReading({
        meterId: meter.meterId,
        plantId: plant.plantId,
        parameter,
        value: values[parameter],
        unit,
        timestamp: meter.lastCommunication,
        qualityStatus: meterQuality(definition, parameter),
        scope: "snapshot",
        feederId: meter.feederId,
      }),
    );
  }),
);

const energySeriesReadings = plants.flatMap((plant) => {
  const mainMeter = electricityMeters.find(
    (meter) => meter.plantId === plant.plantId && meter.meterId.endsWith("001"),
  );
  const seriesPeriods = [
    { period: "hourly", count: 24, base: 142, swing: 28 },
    { period: "daily", count: 7, base: 3_260, swing: 410 },
    { period: "monthly", count: 12, base: 96_500, swing: 8_700 },
  ];

  return seriesPeriods.flatMap(({ period, count, base, swing }) =>
    Array.from({ length: count }, (_, index) => {
      const qualityStatus = qualityForSeries(period, index);
      const value = round(
        (base + Math.sin(index * 0.72) * swing + Math.cos(index * 0.31) * swing * 0.22) *
          plant.scale,
      );

      return createReading({
        meterId: mainMeter.meterId,
        plantId: plant.plantId,
        parameter: "energyConsumption",
        value,
        unit: "kWh",
        timestamp: timestampForPeriod(period, index, count),
        qualityStatus,
        scope: period,
      });
    }),
  );
});

const performanceReadings = plants.flatMap((plant) => {
  const mainMeter = electricityMeters.find(
    (meter) => meter.plantId === plant.plantId && meter.meterId.endsWith("001"),
  );
  const parameters = [
    {
      parameter: "voltage",
      unit: "V",
      valueAt: (index) => round(415 + Math.sin(index * 0.42) * 3.2, 1),
    },
    {
      parameter: "current",
      unit: "A",
      valueAt: (index) => round((760 + Math.sin(index * 0.55) * 115) * plant.scale),
    },
    {
      parameter: "powerFactor",
      unit: "ratio",
      valueAt: (index) => round(0.95 + Math.sin(index * 0.37) * 0.025, 3),
    },
  ];

  return parameters.flatMap(({ parameter, unit, valueAt }) =>
    Array.from({ length: 24 }, (_, index) =>
      createReading({
        meterId: mainMeter.meterId,
        plantId: plant.plantId,
        parameter,
        value: valueAt(index),
        unit,
        timestamp: timestampForPeriod("hourly", index, 24),
        qualityStatus: qualityForSeries("performance", index),
        scope: "performance",
      }),
    ),
  );
});

const feederReadings = electricityMeters.map((meter) => {
  const energyReading = snapshotReadings.find(
    (reading) =>
      reading.scope === "snapshot" &&
      reading.meterId === meter.meterId &&
      reading.parameter === "energyConsumption",
  );

  return {
    ...energyReading,
    scope: "feeder",
    feederId: meter.feederId,
    feederName: meter.feederName,
    meterName: meter.name,
    area: meter.area,
  };
});

export const electricityReadings = [
  ...snapshotReadings,
  ...energySeriesReadings,
  ...performanceReadings,
  ...feederReadings,
];

function getSnapshotReadings(plantId, parameter) {
  return snapshotReadings.filter(
    (reading) => reading.plantId === plantId && reading.parameter === parameter,
  );
}

function getValidValues(plantId, parameter) {
  return getSnapshotReadings(plantId, parameter)
    .filter((reading) => reading.qualityStatus === "valid" && Number.isFinite(reading.value))
    .map((reading) => reading.value);
}

const incomingMeterIdsByPlant = new Map(
  plants.map((plant) => [
    plant.plantId,
    new Set(
      electricityMeters
        .filter(
          (meter) =>
            meter.plantId === plant.plantId &&
            meter.feederName === "Incoming supply",
        )
        .map((meter) => meter.meterId),
    ),
  ]),
);

function getValidIncomingValues(plantId, parameter) {
  const incomingMeterIds = incomingMeterIdsByPlant.get(plantId) ?? new Set();
  return getSnapshotReadings(plantId, parameter)
    .filter(
      (reading) =>
        incomingMeterIds.has(reading.meterId) &&
        reading.qualityStatus === "valid" &&
        Number.isFinite(reading.value),
    )
    .map((reading) => reading.value);
}

function sumOrMissing(values) {
  return values.length ? values.reduce((total, value) => total + value, 0) : null;
}

function averageOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0) / values.length
    : null;
}

export function getElectricityKpis(plantId) {
  // Isolate additive plant totals to incoming boundary meters only so downstream
  // sub-feeders (e.g. Assembly/Utilities/Workshop) are never double-counted.
  // Production multi-incomer / DG aggregation rules remain subject to plant sign-off.
  return [
    {
      title: "Total Energy Consumption",
      value: sumOrMissing(getValidIncomingValues(plantId, "energyConsumption")),
      unit: "kWh",
      icon: Zap,
      tone: "blue",
      precision: 0,
    },
    {
      title: "Current Power Demand",
      value: sumOrMissing(getValidIncomingValues(plantId, "currentDemand")),
      unit: "kW",
      icon: Activity,
      tone: "cyan",
      precision: 0,
    },
    {
      title: "Maximum Demand",
      value: sumOrMissing(getValidIncomingValues(plantId, "maximumDemand")),
      unit: "kVA",
      icon: Gauge,
      tone: "violet",
      precision: 0,
    },
    {
      // Plant-level Power Factor aggregation basis (e.g. kWh/kVAh or approved incomer point)
      // is unconfirmed; do not present an unweighted arithmetic mean as a valid KPI.
      title: "Power Factor",
      value: null,
      unit: "",
      icon: Activity,
      tone: "amber",
      precision: 2,
    },
    {
      title: "Average Voltage",
      value: averageOrMissing(getValidValues(plantId, "voltage")),
      unit: "V",
      icon: Zap,
      tone: "blue",
      precision: 1,
    },
    {
      title: "Average Current",
      value: averageOrMissing(getValidValues(plantId, "current")),
      unit: "A",
      icon: Activity,
      tone: "slate",
      precision: 1,
    },
  ];
}

export function getConsumptionReadings(plantId, reportingPeriod) {
  const periodByReport = { Today: "hourly", Week: "daily", Month: "monthly" };
  const scope = periodByReport[reportingPeriod] ?? "hourly";

  return electricityReadings.filter(
    (reading) => reading.plantId === plantId && reading.scope === scope,
  );
}

export function getPerformanceReadings(plantId, parameter) {
  return electricityReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.scope === "performance" &&
      reading.parameter === parameter,
  );
}

export function getFeederReadings(plantId) {
  return electricityReadings.filter(
    (reading) => reading.plantId === plantId && reading.scope === "feeder",
  );
}

function qualityForMeter(readings) {
  return readings.reduce(
    (current, reading) =>
      qualityPriority[reading.qualityStatus] > qualityPriority[current]
        ? reading.qualityStatus
        : current,
    "valid",
  );
}

function displayedReadingValue(reading) {
  return ["valid", "stale"].includes(reading?.qualityStatus) &&
    Number.isFinite(reading.value)
    ? reading.value
    : null;
}

export function getMeterTableRows(plantId) {
  return electricityMeters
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
        area: meter.area,
        energyConsumption: displayedReadingValue(readingFor("energyConsumption")),
        voltage: displayedReadingValue(readingFor("voltage")),
        current: displayedReadingValue(readingFor("current")),
        powerFactor: displayedReadingValue(readingFor("powerFactor")),
        lastCommunication: meter.lastCommunication,
        qualityStatus: qualityForMeter(readings),
      };
    });
}
