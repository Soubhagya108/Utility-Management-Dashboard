import { formatNumber } from "../../utils/formatters";
import { calculateBaselineComparison, isValidNumber } from "../../utils/energyIntelligence";

function BaselineIndicator({
  actual,
  baselineRecord,
  unit,
  reportingPeriod,
  performanceDirection,
  qualityStatus,
  staleCount = 0,
  compact = false,
}) {
  const baseline = baselineRecord?.baselineValue;
  const thresholds = baselineRecord?.thresholds ?? {};
  const direction =
    baselineRecord?.performanceDirection ?? performanceDirection ?? "lower";
  const comparison = calculateBaselineComparison(
    actual,
    baseline,
    direction,
    thresholds,
  );
  const hasValidActual = isValidNumber(actual);
  const hasValidBaseline = isValidNumber(baseline) && baseline > 0;
  const hasScale = hasValidActual && hasValidBaseline;
  const hasConfiguredThresholds = Object.values(thresholds).some(isValidNumber);
  const statusLabel = !hasValidActual
    ? "Actual unavailable"
    : !baselineRecord
      ? "Baseline not configured"
      : !hasValidBaseline
        ? "Baseline invalid"
        : comparison.thresholdStatus;
  const statusClass = statusLabel.toLowerCase().replaceAll(" ", "-");
  const thresholdClass = comparison.thresholdStatus.toLowerCase().replaceAll(" ", "-");
  const fillClass = hasConfiguredThresholds
    ? comparison.thresholdStatus.toLowerCase()
    : "unconfigured";
  const percentage = comparison.targetUtilization;
  const progressWidth =
    percentage === null ? 0 : Math.min(Math.max(percentage, 0), 100);
  const percentageDescription =
    direction === "higher" ? "of target achieved" : "of target used";
  const statusDescription = {
    Normal: direction === "higher"
      ? comparison.direction === "Favourable"
        ? "Above minimum requirement"
        : "Below target; within configured thresholds"
      : "Within configured thresholds",
    Warning:
      direction === "higher"
        ? "Below warning threshold"
        : "Warning threshold reached",
    Critical:
      direction === "higher"
        ? "Below critical threshold"
        : "Critical threshold reached",
  }[comparison.thresholdStatus] ?? comparison.thresholdStatus;
  const thresholdValues = Object.values(thresholds).filter(isValidNumber);
  const scaleMax = hasScale
    ? Math.max(actual, baseline, ...thresholdValues, 0) * 1.08 || baseline
    : null;
  const actualWidth = hasScale
    ? Math.min((Math.max(0, actual) / scaleMax) * 100, 100)
    : 0;
  const targetPosition = hasScale ? Math.min((baseline / scaleMax) * 100, 100) : null;

  if (compact) {
    return (
      <section
        className="baseline-indicator compact"
        aria-label={`${direction === "higher" ? "Target achievement" : "Target utilization"} comparison`}
      >
        <div className="baseline-compact-heading">
          <div>
            <span>{reportingPeriod} · actual vs baseline</span>
            <strong>
              {baselineRecord
                ? hasValidBaseline
                  ? `Baseline: ${formatNumber(baseline, 2)} ${baselineRecord.engineeringUnit}`
                  : "Baseline: Invalid"
                : "Baseline: Not configured"}
            </strong>
          </div>
          {statusLabel !== "Baseline not configured" && (
            <span className={`comparison-status ${statusClass}`}>{statusLabel}</span>
          )}
        </div>
        {percentage !== null && (
          <div className="baseline-compact-utilization">
            <strong>
              {`${formatNumber(percentage, 1)}% ${percentageDescription}`}
            </strong>
            {hasConfiguredThresholds && <span>{statusDescription}</span>}
          </div>
        )}
        {percentage !== null && (
          <div
            className="baseline-compact-progress"
            role="progressbar"
            aria-label={`${formatNumber(percentage, 1)}% ${percentageDescription}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progressWidth}
          >
            <div
              className={`baseline-compact-progress-fill ${fillClass}`}
              style={{ width: `${progressWidth}%` }}
            />
            <span className="baseline-compact-target-marker" />
          </div>
        )}
        {qualityStatus === "stale" && (
          <small className="baseline-data-quality">
            Stale reading{staleCount === 1 ? "" : "s"} excluded from actual
            {staleCount ? ` (${staleCount})` : ""}
          </small>
        )}
      </section>
    );
  }

  return (
    <section
      className="baseline-indicator"
      aria-label="Baseline and threshold comparison"
    >
      <header className="baseline-indicator-heading">
        <div>
          <p className="electricity-kicker">TARGET &amp; THRESHOLDS</p>
          <h3>{baselineRecord?.kpiName ?? "Consumption target"}</h3>
        </div>
        <span className={`comparison-status ${statusClass}`}>
          {statusLabel}
        </span>
      </header>

      <div className="baseline-values">
        <div>
          <span>Actual · {reportingPeriod}</span>
          <strong>
            {isValidNumber(actual)
              ? `${formatNumber(actual, 2)} ${unit}`
              : "Actual unavailable"}
          </strong>
        </div>
        {qualityStatus === "stale" && (
          <p className="baseline-data-quality">
            Stale readings were excluded from the actual
            {staleCount ? ` (${staleCount})` : ""}.
          </p>
        )}
        <div>
          <span>Approved target</span>
          <strong>
            {baselineRecord
              ? `${formatNumber(baseline, 2)} ${baselineRecord.engineeringUnit}`
              : "Baseline not configured"}
          </strong>
        </div>
        <div>
          <span>Variance</span>
          <strong>
            {comparison.absoluteVariance === null
              ? "Unavailable"
              : `${comparison.absoluteVariance > 0 ? "+" : ""}${formatNumber(comparison.absoluteVariance, 2)} ${unit} (${comparison.percentageVariance > 0 ? "+" : ""}${formatNumber(comparison.percentageVariance, 1)}%)`}
          </strong>
        </div>
      </div>

      {hasScale && (
        <div className="target-progress" aria-label="Actual compared with target">
          <div className={`target-progress-fill ${fillClass}`} style={{ width: `${actualWidth}%` }} />
          <span className="target-marker" style={{ left: `${targetPosition}%` }} />
          {isValidNumber(thresholds.warning) && (
            <span
              className="threshold-marker warning"
              style={{ left: `${Math.min((thresholds.warning / scaleMax) * 100, 100)}%` }}
            />
          )}
          {isValidNumber(thresholds.critical) && (
            <span
              className="threshold-marker critical"
              style={{ left: `${Math.min((thresholds.critical / scaleMax) * 100, 100)}%` }}
            />
          )}
        </div>
      )}

      <div className="baseline-metrics">
        <span>
          {direction === "higher"
              ? "Target achieved"
              : "Target consumed"}
          <strong>
            {comparison.targetUtilization === null
              ? "Unavailable"
              : `${formatNumber(comparison.targetUtilization, 1)}%`}
          </strong>
        </span>
        <span>
          Allowance remaining
          <strong>
            {comparison.remainingAllowance === null
              ? direction === "higher"
                ? "Not applicable"
                : "Unavailable"
              : comparison.remainingAllowance < 0
                ? `Exceeded by ${formatNumber(Math.abs(comparison.remainingAllowance), 2)} ${unit}`
                : `${formatNumber(comparison.remainingAllowance, 2)} ${unit}`}
          </strong>
        </span>
        <span>
          Threshold status
          <strong className={`threshold-label ${thresholdClass}`}>
            {comparison.thresholdStatus}
          </strong>
        </span>
      </div>

      <div className="threshold-config-summary">
        {baselineRecord ? (
          <>
            <span>
              Normal range:{" "}
              {isValidNumber(thresholds.normalMin) || isValidNumber(thresholds.normalMax)
                ? `${isValidNumber(thresholds.normalMin) ? formatNumber(thresholds.normalMin, 2) : "—"} to ${isValidNumber(thresholds.normalMax) ? formatNumber(thresholds.normalMax, 2) : "—"} ${unit}`
                : "Not configured"}
            </span>
            <span>
              Warning: {isValidNumber(thresholds.warning) ? `${formatNumber(thresholds.warning, 2)} ${unit}` : "Not configured"}
            </span>
            <span>
              Critical: {isValidNumber(thresholds.critical) ? `${formatNumber(thresholds.critical, 2)} ${unit}` : "Not configured"}
            </span>
          </>
        ) : (
          <span>Thresholds not configured</span>
        )}
      </div>
    </section>
  );
}

export default BaselineIndicator;
