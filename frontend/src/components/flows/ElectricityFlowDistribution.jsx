import { useMemo, useState } from "react";
import { Zap } from "lucide-react";
import {
  getElectricityFlowDataset,
  getFlowDemoDateBounds,
} from "../../data/mock/electricityFlowData";
import { buildElectricityFlowModel } from "../../utils/electricityFlow";
import { formatTimestamp } from "../../utils/formatters";
import ElectricityFlowFilters from "./ElectricityFlowFilters";
import {
  ElectricityFlowInsights,
  ElectricityFlowSummaryStrip,
} from "./ElectricityFlowSummary";
import ElectricitySankeyChart from "./ElectricitySankeyChart";
import "./ElectricityFlowDistribution.css";

function mapReportingPeriodToFlowPeriod(reportingPeriod) {
  if (reportingPeriod === "Week") return "This Week";
  if (reportingPeriod === "Month") return "This Month";
  return "Today";
}

function getDefaultFlowDepth() {
  if (typeof window !== "undefined" && window.innerWidth <= 680) {
    return "feeder";
  }
  return "department";
}

function ElectricityFlowDistribution({
  selectedPlant,
  reportingPeriod = "Today",
}) {
  const dateBounds = useMemo(() => getFlowDemoDateBounds(), []);
  const initialPeriod = mapReportingPeriodToFlowPeriod(reportingPeriod);
  const [period, setPeriod] = useState(initialPeriod);
  const [customRange, setCustomRange] = useState({
    startDate: dateBounds.minDate,
    endDate: dateBounds.maxDate,
  });
  const [mode, setMode] = useState("kWh");
  const [depth, setDepth] = useState(getDefaultFlowDepth);
  const [departmentFilter, setDepartmentFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [focusNodeId, setFocusNodeId] = useState(null);
  const [selectedNodeId, setSelectedNodeId] = useState(null);

  const dataset = useMemo(
    () =>
      getElectricityFlowDataset({
        plantId: selectedPlant,
        period,
        mode,
        customRange,
      }),
    [selectedPlant, period, mode, customRange],
  );

  const model = useMemo(
    () =>
      buildElectricityFlowModel({
        hierarchy: dataset.hierarchy,
        readings: dataset.readings,
        mode,
        depth,
        reconciliationTolerance: dataset.reconciliationTolerance,
        focusNodeId,
        selectedNodeId,
        departmentFilter,
        searchQuery,
      }),
    [
      dataset,
      mode,
      depth,
      focusNodeId,
      selectedNodeId,
      departmentFilter,
      searchQuery,
    ],
  );

  const selectedNodeName =
    model.sankeyData.nodes.find((node) => node.id === selectedNodeId)?.name ?? null;

  const hasActiveSelection = Boolean(
    selectedNodeId ||
      focusNodeId ||
      departmentFilter !== "all" ||
      searchQuery.trim() ||
      depth !== "department" ||
      period !== "Today" ||
      mode !== "kWh",
  );

  function handlePeriodChange(nextPeriod) {
    setPeriod(nextPeriod);
    setSelectedNodeId(null);
  }

  function handleCustomRangeChange(nextRange) {
    setCustomRange(nextRange);
    setSelectedNodeId(null);
  }

  function handleModeChange(nextMode) {
    setMode(nextMode);
    setSelectedNodeId(null);
  }

  function handleDepthChange(nextDepth) {
    setDepth(nextDepth);
    setSelectedNodeId(null);
  }

  function handleDepartmentFilterChange(nextDept) {
    setDepartmentFilter(nextDept);
    setSelectedNodeId(null);
    if (nextDept !== "all" && (depth === "plant" || depth === "feeder")) {
      setDepth("department");
    }
  }

  function handleSearchQueryChange(nextQuery) {
    setSearchQuery(nextQuery);
    setSelectedNodeId(null);
  }

  function handleDrillDown(nextFocusNodeId) {
    setFocusNodeId(nextFocusNodeId);
    setSelectedNodeId(null);
    setDepartmentFilter("all");
  }

  function handleReset() {
    setPeriod("Today");
    setCustomRange({
      startDate: dateBounds.minDate,
      endDate: dateBounds.maxDate,
    });
    setMode("kWh");
    setDepth("department");
    setDepartmentFilter("all");
    setSearchQuery("");
    setFocusNodeId(null);
    setSelectedNodeId(null);
  }

  return (
    <section
      id="electricity-flow-distribution"
      className="electricity-panel flow-distribution-section"
      aria-labelledby="electricity-flow-title"
    >
      {/* A. Section heading */}
      <div className="electricity-panel-heading flow-distribution-heading">
        <div>
          <p className="electricity-kicker">
            ELECTRICITY FLOW DISTRIBUTION · HIERARCHY SANKEY
          </p>
          <h2 id="electricity-flow-title">Electricity flow distribution</h2>
          <p className="panel-description">
            Follow how electricity enters {selectedPlant}, flows through
            transformers and main feeders, and reaches consuming departments and
            equipment without double counting (
            {dataset.window.startDate && dataset.window.endDate
              ? `${dataset.window.startDate} to ${dataset.window.endDate}`
              : period}
            {dataset.snapshotTimestamp
              ? ` · Snapshot ${formatTimestamp(dataset.snapshotTimestamp)}`
              : ""}
            ).
          </p>
        </div>
        <span className="flow-demo-badge">
          <Zap size={13} aria-hidden="true" />
          DEMO · SYNTHETIC DATA
        </span>
      </div>

      {/* B. Filter toolbar */}
      <ElectricityFlowFilters
        period={period}
        onPeriodChange={handlePeriodChange}
        customRange={customRange}
        onCustomRangeChange={handleCustomRangeChange}
        dateBounds={dateBounds}
        mode={mode}
        onModeChange={handleModeChange}
        depth={depth}
        onDepthChange={handleDepthChange}
        departmentFilter={departmentFilter}
        onDepartmentFilterChange={handleDepartmentFilterChange}
        availableDepartments={model.availableDepartments}
        searchQuery={searchQuery}
        onSearchQueryChange={handleSearchQueryChange}
        breadcrumbs={model.breadcrumbs}
        onDrillDown={handleDrillDown}
        selectedNodeName={selectedNodeName}
        hasActiveSelection={hasActiveSelection}
        onReset={handleReset}
      />

      {/* C. Summary KPI strip */}
      <ElectricityFlowSummaryStrip model={model} />

      {/* D. Main full-width Sankey visualization */}
      <ElectricitySankeyChart
        model={model}
        selectedNodeId={selectedNodeId}
        onSelectNode={setSelectedNodeId}
        onDrillDown={handleDrillDown}
      />

      {/* E. Detailed insights (Consolidated Department Ranking + Expandable Reconciliation Details) */}
      <ElectricityFlowInsights
        model={model}
        selectedNodeId={selectedNodeId}
        onSelectNode={setSelectedNodeId}
        onDrillDown={handleDrillDown}
      />

      <p className="flow-disclaimer-note">
        Illustrative DEMO hierarchy and synthetic readings only. Actual plant
        meter relationships, unallocated thresholds, and reconciliation rules
        require electrical team approval.
      </p>
    </section>
  );
}

export default ElectricityFlowDistribution;
