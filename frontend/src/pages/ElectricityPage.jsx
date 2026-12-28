import { useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  CalendarClock,
  Check,
  Database,
  Gauge,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Waves,
  Zap,
} from "lucide-react";
import {
  APPROVED_PLANT_2011_PARAMETER_CODES,
  APPROVED_PLANT_2011_PARAMETERS,
  MAX_TELEMETRY_SERIES_LIMIT,
  PLANT_2011_HISTORICAL_WINDOW,
  PLANT_2011_ID,
} from "../api/telemetry";
import { usePlantMeters, usePlantTelemetry } from "../hooks/usePlantTelemetry";
import { useOptionalPlantSelection } from "../context/plantSelectionContext";
import { normalizePlantId } from "../utils/plantSelection";
import KpiCard from "../components/cards/KpiCard";
import ElectricalTrendChart from "../components/charts/ElectricalTrendChart";
import CumulativeEnergySection from "../components/electricity/CumulativeEnergySection";
import GraphThresholdSelector from "../components/electricity/GraphThresholdSelector";
import { formatTimestamp } from "../utils/formatters";
import {
  createDefaultGraphSettings,
  getAppliedThresholds,
} from "../utils/electricityGraphSettings";
import {
  buildMultiMeterComparisonRows,
  buildPlant2011KpiCards,
  filterMetersByQuery,
  formatHistoricalWindowSummary,
  formatUtcInputValue,
  HISTORICAL_WINDOW_PRESETS,
  PARAMETER_VISUAL_META,
  toggleMeterSelection,
  UNAVAILABLE_ENGINEERING_ITEMS,
  validateHistoricalWindowSelection,
} from "../utils/plant2011Dashboard";
import {
  formatTelemetryValue,
  METER_SERIES_COLORS,
} from "../utils/telemetryChart";
import "./ElectricityPage.css";

const PARAMETER_ICONS = {
  active_power: Zap,
  reactive_power: Activity,
  apparent_power: Gauge,
  power_factor: SlidersHorizontal,
  frequency: Waves,
  current: Activity,
  voltage_p2n: Gauge,
  voltage_p2p: Zap,
};

function buildChartSeriesForParameter({
  parameterCode,
  selectedMeterIds,
  metersById,
  seriesByParameter,
  mode,
}) {
  const paramResult = seriesByParameter?.[parameterCode];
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
        seriesKey: `meter_${meterId}`,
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
      seriesKey: `meter_${singleMeterId}`,
      meterId: singleMeterId,
      label: `#${singleMeterId} ${meterName}`,
      color: PARAMETER_VISUAL_META[parameterCode]?.color ?? METER_SERIES_COLORS[0],
      points: paramResult.points ?? [],
    },
  ];
}

