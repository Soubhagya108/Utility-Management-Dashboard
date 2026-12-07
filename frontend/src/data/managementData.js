import {
  electricityReadings,
  getConsumptionReadings as getElectricityConsumptionReadings,
  getMeterTableRows as getElectricityMeterRows,
} from "./mock/electricityData";
import {
  compressedAirReadings,
  getAirConsumptionReadings,
  getCompressorRows,
} from "./mock/compressedAirData";
import {
  gasReadings,
  getGasConsumptionReadings,
  getGasMeterRows,
} from "./mock/gasData";
import {
  getWaterConsumptionReadings,
  getWaterMeterRows,
  waterReadings,
} from "./mock/waterData";
import { plantData } from "./mock/plantData";

export const managementUtilities = [
  "Electricity",
  "Water",
  "Compressed Air",
  "Gas",
  "Diesel / DG",
];

const periodScopes = {
  Today: "hourly",
  Week: "daily",
  Month: "monthly",
};

const consumptionParameters = {
  Electricity: { parameter: "energyConsumption", unit: "kWh", entityKey: "meterId" },
  Water: { parameter: "totalVolume", unit: "KL", entityKey: "meterId" },
  "Compressed Air": { parameter: "airDelivery", unit: "Nm³", entityKey: "compressorId" },
  Gas: { parameter: "gasConsumption", entityKey: "meterId" },
};

export function getUtilityMeterRecords(plant, reportingPeriod) {
  const electricity = getElectricityMeterRows(plant).map((meter) => ({
    id: meter.meterId,
    name: meter.name,
    utility: "Electricity",
    area: meter.area,
    value: meter.energyConsumption,
    unit: "kWh",
    lastCommunication: meter.lastCommunication,
    qualityStatus: meter.qualityStatus,
  }));
  const water = getWaterMeterRows(plant).map((meter) => ({
    id: meter.meterId,
    name: meter.name,
    utility: "Water",
    area: meter.area,
    value: meter.totalVolume,
    unit: "KL",
    lastCommunication: meter.lastCommunication,
    qualityStatus: meter.qualityStatus,
  }));
  const compressedAir = getCompressorRows(plant, reportingPeriod).map(
    (compressor) => ({
      id: compressor.compressorId,
      name: compressor.name,
      utility: "Compressed Air",
      area: compressor.area ?? "Area not mapped",
      value: compressor.airDelivery,
      unit: "Nm³",
      lastCommunication: compressor.lastCommunication,
      qualityStatus: compressor.qualityStatus,
    }),
  );
  const gas = getGasMeterRows(plant, reportingPeriod).map((meter) => ({
    id: meter.meterId,
    name: meter.name,
    utility: "Gas",
    area: meter.area,
    value: meter.consumption,
    unit: meter.consumptionUnit,
    lastCommunication: meter.lastCommunication,
    qualityStatus: meter.qualityStatus,
  }));

  return [...electricity, ...water, ...compressedAir, ...gas];
}

export function getUtilityConsumptionReadings(plant, utility, reportingPeriod) {
  switch (utility) {
    case "Electricity":
      return getElectricityConsumptionReadings(plant, reportingPeriod).filter(
        (reading) => reading.parameter === "energyConsumption",
      );
    case "Water":
      return getWaterConsumptionReadings(plant, reportingPeriod).filter(
        (reading) => reading.parameter === "totalVolume",
      );
    case "Compressed Air":
      return getAirConsumptionReadings(plant, reportingPeriod);
    case "Gas":
      return getGasConsumptionReadings(plant, reportingPeriod);
    default:
      return [];
  }
}

export function getUtilityReadingHistory(
  plant,
  utility,
  equipmentId,
  reportingPeriod,
) {
  const definition = consumptionParameters[utility];
  if (!definition || !periodScopes[reportingPeriod]) {
    return [];
  }

  const readingsByUtility = {
    Electricity: electricityReadings,
    Water: waterReadings,
    "Compressed Air": compressedAirReadings,
    Gas: gasReadings,
  };
  const entityKey = definition.entityKey;
  const readings = readingsByUtility[utility] ?? [];
  const scoped = readings.filter(
    (reading) =>
      reading.plantId === plant &&
      reading.scope === periodScopes[reportingPeriod] &&
      reading.parameter === definition.parameter &&
      reading[entityKey] === equipmentId &&
      (utility !== "Gas" || reading.comparisonWindow === "current"),
  );

  if (reportingPeriod === "Month" && scoped.length) {
    const newestMonth = scoped.reduce(
      (latest, reading) =>
        reading.timestamp > latest ? reading.timestamp : latest,
      scoped[0].timestamp,
    ).slice(0, 7);
    return scoped.filter((reading) => reading.timestamp.slice(0, 7) === newestMonth);
  }

  return scoped;
}

function parseIllustrativeNumber(value) {
  const parsed = Number(String(value).replaceAll(",", ""));
  return Number.isFinite(parsed) ? parsed : null;
}

export function getProductionSnapshot(plant) {
  const snapshot = plantData[plant];
  if (!snapshot) {
    return null;
  }

  return {
    quantity: parseIllustrativeNumber(snapshot.production),
    electricity: parseIllustrativeNumber(snapshot.electricity),
    electricityIntensity: parseIllustrativeNumber(snapshot.energyPerUnit),
    unit: "units",
  };
}
