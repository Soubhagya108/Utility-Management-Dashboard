/**
 * SYNTHETIC / DEMO ELECTRICITY FLOW DATASET
 *
 * All plant IDs, meter IDs, feeder hierarchies, department names, and energy/power
 * values in this module are strictly illustrative DEMO data for UI development and
 * automated testing. Never treat them as confirmed plant infrastructure or live telemetry.
 */

export const ELECTRICITY_FLOW_DEMO_TIMESTAMP = "2026-12-16T05:30:00.000Z";
export const ELECTRICITY_FLOW_TIMEZONE = "Asia/Kolkata";

export const FLOW_LEVEL_ORDER = [
  "source",
  "incomer",
  "feeder",
  "department",
  "equipment",
];

export const FLOW_LEVEL_LABELS = {
  source: "Incoming Power Sources",
  incomer: "Transformers / Main Incomers",
  feeder: "Main Feeders / Substations",
  department: "Departments / Production Areas",
  equipment: "Production Lines / Equipment",
  unallocated: "Unmetered / Unallocated",
};

export const FLOW_PERIOD_OPTIONS = [
  "Today",
  "Yesterday",
  "This Week",
  "This Month",
  "Custom Date Range",
];

export const FLOW_MEASUREMENT_OPTIONS = [
  { value: "kWh", label: "Energy Consumption (kWh)", shortLabel: "Energy (kWh)" },
  { value: "kW", label: "Power Distribution (kW)", shortLabel: "Power (kW)" },
];

