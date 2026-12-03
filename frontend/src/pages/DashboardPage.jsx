import { lazy, Suspense, useState } from "react";
import { Gauge } from "lucide-react";
import "../App.css";
import KpiCard from "../components/cards/KpiCard";
import Sidebar from "../components/layout/Sidebar";
import { periods, plantData } from "../data/mock/plantData";

const ElectricityPage = lazy(() => import("./ElectricityPage"));
const WaterPage = lazy(() => import("./WaterPage"));
const CompressedAirPage = lazy(() => import("./CompressedAirPage"));
const GasPage = lazy(() => import("./GasPage"));
const BaselineManagementPage = lazy(() =>
  import("./ManagementPages").then((module) => ({
    default: module.BaselineManagementPage,
  })),
);
const ReportsPage = lazy(() =>
  import("./ManagementPages").then((module) => ({
    default: module.ReportsPage,
  })),
);
const EmptyManagementPage = lazy(() =>
  import("./ManagementPages").then((module) => ({
    default: module.EmptyManagementPage,
  })),
);

function DashboardPage() {
  const [selectedPlant, setSelectedPlant] = useState("Chakan");
  const [selectedPeriod, setSelectedPeriod] = useState("Today");
  const [activePage, setActivePage] = useState("Overview");
  const currentPlant = plantData[selectedPlant];
  const isElectricityPage = activePage === "Electricity";
  const isWaterPage = activePage === "Water";
  const isCompressedAirPage = activePage === "Compressed air";
  const isGasPage = activePage === "Gas";
  const isReportsPage = activePage === "Reports";
  const isAdminPage = activePage === "Admin";

  return (
    <div className="app-shell">
      <Sidebar activePage={activePage} setActivePage={setActivePage} />

      <main className="main-content">
        <header className="topbar">
          <div className="page-heading">
            <p className="eyebrow">
              {isWaterPage
                ? "INDUSTRIAL WATER MANAGEMENT"
                : isCompressedAirPage
                  ? "INDUSTRIAL AIR SYSTEM MANAGEMENT"
                  : isGasPage
                    ? "INDUSTRIAL GAS MANAGEMENT"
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
                {currentPlant.utilities.map((utility) => (
                  <KpiCard key={utility.title} {...utility} />
                ))}
              </div>
            </section>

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
                  <span>Baseline vs actual</span>
                  <strong>Not configured</strong>
                  <p>No approved baseline is available for the displayed utilities.</p>
                </article>
                <article>
                  <span>Contract demand</span>
                  <strong>Not configured</strong>
                  <p>Demand utilization cannot be calculated safely.</p>
                </article>
                <article>
                  <span>Utility data availability</span>
                  <strong>Demo snapshot</strong>
                  <p>Values are illustrative; live meter availability is not established.</p>
                </article>
                <article>
                  <span>Operational alerts</span>
                  <strong>No configured rules</strong>
                  <p>No active alert or open action is presented as confirmed.</p>
                </article>
              </div>
            </section>

            <section className="production-section" aria-labelledby="production-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">OPERATING CONTEXT</p>
                  <h2 id="production-heading">Production snapshot</h2>
                </div>
                <span className="sample-tag">Illustrative</span>
              </div>

              <div className="production-card">
                <div className="production-intro">
                  <span className="production-icon">
                    <Gauge size={20} aria-hidden="true" />
                  </span>
                  <div>
                    <h3>Production &amp; energy intensity</h3>
                    <p>Sample figures for interface preview only</p>
                  </div>
                </div>
                <div className="production-metrics">
                  <div className="production-metric">
                    <span>Total production</span>
                    <strong>{currentPlant.production}<small> units</small></strong>
                  </div>
                  <div className="production-metric">
                    <span>Electricity consumption</span>
                    <strong>{currentPlant.electricity}<small> kWh</small></strong>
                  </div>
                  <div className="production-metric">
                    <span>Energy per unit</span>
                    <strong>{currentPlant.energyPerUnit}<small> kWh/unit</small></strong>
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
            />
          </Suspense>
        ) : isReportsPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading reports…</section>}>
            <ReportsPage selectedPlant={selectedPlant} />
          </Suspense>
        ) : isAdminPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading baseline management…</section>}>
            <BaselineManagementPage selectedPlant={selectedPlant} />
          </Suspense>
        ) : ["Plant drill-down", "Diesel / DG", "Alerts"].includes(activePage) ? (
          <Suspense fallback={<section className="module-placeholder">Loading configuration…</section>}>
            {activePage === "Plant drill-down" ? (
              <EmptyManagementPage
                title="Live single-line diagram unavailable"
                description="No validated electrical topology or feeder hierarchy is configured. Meter IDs and live telemetry must be confirmed before this module can display plant infrastructure."
              />
            ) : activePage === "Diesel / DG" ? (
              <EmptyManagementPage
                title="Diesel / DG monitoring not configured"
                description="No approved diesel consumption or DG operating data is available. Stock levels are not diesel consumption."
              />
            ) : (
              <EmptyManagementPage
                title="Operational alerts unavailable"
                description="No live alert rules or approved alarm thresholds are configured."
              />
            )}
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
