import { Activity, Gauge, Wind, Zap } from "lucide-react";

export const COMPRESSED_AIR_DEMO_TIMESTAMP = "2026-12-02T05:30:00.000Z";

const plants = [
  { plantId: "Chakan", code: "CHK", scale: 1 },
  { plantId: "Vithalapur", code: "VIT", scale: 1.18 },
  { plantId: "Pune", code: "PUN", scale: 0.86 },
];

const compressorDefinitions = [
  {
    suffix: "001",
    name: "Sample compressor A",
    state: "Running",
    qualityStatus: "valid",
    flowRate: 900,
    powerDemand: 56,
    pressure: 7.2,
    loadRatio: 0.82,
    lastCommunicationMinutes: 2,
  },
  {
    suffix: "002",
    name: "Sample compressor B",
    state: "Running",
    qualityStatus: "valid",
    flowRate: 780,
    powerDemand: 48,
    pressure: 7.05,
    loadRatio: 0.79,
    lastCommunicationMinutes: 2,
  },
  {
    suffix: "003",
    name: "Sample compressor C",
    state: "Running",
    qualityStatus: "stale",
    flowRate: 650,
    powerDemand: 43,
    pressure: 6.9,
    loadRatio: 0.76,
    lastCommunicationMinutes: 75,
  },
  {
    suffix: "004",
    name: "Sample compressor D",
    state: "Standby",
    qualityStatus: "valid",
    flowRate: 0,
    powerDemand: 0,
    pressure: 6.8,
    loadRatio: 0,
    lastCommunicationMinutes: 2,
  },
  {
    suffix: "005",
    name: "Sample compressor E",
    state: "Maintenance",
    qualityStatus: "valid",
    flowRate: 0,
    powerDemand: 0,
    pressure: 6.7,
    loadRatio: 0,
    lastCommunicationMinutes: 2,
    loadHoursAvailable: false,
  },
  {
    suffix: "006",
    name: "Sample compressor F",
    state: "Running",
    qualityStatus: "missing",
    flowRate: 420,
    powerDemand: 31,
    pressure: 6.85,
    loadRatio: 0.7,
    lastCommunicationMinutes: 4,
  },
  {
    suffix: "007",
    name: "Sample compressor G",
    state: "Running",
    qualityStatus: "invalid",
    flowRate: 360,
    powerDemand: 28,
    pressure: 6.75,
    loadRatio: 0.72,
    lastCommunicationMinutes: 3,
  },
  {
    suffix: "008",
    name: "Sample compressor H",
    state: "Unavailable",
    qualityStatus: "offline",
    flowRate: 300,
    powerDemand: 24,
    pressure: 6.6,
    loadRatio: 0.65,
    lastCommunicationMinutes: 120,
    loadHoursAvailable: false,
  },
];

const periodDefinitions = {
  Today: { scope: "hourly", count: 24, intervalHours: 1 },
  Week: { scope: "daily", count: 7, intervalHours: 24 },
  Month: { scope: "monthly", count: 12, intervalHours: 720 },
};

const qualityPriority = {
  valid: 0,
  stale: 1,
  missing: 2,
  invalid: 3,
  offline: 4,
};

function round(value, places = 2) {
  return Number(value.toFixed(places));
}

function timestampMinutesBefore(timestamp, minutes) {
  return new Date(new Date(timestamp).getTime() - minutes * 60_000).toISOString();
}

