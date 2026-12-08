import { getAirConsumptionReadings } from "./compressedAirData.js";
import {
  DEMO_SNAPSHOT_TIMESTAMP,
  getConsumptionReadings as getElectricityConsumptionReadings,
} from "./electricityData.js";
import {
  getGasConfiguration,
  getGasConsumptionReadings,
} from "./gasData.js";
import { getWaterConsumptionReadings } from "./waterData.js";

export const historicalConsumptionRanges = [
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "6m", label: "Last 6 months" },
  { value: "12m", label: "Last 12 months" },
];

const utilityDefinitions = {
  Electricity: {
    unit: "kWh",
    parameter: "energyConsumption",
    getReadings: getElectricityConsumptionReadings,
  },
  Water: {
    unit: "KL",
    parameter: "totalVolume",
    getReadings: getWaterConsumptionReadings,
  },
  "Compressed air": {
    unit: "Nm³",
    parameter: "airDelivery",
    getReadings: getAirConsumptionReadings,
  },
  Gas: {
    parameter: "gasConsumption",
    getReadings: getGasConsumptionReadings,
  },
  Diesel: {
    unit: "L",
    parameter: "dieselConsumption",
    getReadings: () => [],
  },
};

const usableQualityStatuses = new Set(["valid", "stale"]);

function getUtilityUnit(utility, plantId) {
  if (utility === "Gas") {
    return getGasConfiguration(plantId)?.consumptionUnit ?? "";
  }
  return utilityDefinitions[utility]?.unit ?? "";
}

function aggregateReadings(readings, period, parameter, unit) {
  const grouped = new Map();

  readings
    .filter(
      (reading) =>
        reading.scope === period &&
        reading.parameter === parameter &&
        (period !== "monthly" || reading.comparisonWindow !== "previous"),
    )
    .forEach((reading) => {
      const key =
        period === "monthly"
          ? reading.timestamp.slice(0, 7)
          : reading.timestamp.slice(0, 10);
      const group = grouped.get(key) ?? {
        key,
        value: 0,
        hasValue: false,
        staleCount: 0,
        unavailableCount: 0,
        status: "completed",
        unit: reading.unit || unit,
      };

      if (usableQualityStatuses.has(reading.qualityStatus) && Number.isFinite(reading.value)) {
        group.value += reading.value;
        group.hasValue = true;
      } else {
        group.unavailableCount += 1;
      }
      if (reading.qualityStatus === "stale") {
        group.staleCount += 1;
      }
      grouped.set(key, group);
    });

  return [...grouped.values()]
    .sort((left, right) => left.key.localeCompare(right.key))
    .map((group) => ({
      period: group.key,
      consumption: group.hasValue ? group.value : null,
      unit: group.unit || unit,
      status: group.status,
      qualityStatus: group.staleCount
        ? "stale"
        : group.unavailableCount
          ? group.hasValue
            ? "partial"
            : "unavailable"
          : "valid",
      staleCount: group.staleCount,
      unavailableCount: group.unavailableCount,
    }));
}

function getSnapshotMonth() {
  const snapshot = new Date(DEMO_SNAPSHOT_TIMESTAMP);
  return `${snapshot.getUTCFullYear()}-${String(snapshot.getUTCMonth() + 1).padStart(2, "0")}`;
}

function withMonthlyReportingStatus(data) {
  const currentMonth = getSnapshotMonth();
  return data.map((item) => ({
    ...item,
    status: item.period === currentMonth ? "month_to_date" : "completed",
  }));
}

function sumReportedRange(data) {
  const reported = data.filter((item) => Number.isFinite(item.consumption));
  if (!reported.length) {
    return { value: null, unavailablePeriods: data.length };
  }
  return {
    value: reported.reduce((total, item) => total + item.consumption, 0),
    unavailablePeriods: data.length - reported.length,
  };
}

