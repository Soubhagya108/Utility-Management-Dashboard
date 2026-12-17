import assert from "node:assert/strict";
import test from "node:test";
import { getElectricityFlowDataset } from "../data/mock/electricityFlowData.js";
import {
  buildElectricityFlowModel,
  computeSankeyLayout,
} from "./electricityFlow.js";

test("builds multi-tier Sankey flows and avoids parent-child double counting", () => {
  const dataset = getElectricityFlowDataset({
    plantId: "Chakan",
    period: "Today",
    mode: "kWh",
  });
  const model = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "department",
    reconciliationTolerance: dataset.reconciliationTolerance,
  });

  assert.equal(model.status, "ready");
  assert.equal(model.unit, "kWh");
  // Grid 10,800 + Solar 1,800 = 12,600 kWh incoming
  assert.equal(model.summary.totalIncoming, 12600);
  // Sum of departments (4280 + 520 + 2260 + 410 + 1920 + 1580 + 940 = 11,910)
  assert.equal(model.summary.totalAllocated, 11910);
  assert.equal(model.summary.unmeteredAmount, 690);
  assert.equal(model.summary.unmeteredPercent, 5.5);
  assert.equal(model.reconciliation.hasNegativeBalance, false);
  assert.equal(model.topDepartments.length, 3);
  assert.deepEqual(
    model.topDepartments.map((d) => d.name),
    ["Production", "Paint Shop", "Compressor Room"],
  );
  assert.equal(model.topDepartments[0].percent, 34.0);

  // Verify grouped unallocated node exists once at allocation column without scattering 5 nodes
  const unallocNodes = model.sankeyData.nodes.filter((n) => n.isUnallocated);
  assert.equal(unallocNodes.length, 1);
  assert.equal(unallocNodes[0].measuredValue, 690);
  assert.equal(model.reconciliation.residualsByParent.length, 5);
});

test("supports all 4 hierarchy depths cleanly without inflating plant unallocated at equipment depth", () => {
  const dataset = getElectricityFlowDataset({
    plantId: "Chakan",
    period: "Today",
    mode: "kWh",
  });

  const plantModel = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "plant",
  });
  assert.deepEqual(plantModel.visibleLevels, ["source", "incomer"]);
  assert.equal(plantModel.summary.totalAllocated, 12600);
  assert.equal(plantModel.summary.unmeteredAmount, 0);

  const feederModel = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "feeder",
  });
  assert.deepEqual(feederModel.visibleLevels, ["source", "incomer", "feeder"]);
  assert.equal(feederModel.summary.totalAllocated, 12240);
  assert.equal(feederModel.summary.unmeteredAmount, 360);

  const equipModel = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "equipment",
  });
  assert.deepEqual(equipModel.visibleLevels, [
    "source",
    "incomer",
    "feeder",
    "department",
    "equipment",
  ]);
  // Plant total allocated & plant unmetered stay anchored to departments (11,910 / 690),
  // while department un-submetered load renders separately as Other Dept Equipment (540).
  assert.equal(equipModel.summary.totalAllocated, 11910);
  assert.equal(equipModel.summary.unmeteredAmount, 690);
  const plantUnallocNode = equipModel.sankeyData.nodes.find(
    (n) => n.id === "unallocated-summary",
  );
  assert.ok(plantUnallocNode);
  assert.equal(plantUnallocNode.measuredValue, 690);
  const otherEquipNode = equipModel.sankeyData.nodes.find(
    (n) => n.id === "equipment-unsubmetered-summary",
  );
  assert.ok(otherEquipNode);
  assert.equal(otherEquipNode.measuredValue, 540);
});

