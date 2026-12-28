import { PLANT_2011_CUMULATIVE_ARCHIVE_SPAN } from "../api/telemetry.js";
import { formatNumber, formatTimestamp } from "./formatters.js";

export const CUMULATIVE_PERIOD_OPTIONS = Object.freeze([
  {
    id: "archive_full_span",
    label: "Archive full span (23h 08m)",
    periodType: "custom",
    description:
      "Historical observed coverage (2026-12-20T08:00:00Z to 2026-12-21T07:08:26Z) — not a full calendar day.",
  },
  {
    id: "yesterday",
    label: "Yesterday (IST)",
    periodType: "yesterday",
    description: "00:00 IST to next 00:00 IST for the selected reference date.",
  },
  {
    id: "today",
    label: "Today (IST)",
    periodType: "today",
    description: "00:00 IST to next 00:00 IST on the selected reference date.",
  },
  {
    id: "current_month",
    label: "Current month (IST)",
    periodType: "current_month",
    description: "Calendar month bounds in Asia/Kolkata.",
  },
  {
    id: "previous_month",
    label: "Previous month (IST)",
    periodType: "previous_month",
    description: "Prior calendar month bounds in Asia/Kolkata.",
  },
  {
    id: "custom",
    label: "Custom UTC",
    periodType: "custom",
    description: "Explicit inclusive start and exclusive end UTC timestamps.",
  },
]);

export const LEDGER_STATUS_FILTERS = Object.freeze([
  { value: "all", label: "All statuses", statuses: undefined },
  { value: "computed", label: "Computed", statuses: ["computed"] },
  { value: "gap_computed", label: "Gap computed", statuses: ["gap_computed"] },
  { value: "no_baseline", label: "No baseline", statuses: ["no_baseline"] },
  { value: "unresolved", label: "Unresolved", statuses: ["unresolved"] },
]);

const QUALITY_WARNING_LABELS = Object.freeze({
  EXPECTED_INTERVAL_UNCONFIGURED: "Expected cadence unconfigured (NULL)",
  NON_UNIFORM_INTERVAL_DURATION: "Non-uniform interval durations (e.g. 506s trailing slice)",
  PARTIAL_PERIOD_COVERAGE: "Partial period coverage (unprorated)",
  INTERMEDIATE_INVALID_SAMPLES_SKIPPED: "Intermediate invalid samples skipped",
  PERIOD_CONTAINS_COMMUNICATION_GAPS:
    "Communication gaps present — reset-free continuity unproven",
  UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION:
    "Selected meters only (no SLD hierarchy deduplication)",
  UNIT_MISMATCH_ACROSS_SELECTED_METERS: "Unit mismatch across selected meters",
});

const CLASSIFICATION_BADGES = Object.freeze({
  standard: { label: "Standard cadence", tone: "verified" },
  partial_short: { label: "Partial short", tone: "warning" },
  extended_span: { label: "Extended span", tone: "warning" },
  duration_unverified: { label: "Duration unverified", tone: "neutral" },
  long_gap: { label: "Long gap", tone: "warning" },
  no_baseline: { label: "No baseline", tone: "muted" },
  reset_computed: { label: "Reset computed", tone: "warning" },
  rollover_computed: { label: "Rollover (blocked)", tone: "danger" },
  unresolved: { label: "Unresolved", tone: "danger" },
});

export function formatConsumptionKwh(value, unitSymbol = "kWh") {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Unavailable";
  }
  const formatted = formatNumber(value, 2);
  return unitSymbol ? `${formatted} ${unitSymbol}` : formatted;
}

export function formatCoveragePercent(ratio) {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) {
    return "—";
  }
  return `${formatNumber(ratio * 100, 1)}%`;
}

export function formatDurationSeconds(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return "—";
  }
  const whole = Math.max(0, Math.round(seconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  if (hours > 0) {
    return `${hours}h ${minutes}m${secs > 0 ? ` ${secs}s` : ""} (${whole}s)`;
  }
  if (minutes > 0) {
    return `${minutes}m ${secs}s (${whole}s)`;
  }
  return `${whole}s`;
}

export function describeQualityWarningCode(code) {
  return QUALITY_WARNING_LABELS[code] ?? code;
}

export function classifyIntervalBadge(classification) {
  return (
    CLASSIFICATION_BADGES[classification] ?? {
      label: classification || "Unknown",
      tone: "muted",
    }
  );
}

/**
 * Resolve explicit UI badge state preserving Step E1/E2 Caveats #2 and #3:
 * - status="complete" NEVER implies gap-free or reset-free continuity unless
 *   isContinuousVerified === true AND !hasGapIntervals.
 * - status="partial" is NEVER presented as complete.
 */
export function resolveConsumptionBadgeState({
  status,
  isContinuousVerified = false,
  hasGapIntervals = false,
} = {}) {
  if (status === "complete") {
    if (isContinuousVerified && !hasGapIntervals) {
      return {
        label: "Complete · Continuity verified",
        tone: "verified",
        isContinuityWarning: false,
      };
    }
    return {
      label: "Boundary complete · Continuity unverified",
      tone: "warning",
      isContinuityWarning: true,
    };
  }

  if (status === "partial") {
    return {
      label: "Partial (Unprorated)",
      tone: "partial",
      isContinuityWarning: true,
    };
  }

  return {
    label: "Unavailable",
    tone: "unavailable",
    isContinuityWarning: true,
  };
}

export function resolveArchiveLedgerEndUtc(endTimeUtc) {
  if (endTimeUtc === PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc) {
    return PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.ledgerEndTimeUtc;
  }
  return endTimeUtc;
}

export function formatObservedArchiveCoverageLabel() {
  const { startTimeUtc, endTimeUtc } = PLANT_2011_CUMULATIVE_ARCHIVE_SPAN;
  return {
    title: "Historical observed coverage · 23h 08m 26s (Not a full calendar day)",
    istRange: `${formatTimestamp(startTimeUtc)} to ${formatTimestamp(endTimeUtc)}`,
    utcRange: `${startTimeUtc} to ${endTimeUtc}`,
    note:
      "Observed archive boundaries only; calendar boundaries are never silently shifted and consumption is never prorated.",
  };
}
