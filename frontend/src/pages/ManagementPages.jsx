import { useMemo, useState } from "react";
import { CheckCircle2, FileDown, History, Pencil, Plus, Search } from "lucide-react";
import { plantData, periods } from "../data/mock/plantData";
import {
  baselinePeriods,
  baselineUtilities,
  getBaselines,
} from "../data/mock/baselineData";

const emptyBaselineDraft = (plant) => ({
  baselineId: "",
  baselineSeriesId: "",
  plant,
  utilityCategory: "Electricity",
  kpiName: "Energy consumption",
  area: "Plant-wide",
  equipment: "",
  baselineValue: "",
  engineeringUnit: "kWh",
  applicablePeriod: "Daily",
  methodology: "Fixed baseline",
  productionNormalizationFactor: "",
  performanceDirection: "lower",
  effectiveStartDate: new Date().toISOString().slice(0, 10),
  effectiveEndDate: "",
  thresholds: {
    normalMin: "",
    normalMax: "",
    warning: "",
    critical: "",
  },
  version: 1,
});

const emptyDemandDraft = (plant) => ({
  plant,
  contractDemandKva: "",
  integrationIntervalMinutes: "",
  warningUtilizationPercent: "",
  criticalUtilizationPercent: "",
  effectiveStartDate: new Date().toISOString().slice(0, 10),
  effectiveEndDate: "",
});

function formFromRecord(record) {
  return {
    ...record,
    equipment: record.equipment ?? "",
    productionNormalizationFactor: record.productionNormalizationFactor ?? "",
    thresholds: Object.fromEntries(
      ["normalMin", "normalMax", "warning", "critical"].map((key) => [
        key,
        record.thresholds?.[key] ?? "",
      ]),
    ),
  };
}