test("computes collision-free, non-clipped SVG Sankey geometry at desktop and tablet widths", () => {
  const dataset = getElectricityFlowDataset({
    plantId: "Chakan",
    period: "Today",
    mode: "kWh",
  });

  for (const depth of ["plant", "feeder", "department", "equipment"]) {
    const model = buildElectricityFlowModel({
      hierarchy: dataset.hierarchy,
      readings: dataset.readings,
      mode: "kWh",
      depth,
    });

    for (const width of [1200, 820]) {
      const layout = computeSankeyLayout({
        sankeyData: model.sankeyData,
        width,
        minNodeHeight: 38,
        nodePadding: 14,
      });

      assert.ok(layout.height >= 300);
      assert.ok(layout.nodes.length > 0);

      // Group laid-out nodes by column and verify strict vertical separation & bounds
      const byCol = new Map();
      for (const node of layout.nodes) {
        assert.ok(node.x >= 0 && node.x + node.width <= layout.width);
        assert.ok(node.y >= 36, `Node ${node.name} overlaps column headers`);
        assert.ok(
          node.y + node.height <= layout.height,
          `Node ${node.name} clipped at bottom`,
        );
        if (!byCol.has(node.colIndex)) byCol.set(node.colIndex, []);
        byCol.get(node.colIndex).push(node);
      }

      for (const colNodes of byCol.values()) {
        colNodes.sort((a, b) => a.y - b.y);
        for (let i = 0; i < colNodes.length - 1; i += 1) {
          const curr = colNodes[i];
          const next = colNodes[i + 1];
          assert.ok(
            curr.y + curr.height + 12 <= next.y,
            `Vertical overlap in ${depth} (${width}px) between ${curr.name} and ${next.name}`,
          );
        }
      }
    }
  }
});

