export const initialBaselineRecords = [];
export const initialDemandConfigurations = [];

export const baselinePeriods = ["Daily", "Weekly", "Monthly"];
export const baselineUtilities = [
  "Electricity",
  "Water",
  "Compressed Air",
  "Gas",
  "Diesel / DG",
  "Production",
];

export function getApplicableBaseline({
  records,
  plant,
  utilityCategory,
  kpiName,
  applicablePeriod,
  engineeringUnit,
  effectiveDate,
  methodology = "Fixed baseline",
  area = "Plant-wide",
  equipment = null,
}) {
  if (!effectiveDate) {
    return null;
  }

  return (
    records
      .filter(
        (record) =>
          ["Approved", "Retired"].includes(record.status) &&
          record.plant === plant &&
          record.utilityCategory === utilityCategory &&
          record.kpiName === kpiName &&
          record.applicablePeriod === applicablePeriod &&
          record.engineeringUnit === engineeringUnit &&
          record.methodology === methodology &&
          (record.area || "Plant-wide") === area &&
          (record.equipment || null) === equipment &&
          record.effectiveStartDate <= effectiveDate &&
          (!record.effectiveEndDate || record.effectiveEndDate >= effectiveDate),
      )
      .sort((left, right) =>
        right.effectiveStartDate.localeCompare(left.effectiveStartDate) ||
        right.version - left.version,
      )[0] ?? null
  );
}

export function saveBaselineDraft(records, draft) {
  const existing = records.find((record) => record.baselineId === draft.baselineId);
  const now = new Date().toISOString();
  const record = {
    ...draft,
    status: "Draft",
    configuredBy: "Demo administrator",
    approvedBy: null,
    updatedAt: now,
  };

  if (existing) {
    if (existing.status !== "Draft") {
      throw new Error("Only draft baselines can be edited. Create a revision instead.");
    }
    return records.map((item) =>
      item.baselineId === existing.baselineId
        ? { ...existing, ...record, createdAt: existing.createdAt }
        : item,
    );
  }

  return [
    ...records,
    {
      ...record,
      baselineId: `BL-${Date.now()}-${records.length + 1}`,
      baselineSeriesId:
        draft.baselineSeriesId || `BLS-${Date.now()}-${records.length + 1}`,
      version: draft.version ?? 1,
      createdAt: now,
    },
  ];
}

export function createBaselineRevision(records, baseline) {
  const latestVersion = records
    .filter((record) => record.baselineSeriesId === baseline.baselineSeriesId)
    .reduce((latest, record) => Math.max(latest, record.version), 0);

  return saveBaselineDraft(records, {
    ...baseline,
    baselineId: undefined,
    version: latestVersion + 1,
    effectiveStartDate: new Date().toISOString().slice(0, 10),
    effectiveEndDate: "",
  });
}

export function approveBaselineDraft(records, baselineId) {
  const draft = records.find(
    (record) => record.baselineId === baselineId && record.status === "Draft",
  );
  if (!draft) {
    return records;
  }

  const now = new Date().toISOString();
  return records.map((record) => {
    if (
      record.baselineSeriesId === draft.baselineSeriesId &&
      record.status === "Approved"
    ) {
      return {
        ...record,
        status: "Retired",
        effectiveEndDate: draft.effectiveStartDate,
        updatedAt: now,
      };
    }

    return record.baselineId === baselineId
      ? {
          ...record,
          status: "Approved",
          approvedBy: "Demo approver (not authoritative)",
          updatedAt: now,
        }
      : record;
  });
}

export function getBaselines({ records, plant = "All", utility = "All" }) {
  return records.filter(
    (record) =>
      (plant === "All" || record.plant === plant) &&
      (utility === "All" || record.utilityCategory === utility),
  );
}

export function getApplicableDemandConfiguration(configurations, plant, date) {
  if (!date) return null;
  return (
    configurations
      .filter(
        (configuration) =>
          ["Approved", "Retired"].includes(configuration.status) &&
          configuration.plant === plant &&
          configuration.effectiveStartDate <= date &&
          (!configuration.effectiveEndDate ||
            configuration.effectiveEndDate >= date),
      )
      .sort((left, right) =>
        right.effectiveStartDate.localeCompare(left.effectiveStartDate) ||
        right.version - left.version,
      )[0] ?? null
  );
}

export function saveDemandConfigurationDraft(configurations, draft) {
  const now = new Date().toISOString();
  const record = {
    ...draft,
    status: "Draft",
    configuredBy: "Demo administrator",
    approvedBy: null,
    updatedAt: now,
  };
  const existing = configurations.find(
    (configuration) => configuration.configurationId === draft.configurationId,
  );

  if (existing) {
    if (existing.status !== "Draft") {
      throw new Error("Only draft demand configurations can be edited.");
    }
    return configurations.map((configuration) =>
      configuration.configurationId === existing.configurationId
        ? { ...existing, ...record, createdAt: existing.createdAt }
        : configuration,
    );
  }

  return [
    ...configurations,
    {
      ...record,
      configurationId: `CD-${Date.now()}-${configurations.length + 1}`,
      version:
        Math.max(
          0,
          ...configurations
            .filter((configuration) => configuration.plant === record.plant)
            .map((configuration) => configuration.version),
        ) + 1,
      createdAt: now,
    },
  ];
}

export function approveDemandConfigurationDraft(configurations, configurationId) {
  const draft = configurations.find(
    (configuration) =>
      configuration.configurationId === configurationId &&
      configuration.status === "Draft",
  );
  if (!draft) return configurations;

  const now = new Date().toISOString();
  return configurations.map((configuration) => {
    if (
      configuration.plant === draft.plant &&
      configuration.status === "Approved" &&
      configuration.effectiveStartDate <= draft.effectiveStartDate
    ) {
      return {
        ...configuration,
        status: "Retired",
        effectiveEndDate: draft.effectiveStartDate,
        updatedAt: now,
      };
    }

    return configuration.configurationId === configurationId
      ? {
          ...configuration,
          status: "Approved",
          approvedBy: "Demo approver (not authoritative)",
          updatedAt: now,
        }
      : configuration;
  });
}
