function isFiniteReading(reading) {
  return Number.isFinite(reading?.value);
}

export function calculateLoadUtilization(
  activePowerKw,
  sanctionedLoadKw,
  thresholds = {},
) {
  if (
    !Number.isFinite(activePowerKw) ||
    activePowerKw < 0 ||
    !Number.isFinite(sanctionedLoadKw) ||
    sanctionedLoadKw <= 0
  ) {
    return {
      utilizationPercent: null,
      headroomKw: null,
      status: "unavailable",
    };
  }

  const utilizationPercent = (activePowerKw / sanctionedLoadKw) * 100;
  const warningPercent = thresholds.warningPercent;
  const criticalPercent = thresholds.criticalPercent;
  const thresholdsConfigured =
    Number.isFinite(warningPercent) &&
    Number.isFinite(criticalPercent) &&
    warningPercent >= 0 &&
    criticalPercent > warningPercent;

  return {
    utilizationPercent,
    headroomKw: sanctionedLoadKw - activePowerKw,
    status: !thresholdsConfigured
      ? "thresholds_unconfigured"
      : utilizationPercent >= criticalPercent
        ? "critical"
        : utilizationPercent >= warningPercent
          ? "warning"
          : "normal",
  };
}

export function calculateElectricalReconciliation({
  incomer,
  outgoing = [],
  measurementsSynchronized = false,
  multipliersConfigured = false,
  directionsConfigured = false,
}) {
  const readings = [incomer, ...outgoing];
  const timestamps = readings.map((reading) => reading?.timestamp);
  if (
    !incomer ||
    !outgoing.length ||
    readings.some(
      (reading) =>
        !isFiniteReading(reading) ||
        reading.qualityStatus !== "valid" ||
        reading.unit !== "kW",
    ) ||
    timestamps.some((timestamp) => !timestamp) ||
    new Set(timestamps).size !== 1 ||
    !measurementsSynchronized ||
    !multipliersConfigured ||
    !directionsConfigured
  ) {
    return {
      status: "insufficient_data",
      differenceKw: null,
      differencePercent: null,
    };
  }

  const outgoingTotalKw = outgoing.reduce(
    (total, reading) => total + reading.value,
    0,
  );
  const differenceKw = incomer.value - outgoingTotalKw;

  return {
    status: "measured_difference",
    differenceKw,
    differencePercent:
      incomer.value > 0 ? (differenceKw / incomer.value) * 100 : null,
  };
}

export function findSldSearchMatches(nodes, query) {
  const normalizedQuery = query.trim().toLocaleLowerCase();
  if (!normalizedQuery) {
    return [];
  }

  const matches = [];
  const visit = (node) => {
    const searchable = [
      node.meterId,
      node.feederId,
      node.feederName,
      node.name,
      node.equipmentName,
    ]
      .filter(Boolean)
      .join(" ")
      .toLocaleLowerCase();
    if (searchable.includes(normalizedQuery)) {
      matches.push(node.id);
    }
    node.children?.forEach(visit);
  };
  nodes.forEach(visit);
  return matches;
}

export function filterZeroLoadNodes(nodes, hideZeroLoad) {
  if (!hideZeroLoad) {
    return nodes;
  }

  return nodes
    .filter(
      (node) =>
        !(
          node.activePowerKw === 0 &&
          (node.activePowerStatus ?? node.qualityStatus) === "valid"
        ),
    )
    .map((node) => ({
      ...node,
      children: filterZeroLoadNodes(node.children ?? [], hideZeroLoad),
    }));
}