function timestampForPeriod(period, index, count) {
  const snapshot = new Date(COMPRESSED_AIR_DEMO_TIMESTAMP);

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

function combineQuality(left, right) {
  return qualityPriority[left] >= qualityPriority[right] ? left : right;
}

function createMeasurement({
  plantId,
  compressorId = null,
  meterId,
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
    compressorId,
    meterId,
    utility: "compressedAir",
    parameter,
    value: unavailable ? null : value,
    unit,
    timestamp,
    qualityStatus,
    scope,
  };
}

export const airCompressors = plants.flatMap((plant) =>
  compressorDefinitions.map((definition) => ({
    compressorId: `${plant.code}-AC-${definition.suffix}`,
    meterId: `${plant.code}-AIR-${definition.suffix}`,
    plantId: plant.plantId,
    name: definition.name,
    qualityStatus: definition.qualityStatus,
    state: definition.state,
    flowRate: definition.flowRate,
    powerDemand: definition.powerDemand,
    pressure: definition.pressure,
    loadRatio: definition.loadRatio,
    lastCommunication: timestampMinutesBefore(
      COMPRESSED_AIR_DEMO_TIMESTAMP,
      definition.lastCommunicationMinutes,
    ),
    loadHoursAvailable: definition.loadHoursAvailable !== false,
  })),
);

const snapshotReadings = airCompressors.flatMap((compressor) => {
  const definition = compressorDefinitions.find((item) =>
    compressor.compressorId.endsWith(item.suffix),
  );
  const plant = plants.find((item) => item.plantId === compressor.plantId);
  const values = [
    ["operatingState", definition.state, "state"],
    ["flowRate", definition.flowRate * plant.scale, "Nm³/hr"],
    ["operatingPressure", definition.pressure, "bar"],
    ["powerDemand", definition.powerDemand * plant.scale, "kW"],
  ];

  return values.map(([parameter, value, unit]) =>
    createMeasurement({
      plantId: compressor.plantId,
      compressorId: compressor.compressorId,
      meterId: compressor.meterId,
      parameter,
      value,
      unit,
      timestamp: compressor.lastCommunication,
      qualityStatus: compressor.qualityStatus,
      scope: "snapshot",
    }),
  );
});

const supplyPressureReadings = plants.flatMap((plant) =>
  Array.from({ length: 24 }, (_, index) => {
    const qualityStatus = qualityForSeries("performance", index);
    const value = round(
      7.35 + Math.sin(index * 0.36) * 0.12 + (plant.scale - 1) * 0.1,
      2,
    );

    return createMeasurement({
      plantId: plant.plantId,
      meterId: `${plant.code}-AIR-SUP-001`,
      parameter: "supplyPressure",
      value,
      unit: "bar",
      timestamp: timestampForPeriod("hourly", index, 24),
      qualityStatus,
      scope: "performance",
    });
  }),
);

const compressorTrendReadings = airCompressors.flatMap((compressor) =>
  Array.from({ length: 24 }, (_, index) => {
    const definition = compressorDefinitions.find((item) =>
      compressor.compressorId.endsWith(item.suffix),
    );
    const plant = plants.find((item) => item.plantId === compressor.plantId);
    const pointQuality = qualityForSeries("performance", index);
    const qualityStatus = combineQuality(
      compressor.qualityStatus,
      pointQuality,
    );
    const pressure = round(
      definition.pressure +
        Math.sin(index * 0.38 + Number(definition.suffix)) * 0.08,
      2,
    );
    const flowRate = round(
      definition.flowRate * plant.scale +
        Math.sin(index * 0.47 + Number(definition.suffix)) *
          definition.flowRate *
          0.035 *
          plant.scale,
      1,
    );

    return [
      createMeasurement({
        plantId: compressor.plantId,
        compressorId: compressor.compressorId,
        meterId: compressor.meterId,
        parameter: "operatingPressure",
        value: pressure,
        unit: "bar",
        timestamp: timestampForPeriod("hourly", index, 24),
        qualityStatus,
        scope: "performance",
      }),
      createMeasurement({
        plantId: compressor.plantId,
        compressorId: compressor.compressorId,
        meterId: compressor.meterId,
        parameter: "flowRate",
        value: flowRate,
        unit: "Nm³/hr",
        timestamp: timestampForPeriod("hourly", index, 24),
        qualityStatus,
        scope: "performance",
      }),
    ];
  }).flat(),
);

const periodReadings = airCompressors.flatMap((compressor) => {
  const definition = compressorDefinitions.find((item) =>
    compressor.compressorId.endsWith(item.suffix),
  );
  const plant = plants.find((item) => item.plantId === compressor.plantId);

  return Object.values(periodDefinitions).flatMap((period) =>
    Array.from({ length: period.count }, (_, index) => {
      const qualityStatus = combineQuality(
        compressor.qualityStatus,
        qualityForSeries(period.scope, index),
      );
      const intervalHours = period.intervalHours;
      const variation =
        1 +
        Math.sin(index * 0.51 + Number(definition.suffix)) * 0.06 +
        Math.cos(index * 0.19) * 0.025;
      const runtime =
        definition.state === "Running" ? intervalHours * 0.86 : 0;
      const loaded = runtime * definition.loadRatio;
      const metrics = [
        [
          "airDelivery",
          definition.flowRate * plant.scale * intervalHours * variation,
          "Nm³",
        ],
        [
          "energyConsumption",
          definition.powerDemand *
            plant.scale *
            intervalHours *
            (definition.state === "Running" ? 0.86 : 0) *
            variation,
          "kWh",
        ],
        ["runtimeHours", runtime, "hr"],
      ];

      if (compressor.loadHoursAvailable) {
        metrics.push(
          ["loadedHours", loaded, "hr"],
          ["unloadedHours", runtime - loaded, "hr"],
        );
      }

      return metrics.map(([parameter, value, unit]) =>
        createMeasurement({
          plantId: compressor.plantId,
          compressorId: compressor.compressorId,
          meterId: compressor.meterId,
          parameter,
          value: round(value, 2),
          unit,
          timestamp: timestampForPeriod(period.scope, index, period.count),
          qualityStatus,
          scope: period.scope,
        }),
      );
    }).flat(),
  );
});

export const compressedAirReadings = [
  ...snapshotReadings,
  ...supplyPressureReadings,
  ...compressorTrendReadings,
  ...periodReadings,
];

function sumOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0)
    : null;
}

