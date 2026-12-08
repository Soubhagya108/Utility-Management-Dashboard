import { useMemo, useState } from "react";
import { FileDown, Search } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  calculateBaselineComparison,
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { getApplicableBaseline } from "../data/mock/baselineData";
import {
  getProductionSnapshot,
  getUtilityConsumptionReadings,
  getUtilityMeterRecords,
  getUtilityReadingHistory,
  managementUtilities,
} from "../data/managementData";
import { formatNumber, formatTimestamp } from "../utils/formatters";
import { serializeCsv } from "../utils/csv";
import QualityStatusBadge from "../components/common/QualityStatusBadge";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import LiveSld from "../components/sld/LiveSld";
import "./OperationsPages.css";

const reportDefinitions = [
  { title: "Daily utility consumption", type: "consumption", period: "Week" },
  { title: "Monthly utility consumption", type: "consumption", period: "Month" },
  { title: "Electricity", type: "consumption", utility: "Electricity" },
  { title: "Water", type: "consumption", utility: "Water" },
  { title: "Compressed Air", type: "consumption", utility: "Compressed Air" },
  { title: "Gas", type: "consumption", utility: "Gas" },
  { title: "Diesel", type: "consumption", utility: "Diesel / DG" },
  { title: "Production versus consumption", type: "production" },
  { title: "Cost and budget analysis", type: "cost" },
  { title: "Data quality", type: "quality" },
];

const consumptionParameters = {
  Electricity: "energyConsumption",
  Water: "totalVolume",
  "Compressed Air": "airDelivery",
  Gas: "gasConsumption",
};

const baselineDefinitions = {
  Electricity: { category: "Electricity", kpiName: "Energy consumption", unit: "kWh" },
  Water: { category: "Water", kpiName: "Water consumption", unit: "KL" },
  "Compressed Air": {
    category: "Compressed Air",
    kpiName: "Air volume consumption",
    unit: "Nm³",
  },
  Gas: { category: "Gas", kpiName: "Gas consumption" },
};

function unavailable(value, unit = "", maximumFractionDigits = 2) {
  return value === null || value === undefined
    ? "Unavailable"
    : `${formatNumber(value, maximumFractionDigits)}${unit ? ` ${unit}` : ""}`;
}

function useQualityAlerts({ records, selectedPlant, reportingPeriod, baselineRecords }) {
  return useMemo(() => {
    const qualityAlerts = records
      .filter((record) => record.qualityStatus !== "valid")
      .map((record) => ({
        id: `quality:${record.id}:${record.qualityStatus}`,
        plant: selectedPlant,
        utility: record.utility,
        equipment: `${record.name} · ${record.id}`,
        severity: record.qualityStatus === "offline" ? "Critical" : "Warning",
        type: record.qualityStatus === "offline"
          ? "Communication failure"
          : record.qualityStatus === "stale"
            ? "Stale data"
            : "Data quality exception",
        timestamp: record.lastCommunication,
        description: `${record.utility} source reports ${record.qualityStatus} data. Its displayed value is not treated as a valid live reading.`,
      }));

    const thresholdAlerts = Object.entries(baselineDefinitions).flatMap(
      ([utility, definition]) => {
        const readings = getUtilityConsumptionReadings(
          selectedPlant,
          utility,
          reportingPeriod,
        );
        const actual = sumValidPeriodReadings(
          readings,
          reportingPeriod,
          consumptionParameters[utility],
        );
        const unit = definition.unit ?? readings.find((reading) => reading.unit)?.unit ?? "";
        const baseline = getApplicableBaseline({
          records: baselineRecords,
          plant: selectedPlant,
          utilityCategory: definition.category,
          kpiName: definition.kpiName,
          applicablePeriod: baselinePeriodForReportingPeriod(reportingPeriod),
          engineeringUnit: unit,
          effectiveDate: actual.effectiveDate,
        });

        if (!baseline || actual.value === null) {
          return [];
        }

        const comparison = calculateBaselineComparison(
          actual.value,
          baseline.baselineValue,
          baseline.performanceDirection,
          baseline.thresholds,
        );
        if (!["Warning", "Critical"].includes(comparison.thresholdStatus)) {
          return [];
        }
        const thresholdValue =
          baseline.thresholds?.[comparison.thresholdStatus.toLowerCase()];
        const thresholdDescription = Number.isFinite(thresholdValue)
          ? `the configured ${comparison.thresholdStatus.toLowerCase()} threshold is ${formatNumber(thresholdValue, 2)} ${unit}`
          : `the reading is outside the configured normal range`;

        return [{
          id: `threshold:${utility}:${baseline.baselineId}:${actual.effectiveDate}`,
          plant: selectedPlant,
          utility,
          equipment: baseline.area || "Plant-wide",
          severity: comparison.thresholdStatus,
          type: "Threshold violation",
          timestamp: actual.effectiveDate,
          description: `${definition.kpiName} is ${formatNumber(actual.value, 2)} ${unit}; ${thresholdDescription}.`,
        }];
      },
    );

    return [...qualityAlerts, ...thresholdAlerts].sort(
      (left, right) => (right.timestamp ?? "").localeCompare(left.timestamp ?? ""),
    );
  }, [records, selectedPlant, reportingPeriod, baselineRecords]);
}

