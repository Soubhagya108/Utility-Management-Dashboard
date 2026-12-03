import { Activity, CircleDollarSign, Flame, Gauge, Factory } from "lucide-react";

export const GAS_DEMO_SNAPSHOT_TIMESTAMP = "2026-12-02T05:30:00.000Z";

const plantConfigurations = [
  {
    plantId: "Chakan",
    code: "CHK",
    gasType: "Illustrative natural gas",
    measurementType: "standard volume",
    consumptionUnit: "SCM",
    flowRateUnit: "SCM/hr",
    pressureUnit: "bar",
    scale: 1,
    approvedTariffPerUnit: null,
    productionMeasurement: null,
  },
  {
    plantId: "Vithalapur",
    code: "VIT",
    gasType: "Illustrative process gas",
    measurementType: "normalized volume",
    consumptionUnit: "Nm³",
    flowRateUnit: "Nm³/hr",
    pressureUnit: "bar",
    scale: 1.14,
    approvedTariffPerUnit: null,
    productionMeasurement: null,
  },
  {
    plantId: "Pune",
    code: "PUN",
    gasType: "Illustrative LPG",
    measurementType: "mass",
    consumptionUnit: "kg",
    flowRateUnit: "kg/hr",
    pressureUnit: "bar",
    scale: 0.84,
    approvedTariffPerUnit: null,
    productionMeasurement: null,
  },
];

