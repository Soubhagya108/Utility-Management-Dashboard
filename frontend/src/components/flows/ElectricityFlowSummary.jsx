import { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight } from "lucide-react";
import { FLOW_LEVEL_LABELS } from "../../data/mock/electricityFlowData";
import { formatNumber } from "../../utils/formatters";
import QualityStatusBadge from "../common/QualityStatusBadge";

const COMPLETENESS_LABELS = {
  complete: { label: "Complete (all meters valid)", tone: "valid" },
  partial_stale: { label: "Partial (stale readings present)", tone: "stale" },
  incomplete: { label: "Incomplete (missing / offline)", tone: "missing" },
  unavailable: { label: "Unavailable", tone: "invalid" },
  unsynchronized: { label: "Unsynchronized timestamps", tone: "invalid" },
  unit_mismatch: { label: "Unit mismatch excluded", tone: "invalid" },
  empty: { label: "No flow data", tone: "missing" },
};

function formatValueOrUnavailable(value, unit, digits = 1) {
  if (value === null || value === undefined) {
    return "Unavailable";
  }
  return `${formatNumber(value, digits)} ${unit}`;
}

export function ElectricityFlowSummaryStrip({ model }) {
  const { summary, reconciliation, unit } = model;
  const completenessMeta =
    COMPLETENESS_LABELS[summary.completenessStatus] ?? COMPLETENESS_LABELS.incomplete;
  const isEnergy = unit === "kWh";

  return (
    <div className="flow-kpi-strip" role="region" aria-label="Electricity flow key totals">
      <article className="flow-stat-card">
        <span>{isEnergy ? "Total incoming energy" : "Total incoming power"}</span>
        <strong>{formatValueOrUnavailable(summary.totalIncoming, unit)}</strong>
        <small>Authorized top-level incoming supply</small>
      </article>

      <article className="flow-stat-card">
        <span>{isEnergy ? "Total allocated consumption" : "Total allocated load"}</span>
        <strong>{formatValueOrUnavailable(summary.totalAllocated, unit)}</strong>
        <small>Calculated without parent-child double counting</small>
      </article>

      <article
        className={`flow-stat-card${reconciliation.hasNegativeBalance ? " is-negative" : ""}`}
      >
        <span>{isEnergy ? "Unmetered / unallocated energy" : "Unmetered / unallocated power"}</span>
        <strong>{formatValueOrUnavailable(summary.unmeteredAmount, unit)}</strong>
        <small>
          {summary.unmeteredPercent === null
            ? "Reconciliation share unavailable"
            : `${formatNumber(summary.unmeteredPercent, 1)}% of incoming supply`}
        </small>
      </article>

      <article className="flow-stat-card">
        <span>Data completeness</span>
        <div className="flow-completeness-badge-row">
          <QualityStatusBadge status={completenessMeta.tone} />
          <strong>{completenessMeta.label}</strong>
        </div>
        <small>
          Valid {summary.qualityCounts.valid} · Stale {summary.qualityCounts.stale} · Missing{" "}
          {summary.qualityCounts.missing + summary.qualityCounts.offline + summary.qualityCounts.invalid}
        </small>
      </article>
    </div>
  );
}

