import { useState } from "react";
import { AlertCircle, ArrowRight, RefreshCw, Zap } from "lucide-react";
import { APPROVED_PLANT_2011_PARAMETERS } from "../../api/telemetry";
import { formatTimestamp } from "../../utils/formatters";
import { formatOverviewParameterRange } from "../../utils/overviewElectricity";
import { formatTelemetryValue } from "../../utils/telemetryChart";

const COMPACT_ROW_LIMIT = 6;

function OverviewElectricitySection({
  status,
  plantId,
  plantLabel,
  summary,
  error,
  onRetry,
  onOpenElectricity,
}) {
  const [showAllMeters, setShowAllMeters] = useState(false);

  const meterRows = summary?.meterRows ?? [];
  const visibleRows = showAllMeters
    ? meterRows
    : meterRows.slice(0, COMPACT_ROW_LIMIT);

  return (
    <section
      className="overview-electricity-panel"
      aria-labelledby="overview-electricity-heading"
    >
      <div className="overview-electricity-header">
        <div>
          <p className="section-kicker">
            <Zap size={12} aria-hidden="true" />
            HISTORICAL ELECTRICITY TELEMETRY · PER-METER READINGS ONLY
          </p>
          <h2 id="overview-electricity-heading">
            Meter-level electrical telemetry ({plantLabel})
          </h2>
        </div>

        <div className="overview-electricity-actions">
          {status === "success" && summary?.latestTimestampUtc && (
            <span className="overview-timestamp-pill">
              Historical snapshot · {formatTimestamp(summary.latestTimestampUtc)} (
              {summary.latestTimestampUtc})
            </span>
          )}
          {onOpenElectricity && plantId && (
            <button
              type="button"
              className="overview-link-button"
              onClick={onOpenElectricity}
            >
              Open Electricity dashboard
              <ArrowRight size={13} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {status === "idle" && (
        <div className="performance-status-banner is-unconfigured" role="status">
          <strong>No registered plant selected</strong>
          <span>
            Select an active plant in the header to view historical electricity
            telemetry.
          </span>
        </div>
      )}

      {status === "loading" && (
        <div
          className="performance-status-banner is-loading"
          role="status"
          aria-live="polite"
        >
          <strong>Loading electricity telemetry</strong>
          <span>
            Fetching registered meters and latest historical observations for{" "}
            {plantLabel}…
          </span>
        </div>
      )}

      {status === "error" && (
        <div className="performance-status-banner is-error" role="alert">
          <div className="performance-status-copy">
            <strong>
              <AlertCircle size={14} aria-hidden="true" /> Unable to load electricity
              telemetry
            </strong>
            <span>
              {error?.message ||
                "The telemetry service is currently unavailable for this plant."}
            </span>
          </div>
          {onRetry && (
            <button
              type="button"
              className="performance-retry-button"
              onClick={onRetry}
            >
              <RefreshCw size={12} aria-hidden="true" /> Retry
            </button>
          )}
        </div>
      )}

      {status === "unconfigured" && (
        <div className="performance-status-banner is-empty" role="status">
          <strong>Electricity telemetry not configured</strong>
          <span>
            No active electricity meters are registered for {plantLabel} (ID:{" "}
            <code>{plantId}</code>).
          </span>
        </div>
      )}

      {status === "empty" && (
        <div className="performance-status-banner is-empty" role="status">
          <strong>No historical electricity readings found</strong>
          <span>
            Registered electricity meters exist for {plantLabel} (ID:{" "}
            <code>{plantId}</code>), but no official-KPI telemetry readings were
            returned in the backend window.
          </span>
        </div>
      )}

      {status === "success" && summary && (
        <>
          <p className="overview-safeguard-note">
            Showing latest historical readings across{" "}
            <strong>
              {summary.reportingMeterCount} of {summary.totalRegisteredMeters}
            </strong>{" "}
            registered meters. Values are kept strictly per meter — plant-wide sums,
            Total kWh, plant Power Factor, and SLD hierarchy remain{" "}
            <strong>Pending / Unavailable</strong> until engineering sign-off.
          </p>

          <div className="overview-param-ranges">
            {APPROVED_PLANT_2011_PARAMETERS.map((param) => {
              const range = summary.parameterRanges?.[param.parameterCode];
              return (
                <article className="overview-param-tile" key={param.parameterCode}>
                  <span>{param.label} (per-meter range)</span>
                  <strong>{formatOverviewParameterRange(range)}</strong>
                  <small>
                    {range?.count
                      ? `${range.count} reporting meter${range.count === 1 ? "" : "s"}`
                      : "No usable readings"}
                  </small>
                </article>
              );
            })}
            <article className="overview-param-tile is-pending">
              <span>Total kWh &amp; SLD Hierarchy</span>
              <strong>Pending validation</strong>
              <small>No plant-level summation inferred</small>
            </article>
          </div>

          <div className="meter-table-scroll overview-meter-table-wrap">
            <table className="meter-table overview-meter-table">
              <thead>
                <tr>
                  <th>Meter</th>
                  <th>Active Power (kW)</th>
                  <th>Reactive Power (kVAr)</th>
                  <th>Apparent Power (kVA)</th>
                  <th>Power Factor</th>
                  <th>Frequency (Hz)</th>
                  <th>Latest Reading</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row) => (
                  <tr key={row.meterId}>
                    <td>
                      #{row.meterId} · {row.meterName}
                    </td>
                    <td>{formatTelemetryValue(row.activePower, "active_power")}</td>
                    <td>
                      {formatTelemetryValue(row.reactivePower, "reactive_power")}
                    </td>
                    <td>
                      {formatTelemetryValue(row.apparentPower, "apparent_power")}
                    </td>
                    <td>{formatTelemetryValue(row.powerFactor, "power_factor")}</td>
                    <td>{formatTelemetryValue(row.frequency, "frequency")}</td>
                    <td>
                      {row.latestTimestampUtc
                        ? formatTimestamp(row.latestTimestampUtc)
                        : "Unavailable"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {meterRows.length > COMPACT_ROW_LIMIT && (
            <div className="overview-table-footer">
              <span>
                Showing {visibleRows.length} of {meterRows.length} reporting meters
              </span>
              <button
                type="button"
                className="overview-toggle-rows-button"
                onClick={() => setShowAllMeters((expanded) => !expanded)}
              >
                {showAllMeters
                  ? `Show compact (${COMPACT_ROW_LIMIT})`
                  : `Show all ${meterRows.length} meters`}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export default OverviewElectricitySection;