export function DieselPage({ selectedPlant }) {
  const unavailableMetrics = [
    "Diesel consumption",
    "DG operating status",
    "Fuel level",
    "DG generation",
    "Fuel efficiency",
    "Refill history",
  ];

  return (
    <div className="operations-page">
      <section className="operations-banner">
        <div>
          <p className="section-kicker">DIESEL / DG · CONFIGURATION REQUIRED</p>
          <h2>Diesel and generator monitoring</h2>
          <p>
            No diesel, fuel-level, refill, or DG-generation readings are available.
            No fuel consumption is inferred from stock or other utility values.
          </p>
        </div>
        <span className="operations-demo-label">Awaiting plant data</span>
      </section>

      <section className="operations-panel">
        <h3>Monitoring data required</h3>
        <div className="operations-metric-grid">
          {unavailableMetrics.map((metric) => (
            <article key={metric} className="operations-metric unavailable">
              <span>{metric}</span>
              <strong>Unavailable</strong>
            </article>
          ))}
        </div>
        <p className="operations-note">
          To enable this module, provide approved DG/equipment identifiers,
          consumption-meter readings, fuel-level measurements, refill events, and
          generation readings with units and timestamps.
        </p>
      </section>
      <HistoricalConsumptionAnalytics selectedPlant={selectedPlant} utility="Diesel" />
    </div>
  );
}

export function ProductionPage({ selectedPlant }) {
  const snapshot = getProductionSnapshot(selectedPlant);

  return (
    <div className="operations-page">
      <section className="operations-banner">
        <div>
          <p className="section-kicker">PRODUCTION &amp; UTILITY EFFICIENCY</p>
          <h2>Production and sales analysis</h2>
          <p>{selectedPlant} · Illustrative snapshot only</p>
        </div>
        <span className="operations-demo-label">Demo data · not time-aligned</span>
      </section>

      <section className="operations-panel">
        <h3>Production snapshot</h3>
        <div className="operations-metric-grid">
          <article className="operations-metric">
            <span>Production quantity</span>
            <strong>{unavailable(snapshot?.quantity, snapshot?.unit, 0)}</strong>
          </article>
          <article className="operations-metric">
            <span>Electricity consumption snapshot</span>
            <strong>{unavailable(snapshot?.electricity, "kWh", 0)}</strong>
          </article>
          <article className="operations-metric">
            <span>Electricity per production unit</span>
            <strong>{unavailable(snapshot?.electricityIntensity, "kWh/unit")}</strong>
          </article>
          <article className="operations-metric unavailable">
            <span>Other utility intensity</span>
            <strong>Unavailable</strong>
          </article>
        </div>
        <p className="operations-note">
          The current mock source provides a single production snapshot and an
          electricity intensity value, not timestamped production readings. Do not
          compare these against utility-period totals as if synchronized.
        </p>
      </section>

      <section className="operations-panel">
        <h3>Production trends and shift analysis</h3>
        <p className="operations-empty">
          Production history and shift-wise quantities are awaiting an approved
          production data source.
        </p>
      </section>

      <section className="operations-panel">
        <h3>Sales versus production</h3>
        <p className="operations-empty">
          Sales data is not configured. Sales and production will remain separate
          data sources; no sales values or sales-to-consumption ratios are shown.
        </p>
      </section>
    </div>
  );
}

