import { useMemo, useState } from "react";
import { AlertTriangle, Clock, Database, Lock, RefreshCw } from "lucide-react";
import { DEFAULT_CUMULATIVE_LEDGER_LIMIT } from "../../api/telemetry";
import {
  useCumulativeConsumption,
  useCumulativeIntervals,
} from "../../hooks/useCumulativeEnergy";
import {
  classifyIntervalBadge,
  describeQualityWarningCode,
  formatCoveragePercent,
  formatDurationSeconds,
  LEDGER_STATUS_FILTERS,
  resolveConsumptionBadgeState,
} from "../../utils/cumulativeEnergyDashboard";
import { formatNumber, formatTimestamp } from "../../utils/formatters";
import { formatUtcInputValue, parseUtcInputValue } from "../../utils/plant2011Dashboard";
import {
  assessWaterSelectionDoubleCounting,
  formatWaterValue,
  resolveWaterLedgerEndUtc,
  WATER_CUMULATIVE_PERIOD_OPTIONS,
  WATER_SYNTHETIC_SPAN,
  WATER_TOTAL_VOLUME_PARAMETER_CODE,
} from "../../utils/waterDashboard";

function WarningChips({ warnings }) {
  if (!Array.isArray(warnings) || warnings.length === 0) {
    return null;
  }
  return (
    <div className="water-warning-chips" aria-label="Water cumulative quality warnings">
      {warnings.map((code) => (
        <span className="water-warning-chip" key={code} title={code}>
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
    <span className={`water-cum-badge is-${badge.tone}`}>
      {badge.label}
    </span>
  );
}

function CumulativeWaterSection({
  plantId,
  plantName,
  isSimulatedPlant = false,
  selectedMeterIds = [],
  focusMeterId = "",
  metersById = {},
  metersStatus = "idle",
}) {
  const [periodOptionId, setPeriodOptionId] = useState("archive_30d_complete");
  const [boundaryMode, setBoundaryMode] = useState("strict");
  const [referenceDateLocal, setReferenceDateLocal] = useState(
    WATER_SYNTHETIC_SPAN.defaultReferenceDateLocal,
  );
  const [customStartInput, setCustomStartInput] = useState(() =>
    formatUtcInputValue(WATER_SYNTHETIC_SPAN.startTimeUtc),
  );
  const [customEndInput, setCustomEndInput] = useState(() =>
    formatUtcInputValue(WATER_SYNTHETIC_SPAN.completeConsumptionEndUtc),
  );
  const [appliedCustomRange, setAppliedCustomRange] = useState({
    startTimeUtc: WATER_SYNTHETIC_SPAN.startTimeUtc,
    endTimeUtc: WATER_SYNTHETIC_SPAN.completeConsumptionEndUtc,
  });
  const [customRangeError, setCustomRangeError] = useState(null);

  const [ledgerStatusFilter, setLedgerStatusFilter] = useState("all");
  const [standardIntervalsOnly, setStandardIntervalsOnly] = useState(false);

  const activePeriodMeta = useMemo(
    () =>
      WATER_CUMULATIVE_PERIOD_OPTIONS.find((opt) => opt.id === periodOptionId) ??
      WATER_CUMULATIVE_PERIOD_OPTIONS[0],
    [periodOptionId],
  );

  const activeQueryArgs = useMemo(() => {
    if (periodOptionId === "archive_30d_complete") {
      return {
        periodType: "custom",
        boundaryMode,
        referenceDateLocal: undefined,
        startTimeUtc: WATER_SYNTHETIC_SPAN.startTimeUtc,
        endTimeUtc: WATER_SYNTHETIC_SPAN.completeConsumptionEndUtc,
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

  const doubleCountingRisk = useMemo(
    () =>
      assessWaterSelectionDoubleCounting({
        selectedMeterIds,
        metersById,
      }),
    [selectedMeterIds, metersById],
  );

  const consumption = useCumulativeConsumption({
    utilityType: "water",
    plantId,
    meterIds: selectedMeterIds,
    parameterCode: WATER_TOTAL_VOLUME_PARAMETER_CODE,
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
        endTimeUtc: resolveWaterLedgerEndUtc(activeQueryArgs.endTimeUtc),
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
    parameterCode: WATER_TOTAL_VOLUME_PARAMETER_CODE,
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
    const meta = WATER_CUMULATIVE_PERIOD_OPTIONS.find((item) => item.id === optionId);
    if (meta?.defaultBoundaryMode) {
      setBoundaryMode(meta.defaultBoundaryMode);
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
      className="water-panel water-cumulative-panel"
      aria-labelledby="water-cumulative-title"
    >
      <div className="water-panel-heading">
        <div>
          <p className="water-kicker">
            CUMULATIVE TOTALIZER VOLUME (KL) · PERSISTED 900s INTERVAL LEDGER
          </p>
          <h2 id="water-cumulative-title">
            Cumulative water consumption &amp; interval ledger
          </h2>
          <p className="water-panel-description">
            Derived strictly from persisted PostgreSQL{" "}
            <code>cumulative_register_intervals</code> (<code>total_volume</code> in{" "}
            <code>KL</code>, <code>900s</code> cadence). Missing boundaries and gaps
            are never interpolated or prorated.
          </p>
        </div>

        <button
          type="button"
          className="water-action-button"
          onClick={() => {
            consumption.refetch();
            ledger.refetch();
          }}
          disabled={
            !canQuery ||
            consumption.status === "loading" ||
            ledger.status === "loading"
          }
        >
          <RefreshCw size={14} aria-hidden="true" />
          Refresh water intervals
        </button>
      </div>

      {isSimulatedPlant && (
        <div className="water-archive-notice" role="note">
          <Clock size={15} aria-hidden="true" />
          <div>
            <strong>
              Simulated 30-day dataset ·{" "}
              {formatTimestamp(WATER_SYNTHETIC_SPAN.firstSampleUtc)} to{" "}
              {formatTimestamp(WATER_SYNTHETIC_SPAN.lastSampleUtc)}
            </strong>{" "}
            (<code>{WATER_SYNTHETIC_SPAN.firstSampleUtc}</code> to{" "}
            <code>{WATER_SYNTHETIC_SPAN.lastSampleUtc}</code>; final IST day ends
            at <code>23:45 IST</code> so strict next-day{" "}
            <code>00:00 IST</code> requires <code>observed_span</code> on{" "}
            <code>2026-12-24</code>).
          </div>
        </div>
      )}

      {doubleCountingRisk.hasOverlap && (
        <div className="water-status-banner is-warning" role="alert">
          <div className="water-status-copy">
            <strong>
              <AlertTriangle size={14} aria-hidden="true" />{" "}
              {doubleCountingRisk.title}
            </strong>
            <span>
              {doubleCountingRisk.message} Use{" "}
              <strong>Fresh Incomers (M01 + M02)</strong> or{" "}
              <strong>Gross Consumers (M03 + M04 + M05)</strong> cohorts when
              summing across meters.
            </span>
          </div>
        </div>
      )}

      <div className="water-cumulative-controls">
        <div className="water-control-group">
          <span className="water-context-label">CUMULATIVE PERIOD</span>
          <div
            className="water-pill-group"
            role="group"
            aria-label="Water cumulative consumption period"
          >
            {WATER_CUMULATIVE_PERIOD_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                aria-pressed={periodOptionId === option.id}
                className={
                  periodOptionId === option.id ? "water-pill is-active" : "water-pill"
                }
                onClick={() => handleSelectPeriodOption(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <div className="water-control-group">
          <span className="water-context-label">BOUNDARY POLICY</span>
          <div
            className="water-pill-group"
            role="group"
            aria-label="Water cumulative boundary policy"
          >
            <button
              type="button"
              aria-pressed={boundaryMode === "strict"}
              className={
                boundaryMode === "strict" ? "water-pill is-active" : "water-pill"
              }
              onClick={() => setBoundaryMode("strict")}
            >
              Strict boundaries
            </button>
            <button
              type="button"
              aria-pressed={boundaryMode === "observed_span"}
              className={
                boundaryMode === "observed_span"
                  ? "water-pill is-active"
                  : "water-pill"
              }
              onClick={() => setBoundaryMode("observed_span")}
            >
              Observed span (partial)
            </button>
          </div>
        </div>

        {activePeriodMeta.periodType !== "custom" && (
          <label className="water-date-input-group">
            <span className="water-context-label">REFERENCE DATE (IST)</span>
            <input
              type="date"
              value={referenceDateLocal}
              onChange={(event) => setReferenceDateLocal(event.target.value)}
            />
          </label>
        )}
      </div>

      <p className="water-panel-description">
        {activePeriodMeta.description} Target plant: <strong>{plantName}</strong>.
      </p>

      {periodOptionId === "custom" && (
        <form className="water-custom-window-form" onSubmit={handleApplyCustomRange}>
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
          <button type="submit" className="water-apply-button">
            Apply UTC cumulative range
          </button>
        </form>
      )}

      {customRangeError && (
        <div className="water-status-banner is-error" role="alert">
          <div className="water-status-copy">
            <strong>Invalid cumulative range</strong>
            <span>{customRangeError}</span>
          </div>
        </div>
      )}

      {!canQuery && (
        <div className="water-status-banner is-empty" role="status">
          <div className="water-status-copy">
            <strong>Select at least one registered Water meter</strong>
            <span>
              Choose a meter above to compute persisted <code>total_volume</code>{" "}
              consumption in <code>KL</code> and inspect the interval ledger.
            </span>
          </div>
        </div>
      )}

      {canQuery && consumption.status === "loading" && (
        <div
          className="water-status-banner is-loading"
          role="status"
          aria-live="polite"
        >
          <div className="water-status-copy">
            <strong>Loading cumulative water consumption</strong>
            <span>
              Querying persisted <code>total_volume</code> intervals for{" "}
              {selectedMeterIds.length} meter
              {selectedMeterIds.length === 1 ? "" : "s"}…
            </span>
          </div>
        </div>
      )}

      {canQuery && consumption.status === "not_configured" && (
        <div className="water-status-banner is-empty" role="status">
          <div className="water-status-copy">
            <strong>
              Meter #{selectedMeterIds[0]} has no cumulative total_volume setup
            </strong>
            <span>
              {consumption.error?.message ||
                "No cumulative register configuration exists for this meter."}
            </span>
          </div>
        </div>
      )}

      {canQuery && consumption.status === "error" && (
        <div className="water-status-banner is-error" role="alert">
          <div className="water-status-copy">
            <strong>Unable to load cumulative water consumption</strong>
            <span>{consumption.error?.message}</span>
          </div>
          <button
            type="button"
            className="water-retry-button"
            onClick={consumption.refetch}
          >
            Retry
          </button>
        </div>
      )}

      {singleMeterData && (
        <div className="water-cum-card">
          <div className="water-cum-card-top">
            <div>
              <span className="water-context-label">
                SINGLE-METER CONSUMPTION · #{singleMeterData.meterId}{" "}
                {singleMeterData.meterName}
              </span>
              <div className="water-cum-value-row">
                <strong className="water-cum-figure">
                  {formatWaterValue(
                    singleMeterData.consumptionValue,
                    singleMeterData.unitSymbol || "KL",
                  )}
                </strong>
                <StatusBadge
                  status={singleMeterData.status}
                  isContinuousVerified={singleMeterData.isContinuousVerified}
                  hasGapIntervals={singleMeterData.hasGapIntervals}
                />
              </div>
            </div>

            <dl className="water-cum-meta-grid">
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
                    ? `${singleMeterData.expectedIntervalSeconds}s (15 min)`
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

          <p className="water-cum-reason">{singleMeterData.reason}</p>

          <div className="water-cum-trace">
            <span>
              Requested IST: {formatTimestamp(singleMeterData.requestedStartUtc)}{" "}
              to {formatTimestamp(singleMeterData.requestedEndUtc)}
            </span>
            {singleMeterData.actualStartUtc && singleMeterData.actualEndUtc && (
              <span>
                Actual span: {formatTimestamp(singleMeterData.actualStartUtc)} to{" "}
                {formatTimestamp(singleMeterData.actualEndUtc)}
              </span>
            )}
            {singleMeterData.latestAvailableSampleUtc && (
              <span>
                Latest reading:{" "}
                {formatTimestamp(singleMeterData.latestAvailableSampleUtc)}
              </span>
            )}
          </div>

          <WarningChips warnings={singleMeterData.qualityWarnings} />
        </div>
      )}

      {multiMeterData && (
        <div className="water-cum-multi">
          <div className="water-cum-multi-cards">
            <article className="water-cum-card is-blocked-plant">
              <div className="water-cum-card-title-row">
                <span className="water-context-label">
                  PLANT-WIDE WATER TOTAL (KL)
                </span>
                <span className="water-cum-badge is-unavailable">
                  <Lock size={11} aria-hidden="true" /> Blocked · Pending SLD
                </span>
              </div>
              <strong className="water-cum-figure is-muted">
                {formatWaterValue(
                  multiMeterData.plantTotalValue,
                  multiMeterData.unitSymbol || "KL",
                )}
              </strong>
              <p className="water-cum-reason">
                {multiMeterData.plantTotalReason} (
                <code>{multiMeterData.plantTotalStatus}</code>)
              </p>
            </article>

            <article className="water-cum-card">
              <div className="water-cum-card-title-row">
                <span className="water-context-label">
                  SELECTED-METER SUM ({multiMeterData.requestedMeterCount}{" "}
                  METERS · NO HIERARCHY DEDUPLICATION)
                </span>
                <StatusBadge
                  status={multiMeterData.selectedMetersTotalStatus}
                  isContinuousVerified={
                    multiMeterData.selectedMetersIsContinuousVerified
                  }
                  hasGapIntervals={multiMeterData.selectedMetersHasGapIntervals}
                />
              </div>
              <strong className="water-cum-figure">
                {formatWaterValue(
                  multiMeterData.selectedMetersTotalValue,
                  multiMeterData.unitSymbol || "KL",
                )}
              </strong>
              <p className="water-cum-reason">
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

          <div className="water-table-scroll">
            <table className="water-data-table">
              <thead>
                <tr>
                  <th>Meter</th>
                  <th>Status</th>
                  <th>Consumption ({multiMeterData.unitSymbol || "KL"})</th>
                  <th>Coverage</th>
                  <th>Gaps / Skipped</th>
                  <th>Diagnostic &amp; Warnings</th>
                </tr>
              </thead>
              <tbody>
                {multiMeterData.meters.map((item) => (
                  <tr key={item.meterId}>
                    <td>
                      <strong>#{item.meterId}</strong>
                      <small className="water-cell-sub">{item.meterName}</small>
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
                        {formatWaterValue(
                          item.consumptionValue,
                          item.unitSymbol || "KL",
                        )}
                      </strong>
                    </td>
                    <td>
                      {formatCoveragePercent(item.coverageRatio)}
                      {item.actualStartUtc && item.actualEndUtc && (
                        <small className="water-cell-sub">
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
                      <small className="water-cell-sub">{item.reason}</small>
                      <WarningChips warnings={item.qualityWarnings} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="water-ledger-section">
        <div className="water-panel-heading water-ledger-header">
          <div>
            <p className="water-kicker">
              FOCUS METER INTERVAL LEDGER · KEYSET CURSOR (100 / PAGE)
            </p>
            <h3>
              {focusMeter
                ? `Interval ledger — #${focusMeter.meterId} ${focusMeter.meterName}`
                : "Interval ledger"}
            </h3>
          </div>

          <div className="water-ledger-controls">
            <label>
              <span>Calculation status</span>
              <select
                aria-label="Filter Water interval ledger by calculation status"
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

            <label className="water-standard-toggle">
              <input
                type="checkbox"
                checked={standardIntervalsOnly}
                disabled={ledger.data !== null && !isCadenceFilterSupported}
                onChange={(event) =>
                  setStandardIntervalsOnly(event.target.checked)
                }
              />
              <span>Standard 900s intervals only</span>
            </label>
          </div>
        </div>

        {ledger.status === "loading" && (
          <div
            className="water-status-banner is-loading"
            role="status"
            aria-live="polite"
          >
            <div className="water-status-copy">
              <strong>Loading Water interval ledger</strong>
              <span>
                Fetching up to {DEFAULT_CUMULATIVE_LEDGER_LIMIT} persisted{" "}
                <code>total_volume</code> intervals…
              </span>
            </div>
          </div>
        )}

        {ledger.status === "not_configured" && (
          <div className="water-status-banner is-empty" role="status">
            <div className="water-status-copy">
              <strong>No cumulative interval ledger for #{focusMeterId}</strong>
              <span>
                No persisted <code>total_volume</code> cumulative intervals exist
                for this meter.
              </span>
            </div>
          </div>
        )}

        {ledger.status === "cadence_unsupported" && (
          <div className="water-status-banner is-warning" role="alert">
            <div className="water-status-copy">
              <strong>Standard-interval filtering unsupported</strong>
              <span>{ledger.error?.message}</span>
            </div>
          </div>
        )}

        {ledger.status === "error" && (
          <div className="water-status-banner is-error" role="alert">
            <div className="water-status-copy">
              <strong>Unable to load Water interval ledger</strong>
              <span>{ledger.error?.message}</span>
            </div>
            <button
              type="button"
              className="water-retry-button"
              onClick={ledger.refetch}
            >
              Retry
            </button>
          </div>
        )}

        {ledger.status === "empty" && ledger.data && (
          <div className="water-status-banner is-empty" role="status">
            <div className="water-status-copy">
              <strong>No Water intervals matched in this window</strong>
              <span>
                No persisted <code>total_volume</code> intervals matched for #
                {focusMeterId} (<code>cadence_status={ledger.data.cadenceStatus}</code>).
              </span>
            </div>
          </div>
        )}

        {ledger.data && ledger.data.intervals.length > 0 && (
          <>
            <div className="water-cum-trace">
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
                Peak 15m delta:{" "}
                {ledger.data.peakStandardIntervalDelta !== null
                  ? formatWaterValue(
                      ledger.data.peakStandardIntervalDelta,
                      ledger.data.unitSymbol || "KL",
                    )
                  : "Unavailable"}
              </span>
            </div>

            <WarningChips warnings={ledger.data.qualityWarnings} />

            <div className="water-table-scroll water-ledger-scroll">
              <table className="water-data-table">
                <thead>
                  <tr>
                    <th>Interval end (IST / UTC)</th>
                    <th>Duration</th>
                    <th>Totalizer readings ({ledger.data.unitSymbol || "KL"})</th>
                    <th>Delta ({ledger.data.unitSymbol || "KL"})</th>
                    <th>Classification &amp; status</th>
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
                          <small className="water-cell-sub">
                            {row.intervalStartUtc
                              ? `${row.intervalStartUtc} → ${row.intervalEndUtc}`
                              : `No baseline · ${row.intervalEndUtc}`}
                          </small>
                        </td>
                        <td>{formatDurationSeconds(row.durationSeconds)}</td>
                        <td>
                          {row.previousValue !== null
                            ? formatNumber(row.previousValue, 3)
                            : "—"}
                          {" → "}
                          {row.currentValue !== null
                            ? formatNumber(row.currentValue, 3)
                            : "—"}
                        </td>
                        <td>
                          <strong>
                            {formatWaterValue(
                              row.consumptionDelta,
                              row.unitSymbol || "KL",
                            )}
                          </strong>
                        </td>
                        <td>
                          <span className={`water-cum-badge is-${clsBadge.tone}`}>
                            {clsBadge.label}
                          </span>
                          <small className="water-cell-sub">
                            Status: <code>{row.calculationStatus}</code>
                          </small>
                        </td>
                        <td>
                          <code>{row.diagnosticCode}</code>
                          <small className="water-cell-sub">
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
              <div className="water-status-banner is-error" role="alert">
                <div className="water-status-copy">
                  <strong>Failed to load next Water ledger page</strong>
                  <span>{ledger.appendError.message}</span>
                </div>
                <button
                  type="button"
                  className="water-retry-button"
                  onClick={ledger.loadMore}
                >
                  Retry page
                </button>
              </div>
            )}

            <div className="water-ledger-footer">
              <span>
                Showing {ledger.data.returnedCount} interval(s) · Pagination:{" "}
                <code>{ledger.data.paginationMode}</code>
              </span>
              {ledger.data.hasMore && ledger.data.nextCursor ? (
                <button
                  type="button"
                  className="water-action-button"
                  disabled={ledger.isLoadingMore}
                  onClick={ledger.loadMore}
                >
                  {ledger.isLoadingMore
                    ? "Loading next 100…"
                    : `Load ${DEFAULT_CUMULATIVE_LEDGER_LIMIT} more intervals`}
                </button>
              ) : (
                <span className="water-context-label">End of window</span>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

export default CumulativeWaterSection;
