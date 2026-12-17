import { FLOW_LEVEL_LABELS, FLOW_LEVEL_ORDER } from "../data/mock/electricityFlowData.js";

const SUPPORTED_MODES = new Set(["kWh", "kW"]);
const UNAVAILABLE_STATUSES = new Set(["missing", "invalid", "offline"]);

export const FLOW_DEPTH_LEVELS = {
  plant: ["source", "incomer"],
  feeder: ["source", "incomer", "feeder"],
  department: ["source", "incomer", "feeder", "department"],
  equipment: ["source", "incomer", "feeder", "department", "equipment"],
};

export const FLOW_DEPTH_OPTIONS = [
  { value: "plant", label: "Plant-level", shortLabel: "Sources → Incomers" },
  { value: "feeder", label: "Feeder-level", shortLabel: "Through Feeders" },
  { value: "department", label: "Department-level", shortLabel: "Through Departments" },
  { value: "equipment", label: "Equipment-level", shortLabel: "Full Equipment" },
];

function roundMetric(value, digits = 1) {
  return Number(value.toFixed(digits));
}

function normalizeQualityStatus(rawStatus) {
  if (["valid", "stale", "missing", "invalid", "offline"].includes(rawStatus)) {
    return rawStatus;
  }
  return "invalid";
}

function getParentRefs(node) {
  if (Array.isArray(node.parentIds) && node.parentIds.length > 0) {
    return node.parentIds.map((ref) =>
      typeof ref === "string" ? { sourceId: ref, share: 1 } : ref,
    );
  }
  if (node.parentId) {
    return [{ sourceId: node.parentId, share: 1 }];
  }
  return [];
}

function collectDescendantIds(rootId, childrenByParent) {
  const visited = new Set([rootId]);
  const queue = [rootId];

  while (queue.length > 0) {
    const current = queue.shift();
    const children = childrenByParent.get(current) ?? [];
    for (const childId of children) {
      if (!visited.has(childId)) {
        visited.add(childId);
        queue.push(childId);
      }
    }
  }
  return visited;
}

function collectAncestorIds(nodeId, parentsByChild) {
  const visited = new Set([nodeId]);
  const queue = [nodeId];

  while (queue.length > 0) {
    const current = queue.shift();
    const parents = parentsByChild.get(current) ?? [];
    for (const parentId of parents) {
      if (!visited.has(parentId)) {
        visited.add(parentId);
        queue.push(parentId);
      }
    }
  }
  return visited;
}

function checkPowerTimestampAlignment(validReadings) {
  if (validReadings.length <= 1) {
    return { aligned: true, timestamp: validReadings[0]?.timestamp ?? null };
  }

  const timestamps = validReadings
    .map((reading) => reading.timestamp)
    .filter(Boolean);
  if (timestamps.length !== validReadings.length) {
    return { aligned: false, timestamp: null };
  }

  if (new Set(timestamps).size !== 1) {
    return { aligned: false, timestamp: null };
  }

  return { aligned: true, timestamp: timestamps[0] };
}

function emptyResult({
  status,
  mode,
  qualityCounts = { valid: 0, stale: 0, missing: 0, invalid: 0, offline: 0 },
  unitMismatchCount = 0,
  reconciliationStatus = "empty",
  issues = [],
  unavailableReason = null,
}) {
  return {
    status,
    mode,
    unit: mode,
    depth: "department",
    visibleLevels: FLOW_DEPTH_LEVELS.department,
    sankeyData: { nodes: [], links: [] },
    summary: {
      totalIncoming: null,
      totalAllocated: null,
      unmeteredAmount: null,
      unmeteredPercent: null,
      completenessStatus: status === "empty" ? "empty" : reconciliationStatus,
      qualityCounts,
      unitMismatchCount,
    },
    reconciliation: {
      status: reconciliationStatus,
      hasNegativeBalance: false,
      issues,
      residualsByParent: [],
    },
    topDepartments: [],
    departmentRanking: [],
    availableDepartments: [],
    breadcrumbs: [],
    highlight: { nodeIds: new Set(), linkKeys: new Set() },
    searchMatches: [],
    snapshotTimestamp: null,
    unavailableReason,
  };
}

/**
 * Computes the complete Electricity Flow Distribution model:
 * - Strict kWh vs kW mode separation & synchronized timestamp check
 * - Hierarchy double-counting prevention
 * - Configurable hierarchy depth (plant / feeder / department / equipment)
 * - Grouped unallocated sink node preserving per-parent origin attribution
 * - Department filtering & search matching
 * - Drill-down breadcrumbs & connected-path highlighting
 */
