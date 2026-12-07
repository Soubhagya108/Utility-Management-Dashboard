export function isValidNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

export function calculateBaselineComparison(
  actual,
  baseline,
  favourableDirection = "lower",
  thresholds = {},
) {
  const actualAvailable = isValidNumber(actual);
  const baselineConfigured = baseline !== null && baseline !== undefined;
  const baselineAvailable = isValidNumber(baseline);
  const comparisonAvailable =
    actualAvailable && baselineAvailable && baseline > 0;
  const absoluteVariance = comparisonAvailable ? actual - baseline : null;
  const percentageVariance = comparisonAvailable
    ? (absoluteVariance / baseline) * 100
    : null;
  const targetUtilization =
    comparisonAvailable && baseline > 0 ? (actual / baseline) * 100 : null;
  const remainingAllowance =
    comparisonAvailable && favourableDirection === "lower"
      ? baseline - actual
      : null;
  const direction = !comparisonAvailable
    ? "Not calculable"
    : absoluteVariance === 0
      ? "At target"
      : (absoluteVariance < 0) === (favourableDirection === "lower")
        ? "Favourable"
        : "Unfavourable";

  return {
    actual,
    baseline,
    absoluteVariance,
    percentageVariance,
    targetUtilization,
    remainingAllowance,
    status: !actualAvailable
      ? "Actual unavailable"
      : !baselineAvailable
        ? baselineConfigured
          ? "Baseline invalid"
          : "Baseline not configured"
        : baseline <= 0
          ? baseline === 0
            ? "Baseline invalid (zero)"
            : "Baseline invalid"
          : direction,
    direction,
    thresholdStatus: getThresholdStatus(actual, thresholds, favourableDirection),
    favourableDirection,
  };
}

export function getThresholdStatus(actual, thresholds = {}, favourableDirection = "lower") {
  if (!isValidNumber(actual)) {
    return "Actual unavailable";
  }

  const { normalMin, normalMax, warning, critical } = thresholds;
  const hasThresholds = [normalMin, normalMax, warning, critical].some(isValidNumber);
  if (!hasThresholds) {
    return "Thresholds not configured";
  }

  if (favourableDirection === "lower") {
    if (isValidNumber(critical) && actual >= critical) return "Critical";
    if (isValidNumber(warning) && actual >= warning) return "Warning";
  } else {
    if (isValidNumber(critical) && actual <= critical) return "Critical";
    if (isValidNumber(warning) && actual <= warning) return "Warning";
  }

  if (
    (isValidNumber(normalMin) && actual < normalMin) ||
    (isValidNumber(normalMax) && actual > normalMax)
  ) {
    return "Warning";
  }

  return "Normal";
}

export function calculateDemandUtilization(maximumDemandKva, contractDemandKva) {
  if (
    !isValidNumber(maximumDemandKva) ||
    !isValidNumber(contractDemandKva) ||
    contractDemandKva <= 0
  ) {
    return { utilization: null, headroom: null };
  }

  return {
    utilization: (maximumDemandKva / contractDemandKva) * 100,
    headroom: contractDemandKva - maximumDemandKva,
  };
}

export function calculateEnergyIntensity(consumption, production) {
  if (!isValidNumber(consumption) || !isValidNumber(production) || production <= 0) {
    return null;
  }
  return consumption / production;
}

export function sumValidPeriodReadings(readings, reportingPeriod, parameter) {
  const expectedScope = {
    Today: "hourly",
    Week: "daily",
    Month: "monthly",
  }[reportingPeriod];
  const scopedReadings = readings.filter(
    (reading) =>
      reading.scope === expectedScope &&
      (!parameter || reading.parameter === parameter),
  );

  let periodReadings = scopedReadings;
  if (reportingPeriod === "Month" && scopedReadings.length) {
    const newest = scopedReadings.reduce((latest, reading) =>
      reading.timestamp > latest.timestamp ? reading : latest,
    );
    const newestMonth = newest.timestamp.slice(0, 7);
    periodReadings = scopedReadings.filter(
      (reading) => reading.timestamp.slice(0, 7) === newestMonth,
    );
  }

  return summarizeReadings(periodReadings, "sum");
}

export function averageValidReadings(readings) {
  return summarizeReadings(readings, "average");
}

function summarizeReadings(readings, aggregation) {
  const validReadings = readings.filter(
    (reading) =>
      reading.qualityStatus === "valid" && isValidNumber(reading.value),
  );
  const latestPeriodReading = readings.reduce(
    (latest, reading) =>
      !latest || reading.timestamp > latest.timestamp ? reading : latest,
    null,
  );
  const staleCount = readings.filter(
    (reading) => reading.qualityStatus === "stale",
  ).length;
  const validTotal = validReadings.reduce(
    (total, reading) => total + reading.value,
    0,
  );

  return {
    value:
      validReadings.length === 0
        ? null
        : aggregation === "average"
          ? validTotal / validReadings.length
          : validTotal,
    effectiveDate: latestPeriodReading?.timestamp.slice(0, 10) ?? null,
    qualityStatus: staleCount ? "stale" : validReadings.length ? "valid" : "unavailable",
    staleCount,
  };
}

export function baselinePeriodForReportingPeriod(reportingPeriod) {
  return {
    Today: "Daily",
    Week: "Weekly",
    Month: "Monthly",
  }[reportingPeriod] ?? null;
}
