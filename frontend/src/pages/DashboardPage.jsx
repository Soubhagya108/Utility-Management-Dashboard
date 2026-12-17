import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Activity, Gauge, Menu } from "lucide-react";
import "../App.css";
import KpiCard from "../components/cards/KpiCard";
import BaselineIndicator from "../components/common/BaselineIndicator";
import ElectricalDemandMonitoring from "../components/charts/ElectricalDemandMonitoring";
import ElectricityFlowPreview from "../components/flows/ElectricityFlowPreview";
import HistoricalConsumptionAnalytics from "../components/charts/HistoricalConsumptionAnalytics";
import Sidebar from "../components/layout/Sidebar";
import { periods, plantData } from "../data/mock/plantData";
import {
  approveBaselineDraft,
  approveDemandConfigurationDraft,
  createBaselineRevision,
  initialDemandConfigurations,
  initialBaselineRecords,
  saveDemandConfigurationDraft,
  saveBaselineDraft,
  getApplicableBaseline,
  getApplicableDemandConfiguration,
} from "../data/mock/baselineData";
import {
  DEMO_SNAPSHOT_TIMESTAMP,
  getConsumptionReadings as getElectricityConsumptionReadings,
} from "../data/mock/electricityData";
import { getWaterConsumptionReadings } from "../data/mock/waterData";
import { getAirConsumptionReadings } from "../data/mock/compressedAirData";
import {
  getGasConsumptionReadings,
  getGasConfiguration,
} from "../data/mock/gasData";
import {
  calculateBaselineComparison,
  baselinePeriodForReportingPeriod,
  sumValidPeriodReadings,
} from "../utils/energyIntelligence";
import { formatNumber } from "../utils/formatters";
import { getUtilityMeterRecords } from "../data/managementData";

