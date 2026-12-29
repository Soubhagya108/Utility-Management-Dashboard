import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Activity, AlertCircle, ArrowRight, Droplets, Gauge, Menu, Zap } from "lucide-react";
import "../App.css";
import KpiCard from "../components/cards/KpiCard";
import Sidebar from "../components/layout/Sidebar";
import OverviewElectricitySection from "../components/overview/OverviewElectricitySection";
import {
  APPROVED_PLANT_2011_PARAMETER_CODES,
  CUMULATIVE_ENERGY_PARAMETER_CODE,
  MAX_TELEMETRY_SERIES_LIMIT,
  PLANT_2011_ID,
} from "../api/telemetry";
import { usePlantSelection } from "../context/plantSelectionContext";
import { usePeriodConsumption } from "../hooks/useCumulativeEnergy";
import { usePlantMeters, usePlantTelemetry } from "../hooks/usePlantTelemetry";
import {
  buildOverviewElectricityKpiCard,
  buildOverviewElectricitySummary,
  resolveOverviewElectricityPeriodQuery,
  resolveOverviewElectricityStatus,
} from "../utils/overviewElectricity";
import {
  buildOverviewWaterKpiCard,
  buildOverviewWaterSummary,
  resolveOverviewWaterStatus,
} from "../utils/overviewWater";
import {
  isSimulatedWaterPlant,
  sortWaterMeters,
  WATER_PARAMETER_CODES,
} from "../utils/waterDashboard";
import {
  normalizeSavedDashboardPage,
  readSavedDashboardPage,
  writeSavedDashboardPage,
} from "../utils/previewWorkspaceStorage";
import {
  approveBaselineDraft,
  approveDemandConfigurationDraft,
  createBaselineRevision,
  initialBaselineRecords,
  initialDemandConfigurations,
  saveBaselineDraft,
  saveDemandConfigurationDraft,
} from "../data/mock/baselineData";
import { periods } from "../data/mock/plantData";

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

const OVERVIEW_PLACEHOLDER_UTILITIES = [
  { title: "Compressed air", unit: "Nm³", icon: Gauge, tone: "violet" },
  { title: "Gas", unit: "", icon: Gauge, tone: "amber" },
  { title: "Diesel / DG", unit: "L", icon: Gauge, tone: "slate" },
];

