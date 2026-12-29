import { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CalendarClock,
  Check,
  Database,
  Droplets,
  Gauge,
  RefreshCw,
} from "lucide-react";
import { MAX_TELEMETRY_SERIES_LIMIT } from "../api/telemetry";
import { useOptionalPlantSelection } from "../context/plantSelectionContext";
import { usePlantMeters, usePlantTelemetry } from "../hooks/usePlantTelemetry";
import KpiCard from "../components/cards/KpiCard";
import ElectricalTrendChart from "../components/charts/ElectricalTrendChart";
import CumulativeWaterSection from "../components/water/CumulativeWaterSection";
import { formatTimestamp } from "../utils/formatters";
import {
  formatUtcInputValue,
  toggleMeterSelection,
} from "../utils/plant2011Dashboard";
import { normalizePlantId } from "../utils/plantSelection";
import { METER_SERIES_COLORS } from "../utils/telemetryChart";
import {
  assessWaterSelectionDoubleCounting,
  buildWaterComparisonRows,
  buildWaterKpiCardsData,
  estimateWaterSeriesPoints,
  formatWaterValue,
  formatWaterWindowSummary,
  isSimulatedWaterPlant,
  resolveWaterCohortIds,
  sortWaterMeters,
  validateWaterWindowSelection,
  WATER_FLOW_RATE_PARAMETER_CODE,
  WATER_PARAMETER_CODES,
  WATER_SYNTHETIC_SPAN,
  WATER_WINDOW_PRESETS,
} from "../utils/waterDashboard";
import "./WaterPage.css";

function buildWaterFlowChartSeries({
  selectedMeterIds,
  metersById,
  seriesByParameter,
  mode,
}) {
  const paramResult = seriesByParameter?.[WATER_FLOW_RATE_PARAMETER_CODE];
  if (!paramResult) {
    return [];
  }

  if (mode === "multi_meter" || Array.isArray(paramResult.meters)) {
    const byId = new Map(
      (paramResult.meters ?? []).map((item) => [String(item.meterId), item]),
    );
    return selectedMeterIds.map((meterId, index) => {
      const match = byId.get(String(meterId));
      const meterName = match?.meterName || metersById[meterId]?.meterName || meterId;
      return {
        seriesKey: `water_${meterId}`,
        meterId,
        label: `#${meterId} ${meterName}`,
        color: METER_SERIES_COLORS[index % METER_SERIES_COLORS.length],
        points: match?.points ?? [],
      };
    });
  }

  const singleMeterId = selectedMeterIds[0] ?? paramResult.meterId ?? "";
  const meterName =
    paramResult.meterName || metersById[singleMeterId]?.meterName || singleMeterId;

  return [
    {
      seriesKey: `water_${singleMeterId}`,
      meterId: singleMeterId,
      label: `#${singleMeterId} ${meterName}`,
      color: "#0e8a99",
      points: paramResult.points ?? [],
    },
  ];
}