export function buildElectricityFlowModel({
  hierarchy = [],
  readings = [],
  mode = "kWh",
  depth = "department",
  reconciliationTolerance = 0.5,
  focusNodeId = null,
  selectedNodeId = null,
  departmentFilter = "all",
  searchQuery = "",
}) {
  if (!SUPPORTED_MODES.has(mode)) {
    throw new RangeError(`Unsupported flow measurement mode: ${mode}`);
  }

  const activeDepth = FLOW_DEPTH_LEVELS[depth] ? depth : "department";
  const depthLevels = FLOW_DEPTH_LEVELS[activeDepth];

  if (!Array.isArray(hierarchy) || hierarchy.length === 0 || !Array.isArray(readings) || readings.length === 0) {
    return emptyResult({ status: "empty", mode });
  }

  const readingByNodeId = new Map();
  let unitMismatchCount = 0;

  for (const reading of readings) {
    if (!reading || !reading.nodeId) {
      continue;
    }
    if (reading.unit && reading.unit !== mode) {
      unitMismatchCount += 1;
      continue;
    }
    readingByNodeId.set(reading.nodeId, reading);
  }

  const qualityCounts = {
    valid: 0,
    stale: 0,
    missing: 0,
    invalid: 0,
    offline: 0,
  };

  const nodeMap = new Map();
  const validNodeReadings = [];

  for (const rawNode of hierarchy) {
    const reading = readingByNodeId.get(rawNode.id);
    const hasNumeric =
      reading !== undefined &&
      reading.value !== null &&
      reading.value !== undefined &&
      Number.isFinite(Number(reading.value));
    const numericValue = hasNumeric ? Number(reading.value) : null;

    let qualityStatus = reading
      ? normalizeQualityStatus(reading.qualityStatus)
      : "missing";
    if (reading && reading.value !== null && reading.value !== undefined && !hasNumeric) {
      qualityStatus = "invalid";
    }
    if (qualityStatus === "valid" && numericValue === null) {
      qualityStatus = "missing";
    }

    const isUsableValid = qualityStatus === "valid" && numericValue !== null && numericValue >= 0;
    if (qualityStatus === "valid" && numericValue !== null && numericValue < 0) {
      qualityStatus = "invalid";
    }

    qualityCounts[qualityStatus] += 1;

    const usableValue = isUsableValid ? roundMetric(numericValue, 2) : null;
    if (isUsableValid && reading) {
      validNodeReadings.push(reading);
    }

    nodeMap.set(rawNode.id, {
      ...rawNode,
      parentRefs: getParentRefs(rawNode),
      qualityStatus,
      rawValue: numericValue,
      usableValue,
      timestamp: reading?.timestamp ?? null,
    });
  }

  const childrenByParent = new Map();
  const parentsByChild = new Map();
  for (const node of nodeMap.values()) {
    for (const ref of node.parentRefs) {
      if (!nodeMap.has(ref.sourceId)) {
        continue;
      }
      if (!childrenByParent.has(ref.sourceId)) {
        childrenByParent.set(ref.sourceId, []);
      }
      childrenByParent.get(ref.sourceId).push(node.id);

      if (!parentsByChild.has(node.id)) {
        parentsByChild.set(node.id, []);
      }
      parentsByChild.get(node.id).push(ref.sourceId);
    }
  }

  if (mode === "kW") {
    const alignment = checkPowerTimestampAlignment(validNodeReadings);
    if (!alignment.aligned) {
      return emptyResult({
        status: "unavailable",
        mode,
        qualityCounts,
        unitMismatchCount,
        reconciliationStatus: "unsynchronized",
        issues: [
          {
            type: "unsynchronized_power_timestamps",
            message:
              "Power distribution (kW) readings do not share a synchronized timestamp across meters; no estimation was performed.",
          },
        ],
        unavailableReason:
          "Time-aligned power (kW) readings are unavailable because active meters report differing timestamps.",
      });
    }
  }

  if (unitMismatchCount > 0 && validNodeReadings.length === 0) {
    return emptyResult({
      status: "unavailable",
      mode,
      qualityCounts,
      unitMismatchCount,
      reconciliationStatus: "unit_mismatch",
      issues: [
        {
          type: "unit_mismatch",
          message: `Excluded ${unitMismatchCount} reading(s) whose unit did not match ${mode}.`,
        },
      ],
      unavailableReason: `All available readings did not match the selected ${mode} unit.`,
    });
  }

  const activeFocusNode =
    focusNodeId && nodeMap.has(focusNodeId) ? nodeMap.get(focusNodeId) : null;

  const baseScopeIds = activeFocusNode
    ? collectDescendantIds(activeFocusNode.id, childrenByParent)
    : new Set(nodeMap.keys());

  // Apply department filter on top of drill-down scope by keeping ancestors + descendants of selected department.
  let filteredScopeIds = baseScopeIds;
  if (departmentFilter && departmentFilter !== "all" && nodeMap.has(departmentFilter)) {
    const deptAncestors = collectAncestorIds(departmentFilter, parentsByChild);
    const deptDescendants = collectDescendantIds(departmentFilter, childrenByParent);
    const deptAllowed = new Set([...deptAncestors, ...deptDescendants]);
    filteredScopeIds = new Set(
      [...baseScopeIds].filter((id) => deptAllowed.has(id)),
    );
  }

  // Filter active nodes to the selected hierarchy depth (unless drilled down past that depth).
  const allowedLevelsSet = new Set(depthLevels);
  if (activeFocusNode) {
    const focusIdx = FLOW_LEVEL_ORDER.indexOf(activeFocusNode.level);
    for (let i = Math.max(0, focusIdx); i < FLOW_LEVEL_ORDER.length; i += 1) {
      // Allow children of focus node down to equipment when user drills into a department/feeder.
      if (activeFocusNode.level === "department" || activeFocusNode.level === "equipment") {
        allowedLevelsSet.add(FLOW_LEVEL_ORDER[i]);
      }
    }
  }

  const visibleNodeIds = new Set(
    [...filteredScopeIds].filter((id) => {
      const node = nodeMap.get(id);
      return node && allowedLevelsSet.has(node.level);
    }),
  );

  // Drill-down breadcrumbs along primary parent chain.
  const breadcrumbs = [];
  if (activeFocusNode) {
    let cursor = activeFocusNode;
    const guard = new Set();
    while (cursor && !guard.has(cursor.id)) {
      guard.add(cursor.id);
      breadcrumbs.unshift({
        id: cursor.id,
        name: cursor.name,
        level: cursor.level,
      });
      const primaryParentId = cursor.parentRefs[0]?.sourceId ?? null;
      cursor = primaryParentId ? nodeMap.get(primaryParentId) ?? null : null;
    }
  }

  const rootNodes = activeFocusNode
    ? [activeFocusNode]
    : [...nodeMap.values()].filter(
        (node) => visibleNodeIds.has(node.id) && node.parentRefs.length === 0,
      );

  const validRoots = rootNodes.filter((node) => node.usableValue !== null);
  const totalIncoming =
    validRoots.length > 0
      ? roundMetric(
          validRoots.reduce((sum, node) => sum + node.usableValue, 0),
          2,
        )
      : null;

  // Compute direct links inside the visible scope without double-counting parent & child.
  const rawLinks = [];
  const outgoingSumByNode = new Map();
  const addRawLink = (sourceId, targetId, value, extra = {}) => {
    if (!(value > 0)) {
      return;
    }
    rawLinks.push({ sourceId, targetId, value: roundMetric(value, 2), ...extra });
    outgoingSumByNode.set(
      sourceId,
      roundMetric((outgoingSumByNode.get(sourceId) ?? 0) + value, 2),
    );
  };

  for (const node of nodeMap.values()) {
    if (!visibleNodeIds.has(node.id) || node.id === activeFocusNode?.id) {
      continue;
    }
    const activeParents = node.parentRefs.filter((ref) =>
      visibleNodeIds.has(ref.sourceId),
    );
    if (activeParents.length === 0 || node.usableValue === null) {
      continue;
    }

    if (activeParents.length === 1) {
      addRawLink(activeParents[0].sourceId, node.id, node.usableValue);
    } else {
      let remaining = node.usableValue;
      const singleChildSources = [];
      const sharedSources = [];

      for (const ref of activeParents) {
        const siblingTargets = (childrenByParent.get(ref.sourceId) ?? []).filter(
          (childId) => visibleNodeIds.has(childId),
        );
        if (siblingTargets.length === 1) {
          singleChildSources.push(ref);
        } else {
          sharedSources.push(ref);
        }
      }

      for (const ref of singleChildSources) {
        const sourceNode = nodeMap.get(ref.sourceId);
        if (sourceNode?.usableValue !== null && remaining > 0) {
          const allocated = Math.min(sourceNode.usableValue, remaining);
          addRawLink(ref.sourceId, node.id, allocated);
          remaining = roundMetric(remaining - allocated, 2);
        }
      }

      if (sharedSources.length > 0 && remaining > 0) {
        const totalWeight = sharedSources.reduce(
          (sum, ref) => sum + (Number.isFinite(ref.share) ? ref.share : 1),
          0,
        );
        for (const ref of sharedSources) {
          const weight = Number.isFinite(ref.share) ? ref.share : 1;
          const portion =
            totalWeight > 0 ? (remaining * weight) / totalWeight : remaining / sharedSources.length;
          addRawLink(ref.sourceId, node.id, portion);
        }
      }
    }
  }

  // Reconcile every parent node inside the visible hierarchy (when NOT narrowed by a single department filter
  // that hides sibling departments sharing a feeder/incomer).
  const isDepartmentFiltered = Boolean(departmentFilter && departmentFilter !== "all");
  const reconciliationIssues = [];
  const residualsByParent = [];

  for (const node of nodeMap.values()) {
    if (!visibleNodeIds.has(node.id)) {
      continue;
    }
    const directChildrenIds = (childrenByParent.get(node.id) ?? []).filter((id) =>
      visibleNodeIds.has(id),
    );
    if (directChildrenIds.length === 0) {
      continue;
    }
    // Skip feeder/incomer residual checks when a single-department filter intentionally hides sibling branches.
    if (isDepartmentFiltered && node.id !== departmentFilter) {
      continue;
    }

    const outgoingSum = outgoingSumByNode.get(node.id) ?? 0;
    const directChildren = directChildrenIds.map((id) => nodeMap.get(id));
    const unavailableChildren = directChildren.filter(
      (child) => UNAVAILABLE_STATUSES.has(child.qualityStatus) || child.qualityStatus === "stale",
    );

    if (node.usableValue === null) {
      if (outgoingSum > 0) {
        reconciliationIssues.push({
          type: "unavailable_parent",
          nodeId: node.id,
          nodeName: node.name,
          qualityStatus: node.qualityStatus,
          measuredParent: null,
          childrenSum: outgoingSum,
          difference: null,
          message: `${node.name} reading is ${node.qualityStatus}; cannot reconcile against downstream meters (${outgoingSum} ${mode}).`,
        });
      }
      continue;
    }

    const difference = roundMetric(node.usableValue - outgoingSum, 2);

    if (difference < -reconciliationTolerance) {
      reconciliationIssues.push({
        type: "negative_balance",
        nodeId: node.id,
        nodeName: node.name,
        measuredParent: node.usableValue,
        childrenSum: outgoingSum,
        difference,
        message: `Negative reconciliation at ${node.name}: downstream meters total ${outgoingSum} ${mode}, exceeding incoming ${node.usableValue} ${mode} by ${Math.abs(difference)} ${mode}.`,
      });
    } else if (difference > reconciliationTolerance) {
      const hasUnavailableChildren = unavailableChildren.length > 0;
      residualsByParent.push({
        parentId: node.id,
        parentName: node.name,
        parentLevel: node.level,
        measuredParent: node.usableValue,
        childrenSum: outgoingSum,
        residual: difference,
        percentOfParent:
          node.usableValue > 0
            ? roundMetric((difference / node.usableValue) * 100, 1)
            : null,
        isIncomplete: hasUnavailableChildren,
        affectedChildren: unavailableChildren.map((c) => ({
          id: c.id,
          name: c.name,
          qualityStatus: c.qualityStatus,
        })),
      });

      if (hasUnavailableChildren) {
        reconciliationIssues.push({
          type: "incomplete_downstream",
          nodeId: node.id,
          nodeName: node.name,
          measuredParent: node.usableValue,
          childrenSum: outgoingSum,
          difference,
          affectedChildren: unavailableChildren.map((child) => ({
            id: child.id,
            name: child.name,
            qualityStatus: child.qualityStatus,
          })),
          message: `${difference} ${mode} below ${node.name} is unallocated because ${unavailableChildren.map((c) => `${c.name} (${c.qualityStatus})`).join(", ")} has no valid reading.`,
        });
      }
    }
  }

  const visibleLevelsList = FLOW_LEVEL_ORDER.filter((lvl) =>
    [...visibleNodeIds].some((id) => nodeMap.get(id)?.level === lvl),
  );
  const targetSinkLevel =
    visibleLevelsList[visibleLevelsList.length - 1] ?? "department";

  // Separate plant-level unallocated residuals (incomer/feeder parents) from
  // sub-department un-submetered residuals (department parents) when viewing plant equipment depth,
  // so plant Unmetered / Unallocated stays anchored to departments (matching summary.unmeteredAmount)
  // rather than inflating when sub-equipment meters are expanded.
  const isPlantEquipmentView =
    visibleLevelsList.includes("equipment") &&
    !isDepartmentFiltered &&
    (!activeFocusNode || !["department", "equipment"].includes(activeFocusNode.level));
  const plantResiduals = isPlantEquipmentView
    ? residualsByParent.filter((r) => r.parentLevel !== "department")
    : residualsByParent;
  const equipResiduals = isPlantEquipmentView
    ? residualsByParent.filter((r) => r.parentLevel === "department")
    : [];

  const unallocatedNodeId = "unallocated-summary";
  const equipResidualNodeId = "equipment-unsubmetered-summary";
  const plantSinkLevel =
    isPlantEquipmentView && visibleLevelsList.includes("department")
      ? "department"
      : targetSinkLevel;

  let unallocatedLeafTotal = 0;
  for (const res of residualsByParent) {
    unallocatedLeafTotal = roundMetric(unallocatedLeafTotal + res.residual, 2);
  }

  const plantResidualIncomplete = plantResiduals.some((r) => r.isIncomplete);
  const plantResidualTotalForSankey = roundMetric(
    plantResiduals.reduce((sum, r) => sum + r.residual, 0),
    2,
  );
  for (const res of plantResiduals) {
    addRawLink(res.parentId, unallocatedNodeId, res.residual, {
      isUnallocated: true,
      originParentName: res.parentName,
      isIncomplete: res.isIncomplete,
    });
  }

  const equipResidualIncomplete = equipResiduals.some((r) => r.isIncomplete);
  const equipResidualTotalForSankey = roundMetric(
    equipResiduals.reduce((sum, r) => sum + r.residual, 0),
    2,
  );
  for (const res of equipResiduals) {
    addRawLink(res.parentId, equipResidualNodeId, res.residual, {
      isUnallocated: true,
      originParentName: res.parentName,
      isIncomplete: res.isIncomplete,
    });
  }

  const syntheticNodes = [];
  if (plantResidualTotalForSankey > reconciliationTolerance) {
    syntheticNodes.push({
      id: unallocatedNodeId,
      name: plantResidualIncomplete ? "Unallocated / Missing Meters" : "Unmetered / Unallocated",
      level: plantSinkLevel,
      actualLevel: "unallocated",
      parentId: null,
      meterId: null,
      category: plantResidualIncomplete ? "unallocated_incomplete" : "unallocated",
      qualityStatus: plantResidualIncomplete ? "partial" : "valid",
      usableValue: plantResidualTotalForSankey,
      rawValue: plantResidualTotalForSankey,
      isUnallocated: true,
      residualOrigins: plantResiduals,
    });
  }
  if (equipResidualTotalForSankey > reconciliationTolerance) {
    syntheticNodes.push({
      id: equipResidualNodeId,
      name: equipResidualIncomplete
        ? "Other Dept Equipment (Incomplete)"
        : "Other Dept Equipment",
      level: "equipment",
      actualLevel: "equipment",
      parentId: null,
      meterId: null,
      category: equipResidualIncomplete ? "unallocated_incomplete" : "equipment",
      qualityStatus: equipResidualIncomplete ? "partial" : "valid",
      usableValue: equipResidualTotalForSankey,
      rawValue: equipResidualTotalForSankey,
      isUnallocated: false,
      isEquipmentResidual: true,
      residualOrigins: equipResiduals,
    });
  }

  // Calculate Total Allocated without double-counting parent & child tiers.
  // Anchor allocated total to the deepest active allocation tier:
  // - If viewing `plant` -> `incomer`
  // - If viewing `feeder` -> `feeder`
  // - If viewing `department` or `equipment` -> `department` (so enabling sub-equipment view doesn't artificially drop plant allocation when some departments lack sub-equipment meters!)
  // - Unless drilled down directly into a `department`/`equipment` node -> direct children of focus node.
  let allocationTargets;
  if (activeFocusNode && ["department", "equipment"].includes(activeFocusNode.level)) {
    allocationTargets = (childrenByParent.get(activeFocusNode.id) ?? [])
      .filter((id) => visibleNodeIds.has(id))
      .map((id) => nodeMap.get(id));
  } else {
    const preferredTier =
      activeDepth === "plant"
        ? "incomer"
        : activeDepth === "feeder"
          ? "feeder"
          : "department";
    const preferredNodes = [...nodeMap.values()].filter(
      (node) => visibleNodeIds.has(node.id) && node.level === preferredTier,
    );
    if (preferredNodes.length > 0) {
      allocationTargets = preferredNodes;
    } else {
      allocationTargets = [...nodeMap.values()].filter(
        (node) =>
          visibleNodeIds.has(node.id) &&
          node.id !== activeFocusNode?.id &&
          (childrenByParent.get(node.id) ?? []).filter((id) => visibleNodeIds.has(id))
            .length === 0,
      );
    }
  }

  const validAllocatedTargets = allocationTargets.filter(
    (node) => node.usableValue !== null,
  );
  const totalAllocated =
    allocationTargets.length > 0 && validAllocatedTargets.length > 0
      ? roundMetric(
          validAllocatedTargets.reduce((sum, node) => sum + node.usableValue, 0),
          2,
        )
      : totalIncoming !== null && allocationTargets.length === 0
        ? totalIncoming
        : null;

  let unmeteredAmount = null;
  let unmeteredPercent = null;
  if (totalIncoming !== null && totalAllocated !== null && !isDepartmentFiltered) {
    unmeteredAmount = roundMetric(totalIncoming - totalAllocated, 2);
    unmeteredPercent =
      totalIncoming > 0 ? roundMetric((unmeteredAmount / totalIncoming) * 100, 1) : null;
  } else if (isDepartmentFiltered && residualsByParent.length > 0) {
    unmeteredAmount = unallocatedLeafTotal;
    const deptNode = nodeMap.get(departmentFilter);
    unmeteredPercent =
      deptNode?.usableValue && deptNode.usableValue > 0
        ? roundMetric((unallocatedLeafTotal / deptNode.usableValue) * 100, 1)
        : null;
  }

  // Department ranking across base drill-down scope (before department filter hides siblings).
  const allDepartmentNodes = [...nodeMap.values()].filter(
    (node) => baseScopeIds.has(node.id) && node.level === "department",
  );
  const rankingDeptNodes = allDepartmentNodes.filter((node) =>
    departmentFilter && departmentFilter !== "all" ? node.id === departmentFilter : true,
  );
  const fullPlantIncoming =
    [...nodeMap.values()]
      .filter((node) => baseScopeIds.has(node.id) && node.parentRefs.length === 0)
      .reduce((sum, node) => sum + (node.usableValue ?? 0), 0) || totalAllocated;

  const departmentRanking = rankingDeptNodes
    .map((dept) => ({
      id: dept.id,
      name: dept.name,
      meterId: dept.meterId,
      value: dept.usableValue,
      rawValue: dept.rawValue,
      unit: mode,
      qualityStatus: dept.qualityStatus,
      percent:
        dept.usableValue !== null && fullPlantIncoming && fullPlantIncoming > 0
          ? roundMetric((dept.usableValue / fullPlantIncoming) * 100, 1)
          : null,
    }))
    .sort((left, right) => {
      if (left.value === null && right.value === null) {
        return left.name.localeCompare(right.name);
      }
      if (left.value === null) return 1;
      if (right.value === null) return -1;
      return right.value - left.value;
    });

  const topDepartments = departmentRanking
    .filter((dept) => dept.value !== null)
    .slice(0, 3);

  const availableDepartments = allDepartmentNodes
    .map((dept) => ({ id: dept.id, name: dept.name }))
    .sort((a, b) => a.name.localeCompare(b.name));

  // Search matches (by node name or meter ID across visible nodes).
  const normalizedSearch = searchQuery.trim().toLowerCase();
  const searchMatches = normalizedSearch
    ? [...nodeMap.values()]
        .filter(
          (node) =>
            visibleNodeIds.has(node.id) &&
            (`${node.name} ${node.meterId ?? ""}`.toLowerCase().includes(normalizedSearch)),
        )
        .map((node) => node.id)
    : [];

  // Assemble Sankey nodes & links.
  const candidateNodes = [
    ...[...nodeMap.values()].filter((node) => visibleNodeIds.has(node.id)),
    ...syntheticNodes,
  ].sort((a, b) => {
    const rankA = FLOW_LEVEL_ORDER.indexOf(a.level);
    const rankB = FLOW_LEVEL_ORDER.indexOf(b.level);
    const normA = rankA === -1 ? FLOW_LEVEL_ORDER.length : rankA;
    const normB = rankB === -1 ? FLOW_LEVEL_ORDER.length : rankB;
    if (normA !== normB) return normA - normB;
    const sortRankA = a.isUnallocated || a.isEquipmentResidual ? 1 : 0;
    const sortRankB = b.isUnallocated || b.isEquipmentResidual ? 1 : 0;
    if (sortRankA !== sortRankB) return sortRankA - sortRankB;
    return (b.usableValue ?? -1) - (a.usableValue ?? -1);
  });

  const connectedNodeIds = new Set();
  for (const link of rawLinks) {
    connectedNodeIds.add(link.sourceId);
    connectedNodeIds.add(link.targetId);
  }

  const sankeyNodes = candidateNodes
    .filter((node) => connectedNodeIds.has(node.id))
    .map((node) => {
      const baseDenominator = totalIncoming && totalIncoming > 0 ? totalIncoming : 1;
      const percent =
        node.usableValue !== null && totalIncoming && totalIncoming > 0
          ? roundMetric((node.usableValue / baseDenominator) * 100, 1)
          : null;
      const primaryParentId = node.parentRefs?.[0]?.sourceId ?? node.parentId ?? null;
      const primaryParentName = primaryParentId
        ? nodeMap.get(primaryParentId)?.name ?? null
        : null;

      return {
        id: node.id,
        name: node.name,
        level: node.level,
        actualLevel: node.actualLevel ?? node.level,
        levelLabel: FLOW_LEVEL_LABELS[node.actualLevel ?? node.level] ?? node.level,
        meterId: node.meterId ?? null,
        category: node.category,
        qualityStatus: node.qualityStatus,
        value: node.usableValue,
        measuredValue: node.usableValue,
        unit: mode,
        percent,
        parentName: primaryParentName,
        isUnallocated: Boolean(node.isUnallocated),
        residualOrigins: node.residualOrigins ?? null,
        hasChildren:
          !node.isUnallocated &&
          (childrenByParent.get(node.id) ?? []).some((id) =>
            filteredScopeIds.has(id),
          ),
      };
    });

  const indexById = new Map(sankeyNodes.map((node, index) => [node.id, index]));
  const sankeyLinks = rawLinks
    .filter((link) => indexById.has(link.sourceId) && indexById.has(link.targetId))
    .map((link) => {
      const sourceNode = sankeyNodes[indexById.get(link.sourceId)];
      const targetNode = sankeyNodes[indexById.get(link.targetId)];
      return {
        source: indexById.get(link.sourceId),
        target: indexById.get(link.targetId),
        sourceId: link.sourceId,
        targetId: link.targetId,
        sourceName: sourceNode.name,
        targetName: targetNode.name,
        value: link.value,
        unit: mode,
        percentOfTotal:
          totalIncoming && totalIncoming > 0
            ? roundMetric((link.value / totalIncoming) * 100, 1)
            : null,
        percentOfSource:
          sourceNode.measuredValue && sourceNode.measuredValue > 0
            ? roundMetric((link.value / sourceNode.measuredValue) * 100, 1)
            : null,
        isUnallocated: Boolean(link.isUnallocated),
        isIncomplete: Boolean(link.isIncomplete),
        originParentName: link.originParentName ?? null,
      };
    });

  // Compute path highlights for either explicit selectedNodeId or unique search match.
  const effectiveHighlightId =
    selectedNodeId && indexById.has(selectedNodeId)
      ? selectedNodeId
      : searchMatches.length === 1 && indexById.has(searchMatches[0])
        ? searchMatches[0]
        : null;

  const highlightNodeIds = new Set();
  const highlightLinkKeys = new Set();

  if (effectiveHighlightId) {
    if (
      effectiveHighlightId === unallocatedNodeId ||
      effectiveHighlightId === equipResidualNodeId
    ) {
      highlightNodeIds.add(effectiveHighlightId);
      for (const link of sankeyLinks) {
        if (link.targetId === effectiveHighlightId) {
          highlightNodeIds.add(link.sourceId);
          highlightLinkKeys.add(`${link.sourceId}->${link.targetId}`);
        }
      }
    } else {
      const ancestors = collectAncestorIds(effectiveHighlightId, parentsByChild);
      const descendants = collectDescendantIds(effectiveHighlightId, childrenByParent);
      for (const id of ancestors) highlightNodeIds.add(id);
      for (const id of descendants) highlightNodeIds.add(id);

      for (const link of sankeyLinks) {
        if (link.isUnallocated && descendants.has(link.sourceId)) {
          highlightNodeIds.add(link.targetId);
          highlightLinkKeys.add(`${link.sourceId}->${link.targetId}`);
          continue;
        }
        const touches =
          (ancestors.has(link.sourceId) && ancestors.has(link.targetId)) ||
          (descendants.has(link.sourceId) && descendants.has(link.targetId));
        if (touches) {
          highlightLinkKeys.add(`${link.sourceId}->${link.targetId}`);
        }
      }
    }
  } else if (searchMatches.length > 1) {
    for (const matchId of searchMatches) {
      if (indexById.has(matchId)) {
        highlightNodeIds.add(matchId);
      }
    }
  }

  const hasNegativeBalance = reconciliationIssues.some(
    (issue) => issue.type === "negative_balance",
  );
  const hasUnavailableNodes =
    qualityCounts.missing + qualityCounts.invalid + qualityCounts.offline > 0;
  const hasStaleNodes = qualityCounts.stale > 0;

  let completenessStatus = "complete";
  if (validNodeReadings.length === 0) {
    completenessStatus = "unavailable";
  } else if (hasUnavailableNodes) {
    completenessStatus = "incomplete";
  } else if (hasStaleNodes) {
    completenessStatus = "partial_stale";
  }

  let reconciliationStatus = "reconciled";
  if (hasNegativeBalance) {
    reconciliationStatus = "negative_imbalance";
  } else if (
    reconciliationIssues.some(
      (i) => i.type === "incomplete_downstream" || i.type === "unavailable_parent",
    )
  ) {
    reconciliationStatus = "incomplete_data";
  } else if (unallocatedLeafTotal > reconciliationTolerance) {
    reconciliationStatus = "unallocated_present";
  }

  const latestTimestamp = validNodeReadings.reduce(
    (latest, r) => (r.timestamp && (!latest || r.timestamp > latest) ? r.timestamp : latest),
    null,
  );

  return {
    status: sankeyLinks.length > 0 ? "ready" : "empty",
    mode,
    unit: mode,
    depth: activeDepth,
    visibleLevels: visibleLevelsList,
    sankeyData: {
      nodes: sankeyNodes,
      links: sankeyLinks,
    },
    summary: {
      totalIncoming,
      totalAllocated,
      unmeteredAmount,
      unmeteredPercent,
      completenessStatus,
      qualityCounts,
      unitMismatchCount,
    },
    reconciliation: {
      status: reconciliationStatus,
      hasNegativeBalance,
      issues: reconciliationIssues,
      residualsByParent,
    },
    topDepartments,
    departmentRanking,
    availableDepartments,
    breadcrumbs,
    highlight: {
      nodeIds: highlightNodeIds,
      linkKeys: highlightLinkKeys,
      activeNodeId: effectiveHighlightId,
    },
    searchMatches,
    snapshotTimestamp: latestTimestamp,
    unavailableReason: null,
  };
}