function ElectricityPage({ plantId: propPlantId } = {}) {
  const sharedPlant = useOptionalPlantSelection();
  const [meterSearch, setMeterSearch] = useState("");
  const [selectionState, setSelectionState] = useState({
    plantId: "",
    mode: "single",
    selectedIds: [],
    focusMeterId: "",
    clearedByUser: false,
  });
  const [windowPresetId, setWindowPresetId] = useState("full_24h");
  const [customStartInput, setCustomStartInput] = useState(() =>
    formatUtcInputValue(PLANT_2011_HISTORICAL_WINDOW.startTimeUtc),
  );
  const [customEndInput, setCustomEndInput] = useState(() =>
    formatUtcInputValue(PLANT_2011_HISTORICAL_WINDOW.endTimeUtc),
  );
  const [appliedCustomWindow, setAppliedCustomWindow] = useState({
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
  });
  const [windowValidationError, setWindowValidationError] = useState(null);
  const [isGraphSelectorOpen, setIsGraphSelectorOpen] = useState(false);
  const [graphSettings, setGraphSettings] = useState(() =>
    createDefaultGraphSettings(),
  );

  const activePlantId = useMemo(() => {
    const explicitProp = normalizePlantId(propPlantId);
    if (explicitProp) {
      return explicitProp;
    }
    if (sharedPlant) {
      return normalizePlantId(sharedPlant.selectedPlantId) ?? "";
    }
    return PLANT_2011_ID;
  }, [propPlantId, sharedPlant]);

  const isPlant2011 = activePlantId === PLANT_2011_ID;

  const activePlantName =
    sharedPlant?.selectedPlant?.plantName ??
    (activePlantId === PLANT_2011_ID
      ? "Plant 2011"
      : activePlantId
        ? `Plant ${activePlantId}`
        : sharedPlant?.plantsStatus === "error"
          ? "Plant unavailable"
          : sharedPlant?.plantsStatus === "empty"
            ? "No registered plant"
            : "Loading plants…");

  const meters = usePlantMeters({
    plantId: activePlantId || PLANT_2011_ID,
    utilityType: "electricity",
    isActive: true,
    enabled: Boolean(activePlantId),
  });

  const registeredMeters = useMemo(
    () => (meters.status === "success" ? meters.data.items : []),
    [meters.status, meters.data],
  );

  const metersById = useMemo(
    () => Object.fromEntries(registeredMeters.map((meter) => [meter.meterId, meter])),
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
    const preset = HISTORICAL_WINDOW_PRESETS.find((item) => item.id === windowPresetId);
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
    plantId: activePlantId || PLANT_2011_ID,
    meterIds: effectiveSelectedIds,
    parameterCodes: APPROVED_PLANT_2011_PARAMETER_CODES,
    startTimeUtc: isPlant2011 ? activeWindow.startTimeUtc : undefined,
    endTimeUtc: isPlant2011 ? activeWindow.endTimeUtc : undefined,
    resolveWindowFromLatest: !isPlant2011,
    limit: MAX_TELEMETRY_SERIES_LIMIT,
    enabled:
      Boolean(activePlantId) &&
      meters.status === "success" &&
      effectiveSelectedIds.length > 0,
  });

  const filteredMeters = useMemo(
    () => filterMetersByQuery(registeredMeters, meterSearch),
    [registeredMeters, meterSearch],
  );

  const displayedWindowStart =
    !isPlant2011 && telemetry.data?.window?.startTimeUtc
      ? telemetry.data.window.startTimeUtc
      : activeWindow.startTimeUtc;
  const displayedWindowEnd =
    !isPlant2011 && telemetry.data?.window?.endTimeUtc
      ? telemetry.data.window.endTimeUtc
      : activeWindow.endTimeUtc;

  const windowSummary = useMemo(
    () =>
      isPlant2011 || telemetry.data?.window
        ? formatHistoricalWindowSummary(displayedWindowStart, displayedWindowEnd)
        : {
            utcRange: "No telemetry window available",
            istRange: "Telemetry not configured",
          },
    [isPlant2011, telemetry.data, displayedWindowStart, displayedWindowEnd],
  );

  const spanHours = useMemo(() => {
    const startMs = Date.parse(displayedWindowStart);
    const endMs = Date.parse(displayedWindowEnd);
    if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs <= startMs) {
      return 24;
    }
    return (endMs - startMs) / (60 * 60 * 1000);
  }, [displayedWindowStart, displayedWindowEnd]);

  const focusMeter = metersById[effectiveFocusMeterId] ?? null;

  const kpiCards = useMemo(() => {
    const seriesByParameter =
      telemetry.status === "success" ? telemetry.data?.seriesByParameter : {};
    const mode = telemetry.data?.mode ?? "single_meter";
    return buildPlant2011KpiCards({
      seriesByParameter,
      focusMeterId: effectiveFocusMeterId,
      mode,
    });
  }, [telemetry.status, telemetry.data, effectiveFocusMeterId]);

  const comparisonRows = useMemo(() => {
    if (effectiveSelectedIds.length <= 1 || telemetry.status !== "success") {
      return [];
    }
    return buildMultiMeterComparisonRows({
      selectedMeterIds: effectiveSelectedIds,
      metersById,
      seriesByParameter: telemetry.data?.seriesByParameter,
      mode: telemetry.data?.mode ?? "multi_meter",
    });
  }, [effectiveSelectedIds, telemetry.status, telemetry.data, metersById]);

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
        focusMeterId: nextIds.includes(meterId)
          ? meterId
          : (nextIds[0] ?? ""),
        clearedByUser: nextIds.length === 0,
      };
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
    const preset = HISTORICAL_WINDOW_PRESETS.find((item) => item.id === presetId);
    if (preset?.startTimeUtc && preset?.endTimeUtc) {
      setCustomStartInput(formatUtcInputValue(preset.startTimeUtc));
      setCustomEndInput(formatUtcInputValue(preset.endTimeUtc));
    }
  }

  function handleApplyCustomRange(event) {
    event.preventDefault();
    const validation = validateHistoricalWindowSelection(
      customStartInput,
      customEndInput,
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

  const telemetrySeriesByParam = telemetry.data?.seriesByParameter ?? {};
  const telemetryMode = telemetry.data?.mode ?? "single_meter";
  const visibleParameters = APPROVED_PLANT_2011_PARAMETERS.filter(
    (param) => graphSettings[param.parameterCode]?.visible !== false,
  );

  return (
    <div className="electricity-page">
      <section className="electricity-context" aria-label="Plant 2011 telemetry context">
        <div className="electricity-context-copy">
          <span className="context-label">PLANT IDENTIFIER</span>
          <strong>
            {activePlantName} (ID: {activePlantId || "—"})
          </strong>
        </div>
        <span className="context-divider" aria-hidden="true" />
        <div className="electricity-context-copy">
          <span className="context-label">REGISTERED METERS</span>
          <strong>
            {meters.status === "loading"
              ? "Loading…"
              : meters.status === "success"
                ? `${registeredMeters.length} active meters`
                : "Unavailable"}
          </strong>
        </div>
        <span className="context-divider" aria-hidden="true" />
        <div className="electricity-context-copy last-updated">
          <span className="context-label">HISTORICAL WINDOW (UTC / IST)</span>
          <strong>{windowSummary.istRange}</strong>
          <small className="context-utc-subtext">{windowSummary.utcRange}</small>
        </div>
        <span className="electricity-live-indicator">
          <Database size={13} aria-hidden="true" />
          PERSISTED TELEMETRY · PER-METER VIEW
        </span>
      </section>

      <section className="electricity-panel window-panel" aria-labelledby="window-title">
        <div className="electricity-panel-heading">
          <div>
            <p className="electricity-kicker">HISTORICAL QUERY WINDOW</p>
            <h2 id="window-title">Archive time range</h2>
        {isPlant2011 ? (
          <>
            <p className="panel-description">
              Supported Wave 1 telemetry spans{" "}
              <code>{PLANT_2011_HISTORICAL_WINDOW.firstSampleUtc}</code> to{" "}
              <code>{PLANT_2011_HISTORICAL_WINDOW.lastSampleUtc}</code>. Queries never
              assume readings exist for today&apos;s date.
            </p>
          </>
        ) : (
          <p className="panel-description">
            {activePlantId
              ? `No Wave 1 historical archive presets are configured for ${activePlantName} (ID: ${activePlantId}); querying backend latest-anchored telemetry only.`
              : "Select a registered plant to determine supported telemetry windows."}
          </p>
        )}
          </div>
          <button
            type="button"
            className="secondary-refresh-button"
            onClick={() => {
              meters.refetch();
              if (effectiveSelectedIds.length > 0) {
                telemetry.refetch();
              }
            }}
            disabled={!activePlantId || meters.status === "loading" || telemetry.status === "loading"}
          >
            <RefreshCw size={14} aria-hidden="true" />
            Refresh
          </button>
        </div>

        {isPlant2011 && (
          <>
            <div className="window-controls-row">
              <div className="measurement-options" role="group" aria-label="Historical range presets">
                {HISTORICAL_WINDOW_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    aria-pressed={windowPresetId === preset.id}
                    className={windowPresetId === preset.id ? "selected" : ""}
                    onClick={() => handlePresetSelect(preset.id)}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>

              <span className="window-active-pill">
                <CalendarClock size={14} aria-hidden="true" />
                {activeWindow.label}: <code>{activeWindow.startTimeUtc}</code> →{" "}
                <code>{activeWindow.endTimeUtc}</code>
              </span>
            </div>

            {windowPresetId === "custom" && (
              <form className="custom-window-form" onSubmit={handleApplyCustomRange}>
                <label>
                  <span>Start (UTC)</span>
                  <input
                    type="datetime-local"
                    step="1"
                    value={customStartInput}
                    min="2026-12-20T07:08:26"
                    max="2026-12-21T07:08:27"
                    onChange={(event) => setCustomStartInput(event.target.value)}
                  />
                </label>
                <label>
                  <span>End (UTC)</span>
                  <input
                    type="datetime-local"
                    step="1"
                    value={customEndInput}
                    min="2026-12-20T07:08:26"
                    max="2026-12-21T07:08:27"
                    onChange={(event) => setCustomEndInput(event.target.value)}
                  />
                </label>
                <button type="submit" className="apply-window-button">
                  Apply UTC window
                </button>
              </form>
            )}

            {windowValidationError && (
              <div className="performance-status-banner is-warning window-error-banner" role="alert">
                <AlertCircle size={15} aria-hidden="true" />
                <span>{windowValidationError}</span>
              </div>
            )}
          </>
        )}
      </section>

      <section className="electricity-panel meter-selector-panel" aria-labelledby="meter-selector-title">
        <div className="electricity-panel-heading">
          <div>
            <p className="electricity-kicker">
              {activePlantName.toUpperCase()} REGISTERED METERS · API
            </p>
            <h2 id="meter-selector-title">Meter selector</h2>
            <p className="panel-description">
              Select an individual meter or switch to Multi-meter compare to inspect
              curves side by side. Meter identities come directly from the backend
              registry with no inferred parent-child hierarchy.
            </p>
          </div>
          <span className="record-count">
            {meters.status === "success"
              ? `${effectiveSelectedIds.length} of ${registeredMeters.length} selected`
              : "Registry"}
          </span>
        </div>

        {!activePlantId && (
          <div className="performance-status-banner is-unconfigured" role="status">
            <strong>Plant selection required</strong>
            <span>
              Select an active registered plant from the top header once the plant
              registry loads.
            </span>
          </div>
        )}

        {activePlantId && meters.status === "loading" && (
          <div className="performance-status-banner is-loading" role="status" aria-live="polite">
            <strong>Loading {activePlantName} meters</strong>
            <span>
              Fetching active electricity meters from GET /api/v1/meters?plant_id=
              {activePlantId}…
            </span>
          </div>
        )}

        {activePlantId && meters.status === "error" && (
          <div className="performance-status-banner is-error" role="alert">
            <div className="performance-status-copy">
              <strong>Unable to load {activePlantName} meters</strong>
              <span>{meters.error?.message}</span>
            </div>
            <button
              type="button"
              className="performance-retry-button"
              onClick={meters.refetch}
            >
              Retry
            </button>
          </div>
        )}

        {activePlantId && meters.status === "empty" && (
          <div className="performance-status-banner is-empty" role="status">
            <strong>Electricity telemetry not configured for {activePlantName}</strong>
            <span>
              The backend returned zero active registered electricity meters for plant ID{" "}
              <code>{activePlantId}</code>.
            </span>
          </div>
        )}

        {meters.status === "success" && (
          <>
            <div className="meter-selector-toolbar">
              <label className="meter-search">
                <Search size={14} aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Filter Plant 2011 meters by ID or name"
                  placeholder="Search meter ID or name (e.g. 16 or WBL_1)…"
                  value={meterSearch}
                  onChange={(event) => setMeterSearch(event.target.value)}
                />
              </label>

              <div className="meter-selector-actions">
              <div className="measurement-options" role="group" aria-label="Meter selection mode">
                  <button
                    type="button"
                    aria-pressed={scopedSelection.mode === "single"}
                    className={scopedSelection.mode === "single" ? "selected" : ""}
                    onClick={() => handleModeChange("single")}
                  >
                    Single meter
                  </button>
                  <button
                    type="button"
                    aria-pressed={scopedSelection.mode === "multi"}
                    className={scopedSelection.mode === "multi" ? "selected" : ""}
                    onClick={() => handleModeChange("multi")}
                  >
                    Multi-meter compare
                  </button>
                </div>

                <button
                  type="button"
                  className="clear-selection-button"
                  onClick={handleClearSelection}
                  disabled={effectiveSelectedIds.length === 0}
                >
                  Clear selection
                </button>
              </div>
            </div>

            {effectiveSelectedIds.length > 0 && (
              <div className="selected-meter-pills" aria-label="Selected meters">
                {effectiveSelectedIds.map((meterId, index) => {
                  const meter = metersById[meterId];
                  const color = METER_SERIES_COLORS[index % METER_SERIES_COLORS.length];
                  return (
                    <button
                      key={meterId}
                      type="button"
                      className={`selected-meter-pill${effectiveFocusMeterId === meterId ? " is-focus" : ""}`}
                      onClick={() =>
                        setSelectionState((current) => ({
                          ...current,
                          focusMeterId: meterId,
                        }))
                      }
                      title="Focus this meter in KPI cards"
                    >
                      <span
                        className="legend-swatch"
                        style={{ backgroundColor: color }}
                      />
                      <span>
                        #{meterId} · {meter?.meterName ?? meterId}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            {filteredMeters.length === 0 ? (
              <p className="meter-filter-empty">
                No registered meters match &ldquo;{meterSearch}&rdquo;.
              </p>
            ) : (
              <div
                className="meter-chip-grid"
                role={scopedSelection.mode === "multi" ? "group" : "listbox"}
                aria-label={`Registered ${activePlantName} meters`}
              >
                {filteredMeters.map((meter) => {
                  const isSelected = effectiveSelectedIds.includes(meter.meterId);
                  return (
                    <button
                      key={meter.meterId}
                      type="button"
                      role={scopedSelection.mode === "multi" ? "checkbox" : "option"}
                      aria-checked={
                        scopedSelection.mode === "multi" ? isSelected : undefined
                      }
                      aria-selected={
                        scopedSelection.mode === "single" ? isSelected : undefined
                      }
                      className={`meter-chip${isSelected ? " is-selected" : ""}`}
                      onClick={() => handleMeterClick(meter.meterId)}
                    >
                      <span className="meter-chip-id">#{meter.meterId}</span>
                      <span className="meter-chip-name">{meter.meterName}</span>
                      {isSelected && (
                        <Check size={13} className="meter-chip-check" aria-hidden="true" />
                      )}
                    </button>
                  );
                })}
              </div>
            )}
          </>
        )}
      </section>

      <section className="electricity-kpi-section" aria-labelledby="plant2011-kpi-title">
        <div className="electricity-section-heading">
          <div>
            <p className="electricity-kicker">PER-METER KPI SUMMARY · APPROVED PARAMETERS</p>
            <h2 id="plant2011-kpi-title">
              {focusMeter
                ? `Electrical KPIs — #${focusMeter.meterId} ${focusMeter.meterName}`
                : "Electrical KPIs"}
            </h2>
            <p className="panel-description">
              Latest valid reading plus historical mean, maximum, and minimum over{" "}
              <strong>{windowSummary.istRange}</strong>. Missing or non-KPI values stay
              marked Unavailable; negative readings are preserved without clamping.
            </p>
          </div>
          {effectiveSelectedIds.length > 1 && (
            <label className="kpi-focus-picker">
              <span>Inspect KPIs for</span>
              <select
                aria-label="Select focus meter for KPI cards"
                value={effectiveFocusMeterId}
                onChange={(event) =>
                  setSelectionState((current) => ({
                    ...current,
                    focusMeterId: event.target.value,
                  }))
                }
              >
                {effectiveSelectedIds.map((meterId) => (
                  <option key={meterId} value={meterId}>
                    #{meterId} — {metersById[meterId]?.meterName ?? meterId}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {telemetry.status === "idle" && activePlantId && meters.status === "success" && (
          <div className="performance-status-banner is-unconfigured" role="status">
            <strong>No meter selected</strong>
            <span>
              Choose any of the {registeredMeters.length} registered {activePlantName}{" "}
              meters above to retrieve historical KPI statistics and trend series.
            </span>
          </div>
        )}

        {telemetry.status === "loading" && (
          <div className="performance-status-banner is-loading" role="status" aria-live="polite">
            <strong>Loading historical telemetry</strong>
            <span>
              Fetching {APPROVED_PLANT_2011_PARAMETERS.length} approved parameters for{" "}
              {effectiveSelectedIds.length} meter
              {effectiveSelectedIds.length === 1 ? "" : "s"} ({activeWindow.startTimeUtc} to{" "}
              {activeWindow.endTimeUtc})…
            </span>
          </div>
        )}

        {telemetry.status === "error" && (
          <div className="performance-status-banner is-error" role="alert">
            <div className="performance-status-copy">
              <strong>
                {telemetry.error?.isServiceUnavailable || telemetry.error?.isNetworkError
                  ? "Backend telemetry service unavailable"
                  : "Unable to load historical telemetry"}
              </strong>
              <span>{telemetry.error?.message}</span>
            </div>
            <button
              type="button"
              className="performance-retry-button"
              onClick={telemetry.refetch}
            >
              Retry
            </button>
          </div>
        )}

        {telemetry.status === "empty" && (
          <div className="performance-status-banner is-empty" role="status">
            <strong>No supported electricity telemetry in selected window</strong>
            <span>
              No usable telemetry points were found for {activePlantName} (ID:{" "}
              <code>{activePlantId}</code>) between{" "}
              <code>{displayedWindowStart}</code> and{" "}
              <code>{displayedWindowEnd}</code>.
            </span>
          </div>
        )}

        <div className="plant2011-kpi-grid">
          {kpiCards.map((card) => {
            const Icon = PARAMETER_ICONS[card.parameterCode] ?? Gauge;
            const valueText =
              telemetry.status === "loading"
                ? "Loading…"
                : telemetry.status === "idle"
                  ? "—"
                  : formatTelemetryValue(card.latestValue, card.parameterCode);

            const stats = [
              {
                label: "Avg",
                value:
                  telemetry.status === "success" && card.isAvailable
                    ? formatTelemetryValue(card.average, card.parameterCode)
                    : "Unavailable",
              },
              {
                label: "Max",
                value:
                  telemetry.status === "success" && card.isAvailable
                    ? formatTelemetryValue(card.maximum, card.parameterCode)
                    : "Unavailable",
              },
              {
                label: "Min",
                value:
                  telemetry.status === "success" && card.isAvailable
                    ? formatTelemetryValue(card.minimum, card.parameterCode)
                    : "Unavailable",
              },
            ];

            return (
              <KpiCard
                key={card.parameterCode}
                title={card.label}
                subtitle={focusMeter ? `#${focusMeter.meterId} · ${focusMeter.meterName}` : undefined}
                value={valueText}
                unit={telemetry.status === "success" && card.isAvailable ? card.unit : ""}
                icon={Icon}
                tone={card.tone}
                stats={stats}
                latestTimestamp={
                  card.latestTimestampUtc ? formatTimestamp(card.latestTimestampUtc) : null
                }
                reportingPeriod={`${isPlant2011 ? activeWindow.label : "Latest 24h"} · ${card.validCount} valid sample${
                  card.validCount === 1 ? "" : "s"
                }`}
              />
            );
          })}
        </div>
      </section>

      {comparisonRows.length > 1 && (
        <section className="electricity-panel" aria-labelledby="comparison-table-title">
          <div className="electricity-panel-heading">
            <div>
              <p className="electricity-kicker">MULTI-METER COMPARISON · NO PLANT SUMMATION</p>
              <h2 id="comparison-table-title">Selected meter summary</h2>
              <p className="panel-description">
                Independent per-meter latest and historical window averages. Metrics are
                never summed or averaged across different meters.
              </p>
            </div>
            <span className="record-count">{comparisonRows.length} meters compared</span>
          </div>

          <div className="meter-table-scroll comparison-table-wrap">
            <table className="meter-table comparison-table">
              <thead>
                <tr>
                  <th>Meter</th>
                  {APPROVED_PLANT_2011_PARAMETERS.map((param) => (
                    <th key={param.parameterCode}>
                      {param.label} ({param.unitSymbol})
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {comparisonRows.map((row) => (
                  <tr key={row.meterId}>
                    <td>
                      #{row.meterId} · {row.meterName}
                    </td>
                    {APPROVED_PLANT_2011_PARAMETERS.map((param) => {
                      const entry = row.parameters[param.parameterCode];
                      const hasData = entry && entry.validCount > 0;
                      return (
                        <td key={param.parameterCode}>
                          {hasData ? (
                            <span className="comparison-cell">
                              <strong>
                                {formatTelemetryValue(entry.latestValue, param.parameterCode)}
                              </strong>
                              <small>
                                avg {formatTelemetryValue(entry.average, param.parameterCode)} ·{" "}
                                {entry.validCount} pts
                              </small>
                            </span>
                          ) : (
                            <span className="comparison-unavailable">Unavailable</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="performance-section" aria-labelledby="trends-title">
        <div className="electricity-section-heading trends-toolbar-heading">
          <div>
            <p className="electricity-kicker">HISTORICAL TELEMETRY TRENDS · CONFIGURABLE VIEW</p>
            <h2 id="trends-title">
              Power, current, voltage, power factor &amp; frequency curves
            </h2>
            <p className="panel-description">
              Chronological observations from PostgreSQL. Missing outage hours remain
              broken lines without interpolation, and Y-axes automatically scale below zero
              when negative readings occur.
            </p>
          </div>
          <div className="trends-toolbar-right">
            <span className="performance-period">
              <Activity size={14} aria-hidden="true" />
              {effectiveSelectedIds.length > 0
                ? `${effectiveSelectedIds.length} meter${
                    effectiveSelectedIds.length === 1 ? "" : "s"
                  } · ${windowSummary.istRange}`
                : "No meter selected"}
            </span>
            <GraphThresholdSelector
              isOpen={isGraphSelectorOpen}
              onOpenChange={setIsGraphSelectorOpen}
              appliedSettings={graphSettings}
              onApply={setGraphSettings}
            />
          </div>
        </div>

        {visibleParameters.length === 0 ? (
          <div className="performance-status-banner is-unconfigured" role="status">
            <strong>All electrical parameter graphs are hidden</strong>
            <span>
              Enable one or more available parameters from Graphs &amp; Thresholds to
              inspect historical curves.
            </span>
            <button
              type="button"
              className="secondary-refresh-button"
              onClick={() => setIsGraphSelectorOpen(true)}
            >
              Open Graphs &amp; Thresholds
            </button>
          </div>
        ) : (
          <div className="plant2011-trend-grid">
            {visibleParameters.map((param) => {
              const visual = PARAMETER_VISUAL_META[param.parameterCode] ?? {};
              const thresholds = getAppliedThresholds(
                graphSettings,
                param.parameterCode,
              );
              const seriesList =
                telemetry.status === "success"
                  ? buildChartSeriesForParameter({
                      parameterCode: param.parameterCode,
                      selectedMeterIds: effectiveSelectedIds,
                      metersById,
                      seriesByParameter: telemetrySeriesByParam,
                      mode: telemetryMode,
                    })
                  : [];
              const emptyMessage =
                telemetry.status === "loading"
                  ? `Loading ${param.label} telemetry…`
                  : telemetry.status === "idle"
                    ? "Select a meter above to view this trend."
                    : `No usable ${param.label} readings in this window.`;

              return (
                <ElectricalTrendChart
                  key={param.parameterCode}
                  title={param.label}
                  unit={param.unitSymbol}
                  axisUnit={visual.axisUnit ?? param.unitSymbol}
                  parameterCode={param.parameterCode}
                  color={visual.color ?? "#3478d6"}
                  seriesList={seriesList}
                  thresholds={thresholds}
                  spanHours={spanHours}
                  emptyMessage={emptyMessage}
                />
              );
            })}
          </div>
        )}
      </section>

      <CumulativeEnergySection
        plantId={activePlantId}
        plantName={activePlantName}
        selectedMeterIds={effectiveSelectedIds}
        focusMeterId={effectiveFocusMeterId}
        metersById={metersById}
        metersStatus={meters.status}
      />

      <section className="electricity-panel safeguards-panel" aria-labelledby="safeguards-title">
        <div className="electricity-panel-heading">
          <div>
            <p className="electricity-kicker">ENGINEERING SAFEGUARDS · DEFERRED SCOPE</p>
            <h2 id="safeguards-title">Pending engineering validation</h2>
            <p className="panel-description">
              Unverified plant aggregates, cumulative energy registers, and demand
              calculations are intentionally withheld until confirmed by electrical
              engineering.
            </p>
          </div>
          <span className="record-count">Not calculated</span>
        </div>

        <div className="safeguards-grid">
          {UNAVAILABLE_ENGINEERING_ITEMS.map((item) => (
            <article className="safeguard-card" key={item.title}>
              <span className="safeguard-status">{item.status}</span>
              <h3>{item.title}</h3>
              <p>{item.detail}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

export default ElectricityPage;
