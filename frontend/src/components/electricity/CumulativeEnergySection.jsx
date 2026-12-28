import { useMemo, useState } from "react";
import { AlertCircle, Clock, Database, Lock, RefreshCw } from "lucide-react";
import {
  CUMULATIVE_ENERGY_PARAMETER_CODE,
  DEFAULT_CUMULATIVE_LEDGER_LIMIT,
  PLANT_2011_CUMULATIVE_ARCHIVE_SPAN,
  PLANT_2011_ID,
} from "../../api/telemetry";
import {
  useCumulativeIntervals,
  usePeriodConsumption,
} from "../../hooks/useCumulativeEnergy";
import {
  classifyIntervalBadge,
  CUMULATIVE_PERIOD_OPTIONS,
  describeQualityWarningCode,
  formatConsumptionKwh,
  formatCoveragePercent,
  formatDurationSeconds,
  formatObservedArchiveCoverageLabel,
  LEDGER_STATUS_FILTERS,
  resolveArchiveLedgerEndUtc,
  resolveConsumptionBadgeState,
} from "../../utils/cumulativeEnergyDashboard";
import { formatNumber, formatTimestamp } from "../../utils/formatters";
import { formatUtcInputValue, parseUtcInputValue } from "../../utils/plant2011Dashboard";

function WarningChips({ warnings }) {
  if (!Array.isArray(warnings) || warnings.length === 0) {
    return null;
  }
  return (
    <div className="cumulative-warning-chips" aria-label="Quality warnings">
      {warnings.map((code) => (
        <span className="cumulative-warning-chip" key={code} title={code}>
          {describeQualityWarningCode(code)}
        </span>
      ))}
    </div>
  );
}

function StatusBadge({ status, isContinuousVerified, hasGapIntervals }) {
  const badge = resolveConsumptionBadgeState({
    status,
    isContinuousVerified,
    hasGapIntervals,
  });
  return (
    <span className={`cumulative-status-badge is-${badge.tone}`}>
      {badge.label}
    </span>
  );
}

