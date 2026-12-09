import { calculateDemandUtilization } from "./energyIntelligence.js";

const DISPLAY_TIME_ZONE = "Asia/Kolkata";

export const demandCategories = [
  { id: "underutilized", label: "Under-utilized", color: "#3978c5" },
  { id: "normal", label: "Normal", color: "#2f9b70" },
  { id: "high", label: "High demand", color: "#d9912b" },
  { id: "exceeded", label: "Contract demand exceeded", color: "#c94b46" },
];

export const demandQualityColor = "#9a7a48";

export function getLocalDateKey(timestamp) {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return null;

  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const values = Object.fromEntries(
    parts.filter((part) => part.type !== "literal").map(({ type, value }) => [type, value]),
  );
  return `${values.year}-${values.month}-${values.day}`;
}

export function getDemandCategory(demandKva, contractDemandKva, qualityStatus = "valid") {
  if (qualityStatus !== "valid") return qualityStatus;
  if (typeof demandKva !== "number" || !Number.isFinite(demandKva)) {
    return "unavailable";
  }
  if (
    typeof contractDemandKva !== "number" ||
    !Number.isFinite(contractDemandKva) ||
    contractDemandKva <= 0
  ) {
    return "unconfigured";
  }

  const { utilization } = calculateDemandUtilization(demandKva, contractDemandKva);
  if (utilization < 30) return "underutilized";
  if (utilization < 80) return "normal";
  if (utilization <= 100) return "high";
  return "exceeded";
}

export function getDemandCategoryColor(category) {
  return demandCategories.find((item) => item.id === category)?.color ?? "#6684a5";
}

function isValidDemandReading(reading) {
  return (
    reading?.qualityStatus === "valid" &&
    typeof reading.value === "number" &&
    Number.isFinite(reading.value)
  );
}

export function summarizeDemand(readings, contractDemandKva, todayDateKey) {
  const ordered = [...readings].sort((left, right) =>
    left.timestamp.localeCompare(right.timestamp),
  );
  const latestReading = ordered.at(-1) ?? null;
  const validReadings = ordered.filter(isValidDemandReading);
  const todayReadings = validReadings.filter(
    (reading) => getLocalDateKey(reading.timestamp) === todayDateKey,
  );
  const todayPeakReading =
    todayReadings.reduce(
      (peak, reading) => (!peak || reading.value > peak.value ? reading : peak),
      null,
    );
  const latestComparison =
    latestReading && isValidDemandReading(latestReading)
      ? calculateDemandUtilization(latestReading.value, contractDemandKva)
      : { utilization: null, headroom: null };
  const peakComparison = todayPeakReading
    ? calculateDemandUtilization(todayPeakReading.value, contractDemandKva)
    : { utilization: null, headroom: null };
  const hasContract =
    typeof contractDemandKva === "number" &&
    Number.isFinite(contractDemandKva) &&
    contractDemandKva > 0;

  return {
    latestReading,
    latestUtilization: latestComparison.utilization,
    latestHeadroom: latestComparison.headroom,
    todayPeakReading,
    todayPeakUtilization: peakComparison.utilization,
    todayPeakHeadroom: peakComparison.headroom,
    intervalsAboveContract: hasContract
      ? validReadings.filter((reading) => reading.value > contractDemandKva).length
      : null,
    validIntervalCount: validReadings.length,
    staleIntervalCount: ordered.filter(
      (reading) => reading.qualityStatus === "stale",
    ).length,
    missingIntervalCount: ordered.filter(
      (reading) =>
        reading.qualityStatus === "missing" ||
        (reading.qualityStatus === "valid" && !Number.isFinite(reading.value)),
    ).length,
    invalidIntervalCount: ordered.filter(
      (reading) => reading.qualityStatus === "invalid",
    ).length,
    offlineIntervalCount: ordered.filter(
      (reading) => reading.qualityStatus === "offline",
    ).length,
  };
}