function getSnapshotReadings(plantId, parameter) {
  return snapshotReadings.filter(
    (reading) =>
      reading.plantId === plantId && reading.parameter === parameter,
  );
}

function validSnapshotValues(plantId, parameter) {
  return getSnapshotReadings(plantId, parameter)
    .filter(
      (reading) =>
        reading.qualityStatus === "valid" && Number.isFinite(reading.value),
    )
    .map((reading) => reading.value);
}

function getPeriodScope(reportingPeriod) {
  return periodDefinitions[reportingPeriod]?.scope ?? "hourly";
}

function readingsForSelectedPeriod(readings, reportingPeriod) {
  if (reportingPeriod !== "Month" || !readings.length) {
    return readings;
  }

  const latestTimestamp = readings.reduce(
    (latest, reading) =>
      reading.timestamp > latest ? reading.timestamp : latest,
    readings[0].timestamp,
  );
  return readings.filter((reading) => reading.timestamp === latestTimestamp);
}

function validPeriodValues(plantId, parameter, reportingPeriod) {
  const scope = getPeriodScope(reportingPeriod);
  const readings = periodReadings
    .filter(
      (reading) =>
        reading.plantId === plantId &&
        reading.parameter === parameter &&
        reading.scope === scope &&
        reading.qualityStatus === "valid" &&
        Number.isFinite(reading.value),
    );
  return readingsForSelectedPeriod(readings, reportingPeriod).map(
    (reading) => reading.value,
  );
}

function averageOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0) / values.length
    : null;
}

function getAvailability(plantId) {
  const states = getSnapshotReadings(plantId, "operatingState").filter(
    (reading) =>
      ["valid", "stale"].includes(reading.qualityStatus) &&
      typeof reading.value === "string",
  );

  if (!states.length) {
    return null;
  }

  const availableCount = states.filter((reading) =>
    ["Running", "Standby"].includes(reading.value),
  ).length;
  return (availableCount / states.length) * 100;
}

function getSpecificPower(plantId, compressorId) {
  const flow = getSnapshotReadings(plantId, "flowRate").find(
    (reading) =>
      reading.compressorId === compressorId &&
      reading.qualityStatus === "valid" &&
      Number.isFinite(reading.value) &&
      reading.value > 0,
  );
  const power = getSnapshotReadings(plantId, "powerDemand").find(
    (reading) =>
      reading.compressorId === compressorId &&
      reading.qualityStatus === "valid" &&
      Number.isFinite(reading.value),
  );

  return flow && power ? power.value / (flow.value / 60) : null;
}

export function getCompressedAirKpis(plantId, reportingPeriod) {
  const validFlows = validSnapshotValues(plantId, "flowRate");
  const validPressures = validSnapshotValues(plantId, "operatingPressure");
  const validFlowPowerPairs = airCompressors
    .filter((compressor) => compressor.plantId === plantId)
    .map((compressor) => ({
      flow: getSnapshotReadings(plantId, "flowRate").find(
        (reading) =>
          reading.compressorId === compressor.compressorId &&
          reading.qualityStatus === "valid" &&
          Number.isFinite(reading.value) &&
          reading.value > 0,
      ),
      power: getSnapshotReadings(plantId, "powerDemand").find(
        (reading) =>
          reading.compressorId === compressor.compressorId &&
          reading.qualityStatus === "valid" &&
          Number.isFinite(reading.value),
      ),
    }))
    .filter((pair) => pair.flow && pair.power);
  const pairedFlow = sumOrMissing(
    validFlowPowerPairs.map((pair) => pair.flow.value),
  );
  const pairedPower = sumOrMissing(
    validFlowPowerPairs.map((pair) => pair.power.value),
  );
  const specificPower =
    pairedFlow !== null && pairedFlow > 0 && pairedPower !== null
      ? pairedPower / (pairedFlow / 60)
      : null;

  return [
    {
      title: "Total Air Consumption",
      value: sumOrMissing(
        validPeriodValues(plantId, "airDelivery", reportingPeriod),
      ),
      unit: "Nm³",
      icon: Wind,
      tone: "cyan",
      precision: 0,
    },
    {
      title: "Current Air Flow Rate",
      value: sumOrMissing(validFlows),
      unit: "Nm³/hr",
      icon: Activity,
      tone: "blue",
      precision: 1,
    },
    {
      title: "Average Operating Pressure",
      value: averageOrMissing(validPressures),
      unit: "bar",
      icon: Gauge,
      tone: "violet",
      precision: 2,
    },
    {
      title: "Compressor Energy Consumption",
      value: sumOrMissing(
        validPeriodValues(plantId, "energyConsumption", reportingPeriod),
      ),
      unit: "kWh",
      icon: Zap,
      tone: "amber",
      precision: 0,
    },
    {
      title: "Specific Power Consumption",
      value: specificPower,
      unit: "kW / (Nm³/min)",
      icon: Gauge,
      tone: "slate",
      precision: 2,
    },
    {
      title: "Compressor Availability",
      value: getAvailability(plantId),
      unit: "%",
      icon: Activity,
      tone: "cyan",
      precision: 1,
    },
  ];
}

