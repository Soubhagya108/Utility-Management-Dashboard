import { useMemo, useState } from "react";
import { Activity } from "lucide-react";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import EnergyConsumptionChart from "../components/charts/EnergyConsumptionChart";
import ElectricalTrendChart from "../components/charts/ElectricalTrendChart";
import FeederConsumptionChart from "../components/charts/FeederConsumptionChart";
import QualityStatusBadge from "../components/common/QualityStatusBadge";
import BaselineIndicator from "../components/common/BaselineIndicator";
import KpiCard from "../components/cards/KpiCard";
import ElectricityFlowDistribution from "../components/flows/ElectricityFlowDistribution";
import ElectricityMeterTable from "../components/tables/ElectricityMeterTable";
import {
  DEMO_SNAPSHOT_TIMESTAMP,
  getConsumptionReadings,
  getElectricityKpis,
  getFeederReadings,
} from "../data/mock/electricityData";
import {
  getUnitMismatchCount,
  useElectricityMeasurements,
} from "../hooks/useElectricityMeasurements";
import { useElectricityMeters } from "../hooks/useElectricityMeters";
import {
  getApplicableBaseline,
  getApplicableDemandConfiguration,
} from "../data/mock/baselineData";
import {
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { formatNumber, formatTimestamp } from "../utils/formatters";
import "./ElectricityPage.css";

function ElectricityPage({
  selectedPlant,
  reportingPeriod,
  baselineRecords = [],
  demandConfigurations = [],
}) {
  const [selectedFeeders, setSelectedFeeders] = useState({});
  const [measurement, setMeasurement] = useState("kWh");
  const kpis = useMemo(() => getElectricityKpis(selectedPlant), [selectedPlant]);
  const feeders = useMemo(
    () => getFeederReadings(selectedPlant),
    [selectedPlant],
  );
  const meters = useElectricityMeters();
  const meterRows = meters.status === "success" ? meters.data.rows : [];
  const consumptionReadings = useMemo(
    () => getConsumptionReadings(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const trends = useElectricityMeasurements(reportingPeriod);
  const voltageReadings =
    trends.status === "success" ? trends.data.series.voltage : [];
  const currentReadings =
    trends.status === "success" ? trends.data.series.current : [];
  const powerFactorReadings =
    trends.status === "success" ? trends.data.series.powerFactor : [];
  const totalUnitMismatches = getUnitMismatchCount(trends.data);

  const selectedFeederId =
    selectedFeeders[selectedPlant] ?? feeders[0]?.feederId ?? "";
  const selectFeeder = (feederId) => {
    setSelectedFeeders((current) => ({ ...current, [selectedPlant]: feederId }));
  };

  const selectedFeeder = feeders.find(
    (feeder) => feeder.feederId === selectedFeederId,
  );
  const chartReadings = measurement === "kWh" ? consumptionReadings : [];
  const periodEnergyActual = sumValidPeriodReadings(
    consumptionReadings,
    reportingPeriod,
    "energyConsumption",
  );
  const energyActual =
    measurement === "kWh" ? periodEnergyActual : { value: null };
  const energyBaseline = getApplicableBaseline({
    records: baselineRecords,
    plant: selectedPlant,
    utilityCategory: "Electricity",
    kpiName: "Energy consumption",
    applicablePeriod: baselinePeriodForReportingPeriod(reportingPeriod),
    engineeringUnit: measurement,
    effectiveDate: periodEnergyActual.effectiveDate,
  });
  const maximumDemand =
    kpis.find((kpi) => kpi.title === "Maximum Demand")?.value ?? null;
  const demandConfiguration = getApplicableDemandConfiguration(
    demandConfigurations,
    selectedPlant,
    DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10),
  );
  const contractDemand = demandConfiguration?.contractDemandKva ?? null;
  const demandComparison = { utilization: null, headroom: null };

  return (
    <div className="electricity-page">
      <section className="electricity-context" aria-label="Electricity page context">
        <div className="electricity-context-copy">
          <span className="context-label">SELECTED PLANT</span>
          <strong>{selectedPlant}</strong>
        </div>
        <span className="context-divider" aria-hidden="true" />
        <div className="electricity-context-copy">
          <span className="context-label">REPORTING PERIOD</span>
          <strong>{reportingPeriod}</strong>
        </div>
        <span className="context-divider context-last-divider" aria-hidden="true" />
        <div className="electricity-context-copy last-updated">
          <span className="context-label">DEMO SNAPSHOT · LAST UPDATED</span>
          <strong>{formatTimestamp(DEMO_SNAPSHOT_TIMESTAMP)}</strong>
        </div>
        {/* <span className="electricity-demo-indicator">
          <Zap size={13} aria-hidden="true" />
          SIMULATED / DEMO DATA
        </span> */}
      </section>

      <section className="electricity-measurement-selector" aria-label="Energy measurement">
        <div>
          <span className="context-label">ENERGY MEASUREMENT</span>
          <strong>{measurement === "kWh" ? "Active energy" : "Apparent energy"}</strong>
        </div>
        <div className="measurement-options" role="radiogroup" aria-label="Select energy measurement">
          {["kWh", "kVAh"].map((option) => (
            <button
              key={option}
              type="button"
              role="radio"
              aria-checked={measurement === option}
              className={measurement === option ? "selected" : ""}
              onClick={() => setMeasurement(option)}
            >
              {option}
            </button>
          ))}
        </div>
        {measurement === "kVAh" && (
          <p>No separate valid kVAh source data or approved kVAh calculation is configured.</p>
        )}
      </section>

      <section className="demand-monitoring" aria-labelledby="demand-title">
        <div className="electricity-section-heading">
          <div>
            <p className="electricity-kicker">DEMAND MONITORING</p>
            <h2 id="demand-title">Contract demand and today's maximum demand</h2>
          </div>
          <span className="chart-unit-label">kVA</span>
        </div>
        <div className="demand-grid">
          <article><span>Approved contract demand</span><strong>{contractDemand === null ? "Not configured" : `${formatNumber(contractDemand, 1)} kVA`}</strong></article>
          <article><span>Maximum demand sample</span><strong>{maximumDemand === null ? "Unavailable" : `${formatNumber(maximumDemand, 0)} kVA`}</strong></article>
          <article><span>Demand utilization</span><strong>{demandComparison.utilization === null ? "Unavailable" : `${formatNumber(demandComparison.utilization, 1)}%`}</strong></article>
          <article><span>Demand headroom</span><strong>{demandComparison.headroom === null ? "Unavailable" : `${formatNumber(demandComparison.headroom, 0)} kVA`}</strong></article>
          <article><span>Warning threshold</span><strong>{demandConfiguration?.warningUtilizationPercent == null ? "Not configured" : `${formatNumber(demandConfiguration.warningUtilizationPercent, 1)}% utilization`}</strong></article>
          <article><span>Critical threshold</span><strong>{demandConfiguration?.criticalUtilizationPercent == null ? "Not configured" : `${formatNumber(demandConfiguration.criticalUtilizationPercent, 1)}% utilization`}</strong></article>
          <article><span>Configured integration interval</span><strong>{demandConfiguration ? `${demandConfiguration.integrationIntervalMinutes} min` : "Not configured"}</strong></article>
        </div>
        <p className="demand-note">Demand uses kVA. The demo maximum-demand sample has no verified integration interval, so utilization and headroom are unavailable even when a contract configuration exists. No limit status is inferred.</p>
      </section>

      <section className="electricity-kpi-section" aria-label="Electricity key performance indicators">
        <p className="electricity-kpi-caption">
          Latest snapshot. Additive totals use valid incoming boundary readings only (sub-feeders
          excluded to avoid double counting); plant Power Factor remains unavailable until an
          approved aggregation basis is configured.
        </p>
        <div className="electricity-kpi-grid">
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
      </section>

      <BaselineIndicator
        actual={energyActual.value}
        baselineRecord={energyBaseline}
        unit={measurement}
        reportingPeriod={reportingPeriod}
      />

      <EnergyConsumptionChart
        readings={chartReadings}
        reportingPeriod={reportingPeriod}
        measurement={measurement}
      />

      <HistoricalConsumptionAnalytics
        selectedPlant={selectedPlant}
        utility="Electricity"
      />

      <section className="performance-section" aria-labelledby="performance-title">
        <div className="electricity-section-heading">
          <div>
            <p className="electricity-kicker">ELECTRICAL PERFORMANCE · LIVE API</p>
            <h2 id="performance-title">Voltage, current &amp; power factor</h2>
            <p className="panel-description">
              {trends.config.meterId
                ? `Single-meter measurements for ${trends.config.meterId}${trends.config.plantId ? ` (plant ${trends.config.plantId})` : ""} · ${reportingPeriod} window. No alarm limits are configured.`
                : "Single-meter trends from the electricity API. Configure VITE_ELECTRICITY_METER_ID to load live measurements."}
            </p>
          </div>
          <span className="performance-period">
            <Activity size={14} aria-hidden="true" />
            {trends.config.meterId
              ? `${reportingPeriod} · ${trends.config.meterId}`
              : "Meter not configured"}
          </span>
        </div>

        {trends.status === "unconfigured" && (
          <div className="performance-status-banner is-unconfigured" role="status">
            <strong>Meter configuration required</strong>
            <span>
              Set <code>VITE_ELECTRICITY_METER_ID</code> (and optionally{" "}
              <code>VITE_ELECTRICITY_PLANT_ID</code>) in <code>frontend/.env.local</code>{" "}
              to load single-meter voltage, current, and power factor trends. Demo plant
              names are not used as backend identifiers, and mixed-meter trends are
              disabled.
            </span>
          </div>
        )}

        {trends.status === "loading" && (
          <div
            className="performance-status-banner is-loading"
            role="status"
            aria-live="polite"
          >
            <strong>Loading live trends</strong>
            <span>
              Fetching voltage, current, and power factor measurements for{" "}
              <code>{trends.config.meterId}</code> ({reportingPeriod})…
            </span>
          </div>
        )}

        {trends.status === "error" && (
          <div className="performance-status-banner is-error" role="alert">
            <div className="performance-status-copy">
              <strong>
                {trends.error?.isServiceUnavailable || trends.error?.isNetworkError
                  ? "Backend unavailable"
                  : "Unable to load measurements"}
              </strong>
              <span>{trends.error?.message}</span>
            </div>
            <button
              type="button"
              className="performance-retry-button"
              onClick={trends.refetch}
            >
              Retry
            </button>
          </div>
        )}

        {trends.status === "empty" && totalUnitMismatches === 0 && (
          <div className="performance-status-banner is-empty" role="status">
            <strong>No measurements available</strong>
            <span>
              No voltage, current, or power factor measurements were found for meter{" "}
              <code>{trends.config.meterId}</code> in the {reportingPeriod} reporting
              window.
            </span>
          </div>
        )}

        {(trends.status === "success" || trends.status === "empty") &&
          totalUnitMismatches > 0 && (
            <div className="performance-status-banner is-warning" role="status">
              <strong>
                {trends.status === "empty"
                  ? "All measurements excluded due to unit mismatch"
                  : "Unit mismatch excluded"}
              </strong>
              <span>
                {totalUnitMismatches} measurement
                {totalUnitMismatches === 1 ? " was" : "s were"} excluded because the
                reported engineering unit did not match the chart unit (V, A, or
                ratio). No silent unit conversion is performed.
              </span>
            </div>
          )}

        <div className="electrical-trend-grid">
          <ElectricalTrendChart
            title="Voltage trend"
            unit="V"
            color="#3478d6"
            readings={voltageReadings}
            reportingPeriod={reportingPeriod}
          />
          <ElectricalTrendChart
            title="Current trend"
            unit="A"
            color="#7863c8"
            readings={currentReadings}
            reportingPeriod={reportingPeriod}
          />
          <ElectricalTrendChart
            title="Power factor trend"
            unit="ratio"
            axisUnit=""
            color="#1593a2"
            readings={powerFactorReadings}
            reportingPeriod={reportingPeriod}
          />
        </div>
      </section>

      <ElectricityFlowDistribution
        key={selectedPlant}
        selectedPlant={selectedPlant}
        reportingPeriod={reportingPeriod}
      />

      <ElectricityMeterTable
        rows={meterRows}
        status={meters.status}
        error={meters.error}
        onRetry={meters.refetch}
        unresolvedMeasurements={meters.data?.unresolvedMeasurements ?? 0}
        plantFilter={meters.config.plantId}
      />

      <section className="electricity-panel feeder-panel" aria-labelledby="feeder-title">
        <div className="electricity-panel-heading">
          <div>
            <p className="electricity-kicker">FEEDER-WISE ANALYSIS</p>
            <h2 id="feeder-title">Energy by feeder</h2>
            <p className="panel-description">
              Select a bar or feeder to view its associated sample information.
            </p>
          </div>
          <span className="chart-unit-label">kWh</span>
        </div>

        <div className="feeder-analysis-layout">
          <FeederConsumptionChart
            feeders={feeders}
            selectedFeederId={selectedFeederId}
            onSelectFeeder={selectFeeder}
          />

          <aside className="feeder-detail-card" aria-label="Selected feeder details">
            <label htmlFor="feeder-select">Selected feeder</label>
            <select
              id="feeder-select"
              value={selectedFeederId}
              onChange={(event) => selectFeeder(event.target.value)}
            >
              {feeders.map((feeder) => (
                <option key={feeder.feederId} value={feeder.feederId}>
                  {feeder.feederName}
                </option>
              ))}
            </select>

            {selectedFeeder ? (
              <>
                <div className="feeder-detail-reading">
                  <span>Energy consumption</span>
                  <strong>
                    {formatNumber(selectedFeeder.value, 1)}
                    <small> kWh</small>
                  </strong>
                </div>
                <div className="feeder-detail-row">
                  <span>Feeder ID</span>
                  <strong>{selectedFeeder.feederId}</strong>
                </div>
                <div className="feeder-detail-row">
                  <span>Associated meter</span>
                  <strong>{selectedFeeder.meterId}</strong>
                </div>
                <div className="feeder-detail-row feeder-detail-quality">
                  <span>Data quality</span>
                  <QualityStatusBadge status={selectedFeeder.qualityStatus} />
                </div>
                <p className="feeder-detail-note">
                  Values are illustrative and do not represent live feeder telemetry.
                </p>
              </>
            ) : (
              <p className="chart-empty-state">No feeder is selected.</p>
            )}
          </aside>
        </div>
      </section>
    </div>
  );
}

export default ElectricityPage;