const ElectricityPage = lazy(() => import("./ElectricityPage"));
const WaterPage = lazy(() => import("./WaterPage"));
const CompressedAirPage = lazy(() => import("./CompressedAirPage"));
const GasPage = lazy(() => import("./GasPage"));
const ProductionPage = lazy(() =>
  import("./OperationsPages").then((module) => ({
    default: module.ProductionPage,
  })),
);
const PlantDrilldownPage = lazy(() =>
  import("./OperationsPages").then((module) => ({
    default: module.PlantDrilldownPage,
  })),
);
const DieselPage = lazy(() =>
  import("./OperationsPages").then((module) => ({
    default: module.DieselPage,
  })),
);
const AlertsPage = lazy(() =>
  import("./OperationsPages").then((module) => ({
    default: module.AlertsPage,
  })),
);
const ReportsPage = lazy(() =>
  import("./OperationsPages").then((module) => ({
    default: module.ReportsPage,
  })),
);
const BaselineManagementPage = lazy(() =>
  import("./ManagementPages").then((module) => ({
    default: module.BaselineManagementPage,
  })),
);
function DashboardPage() {
  const [selectedPlant, setSelectedPlant] = useState("Chakan");
  const [selectedPeriod, setSelectedPeriod] = useState("Today");
  const [activePage, setActivePage] = useState("Overview");
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(
    () => localStorage.getItem("utility-dashboard-sidebar-collapsed") === "true",
  );
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [baselineRecords, setBaselineRecords] = useState(initialBaselineRecords);
  const [demandConfigurations, setDemandConfigurations] = useState(
    initialDemandConfigurations,
  );
  useEffect(() => {
    localStorage.setItem(
      "utility-dashboard-sidebar-collapsed",
      String(isSidebarCollapsed),
    );
  }, [isSidebarCollapsed]);
  const handleSidebarNavigate = (page) => {
    setActivePage(page);
    setIsMobileSidebarOpen(false);
  };
  const handleOpenElectricityFlow = () => {
    setActivePage("Electricity");
    setIsMobileSidebarOpen(false);
    window.setTimeout(() => {
      document
        .getElementById("electricity-flow-distribution")
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 120);
  };
  const currentPlant = plantData[selectedPlant];
  const isElectricityPage = activePage === "Electricity";
  const isWaterPage = activePage === "Water";
  const isCompressedAirPage = activePage === "Compressed air";
  const isGasPage = activePage === "Gas";
  const isProductionPage = activePage === "Production & efficiency";
  const isDrilldownPage = activePage === "Plant drill-down";
  const isDieselPage = activePage === "Diesel / DG";
  const isAlertsPage = activePage === "Alerts";
  const isReportsPage = activePage === "Reports";
  const isAdminPage = activePage === "Admin";
  const overviewComparisons = useMemo(() => {
    const dataByUtility = {
      Electricity: {
        category: "Electricity",
        kpiName: "Energy consumption",
        unit: "kWh",
        readings: getElectricityConsumptionReadings(selectedPlant, selectedPeriod),
        parameter: "energyConsumption",
      },
      Water: {
        category: "Water",
        kpiName: "Water consumption",
        unit: "KL",
        readings: getWaterConsumptionReadings(selectedPlant, selectedPeriod),
        parameter: "totalVolume",
      },
      "Compressed air": {
        category: "Compressed Air",
        kpiName: "Air volume consumption",
        unit: "Nm³",
        readings: getAirConsumptionReadings(selectedPlant, selectedPeriod),
        parameter: "airDelivery",
      },
      Gas: {
        category: "Gas",
        kpiName: "Gas consumption",
        unit: getGasConfiguration(selectedPlant)?.consumptionUnit ?? "",
        readings: getGasConsumptionReadings(selectedPlant, selectedPeriod),
        parameter: "gasConsumption",
      },
      Diesel: {
        category: "Diesel / DG",
        kpiName: "Diesel consumption",
        unit: "L",
        readings: [],
        parameter: "dieselConsumption",
      },
    };

    return Object.fromEntries(
      Object.entries(dataByUtility).map(([utilityName, data]) => {
        const actual = sumValidPeriodReadings(
          data.readings,
          selectedPeriod,
          data.parameter,
        );
        return [
          utilityName,
          {
            ...actual,
            unit: data.unit,
            baselineRecord: getApplicableBaseline({
              records: baselineRecords,
              plant: selectedPlant,
              utilityCategory: data.category,
              kpiName: data.kpiName,
              applicablePeriod: baselinePeriodForReportingPeriod(selectedPeriod),
              engineeringUnit: data.unit,
              effectiveDate:
                actual.effectiveDate ?? DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10),
            }),
          },
        ];
      }),
    );
  }, [baselineRecords, selectedPlant, selectedPeriod]);
  const powerFactorComparison = useMemo(() => {
    // Plant-level Power Factor requires an approved aggregation basis (kWh/kVAh weighting
    // or designated incomer point). Do not present an unweighted arithmetic average.
    const actual = {
      value: null,
      effectiveDate: DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10),
      qualityStatus: "unavailable",
      staleCount: 0,
    };

    return {
      ...actual,
      unit: "ratio",
      baselineRecord: getApplicableBaseline({
        records: baselineRecords,
        plant: selectedPlant,
        utilityCategory: "Electricity",
        kpiName: "Power Factor",
        applicablePeriod: baselinePeriodForReportingPeriod(selectedPeriod),
        engineeringUnit: "ratio",
        effectiveDate:
          actual.effectiveDate ?? DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10),
      }),
    };
  }, [baselineRecords, selectedPlant, selectedPeriod]);
  const productionComparisons = useMemo(() => {
    const effectiveDate = DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10);
    const applicablePeriod = baselinePeriodForReportingPeriod(selectedPeriod);

    return {
      production: {
        value: null,
        unit: "units",
        qualityStatus: "unavailable",
        baselineRecord: getApplicableBaseline({
          records: baselineRecords,
          plant: selectedPlant,
          utilityCategory: "Production",
          kpiName: "Production quantity",
          applicablePeriod,
          engineeringUnit: "units",
          effectiveDate,
        }),
      },
      intensity: {
        value: null,
        unit: "kWh/unit",
        qualityStatus: "unavailable",
        baselineRecord: getApplicableBaseline({
          records: baselineRecords,
          plant: selectedPlant,
          utilityCategory: "Electricity",
          kpiName: "Electricity consumption per production unit",
          applicablePeriod,
          engineeringUnit: "kWh/unit",
          effectiveDate,
          methodology: "Production-normalized baseline",
        }),
      },
    };
  }, [baselineRecords, selectedPlant, selectedPeriod]);
  const configuredBaselineCount = Object.values(overviewComparisons).filter(
    (comparison) => comparison.baselineRecord,
  ).length;
  const applicableDemandConfiguration = getApplicableDemandConfiguration(
    demandConfigurations,
    selectedPlant,
    DEMO_SNAPSHOT_TIMESTAMP.slice(0, 10),
  );
  const availableUtilityCount = Object.values(overviewComparisons).filter(
    (comparison) => comparison.value !== null,
  ).length;
  const utilityQualityExceptions = getUtilityMeterRecords(
    selectedPlant,
    selectedPeriod,
  ).filter((record) => record.qualityStatus !== "valid").length;
  const thresholdExceptions = [
    ...Object.values(overviewComparisons),
    powerFactorComparison,
  ].filter(
    (comparison) => {
      if (!comparison.baselineRecord || comparison.value === null) {
        return false;
      }
      const result = calculateBaselineComparison(
        comparison.value,
        comparison.baselineRecord.baselineValue,
        comparison.baselineRecord.performanceDirection,
        comparison.baselineRecord.thresholds,
      );
      return ["Warning", "Critical"].includes(result.thresholdStatus);
    },
  ).length;

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        setActivePage={handleSidebarNavigate}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed((collapsed) => !collapsed)}
        isMobileOpen={isMobileSidebarOpen}
        onCloseMobile={() => setIsMobileSidebarOpen(false)}
      />

      <main className="main-content">
        <header className="topbar">
          <button
            className="mobile-nav-toggle"
            type="button"
            aria-label="Open navigation"
            aria-expanded={isMobileSidebarOpen}
            aria-controls="main-navigation"
            onClick={() => setIsMobileSidebarOpen(true)}
          >
            <Menu size={18} aria-hidden="true" />
            <span>Menu</span>
          </button>
          <div className="page-heading">
            <p className="eyebrow">
              {isWaterPage
                ? "INDUSTRIAL WATER MANAGEMENT"
                : isCompressedAirPage
                  ? "INDUSTRIAL AIR SYSTEM MANAGEMENT"
                  : isGasPage
                    ? "INDUSTRIAL GAS MANAGEMENT"
                  : isProductionPage
                    ? "PRODUCTION & EFFICIENCY"
                  : isReportsPage
                    ? "UTILITY REPORTING"
                  : isAdminPage
                    ? "BASELINE GOVERNANCE"
                  : "INDUSTRIAL ENERGY MANAGEMENT"}
            </p>
            <h1>
              {activePage === "Overview"
                ? "Operations overview"
                : isElectricityPage
                  ? "Electricity Monitoring"
                  : isWaterPage
                    ? "Water Management"
                    : isCompressedAirPage
                      ? "Compressed Air Management"
                      : isGasPage
                        ? "Gas Management"
                        : isProductionPage
                          ? "Production & efficiency"
                          : isDrilldownPage
                            ? "Plant drill-down"
                          : isDieselPage
                            ? "Diesel / DG Management"
                            : isAlertsPage
                              ? "Alerts and exceptions"
                        : isReportsPage
                          ? "Management reports"
                        : isAdminPage
                          ? "Baseline management"
                    : activePage}
            </h1>
            <p className="page-subtitle">
              {isElectricityPage
                ? "Monitor energy use and electrical performance across your selected plant."
                : isWaterPage
                  ? "Monitor water consumption, flow and reuse across your selected plant."
                  : isCompressedAirPage
                    ? "Monitor compressed-air consumption, pressure and compressor performance across your selected plant."
                  : isGasPage
                    ? "Monitor configured gas consumption, flow and pressure across your selected plant."
                  : isProductionPage
                    ? "Review the available production snapshot and identify missing production, sales and synchronization data."
                    : isDrilldownPage
                      ? "Inspect the available demo meter hierarchy, equipment readings, quality and trends."
                    : isDieselPage
                      ? "Review Diesel / DG monitoring readiness without inferring unavailable fuel or generation readings."
                    : isAlertsPage
                      ? "Review demo data-quality exceptions and applicable baseline-threshold alerts."
                  : isReportsPage
                    ? "Configure report context, preview available demo data and export supported CSV files."
                  : isAdminPage
                    ? "Review draft and approved baseline configurations and their version history."
                  : "Monitor utility performance across your manufacturing operations."}
            </p>
          </div>

          <div className="toolbar">
            <label className="plant-control">
              <span className="control-label">Plant</span>
              <span className="select-wrap">
                <select
                  aria-label="Select plant"
                  value={selectedPlant}
                  onChange={(event) => setSelectedPlant(event.target.value)}
                >
                  {Object.keys(plantData).map((plant) => (
                    <option key={plant} value={plant}>
                      {plant}
                    </option>
                  ))}
                </select>
              </span>
            </label>

            <div className="period-control">
              <span className="control-label">Reporting period</span>
              <div className="period-options" aria-label="Reporting period">
                {periods.map((period) => (
                  <button
                    key={period}
                    type="button"
                    aria-pressed={selectedPeriod === period}
                    className={selectedPeriod === period ? "selected" : ""}
                    onClick={() => setSelectedPeriod(period)}
                  >
                    {period}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </header>

        {activePage === "Overview" ? (
          <div className="workspace">
            {/* <div className="simulation-notice" role="note">
              <span className="notice-indicator" />
              <div>
                <strong>Simulated demo data</strong>
                <span>
                  These illustrative values are not live plant readings. The reporting
                  period selector is part of the Phase 1 interface shell.
                </span>
              </div>
            </div> */}

            <section className="overview-section" aria-labelledby="utility-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">UTILITY PERFORMANCE</p>
                  <h2 id="utility-heading">Utility overview</h2>
                </div>
                <span className="section-context">
                  {selectedPlant} plant <span aria-hidden="true">·</span> {selectedPeriod}
                </span>
              </div>

              <div className="kpi-grid">
                {currentPlant.utilities.map((utility) => {
                  const comparison = overviewComparisons[utility.title];
                  return (
                    <div className="overview-utility-card" key={utility.title}>
                      <KpiCard
                        {...utility}
                        reportingPeriod={selectedPeriod}
                        value={
                          comparison.value === null
                            ? "Unavailable"
                            : formatNumber(comparison.value, 1)
                        }
                        unit={comparison.unit}
                      />
                      <BaselineIndicator
                        compact
                        actual={comparison.value}
                        baselineRecord={comparison.baselineRecord}
                        unit={comparison.unit}
                        reportingPeriod={selectedPeriod}
                        qualityStatus={comparison.qualityStatus}
                        staleCount={comparison.staleCount}
                      />
                    </div>
                  );
                })}
                <div className="overview-utility-card" key="Power Factor">
                  <KpiCard
                    title="Power factor"
                    reportingPeriod={selectedPeriod}
                    value={
                      powerFactorComparison.value === null
                        ? "Unavailable"
                        : formatNumber(powerFactorComparison.value, 3)
                    }
                    unit={powerFactorComparison.unit}
                    icon={Activity}
                    tone="amber"
                  />
                  <BaselineIndicator
                    compact
                    actual={powerFactorComparison.value}
                    baselineRecord={powerFactorComparison.baselineRecord}
                    unit={powerFactorComparison.unit}
                    reportingPeriod={selectedPeriod}
                    performanceDirection="higher"
                    qualityStatus={powerFactorComparison.qualityStatus}
                    staleCount={powerFactorComparison.staleCount}
                  />
                </div>
              </div>
            </section>

            <ElectricalDemandMonitoring
              key={selectedPlant}
              selectedPlant={selectedPlant}
              demandConfigurations={demandConfigurations}
            />

            <HistoricalConsumptionAnalytics
              selectedPlant={selectedPlant}
              showUtilitySelector
            />

            <ElectricityFlowPreview
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              onOpenFlowView={handleOpenElectricityFlow}
            />

            <section className="management-indicators" aria-labelledby="management-indicators-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">MANAGEMENT INTELLIGENCE</p>
                  <h2 id="management-indicators-heading">Configuration and data status</h2>
                </div>
                <span className="sample-tag">Illustrative</span>
              </div>
              <div className="indicator-grid">
                <article>
                  <span>Utility baselines</span>
                  <strong>{configuredBaselineCount} of 5 configured</strong>
                  <p>
                    Approved targets matching the selected plant and reporting period.
                  </p>
                </article>
                <article>
                  <span>Contract demand</span>
                  <strong>
                    {applicableDemandConfiguration ? "Configured" : "Not configured"}
                  </strong>
                  <p>
                    Configured limits apply only to an applicable meter; the demand
                    trend uses illustrative intervals and is not live.
                  </p>
                </article>
                <article>
                  <span>Utility data availability</span>
                  <strong>{availableUtilityCount} of 5 utilities available</strong>
                  <p>
                    Available means a valid demo period total exists; this is not
                    live meter health.
                  </p>
                </article>
                <article>
                  <span>Production-normalized actual</span>
                  <strong>Unavailable</strong>
                  <p>No synchronized production series is available for target comparison.</p>
                </article>
                <article>
                  <span>Operational alerts</span>
                  <strong>
                    {utilityQualityExceptions + thresholdExceptions} demo exceptions
                  </strong>
                  <p>
                    Derived from sample data quality and applicable configured
                    thresholds; no live alert service is connected.
                  </p>
                </article>
              </div>
            </section>

            <section className="production-section" aria-labelledby="production-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">OPERATING CONTEXT</p>
                  <h2 id="production-heading">Production &amp; energy intensity</h2>
                </div>
                <span className="sample-tag">Illustrative</span>
              </div>

              <div className="production-card">
                <div className="production-intro">
                  <span className="production-icon">
                    <Gauge size={20} aria-hidden="true" />
                  </span>
                  <div>
                    <h3>Selected-period comparison · {selectedPeriod}</h3>
                    <p>
                      Production readings are not synchronized with utility data;
                      no production values are inferred.
                    </p>
                  </div>
                </div>
                <div className="production-metrics">
                  <div className="production-metric">
                    <span>Production quantity · {selectedPeriod}</span>
                    <strong>Unavailable<small> units</small></strong>
                    <BaselineIndicator
                      compact
                      actual={productionComparisons.production.value}
                      baselineRecord={productionComparisons.production.baselineRecord}
                      unit={productionComparisons.production.unit}
                      reportingPeriod={selectedPeriod}
                      performanceDirection="higher"
                      qualityStatus={productionComparisons.production.qualityStatus}
                    />
                  </div>
                  <div className="production-metric">
                    <span>Electricity consumption · {selectedPeriod}</span>
                    <strong>
                      {overviewComparisons.Electricity.value === null
                        ? "Unavailable"
                        : formatNumber(overviewComparisons.Electricity.value, 1)}
                      <small> kWh</small>
                    </strong>
                    <BaselineIndicator
                      compact
                      actual={overviewComparisons.Electricity.value}
                      baselineRecord={overviewComparisons.Electricity.baselineRecord}
                      unit={overviewComparisons.Electricity.unit}
                      reportingPeriod={selectedPeriod}
                      qualityStatus={overviewComparisons.Electricity.qualityStatus}
                      staleCount={overviewComparisons.Electricity.staleCount}
                    />
                  </div>
                  <div className="production-metric">
                    <span>Electricity per production unit · {selectedPeriod}</span>
                    <strong>Unavailable<small> kWh/unit</small></strong>
                    <BaselineIndicator
                      compact
                      actual={productionComparisons.intensity.value}
                      baselineRecord={productionComparisons.intensity.baselineRecord}
                      unit={productionComparisons.intensity.unit}
                      reportingPeriod={selectedPeriod}
                      qualityStatus={productionComparisons.intensity.qualityStatus}
                    />
                  </div>
                </div>
              </div>
            </section>
          </div>
        ) : isElectricityPage ? (
          <Suspense
            fallback={
              <section className="module-placeholder" aria-live="polite">
                <p>Loading electricity monitoring…</p>
              </section>
            }
          >
            <ElectricityPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
              demandConfigurations={demandConfigurations}
            />
          </Suspense>
        ) : isWaterPage ? (
          <Suspense
            fallback={
              <section className="module-placeholder" aria-live="polite">
                <p>Loading water management…</p>
              </section>
            }
          >
            <WaterPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isCompressedAirPage ? (
          <Suspense
            fallback={
              <section className="module-placeholder" aria-live="polite">
                <p>Loading compressed air monitoring…</p>
              </section>
            }
          >
            <CompressedAirPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isGasPage ? (
          <Suspense
            fallback={
              <section className="module-placeholder" aria-live="polite">
                <p>Loading gas management…</p>
              </section>
            }
          >
            <GasPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isProductionPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading production analysis…</section>}>
            <ProductionPage selectedPlant={selectedPlant} />
          </Suspense>
        ) : isDrilldownPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading plant drill-down…</section>}>
            <PlantDrilldownPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              onNavigate={handleSidebarNavigate}
            />
          </Suspense>
        ) : isDieselPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading Diesel / DG…</section>}>
            <DieselPage selectedPlant={selectedPlant} />
          </Suspense>
        ) : isAlertsPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading alerts…</section>}>
            <AlertsPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isReportsPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading reports…</section>}>
            <ReportsPage
              selectedPlant={selectedPlant}
              reportingPeriod={selectedPeriod}
            />
          </Suspense>
        ) : isAdminPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading baseline management…</section>}>
            <BaselineManagementPage
              key={selectedPlant}
              selectedPlant={selectedPlant}
              baselineRecords={baselineRecords}
              demandConfigurations={demandConfigurations}
              onSave={(draft) =>
                setBaselineRecords((records) => saveBaselineDraft(records, draft))
              }
              onApprove={(baselineId) =>
                setBaselineRecords((records) =>
                  approveBaselineDraft(records, baselineId),
                )
              }
              onRevise={(baseline) =>
                setBaselineRecords((records) =>
                  createBaselineRevision(records, baseline),
                )
              }
              onSaveDemand={(draft) =>
                setDemandConfigurations((records) =>
                  saveDemandConfigurationDraft(records, draft),
                )
              }
              onApproveDemand={(configurationId) =>
                setDemandConfigurations((records) =>
                  approveDemandConfigurationDraft(records, configurationId),
                )
              }
            />
          </Suspense>
        ) : (
          <section className="module-placeholder" aria-live="polite">
            <span className="placeholder-icon">
              <Gauge size={24} aria-hidden="true" />
            </span>
            <p className="section-kicker">PHASE 1 APPLICATION SHELL</p>
            <h2>{activePage}</h2>
            <p>
              Navigation is in place. Detailed {activePage.toLowerCase()} views and
              workflows are planned for a later phase and are not implemented yet.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}

export default DashboardPage;