const meterDefinitions = [
  {
    suffix: "001",
    name: "Sample gas meter A",
    area: "Illustrative area A",
    sourceId: "source-a",
    sourceName: "Illustrative source A",
    flowRate: 124,
    pressure: 2.45,
    qualityStatus: "valid",
    lastCommunicationMinutes: 2,
  },
  {
    suffix: "002",
    name: "Sample gas meter B",
    area: "Illustrative area B",
    sourceId: "source-b",
    sourceName: "Illustrative source B",
    flowRate: 84,
    pressure: 2.38,
    qualityStatus: "valid",
    lastCommunicationMinutes: 2,
  },
  {
    suffix: "003",
    name: "Sample gas meter C",
    area: "Illustrative area C",
    sourceId: "source-c",
    sourceName: "Illustrative source C",
    flowRate: 66,
    pressure: 2.32,
    qualityStatus: "stale",
    lastCommunicationMinutes: 75,
  },
  {
    suffix: "004",
    name: "Sample gas meter D",
    area: "Illustrative area D",
    sourceId: "source-d",
    sourceName: "Illustrative source D",
    flowRate: 49,
    pressure: 2.28,
    qualityStatus: "missing",
    lastCommunicationMinutes: 4,
  },
  {
    suffix: "005",
    name: "Sample gas meter E",
    area: "Illustrative area E",
    sourceId: "source-e",
    sourceName: "Illustrative source E",
    flowRate: 37,
    pressure: 2.21,
    qualityStatus: "invalid",
    lastCommunicationMinutes: 3,
  },
  {
    suffix: "006",
    name: "Sample gas meter F",
    area: "Illustrative area F",
    sourceId: "source-f",
    sourceName: "Illustrative source F",
    flowRate: 29,
    pressure: 2.16,
    qualityStatus: "offline",
    lastCommunicationMinutes: 120,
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

function timestampForPeriod(period, index, count, comparisonWindow) {
  const snapshot = new Date(GAS_DEMO_SNAPSHOT_TIMESTAMP);
  const previousWindowOffset = comparisonWindow === "previous" ? count : 0;

  if (period === "monthly") {
    return new Date(
      Date.UTC(
        snapshot.getUTCFullYear(),
        snapshot.getUTCMonth() - (count - index - 1) - previousWindowOffset,
        snapshot.getUTCDate(),
        snapshot.getUTCHours(),
        snapshot.getUTCMinutes(),
      ),
    ).toISOString();
  }

  const interval =
    period === "daily" ? 24 * 60 * 60 * 1000 : 60 * 60 * 1000;
  return new Date(
    snapshot.getTime() -
      (count - index - 1 + previousWindowOffset) * interval,
  ).toISOString();
}

function qualityForSeries(period, index) {
  const markers = {
    hourly: { stale: 6, missing: 10, invalid: 15, offline: 19 },
    daily: { stale: 2, missing: 3, invalid: 5 },
    monthly: { stale: 2, missing: 5, invalid: 8, offline: 10 },
    performance: { stale: 6, missing: 10, invalid: 15, offline: 19 },
  };
  const periodMarkers = markers[period];
  return (
    Object.keys(periodMarkers).find(
      (status) => periodMarkers[status] === index,
    ) ?? "valid"
  );
}

function combineQuality(left, right) {
  return qualityPriority[left] >= qualityPriority[right] ? left : right;
}

function createGasReading({
  plantId,
  meterId,
  gasType,
  measurementType,
  sourceId,
  sourceName,
  area,
  parameter,
  value,
  unit,
  timestamp,
  qualityStatus,
  scope,
  comparisonWindow,
  intervalIndex,
}) {
  const unavailable = ["missing", "invalid", "offline"].includes(qualityStatus);

  return {
    plantId,
    meterId,
    utility: "gas",
    gasType,
    measurementType,
    sourceId,
    sourceName,
    area,
    parameter,
    value: unavailable ? null : value,
    unit,
    timestamp,
    qualityStatus,
    scope,
    ...(comparisonWindow ? { comparisonWindow } : {}),
    ...(intervalIndex === undefined ? {} : { intervalIndex }),
  };
}

export const gasMeters = plantConfigurations.flatMap((plant) =>
  meterDefinitions.map((definition) => ({
    meterId: `${plant.code}-GS-${definition.suffix}`,
    plantId: plant.plantId,
    name: definition.name,
    gasType: plant.gasType,
    measurementType: plant.measurementType,
    consumptionUnit: plant.consumptionUnit,
    flowRateUnit: plant.flowRateUnit,
    pressureUnit: plant.pressureUnit,
    sourceId: definition.sourceId,
    sourceName: definition.sourceName,
    area: definition.area,
    qualityStatus: definition.qualityStatus,
    flowRate: definition.flowRate,
    pressure: definition.pressure,
    lastCommunication: timestampMinutesBefore(
      GAS_DEMO_SNAPSHOT_TIMESTAMP,
      definition.lastCommunicationMinutes,
    ),
  })),
);

const snapshotReadings = gasMeters.flatMap((meter) => {
  const plant = plantConfigurations.find(
    (configuration) => configuration.plantId === meter.plantId,
  );

  return [
    createGasReading({
      ...meter,
      parameter: "flowRate",
      value: meter.flowRate * plant.scale,
      unit: meter.flowRateUnit,
      timestamp: meter.lastCommunication,
      qualityStatus: meter.qualityStatus,
      scope: "snapshot",
    }),
    createGasReading({
      ...meter,
      parameter: "pressure",
      value: meter.pressure,
      unit: meter.pressureUnit,
      timestamp: meter.lastCommunication,
      qualityStatus: meter.qualityStatus,
      scope: "snapshot",
    }),
  ];
});

const performanceReadings = gasMeters.flatMap((meter) => {
  const plant = plantConfigurations.find(
    (configuration) => configuration.plantId === meter.plantId,
  );

  return Array.from({ length: 24 }, (_, index) => {
    const qualityStatus = combineQuality(
      meter.qualityStatus,
      qualityForSeries("performance", index),
    );
    const flowRate = round(
      meter.flowRate *
        plant.scale *
        (1 + Math.sin(index * 0.43 + Number(meter.meterId.slice(-2))) * 0.045),
      2,
    );
    const pressure = round(
      meter.pressure +
        Math.sin(index * 0.37 + Number(meter.meterId.slice(-2))) * 0.045,
      2,
    );

    return [
      createGasReading({
        ...meter,
        parameter: "flowRate",
        value: flowRate,
        unit: meter.flowRateUnit,
        timestamp: timestampForPeriod("hourly", index, 24, "current"),
        qualityStatus,
        scope: "performance",
        intervalIndex: index,
      }),
      createGasReading({
        ...meter,
        parameter: "pressure",
        value: pressure,
        unit: meter.pressureUnit,
        timestamp: timestampForPeriod("hourly", index, 24, "current"),
        qualityStatus,
        scope: "performance",
        intervalIndex: index,
      }),
    ];
  }).flat();
});

const periodReadings = gasMeters.flatMap((meter) => {
  const plant = plantConfigurations.find(
    (configuration) => configuration.plantId === meter.plantId,
  );

  return Object.values(periodDefinitions).flatMap((period) =>
    ["current", "previous"].flatMap((comparisonWindow) =>
      Array.from({ length: period.count }, (_, index) => {
        const qualityStatus = combineQuality(
          meter.qualityStatus,
          qualityForSeries(period.scope, index),
        );
        const variation =
          1 +
          Math.sin(index * 0.52 + Number(meter.meterId.slice(-2))) * 0.065 +
          Math.cos(index * 0.23) * 0.025;
        const comparisonFactor =
          comparisonWindow === "previous" ? 0.94 : 1;
        const value =
          meter.flowRate *
          plant.scale *
          period.intervalHours *
          variation *
          comparisonFactor;

        return createGasReading({
          ...meter,
          parameter: "gasConsumption",
          value: round(value, 2),
          unit: meter.consumptionUnit,
          timestamp: timestampForPeriod(
            period.scope,
            index,
            period.count,
            comparisonWindow,
          ),
          qualityStatus,
          scope: period.scope,
          comparisonWindow,
          intervalIndex: index,
        });
      }),
    ),
  );
});

export const gasReadings = [
  ...snapshotReadings,
  ...performanceReadings,
  ...periodReadings,
];

function sumOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0)
    : null;
}

