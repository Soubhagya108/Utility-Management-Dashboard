import { useMemo, useState } from "react";
import { Gauge, Wind } from "lucide-react";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import KpiCard from "../components/cards/KpiCard";
import CompressedAirCompressorTable from "../components/tables/CompressedAirCompressorTable";
import QualityStatusBadge from "../components/common/QualityStatusBadge";
import BaselineIndicator from "../components/common/BaselineIndicator";
import {
  CompressedAirConsumptionChart,
  CompressedAirEfficiencyChart,
  CompressedAirTrendChart,
} from "../components/charts/CompressedAirCharts";
import {
  COMPRESSED_AIR_DEMO_TIMESTAMP,
  getAirConsumptionReadings,
  getAirPerformanceReadings,
  getCompressedAirKpis,
  getCompressorRows,
} from "../data/mock/compressedAirData";
import { getApplicableBaseline } from "../data/mock/baselineData";
import {
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { formatNumber, formatTimestamp } from "../utils/formatters";
import "./CompressedAirPage.css";

function displayReading(value, digits, unit) {
  return value === null || value === undefined
    ? "Unavailable"
    : `${formatNumber(value, digits)} ${unit}`;
}

function CompressedAirPage({ selectedPlant, reportingPeriod, baselineRecords = [] }) {
  const [selectedCompressors, setSelectedCompressors] = useState({});
  const kpis = useMemo(
    () => getCompressedAirKpis(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const compressorRows = useMemo(
    () => getCompressorRows(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const consumptionReadings = useMemo(
    () => getAirConsumptionReadings(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const airActual = sumValidPeriodReadings(
    consumptionReadings,
    reportingPeriod,
    "airDelivery",
  );
  const airBaseline = getApplicableBaseline({
    records: baselineRecords,
    plant: selectedPlant,
    utilityCategory: "Compressed Air",
    kpiName: "Air volume consumption",
    applicablePeriod: baselinePeriodForReportingPeriod(reportingPeriod),
    engineeringUnit: "Nm³",
    effectiveDate: airActual.effectiveDate,
  });
  const pressureReadings = useMemo(
    () => getAirPerformanceReadings(selectedPlant, "operatingPressure"),
    [selectedPlant],
  );
  const flowReadings = useMemo(
    () => getAirPerformanceReadings(selectedPlant, "flowRate"),
    [selectedPlant],
  );
  const selectedCompressorId =
    selectedCompressors[selectedPlant] ??
    compressorRows[0]?.compressorId ??
    "";
  const selectedCompressor =
    compressorRows.find(
      (compressor) => compressor.compressorId === selectedCompressorId,
    ) ?? null;

  function selectCompressor(compressorId) {
    setSelectedCompressors((current) => ({
      ...current,
      [selectedPlant]: compressorId,
    }));
  }

  return (
    <div className="compressed-air-page">
      <section className="air-context" aria-label="Compressed air page context">
        <div className="air-context-copy">
          <span className="air-context-label">SELECTED PLANT</span>
          <strong>{selectedPlant}</strong>
        </div>
        <span className="air-context-divider" aria-hidden="true" />
        <div className="air-context-copy">
          <span className="air-context-label">REPORTING PERIOD</span>
          <strong>{reportingPeriod}</strong>
        </div>
        <span className="air-context-divider air-context-last-divider" aria-hidden="true" />
        <div className="air-context-copy air-last-updated">
          <span className="air-context-label">DEMO SNAPSHOT · LAST UPDATED</span>
          <strong>{formatTimestamp(COMPRESSED_AIR_DEMO_TIMESTAMP)}</strong>
        </div>
        <span className="air-demo-indicator">
          <Wind size={13} aria-hidden="true" />
          SIMULATED / DEMO DATA
        </span>
      </section>

      <section
        className="air-kpi-section"
        aria-label="Compressed air key performance indicators"
      >
        <p className="air-kpi-caption">
          KPI totals use valid readings only. Stale, missing, invalid and offline
          samples remain identified in the monitoring views; unavailable readings
          are never treated as zero.
        </p>
        <div className="air-kpi-grid">
          {kpis.map((kpi) => (
            <KpiCard
              key={kpi.title}
              {...kpi}
              reportingPeriod={reportingPeriod}
              value={
                kpi.value === null
                  ? "Unavailable"
                  : formatNumber(kpi.value, kpi.precision)
              }
              unit={kpi.value === null ? "" : kpi.unit}
            />
          ))}
        </div>
        <p className="air-kpi-method-note">
          Specific power uses valid paired power-demand and positive airflow
          readings. Header pressure remains unavailable until distinct header
          points and approved low/high pressure bands are configured. Availability
          is based only on valid or stale operating-state samples.
        </p>
      </section>

      <BaselineIndicator
        actual={airActual.value}
        baselineRecord={airBaseline}
        unit="Nm³"
        reportingPeriod={reportingPeriod}
      />

      <CompressedAirConsumptionChart
        readings={consumptionReadings}
        reportingPeriod={reportingPeriod}
      />

      <HistoricalConsumptionAnalytics
        selectedPlant={selectedPlant}
        utility="Compressed air"
      />

      <div className="air-trend-grid">
        <CompressedAirTrendChart
          title="Operating & supply pressure"
          description="Illustrative pressure series by compressor, with the sample supply header shown separately."
          readings={pressureReadings}
          compressors={compressorRows}
          selectedCompressorId={selectedCompressorId}
          unit="bar"
          parameter="pressure"
        />
        <CompressedAirTrendChart
          title="Compressor flow rate"
          description="Compare individual sample compressor flow trends. No alarm thresholds are configured."
          readings={flowReadings}
          compressors={compressorRows}
          selectedCompressorId={selectedCompressorId}
          unit="Nm³/hr"
          parameter="flow"
        />
      </div>

      <div className="air-analysis-grid">
        <CompressedAirEfficiencyChart
          compressors={compressorRows}
          selectedCompressorId={selectedCompressorId}
        />

        <section
          className="air-panel air-selected-compressor"
          aria-labelledby="air-selected-compressor-title"
        >
          <div className="air-panel-heading">
            <div>
              <p className="air-kicker">EQUIPMENT DETAIL</p>
              <h2 id="air-selected-compressor-title">Selected compressor</h2>
              <p className="air-panel-description">
                Choose an illustrative sample to highlight its pressure, flow
                and specific-power series.
              </p>
            </div>
            <span className="air-detail-icon">
              <Gauge size={17} aria-hidden="true" />
            </span>
          </div>

          <label className="air-compressor-select-label" htmlFor="air-compressor-select">
            Compressor
          </label>
          <select
            id="air-compressor-select"
            className="air-compressor-select"
            value={selectedCompressorId}
            onChange={(event) => selectCompressor(event.target.value)}
          >
            {compressorRows.map((compressor) => (
              <option
                key={compressor.compressorId}
                value={compressor.compressorId}
              >
                {compressor.name} · {compressor.compressorId}
              </option>
            ))}
          </select>

          {selectedCompressor ? (
            <>
              <div className="air-selected-heading">
                <div>
                  <strong>{selectedCompressor.name}</strong>
                  <span>{selectedCompressor.compressorId}</span>
                </div>
                <QualityStatusBadge status={selectedCompressor.qualityStatus} />
              </div>
              <div className="air-selected-metrics">
                <div>
                  <span>Operating state</span>
                  <strong>{selectedCompressor.operatingStatus ?? "Unavailable"}</strong>
                </div>
                <div>
                  <span>Current flow rate</span>
                  <strong>
                    {displayReading(selectedCompressor.flowRate, 1, "Nm³/hr")}
                  </strong>
                </div>
                <div>
                  <span>Operating pressure</span>
                  <strong>
                    {displayReading(selectedCompressor.operatingPressure, 2, "bar")}
                  </strong>
                </div>
                <div>
                  <span>Current power demand</span>
                  <strong>
                    {displayReading(selectedCompressor.powerDemand, 1, "kW")}
                  </strong>
                </div>
                <div>
                  <span>Specific power</span>
                  <strong>
                    {displayReading(
                      selectedCompressor.specificPower,
                      2,
                      "kW / (Nm³/min)",
                    )}
                  </strong>
                </div>
                <div>
                  <span>Last communication</span>
                  <strong>{formatTimestamp(selectedCompressor.lastCommunication)}</strong>
                </div>
              </div>
            </>
          ) : (
            <p className="air-empty-state">No compressor is selected.</p>
          )}
        </section>
      </div>

      <p className="air-data-disclaimer">
        All displayed values and equipment names are simulated examples, not live
        industrial telemetry or confirmed plant assets. Air volume (Nm³) and
        electrical energy (kWh) are separate measurements. No leakage detection
        or normal/abnormal assessment is implemented.
      </p>

      <CompressedAirCompressorTable
        rows={compressorRows}
        reportingPeriod={reportingPeriod}
      />
    </div>
  );
}

export default CompressedAirPage;