function numberOrNull(value) {
  if (value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : Number.NaN;
}

function validateBaselineDraft(draft) {
  const value = numberOrNull(draft.baselineValue);
  const thresholdValues = Object.fromEntries(
    Object.entries(draft.thresholds).map(([key, raw]) => [key, numberOrNull(raw)]),
  );
  const factor = numberOrNull(draft.productionNormalizationFactor);
  const errors = [];

  if (!draft.plant || !draft.utilityCategory || !draft.kpiName.trim()) {
    errors.push("Plant, utility and KPI are required.");
  }
  if (!Number.isFinite(value) || value < 0) {
    errors.push("Baseline value must be a non-negative number.");
  }
  if (!draft.engineeringUnit.trim()) {
    errors.push("Engineering unit is required.");
  }
  if (!draft.effectiveStartDate) {
    errors.push("Effective start date is required.");
  }
  if (
    draft.effectiveEndDate &&
    draft.effectiveEndDate < draft.effectiveStartDate
  ) {
    errors.push("Effective end date must be on or after the start date.");
  }
  if (
    draft.methodology === "Production-normalized baseline" &&
    (!Number.isFinite(factor) || factor <= 0)
  ) {
    errors.push("A positive production normalization factor is required.");
  }
  if (
    Object.values(thresholdValues).some(
      (threshold) => Number.isNaN(threshold) || (threshold !== null && threshold < 0),
    )
  ) {
    errors.push("Thresholds must be non-negative numbers.");
  }
  if (
    Number.isFinite(thresholdValues.normalMin) &&
    Number.isFinite(thresholdValues.normalMax) &&
    thresholdValues.normalMin > thresholdValues.normalMax
  ) {
    errors.push("Normal range minimum must not exceed its maximum.");
  }
  if (
    Number.isFinite(thresholdValues.warning) &&
    Number.isFinite(thresholdValues.critical) &&
    ((draft.performanceDirection === "lower" &&
      thresholdValues.warning > thresholdValues.critical) ||
      (draft.performanceDirection === "higher" &&
        thresholdValues.warning < thresholdValues.critical))
  ) {
    errors.push("Warning and critical thresholds are inconsistent with the performance direction.");
  }

  return {
    errors,
    value,
    factor,
    thresholds: thresholdValues,
  };
}

export function BaselineManagementPage({
  selectedPlant,
  baselineRecords,
  demandConfigurations,
  onSave,
  onApprove,
  onRevise,
  onSaveDemand,
  onApproveDemand,
}) {
  const [plantFilter, setPlantFilter] = useState(selectedPlant);
  const [utilityFilter, setUtilityFilter] = useState("All");
  const [draft, setDraft] = useState(null);
  const [formError, setFormError] = useState("");
  const [historySeries, setHistorySeries] = useState("");
  const [demandDraft, setDemandDraft] = useState(null);
  const [demandError, setDemandError] = useState("");
  const baselines = useMemo(() => getBaselines({
    records: baselineRecords,
    plant: plantFilter,
    utility: utilityFilter,
  }), [baselineRecords, plantFilter, utilityFilter]);

  function updateDraft(field, value) {
    setDraft((current) => ({ ...current, [field]: value }));
  }

  function updateThreshold(field, value) {
    setDraft((current) => ({
      ...current,
      thresholds: { ...current.thresholds, [field]: value },
    }));
  }

  function submitDraft(event) {
    event.preventDefault();
    const result = validateBaselineDraft(draft);
    if (result.errors.length) {
      setFormError(result.errors.join(" "));
      return;
    }

    onSave({
      ...draft,
      area: draft.area.trim() || "Plant-wide",
      equipment: draft.equipment.trim() || null,
      baselineValue: result.value,
      productionNormalizationFactor: result.factor,
      effectiveEndDate: draft.effectiveEndDate || null,
      thresholds: result.thresholds,
    });
    setDraft(null);
    setFormError("");
  }

  function submitDemandDraft(event) {
    event.preventDefault();
    const values = {
      contractDemandKva: numberOrNull(demandDraft.contractDemandKva),
      integrationIntervalMinutes: numberOrNull(demandDraft.integrationIntervalMinutes),
      warningUtilizationPercent: numberOrNull(demandDraft.warningUtilizationPercent),
      criticalUtilizationPercent: numberOrNull(demandDraft.criticalUtilizationPercent),
    };
    const errors = [];
    if (!Number.isFinite(values.contractDemandKva) || values.contractDemandKva <= 0) {
      errors.push("Contract demand must be greater than zero kVA.");
    }
    if (
      !Number.isFinite(values.integrationIntervalMinutes) ||
      values.integrationIntervalMinutes <= 0
    ) {
      errors.push("Demand integration interval must be greater than zero.");
    }
    if (
      (values.warningUtilizationPercent !== null &&
        (!Number.isFinite(values.warningUtilizationPercent) ||
          values.warningUtilizationPercent < 0)) ||
      (values.criticalUtilizationPercent !== null &&
        (!Number.isFinite(values.criticalUtilizationPercent) ||
          values.criticalUtilizationPercent < 0))
    ) {
      errors.push("Utilization thresholds must be non-negative percentages.");
    }
    if (
      Number.isFinite(values.warningUtilizationPercent) &&
      Number.isFinite(values.criticalUtilizationPercent) &&
      values.criticalUtilizationPercent <= values.warningUtilizationPercent
    ) {
      errors.push("Critical utilization must be greater than warning utilization.");
    }
    if (
      demandDraft.effectiveEndDate &&
      demandDraft.effectiveEndDate < demandDraft.effectiveStartDate
    ) {
      errors.push("Effective end date must be on or after the start date.");
    }
    if (errors.length) {
      setDemandError(errors.join(" "));
      return;
    }

    onSaveDemand({ ...demandDraft, ...values, effectiveEndDate: demandDraft.effectiveEndDate || null });
    setDemandDraft(null);
    setDemandError("");
  }

  return (
    <div className="management-page">
      <section className="management-banner">
        <div>
          <p className="electricity-kicker">BASELINE GOVERNANCE</p>
          <h2>Baseline management</h2>
          <p>In-memory demo configuration only. Changes are lost on refresh; approval is not authoritative. Production-normalized comparisons remain unavailable without synchronized production actuals.</p>
        </div>
        <button
          type="button"
          className="primary-action"
          onClick={() => {
            setDraft(emptyBaselineDraft(selectedPlant));
            setFormError("");
          }}
        >
          <Plus size={15} /> Create draft
        </button>
      </section>

      {draft && (
        <form className="baseline-form management-panel" onSubmit={submitDraft}>
          <div className="baseline-form-heading">
            <div>
              <p className="electricity-kicker">DRAFT CONFIGURATION</p>
              <h3>{draft.baselineId ? "Edit draft baseline" : "Create baseline draft"}</h3>
            </div>
            <span className="demo-report-badge">Demo only</span>
          </div>
          <div className="baseline-form-grid">
            <label>Plant
              <select value={draft.plant} onChange={(event) => updateDraft("plant", event.target.value)}>
                {Object.keys(plantData).map((plant) => <option key={plant}>{plant}</option>)}
              </select>
            </label>
            <label>Utility
              <select value={draft.utilityCategory} onChange={(event) => updateDraft("utilityCategory", event.target.value)}>
                {baselineUtilities.map((utility) => <option key={utility}>{utility}</option>)}
              </select>
            </label>
            <label>KPI
              <input value={draft.kpiName} onChange={(event) => updateDraft("kpiName", event.target.value)} required />
            </label>
            <label>Area / zone
              <input value={draft.area} onChange={(event) => updateDraft("area", event.target.value)} />
            </label>
            <label>Equipment (optional)
              <input value={draft.equipment} onChange={(event) => updateDraft("equipment", event.target.value)} />
            </label>
            <label>Baseline / target value
              <input type="number" min="0" step="any" value={draft.baselineValue} onChange={(event) => updateDraft("baselineValue", event.target.value)} required />
            </label>
            <label>Engineering unit
              <input value={draft.engineeringUnit} onChange={(event) => updateDraft("engineeringUnit", event.target.value)} required />
            </label>
            <label>Reporting period
              <select value={draft.applicablePeriod} onChange={(event) => updateDraft("applicablePeriod", event.target.value)}>
                {baselinePeriods.map((period) => <option key={period}>{period}</option>)}
              </select>
            </label>
            <label>Performance direction
              <select value={draft.performanceDirection} onChange={(event) => updateDraft("performanceDirection", event.target.value)}>
                <option value="lower">Lower is better</option>
                <option value="higher">Higher is better</option>
              </select>
            </label>
            <label>Methodology
              <select value={draft.methodology} onChange={(event) => updateDraft("methodology", event.target.value)}>
                <option>Fixed baseline</option>
                <option>Production-normalized baseline</option>
              </select>
            </label>
            {draft.methodology === "Production-normalized baseline" && (
              <label>Normalization factor
                <input type="number" min="0" step="any" value={draft.productionNormalizationFactor} onChange={(event) => updateDraft("productionNormalizationFactor", event.target.value)} required />
              </label>
            )}
            <label>Effective start
              <input type="date" value={draft.effectiveStartDate} onChange={(event) => updateDraft("effectiveStartDate", event.target.value)} required />
            </label>
            <label>Effective end (optional)
              <input type="date" value={draft.effectiveEndDate ?? ""} onChange={(event) => updateDraft("effectiveEndDate", event.target.value)} />
            </label>
            <label>Normal range minimum (optional)
              <input type="number" min="0" step="any" value={draft.thresholds.normalMin} onChange={(event) => updateThreshold("normalMin", event.target.value)} />
            </label>
            <label>Normal range maximum (optional)
              <input type="number" min="0" step="any" value={draft.thresholds.normalMax} onChange={(event) => updateThreshold("normalMax", event.target.value)} />
            </label>
            <label>Warning threshold (optional)
              <input type="number" min="0" step="any" value={draft.thresholds.warning} onChange={(event) => updateThreshold("warning", event.target.value)} />
            </label>
            <label>Critical threshold (optional)
              <input type="number" min="0" step="any" value={draft.thresholds.critical} onChange={(event) => updateThreshold("critical", event.target.value)} />
            </label>
          </div>
          {formError && <p className="baseline-form-error" role="alert">{formError}</p>}
          <div className="baseline-form-actions">
            <button type="button" className="secondary-action" onClick={() => setDraft(null)}>Cancel</button>
            <button type="submit" className="primary-action">Save draft</button>
          </div>
        </form>
      )}

      <section className="management-panel demand-config-panel">
        <div className="demand-config-heading">
          <div>
            <p className="electricity-kicker">ELECTRICAL DEMAND · SEPARATE FROM ENERGY BASELINES</p>
            <h3>Contract demand configuration</h3>
            <p>Contract demand and utilization thresholds are configured in kVA / percent, independently of kWh or kVAh targets.</p>
          </div>
          <button type="button" className="secondary-action" onClick={() => {
            setDemandDraft(emptyDemandDraft(selectedPlant));
            setDemandError("");
          }}>
            <Plus size={14} /> Configure contract demand
          </button>
        </div>
        {demandDraft && (
          <form className="baseline-form demand-form" onSubmit={submitDemandDraft}>
            <div className="baseline-form-grid">
              <label>Plant
                <select value={demandDraft.plant} onChange={(event) => setDemandDraft((current) => ({ ...current, plant: event.target.value }))}>
                  {Object.keys(plantData).map((plant) => <option key={plant}>{plant}</option>)}
                </select>
              </label>
              <label>Approved contract demand (kVA)
                <input type="number" min="0" step="any" value={demandDraft.contractDemandKva} onChange={(event) => setDemandDraft((current) => ({ ...current, contractDemandKva: event.target.value }))} required />
              </label>
              <label>Demand integration interval (minutes)
                <input type="number" min="1" step="1" value={demandDraft.integrationIntervalMinutes} onChange={(event) => setDemandDraft((current) => ({ ...current, integrationIntervalMinutes: event.target.value }))} required />
              </label>
              <label>Warning utilization (%)
                <input type="number" min="0" step="any" value={demandDraft.warningUtilizationPercent} onChange={(event) => setDemandDraft((current) => ({ ...current, warningUtilizationPercent: event.target.value }))} />
              </label>
              <label>Critical utilization (%)
                <input type="number" min="0" step="any" value={demandDraft.criticalUtilizationPercent} onChange={(event) => setDemandDraft((current) => ({ ...current, criticalUtilizationPercent: event.target.value }))} />
              </label>
              <label>Effective start
                <input type="date" value={demandDraft.effectiveStartDate} onChange={(event) => setDemandDraft((current) => ({ ...current, effectiveStartDate: event.target.value }))} required />
              </label>
              <label>Effective end (optional)
                <input type="date" value={demandDraft.effectiveEndDate} onChange={(event) => setDemandDraft((current) => ({ ...current, effectiveEndDate: event.target.value }))} />
              </label>
            </div>
            {demandError && <p className="baseline-form-error" role="alert">{demandError}</p>}
            <div className="baseline-form-actions">
              <button type="button" className="secondary-action" onClick={() => setDemandDraft(null)}>Cancel</button>
              <button type="submit" className="primary-action">Save demand draft</button>
            </div>
          </form>
        )}
        {demandConfigurations.filter((config) => plantFilter === "All" || config.plant === plantFilter).length ? (
          <div className="demand-configuration-list">
            {demandConfigurations
              .filter((config) => plantFilter === "All" || config.plant === plantFilter)
              .map((config) => (
                <div className="demand-configuration-row" key={config.configurationId}>
                  <span className={`baseline-status ${config.status.toLowerCase()}`}>{config.status}</span>
                  <strong>{config.plant} · {config.contractDemandKva} kVA</strong>
                  <span>Interval: {config.integrationIntervalMinutes} min</span>
                  <span>Warning / critical: {config.warningUtilizationPercent ?? "—"}% / {config.criticalUtilizationPercent ?? "—"}%</span>
                  {config.status === "Draft" && (
                    <button type="button" className="secondary-action" onClick={() => onApproveDemand(config.configurationId)}>Approve demo</button>
                  )}
                </div>
              ))}
          </div>
        ) : (
          <p className="empty-management-state">No contract demand configuration. Contract demand limits are separate from energy targets.</p>
        )}
      </section>

      <section className="management-panel">
        <div className="management-toolbar">
          <label>
            Plant
            <select value={plantFilter} onChange={(event) => setPlantFilter(event.target.value)}>
              <option value="All">All plants</option>
              {Object.keys(plantData).map((plant) => <option key={plant} value={plant}>{plant}</option>)}
            </select>
          </label>
          <label>
            Utility
            <select value={utilityFilter} onChange={(event) => setUtilityFilter(event.target.value)}>
              <option value="All">All utilities</option>
              {["Electricity", "Water", "Compressed Air", "Gas", "Diesel / DG"].map((utility) => (
                <option key={utility} value={utility}>{utility}</option>
              ))}
            </select>
          </label>
        </div>

        {baselines.length ? (
          <div className="baseline-list">
            {baselines.map((baseline) => (
              <article key={baseline.baselineId} className="baseline-row">
                <div>
                  <span className={`baseline-status ${baseline.status.toLowerCase()}`}>{baseline.status}</span>
                  <h3>{baseline.kpiName}</h3>
                  <p>{baseline.plant} · {baseline.area || "Plant-wide"} · {baseline.methodology}</p>
                </div>
                <dl>
                  <div><dt>Target</dt><dd>{baseline.baselineValue} {baseline.engineeringUnit} · {baseline.applicablePeriod}</dd></div>
                  <div><dt>Effective dates</dt><dd>{baseline.effectiveStartDate} to {baseline.effectiveEndDate ?? "open"}</dd></div>
                  <div><dt>Version</dt><dd>{baseline.version}</dd></div>
                  <div><dt>Warning / Critical</dt><dd>{baseline.thresholds.warning ?? "—"} / {baseline.thresholds.critical ?? "—"} {baseline.engineeringUnit}</dd></div>
                  <div><dt>Direction</dt><dd>{baseline.performanceDirection === "higher" ? "Higher is better" : "Lower is better"}</dd></div>
                  <div><dt>Approval</dt><dd>{baseline.approvedBy ?? "Not approved"}</dd></div>
                </dl>
                <div className="baseline-row-actions">
                  {baseline.status === "Draft" && (
                    <>
                      <button type="button" className="icon-action" onClick={() => {
                        setDraft(formFromRecord(baseline));
                        setFormError("");
                      }}><Pencil size={14} /> Edit</button>
                      <button type="button" className="secondary-action" onClick={() => onApprove(baseline.baselineId)}>Approve demo</button>
                    </>
                  )}
                  {baseline.status === "Approved" && (
                    <button type="button" className="icon-action" onClick={() => onRevise(baseline)}>New revision</button>
                  )}
                  <button
                    type="button"
                    className="icon-action"
                    aria-expanded={historySeries === baseline.baselineSeriesId}
                    onClick={() => setHistorySeries((current) =>
                      current === baseline.baselineSeriesId ? "" : baseline.baselineSeriesId
                    )}
                  >
                    <History size={14} /> History
                  </button>
                </div>
                {historySeries === baseline.baselineSeriesId && (
                  <div className="baseline-history">
                    {baselineRecords
                      .filter((record) => record.baselineSeriesId === baseline.baselineSeriesId)
                      .sort((left, right) => right.version - left.version)
                      .map((record) => (
                        <p key={record.baselineId}>
                          v{record.version} · {record.status} · {record.baselineValue} {record.engineeringUnit} · effective {record.effectiveStartDate}
                        </p>
                      ))}
                  </div>
                )}
              </article>
            ))}
          </div>
        ) : (
          <p className="empty-management-state">No baseline records match the selected filters. Create a draft to configure a target; no approved targets or thresholds are preloaded.</p>
        )}
      </section>
    </div>
  );
}

const reportDefinitions = [
  ["Time-of-Day Consumption", "Time-of-day"],
  ["Monthly Consumption", "Monthly"],
  ["Daily Consumption", "Daily"],
  ["Maximum and Minimum Demand", "Demand"],
  ["All Parameters", "Parameters"],
  ["kVAh - kWh Difference", "Measurement"],
  ["Zone-Wise Consumption", "Zone"],
  ["Specific Energy Consumption", "Intensity"],
  ["Shift-Wise Consumption", "Shift"],
  ["Operational Day Consumption", "Operational day"],
  ["Formula-Based Consumption", "Formula"],
  ["Baseline vs Actual", "Baseline"],
  ["Budget vs Actual Cost", "Cost"],
  ["Contract Demand Utilization", "Demand"],
  ["Utility-Wise Cost", "Cost"],
  ["Production vs Utility", "Production"],
  ["Meter Data Quality", "Data quality"],
  ["Alerts and Action Closure", "Actions"],
  ["Savings Verification", "Savings"],
];

export function ReportsPage({ selectedPlant }) {
  const [selectedReport, setSelectedReport] = useState(reportDefinitions[0]);
  const [utility, setUtility] = useState("Electricity");
  const [period, setPeriod] = useState("Month");
  const [search, setSearch] = useState("");

  const filteredReports = reportDefinitions.filter(([title]) =>
    title.toLowerCase().includes(search.toLowerCase()),
  );

  const previewRows = [
    { metric: "Selected plant", value: selectedPlant },
    { metric: "Utility", value: utility },
    { metric: "Reporting period", value: period },
    { metric: "Data status", value: "Illustrative demo data only" },
  ];

  const exportCsv = () => {
    const csv = [
      ["Metric", "Value"],
      ...previewRows.map((row) => [row.metric, row.value]),
    ].map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${selectedReport[0].replaceAll(" ", "-").toLowerCase()}-${selectedPlant}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="management-page">
      <section className="reports-layout">
        <aside className="report-selector">
          <div className="report-search">
            <Search size={14} />
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search reports" />
          </div>
          <div className="report-card-list">
            {filteredReports.map((definition) => (
              <button
                type="button"
                key={definition[0]}
                className={selectedReport[0] === definition[0] ? "selected" : ""}
                onClick={() => setSelectedReport(definition)}
              >
                <span>{definition[1]}</span>
                <strong>{definition[0]}</strong>
              </button>
            ))}
          </div>
        </aside>

        <section className="report-workspace">
          <div className="management-banner compact">
            <div>
              <p className="electricity-kicker">REPORT CONFIGURATION</p>
              <h2>{selectedReport[0]}</h2>
            </div>
            <button type="button" className="secondary-action" onClick={exportCsv}>
              <FileDown size={15} /> Export CSV
            </button>
          </div>

          <div className="report-filters">
            <label>Plant<strong>{selectedPlant}</strong></label>
            <label>Utility
              <select value={utility} onChange={(event) => setUtility(event.target.value)}>
                {["Electricity", "Water", "Compressed Air", "Gas", "Diesel / DG"].map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>
            <label>Period
              <select value={period} onChange={(event) => setPeriod(event.target.value)}>
                {[...periods, "Selected month", "Selected year"].map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>
            {["Maximum and Minimum Demand", "Contract Demand Utilization", "kVAh - kWh Difference"].includes(selectedReport[0]) && (
              <label>Measurement
                <select defaultValue="kWh"><option>kWh</option><option>kVAh</option></select>
              </label>
            )}
            {["Baseline vs Actual", "Savings Verification"].includes(selectedReport[0]) && (
              <label>Baseline
                <select defaultValue="unconfigured"><option value="unconfigured">Not configured</option></select>
              </label>
            )}
          </div>

          <div className="report-preview">
            <div className="report-preview-heading">
              <div>
                <p className="electricity-kicker">REPORT PREVIEW</p>
                <h3>{selectedReport[0]}</h3>
              </div>
              <span className="demo-report-badge">Demo preview</span>
            </div>
            <table>
              <thead><tr><th>Report context</th><th>Value</th></tr></thead>
              <tbody>
                {previewRows.map((row) => (
                  <tr key={row.metric}><td>{row.metric}</td><td>{row.value}</td></tr>
                ))}
              </tbody>
            </table>
            <p className="report-note"><CheckCircle2 size={14} /> No report value is treated as live or approved. PDF and Excel generation require backend reporting services.</p>
          </div>
        </section>
      </section>
    </div>
  );
}

export function EmptyManagementPage({ title, description }) {
  return (
    <section className="module-placeholder">
      <p className="section-kicker">CONFIGURATION REQUIRED</p>
      <h2>{title}</h2>
      <p>{description}</p>
    </section>
  );
}