const DEMO_DATES_DESC = Array.from({ length: 31 }, (_, offset) => {
  const base = new Date("2026-12-16T00:00:00Z");
  base.setUTCDate(base.getUTCDate() - offset);
  const year = base.getUTCFullYear();
  const month = String(base.getUTCMonth() + 1).padStart(2, "0");
  const day = String(base.getUTCDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
});

/**
 * Configurable hierarchy definitions (DEMO / SYNTHETIC).
 * Separating structure from readings allows any future confirmed meter registry
 * to populate the exact same node schema.
 */
const PLANT_FLOW_CONFIGS = {
  Chakan: {
    plantId: "Chakan",
    isDemo: true,
    label: "DEMO Plant A (Illustrative)",
    reconciliationToleranceKwh: 0.5,
    reconciliationToleranceKw: 0.25,
    nodes: [
      // Level 0: Incoming Power Sources
      {
        id: "src-grid",
        name: "Utility Grid 33kV (Demo)",
        level: "source",
        parentId: null,
        meterId: "DEMO-MTR-GRID-01",
        category: "source_grid",
      },
      {
        id: "src-solar",
        name: "Captive Solar PV (Demo)",
        level: "source",
        parentId: null,
        meterId: "DEMO-MTR-SOLAR-01",
        category: "source_renewable",
      },
      // Level 1: Transformers / Main Incomers
      {
        id: "inc-tr1",
        name: "Transformer TR-1 (Main)",
        level: "incomer",
        parentIds: [
          { sourceId: "src-grid", share: 1 },
        ],
        meterId: "DEMO-MTR-INC-TR1",
        category: "incomer",
      },
      {
        id: "inc-tr2",
        name: "Transformer TR-2 (Aux & Solar)",
        level: "incomer",
        parentIds: [
          { sourceId: "src-grid", share: 0.78 },
          { sourceId: "src-solar", share: 1 },
        ],
        meterId: "DEMO-MTR-INC-TR2",
        category: "incomer",
      },
      // Level 2: Main Feeders / Substations
      {
        id: "fdr-prod",
        name: "Main Feeder A · Production PCC",
        level: "feeder",
        parentId: "inc-tr1",
        meterId: "DEMO-MTR-FDR-A",
        category: "feeder",
      },
      {
        id: "fdr-paint",
        name: "Main Feeder B · Paint & Finishing",
        level: "feeder",
        parentId: "inc-tr1",
        meterId: "DEMO-MTR-FDR-B",
        category: "feeder",
      },
      {
        id: "fdr-util",
        name: "Main Feeder C · Utility Substation",
        level: "feeder",
        parentId: "inc-tr2",
        meterId: "DEMO-MTR-FDR-C",
        category: "feeder",
      },
      // Level 3: Departments / Production Areas
      {
        id: "dept-production",
        name: "Production",
        level: "department",
        parentId: "fdr-prod",
        meterId: "DEMO-MTR-DEPT-PROD",
        category: "department",
      },
      {
        id: "dept-paint",
        name: "Paint Shop",
        level: "department",
        parentId: "fdr-paint",
        meterId: "DEMO-MTR-DEPT-PAINT",
        category: "department",
      },
      {
        id: "dept-utilities",
        name: "Utilities",
        level: "department",
        parentId: "fdr-util",
        meterId: "DEMO-MTR-DEPT-UTIL",
        category: "department",
      },
      {
        id: "dept-compressor",
        name: "Compressor Room",
        level: "department",
        parentId: "fdr-util",
        meterId: "DEMO-MTR-DEPT-COMP",
        category: "department",
      },
      {
        id: "dept-hvac",
        name: "HVAC",
        level: "department",
        parentId: "fdr-util",
        meterId: "DEMO-MTR-DEPT-HVAC",
        category: "department",
      },
      {
        id: "dept-lighting",
        name: "Lighting",
        level: "department",
        parentId: "fdr-prod",
        meterId: "DEMO-MTR-DEPT-LIGHT",
        category: "department",
      },
      {
        id: "dept-other",
        name: "Other Loads",
        level: "department",
        parentId: "fdr-paint",
        meterId: "DEMO-MTR-DEPT-OTHER",
        category: "department",
      },
      // Level 4: Production Lines / Equipment
      {
        id: "eq-press-1",
        name: "Press Line 01 (Demo)",
        level: "equipment",
        parentId: "dept-production",
        meterId: "DEMO-MTR-EQ-P1",
        category: "equipment",
      },
      {
        id: "eq-weld-2",
        name: "Body Weld Line 02 (Demo)",
        level: "equipment",
        parentId: "dept-production",
        meterId: "DEMO-MTR-EQ-W2",
        category: "equipment",
      },
      {
        id: "eq-booth-1",
        name: "Paint Booth & Oven 01 (Demo)",
        level: "equipment",
        parentId: "dept-paint",
        meterId: "DEMO-MTR-EQ-PB1",
        category: "equipment",
      },
      {
        id: "eq-comp-1",
        name: "Air Compressor Unit A (Demo)",
        level: "equipment",
        parentId: "dept-compressor",
        meterId: "DEMO-MTR-EQ-CA1",
        category: "equipment",
      },
      {
        id: "eq-comp-2",
        name: "Air Compressor Unit B (Demo)",
        level: "equipment",
        parentId: "dept-compressor",
        meterId: "DEMO-MTR-EQ-CA2",
        category: "equipment",
      },
      {
        id: "eq-chiller-1",
        name: "Chiller Plant 01 (Demo)",
        level: "equipment",
        parentId: "dept-hvac",
        meterId: "DEMO-MTR-EQ-CH1",
        category: "equipment",
      },
    ],
    // Base daily kWh and synchronized kW per node (explicitly synthetic)
    baseValues: {
      "src-grid": { kWh: 10800, kW: 450, qualityStatus: "valid" },
      "src-solar": { kWh: 1800, kW: 110, qualityStatus: "valid" },
      "inc-tr1": { kWh: 7850, kW: 325, qualityStatus: "valid" },
      "inc-tr2": { kWh: 4750, kW: 235, qualityStatus: "valid" },
      "fdr-prod": { kWh: 4920, kW: 204, qualityStatus: "valid" },
      "fdr-paint": { kWh: 2740, kW: 113, qualityStatus: "valid" },
      "fdr-util": { kWh: 4580, kW: 226, qualityStatus: "valid" },
      "dept-production": { kWh: 4280, kW: 178, qualityStatus: "valid" },
      "dept-lighting": { kWh: 520, kW: 21, qualityStatus: "valid" },
      "dept-paint": { kWh: 2260, kW: 94, qualityStatus: "valid" },
      "dept-other": { kWh: 410, kW: 16, qualityStatus: "valid" },
      "dept-compressor": { kWh: 1920, kW: 96, qualityStatus: "valid" },
      "dept-hvac": { kWh: 1580, kW: 78, qualityStatus: "valid" },
      "dept-utilities": { kWh: 940, kW: 46, qualityStatus: "valid" },
      "eq-press-1": { kWh: 2410, kW: 102, qualityStatus: "valid" },
      "eq-weld-2": { kWh: 1680, kW: 69, qualityStatus: "valid" },
      "eq-booth-1": { kWh: 2090, kW: 87, qualityStatus: "valid" },
      "eq-comp-1": { kWh: 1140, kW: 57, qualityStatus: "valid" },
      "eq-comp-2": { kWh: 720, kW: 36, qualityStatus: "valid" },
      "eq-chiller-1": { kWh: 1460, kW: 72, qualityStatus: "valid" },
    },
  },
  Vithalapur: {
    plantId: "Vithalapur",
    isDemo: true,
    label: "DEMO Plant B (With Stale & Missing Sensors)",
    reconciliationToleranceKwh: 0.5,
    reconciliationToleranceKw: 0.25,
    nodes: [
      {
        id: "v-src-grid",
        name: "Utility Grid 33kV (Demo)",
        level: "source",
        parentId: null,
        meterId: "DEMO-VIT-GRID-01",
        category: "source_grid",
      },
      {
        id: "v-inc-tr1",
        name: "Main Transformer TR-1",
        level: "incomer",
        parentId: "v-src-grid",
        meterId: "DEMO-VIT-TR1",
        category: "incomer",
      },
      {
        id: "v-fdr-a",
        name: "Substation Feeder A",
        level: "feeder",
        parentId: "v-inc-tr1",
        meterId: "DEMO-VIT-FDR-A",
        category: "feeder",
      },
      {
        id: "v-fdr-b",
        name: "Substation Feeder B",
        level: "feeder",
        parentId: "v-inc-tr1",
        meterId: "DEMO-VIT-FDR-B",
        category: "feeder",
      },
      {
        id: "v-dept-prod",
        name: "Production",
        level: "department",
        parentId: "v-fdr-a",
        meterId: "DEMO-VIT-PROD",
        category: "department",
      },
      {
        id: "v-dept-comp",
        name: "Compressor Room",
        level: "department",
        parentId: "v-fdr-b",
        meterId: "DEMO-VIT-COMP",
        category: "department",
      },
      {
        id: "v-dept-hvac",
        name: "HVAC",
        level: "department",
        parentId: "v-fdr-b",
        meterId: "DEMO-VIT-HVAC",
        category: "department",
      },
      {
        id: "v-dept-light",
        name: "Lighting",
        level: "department",
        parentId: "v-fdr-a",
        meterId: "DEMO-VIT-LIGHT",
        category: "department",
      },
    ],
    baseValues: {
      "v-src-grid": { kWh: 14200, kW: 610, qualityStatus: "valid" },
      "v-inc-tr1": { kWh: 14200, kW: 610, qualityStatus: "valid" },
      "v-fdr-a": { kWh: 8100, kW: 348, qualityStatus: "valid" },
      "v-fdr-b": { kWh: 5520, kW: 237, qualityStatus: "valid" },
      "v-dept-prod": { kWh: 7150, kW: 308, qualityStatus: "valid" },
      "v-dept-comp": { kWh: 3480, kW: 149, qualityStatus: "valid" },
      "v-dept-hvac": { kWh: 1620, kW: 70, qualityStatus: "stale" },
      "v-dept-light": { kWh: null, kW: null, qualityStatus: "missing" },
    },
  },
  Pune: {
    plantId: "Pune",
    isDemo: true,
    label: "DEMO Plant C (Compact Assembly)",
    reconciliationToleranceKwh: 0.5,
    reconciliationToleranceKw: 0.25,
    nodes: [
      {
        id: "p-src-grid",
        name: "Utility Grid 11kV (Demo)",
        level: "source",
        parentId: null,
        meterId: "DEMO-PUN-GRID-01",
        category: "source_grid",
      },
      {
        id: "p-inc-1",
        name: "Main Incomer Panel",
        level: "incomer",
        parentId: "p-src-grid",
        meterId: "DEMO-PUN-INC-01",
        category: "incomer",
      },
      {
        id: "p-fdr-main",
        name: "Main Distribution Feeder",
        level: "feeder",
        parentId: "p-inc-1",
        meterId: "DEMO-PUN-FDR-01",
        category: "feeder",
      },
      {
        id: "p-dept-prod",
        name: "Production",
        level: "department",
        parentId: "p-fdr-main",
        meterId: "DEMO-PUN-PROD",
        category: "department",
      },
      {
        id: "p-dept-util",
        name: "Utilities",
        level: "department",
        parentId: "p-fdr-main",
        meterId: "DEMO-PUN-UTIL",
        category: "department",
      },
      {
        id: "p-dept-hvac",
        name: "HVAC",
        level: "department",
        parentId: "p-fdr-main",
        meterId: "DEMO-PUN-HVAC",
        category: "department",
      },
      {
        id: "p-dept-other",
        name: "Other Loads",
        level: "department",
        parentId: "p-fdr-main",
        meterId: "DEMO-PUN-OTHER",
        category: "department",
      },
    ],
    baseValues: {
      "p-src-grid": { kWh: 8400, kW: 355, qualityStatus: "valid" },
      "p-inc-1": { kWh: 8400, kW: 355, qualityStatus: "valid" },
      "p-fdr-main": { kWh: 8080, kW: 341, qualityStatus: "valid" },
      "p-dept-prod": { kWh: 4650, kW: 196, qualityStatus: "valid" },
      "p-dept-util": { kWh: 1510, kW: 64, qualityStatus: "valid" },
      "p-dept-hvac": { kWh: 1180, kW: 50, qualityStatus: "valid" },
      "p-dept-other": { kWh: 490, kW: 21, qualityStatus: "valid" },
    },
  },
};

function roundValue(value, digits = 1) {
  return Number(value.toFixed(digits));
}

function resolveDateRange(period, customRange = {}) {
  const today = DEMO_DATES_DESC[0];
  const yesterday = DEMO_DATES_DESC[1];

  if (period === "Today") {
    return { startDate: today, endDate: today, dates: [today] };
  }
  if (period === "Yesterday") {
    return { startDate: yesterday, endDate: yesterday, dates: [yesterday] };
  }
  if (period === "This Week") {
    const dates = DEMO_DATES_DESC.slice(0, 7);
    return { startDate: dates[dates.length - 1], endDate: dates[0], dates };
  }
  if (period === "This Month") {
    const monthPrefix = today.slice(0, 7);
    const dates = DEMO_DATES_DESC.filter((d) => d.startsWith(monthPrefix));
    return { startDate: dates[dates.length - 1], endDate: dates[0], dates };
  }
  if (period === "Custom Date Range") {
    const startDate = customRange.startDate || "";
    const endDate = customRange.endDate || "";
    if (!startDate || !endDate || startDate > endDate) {
      return { startDate, endDate, dates: [] };
    }
    const dates = DEMO_DATES_DESC.filter((d) => d >= startDate && d <= endDate);
    return { startDate, endDate, dates };
  }
  return { startDate: "", endDate: "", dates: [] };
}

function dailyVariationFactor(dateString, dayOffset) {
  const dayNum = Number(dateString.slice(-2)) || 1;
  return 0.92 + ((dayNum + dayOffset) % 7) * 0.025;
}

/**
 * Generates explicit DEMO / SYNTHETIC readings for the requested plant, period, and mode.
 * Energy mode (kWh) aggregates over daily slices in the date range.
 * Power mode (kW) returns a single time-aligned snapshot for consistent comparison.
 */
export function getElectricityFlowDataset({
  plantId,
  period = "Today",
  mode = "kWh",
  customRange = {},
}) {
  const config = PLANT_FLOW_CONFIGS[plantId];
  if (!config) {
    return {
      plantId,
      isDemo: true,
      hierarchy: [],
      readings: [],
      window: { period, mode, startDate: "", endDate: "", dayCount: 0 },
      reconciliationTolerance: 0.5,
      snapshotTimestamp: null,
    };
  }

  const { startDate, endDate, dates } = resolveDateRange(period, customRange);
  if (!dates.length) {
    return {
      plantId,
      isDemo: true,
      hierarchy: config.nodes,
      readings: [],
      window: { period, mode, startDate, endDate, dayCount: 0 },
      reconciliationTolerance:
        mode === "kW"
          ? config.reconciliationToleranceKw
          : config.reconciliationToleranceKwh,
      snapshotTimestamp: null,
    };
  }

  const snapshotTimestamp =
    period === "Yesterday"
      ? "2026-12-15T12:30:00.000Z"
      : ELECTRICITY_FLOW_DEMO_TIMESTAMP;

  const readings = config.nodes.map((node, nodeIndex) => {
    const base = config.baseValues[node.id] ?? {
      kWh: null,
      kW: null,
      qualityStatus: "missing",
    };

    if (base.qualityStatus !== "valid" && base.qualityStatus !== "stale") {
      return {
        nodeId: node.id,
        meterId: node.meterId,
        unit: mode,
        value: null,
        qualityStatus: base.qualityStatus,
        timestamp: snapshotTimestamp,
      };
    }

    if (mode === "kW") {
      const periodMultiplier =
        period === "Yesterday"
          ? 0.95
          : period === "This Week"
            ? 0.98
            : period === "This Month"
              ? 1.02
              : period === "Custom Date Range"
                ? dailyVariationFactor(dates[0], 0)
                : 1;
      const value =
        base.kW === null ? null : roundValue(base.kW * periodMultiplier, 1);

      return {
        nodeId: node.id,
        meterId: node.meterId,
        unit: "kW",
        value,
        qualityStatus: base.qualityStatus,
        timestamp: snapshotTimestamp,
      };
    }

    // Energy mode (kWh): aggregate across matching days in selected window.
    if (base.kWh === null) {
      return {
        nodeId: node.id,
        meterId: node.meterId,
        unit: "kWh",
        value: null,
        qualityStatus: base.qualityStatus,
        timestamp: snapshotTimestamp,
      };
    }

    const totalKwh = dates.reduce((sum, dateStr) => {
      const factor = dailyVariationFactor(dateStr, nodeIndex % 2 === 0 ? 0 : 1);
      // Keep Today aligned cleanly to 1.0x reference values for predictable demo inspection.
      const effectiveFactor = dateStr === DEMO_DATES_DESC[0] ? 1 : factor;
      return sum + base.kWh * effectiveFactor;
    }, 0);

    return {
      nodeId: node.id,
      meterId: node.meterId,
      unit: "kWh",
      value: roundValue(totalKwh, 1),
      qualityStatus: base.qualityStatus,
      timestamp: snapshotTimestamp,
    };
  });

  return {
    plantId,
    isDemo: true,
    label: config.label,
    hierarchy: config.nodes,
    readings,
    window: {
      period,
      mode,
      startDate,
      endDate,
      dayCount: dates.length,
    },
    reconciliationTolerance:
      mode === "kW"
        ? config.reconciliationToleranceKw
        : config.reconciliationToleranceKwh,
    snapshotTimestamp,
  };
}

export function getFlowDemoDateBounds() {
  return {
    minDate: DEMO_DATES_DESC[DEMO_DATES_DESC.length - 1],
    maxDate: DEMO_DATES_DESC[0],
  };
}