export function WaterPageView({
  activePlantId = "",
  activePlantName = "",
  isSimulatedPlant = false,
  metersStatus = "idle",
  registeredMeters = [],
  metersError = null,
  onRetry,
  selectionMode = "single",
  selectedMeterIds = [],
  focusMeterId = "",
  onModeChange,
  onMeterClick,
  onSelectCohort,
  onClearSelection,
  windowPresetId = "latest_24h",
  windowSummary = null,
  activeWindow = null,
  customStartInput = "",
  customEndInput = "",
  windowValidationError = null,
  onPresetSelect,
  onCustomStartChange,
  onCustomEndChange,
  onApplyCustomRange,
  telemetryStatus = "idle",
  telemetryData = null,
  telemetryError = null,
  onRefreshTelemetry,
  spanHours = 24,
  renderCumulativeSection = null,
}) {
  const sortedMeters = useMemo(
    () => sortWaterMeters(registeredMeters),
    [registeredMeters],
  );
  const metersById = useMemo(
    () => Object.fromEntries(sortedMeters.map((m) => [m.meterId, m])),
    [sortedMeters],
  );
  const hasPlant = Boolean(activePlantId);
  const interactiveSelectionEnabled =
    typeof onMeterClick === "function" &&
    typeof onModeChange === "function";

  const effectiveSelectedIds = useMemo(() => {
    if (selectedMeterIds.length > 0) {
      return selectedMeterIds.filter((id) => Boolean(metersById[id]));
    }
    if (interactiveSelectionEnabled && sortedMeters.length > 0) {
      return [sortedMeters[0].meterId];
    }
    return [];
  }, [selectedMeterIds, metersById, interactiveSelectionEnabled, sortedMeters]);

  const effectiveFocusId =
    focusMeterId && effectiveSelectedIds.includes(focusMeterId)
      ? focusMeterId
      : (effectiveSelectedIds[0] ?? "");
  const focusMeter = effectiveFocusId ? metersById[effectiveFocusId] ?? null : null;

  const doubleCountingRisk = useMemo(
    () =>
      assessWaterSelectionDoubleCounting({
        selectedMeterIds: effectiveSelectedIds,
        metersById,
      }),
    [effectiveSelectedIds, metersById],
  );

  const windowEstimate = useMemo(
    () =>
      estimateWaterSeriesPoints({
        startTimeUtc: activeWindow?.startTimeUtc,
        endTimeUtc: activeWindow?.endTimeUtc,
        meterCount: effectiveSelectedIds.length,
      }),
    [activeWindow, effectiveSelectedIds.length],
  );

  const kpiData = useMemo(
    () =>
      buildWaterKpiCardsData({
        seriesByParameter:
          telemetryStatus === "success" ? telemetryData?.seriesByParameter : {},
        focusMeterId: effectiveFocusId,
        mode: telemetryData?.mode ?? "single_meter",
      }),
    [telemetryStatus, telemetryData, effectiveFocusId],
  );

  const flowChartSeries = useMemo(
    () =>
      telemetryStatus === "success"
        ? buildWaterFlowChartSeries({
            selectedMeterIds: effectiveSelectedIds,
            metersById,
            seriesByParameter: telemetryData?.seriesByParameter,
            mode: telemetryData?.mode ?? "single_meter",
          })
        : [],
    [telemetryStatus, effectiveSelectedIds, metersById, telemetryData],
  );

  const comparisonRows = useMemo(() => {
    if (effectiveSelectedIds.length <= 1 || telemetryStatus !== "success") {
      return [];
    }
    return buildWaterComparisonRows({
      selectedMeterIds: effectiveSelectedIds,
      metersById,
      seriesByParameter: telemetryData?.seriesByParameter,
      mode: telemetryData?.mode ?? "multi_meter",
    });
  }, [effectiveSelectedIds, telemetryStatus, telemetryData, metersById]);

  const freshIncomerIds = useMemo(
    () => resolveWaterCohortIds(sortedMeters, "fresh_incomers"),
    [sortedMeters],
  );
  const grossConsumerIds = useMemo(
    () => resolveWaterCohortIds(sortedMeters, "gross_consumers"),
    [sortedMeters],
  );

  const registrySummaryText = !hasPlant
    ? "Plant selection required"
    : metersStatus === "loading"
      ? "Loading…"
      : metersStatus === "error"
        ? "Unavailable"
        : metersStatus === "success"
          ? `${sortedMeters.length} active`
          : "0 registered";

  const showTelemetryStatusText =
    metersStatus !== "success"
      ? "Awaiting Water telemetry onboarding"
      : telemetryStatus === "success"
        ? isSimulatedPlant
          ? "Simulated 15m telemetry active"
          : "Persisted Water telemetry active"
        : telemetryStatus === "loading"
          ? "Loading Water telemetry…"
          : telemetryStatus === "error"
            ? "Telemetry unavailable"
            : telemetryStatus === "empty"
              ? "No telemetry in selected window"
              : "Awaiting Water telemetry onboarding";

  return (
    <div className="water-page">
      <section className="water-context" aria-label="Water page context">
        <div className="water-context-copy">
          <span className="water-context-label">SELECTED PLANT</span>
          <strong>
            {hasPlant ? `${activePlantName} (ID: ${activePlantId})` : "No plant selected"}
          </strong>
        </div>
        <span className="water-context-divider" aria-hidden="true" />
        <div className="water-context-copy">
          <span className="water-context-label">WATER METER REGISTRY</span>
          <strong>{registrySummaryText}</strong>
        </div>
        <span
          className="water-context-divider water-context-last-divider"
          aria-hidden="true"
        />
        <div className="water-context-copy water-last-updated">
          <span className="water-context-label">
            {windowSummary ? "QUERY WINDOW (IST)" : "TELEMETRY STATUS"}
          </span>
          <strong>
            {windowSummary ? windowSummary.istRange : showTelemetryStatusText}
          </strong>
          {windowSummary && (
            <small className="water-context-subtext">{windowSummary.utcRange}</small>
          )}
        </div>
        {hasPlant && isSimulatedPlant && (
          <span className="water-demo-indicator">
            <AlertTriangle size={13} aria-hidden="true" />
            SIMULATED DATASET · NOT REAL PLANT DATA
          </span>
        )}
      </section>

      {hasPlant && isSimulatedPlant && metersStatus === "success" && (
        <div className="water-status-banner is-simulated" role="note">
          <div className="water-status-copy">
            <strong>
              Simulated Water Pilot Telemetry (<code>synthetic_water_pilot_v1</code>)
            </strong>
            <span>
              All Water meters (<code>SIM-WTR-M01</code>–<code>SIM-WTR-M06</code>),{" "}
              <code>water_flow_rate</code> (<code>KL/hr</code>), and{" "}
              <code>total_volume</code> (<code>KL</code>) figures under{" "}
              <code>{activePlantId}</code> are synthetic 15-minute simulation data
              persisted in PostgreSQL for development and validation — kept completely
              separate from live Plant <code>2011</code>.
            </span>
          </div>
        </div>
      )}

      <section className="water-panel" aria-labelledby="water-registry-title">
        <div className="water-panel-heading">
          <div>
            <p className="water-kicker">
              BACKEND MASTER DATA · UTILITY_TYPE=WATER
            </p>
            <h2 id="water-registry-title">
              {interactiveSelectionEnabled && metersStatus === "success"
                ? "Registered Water meters & cohort selection"
                : "Registered Water meter inventory"}
            </h2>
            <p className="water-panel-description">
              Retrieves active Water meters for the selected plant from{" "}
              <code>GET /api/v1/meters</code>. No mock, synthetic, or estimated readings
              are substituted when meters or telemetry are absent.
            </p>
          </div>
          <span className="water-unit-label">
            <Droplets size={13} aria-hidden="true" />
            <span>Water</span>
          </span>
        </div>

        <div className="water-registry-body">
          {!hasPlant && (
            <div className="water-status-banner is-unconfigured" role="status">
              <div className="water-status-copy">
                <strong>Plant selection required</strong>
                <span>
                  Select an active registered plant from the top header to inspect
                  registered Water meters.
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "loading" && (
            <div
              className="water-status-banner is-loading"
              role="status"
              aria-live="polite"
            >
              <div className="water-status-copy">
                <strong>Loading {activePlantName} water meters</strong>
                <span>
                  Fetching active Water meters from{" "}
                  <code>
                    GET /api/v1/meters?plant_id={activePlantId}&amp;utility_type=water
                  </code>
                  …
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "error" && (
            <div className="water-status-banner is-error" role="alert">
              <div className="water-status-copy">
                <strong>Unable to load {activePlantName} water meters</strong>
                <span>
                  {metersError?.message ||
                    "Failed to retrieve Water meter inventory from the backend."}
                </span>
              </div>
              {typeof onRetry === "function" && (
                <button
                  type="button"
                  className="water-retry-button"
                  onClick={onRetry}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>Retry</span>
                </button>
              )}
            </div>
          )}

          {hasPlant && metersStatus === "empty" && (
            <div className="water-status-banner is-empty" role="status">
              <div className="water-status-copy">
                <strong>
                  Zero active Water meters registered for {activePlantName}
                </strong>
                <span>
                  The backend returned <code>0</code> active meters with{" "}
                  <code>utility_type=&quot;water&quot;</code> for plant ID{" "}
                  <code>{activePlantId}</code>. Flow-rate charts, consumption KPIs,
                  and totals are withheld rather than displaying mock or fabricated
                  readings.
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "success" && (
            <>
              {!interactiveSelectionEnabled && telemetryStatus === "idle" && (
                <div className="water-status-banner is-info" role="status">
                  <div className="water-status-copy">
                    <strong>
                      {sortedMeters.length} registered Water meter
                      {sortedMeters.length === 1 ? "" : "s"} loaded
                    </strong>
                    <span>
                      Telemetry charts and cumulative consumption panels will be enabled
                      after Water source mapping and telemetry onboarding (Phase W2). No
                      meter readings are invented.
                    </span>
                  </div>
                </div>
              )}

              {interactiveSelectionEnabled && (
                <div className="water-selector-toolbar">
                  <div className="water-pill-group" role="group" aria-label="Meter selection mode">
                    <button
                      type="button"
                      aria-pressed={selectionMode === "single"}
                      className={
                        selectionMode === "single"
                          ? "water-pill is-active"
                          : "water-pill"
                      }
                      onClick={() => onModeChange("single")}
                    >
                      Single meter
                    </button>
                    <button
                      type="button"
                      aria-pressed={selectionMode === "multi"}
                      className={
                        selectionMode === "multi"
                          ? "water-pill is-active"
                          : "water-pill"
                      }
                      onClick={() => onModeChange("multi")}
                    >
                      Compare meters ({effectiveSelectedIds.length})
                    </button>
                  </div>

                  {typeof onSelectCohort === "function" && (
                    <div className="water-cohort-shortcuts">
                      {freshIncomerIds.length > 0 && (
                        <button
                          type="button"
                          className="water-cohort-button"
                          onClick={() => onSelectCohort(freshIncomerIds)}
                        >
                          Fresh Incomers ({freshIncomerIds.map((id) => id.replace("SIM-WTR-", "")).join(" + ")})
                        </button>
                      )}
                      {grossConsumerIds.length > 0 && (
                        <button
                          type="button"
                          className="water-cohort-button"
                          onClick={() => onSelectCohort(grossConsumerIds)}
                        >
                          Gross Consumers ({grossConsumerIds.map((id) => id.replace("SIM-WTR-", "")).join(" + ")})
                        </button>
                      )}
                    </div>
                  )}

                  {typeof onClearSelection === "function" && (
                    <button
                      type="button"
                      className="water-action-button"
                      onClick={onClearSelection}
                      disabled={effectiveSelectedIds.length === 0}
                    >
                      Clear
                    </button>
                  )}
                </div>
              )}

              {doubleCountingRisk.hasOverlap && (
                <div className="water-status-banner is-warning" role="alert">
                  <div className="water-status-copy">
                    <strong>{doubleCountingRisk.title}</strong>
                    <span>{doubleCountingRisk.message}</span>
                  </div>
                </div>
              )}

              <div className="water-meter-grid" aria-label="Registered Water meters">
                {sortedMeters.map((meter) => {
                  const isSelected = effectiveSelectedIds.includes(meter.meterId);
                  const isFocus = effectiveFocusId === meter.meterId;
                  const telemetryCellText = !interactiveSelectionEnabled && telemetryStatus === "idle"
                    ? "Pending onboarding"
                    : meter.parentMeterId
                      ? `Feeds #${meter.parentMeterId}`
                      : meter.includeInPlantTotal
                        ? "External intake total"
                        : "Area / sub-meter";

                  if (interactiveSelectionEnabled) {
                    return (
                      <button
                        type="button"
                        key={meter.meterId}
                        aria-pressed={isSelected}
                        className={`water-meter-card is-interactive${
                          isSelected ? " is-selected" : ""
                        }${isFocus ? " is-focus" : ""}`}
                        onClick={() => onMeterClick(meter.meterId)}
                      >
                        <div className="water-meter-card-head">
                          <span className="water-meter-id">#{meter.meterId}</span>
                          <span className="water-meter-badges">
                            {isSelected && (
                              <span className="water-selected-check" aria-hidden="true">
                                <Check size={11} />
                              </span>
                            )}
                            <span className="water-meter-scope">
                              {meter.scopeType || "unscoped"}
                            </span>
                          </span>
                        </div>
                        <strong className="water-meter-name">{meter.meterName}</strong>
                        <dl className="water-meter-meta">
                          <div>
                            <dt>Role</dt>
                            <dd>{meter.meterRole || "Unassigned"}</dd>
                          </div>
                          <div>
                            <dt>Parent meter</dt>
                            <dd>{meter.parentMeterId || "None"}</dd>
                          </div>
                          <div>
                            <dt>Boundary</dt>
                            <dd>{telemetryCellText}</dd>
                          </div>
                        </dl>
                      </button>
                    );
                  }

                  return (
                    <article className="water-meter-card" key={meter.meterId}>
                      <div className="water-meter-card-head">
                        <span className="water-meter-id">#{meter.meterId}</span>
                        <span className="water-meter-scope">
                          {meter.scopeType || "unscoped"}
                        </span>
                      </div>
                      <strong className="water-meter-name">{meter.meterName}</strong>
                      <dl className="water-meter-meta">
                        <div>
                          <dt>Role</dt>
                          <dd>{meter.meterRole || "Unassigned"}</dd>
                        </div>
                        <div>
                          <dt>Parent meter</dt>
                          <dd>{meter.parentMeterId || "None"}</dd>
                        </div>
                        <div>
                          <dt>Telemetry</dt>
                          <dd>{telemetryCellText}</dd>
                        </div>
                      </dl>
                    </article>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </section>

      {hasPlant && metersStatus === "success" && interactiveSelectionEnabled && (
        <>
          <section className="water-panel water-window-panel" aria-labelledby="water-window-title">
            <div className="water-panel-heading">
              <div>
                <p className="water-kicker">
                  TIME-SERIES QUERY WINDOW · MAX {MAX_TELEMETRY_SERIES_LIMIT} SAMPLES / REQUEST
                </p>
                <h2 id="water-window-title">Water telemetry window</h2>
                <p className="water-panel-description">
                  {isSimulatedPlant ? (
                    <>
                      Synthetic Water telemetry spans{" "}
                      <code>{WATER_SYNTHETIC_SPAN.firstSampleUtc}</code> to{" "}
                      <code>{WATER_SYNTHETIC_SPAN.lastSampleUtc}</code> (15-minute cadence).
                      Multi-meter queries default to <code>24h</code> / <code>7d</code> to stay
                      within the <code>{MAX_TELEMETRY_SERIES_LIMIT}</code>-sample API cap.
                    </>
                  ) : (
                    `Querying backend telemetry for ${activePlantName} (ID: ${activePlantId}).`
                  )}
                </p>
              </div>
              {typeof onRefreshTelemetry === "function" && (
                <button
                  type="button"
                  className="water-action-button"
                  onClick={onRefreshTelemetry}
                  disabled={
                    telemetryStatus === "loading" || effectiveSelectedIds.length === 0
                  }
                >
                  <RefreshCw size={14} aria-hidden="true" />
                  Refresh telemetry
                </button>
              )}
            </div>

            {isSimulatedPlant && (
              <>
                <div className="water-window-controls">
                  <div
                    className="water-pill-group"
                    role="group"
                    aria-label="Water time-series range presets"
                  >
                    {WATER_WINDOW_PRESETS.map((preset) => (
                      <button
                        key={preset.id}
                        type="button"
                        aria-pressed={windowPresetId === preset.id}
                        className={
                          windowPresetId === preset.id
                            ? "water-pill is-active"
                            : "water-pill"
                        }
                        onClick={() => onPresetSelect?.(preset.id)}
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>

                  {activeWindow && (
                    <span className="water-window-pill">
                      <CalendarClock size={14} aria-hidden="true" />
                      {activeWindow.label}: <code>{activeWindow.startTimeUtc}</code> →{" "}
                      <code>{activeWindow.endTimeUtc}</code>
                    </span>
                  )}
                </div>

                {windowPresetId === "custom" && (
                  <form className="water-custom-window-form" onSubmit={onApplyCustomRange}>
                    <label>
                      <span>Start (UTC)</span>
                      <input
                        type="datetime-local"
                        step="1"
                        value={customStartInput}
                        min="2026-11-24T18:30:00"
                        max="2026-12-24T18:30:00"
                        onChange={(event) => onCustomStartChange?.(event.target.value)}
                      />
                    </label>
                    <label>
                      <span>End (UTC)</span>
                      <input
                        type="datetime-local"
                        step="1"
                        value={customEndInput}
                        min="2026-11-24T18:30:00"
                        max="2026-12-24T18:30:00"
                        onChange={(event) => onCustomEndChange?.(event.target.value)}
                      />
                    </label>
                    <button type="submit" className="water-apply-button">
                      Apply UTC window
                    </button>
                  </form>
                )}
              </>
            )}

            {windowValidationError && (
              <div className="water-status-banner is-error" role="alert">
                <div className="water-status-copy">
                  <strong>Invalid Water time range</strong>
                  <span>{windowValidationError}</span>
                </div>
              </div>
            )}

            {windowEstimate.exceedsLimit && (
              <div className="water-status-banner is-warning" role="alert">
                <div className="water-status-copy">
                  <strong>
                    Multi-meter series exceeds {windowEstimate.limit}-sample API limit (
                    ~{windowEstimate.estimatedPoints} estimated samples)
                  </strong>
                  <span>
                    Select <code>Latest IST day (24h)</code> or{" "}
                    <code>Last 7 days</code> for complete unsliced multi-meter charts, or
                    switch to single-meter mode for full 30-day series.
                  </span>
                </div>
              </div>
            )}

            {kpiData.hasTruncatedSeries && (
              <div className="water-status-banner is-warning" role="alert">
                <div className="water-status-copy">
                  <strong>
                    Series truncated at {MAX_TELEMETRY_SERIES_LIMIT} samples (
                    <code>has_more=true</code>)
                  </strong>
                  <span>
                    Narrow the selected time range or reduce selected meters to inspect
                    all 15-minute points without truncation.
                  </span>
                </div>
              </div>
            )}
          </section>

          {effectiveSelectedIds.length === 0 && (
            <div className="water-status-banner is-empty" role="status">
              <div className="water-status-copy">
                <strong>No Water meters selected</strong>
                <span>
                  Select one or more registered Water meters above to load flow-rate
                  trends, totalizer readings, and cumulative KL consumption.
                </span>
              </div>
            </div>
          )}

          {effectiveSelectedIds.length > 0 && telemetryStatus === "loading" && (
            <div
              className="water-status-banner is-loading"
              role="status"
              aria-live="polite"
            >
              <div className="water-status-copy">
                <strong>Loading Water telemetry</strong>
                <span>
                  Querying persisted <code>water_flow_rate</code> (<code>KL/hr</code>) and{" "}
                  <code>total_volume</code> (<code>KL</code>) series for{" "}
                  {effectiveSelectedIds.length} meter
                  {effectiveSelectedIds.length === 1 ? "" : "s"}…
                </span>
              </div>
            </div>
          )}

          {effectiveSelectedIds.length > 0 && telemetryStatus === "error" && (
            <div className="water-status-banner is-error" role="alert">
              <div className="water-status-copy">
                <strong>Unable to load Water telemetry</strong>
                <span>{telemetryError?.message || "Telemetry request failed."}</span>
              </div>
              {typeof onRefreshTelemetry === "function" && (
                <button
                  type="button"
                  className="water-retry-button"
                  onClick={onRefreshTelemetry}
                >
                  Retry
                </button>
              )}
            </div>
          )}

          {effectiveSelectedIds.length > 0 && telemetryStatus === "empty" && (
            <div className="water-status-banner is-empty" role="status">
              <div className="water-status-copy">
                <strong>No Water telemetry readings in selected window</strong>
                <span>
                  The backend returned zero canonical telemetry samples for the selected
                  meter(s) and time range.
                </span>
              </div>
            </div>
          )}

          {effectiveSelectedIds.length > 0 && telemetryStatus === "success" && (
            <>
              <section aria-labelledby="water-kpis-title">
                <p className="water-kpi-caption" id="water-kpis-title">
                  Focus meter: <strong>#{focusMeter?.meterId} {focusMeter?.meterName}</strong>{" "}
                  {focusMeter?.meterRole ? `(${focusMeter.meterRole})` : ""} · Window metrics
                  computed solely from canonical samples.
                </p>
                <div className="water-kpi-grid">
                  <KpiCard
                    title="Latest flow rate"
                    subtitle={
                      focusMeter ? `#${focusMeter.meterId} ${focusMeter.meterName}` : undefined
                    }
                    value={
                      kpiData.latestFlow.value !== null
                        ? formatWaterValue(kpiData.latestFlow.value, "", 3)
                        : "Unavailable"
                    }
                    unit={kpiData.latestFlow.value !== null ? kpiData.latestFlow.unit : ""}
                    icon={Droplets}
                    tone="cyan"
                    latestTimestamp={
                      kpiData.latestFlow.timestampUtc
                        ? formatTimestamp(kpiData.latestFlow.timestampUtc)
                        : undefined
                    }
                    reportingPeriod={
                      kpiData.latestFlow.qualityStatus
                        ? `Quality: ${kpiData.latestFlow.qualityStatus}`
                        : "No samples in window"
                    }
                  />
                  <KpiCard
                    title="Latest totalizer register"
                    subtitle={
                      focusMeter ? `#${focusMeter.meterId} ${focusMeter.meterName}` : undefined
                    }
                    value={
                      kpiData.latestTotalizer.value !== null
                        ? formatWaterValue(kpiData.latestTotalizer.value, "", 3)
                        : "Unavailable"
                    }
                    unit={
                      kpiData.latestTotalizer.value !== null
                        ? kpiData.latestTotalizer.unit
                        : ""
                    }
                    icon={Database}
                    tone="blue"
                    latestTimestamp={
                      kpiData.latestTotalizer.timestampUtc
                        ? formatTimestamp(kpiData.latestTotalizer.timestampUtc)
                        : undefined
                    }
                    reportingPeriod="Cumulative register snapshot"
                  />
                  <KpiCard
                    title="Window average flow"
                    subtitle={
                      focusMeter ? `#${focusMeter.meterId} ${focusMeter.meterName}` : undefined
                    }
                    value={
                      kpiData.flowWindowStats.average !== null
                        ? formatWaterValue(kpiData.flowWindowStats.average, "", 3)
                        : "Unavailable"
                    }
                    unit={
                      kpiData.flowWindowStats.average !== null
                        ? kpiData.flowWindowStats.unit
                        : ""
                    }
                    icon={Activity}
                    tone="cyan"
                    reportingPeriod={`${kpiData.flowWindowStats.validCount} valid sample(s)`}
                  />
                  <KpiCard
                    title="Peak / min flow rate"
                    subtitle={
                      focusMeter ? `#${focusMeter.meterId} ${focusMeter.meterName}` : undefined
                    }
                    value={
                      kpiData.flowWindowStats.maximum !== null
                        ? formatWaterValue(kpiData.flowWindowStats.maximum, "", 3)
                        : "Unavailable"
                    }
                    unit={
                      kpiData.flowWindowStats.maximum !== null
                        ? kpiData.flowWindowStats.unit
                        : ""
                    }
                    icon={Gauge}
                    tone="slate"
                    stats={[
                      {
                        label: "Minimum",
                        value:
                          kpiData.flowWindowStats.minimum !== null
                            ? formatWaterValue(
                                kpiData.flowWindowStats.minimum,
                                kpiData.flowWindowStats.unit,
                                3,
                              )
                            : "—",
                      },
                    ]}
                    reportingPeriod="Observed window bounds"
                  />
                </div>
              </section>

              <section className="water-panel" aria-labelledby="water-flow-trend-title">
                <div className="water-panel-heading">
                  <div>
                    <p className="water-kicker">
                      PERSISTED INSTANTANEOUS TELEMETRY · 15-MINUTE CADENCE
                    </p>
                    <h2 id="water-flow-trend-title">
                      {effectiveSelectedIds.length > 1
                        ? `Water flow rate comparison (${effectiveSelectedIds.length} meters)`
                        : `Water flow rate — #${focusMeter?.meterId} ${focusMeter?.meterName}`}
                    </h2>
                  </div>
                  <span className="water-unit-label">
                    <Droplets size={13} aria-hidden="true" />
                    <span>KL/hr</span>
                  </span>
                </div>
                <div className="water-trend-wrap">
                  <ElectricalTrendChart
                    title="Water flow rate"
                    unit="KL/hr"
                    axisUnit="KL/hr"
                    parameterCode={WATER_FLOW_RATE_PARAMETER_CODE}
                    color="#0e8a99"
                    readings={
                      flowChartSeries.length === 1 ? flowChartSeries[0].points : []
                    }
                    seriesList={flowChartSeries.length > 1 ? flowChartSeries : null}
                    spanHours={spanHours}
                    emptyMessage="No numeric water_flow_rate samples in selected window."
                  />
                </div>
              </section>

              {comparisonRows.length > 1 && (
                <section
                  className="water-panel"
                  aria-labelledby="water-comparison-title"
                >
                  <div className="water-panel-heading">
                    <div>
                      <p className="water-kicker">
                        EXPLICIT MULTI-METER TELEMETRY COMPARISON (NO PLANT TOTAL)
                      </p>
                      <h2 id="water-comparison-title">
                        Selected Water meters comparison
                      </h2>
                    </div>
                  </div>
                  <div className="water-table-scroll">
                    <table className="water-data-table">
                      <thead>
                        <tr>
                          <th>Meter</th>
                          <th>Role / Hierarchy</th>
                          <th>Latest flow (KL/hr)</th>
                          <th>Avg flow (KL/hr)</th>
                          <th>Min / Max (KL/hr)</th>
                          <th>Latest totalizer (KL)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {comparisonRows.map((row) => (
                          <tr key={row.meterId}>
                            <td>
                              <strong>#{row.meterId}</strong>
                              <small className="water-cell-sub">{row.meterName}</small>
                            </td>
                            <td>
                              <code>{row.meterRole || "unassigned"}</code>
                              <small className="water-cell-sub">
                                {row.parentMeterId
                                  ? `Parent: #${row.parentMeterId}`
                                  : row.includeInPlantTotal
                                    ? "include_in_plant_total=true"
                                    : "Area / end-use"}
                              </small>
                            </td>
                            <td>
                              <strong>
                                {formatWaterValue(row.latestFlowRate, row.flowUnit)}
                              </strong>
                            </td>
                            <td>{formatWaterValue(row.averageFlowRate, row.flowUnit)}</td>
                            <td>
                              {formatWaterValue(row.minFlowRate, "")} /{" "}
                              {formatWaterValue(row.maxFlowRate, row.flowUnit)}
                            </td>
                            <td>
                              <strong>
                                {formatWaterValue(row.latestTotalVolume, row.totalUnit)}
                              </strong>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          )}

          {typeof renderCumulativeSection === "function" &&
            renderCumulativeSection({
              effectiveSelectedIds,
              effectiveFocusId,
              metersById,
            })}
        </>
      )}
    </div>
  );
}

function WaterPage({ plantId: propPlantId } = {}) {
  const sharedPlant = useOptionalPlantSelection();
  const [selectionState, setSelectionState] = useState({
    plantId: "",
    mode: "single",
    selectedIds: [],
    focusMeterId: "",
    clearedByUser: false,
  });
  const [windowPresetId, setWindowPresetId] = useState("latest_24h");
  const [customStartInput, setCustomStartInput] = useState(() =>
    formatUtcInputValue(WATER_WINDOW_PRESETS[0].startTimeUtc),
  );
  const [customEndInput, setCustomEndInput] = useState(() =>
    formatUtcInputValue(WATER_WINDOW_PRESETS[0].endTimeUtc),
  );
  const [appliedCustomWindow, setAppliedCustomWindow] = useState({
    startTimeUtc: WATER_WINDOW_PRESETS[0].startTimeUtc,
    endTimeUtc: WATER_WINDOW_PRESETS[0].endTimeUtc,
  });
  const [windowValidationError, setWindowValidationError] = useState(null);

  const activePlantId = useMemo(() => {
    const explicitProp = normalizePlantId(propPlantId);
    if (explicitProp) {
      return explicitProp;
    }
    if (sharedPlant) {
      return normalizePlantId(sharedPlant.selectedPlantId) ?? "";
    }
    return "";
  }, [propPlantId, sharedPlant]);

  const isSimulatedPlant = isSimulatedWaterPlant(activePlantId);

  const activePlantName =
    sharedPlant?.selectedPlant?.plantName ??
    (activePlantId
      ? isSimulatedPlant
        ? "Synthetic Water Pilot Plant (Simulated)"
        : `Plant ${activePlantId}`
      : sharedPlant?.plantsStatus === "error"
        ? "Plant unavailable"
        : sharedPlant?.plantsStatus === "empty"
          ? "No registered plant"
          : "No plant selected");

  const meters = usePlantMeters({
    plantId: activePlantId,
    utilityType: "water",
    isActive: true,
    enabled: Boolean(activePlantId),
  });

  const registeredMeters = useMemo(
    () =>
      sortWaterMeters(Array.isArray(meters.data?.items) ? meters.data.items : []),
    [meters.data],
  );

  const metersById = useMemo(
    () => Object.fromEntries(registeredMeters.map((m) => [m.meterId, m])),
    [registeredMeters],
  );

  const scopedSelection = useMemo(
    () =>
      selectionState.plantId === activePlantId
        ? selectionState
        : {
            plantId: activePlantId,
            mode: "single",
            selectedIds: [],
            focusMeterId: "",
            clearedByUser: false,
          },
    [selectionState, activePlantId],
  );

  const effectiveSelectedIds = useMemo(() => {
    if (!activePlantId || scopedSelection.clearedByUser) {
      return [];
    }
    const valid = scopedSelection.selectedIds.filter((id) => Boolean(metersById[id]));
    if (valid.length > 0) {
      return valid;
    }
    if (registeredMeters.length > 0) {
      return [registeredMeters[0].meterId];
    }
    return [];
  }, [activePlantId, scopedSelection, metersById, registeredMeters]);

  const effectiveFocusMeterId = useMemo(() => {
    if (
      scopedSelection.focusMeterId &&
      effectiveSelectedIds.includes(scopedSelection.focusMeterId)
    ) {
      return scopedSelection.focusMeterId;
    }
    return effectiveSelectedIds[0] ?? "";
  }, [scopedSelection.focusMeterId, effectiveSelectedIds]);

  const activeWindow = useMemo(() => {
    const preset = WATER_WINDOW_PRESETS.find((item) => item.id === windowPresetId);
    if (preset && preset.startTimeUtc && preset.endTimeUtc) {
      return {
        startTimeUtc: preset.startTimeUtc,
        endTimeUtc: preset.endTimeUtc,
        label: preset.label,
      };
    }
    return {
      startTimeUtc: appliedCustomWindow.startTimeUtc,
      endTimeUtc: appliedCustomWindow.endTimeUtc,
      label: "Custom UTC",
    };
  }, [windowPresetId, appliedCustomWindow]);

  const telemetry = usePlantTelemetry({
    plantId: activePlantId,
    utilityType: "water",
    meterIds: effectiveSelectedIds,
    parameterCodes: WATER_PARAMETER_CODES,
    startTimeUtc: isSimulatedPlant ? activeWindow.startTimeUtc : undefined,
    endTimeUtc: isSimulatedPlant ? activeWindow.endTimeUtc : undefined,
    resolveWindowFromLatest: !isSimulatedPlant,
    allowElectricityArchiveFallback: false,
    limit: MAX_TELEMETRY_SERIES_LIMIT,
    enabled:
      Boolean(activePlantId) &&
      meters.status === "success" &&
      effectiveSelectedIds.length > 0,
  });

  const displayedStart =
    !isSimulatedPlant && telemetry.data?.window?.startTimeUtc
      ? telemetry.data.window.startTimeUtc
      : activeWindow.startTimeUtc;
  const displayedEnd =
    !isSimulatedPlant && telemetry.data?.window?.endTimeUtc
      ? telemetry.data.window.endTimeUtc
      : activeWindow.endTimeUtc;

  const windowSummary = useMemo(
    () =>
      meters.status === "success" && (isSimulatedPlant || telemetry.data?.window)
        ? formatWaterWindowSummary(displayedStart, displayedEnd)
        : null,
    [meters.status, isSimulatedPlant, telemetry.data, displayedStart, displayedEnd],
  );

  const spanHours = useMemo(() => {
    const startMs = Date.parse(displayedStart);
    const endMs = Date.parse(displayedEnd);
    if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs <= startMs) {
      return 24;
    }
    return (endMs - startMs) / (60 * 60 * 1000);
  }, [displayedStart, displayedEnd]);

  function handleModeChange(nextMode) {
    setSelectionState((current) => {
      const currentMode = current.plantId === activePlantId ? current.mode : "single";
      if (nextMode === currentMode) {
        return current;
      }
      if (nextMode === "single") {
        const retained = effectiveFocusMeterId ? [effectiveFocusMeterId] : [];
        return {
          plantId: activePlantId,
          mode: "single",
          selectedIds: retained,
          focusMeterId: retained[0] ?? "",
          clearedByUser: retained.length === 0,
        };
      }
      return {
        plantId: activePlantId,
        mode: "multi",
        selectedIds: effectiveSelectedIds,
        focusMeterId: effectiveFocusMeterId,
        clearedByUser: effectiveSelectedIds.length === 0,
      };
    });
  }

  function handleMeterClick(meterId) {
    setSelectionState((current) => {
      const isSamePlant = current.plantId === activePlantId;
      const mode = isSamePlant ? current.mode : "single";
      const baseIds =
        isSamePlant && (current.clearedByUser || current.selectedIds.length > 0)
          ? current.selectedIds
          : effectiveSelectedIds;
      const nextIds = toggleMeterSelection({
        currentIds: baseIds,
        meterId,
        mode,
      });
      return {
        plantId: activePlantId,
        mode,
        selectedIds: nextIds,
        focusMeterId: nextIds.includes(meterId) ? meterId : (nextIds[0] ?? ""),
        clearedByUser: nextIds.length === 0,
      };
    });
  }

  function handleSelectCohort(cohortIds) {
    const validIds = cohortIds.filter((id) => Boolean(metersById[id]));
    if (validIds.length === 0) {
      return;
    }
    setSelectionState({
      plantId: activePlantId,
      mode: validIds.length > 1 ? "multi" : "single",
      selectedIds: validIds,
      focusMeterId: validIds[0],
      clearedByUser: false,
    });
  }

  function handleClearSelection() {
    setSelectionState((current) => ({
      plantId: activePlantId,
      mode: current.plantId === activePlantId ? current.mode : "single",
      selectedIds: [],
      focusMeterId: "",
      clearedByUser: true,
    }));
  }

  function handlePresetSelect(presetId) {
    setWindowPresetId(presetId);
    setWindowValidationError(null);
    const preset = WATER_WINDOW_PRESETS.find((item) => item.id === presetId);
    if (preset?.startTimeUtc && preset?.endTimeUtc) {
      setCustomStartInput(formatUtcInputValue(preset.startTimeUtc));
      setCustomEndInput(formatUtcInputValue(preset.endTimeUtc));
    }
  }

  function handleApplyCustomRange(event) {
    event.preventDefault();
    const validation = validateWaterWindowSelection(
      customStartInput,
      customEndInput,
      { clampToSyntheticSpan: isSimulatedPlant },
    );
    if (!validation.isValid) {
      setWindowValidationError(validation.error);
      return;
    }
    setWindowValidationError(null);
    setAppliedCustomWindow({
      startTimeUtc: validation.startTimeUtc,
      endTimeUtc: validation.endTimeUtc,
    });
    setCustomStartInput(formatUtcInputValue(validation.startTimeUtc));
    setCustomEndInput(formatUtcInputValue(validation.endTimeUtc));
  }

  return (
    <WaterPageView
      activePlantId={activePlantId}
      activePlantName={activePlantName}
      isSimulatedPlant={isSimulatedPlant}
      metersStatus={meters.status}
      registeredMeters={registeredMeters}
      metersError={meters.error}
      onRetry={meters.refetch}
      selectionMode={scopedSelection.mode}
      selectedMeterIds={effectiveSelectedIds}
      focusMeterId={effectiveFocusMeterId}
      onModeChange={handleModeChange}
      onMeterClick={handleMeterClick}
      onSelectCohort={handleSelectCohort}
      onClearSelection={handleClearSelection}
      windowPresetId={windowPresetId}
      windowSummary={windowSummary}
      activeWindow={isSimulatedPlant ? activeWindow : null}
      customStartInput={customStartInput}
      customEndInput={customEndInput}
      windowValidationError={windowValidationError}
      onPresetSelect={handlePresetSelect}
      onCustomStartChange={setCustomStartInput}
      onCustomEndChange={setCustomEndInput}
      onApplyCustomRange={handleApplyCustomRange}
      telemetryStatus={telemetry.status}
      telemetryData={telemetry.data}
      telemetryError={telemetry.error}
      onRefreshTelemetry={telemetry.refetch}
      spanHours={spanHours}
      renderCumulativeSection={({
        effectiveSelectedIds: selectedIdsForCum,
        effectiveFocusId: focusIdForCum,
        metersById: metersMapForCum,
      }) => (
        <CumulativeWaterSection
          plantId={activePlantId}
          plantName={activePlantName}
          isSimulatedPlant={isSimulatedPlant}
          selectedMeterIds={selectedIdsForCum}
          focusMeterId={focusIdForCum}
          metersById={metersMapForCum}
          metersStatus={meters.status}
        />
      )}
    />
  );
}

export default WaterPage;
