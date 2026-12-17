import { useMemo } from "react";
import { ArrowRight, GitBranch } from "lucide-react";
import { getElectricityFlowDataset } from "../../data/mock/electricityFlowData";
import { buildElectricityFlowModel } from "../../utils/electricityFlow";
import { formatNumber } from "../../utils/formatters";
import "./ElectricityFlowDistribution.css";

function mapOverviewPeriodToFlowPeriod(reportingPeriod) {
  if (reportingPeriod === "Week") return "This Week";
  if (reportingPeriod === "Month") return "This Month";
  return "Today";
}

function ElectricityFlowPreview({
  selectedPlant,
  reportingPeriod = "Today",
  onOpenFlowView,
}) {
  const flowPeriod = mapOverviewPeriodToFlowPeriod(reportingPeriod);
  const model = useMemo(() => {
    const dataset = getElectricityFlowDataset({
      plantId: selectedPlant,
      period: flowPeriod,
      mode: "kWh",
    });
    return buildElectricityFlowModel({
      hierarchy: dataset.hierarchy,
      readings: dataset.readings,
      mode: "kWh",
      reconciliationTolerance: dataset.reconciliationTolerance,
    });
  }, [selectedPlant, flowPeriod]);

  const { summary, topDepartments, unit } = model;

  return (
    <section
      className="flow-overview-preview"
      aria-labelledby="flow-overview-preview-heading"
    >
      <div className="flow-preview-header">
        <div>
          <p className="section-kicker">
            <GitBranch size={12} aria-hidden="true" />
            ELECTRICITY DISTRIBUTION · DEMO
          </p>
          <h2 id="flow-overview-preview-heading">
            Power &amp; energy flow summary ({selectedPlant} · {flowPeriod})
          </h2>
        </div>
        <div className="flow-preview-actions">
          <span className="sample-tag">Illustrative Demo</span>
          <button
            type="button"
            className="flow-preview-link"
            onClick={onOpenFlowView}
          >
            Open Sankey flow
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="flow-preview-body">
        <div className="flow-preview-metrics">
          <article>
            <span>Incoming energy</span>
            <strong>
              {summary.totalIncoming === null
                ? "Unavailable"
                : `${formatNumber(summary.totalIncoming, 0)} ${unit}`}
            </strong>
          </article>
          <article>
            <span>Allocated (departments)</span>
            <strong>
              {summary.totalAllocated === null
                ? "Unavailable"
                : `${formatNumber(summary.totalAllocated, 0)} ${unit}`}
            </strong>
          </article>
          <article>
            <span>Unmetered / unallocated</span>
            <strong>
              {summary.unmeteredAmount === null
                ? "Unavailable"
                : `${formatNumber(summary.unmeteredAmount, 0)} ${unit}`}
              {summary.unmeteredPercent !== null && (
                <small> ({formatNumber(summary.unmeteredPercent, 1)}%)</small>
              )}
            </strong>
          </article>
        </div>

        <div className="flow-preview-depts">
          <span className="flow-preview-sublabel">Top consuming departments</span>
          {topDepartments.length > 0 ? (
            <div className="flow-preview-dept-chips">
              {topDepartments.map((dept, index) => (
                <div key={dept.id} className="flow-preview-chip">
                  <span>
                    {index + 1}. {dept.name}
                  </span>
                  <strong>
                    {formatNumber(dept.value, 0)} {unit}
                    {dept.percent !== null && ` · ${formatNumber(dept.percent, 1)}%`}
                  </strong>
                </div>
              ))}
            </div>
          ) : (
            <p className="flow-empty-note">No valid department flow breakdown available.</p>
          )}
        </div>
      </div>
    </section>
  );
}

export default ElectricityFlowPreview;
