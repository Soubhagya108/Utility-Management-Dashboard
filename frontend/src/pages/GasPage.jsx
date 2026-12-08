import { useMemo, useState } from "react";
import { Flame } from "lucide-react";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import KpiCard from "../components/cards/KpiCard";
import GasMeterTable from "../components/tables/GasMeterTable";
import QualityStatusBadge from "../components/common/QualityStatusBadge";
import BaselineIndicator from "../components/common/BaselineIndicator";
import {
  GasAreaConsumptionChart,
  GasConsumptionComparisonChart,
  GasTrendChart,
} from "../components/charts/GasCharts";
import {
  GAS_DEMO_SNAPSHOT_TIMESTAMP,
  getGasAreas,
  getGasConfiguration,
  getGasConsumptionReadings,
  getGasKpis,
  getGasMeterRows,
  getGasPerformanceReadings,
} from "../data/mock/gasData";
import { getApplicableBaseline } from "../data/mock/baselineData";
import {
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { formatNumber, formatTimestamp } from "../utils/formatters";
import "./GasPage.css";

function GasPage({ selectedPlant, reportingPeriod, baselineRecords = [] }) {
  const [selectedAreas, setSelectedAreas] = useState({});
  const [selectedMeters, setSelectedMeters] = useState({});
  const configuration = getGasConfiguration(selectedPlant);
  const kpis = useMemo(
    () => getGasKpis(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const meterRows = useMemo(
    () => getGasMeterRows(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const areas = useMemo(
    () => getGasAreas(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const consumptionReadings = useMemo(
    () => getGasConsumptionReadings(selectedPlant, reportingPeriod),
    [selectedPlant, reportingPeriod],
  );
  const gasActual = sumValidPeriodReadings(
    consumptionReadings,
    reportingPeriod,
    "gasConsumption",
  );
  const gasBaseline = getApplicableBaseline({
    records: baselineRecords,
    plant: selectedPlant,
    utilityCategory: "Gas",
    kpiName: "Gas consumption",
    applicablePeriod: baselinePeriodForReportingPeriod(reportingPeriod),
    engineeringUnit: configuration?.consumptionUnit ?? "",
    effectiveDate: gasActual.effectiveDate,
  });
  const flowReadings = useMemo(
    () => getGasPerformanceReadings(selectedPlant, "flowRate"),
    [selectedPlant],
  );
  const pressureReadings = useMemo(
    () => getGasPerformanceReadings(selectedPlant, "pressure"),
    [selectedPlant],
  );
  const selectedAreaId =
    selectedAreas[selectedPlant] ?? areas[0]?.areaId ?? "";
  const selectedArea =
    areas.find((area) => area.areaId === selectedAreaId) ?? null;
  const selectedMeterId =
    selectedMeters[selectedPlant] ?? meterRows[0]?.meterId ?? "";
  const selectedMeter =
    meterRows.find((meter) => meter.meterId === selectedMeterId) ?? null;

  function selectArea(areaId) {
    setSelectedAreas((current) => ({
      ...current,
      [selectedPlant]: areaId,
    }));
  }

  function selectMeter(meterId) {
    setSelectedMeters((current) => ({
      ...current,
      [selectedPlant]: meterId,
    }));
  }

  if (!configuration) {
    return (
      <section className="gas-config-error" role="alert">
        Gas configuration is unavailable for {selectedPlant}. No gas type or unit
        will be inferred.
      </section>
    );
  }

  return (
    <div className="gas-page">
      <section className="gas-context" aria-label="Gas page context">
        <div className="gas-context-copy">
          <span className="gas-context-label">SELECTED PLANT</span>
          <strong>{selectedPlant}</strong>
        </div>
        <span className="gas-context-divider" aria-hidden="true" />
        <div className="gas-context-copy">
          <span className="gas-context-label">REPORTING PERIOD</span>
          <strong>{reportingPeriod}</strong>
        </div>
        <span className="gas-context-divider gas-context-last-divider" aria-hidden="true" />
        <div className="gas-context-copy gas-last-updated">
          <span className="gas-context-label">DEMO SNAPSHOT · LAST UPDATED</span>
          <strong>{formatTimestamp(GAS_DEMO_SNAPSHOT_TIMESTAMP)}</strong>
        </div>
        <div className="gas-type-context">
          <Flame size={14} aria-hidden="true" />
          <span>
            <small>ILLUSTRATIVE GAS CONFIG</small>
            <strong>
              {configuration.gasType} · {configuration.consumptionUnit}
            </strong>
          </span>
        </div>
        <span className="gas-demo-indicator">SIMULATED / DEMO DATA</span>
      </section>

      <section className="gas-kpi-section" aria-label="Gas key performance indicators">
        <p className="gas-kpi-caption">
          Totals use valid sample measurements only. Consumption is displayed in
          the selected plant&apos;s configured gas unit; no conversion is applied
          between SCM, Nm³, m³ or mass units.
        </p>
        <div className="gas-kpi-grid">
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
        <p className="gas-kpi-method-note">
          No synchronized production measurement or approved gas tariff is
          configured, so gas intensity and estimated cost are unavailable.
        </p>
      </section>

      <BaselineIndicator
        actual={gasActual.value}
        baselineRecord={gasBaseline}
        unit={configuration.consumptionUnit}
        reportingPeriod={reportingPeriod}
      />

      <GasConsumptionComparisonChart
        readings={consumptionReadings}
        reportingPeriod={reportingPeriod}
        unit={configuration.consumptionUnit}
      />

      <HistoricalConsumptionAnalytics selectedPlant={selectedPlant} utility="Gas" />

      <div className="gas-trend-grid">
        <GasTrendChart
          title="Gas flow-rate trends"
          readings={flowReadings}
          meters={meterRows}
          selectedMeterId={selectedMeterId}
          unit={configuration.flowRateUnit}
          parameter="flow"
        />
        <GasTrendChart
          title="Gas pressure trends"
          readings={pressureReadings}
          meters={meterRows}
          selectedMeterId={selectedMeterId}
          unit={configuration.pressureUnit}
          parameter="pressure"
        />
      </div>

      <div className="gas-area-grid">
        <GasAreaConsumptionChart
          areas={areas}
          selectedAreaId={selectedAreaId}
          onSelectArea={selectArea}
          unit={configuration.consumptionUnit}
        />

        <section
          className="gas-panel gas-detail-panel"
          aria-labelledby="gas-area-detail-title"
        >
          <div className="gas-panel-heading">
            <div>
              <p className="gas-kicker">MAPPED SOURCE DETAIL</p>
              <h2 id="gas-area-detail-title">Selected area</h2>
              <p className="gas-panel-description">
                Choose an illustrative mapping to inspect its available sample
                readings.
              </p>
            </div>
          </div>

          <label className="gas-select-label" htmlFor="gas-area-select">
            Sample area
          </label>
          <select
            id="gas-area-select"
            className="gas-detail-select"
            value={selectedAreaId}
            onChange={(event) => selectArea(event.target.value)}
          >
            {areas.map((area) => (
              <option key={area.areaId} value={area.areaId}>
                {area.area}
              </option>
            ))}
          </select>

          {selectedArea ? (
            <>
              <div className="gas-selected-heading">
                <div>
                  <strong>{selectedArea.area}</strong>
                  <span>{selectedArea.sourceName}</span>
                </div>
                <QualityStatusBadge status={selectedArea.qualityStatus} />
              </div>
              <div className="gas-selected-metrics">
                <div>
                  <span>Consumption</span>
                  <strong>
                    {selectedArea.consumption === null
                      ? "Unavailable"
                      : `${formatNumber(selectedArea.consumption, 1)} ${configuration.consumptionUnit}`}
                  </strong>
                </div>
                <div>
                  <span>Contribution</span>
                  <strong>
                    {selectedArea.contributionPercent === null
                      ? "Unavailable"
                      : `${formatNumber(selectedArea.contributionPercent, 1)}%`}
                  </strong>
                </div>
                <div>
                  <span>Associated meter</span>
                  <strong>{selectedArea.meterId}</strong>
                </div>
                <div>
                  <span>Last communication</span>
                  <strong>{formatTimestamp(selectedArea.lastCommunication)}</strong>
                </div>
              </div>
            </>
          ) : (
            <p className="gas-empty-state">No sample area is selected.</p>
          )}
        </section>
      </div>

      <section
        className="gas-panel gas-meter-selection"
        aria-labelledby="gas-meter-detail-title"
      >
        <div className="gas-panel-heading">
          <div>
            <p className="gas-kicker">METER DETAIL</p>
            <h2 id="gas-meter-detail-title">Selected gas meter</h2>
            <p className="gas-panel-description">
              Selection highlights this meter in the flow and pressure trends.
            </p>
          </div>
        </div>
        <label className="gas-select-label" htmlFor="gas-meter-select">
          Gas meter
        </label>
        <select
          id="gas-meter-select"
          className="gas-detail-select"
          value={selectedMeterId}
          onChange={(event) => selectMeter(event.target.value)}
        >
          {meterRows.map((meter) => (
            <option key={meter.meterId} value={meter.meterId}>
              {meter.name} · {meter.meterId}
            </option>
          ))}
        </select>
        {selectedMeter ? (
          <div className="gas-meter-summary">
            <span>
              {selectedMeter.gasType} · {selectedMeter.consumptionUnit}
            </span>
            <span>{selectedMeter.meterId}</span>
            <QualityStatusBadge status={selectedMeter.qualityStatus} />
          </div>
        ) : null}
      </section>

      <p className="gas-data-disclaimer">
        Gas types, readings, meter names, sources and areas are illustrative
        configuration examples, not confirmed fuels, infrastructure or live
        telemetry. No unit conversions, gas-leak detection, safety thresholds or
        alarm conditions are implemented.
      </p>

      <GasMeterTable
        rows={meterRows}
        reportingPeriod={reportingPeriod}
        consumptionUnit={configuration.consumptionUnit}
        flowRateUnit={configuration.flowRateUnit}
        pressureUnit={configuration.pressureUnit}
      />
    </div>
  );
}

export default GasPage;
