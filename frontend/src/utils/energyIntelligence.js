export function isValidNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

export function calculateBaselineComparison(actual, baseline, favourableDirection = "lower") {
  if (!isValidNumber(actual) || !isValidNumber(baseline) || baseline === 0) {
    return {
      actual,
      baseline,
      absoluteVariance: null,
      percentageVariance: null,
      status: "Unavailable",
      direction: "Not calculable",
      favourableDirection,
    };
  }

  const absoluteVariance = actual - baseline;
  const percentageVariance = (absoluteVariance / baseline) * 100;
  const isFavourable =
    favourableDirection === "lower"
      ? absoluteVariance <= 0
      : absoluteVariance >= 0;

  return {
    actual,
    baseline,
    absoluteVariance,
    percentageVariance,
    status: isFavourable ? "Within baseline" : "Above baseline",
    direction: absoluteVariance < 0 ? "Favourable" : absoluteVariance > 0 ? "Unfavourable" : "At baseline",
    favourableDirection,
  };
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