function getPlantConfiguration(plantId) {
  return plantConfigurations.find(
    (configuration) => configuration.plantId === plantId,
  );
}

export function getGasConfiguration(plantId) {
  return getPlantConfiguration(plantId);
}

function getPeriodScope(reportingPeriod) {
  return periodDefinitions[reportingPeriod]?.scope ?? "hourly";
}

function getLatestTimestamp(readings) {
  return readings.reduce(
    (latest, reading) =>
      reading.timestamp > latest ? reading.timestamp : latest,
    readings[0]?.timestamp ?? "",
  );
}

function getCurrentReportReadings(plantId, reportingPeriod, meterId) {
  const scope = getPeriodScope(reportingPeriod);
  const readings = periodReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.parameter === "gasConsumption" &&
      reading.scope === scope &&
      reading.comparisonWindow === "current" &&
      (!meterId || reading.meterId === meterId),
  );

  if (reportingPeriod !== "Month" || !readings.length) {
    return readings;
  }

  const plantReadings = periodReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.parameter === "gasConsumption" &&
      reading.scope === scope &&
      reading.comparisonWindow === "current",
  );
  const latestTimestamp = getLatestTimestamp(plantReadings);

  return readings.filter((reading) => reading.timestamp === latestTimestamp);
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

function averageOrMissing(values) {
  return values.length
    ? values.reduce((total, value) => total + value, 0) / values.length
    : null;
}