function CumulativeEnergySection({
  plantId,
  plantName,
  selectedMeterIds = [],
  focusMeterId = "",
  metersById = {},
  metersStatus = "idle",
}) {
  const isPlant2011 = plantId === PLANT_2011_ID;
  const archiveInfo = useMemo(() => formatObservedArchiveCoverageLabel(), []);

  const [periodOptionId, setPeriodOptionId] = useState("archive_full_span");
  const [boundaryMode, setBoundaryMode] = useState("strict");
  const [referenceDateLocal, setReferenceDateLocal] = useState(
    PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.defaultReferenceDateLocal,
  );
  const [customStartInput, setCustomStartInput] = useState(() =>
    formatUtcInputValue(PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc),
  );
  const [customEndInput, setCustomEndInput] = useState(() =>
    formatUtcInputValue(PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc),
  );
  const [appliedCustomRange, setAppliedCustomRange] = useState({
    startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
    endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
  });
  const [customRangeError, setCustomRangeError] = useState(null);

  const [ledgerStatusFilter, setLedgerStatusFilter] = useState("all");
  const [standardIntervalsOnly, setStandardIntervalsOnly] = useState(false);

  const activePeriodMeta = useMemo(
    () =>
      CUMULATIVE_PERIOD_OPTIONS.find((opt) => opt.id === periodOptionId) ??
      CUMULATIVE_PERIOD_OPTIONS[0],
    [periodOptionId],
  );

  const activeQueryArgs = useMemo(() => {
    if (periodOptionId === "archive_full_span") {
      return {
        periodType: "custom",
        boundaryMode,
        referenceDateLocal: undefined,
        startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
        endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
      };
    }
    if (periodOptionId === "custom") {
      return {
        periodType: "custom",
        boundaryMode,
        referenceDateLocal: undefined,
        startTimeUtc: appliedCustomRange.startTimeUtc,
        endTimeUtc: appliedCustomRange.endTimeUtc,
      };
    }
    return {
      periodType: activePeriodMeta.periodType,
      boundaryMode,
      referenceDateLocal,
      startTimeUtc: undefined,
      endTimeUtc: undefined,
    };
  }, [
    periodOptionId,
    boundaryMode,
    referenceDateLocal,
    appliedCustomRange,
    activePeriodMeta,
  ]);

  const canQuery =
    Boolean(plantId) &&
    metersStatus === "success" &&
    Array.isArray(selectedMeterIds) &&
    selectedMeterIds.length > 0;

  const focusMeter = focusMeterId ? metersById[focusMeterId] ?? null : null;
  const isFocusMeterRegistered = Boolean(focusMeter);

  const consumption = usePeriodConsumption({
    plantId,
    meterIds: selectedMeterIds,
    parameterCode: CUMULATIVE_ENERGY_PARAMETER_CODE,
    periodType: activeQueryArgs.periodType,
    boundaryMode: activeQueryArgs.boundaryMode,
    referenceDateLocal: activeQueryArgs.referenceDateLocal,
    useLiveClock: false,
    startTimeUtc: activeQueryArgs.startTimeUtc,
    endTimeUtc: activeQueryArgs.endTimeUtc,
    isRegisteredMeter:
      selectedMeterIds.length === 1
        ? Boolean(metersById[selectedMeterIds[0]])
        : false,
    enabled: canQuery,
  });

  const ledgerWindow = useMemo(() => {
    if (activeQueryArgs.periodType === "custom") {
      return {
        startTimeUtc: activeQueryArgs.startTimeUtc,
        endTimeUtc: resolveArchiveLedgerEndUtc(activeQueryArgs.endTimeUtc),
      };
    }
    if (
      consumption.status === "success" &&
      consumption.data?.requestedStartUtc &&
      consumption.data?.requestedEndUtc
    ) {
      return {
        startTimeUtc: consumption.data.requestedStartUtc,
        endTimeUtc: consumption.data.requestedEndUtc,
      };
    }
    return { startTimeUtc: undefined, endTimeUtc: undefined };
  }, [activeQueryArgs, consumption.status, consumption.data]);

  const selectedLedgerStatuses = useMemo(() => {
    const match = LEDGER_STATUS_FILTERS.find(
      (item) => item.value === ledgerStatusFilter,
    );
    return match?.statuses;
  }, [ledgerStatusFilter]);

  const ledger = useCumulativeIntervals({
    plantId,
    meterId: focusMeterId,
    parameterCode: CUMULATIVE_ENERGY_PARAMETER_CODE,
    startTimeUtc: ledgerWindow.startTimeUtc,
    endTimeUtc: ledgerWindow.endTimeUtc,
    calculationStatuses: selectedLedgerStatuses,
    standardIntervalsOnly,
    limit: DEFAULT_CUMULATIVE_LEDGER_LIMIT,
    isRegisteredMeter: isFocusMeterRegistered,
    enabled:
      canQuery &&
      Boolean(focusMeterId) &&
      Boolean(ledgerWindow.startTimeUtc) &&
      Boolean(ledgerWindow.endTimeUtc),
  });

  function handleSelectPeriodOption(optionId) {
    setPeriodOptionId(optionId);
    setCustomRangeError(null);
    if (optionId === "archive_full_span") {
      setBoundaryMode("strict");
    }
  }

  function handleApplyCustomRange(event) {
    event.preventDefault();
    const startIso = parseUtcInputValue(customStartInput);
    const endIso = parseUtcInputValue(customEndInput);
    if (!startIso || !endIso) {
      setCustomRangeError("Both UTC start and end timestamps are required.");
      return;
    }
    if (Date.parse(startIso) >= Date.parse(endIso)) {
      setCustomRangeError("Start UTC timestamp must precede end UTC timestamp.");
      return;
    }
    setCustomRangeError(null);
    setAppliedCustomRange({ startTimeUtc: startIso, endTimeUtc: endIso });
  }

  const singleMeterData =
    consumption.status === "success" && consumption.mode === "single_meter"
      ? consumption.data
      : null;
  const multiMeterData =
    consumption.status === "success" && consumption.mode === "multi_meter"
      ? consumption.data
      : null;

  const isCadenceFilterSupported = Boolean(
    ledger.data?.standardIntervalFilteringSupported,
  );

  return (
    <section
      className="electricity-panel cumulative-energy-panel"
      aria-labelledby="cumulative-energy-title"
    >
      <div className="electricity-panel-heading">
        <div>
          <p className="electricity-kicker">
            CUMULATIVE ENERGY (kWh) · PERSISTED INTERVAL LEDGER
          </p>
          <h2 id="cumulative-energy-title">
            Cumulative energy consumption &amp; interval ledger
          </h2>
          <p className="panel-description">
            Calculated solely from persisted PostgreSQL{" "}
            <code>cumulative_register_intervals</code>. Missing boundaries and
            communication gaps are never extrapolated, prorated, or hidden.
          </p>
        </div>

        <button
          type="button"
          className="secondary-refresh-button"
          onClick={() => {
            consumption.refetch();
            ledger.refetch();
          }}
          disabled={!canQuery || consumption.status === "loading"}
        >
          <RefreshCw size={14} aria-hidden="true" />
          Refresh energy
        </button>
      </div>

      {periodOptionId === "archive_full_span" && (
        <div className="cumulative-archive-notice" role="note">
          <Clock size={15} aria-hidden="true" />
          <div>
            <strong>{archiveInfo.title}</strong>
            <span>
              {" "}
              ({archiveInfo.istRange} · <code>{archiveInfo.utcRange}</code>).{" "}
              {archiveInfo.note}
            </span>
          </div>
        </div>
      )}

      <div className="cumulative-controls-grid">
        <div className="cumulative-control-group">
          <span className="context-label">PERIOD SELECTION</span>
          <div
            className="measurement-options cumulative-period-pills"
            role="group"
            aria-label="Cumulative energy period selection"
          >
            {CUMULATIVE_PERIOD_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                aria-pressed={periodOptionId === option.id}
                className={periodOptionId === option.id ? "selected" : ""}
                onClick={() => handleSelectPeriodOption(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <div className="cumulative-control-group">
          <span className="context-label">BOUNDARY POLICY</span>
          <div
            className="measurement-options"
            role="group"
            aria-label="Boundary mode"
          >
            <button
              type="button"
              aria-pressed={boundaryMode === "strict"}
              className={boundaryMode === "strict" ? "selected" : ""}
              onClick={() => setBoundaryMode("strict")}
            >
              Strict
            </button>
            <button
              type="button"
              aria-pressed={boundaryMode === "observed_span"}
              className={boundaryMode === "observed_span" ? "selected" : ""}
              onClick={() => setBoundaryMode("observed_span")}
            >
              Observed span (partial)
            </button>
          </div>
        </div>

        {activeQueryArgs.periodType !== "custom" && (
          <label className="cumulative-ref-date">
            <span className="context-label">REFERENCE DATE (IST)</span>
            <input
              type="date"
              value={referenceDateLocal}
              onChange={(event) => setReferenceDateLocal(event.target.value)}
            />
          </label>
        )}
      </div>

      {periodOptionId === "custom" && (
        <form className="custom-window-form" onSubmit={handleApplyCustomRange}>
          <label>
            <span>Start (UTC)</span>
            <input
              type="datetime-local"
              step="1"
              value={customStartInput}
              onChange={(event) => setCustomStartInput(event.target.value)}
            />
          </label>
          <label>
            <span>End (UTC)</span>
            <input
              type="datetime-local"
              step="1"
              value={customEndInput}
              onChange={(event) => setCustomEndInput(event.target.value)}
            />
          </label>
          <button type="submit" className="apply-window-button">
            Apply UTC span
          </button>
          {!isPlant2011 && (
            <small className="panel-description">
              Custom UTC queries evaluate persisted data without assuming archive
              dates.
            </small>
          )}
        </form>
      )}

      {customRangeError && (
        <div
          className="performance-status-banner is-warning window-error-banner"
          role="alert"
        >
          <AlertCircle size={15} aria-hidden="true" />
          <span>{customRangeError}</span>
        </div>
      )}

      {!canQuery && (
        <div className="performance-status-banner is-unconfigured" role="status">
          <strong>Select an active plant and meter</strong>
          <span>
            Choose one or more registered {plantName} meters above to load period
            cumulative consumption and the interval ledger.
          </span>
        </div>
      )}

      {canQuery && consumption.status === "loading" && (
        <div
          className="performance-status-banner is-loading"
          role="status"
          aria-live="polite"
        >
          <strong>Loading cumulative energy consumption</strong>
          <span>
            Querying backend cumulative intervals for {selectedMeterIds.length}{" "}
            meter{selectedMeterIds.length === 1 ? "" : "s"}…
          </span>
        </div>
      )}

      {canQuery && consumption.status === "not_configured" && (
        <div className="performance-status-banner is-empty" role="status">
          <strong>
            Meter #{selectedMeterIds[0]}{" "}
            {metersById[selectedMeterIds[0]]?.meterName ?? ""} is excluded from
            official energy KPIs
          </strong>
          <span>
            {consumption.error?.message ||
              "This registered meter has no cumulative energy_consumption configuration."}
          </span>
        </div>
      )}

      {canQuery && consumption.status === "error" && (
        <div className="performance-status-banner is-error" role="alert">
          <div className="performance-status-copy">
            <strong>Unable to load cumulative consumption</strong>
            <span>{consumption.error?.message}</span>
          </div>
          <button
            type="button"
            className="performance-retry-button"
            onClick={consumption.refetch}
          >
            Retry
          </button>
        </div>
      )}

      {singleMeterData && (
        <div className="cumulative-summary-card">
          <div className="cumulative-summary-top">
            <div>
              <span className="context-label">
                SINGLE-METER CONSUMPTION · #{singleMeterData.meterId}{" "}
                {singleMeterData.meterName}
              </span>
              <div className="cumulative-value-row">
                <strong className="cumulative-value-figure">
                  {formatConsumptionKwh(
                    singleMeterData.consumptionKwh,
                    singleMeterData.unitSymbol || "kWh",
                  )}
                </strong>
                <StatusBadge
                  status={singleMeterData.status}
                  isContinuousVerified={singleMeterData.isContinuousVerified}
                  hasGapIntervals={singleMeterData.hasGapIntervals}
                />
              </div>
            </div>

            <dl className="cumulative-meta-grid">
              <div>
                <dt>Coverage</dt>
                <dd>
                  {formatCoveragePercent(singleMeterData.coverageRatio)} (
                  {formatDurationSeconds(singleMeterData.coveredSeconds)} of{" "}
                  {formatDurationSeconds(singleMeterData.expectedSeconds)})
                </dd>
              </div>
              <div>
                <dt>Continuity &amp; gaps</dt>
                <dd>
                  {singleMeterData.isContinuousVerified
                    ? "Verified contiguous"
                    : "Continuity unverified"}{" "}
                  · {singleMeterData.gapIntervalCount} gap(s) (
                  {formatDurationSeconds(singleMeterData.gapSecondsTotal)})
                </dd>
              </div>
              <div>
                <dt>Expected cadence</dt>
                <dd>
                  {singleMeterData.cadenceStatus === "configured"
                    ? `${singleMeterData.expectedIntervalSeconds}s`
                    : "Unconfigured (NULL)"}
                </dd>
              </div>
              <div>
                <dt>Diagnostic</dt>
                <dd>
                  <code>{singleMeterData.diagnosticCode}</code>
                </dd>
              </div>
            </dl>
          </div>

          <p className="cumulative-reason-text">{singleMeterData.reason}</p>

          <div className="cumulative-trace-strip">
            <span>
              Requested IST:{" "}
              {formatTimestamp(singleMeterData.requestedStartUtc)} to{" "}
              {formatTimestamp(singleMeterData.requestedEndUtc)}
            </span>
            {singleMeterData.actualStartUtc && singleMeterData.actualEndUtc && (
              <span>
                Actual span: {formatTimestamp(singleMeterData.actualStartUtc)} to{" "}
                {formatTimestamp(singleMeterData.actualEndUtc)}
              </span>
            )}
            {singleMeterData.latestAvailableSampleUtc && (
              <span>
                Latest stored reading:{" "}
                {formatTimestamp(singleMeterData.latestAvailableSampleUtc)}
              </span>
            )}
          </div>

          <WarningChips warnings={singleMeterData.qualityWarnings} />
        </div>
      )}

      {multiMeterData && (
        <div className="cumulative-multi-container">
          <div className="cumulative-multi-cards">
            <article className="cumulative-summary-card is-blocked-plant">
              <div className="cumulative-card-title-row">
                <span className="context-label">PLANT-WIDE TOTAL (kWh)</span>
                <span className="cumulative-status-badge is-unavailable">
                  <Lock size={11} aria-hidden="true" /> Blocked · Pending SLD
                </span>
              </div>
              <strong className="cumulative-value-figure is-muted">
                {formatConsumptionKwh(multiMeterData.plantTotalKwh, "kWh")}
              </strong>
              <p className="cumulative-reason-text">
                {multiMeterData.plantTotalReason} (
                <code>{multiMeterData.plantTotalStatus}</code>)
              </p>
            </article>

            <article className="cumulative-summary-card">
              <div className="cumulative-card-title-row">
                <span className="context-label">
                  SELECTED-METER SUM ({multiMeterData.requestedMeterCount}{" "}
                  METERS · UNVERIFIED HIERARCHY)
                </span>
                <StatusBadge
                  status={multiMeterData.selectedMetersTotalStatus}
                  isContinuousVerified={
                    multiMeterData.selectedMetersIsContinuousVerified
                  }
                  hasGapIntervals={multiMeterData.selectedMetersHasGapIntervals}
                />
              </div>
              <strong className="cumulative-value-figure">
                {formatConsumptionKwh(
                  multiMeterData.selectedMetersTotalKwh,
                  "kWh",
                )}
              </strong>
              <p className="cumulative-reason-text">
                Complete: {multiMeterData.completeCount} · Partial:{" "}
                {multiMeterData.partialCount} · Unavailable:{" "}
                {multiMeterData.unavailableCount}.{" "}
                {multiMeterData.selectedMetersTotalNote}
              </p>
              <WarningChips
                warnings={multiMeterData.selectedMetersQualityWarnings}
              />
            </article>
          </div>

          <div className="meter-table-scroll comparison-table-wrap">
            <table className="meter-table comparison-table cumulative-table">
              <thead>
                <tr>
                  <th>Meter</th>
                  <th>Status</th>
                  <th>Consumption</th>
                  <th>Coverage</th>
                  <th>Gaps / Skipped</th>
                  <th>Diagnostic &amp; Warnings</th>
                </tr>
              </thead>
              <tbody>
                {multiMeterData.meters.map((item) => (
                  <tr key={item.meterId}>
                    <td>
                      #{item.meterId} · {item.meterName}
                    </td>
                    <td>
                      <StatusBadge
                        status={item.status}
                        isContinuousVerified={item.isContinuousVerified}
                        hasGapIntervals={item.hasGapIntervals}
                      />
                    </td>
                    <td>
                      <strong>
                        {formatConsumptionKwh(
                          item.consumptionKwh,
                          item.unitSymbol || "kWh",
                        )}
                      </strong>
                    </td>
                    <td>
                      {formatCoveragePercent(item.coverageRatio)}
                      {item.actualStartUtc && item.actualEndUtc && (
                        <small className="cumulative-cell-sub">
                          {formatTimestamp(item.actualStartUtc)} →{" "}
                          {formatTimestamp(item.actualEndUtc)}
                        </small>
                      )}
                    </td>
                    <td>
                      {item.gapIntervalCount} gap (
                      {formatDurationSeconds(item.gapSecondsTotal)}) ·{" "}
                      {item.skippedInvalidSampleCount} skipped
                    </td>
                    <td>
                      <code>{item.diagnosticCode}</code>
                      <small className="cumulative-cell-sub">{item.reason}</small>
                      <WarningChips warnings={item.qualityWarnings} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="cumulative-ledger-section">
        <div className="electricity-panel-heading cumulative-ledger-header">
          <div>
            <p className="electricity-kicker">
              FOCUS METER INTERVAL LEDGER · KEYSET CURSOR (100 / PAGE)
            </p>
            <h3>
              {focusMeter
                ? `Interval ledger — #${focusMeter.meterId} ${focusMeter.meterName}`
                : "Interval ledger"}
            </h3>
          </div>

          <div className="cumulative-ledger-controls">
            <label>
              <span>Calculation status</span>
              <select
                aria-label="Filter interval ledger by calculation status"
                value={ledgerStatusFilter}
                onChange={(event) => setLedgerStatusFilter(event.target.value)}
              >
                {LEDGER_STATUS_FILTERS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label
              className="cumulative-standard-toggle"
              title={
                isCadenceFilterSupported
                  ? "Show only intervals matching configured expected cadence"
                  : "Disabled: expected interval cadence is unconfigured (NULL)"
              }
            >
              <input
                type="checkbox"
                checked={standardIntervalsOnly}
                disabled={!isCadenceFilterSupported}
                onChange={(event) =>
                  setStandardIntervalsOnly(event.target.checked)
                }
              />
              <span>
                Standard intervals only
                {!isCadenceFilterSupported && " (unavailable · NULL cadence)"}
              </span>
            </label>
          </div>
        </div>

        {ledger.status === "loading" && (
          <div
            className="performance-status-banner is-loading"
            role="status"
            aria-live="polite"
          >
            <strong>Loading interval ledger</strong>
            <span>
              Fetching up to {DEFAULT_CUMULATIVE_LEDGER_LIMIT} persisted
              cumulative intervals…
            </span>
          </div>
        )}

        {ledger.status === "not_configured" && (
          <div className="performance-status-banner is-empty" role="status">
            <strong>No cumulative interval ledger for #{focusMeterId}</strong>
            <span>
              This meter is excluded/unconfigured for{" "}
              <code>energy_consumption</code> intervals.
            </span>
          </div>
        )}

        {ledger.status === "cadence_unsupported" && (
          <div className="performance-status-banner is-warning" role="alert">
            <strong>Standard-interval filtering is unsupported</strong>
            <span>{ledger.error?.message}</span>
          </div>
        )}

        {ledger.status === "error" && (
          <div className="performance-status-banner is-error" role="alert">
            <div className="performance-status-copy">
              <strong>Unable to load interval ledger</strong>
              <span>{ledger.error?.message}</span>
            </div>
            <button
              type="button"
              className="performance-retry-button"
              onClick={ledger.refetch}
            >
              Retry
            </button>
          </div>
        )}

        {ledger.status === "empty" && ledger.data && (
          <div className="performance-status-banner is-empty" role="status">
            <strong>No intervals matched in this window</strong>
            <span>
              No persisted cumulative intervals were found for #{focusMeterId} (
              <code>cadence_status={ledger.data.cadenceStatus}</code>).
            </span>
          </div>
        )}

        {ledger.data && ledger.data.intervals.length > 0 && (
          <>
            <div className="cumulative-trace-strip">
              <span>
                <Database size={12} aria-hidden="true" /> Loaded{" "}
                {ledger.data.returnedCount} interval(s)
              </span>
              <span>
                Cadence: <code>{ledger.data.cadenceStatus}</code> (
                {ledger.data.expectedIntervalSeconds
                  ? `${ledger.data.expectedIntervalSeconds}s`
                  : "expected_interval_seconds=NULL"}
                )
              </span>
              <span>
                Observed durations:{" "}
                {ledger.data.observedDurationsSeconds.length > 0
                  ? ledger.data.observedDurationsSeconds
                      .map((s) => formatDurationSeconds(s))
                      .join(", ")
                  : "—"}
              </span>
              <span>
                Peak standard delta:{" "}
                {ledger.data.peakStandardIntervalDelta !== null
                  ? formatConsumptionKwh(
                      ledger.data.peakStandardIntervalDelta,
                      ledger.data.unitSymbol,
                    )
                  : "Unavailable (unconfigured cadence)"}
              </span>
            </div>

            <WarningChips warnings={ledger.data.qualityWarnings} />

            <div className="meter-table-scroll comparison-table-wrap">
              <table className="meter-table comparison-table cumulative-table">
                <thead>
                  <tr>
                    <th>Interval end (IST / UTC)</th>
                    <th>Duration</th>
                    <th>Register readings</th>
                    <th>Delta</th>
                    <th>Classification &amp; rate KPI</th>
                    <th>Diagnostic &amp; traceability</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.data.intervals.map((row) => {
                    const clsBadge = classifyIntervalBadge(
                      row.intervalClassification,
                    );
                    return (
                      <tr key={row.intervalId}>
                        <td>
                          <strong>{formatTimestamp(row.intervalEndUtc)}</strong>
                          <small className="cumulative-cell-sub">
                            {row.intervalStartUtc
                              ? `${row.intervalStartUtc} → ${row.intervalEndUtc}`
                              : `No baseline · ${row.intervalEndUtc}`}
                          </small>
                        </td>
                        <td>{formatDurationSeconds(row.durationSeconds)}</td>
                        <td>
                          {row.previousValue !== null
                            ? formatNumber(row.previousValue, 2)
                            : "—"}
                          {" → "}
                          {row.currentValue !== null
                            ? formatNumber(row.currentValue, 2)
                            : "—"}
                        </td>
                        <td>
                          <strong>
                            {formatConsumptionKwh(
                              row.consumptionDelta,
                              row.unitSymbol,
                            )}
                          </strong>
                        </td>
                        <td>
                          <span
                            className={`cumulative-status-badge is-${clsBadge.tone}`}
                          >
                            {clsBadge.label}
                          </span>
                          <small className="cumulative-cell-sub">
                            Status: <code>{row.calculationStatus}</code> · Rate
                            KPI: {row.isUsableForRateKpi ? "Yes" : "No"}
                          </small>
                        </td>
                        <td>
                          <code>{row.diagnosticCode}</code>
                          <small className="cumulative-cell-sub">
                            Samples: {row.previousSampleId ?? "—"}→
                            {row.currentSampleId ?? "—"} · Obs:{" "}
                            {row.previousObservationId ?? "—"}→
                            {row.currentObservationId ?? "—"} · Job:{" "}
                            {row.ingestionJobId ?? "—"}
                          </small>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {ledger.appendError && (
              <div
                className="performance-status-banner is-error window-error-banner"
                role="alert"
              >
                <div className="performance-status-copy">
                  <strong>Failed to load next ledger page</strong>
                  <span>{ledger.appendError.message}</span>
                </div>
                <button
                  type="button"
                  className="performance-retry-button"
                  onClick={ledger.loadMore}
                >
                  Retry page
                </button>
              </div>
            )}

            <div className="cumulative-ledger-footer">
              <span>
                Showing {ledger.data.returnedCount} interval(s) · Pagination:{" "}
                <code>{ledger.data.paginationMode}</code>
              </span>
              {ledger.data.hasMore && ledger.data.nextCursor ? (
                <button
                  type="button"
                  className="secondary-refresh-button"
                  disabled={ledger.isLoadingMore}
                  onClick={ledger.loadMore}
                >
                  {ledger.isLoadingMore
                    ? "Loading next 100…"
                    : `Load ${DEFAULT_CUMULATIVE_LEDGER_LIMIT} more intervals`}
                </button>
              ) : (
                <span className="context-label">End of window</span>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

export default CumulativeEnergySection;
