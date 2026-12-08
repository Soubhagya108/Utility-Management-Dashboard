import {
  DEMO_SNAPSHOT_TIMESTAMP,
  electricityMeters,
  electricityReadings,
} from "./mock/electricityData.js";

function getSnapshotReading(plantId, meterId, parameter) {
  return electricityReadings.find(
    (reading) =>
      reading.plantId === plantId &&
      reading.meterId === meterId &&
      reading.scope === "snapshot" &&
      reading.parameter === parameter,
  ) ?? null;
}

function getMeasurement(plantId, meter, parameter) {
  const reading = getSnapshotReading(plantId, meter.meterId, parameter);
  return {
    value: reading?.value ?? null,
    unit: reading?.unit ?? "",
    qualityStatus: reading?.qualityStatus ?? "missing",
    timestamp: reading?.timestamp ?? null,
  };
}

function createMeterNode(plantId, meter) {
  const activePower = getMeasurement(plantId, meter, "currentDemand");
  return {
    id: meter.meterId,
    plantId,
    kind: "feeder",
    meterId: meter.meterId,
    feederId: meter.feederId,
    feederName: meter.feederName,
    name: meter.name,
    equipmentName: meter.name,
    area: meter.area,
    activePowerKw: activePower.value,
    activePowerStatus: activePower.qualityStatus,
    activePowerTimestamp: activePower.timestamp,
    qualityStatus: meter.quality,
    lastCommunication: meter.lastCommunication,
    children: [],
    measurements: {
      activePower,
      energy: getMeasurement(plantId, meter, "energyConsumption"),
      powerFactor: getMeasurement(plantId, meter, "powerFactor"),
      voltage: getMeasurement(plantId, meter, "voltage"),
      current: getMeasurement(plantId, meter, "current"),
    },
  };
}

function aggregateReading(nodes, measurementKey) {
  const readings = nodes.map((node) => node.measurements[measurementKey]);
  const complete = readings.length > 0 && readings.every(
    (reading) =>
      reading.qualityStatus === "valid" &&
      Number.isFinite(reading.value),
  );
  return {
    value: complete
      ? readings.reduce((total, reading) => total + reading.value, 0)
      : null,
    unit: readings.find((reading) => reading.unit)?.unit ?? "",
    qualityStatus: complete ? "valid" : "missing",
    timestamp: complete
      ? readings.reduce(
          (latest, reading) =>
            reading.timestamp > latest ? reading.timestamp : latest,
          readings[0].timestamp,
        )
      : null,
  };
}

export function getPlantSldData(plantId) {
  const plantMeters = electricityMeters.filter(
    (meter) => meter.plantId === plantId,
  );
  const incomerMeter = plantMeters.find(
    (meter) => /incoming supply/i.test(meter.feederName),
  ) ?? null;
  const feederMeters = plantMeters.filter(
    (meter) => meter.meterId !== incomerMeter?.meterId,
  );
  const incomingNode = incomerMeter
    ? createMeterNode(plantId, incomerMeter)
    : null;
  const busbar = {
    id: `${plantId}:illustrative-main-bus`,
    label: "Illustrative main busbar",
  };
  const feederNodes = feederMeters.map((meter) => ({
    ...createMeterNode(plantId, meter),
    parentId: busbar.id,
    parentName: busbar.label,
  }));
  if (incomingNode) {
    incomingNode.parentId = null;
    incomingNode.parentName = null;
  }
  const incomingPower = incomingNode?.measurements.activePower ?? {
    value: null,
    unit: "kW",
    qualityStatus: "missing",
    timestamp: null,
  };

  return {
    plantId,
    source: "illustrative_mock",
    snapshotTimestamp: DEMO_SNAPSHOT_TIMESTAMP,
    connectionStatus: "not_connected",
    shift: null,
    topologyStatus: "partial_illustrative",
    sanctionedLoadKw: null,
    loadThresholds: null,
    incomer: incomingNode,
    incomingPower,
    incomingApparentPower: null,
    incomingPowerFactor: incomingNode?.measurements.powerFactor ?? null,
    busbar,
    feeders: feederNodes,
    connections: incomingNode
      ? [
          { from: incomingNode.id, to: `${plantId}:illustrative-main-bus` },
          ...feederNodes.map((node) => ({
            from: `${plantId}:illustrative-main-bus`,
            to: node.id,
          })),
        ]
      : [],
    outgoingPower: aggregateReading(feederNodes, "activePower"),
    reconciliation: {
      measurementsSynchronized: false,
      multipliersConfigured: false,
      directionsConfigured: false,
    },
  };
}

export function getSldEquipmentHistory(plantId, meterId) {
  return electricityReadings
    .filter(
      (reading) =>
        reading.plantId === plantId &&
        reading.meterId === meterId &&
        reading.scope === "monthly" &&
        reading.parameter === "energyConsumption",
    )
    .sort((left, right) => left.timestamp.localeCompare(right.timestamp));
}