export function getGasKpis(plantId, reportingPeriod) {
  const configuration = getPlantConfiguration(plantId);
  if (!configuration) {
    return [];
  }

  const currentReadings = getCurrentReportReadings(
    plantId,
    reportingPeriod,
  ).filter(
    (reading) =>
      reading.qualityStatus === "valid" && Number.isFinite(reading.value),
  );
  const totalConsumption = sumOrMissing(
    currentReadings.map((reading) => reading.value),
  );
  const production = configuration.productionMeasurement;
  const productionValue =
    production?.qualityStatus === "valid" &&
    Number.isFinite(production.value) &&
    production.value > 0
      ? production.value
      : null;
  const intensity =
    totalConsumption !== null && productionValue !== null
      ? totalConsumption / productionValue
      : null;
  const cost =
    totalConsumption !== null &&
    Number.isFinite(configuration.approvedTariffPerUnit)
      ? totalConsumption * configuration.approvedTariffPerUnit
      : null;

  return [
    {
      title: "Total Gas Consumption",
      value: totalConsumption,
      unit: configuration.consumptionUnit,
      icon: Flame,
      tone: "amber",
      precision: 0,
    },
    {
      title: "Current Gas Flow Rate",
      value: sumOrMissing(getValidSnapshotValues(plantId, "flowRate")),
      unit: configuration.flowRateUnit,
      icon: Activity,
      tone: "blue",
      precision: 1,
    },
    {
      title: "Average Gas Pressure",
      value: averageOrMissing(getValidSnapshotValues(plantId, "pressure")),
      unit: configuration.pressureUnit,
      icon: Gauge,
      tone: "violet",
      precision: 2,
    },
    {
      title: "Gas Consumption Intensity",
      value: intensity,
      unit: `${configuration.consumptionUnit}/production unit`,
      icon: Factory,
      tone: "cyan",
      precision: 3,
    },
    {
      title: "Estimated Gas Cost",
      value: cost,
      unit: "INR",
      icon: CircleDollarSign,
      tone: "slate",
      precision: 2,
    },
  ];
}

export function getGasConsumptionReadings(plantId, reportingPeriod) {
  const scope = getPeriodScope(reportingPeriod);
  return periodReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.parameter === "gasConsumption" &&
      reading.scope === scope,
  );
}

export function getGasPerformanceReadings(plantId, parameter) {
  return performanceReadings.filter(
    (reading) =>
      reading.plantId === plantId &&
      reading.parameter === parameter &&
      reading.scope === "performance",
  );
}

function displayedValue(reading) {
  return ["valid", "stale"].includes(reading?.qualityStatus) &&
    Number.isFinite(reading.value)
    ? reading.value
    : null;
}

function getPeriodMeterTotal(meter, reportingPeriod) {
  const readings = getCurrentReportReadings(
    meter.plantId,
    reportingPeriod,
    meter.meterId,
  ).filter(
    (reading) =>
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value),
  );

  return sumOrMissing(readings.map((reading) => reading.value));
}

export function getGasMeterRows(plantId, reportingPeriod) {
  const configuration = getPlantConfiguration(plantId);
  if (!configuration) {
    return [];
  }

  return gasMeters
    .filter((meter) => meter.plantId === plantId)
    .map((meter) => {
      const meterReadings = snapshotReadings.filter(
        (reading) => reading.meterId === meter.meterId,
      );
      const flowReading = meterReadings.find(
        (reading) => reading.parameter === "flowRate",
      );
      const pressureReading = meterReadings.find(
        (reading) => reading.parameter === "pressure",
      );

      return {
        ...meter,
        consumption: getPeriodMeterTotal(meter, reportingPeriod),
        flowRate: displayedValue(flowReading),
        pressure: displayedValue(pressureReading),
      };
    });
}

export function getGasAreas(plantId, reportingPeriod) {
  const meterRows = getGasMeterRows(plantId, reportingPeriod);
  const areas = meterRows.map((meter) => ({
    areaId: meter.sourceId,
    area: meter.area,
    sourceName: meter.sourceName,
    meterId: meter.meterId,
    meterName: meter.name,
    gasType: meter.gasType,
    consumptionUnit: meter.consumptionUnit,
    flowRate: meter.flowRate,
    pressure: meter.pressure,
    consumption: meter.consumption,
    lastCommunication: meter.lastCommunication,
    qualityStatus: meter.qualityStatus,
  }));
  const availableTotal = sumOrMissing(
    areas
      .filter((area) => ["valid", "stale"].includes(area.qualityStatus))
      .map((area) => area.consumption)
      .filter(Number.isFinite),
  );

  return areas.map((area) => ({
    ...area,
    contributionPercent:
      Number.isFinite(area.consumption) && availableTotal > 0
        ? (area.consumption / availableTotal) * 100
        : null,
  }));
}

export function getGasMeters(plantId) {
  return gasMeters.filter((meter) => meter.plantId === plantId);
}