export function getAirConsumptionReadings(plantId, reportingPeriod) {
  const scope = getPeriodScope(reportingPeriod);
  return periodReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.parameter === "airDelivery" &&
      reading.scope === scope,
  );
}

export function getAirPerformanceReadings(plantId, parameter) {
  const readings = compressedAirReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.scope === "performance" &&
      (reading.parameter === parameter ||
        (parameter === "operatingPressure" &&
          reading.parameter === "supplyPressure")),
  );

  return readings;
}

function valueFor(readings, compressorId, parameter, period) {
  const scope = getPeriodScope(period);
  const matchingReadings = readings.filter(
    (reading) =>
      reading.compressorId === compressorId &&
      reading.parameter === parameter &&
      reading.scope === scope &&
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value),
  );

  return sumOrMissing(
    readingsForSelectedPeriod(matchingReadings, period).map(
      (reading) => reading.value,
    ),
  );
}

function latestSnapshotValue(readings, compressorId, parameter) {
  const reading = readings.find(
    (candidate) =>
      candidate.compressorId === compressorId &&
      candidate.parameter === parameter,
  );

  return ["valid", "stale"].includes(reading?.qualityStatus) &&
    Number.isFinite(reading.value)
    ? reading.value
    : null;
}

export function getCompressorRows(plantId, reportingPeriod) {
  const compressors = airCompressors.filter(
    (compressor) => compressor.plantId === plantId,
  );
  const plantSnapshot = snapshotReadings.filter(
    (reading) => reading.plantId === plantId,
  );
  const periodScope = getPeriodScope(reportingPeriod);
  const periodMeasurements = periodReadings.filter(
    (reading) =>
      reading.plantId === plantId && reading.scope === periodScope,
  );

  return compressors.map((compressor) => {
    const snapshotForCompressor = plantSnapshot.filter(
      (reading) => reading.compressorId === compressor.compressorId,
    );
    const qualityStatus = snapshotForCompressor.reduce(
      (quality, reading) =>
        qualityPriority[reading.qualityStatus] > qualityPriority[quality]
          ? reading.qualityStatus
          : quality,
      "valid",
    );
    const stateReading = snapshotForCompressor.find(
      (reading) => reading.parameter === "operatingState",
    );
    const specificPower = getSpecificPower(plantId, compressor.compressorId);
    const periodValues = (parameter) =>
      valueFor(periodMeasurements, compressor.compressorId, parameter, reportingPeriod);

    return {
      ...compressor,
      operatingStatus:
        ["valid", "stale"].includes(stateReading?.qualityStatus) &&
        typeof stateReading.value === "string"
          ? stateReading.value
          : null,
      airDelivery: periodValues("airDelivery"),
      energyConsumption: periodValues("energyConsumption"),
      operatingPressure: latestSnapshotValue(
        snapshotForCompressor,
        compressor.compressorId,
        "operatingPressure",
      ),
      flowRate: latestSnapshotValue(
        snapshotForCompressor,
        compressor.compressorId,
        "flowRate",
      ),
      powerDemand: latestSnapshotValue(
        snapshotForCompressor,
        compressor.compressorId,
        "powerDemand",
      ),
      runtimeHours: periodValues("runtimeHours"),
      loadedHours: periodValues("loadedHours"),
      unloadedHours: periodValues("unloadedHours"),
      specificPower,
      qualityStatus,
    };
  });
}