export function PlantDrilldownPage({
  selectedPlant,
  reportingPeriod,
  onNavigate,
}) {
  const [activeView, setActiveView] = useState("hierarchy");
  const [utilityFilter, setUtilityFilter] = useState("All");
  const [areaFilter, setAreaFilter] = useState("All");
  const [selectedEquipment, setSelectedEquipment] = useState("");
  const allRecords = useMemo(
    () => getUtilityMeterRecords(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const areas = [...new Set(
    allRecords
      .filter((record) => utilityFilter === "All" || record.utility === utilityFilter)
      .map((record) => record.area)
      .filter(Boolean),
  )];
  const records = allRecords.filter(
    (record) =>
      (utilityFilter === "All" || record.utility === utilityFilter) &&
      (areaFilter === "All" || record.area === areaFilter),
  );
  const selectedRecord =
    records.find((record) => record.id === selectedEquipment) ?? records[0] ?? null;
  const history = selectedRecord
    ? getUtilityReadingHistory(
        selectedPlant,
        selectedRecord.utility,
        selectedRecord.id,
        reportingPeriod,
      )
        .filter((reading) => Number.isFinite(reading.value))
        .map((reading) => ({
          timestamp: reading.timestamp,
          label: formatTimestamp(reading.timestamp),
          value: reading.value,
          qualityStatus: reading.qualityStatus,
        }))
    : [];

  return (
    <div className="operations-page">
      <section className="operations-banner">
        <div>
          <p className="section-kicker">PLANT · AREA · UTILITY · METER</p>
          <h2>Plant and equipment drill-down</h2>
          <p>
            {selectedPlant} · {reportingPeriod} · Demo hierarchy from the available
            meter and equipment mappings
          </p>
        </div>
        <span className="operations-demo-label">
          {activeView === "sld" ? "Illustrative SLD" : "Line hierarchy not configured"}
        </span>
      </section>

      <div className="drilldown-view-tabs" role="tablist" aria-label="Plant drill-down views">
        <button
          id="drilldown-hierarchy-tab"
          type="button"
          role="tab"
          aria-selected={activeView === "hierarchy"}
          aria-controls="drilldown-hierarchy-panel"
          className={activeView === "hierarchy" ? "selected" : ""}
          onClick={() => setActiveView("hierarchy")}
        >
          Equipment hierarchy
        </button>
        <button
          id="drilldown-sld-tab"
          type="button"
          role="tab"
          aria-selected={activeView === "sld"}
          aria-controls="drilldown-sld-panel"
          className={activeView === "sld" ? "selected" : ""}
          onClick={() => setActiveView("sld")}
        >
          Live SLD
        </button>
      </div>

      <div
          id="drilldown-sld-panel"
          role="tabpanel"
          aria-labelledby="drilldown-sld-tab"
          hidden={activeView !== "sld"}
        >
        {activeView === "sld" && (
          <LiveSld
            key={selectedPlant}
            selectedPlant={selectedPlant}
            onNavigate={onNavigate}
          />
        )}
      </div>
      <div
        id="drilldown-hierarchy-panel"
        role="tabpanel"
        aria-labelledby="drilldown-hierarchy-tab"
        hidden={activeView !== "hierarchy"}
      >
      {activeView === "hierarchy" && (
      <>
      <section className="operations-panel">
        <div className="operations-filter-row">
          <label>
            Utility
            <select
              value={utilityFilter}
              onChange={(event) => {
                setUtilityFilter(event.target.value);
                setAreaFilter("All");
              }}
            >
              <option>All</option>
              {managementUtilities.map((utility) => (
                <option key={utility}>{utility}</option>
              ))}
            </select>
          </label>
          <label>
            Area
            <select
              value={areaFilter}
              onChange={(event) => setAreaFilter(event.target.value)}
            >
              <option>All</option>
              {areas.map((area) => <option key={area}>{area}</option>)}
            </select>
          </label>
        </div>
        <p className="operations-note">
          Plant names and equipment mappings originate from illustrative mock
          data. Missing line IDs, sensor identifiers, and validated topology are
          not inferred.
        </p>

        {records.length ? (
          <div className="operations-table-wrap hierarchy-table-scroll">
            <table className="operations-table">
              <thead>
                <tr>
                  <th>Equipment / meter</th>
                  <th>Utility</th>
                  <th>Area</th>
                  <th>Current reading</th>
                  <th>Last communication</th>
                  <th>Data quality</th>
                </tr>
              </thead>
              <tbody>
                {records.map((record) => (
                  <tr key={`${record.utility}:${record.id}`}>
                    <td>
                      <button
                        type="button"
                        className="operations-link"
                        onClick={() => setSelectedEquipment(record.id)}
                      >
                        {record.name} · {record.id}
                      </button>
                    </td>
                    <td>{record.utility}</td>
                    <td>{record.area}</td>
                    <td>{unavailable(record.value, record.unit)}</td>
                    <td>{formatTimestamp(record.lastCommunication)}</td>
                    <td><QualityStatusBadge status={record.qualityStatus} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="operations-empty">
            No meter records are available for this plant and utility selection.
          </p>
        )}
      </section>

      <section className="operations-panel">
        <h3>
          Historical trend
          {selectedRecord ? ` · ${selectedRecord.name}` : ""}
        </h3>
        <p className="operations-note">
          {selectedRecord
            ? `${selectedRecord.utility} · ${selectedRecord.unit} · ${reportingPeriod} scope. Only available readings are plotted.`
            : "Select an available meter or equipment record to view its trend."}
        </p>
        {history.length ? (
          <div className="operations-chart">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history}>
                <CartesianGrid stroke="#e9eef4" strokeDasharray="3 3" />
                <XAxis dataKey="label" tick={{ fontSize: 10 }} minTickGap={24} />
                <YAxis tick={{ fontSize: 10 }} width={52} />
                <Tooltip
                  labelFormatter={(value) => value}
                  formatter={(value) => [
                    `${formatNumber(value, 2)} ${selectedRecord.unit}`,
                    "Reading",
                  ]}
                />
                <Line
                  type="monotone"
                  dataKey="value"
                  stroke="#3478d6"
                  strokeWidth={2}
                  dot={false}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="operations-empty">
            No historical readings are available for the selected equipment and
            reporting period.
          </p>
        )}
      </section>
      </>
      )}
      </div>
    </div>
  );
}

export function AlertsPage({
  selectedPlant,
  reportingPeriod,
  baselineRecords = [],
}) {
  const [utilityFilter, setUtilityFilter] = useState("All");
  const [severityFilter, setSeverityFilter] = useState("All");
  const [resolutionFilter, setResolutionFilter] = useState("Open");
  const [stateByAlert, setStateByAlert] = useState({});
  const records = useMemo(
    () => getUtilityMeterRecords(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const alerts = useQualityAlerts({
    records,
    selectedPlant,
    reportingPeriod,
    baselineRecords,
  });
  const filteredAlerts = alerts.filter((alert) => {
    const alertState = stateByAlert[alert.id] ?? {
      acknowledged: false,
      resolved: false,
    };
    return (
      (utilityFilter === "All" || alert.utility === utilityFilter) &&
      (severityFilter === "All" || alert.severity === severityFilter) &&
      (resolutionFilter === "All" ||
        (resolutionFilter === "Resolved" ? alertState.resolved : !alertState.resolved))
    );
  });

  function updateAlert(alertId, change) {
    setStateByAlert((current) => ({
      ...current,
      [alertId]: {
        ...current[alertId],
        ...change,
      },
    }));
  }

  return (
    <div className="operations-page">
      <section className="operations-banner">
        <div>
          <p className="section-kicker">DEMO EXCEPTIONS · LOCAL INTERACTIONS ONLY</p>
          <h2>Alerts and exceptions</h2>
          <p>
            Quality alerts are derived from the selected plant’s existing
            illustrative readings. Threshold alerts appear only when an approved
            demo baseline and its thresholds apply.
          </p>
        </div>
        <span className="operations-demo-label">Not a live alarm service</span>
      </section>

      <section className="operations-panel">
        <div className="operations-filter-row">
          <label>
            Utility
            <select
              value={utilityFilter}
              onChange={(event) => setUtilityFilter(event.target.value)}
            >
              <option>All</option>
              {managementUtilities.map((utility) => (
                <option key={utility}>{utility}</option>
              ))}
            </select>
          </label>
          <label>
            Severity
            <select
              value={severityFilter}
              onChange={(event) => setSeverityFilter(event.target.value)}
            >
              {["All", "Critical", "Warning", "Informational"].map((severity) => (
                <option key={severity}>{severity}</option>
              ))}
            </select>
          </label>
          <label>
            Resolution
            <select
              value={resolutionFilter}
              onChange={(event) => setResolutionFilter(event.target.value)}
            >
              {["Open", "Resolved", "All"].map((state) => (
                <option key={state}>{state}</option>
              ))}
            </select>
          </label>
          <span className="operations-result-count">
            {filteredAlerts.length} demo alert{filteredAlerts.length === 1 ? "" : "s"}
          </span>
        </div>

        {filteredAlerts.length ? (
          <div className="operations-table-wrap">
            <table className="operations-table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Severity</th>
                  <th>Type</th>
                  <th>Utility / equipment</th>
                  <th>Description</th>
                  <th>Acknowledgement</th>
                  <th>Resolution</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredAlerts.map((alert) => {
                  const alertState = stateByAlert[alert.id] ?? {
                    acknowledged: false,
                    resolved: false,
                  };
                  return (
                    <tr key={alert.id}>
                      <td>{formatTimestamp(alert.timestamp)}</td>
                      <td>
                        <span className={`operations-severity ${alert.severity.toLowerCase()}`}>
                          {alert.severity}
                        </span>
                      </td>
                      <td>{alert.type}</td>
                      <td>{alert.utility} · {alert.equipment}</td>
                      <td>{alert.description}</td>
                      <td>{alertState.acknowledged ? "Acknowledged" : "Unacknowledged"}</td>
                      <td>{alertState.resolved ? "Resolved" : "Open"}</td>
                      <td className="operations-alert-actions">
                        <button
                          type="button"
                          className="operations-action"
                          disabled={alertState.acknowledged || alertState.resolved}
                          onClick={() => updateAlert(alert.id, { acknowledged: true })}
                        >
                          Acknowledge
                        </button>
                        <button
                          type="button"
                          className="operations-action"
                          disabled={alertState.resolved}
                          onClick={() => updateAlert(alert.id, { resolved: true })}
                        >
                          Resolve
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="operations-empty">
            No open demo alerts match these filters. No active live alert rules are
            configured.
          </p>
        )}
        <p className="operations-note">
          Acknowledgement and resolution changes are held in page memory only and
          reset when the page is reloaded. Notifications and backend persistence
          are not connected.
        </p>
      </section>
    </div>
  );
}

function dateInRange(timestamp, startDate, endDate) {
  const date = timestamp?.slice(0, 10);
  return Boolean(
    date &&
      (!startDate || date >= startDate) &&
      (!endDate || date <= endDate),
  );
}

export function ReportsPage({ selectedPlant, reportingPeriod }) {
  const [selectedReport, setSelectedReport] = useState(reportDefinitions[0]);
  const [utilityFilter, setUtilityFilter] = useState("All");
  const [period, setPeriod] = useState(reportingPeriod ?? "Week");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [search, setSearch] = useState("");

  const filteredReports = reportDefinitions.filter((report) =>
    report.title.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const reportUtilities = useMemo(
    () =>
      selectedReport.utility
        ? [selectedReport.utility]
        : utilityFilter === "All"
          ? managementUtilities
          : [utilityFilter],
    [selectedReport, utilityFilter],
  );
  const meterRecords = useMemo(
    () => getUtilityMeterRecords(selectedPlant, period),
    [selectedPlant, period],
  );
  const previewRows = useMemo(() => {
    if (selectedReport.type === "quality") {
      return reportUtilities.flatMap((utility) =>
        meterRecords
          .filter((record) => record.utility === utility)
          .filter((record) =>
            dateInRange(record.lastCommunication, startDate, endDate),
          )
          .map((record) => ({
            timestamp: record.lastCommunication,
            utility,
            equipment: `${record.name} · ${record.id}`,
            metric: "Current period reading",
            value: record.value,
            unit: record.unit,
            quality: record.qualityStatus,
            notes: record.area || "",
          })),
      );
    }

    if (selectedReport.type === "production") {
      const snapshot = getProductionSnapshot(selectedPlant);
      return [{
        timestamp: "",
        utility: "Production",
        equipment: selectedPlant,
        metric: "Production snapshot",
        value: snapshot?.quantity,
        unit: snapshot?.unit ?? "",
        quality: snapshot?.quantity === null ? "unavailable" : "illustrative",
        notes: "Not time-aligned with utility readings; sales data is not configured.",
      }];
    }

    if (selectedReport.type === "cost") {
      return [{
        timestamp: "",
        utility: utilityFilter,
        equipment: selectedPlant,
        metric: "Cost / budget",
        value: null,
        unit: "",
        quality: "unavailable",
        notes: "No approved tariff, budget, or synchronized cost source is configured.",
      }];
    }

    return reportUtilities.flatMap((utility) =>
      getUtilityConsumptionReadings(selectedPlant, utility, period)
        .filter((reading) => dateInRange(reading.timestamp, startDate, endDate))
        .map((reading) => ({
          timestamp: reading.timestamp,
          utility,
          equipment: reading.meterId ?? reading.compressorId ?? "Plant total",
          metric: reading.parameter,
          value: reading.value,
          unit: reading.unit ?? "",
          quality: reading.qualityStatus,
          notes: reading.qualityStatus === "valid"
            ? ""
            : "Value is not included in valid-only totals.",
        })),
    );
  }, [
    selectedReport,
    reportUtilities,
    meterRecords,
    selectedPlant,
    period,
    startDate,
    endDate,
    utilityFilter,
  ]);

  function exportCsv() {
    const headers = [
      "Timestamp",
      "Plant",
      "Utility",
      "Equipment or meter",
      "Metric",
      "Value",
      "Unit",
      "Data quality",
      "Notes",
    ];
    const rows = previewRows.length
      ? previewRows.map((row) => [
          row.timestamp,
          selectedPlant,
          row.utility,
          row.equipment,
          row.metric,
          row.value,
          row.unit,
          row.quality,
          row.notes,
        ])
      : [[
          "",
          selectedPlant,
          utilityFilter,
          "",
          selectedReport.title,
          "",
          "",
          "unavailable",
          "No readings match the selected report filters; no value has been substituted with zero.",
        ]];
    const csv = serializeCsv(headers, rows);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${selectedReport.title.replaceAll(" ", "-").toLowerCase()}-${selectedPlant}.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  return (
    <div className="management-page">
      <section className="reports-layout">
        <aside className="report-selector">
          <div className="report-search">
            <Search size={14} aria-hidden="true" />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search reports"
              aria-label="Search reports"
            />
          </div>
          <div className="report-card-list">
            {filteredReports.map((report) => (
              <button
                type="button"
                key={report.title}
                className={selectedReport.title === report.title ? "selected" : ""}
                onClick={() => {
                  setSelectedReport(report);
                  if (report.utility) setUtilityFilter(report.utility);
                  if (report.period) setPeriod(report.period);
                }}
              >
                <span>{report.type === "quality" ? "Data quality" : report.type}</span>
                <strong>{report.title}</strong>
              </button>
            ))}
            {!filteredReports.length && (
              <p className="report-note">No reports match this search.</p>
            )}
          </div>
        </aside>

        <section className="report-workspace">
          <div className="management-banner compact">
            <div>
              <p className="electricity-kicker">DEMO REPORT PREVIEW</p>
              <h2>{selectedReport.title}</h2>
            </div>
            <button type="button" className="secondary-action" onClick={exportCsv}>
              <FileDown size={15} aria-hidden="true" /> Export CSV
            </button>
          </div>

          <div className="report-filters">
            <label>Plant<strong>{selectedPlant}</strong></label>
            {!selectedReport.utility && selectedReport.type !== "production" && (
              <label>Utility
                <select
                  value={utilityFilter}
                  onChange={(event) => setUtilityFilter(event.target.value)}
                >
                  <option>All</option>
                  {managementUtilities.map((utility) => (
                    <option key={utility}>{utility}</option>
                  ))}
                </select>
              </label>
            )}
            {selectedReport.type !== "production" && (
              <label>Reporting period
                <select
                  value={period}
                  disabled={Boolean(selectedReport.period)}
                  onChange={(event) => setPeriod(event.target.value)}
                >
                  {["Today", "Week", "Month"].map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
            )}
            <label>From
              <input
                type="date"
                value={startDate}
                max={endDate || undefined}
                onChange={(event) => setStartDate(event.target.value)}
              />
            </label>
            <label>To
              <input
                type="date"
                value={endDate}
                min={startDate || undefined}
                onChange={(event) => setEndDate(event.target.value)}
              />
            </label>
            {(startDate || endDate) && (
              <button
                type="button"
                className="icon-action"
                onClick={() => {
                  setStartDate("");
                  setEndDate("");
                }}
              >
                Clear dates
              </button>
            )}
          </div>

          <div className="report-preview">
            <div className="report-preview-heading">
              <div>
                <p className="electricity-kicker">REPORT PREVIEW</p>
                <h3>{previewRows.length} row{previewRows.length === 1 ? "" : "s"}</h3>
              </div>
              <span className="demo-report-badge">Illustrative / demo data</span>
            </div>
            {previewRows.length ? (
              <div className="operations-table-wrap report-table-scroll">
                <table className="operations-table">
                  <thead>
                    <tr>
                      <th>Timestamp</th>
                      <th>Utility</th>
                      <th>Equipment / meter</th>
                      <th>Metric</th>
                      <th>Value</th>
                      <th>Unit</th>
                      <th>Data quality</th>
                    </tr>
                  </thead>
                  <tbody>
                    {previewRows.map((row, index) => (
                      <tr key={`${row.utility}:${row.equipment}:${row.timestamp}:${index}`}>
                        <td>{row.timestamp ? formatTimestamp(row.timestamp) : "Not time-aligned"}</td>
                        <td>{row.utility}</td>
                        <td>{row.equipment}</td>
                        <td>{row.metric}</td>
                        <td>
                          {row.value === null || row.value === undefined
                            ? "Unavailable"
                            : formatNumber(row.value, 2)}
                        </td>
                        <td>{row.unit || "—"}</td>
                        <td>{row.quality}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty-management-state">
                No readings match this report and date range. Missing data is not
                converted to zero.
              </p>
            )}
            <p className="report-note">
              CSV includes units, timestamps and data-quality status. Cost, sales,
              production trends and other unavailable sources are not fabricated.
            </p>
          </div>
        </section>
      </section>
    </div>
  );
}