export function ElectricityFlowInsights({
  model,
  selectedNodeId,
  onSelectNode,
  onDrillDown,
}) {
  const [reconExpanded, setReconExpanded] = useState(
    () => model.reconciliation.hasNegativeBalance,
  );
  const { summary, reconciliation, topDepartments, departmentRanking, unit } = model;

  const qualityEntries = [
    { key: "valid", label: "Valid", count: summary.qualityCounts.valid },
    { key: "stale", label: "Stale", count: summary.qualityCounts.stale },
    { key: "missing", label: "Missing", count: summary.qualityCounts.missing },
    { key: "invalid", label: "Invalid", count: summary.qualityCounts.invalid },
    { key: "offline", label: "Offline", count: summary.qualityCounts.offline },
  ];

  const topThreeIds = new Set(topDepartments.map((d) => d.id));

  return (
    <div className="flow-insights-grid" aria-label="Detailed flow insights">
      {/* Consolidated Department Ranking (highlighting Top 3 consumers without duplicate tables) */}
      <section className="flow-insight-card" aria-labelledby="flow-dept-ranking-title">
        <div className="flow-insight-header">
          <div>
            <h3 id="flow-dept-ranking-title">Department-wise consumption ranking</h3>
            <p className="flow-insight-subtitle">
              Top 3 consumers are badged #1–#3. Click a department to highlight its flow path.
            </p>
          </div>
          <span className="flow-ranking-unit">
            {departmentRanking.length} areas · {unit}
          </span>
        </div>

        {topDepartments.length > 0 && (
          <div className="flow-top-strip" aria-label="Top three consuming departments">
            {topDepartments.map((dept, index) => (
              <div key={dept.id} className="flow-top-chip">
                <span className="flow-rank-pill">#{index + 1}</span>
                <span className="flow-top-chip-name">{dept.name}</span>
                <strong>{formatNumber(dept.percent ?? 0, 1)}%</strong>
              </div>
            ))}
          </div>
        )}

        {departmentRanking.length > 0 ? (
          <div className="flow-dept-bars">
            {departmentRanking.map((dept, index) => {
              const isTopThree = topThreeIds.has(dept.id) && dept.value !== null;
              const barPercent =
                dept.percent !== null ? Math.min(100, Math.max(2, dept.percent)) : 0;

              return (
                <button
                  key={dept.id}
                  type="button"
                  className={`flow-dept-row${selectedNodeId === dept.id ? " selected" : ""}`}
                  onClick={() => onSelectNode(dept.id === selectedNodeId ? null : dept.id)}
                >
                  <div className="flow-dept-row-top">
                    <span className="flow-dept-name-wrap">
                      <span className={`flow-rank-num${isTopThree ? " is-top" : ""}`}>
                        {index + 1}
                      </span>
                      <span className="flow-dept-name">{dept.name}</span>
                    </span>
                    <span className="flow-dept-meta">
                      {dept.qualityStatus !== "valid" && (
                        <QualityStatusBadge status={dept.qualityStatus} />
                      )}
                      <strong>
                        {dept.value === null
                          ? "Unavailable"
                          : `${formatNumber(dept.value, 1)} ${unit}`}
                      </strong>
                      {dept.percent !== null && (
                        <small>({formatNumber(dept.percent, 1)}%)</small>
                      )}
                    </span>
                  </div>
                  <div className="flow-dept-track" aria-hidden="true">
                    <div
                      className={`flow-dept-fill${isTopThree ? " is-top" : ""}`}
                      style={{ width: `${barPercent}%` }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="flow-empty-note">
            Department ranking appears when department-level meters are visible in the current scope.
          </p>
        )}
      </section>

      {/* Expandable Reconciliation & Data Quality Details */}
      <section className="flow-insight-card" aria-labelledby="flow-recon-title">
        <div className="flow-insight-header">
          <div>
            <h3 id="flow-recon-title">Reconciliation &amp; data-quality details</h3>
            <p className="flow-insight-subtitle">
              Tracks exact parent origin of unallocated consumption and meter status health.
            </p>
          </div>
          <button
            type="button"
            className="flow-expand-toggle"
            aria-expanded={reconExpanded}
            onClick={() => setReconExpanded((current) => !current)}
          >
            {reconExpanded ? (
              <>
                <ChevronDown size={14} aria-hidden="true" />
                Hide breakdown
              </>
            ) : (
              <>
                <ChevronRight size={14} aria-hidden="true" />
                Show parent breakdown ({reconciliation.residualsByParent.length})
              </>
            )}
          </button>
        </div>

        <div className="flow-quality-breakdown">
          {qualityEntries.map((entry) => (
            <span key={entry.key} className={`flow-q-chip is-${entry.key}`}>
              {entry.label}: <strong>{entry.count}</strong>
            </span>
          ))}
        </div>

        {reconciliation.issues.length > 0 ? (
          <div
            className={`flow-reconciliation-box${reconciliation.hasNegativeBalance ? " is-error" : " is-warning"}`}
            role="alert"
          >
            <div className="flow-recon-heading">
              <AlertTriangle size={16} aria-hidden="true" />
              <strong>
                {reconciliation.hasNegativeBalance
                  ? "Negative reconciliation balance detected"
                  : "Incomplete downstream meter notice"}
              </strong>
            </div>
            <ul>
              {reconciliation.issues.map((issue, index) => (
                <li key={`${issue.type}:${issue.nodeId ?? index}`}>{issue.message}</li>
              ))}
            </ul>
          </div>
        ) : (
          model.status === "ready" && (
            <div className="flow-reconciliation-ok">
              <CheckCircle2 size={15} aria-hidden="true" />
              <span>
                All valid parent and child tiers reconcile within tolerance; residuals are
                explicitly attributed by parent origin below.
              </span>
            </div>
          )
        )}

        {reconExpanded && (
          <div className="flow-recon-table-wrap">
            {reconciliation.residualsByParent.length > 0 ? (
              <table className="flow-recon-table">
                <thead>
                  <tr>
                    <th>Parent node</th>
                    <th>Tier</th>
                    <th>Measured</th>
                    <th>Metered children</th>
                    <th>Unallocated</th>
                  </tr>
                </thead>
                <tbody>
                  {reconciliation.residualsByParent.map((item) => (
                    <tr key={item.parentId}>
                      <td>
                        <button
                          type="button"
                          className="flow-recon-parent-link"
                          onClick={() => onDrillDown(item.parentId)}
                        >
                          {item.parentName}
                        </button>
                      </td>
                      <td>{FLOW_LEVEL_LABELS[item.parentLevel] ?? item.parentLevel}</td>
                      <td>
                        {formatNumber(item.measuredParent, 1)} {unit}
                      </td>
                      <td>
                        {formatNumber(item.childrenSum, 1)} {unit}
                      </td>
                      <td>
                        <strong>
                          {formatNumber(item.residual, 1)} {unit}
                        </strong>{" "}
                        <small>
                          ({item.percentOfParent !== null ? `${formatNumber(item.percentOfParent, 1)}%` : "—"})
                        </small>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="flow-empty-note">
                No positive unallocated residuals above tolerance exist for visible parent nodes.
              </p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

export default ElectricityFlowSummaryStrip;
