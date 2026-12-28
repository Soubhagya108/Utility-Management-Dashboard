import assert from "node:assert/strict";
import test from "node:test";
import { PLANT_2011_CUMULATIVE_ARCHIVE_SPAN } from "../api/telemetry.js";
import {
  classifyIntervalBadge,
  describeQualityWarningCode,
  formatConsumptionKwh,
  formatCoveragePercent,
  formatDurationSeconds,
  formatObservedArchiveCoverageLabel,
  resolveArchiveLedgerEndUtc,
  resolveConsumptionBadgeState,
} from "./cumulativeEnergyDashboard.js";

test("resolveConsumptionBadgeState never treats gap-containing complete results as continuity verified", () => {
  const verified = resolveConsumptionBadgeState({
    status: "complete",
    isContinuousVerified: true,
    hasGapIntervals: false,
  });
  assert.equal(verified.tone, "verified");
  assert.equal(verified.isContinuityWarning, false);

  const gapComplete = resolveConsumptionBadgeState({
    status: "complete",
    isContinuousVerified: false,
    hasGapIntervals: true,
  });
  assert.equal(gapComplete.tone, "warning");
  assert.equal(gapComplete.isContinuityWarning, true);
  assert.match(gapComplete.label, /Continuity unverified/i);

  const partial = resolveConsumptionBadgeState({
    status: "partial",
    isContinuousVerified: false,
    hasGapIntervals: false,
  });
  assert.equal(partial.tone, "partial");
  assert.match(partial.label, /Partial \(Unprorated\)/);

  const unavail = resolveConsumptionBadgeState({ status: "unavailable" });
  assert.equal(unavail.tone, "unavailable");
  assert.equal(unavail.label, "Unavailable");
});

test("cumulative formatters distinguish null from 0 kWh and preserve historical observed-coverage label", () => {
  assert.equal(formatConsumptionKwh(null), "Unavailable");
  assert.equal(formatConsumptionKwh(0), "0 kWh");
  assert.equal(formatConsumptionKwh(1979), "1,979 kWh");
  assert.equal(formatCoveragePercent(0.4167), "41.7%");
  assert.equal(formatDurationSeconds(506), "8m 26s (506s)");
  assert.equal(formatDurationSeconds(36000), "10h 0m (36000s)");

  assert.equal(
    resolveArchiveLedgerEndUtc(PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc),
    "2026-12-21T07:08:27Z",
  );
  const archive = formatObservedArchiveCoverageLabel();
  assert.match(archive.title, /Historical observed coverage/i);
  assert.match(archive.title, /Not a full calendar day/i);
  assert.match(archive.note, /never prorated/i);

  assert.match(
    describeQualityWarningCode("UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION"),
    /no SLD hierarchy deduplication/i,
  );
  assert.equal(classifyIntervalBadge("long_gap").tone, "warning");
  assert.equal(classifyIntervalBadge("duration_unverified").tone, "neutral");
});