function getComparisonSummary({ data, rangeData, comparison, unit, range }) {
  const monthToDate = data.find((item) => item.status === "month_to_date");
  const selectedRange = sumReportedRange(rangeData);
  if (comparison && Number.isFinite(comparison.previousConsumption)) {
    const currentConsumption = comparison.currentConsumption;
    const previousConsumption = comparison.previousConsumption;
    const percentChange =
      Number.isFinite(currentConsumption) && previousConsumption > 0
        ? ((currentConsumption - previousConsumption) / previousConsumption) * 100
        : null;

    return {
      currentConsumption: comparison.monthToDateConsumption ?? monthToDate?.consumption ?? null,
      selectedRangeConsumption: currentConsumption,
      unavailablePeriods: selectedRange.unavailablePeriods,
      previousConsumption,
      percentChange,
      unit: comparison.unit || unit,
      currentPeriod: comparison.currentPeriod,
      previousPeriod: comparison.previousPeriod,
      status: percentChange === null ? "unavailable" : "available",
    };
  }

  return {
    currentConsumption: monthToDate?.consumption ?? null,
    selectedRangeConsumption: selectedRange.value,
    unavailablePeriods: selectedRange.unavailablePeriods,
    previousConsumption: null,
    percentChange: null,
    unit,
    currentPeriod: range,
    previousPeriod: "Previous month · equivalent elapsed days",
    status: "comparison_unavailable",
  };
}

export function getHistoricalConsumptionData({
  plantId,
  utility,
  range = "12m",
  comparison = null,
}) {
  const definition = utilityDefinitions[utility];
  if (!definition) {
    throw new Error(`Unsupported utility: ${utility}`);
  }

  const unit = getUtilityUnit(utility, plantId);
  const monthlyReadings = definition.getReadings(plantId, "Month");
  const weeklyReadings = definition.getReadings(plantId, "Week");
  const monthlyData = withMonthlyReportingStatus(
    aggregateReadings(monthlyReadings, "monthly", definition.parameter, unit),
  );
  const dailyData = aggregateReadings(
    weeklyReadings,
    "daily",
    definition.parameter,
    unit,
  );
  const snapshotDate = DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10);
  const reportingDailyData = dailyData.map((item) => ({
    ...item,
    status: item.period === snapshotDate ? "day_to_date" : item.status,
  }));

  let data;
  let period;
  let coverageStatus;
  if (range === "7d") {
    data = reportingDailyData.slice(-7);
    period = "daily";
    coverageStatus = data.length ? "available" : "unavailable";
  } else if (range === "30d") {
    data = [];
    period = "daily";
    coverageStatus = "unavailable";
  } else {
    const months = range === "6m" ? 6 : 12;
    data = monthlyData.slice(-months);
    period = "monthly";
    coverageStatus = data.length ? "available" : "unavailable";
  }

  const hasMonthlyCoverage = monthlyData.length > 0;
  const comparisonSummary = getComparisonSummary({
    data: monthlyData,
    rangeData: data,
    comparison,
    unit,
    range,
  });

  return {
    utility: utility.toLowerCase().replaceAll(" ", "_"),
    unit,
    period,
    range,
    data,
    comparison: comparisonSummary,
    rangeLabel:
      historicalConsumptionRanges.find((option) => option.value === range)?.label ?? range,
    coverageStatus,
    source: "illustrative_demo",
    monthlyCoverageStatus: hasMonthlyCoverage ? "available" : "unavailable",
    unavailableReason:
      range === "30d"
        ? dailyData.length
          ? "The illustrative source contains only 7 daily readings; 30-day history is unavailable."
          : "No illustrative readings are available for this utility."
        : null,
  };
}

export function normalizeHistoricalConsumptionResponse(response, range = "12m") {
  if (!response || !Array.isArray(response.data)) {
    throw new Error("Historical consumption response must include a data array.");
  }

  const data = response.data.map((item) => ({
    period: item.month ?? item.date ?? item.period,
    consumption: Number.isFinite(item.consumption) ? item.consumption : null,
    unit: response.unit ?? item.unit ?? "",
    status: item.status ?? "unavailable",
    qualityStatus: item.quality_status ?? item.qualityStatus ?? "unknown",
    staleCount: 0,
    unavailableCount: 0,
  }));
  const comparison = response.comparison ?? null;

  return {
    utility: response.utility,
    unit: response.unit ?? "",
    period: response.period ?? "monthly",
    range,
    data,
    comparison: getComparisonSummary({
      data,
      rangeData: data,
      comparison,
      unit: response.unit ?? "",
      range,
    }),
    rangeLabel:
      historicalConsumptionRanges.find((option) => option.value === range)?.label ?? range,
    coverageStatus: data.length ? "available" : "unavailable",
    source: "api",
    monthlyCoverageStatus: data.length ? "available" : "unavailable",
    unavailableReason: null,
  };
}
