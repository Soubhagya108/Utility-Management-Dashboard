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
  const baselineAvailable = isValidNumber(baseline);
  const comparisonAvailable = actualAvailable && baselineAvailable && baseline !== 0;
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
        ? "Baseline not configured"
        : baseline === 0
          ? "Baseline invalid (zero)"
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

  if (!scopedReadings.length) {
    return { value: null, effectiveDate: null };
  }

  let periodReadings = scopedReadings;
  if (reportingPeriod === "Month") {
    const newest = scopedReadings.reduce((latest, reading) =>
      reading.timestamp > latest.timestamp ? reading : latest,
    );
    const newestMonth = newest.timestamp.slice(0, 7);
    periodReadings = scopedReadings.filter(
      (reading) => reading.timestamp.slice(0, 7) === newestMonth,
    );
  }

  const validReadings = periodReadings.filter(
    (reading) =>
      reading.qualityStatus === "valid" && isValidNumber(reading.value),
  );
  const latestPeriodDate = periodReadings.reduce(
    (latest, reading) => reading.timestamp > latest ? reading.timestamp : latest,
    periodReadings[0].timestamp,
  );

  return {
    value: validReadings.length
      ? validReadings.reduce((total, reading) => total + reading.value, 0)
      : null,
    effectiveDate: latestPeriodDate.slice(0, 10),
  };
}

export function baselinePeriodForReportingPeriod(reportingPeriod) {
  return {
    Today: "Daily",
    Week: "Weekly",
    Month: "Monthly",
  }[reportingPeriod] ?? null;
}