export function OverviewElectricityCard({
  cardProps,
  selectedPlantId,
  onOpenElectricity,
}) {
  return (
    <div className="overview-utility-card" key="Electricity">
      <KpiCard
        title="Electricity"
        icon={Zap}
        tone="blue"
        {...cardProps}
      />
      {selectedPlantId && typeof onOpenElectricity === "function" && (
        <button
          type="button"
          className="overview-link-button"
          onClick={onOpenElectricity}
        >
          Open Electricity monitoring
          <ArrowRight size={13} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function OverviewWaterCard({
  cardProps,
  selectedPlantId,
  status,
  onRetry,
  onOpenWater,
}) {
  return (
    <div className="overview-utility-card" key="Water">
      <KpiCard
        title="Water"
        icon={Droplets}
        tone="cyan"
        {...cardProps}
      />
      {status === "error" && typeof onRetry === "function" && (
        <button
          type="button"
          className="overview-link-button"
          onClick={onRetry}
        >
          Retry Water telemetry
        </button>
      )}
      {selectedPlantId && typeof onOpenWater === "function" && (
        <button
          type="button"
          className="overview-link-button"
          onClick={onOpenWater}
        >
          Open Water monitoring
          <ArrowRight size={13} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function OverviewWaterSummaryItem({
  overviewWaterStatus,
  overviewWaterSummary,
  selectedPlantId,
}) {
  const isSimulated = isSimulatedWaterPlant(selectedPlantId);
  const statusText =
    overviewWaterStatus === "success"
      ? `${overviewWaterSummary.reportingMeterCount} of ${overviewWaterSummary.totalRegisteredMeters} meters reporting`
      : overviewWaterStatus === "loading"
        ? "Loading…"
        : overviewWaterStatus === "error"
          ? "Backend unavailable"
          : overviewWaterStatus === "empty"
            ? "No readings"
            : selectedPlantId
              ? "Not configured"
              : "Unavailable";

  const detailText =
    overviewWaterStatus === "success"
      ? isSimulated
        ? "Simulated 15m telemetry active (not real plant data); sub-feeder #SIM-WTR-M06 excluded from fresh-incomer flow."
        : "Persisted 15m telemetry active; fresh-incomer flow reflects meters included in plant total."
      : "No active Water telemetry stream for the selected plant; view the Water tab for registry details.";

  return (
    <article>
      <span>Water telemetry</span>
      <strong>{statusText}</strong>
      <p>{detailText}</p>
    </article>
  );
}

function DashboardPage({ onReturnToLogin, initialPage, storage } = {}) {
  const {
    plants,
    plantsStatus,
    plantsError,
    selectedPlantId,
    selectedPlant,
    setSelectedPlantId,
    refetchPlants,
  } = usePlantSelection();

  const [selectedPeriod, setSelectedPeriod] = useState("Today");
  const [activePage, setActivePage] = useState(() =>
    typeof initialPage === "string"
      ? normalizeSavedDashboardPage(initialPage)
      : readSavedDashboardPage(storage),
  );
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(() =>
    typeof window !== "undefined" && typeof window.localStorage !== "undefined"
      ? window.localStorage.getItem("utility-dashboard-sidebar-collapsed") === "true"
      : false,
  );
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [baselineRecords, setBaselineRecords] = useState(initialBaselineRecords);
  const [demandConfigurations, setDemandConfigurations] = useState(
    initialDemandConfigurations,
  );

  useEffect(() => {
    if (typeof window !== "undefined" && typeof window.localStorage !== "undefined") {
      window.localStorage.setItem(
        "utility-dashboard-sidebar-collapsed",
        String(isSidebarCollapsed),
      );
    }
  }, [isSidebarCollapsed]);

  useEffect(() => {
    writeSavedDashboardPage(activePage, storage);
  }, [activePage, storage]);

  const handleSidebarNavigate = (page) => {
    const safePage = normalizeSavedDashboardPage(page);
    writeSavedDashboardPage(safePage, storage);
    setActivePage(safePage);
    setIsMobileSidebarOpen(false);
  };

  const isOverviewPage = activePage === "Overview";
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

  const selectedPlantLabel =
    selectedPlant?.plantName ??
    (selectedPlantId ? `Plant ${selectedPlantId}` : "No plant selected");
  const safePlantProp = selectedPlantId ? selectedPlantLabel : "";

  const overviewMetersQuery = usePlantMeters({
    plantId: selectedPlantId || PLANT_2011_ID,
    utilityType: "electricity",
    isActive: true,
    enabled: isOverviewPage && plantsStatus === "success" && Boolean(selectedPlantId),
  });

  const overviewRegisteredMeters = useMemo(
    () =>
      overviewMetersQuery.status === "success"
        ? overviewMetersQuery.data.items
        : [],
    [overviewMetersQuery.status, overviewMetersQuery.data],
  );

  const overviewMeterIds = useMemo(
    () => overviewRegisteredMeters.map((meter) => meter.meterId),
    [overviewRegisteredMeters],
  );

  const overviewTelemetryQuery = usePlantTelemetry({
    plantId: selectedPlantId || PLANT_2011_ID,
    meterIds: overviewMeterIds,
    parameterCodes: APPROVED_PLANT_2011_PARAMETER_CODES,
    resolveWindowFromLatest: true,
    limit: MAX_TELEMETRY_SERIES_LIMIT,
    enabled:
      isOverviewPage &&
      plantsStatus === "success" &&
      Boolean(selectedPlantId) &&
      overviewMetersQuery.status === "success" &&
      overviewMeterIds.length > 0,
  });

  const overviewElectricitySummary = useMemo(
    () =>
      buildOverviewElectricitySummary({
        registeredMeters: overviewRegisteredMeters,
        telemetryData:
          overviewTelemetryQuery.status === "success"
            ? overviewTelemetryQuery.data
            : null,
      }),
    [
      overviewRegisteredMeters,
      overviewTelemetryQuery.status,
      overviewTelemetryQuery.data,
    ],
  );

  const overviewElectricityStatus = resolveOverviewElectricityStatus({
    plantsStatus,
    selectedPlantId,
    metersStatus: overviewMetersQuery.status,
    telemetryStatus: overviewTelemetryQuery.status,
    summary: overviewElectricitySummary,
  });

  const overviewElectricityError =
    overviewMetersQuery.error ?? overviewTelemetryQuery.error ?? null;

  const handleRetryOverviewElectricity = () => {
    if (overviewMetersQuery.status === "error") {
      overviewMetersQuery.refetch();
      return;
    }
    overviewTelemetryQuery.refetch();
  };

  const overviewElectricityPeriodQuery = useMemo(
    () =>
      resolveOverviewElectricityPeriodQuery({
        selectedPeriod,
        latestTimestampUtc: overviewElectricitySummary.latestTimestampUtc,
        timezone: selectedPlant?.timezone || "Asia/Kolkata",
      }),
    [
      selectedPeriod,
      overviewElectricitySummary.latestTimestampUtc,
      selectedPlant?.timezone,
    ],
  );

  const overviewElectricityConsumptionQuery = usePeriodConsumption({
    utilityType: "electricity",
    plantId: selectedPlantId || PLANT_2011_ID,
    meterIds: overviewMeterIds,
    parameterCode: CUMULATIVE_ENERGY_PARAMETER_CODE,
    periodType: overviewElectricityPeriodQuery.periodType,
    boundaryMode: overviewElectricityPeriodQuery.boundaryMode,
    referenceDateLocal: overviewElectricityPeriodQuery.referenceDateLocal,
    useLiveClock: overviewElectricityPeriodQuery.useLiveClock,
    startTimeUtc: overviewElectricityPeriodQuery.startTimeUtc,
    endTimeUtc: overviewElectricityPeriodQuery.endTimeUtc,
    enabled:
      isOverviewPage &&
      plantsStatus === "success" &&
      Boolean(selectedPlantId) &&
      overviewMetersQuery.status === "success" &&
      overviewMeterIds.length > 0 &&
      overviewTelemetryQuery.status !== "loading",
  });

  const overviewElectricityCardProps = buildOverviewElectricityKpiCard({
    status: overviewElectricityStatus,
    plantLabel: selectedPlant ? `${selectedPlant.plantName} (ID: ${selectedPlant.plantId})` : undefined,
    summary: overviewElectricitySummary,
    consumptionStatus: overviewElectricityConsumptionQuery.status,
    consumptionData: overviewElectricityConsumptionQuery.data,
    consumptionError: overviewElectricityConsumptionQuery.error,
    periodLabel: overviewElectricityPeriodQuery.periodLabel,
  });

  const overviewWaterMetersQuery = usePlantMeters({
    plantId: selectedPlantId || "",
    utilityType: "water",
    isActive: true,
    enabled: isOverviewPage && plantsStatus === "success" && Boolean(selectedPlantId),
  });

  const overviewWaterRegisteredMeters = useMemo(
    () =>
      overviewWaterMetersQuery.status === "success"
        ? sortWaterMeters(overviewWaterMetersQuery.data.items)
        : [],
    [overviewWaterMetersQuery.status, overviewWaterMetersQuery.data],
  );

  const overviewWaterMeterIds = useMemo(
    () => overviewWaterRegisteredMeters.map((meter) => meter.meterId),
    [overviewWaterRegisteredMeters],
  );

  const overviewWaterTelemetryQuery = usePlantTelemetry({
    utilityType: "water",
    plantId: selectedPlantId || "",
    meterIds: overviewWaterMeterIds,
    parameterCodes: WATER_PARAMETER_CODES,
    resolveWindowFromLatest: true,
    allowElectricityArchiveFallback: false,
    limit: MAX_TELEMETRY_SERIES_LIMIT,
    enabled:
      isOverviewPage &&
      plantsStatus === "success" &&
      Boolean(selectedPlantId) &&
      overviewWaterMetersQuery.status === "success" &&
      overviewWaterMeterIds.length > 0,
  });

  const overviewWaterSummary = useMemo(
    () =>
      buildOverviewWaterSummary({
        registeredMeters: overviewWaterRegisteredMeters,
        telemetryData:
          overviewWaterTelemetryQuery.status === "success"
            ? overviewWaterTelemetryQuery.data
            : null,
      }),
    [
      overviewWaterRegisteredMeters,
      overviewWaterTelemetryQuery.status,
      overviewWaterTelemetryQuery.data,
    ],
  );

  const overviewWaterStatus = resolveOverviewWaterStatus({
    plantsStatus,
    selectedPlantId,
    metersStatus: overviewWaterMetersQuery.status,
    telemetryStatus: overviewWaterTelemetryQuery.status,
    summary: overviewWaterSummary,
  });

  const handleRetryOverviewWater = () => {
    if (overviewWaterMetersQuery.status === "error") {
      overviewWaterMetersQuery.refetch();
      return;
    }
    overviewWaterTelemetryQuery.refetch();
  };

  const overviewWaterCardProps = buildOverviewWaterKpiCard({
    status: overviewWaterStatus,
    plantId: selectedPlantId,
    plantLabel: selectedPlant
      ? `${selectedPlant.plantName} (ID: ${selectedPlant.plantId})`
      : undefined,
    summary: overviewWaterSummary,
  });

  const sidebarEnvTitle =
    plantsStatus === "error"
      ? "Backend unavailable"
      : isElectricityPage
        ? `${selectedPlantLabel} telemetry`
        : selectedPlantLabel;

  const sidebarEnvSubtitle =
    plantsStatus === "error"
      ? "Plant registry offline"
      : isElectricityPage
        ? "PostgreSQL telemetry API"
        : "Electricity API connected";

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        setActivePage={handleSidebarNavigate}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed((collapsed) => !collapsed)}
        isMobileOpen={isMobileSidebarOpen}
        onCloseMobile={() => setIsMobileSidebarOpen(false)}
        onReturnToLogin={onReturnToLogin}
        environmentTitle={sidebarEnvTitle}
        environmentSubtitle={sidebarEnvSubtitle}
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
              {isOverviewPage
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
                ? `Inspect registered meters and historical electrical telemetry for ${selectedPlantLabel}.`
                : isWaterPage
                  ? `Water monitoring readiness for ${selectedPlantLabel}.`
                  : isCompressedAirPage
                    ? `Compressed-air monitoring readiness for ${selectedPlantLabel}.`
                  : isGasPage
                    ? `Gas monitoring readiness for ${selectedPlantLabel}.`
                  : isProductionPage
                    ? `Production and efficiency overview for ${selectedPlantLabel}.`
                    : isDrilldownPage
                      ? `Hierarchy and equipment drill-down for ${selectedPlantLabel}.`
                    : isDieselPage
                      ? `Diesel / DG monitoring readiness for ${selectedPlantLabel}.`
                    : isAlertsPage
                      ? `Alerts and exception status for ${selectedPlantLabel}.`
                  : isReportsPage
                    ? `Report configuration and preview for ${selectedPlantLabel}.`
                  : isAdminPage
                    ? `Draft and approved baseline management for ${selectedPlantLabel}.`
                  : "Monitor registered facility readiness and utility telemetry."}
            </p>
          </div>

          <div className="toolbar">
            <label className="plant-control">
              <span className="control-label">Plant</span>
              {plantsStatus === "loading" ? (
                <span className="select-wrap">
                  <select aria-label="Select plant" value="" disabled>
                    <option value="">Loading plants…</option>
                  </select>
                </span>
              ) : plantsStatus === "error" ? (
                <div className="plant-control-error" role="alert">
                  <span>Unavailable</span>
                  <button
                    type="button"
                    className="plant-retry-button"
                    onClick={refetchPlants}
                  >
                    Retry
                  </button>
                </div>
              ) : plantsStatus === "empty" || plants.length === 0 ? (
                <span className="select-wrap">
                  <select aria-label="Select plant" value="" disabled>
                    <option value="">No registered plants</option>
                  </select>
                </span>
              ) : (
                <span className="select-wrap">
                  <select
                    aria-label="Select plant"
                    value={selectedPlantId ?? ""}
                    onChange={(event) => setSelectedPlantId(event.target.value)}
                  >
                    {plants.map((plant) => (
                      <option key={plant.plantId} value={plant.plantId}>
                        {plant.plantName}
                      </option>
                    ))}
                  </select>
                </span>
              )}
            </label>

            {isElectricityPage ? (
              <div className="period-control">
                <span className="control-label">Data mode</span>
                <span className="toolbar-static-pill">PostgreSQL Telemetry API</span>
              </div>
            ) : (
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
            )}
          </div>
        </header>

        {plantsStatus === "loading" && (
          <div className="global-plant-banner is-loading" role="status" aria-live="polite">
            <strong>Loading registered plants</strong>
            <span>Retrieving active plants from GET /api/v1/plants…</span>
          </div>
        )}

        {plantsStatus === "error" && (
          <div className="global-plant-banner is-error" role="alert">
            <div className="global-plant-banner-copy">
              <strong>
                <AlertCircle size={15} aria-hidden="true" /> Unable to load registered plants
              </strong>
              <span>
                {plantsError?.message ||
                  "The backend plant registry is currently unavailable. Legacy demo plants are not substituted."}
              </span>
            </div>
            <button
              type="button"
              className="plant-retry-button"
              onClick={refetchPlants}
            >
              Retry
            </button>
          </div>
        )}

        {plantsStatus === "empty" && (
          <div className="global-plant-banner is-empty" role="status">
            <strong>No registered plants available</strong>
            <span>
              The backend returned zero active plants. Register a plant via the backend
              API to enable monitoring views.
            </span>
          </div>
        )}

        {isOverviewPage ? (
          <div className="workspace">
            <section className="overview-section" aria-labelledby="utility-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">UTILITY PERFORMANCE</p>
                  <h2 id="utility-heading">Utility overview</h2>
                </div>
                <span className="section-context">
                  {selectedPlant ? (
                    <>
                      {selectedPlant.plantName} (ID: {selectedPlant.plantId}){" "}
                      <span aria-hidden="true">·</span> {selectedPlant.timezone}
                    </>
                  ) : (
                    "No registered plant selected"
                  )}
                </span>
              </div>

              <div className="kpi-grid">
                <OverviewElectricityCard
                  cardProps={overviewElectricityCardProps}
                  selectedPlantId={selectedPlantId}
                  onOpenElectricity={() => handleSidebarNavigate("Electricity")}
                />

                <OverviewWaterCard
                  cardProps={overviewWaterCardProps}
                  selectedPlantId={selectedPlantId}
                  status={overviewWaterStatus}
                  onRetry={handleRetryOverviewWater}
                  onOpenWater={() => handleSidebarNavigate("Water")}
                />

                {OVERVIEW_PLACEHOLDER_UTILITIES.map((utility) => (
                  <div className="overview-utility-card" key={utility.title}>
                    <KpiCard
                      title={utility.title}
                      subtitle={
                        selectedPlant
                          ? `${selectedPlant.plantName} (ID: ${selectedPlant.plantId})`
                          : undefined
                      }
                      reportingPeriod="Backend telemetry not configured"
                      value="Unavailable"
                      unit=""
                      icon={utility.icon}
                      tone={utility.tone}
                    />
                  </div>
                ))}

                <div className="overview-utility-card" key="Power Factor">
                  <KpiCard
                    title="Plant Power Factor"
                    subtitle={
                      selectedPlant
                        ? `${selectedPlant.plantName} (ID: ${selectedPlant.plantId})`
                        : undefined
                    }
                    reportingPeriod="Awaiting approved aggregation basis"
                    value="Unavailable"
                    unit=""
                    icon={Activity}
                    tone="amber"
                  />
                </div>
              </div>
            </section>

            <OverviewElectricitySection
              status={overviewElectricityStatus}
              plantId={selectedPlantId}
              plantLabel={selectedPlantLabel}
              summary={overviewElectricitySummary}
              error={overviewElectricityError}
              onRetry={handleRetryOverviewElectricity}
              onOpenElectricity={() => handleSidebarNavigate("Electricity")}
            />

            <section className="management-indicators" aria-labelledby="management-indicators-heading">
              <div className="section-heading">
                <div>
                  <p className="section-kicker">PLANT INTEGRATION STATUS</p>
                  <h2 id="management-indicators-heading">Registered facility summary</h2>
                </div>
                <span className="sample-tag">
                  {plantsStatus === "success" ? "Backend Registry" : "Status"}
                </span>
              </div>
              <div className="indicator-grid">
                <article>
                  <span>Selected plant</span>
                  <strong>
                    {selectedPlant
                      ? `${selectedPlant.plantName} (${selectedPlant.plantId})`
                      : "None"}
                  </strong>
                  <p>
                    Retrieved dynamically from GET /api/v1/plants using centralized
                    PlantSelectionProvider state.
                  </p>
                </article>
                <article>
                  <span>Electricity telemetry</span>
                  <strong>
                    {overviewElectricityStatus === "success"
                      ? `${overviewElectricitySummary.reportingMeterCount} of ${overviewElectricitySummary.totalRegisteredMeters} meters reporting`
                      : overviewElectricityStatus === "loading"
                        ? "Loading…"
                        : overviewElectricityStatus === "error"
                          ? "Backend unavailable"
                          : selectedPlantId
                            ? "Not configured"
                            : "Unavailable"}
                  </strong>
                  <p>
                    Per-meter KPIs and trend charts are available on the Electricity tab;
                    plant-wide kWh totals await SLD confirmation.
                  </p>
                </article>
                <OverviewWaterSummaryItem
                  overviewWaterStatus={overviewWaterStatus}
                  overviewWaterSummary={overviewWaterSummary}
                  selectedPlantId={selectedPlantId}
                />
                <article>
                  <span>Other utility streams</span>
                  <strong>Not configured</strong>
                  <p>
                    Compressed air, gas, diesel, and production remain withheld rather
                    than substituting legacy demo values.
                  </p>
                </article>
                <article>
                  <span>Plant-level SLD &amp; demand</span>
                  <strong>Pending validation</strong>
                  <p>
                    Cumulative registers, MDI limits, and production-normalized baselines
                    await engineering sign-off.
                  </p>
                </article>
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
              key={selectedPlantId || "no-plant"}
              plantId={selectedPlantId}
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
              key={selectedPlantId || "no-plant"}
              plantId={selectedPlantId}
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
              selectedPlant={safePlantProp}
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
              selectedPlant={safePlantProp}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isProductionPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading production analysis…</section>}>
            <ProductionPage selectedPlant={safePlantProp} />
          </Suspense>
        ) : isDrilldownPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading plant drill-down…</section>}>
            <PlantDrilldownPage
              selectedPlant={safePlantProp}
              reportingPeriod={selectedPeriod}
              onNavigate={handleSidebarNavigate}
            />
          </Suspense>
        ) : isDieselPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading Diesel / DG…</section>}>
            <DieselPage selectedPlant={safePlantProp} />
          </Suspense>
        ) : isAlertsPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading alerts…</section>}>
            <AlertsPage
              selectedPlant={safePlantProp}
              reportingPeriod={selectedPeriod}
              baselineRecords={baselineRecords}
            />
          </Suspense>
        ) : isReportsPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading reports…</section>}>
            <ReportsPage
              selectedPlant={safePlantProp}
              reportingPeriod={selectedPeriod}
            />
          </Suspense>
        ) : isAdminPage ? (
          <Suspense fallback={<section className="module-placeholder">Loading baseline management…</section>}>
            <BaselineManagementPage
              key={safePlantProp || "no-plant"}
              selectedPlant={safePlantProp}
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