test("calculates unmetered energy explicitly when parent exceeds direct children", () => {
  const hierarchy = [
    { id: "src", name: "Main Grid", level: "source", parentId: null },
    { id: "d1", name: "Production", level: "department", parentId: "src" },
    { id: "d2", name: "HVAC", level: "department", parentId: "src" },
  ];
  const readings = [
    { nodeId: "src", unit: "kWh", value: 1000, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    { nodeId: "d1", unit: "kWh", value: 600, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    { nodeId: "d2", unit: "kWh", value: 300, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
  ];

  const model = buildElectricityFlowModel({ hierarchy, readings, mode: "kWh" });
  assert.equal(model.summary.totalIncoming, 1000);
  assert.equal(model.summary.totalAllocated, 900);
  assert.equal(model.summary.unmeteredAmount, 100);
  assert.equal(model.summary.unmeteredPercent, 10);
  assert.equal(model.reconciliation.status, "unallocated_present");

  const unallocLink = model.sankeyData.links.find((l) => l.isUnallocated);
  assert.ok(unallocLink);
  assert.equal(unallocLink.value, 100);
  assert.equal(unallocLink.percentOfTotal, 10);
});

test("flags negative reconciliation balance instead of silently setting it to zero", () => {
  const hierarchy = [
    { id: "inc", name: "Incomer 1", level: "source", parentId: null },
    { id: "d1", name: "Production", level: "department", parentId: "inc" },
    { id: "d2", name: "Utilities", level: "department", parentId: "inc" },
  ];
  const readings = [
    { nodeId: "inc", unit: "kWh", value: 1000, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    { nodeId: "d1", unit: "kWh", value: 700, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    { nodeId: "d2", unit: "kWh", value: 450, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
  ];

  const model = buildElectricityFlowModel({ hierarchy, readings, mode: "kWh" });
  assert.equal(model.reconciliation.hasNegativeBalance, true);
  assert.equal(model.reconciliation.status, "negative_imbalance");
  assert.equal(model.summary.unmeteredAmount, -150);
  assert.equal(model.summary.unmeteredPercent, -15);
  assert.equal(model.reconciliation.issues[0].type, "negative_balance");
  assert.equal(model.reconciliation.issues[0].difference, -150);
});

test("preserves missing, stale, invalid, and offline statuses without treating unavailable as zero", () => {
  const dataset = getElectricityFlowDataset({
    plantId: "Vithalapur",
    period: "Today",
    mode: "kWh",
  });
  const model = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
  });

  assert.equal(model.summary.completenessStatus, "incomplete");
  assert.equal(model.summary.qualityCounts.stale, 1);
  assert.equal(model.summary.qualityCounts.missing, 1);
  assert.equal(model.summary.totalAllocated, 10630);

  const lightingRow = model.departmentRanking.find((d) => d.id === "v-dept-light");
  const hvacRow = model.departmentRanking.find((d) => d.id === "v-dept-hvac");
  assert.equal(lightingRow.value, null);
  assert.equal(lightingRow.qualityStatus, "missing");
  assert.equal(hvacRow.value, null);
  assert.equal(hvacRow.qualityStatus, "stale");
});

test("separates kWh and kW modes and rejects unsynchronized kW timestamps", () => {
  const hierarchy = [
    { id: "src", name: "Grid", level: "source", parentId: null },
    { id: "d1", name: "Production", level: "department", parentId: "src" },
  ];

  const mismatchModel = buildElectricityFlowModel({
    hierarchy,
    readings: [
      { nodeId: "src", unit: "kWh", value: 500, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
      { nodeId: "d1", unit: "kWh", value: 450, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    ],
    mode: "kW",
  });
  assert.equal(mismatchModel.status, "unavailable");
  assert.equal(mismatchModel.summary.unitMismatchCount, 2);

  const unsyncedKw = buildElectricityFlowModel({
    hierarchy,
    readings: [
      { nodeId: "src", unit: "kW", value: 500, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
      { nodeId: "d1", unit: "kW", value: 450, qualityStatus: "valid", timestamp: "2026-12-16T05:15:00Z" },
    ],
    mode: "kW",
  });
  assert.equal(unsyncedKw.status, "unavailable");
  assert.equal(unsyncedKw.reconciliation.status, "unsynchronized");

  const syncedKw = buildElectricityFlowModel({
    hierarchy,
    readings: [
      { nodeId: "src", unit: "kW", value: 500, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
      { nodeId: "d1", unit: "kW", value: 450, qualityStatus: "valid", timestamp: "2026-12-16T05:30:00Z" },
    ],
    mode: "kW",
  });
  assert.equal(syncedKw.status, "ready");
  assert.equal(syncedKw.summary.totalIncoming, 500);
  assert.equal(syncedKw.summary.unmeteredAmount, 50);
});

test("supports department filter, search highlighting, period filtering, drill-down, and empty datasets", () => {
  const dataset = getElectricityFlowDataset({
    plantId: "Chakan",
    period: "Today",
    mode: "kWh",
  });

  // Department filter + equipment depth isolates Paint Shop flow cleanly
  const filtered = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "equipment",
    departmentFilter: "dept-paint",
  });
  assert.equal(filtered.status, "ready");
  assert.ok(filtered.sankeyData.nodes.some((n) => n.id === "eq-booth-1"));
  assert.ok(!filtered.sankeyData.nodes.some((n) => n.id === "eq-press-1"));

  // Search query highlights matching equipment path
  const searched = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "equipment",
    searchQuery: "Chiller",
  });
  assert.deepEqual(searched.searchMatches, ["eq-chiller-1"]);
  assert.ok(searched.highlight.nodeIds.has("eq-chiller-1"));
  assert.ok(searched.highlight.nodeIds.has("dept-hvac"));

  // Drill down into Transformer TR-1
  const drilled = buildElectricityFlowModel({
    hierarchy: dataset.hierarchy,
    readings: dataset.readings,
    mode: "kWh",
    depth: "equipment",
    focusNodeId: "inc-tr1",
    selectedNodeId: "fdr-prod",
  });
  assert.equal(drilled.status, "ready");
  assert.equal(drilled.summary.totalIncoming, 7850);
  assert.deepEqual(
    drilled.breadcrumbs.map((b) => b.id),
    ["src-grid", "inc-tr1"],
  );
  assert.ok(drilled.highlight.nodeIds.has("fdr-prod"));
  assert.ok(!drilled.highlight.nodeIds.has("fdr-paint"));

  // Custom date range & empty plant
  const custom = getElectricityFlowDataset({
    plantId: "Chakan",
    period: "Custom Date Range",
    mode: "kWh",
    customRange: { startDate: "2026-12-14", endDate: "2026-12-16" },
  });
  assert.equal(custom.window.dayCount, 3);

  const unknown = getElectricityFlowDataset({
    plantId: "UnknownPlant",
    period: "Today",
    mode: "kWh",
  });
  const emptyModel = buildElectricityFlowModel({ ...unknown, mode: "kWh" });
  assert.equal(emptyModel.status, "empty");
});
