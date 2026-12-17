import { useMemo, useState } from "react";
import KpiCard from "../components/cards/KpiCard";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import WaterConsumptionChart from "../components/charts/WaterConsumptionChart";
import WaterFlowRateChart from "../components/charts/WaterFlowRateChart";
import WaterSourceConsumptionChart from "../components/charts/WaterSourceConsumptionChart";
import QualityStatusBadge from "../components/common/QualityStatusBadge";
import BaselineIndicator from "../components/common/BaselineIndicator";
import WaterMeterTable from "../components/tables/WaterMeterTable";
import {
  getWaterConsumptionReadings,
  getWaterFlowRateReadings,
  getWaterKpis,
  getWaterMeterRows,
  getWaterSources,
  WATER_DEMO_SNAPSHOT_TIMESTAMP,
} from "../data/mock/waterData";
import { getApplicableBaseline } from "../data/mock/baselineData";
import {
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { formatNumber, formatTimestamp } from "../utils/formatters";
import "./WaterPage.css";

function WaterPage({ selectedPlant, reportingPeriod, baselineRecords = [] }) {
  const [selectedSources, setSelectedSources] = useState({});
  const kpis = useMemo(() => getWaterKpis(selectedPlant), [selectedPlant]);
  const meterRows = useMemo(
    () => getWaterMeterRows(selectedPlant),
    [selectedPlant],
  );
  const sources = useMemo(() => getWaterSources(selectedPlant), [selectedPlant]);
  const consumptionReadings = useMemo(
    () => getWaterConsumptionReadings(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const waterActual = sumValidPeriodReadings(
    consumptionReadings,
    reportingPeriod,
    "totalVolume",
  );
  const waterBaseline = getApplicableBaseline({
    records: baselineRecords,
    plant: selectedPlant,
    utilityCategory: "Water",
    kpiName: "Water consumption",
    applicablePeriod: baselinePeriodForReportingPeriod(reportingPeriod),
    engineeringUnit: "KL",
    effectiveDate: waterActual.effectiveDate,
  });

  const selectedSourceId =
    selectedSources[selectedPlant] ?? sources[0]?.sourceId ?? "";
  const selectedSource =
    sources.find((source) => source.sourceId === selectedSourceId) ?? null;
  const flowRateReadings = useMemo(
    () =>
      selectedSource
        ? getWaterFlowRateReadings(selectedPlant, selectedSource.sourceId)
        : [],
    [selectedPlant, selectedSource],
  );

  function selectSource(sourceId) {
    setSelectedSources((current) => ({
      ...current,
      [selectedPlant]: sourceId,
    }));
  }

  return (
    <div className="water-page">
      <section className="water-context" aria-label="Water page context">
        <div className="water-context-copy">
          <span className="water-context-label">SELECTED PLANT</span>
          <strong>{selectedPlant}</strong>
        </div>
        <span className="water-context-divider" aria-hidden="true" />
        <div className="water-context-copy">
          <span className="water-context-label">REPORTING PERIOD</span>
          <strong>{reportingPeriod}</strong>
        </div>
        <span className="water-context-divider water-context-last-divider" aria-hidden="true" />
        <div className="water-context-copy water-last-updated">
          <span className="water-context-label">DEMO SNAPSHOT · LAST UPDATED</span>
          <strong>{formatTimestamp(WATER_DEMO_SNAPSHOT_TIMESTAMP)}</strong>
        </div>
        {/* <span className="water-demo-indicator">
          <Droplet size={13} aria-hidden="true" />
          SIMULATED / DEMO DATA
        </span> */}
      </section>

      <section className="water-kpi-section" aria-label="Water key performance indicators">
        <p className="water-kpi-caption">
          KPI totals use valid readings only. Water intensity remains unavailable
          until time- and scope-aligned production data is configured; reuse requires
          valid total and reuse measurements.
        </p>
        <div className="water-kpi-grid">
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
        actual={waterActual.value}
        baselineRecord={waterBaseline}
        unit="KL"
        reportingPeriod={reportingPeriod}
      />

      <WaterConsumptionChart
        readings={consumptionReadings}
        reportingPeriod={reportingPeriod}
      />

      <HistoricalConsumptionAnalytics
        selectedPlant={selectedPlant}
        utility="Water"
      />

      <WaterFlowRateChart
        readings={flowRateReadings}
        selectedSource={selectedSource}
      />

      <section className="water-panel" aria-labelledby="water-source-title">
        <div className="water-panel-heading">
          <div>
            <p className="water-kicker">SOURCE-WISE ANALYSIS</p>
            <h2 id="water-source-title">Water consumption by source</h2>
            <p className="water-panel-description">
              Select an illustrative source to inspect its sample readings and meter.
            </p>
          </div>
          <span className="water-unit-label">KL</span>
        </div>

        <p className="water-source-disclaimer">
          Source names and locations are illustrative examples, not confirmed plant
          infrastructure. Contribution uses available valid or stale sample readings.
        </p>

        <div className="water-source-layout">
          <WaterSourceConsumptionChart
            sources={sources}
            selectedSourceId={selectedSourceId}
            onSelectSource={selectSource}
          />

          <aside className="water-detail-card" aria-label="Selected source details">
            <label htmlFor="water-source-select">Selected illustrative source</label>
            <select
              id="water-source-select"
              value={selectedSourceId}
              onChange={(event) => selectSource(event.target.value)}
            >
              {sources.map((source) => (
                <option key={source.sourceId} value={source.sourceId}>
                  {source.sourceName}
                </option>
              ))}
            </select>

            {selectedSource ? (
              <>
                <div className="water-primary-reading">
                  <span>Total consumption</span>
                  <strong>
                    {selectedSource.totalVolume === null
                      ? "Unavailable"
                      : formatNumber(selectedSource.totalVolume, 1)}
                    {selectedSource.totalVolume !== null && <small> KL</small>}
                  </strong>
                </div>
                <div className="water-detail-row">
                  <span>Contribution</span>
                  <strong>
                    {selectedSource.contributionPercent === null
                      ? "Unavailable"
                      : `${formatNumber(selectedSource.contributionPercent, 1)}%`}
                  </strong>
                </div>
                <div className="water-detail-row">
                  <span>Associated meter</span>
                  <strong>{selectedSource.meterId}</strong>
                </div>
                <div className="water-detail-row">
                  <span>Sample area</span>
                  <strong>{selectedSource.area}</strong>
                </div>
                <div className="water-detail-row water-detail-quality">
                  <span>Data quality</span>
                  <QualityStatusBadge status={selectedSource.qualityStatus} />
                </div>
              </>
            ) : (
              <p className="water-empty-state">No source is selected.</p>
            )}
          </aside>
        </div>
      </section>

      <WaterMeterTable rows={meterRows} sources={sources} />
    </div>
  );
}

export default WaterPage;
