import { useMemo, useState } from "react";
import { CheckCircle2, FileDown, History, Plus, Search } from "lucide-react";
import { plantData, periods } from "../data/mock/plantData";
import { getBaselines } from "../data/mock/baselineData";

export function BaselineManagementPage({ selectedPlant }) {
  const [plantFilter, setPlantFilter] = useState(selectedPlant);
  const [utilityFilter, setUtilityFilter] = useState("All");
  const baselines = useMemo(
    () => getBaselines({ plant: plantFilter, utility: utilityFilter }),
    [plantFilter, utilityFilter],
  );

  return (
    <div className="management-page">
      <section className="management-banner">
        <div>
          <p className="electricity-kicker">BASELINE GOVERNANCE</p>
          <h2>Baseline management</h2>
          <p>Configuration is frontend-only demo data. Approval authority and version persistence require backend integration.</p>
        </div>
        <button type="button" className="primary-action" disabled title="Available after backend integration">
          <Plus size={15} /> Create draft
        </button>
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
                  <span className="baseline-status draft">{baseline.status}</span>
                  <h3>{baseline.kpiName}</h3>
                  <p>{baseline.plant} · {baseline.area} · {baseline.methodology}</p>
                </div>
                <dl>
                  <div><dt>Baseline value</dt><dd>Not configured</dd></div>
                  <div><dt>Effective period</dt><dd>{baseline.effectiveStartDate} to {baseline.effectiveEndDate ?? "open"}</dd></div>
                  <div><dt>Version</dt><dd>{baseline.version}</dd></div>
                </dl>
                <button type="button" className="icon-action" title="Baseline history" disabled>
                  <History size={16} /> History
                </button>
              </article>
            ))}
          </div>
        ) : (
          <p className="empty-management-state">No baseline records match the selected filters.</p>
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