/**
 * Deterministic column-aligned Sankey SVG geometry calculator.
 * Guarantees:
 * - Explicit column alignment by hierarchy tier with header labels
 * - Minimum node slot height so 2-line node labels NEVER collide vertically
 * - Non-scrolling parent-fitted SVG height (no clipped nodes or tiny overlapping rows)
 */
export function computeSankeyLayout({
  sankeyData,
  width = 1120,
  nodeWidth = 14,
  minNodeHeight = 36,
  nodePadding = 14,
  headerHeight = 34,
  paddingTop = 12,
  paddingBottom = 18,
  paddingLeft = 18,
  paddingRight = 205,
}) {
  const nodes = sankeyData?.nodes ?? [];
  const links = sankeyData?.links ?? [];
  if (nodes.length === 0 || links.length === 0) {
    return { width, height: 0, columns: [], nodes: [], links: [] };
  }

  // Order visible tier columns cleanly from left to right.
  const presentLevels = FLOW_LEVEL_ORDER.filter((lvl) =>
    nodes.some((node) => node.level === lvl),
  );
  const columnIndexByLevel = new Map(
    presentLevels.map((lvl, index) => [lvl, index]),
  );

  const columnCount = Math.max(1, presentLevels.length);
  const innerWidth = Math.max(300, width - paddingLeft - paddingRight - nodeWidth);
  const colStep = columnCount > 1 ? innerWidth / (columnCount - 1) : 0;

  const nodesByCol = presentLevels.map(() => []);
  const nodeCopies = nodes.map((node) => {
    const colIndex = columnIndexByLevel.get(node.level) ?? 0;
    const copy = {
      ...node,
      colIndex,
      inLinks: [],
      outLinks: [],
    };
    nodesByCol[colIndex].push(copy);
    return copy;
  });

  links.forEach((link, idx) => {
    const src = nodeCopies[link.source];
    const tgt = nodeCopies[link.target];
    if (!src || !tgt) return;
    src.outLinks.push(idx);
    tgt.inLinks.push(idx);
  });

  // Sort nodes inside each column: primary nodes descending by measured value, unallocated last.
  nodesByCol.forEach((colNodes) => {
    colNodes.sort((a, b) => {
      const rankA = Boolean(a.isUnallocated || a.isEquipmentResidual);
      const rankB = Boolean(b.isUnallocated || b.isEquipmentResidual);
      if (rankA !== rankB) {
        return rankA ? 1 : -1;
      }
      return (b.measuredValue ?? 0) - (a.measuredValue ?? 0);
    });
  });

  // Compute common vertical scale (pxPerUnit) + per-node height reserving at least minNodeHeight
  // so no node bar or 2-line label ever collides with adjacent nodes in the same column.
  const baseBodyHeight = 360;
  const maxColSum = Math.max(
    1,
    ...nodesByCol.map((colNodes) =>
      colNodes.reduce((sum, n) => sum + Math.max(0, n.measuredValue ?? 0), 0),
    ),
  );
  const pxPerUnit = baseBodyHeight / maxColSum;

  const columnHeights = nodesByCol.map((colNodes) => {
    const totalNodeH = colNodes.reduce(
      (sum, n) => sum + Math.max(minNodeHeight, (n.measuredValue ?? 0) * pxPerUnit),
      0,
    );
    return totalNodeH + Math.max(0, colNodes.length - 1) * nodePadding;
  });

  const bodyHeight = Math.max(300, ...columnHeights);
  const totalHeight = headerHeight + paddingTop + bodyHeight + paddingBottom;

  // Position nodes vertically centered or cleanly distributed inside each column.
  nodesByCol.forEach((colNodes, colIndex) => {
    const x = paddingLeft + colIndex * colStep;
    const colUsed = columnHeights[colIndex];
    // Distribute excess vertical space evenly so balanced sparse columns don't bunch at top.
    const extraSpace = Math.max(0, bodyHeight - colUsed);
    const effectiveGap =
      colNodes.length > 1
        ? nodePadding + Math.min(28, extraSpace / (colNodes.length - 1))
        : 0;
    const adjustedHeight =
      colNodes.reduce(
        (sum, n) => sum + Math.max(minNodeHeight, (n.measuredValue ?? 0) * pxPerUnit),
        0,
      ) +
      Math.max(0, colNodes.length - 1) * effectiveGap;
    let cursorY =
      headerHeight + paddingTop + Math.max(0, (bodyHeight - adjustedHeight) / 2);

    colNodes.forEach((node) => {
      const h = Math.max(minNodeHeight, (node.measuredValue ?? 0) * pxPerUnit);
      node.x = roundMetric(x, 1);
      node.y = roundMetric(cursorY, 1);
      node.width = nodeWidth;
      node.height = roundMetric(h, 1);
      cursorY += h + effectiveGap;
    });
  });

  // Compute proportional ribbon thickness & non-overlapping vertical port offsets on each node.
  const laidOutLinks = links.map((link) => ({
    ...link,
    sourceNode: nodeCopies[link.source],
    targetNode: nodeCopies[link.target],
    thickness: Math.max(2, roundMetric((link.value ?? 0) * pxPerUnit, 1)),
  }));

  nodeCopies.forEach((node) => {
    const totalOutValue = node.outLinks.reduce(
      (sum, idx) => sum + (laidOutLinks[idx]?.value ?? 0),
      0,
    );
    const totalInValue = node.inLinks.reduce(
      (sum, idx) => sum + (laidOutLinks[idx]?.value ?? 0),
      0,
    );

    const outScale =
      totalOutValue > 0
        ? Math.min(node.height, Math.max(node.height * 0.85, totalOutValue * pxPerUnit)) /
          totalOutValue
        : 0;
    const inScale =
      totalInValue > 0
        ? Math.min(node.height, Math.max(node.height * 0.85, totalInValue * pxPerUnit)) /
          totalInValue
        : 0;

    // Sort outgoing links by target Y and incoming links by source Y to eliminate ribbon crossings!
    node.outLinks.sort(
      (a, b) => (laidOutLinks[a].targetNode?.y ?? 0) - (laidOutLinks[b].targetNode?.y ?? 0),
    );
    node.inLinks.sort(
      (a, b) => (laidOutLinks[a].sourceNode?.y ?? 0) - (laidOutLinks[b].sourceNode?.y ?? 0),
    );

    const outTotalPx = totalOutValue * outScale;
    let sy = node.y + Math.max(0, (node.height - outTotalPx) / 2);
    node.outLinks.forEach((idx) => {
      const link = laidOutLinks[idx];
      const h = Math.max(2, (link.value ?? 0) * outScale);
      link.sourceX = roundMetric(node.x + node.width, 1);
      link.sourceY = roundMetric(sy + h / 2, 1);
      link.linkWidth = roundMetric(h, 1);
      sy += h;
    });

    const inTotalPx = totalInValue * inScale;
    let ty = node.y + Math.max(0, (node.height - inTotalPx) / 2);
    node.inLinks.forEach((idx) => {
      const link = laidOutLinks[idx];
      const h = Math.max(2, (link.value ?? 0) * inScale);
      link.targetX = roundMetric(node.x, 1);
      link.targetY = roundMetric(ty + h / 2, 1);
      // Use minimum port band or weighted ribbon width smoothly.
      link.linkWidth = roundMetric(Math.min(link.linkWidth ?? h, Math.max(2, h)), 1);
      ty += h;
    });
  });

  const columns = presentLevels.map((level, colIndex) => {
    const x = roundMetric(paddingLeft + colIndex * colStep, 1);
    return {
      level,
      label: FLOW_LEVEL_LABELS[level] ?? level,
      shortLabel:
        level === "source"
          ? "Incoming Sources"
          : level === "incomer"
            ? "Transformers / Incomers"
            : level === "feeder"
              ? "Main Feeders"
              : level === "department"
                ? "Departments"
                : "Equipment / Lines",
      x,
      colIndex,
      isLast: colIndex === presentLevels.length - 1,
    };
  });

  return {
    width,
    height: Math.ceil(totalHeight),
    columns,
    nodes: nodeCopies,
    links: laidOutLinks,
  };
}

