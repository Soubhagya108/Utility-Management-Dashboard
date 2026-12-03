export const baselineRecords = [
  {
    baselineId: "BL-DRAFT-EL-001",
    kpiName: "Electricity consumption",
    utilityCategory: "Electricity",
    plant: "Chakan",
    area: "Plant-wide",
    equipment: null,
    baselineValue: null,
    engineeringUnit: "kWh",
    applicablePeriod: "Monthly",
    effectiveStartDate: "2026-12-01",
    effectiveEndDate: null,
    methodology: "Fixed baseline",
    productionNormalizationFactor: null,
    status: "Draft",
    configuredBy: "Demo administrator",
    approvedBy: null,
    createdAt: "2026-12-01T09:00:00.000Z",
    updatedAt: "2026-12-01T09:00:00.000Z",
    version: 1,
  },
];

export function getBaselines({ plant = "All", utility = "All" } = {}) {
  return baselineRecords.filter(
    (record) =>
      (plant === "All" || record.plant === plant) &&
      (utility === "All" || record.utilityCategory === utility),
  );
}
