import { useMemo, useState } from "react";
import { AlertTriangle, Clock3, Gauge, Zap } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  getApplicableDemandConfigurationForMeter,
  getDemandMeters,
  getIllustrativeDemandSeries,
  selectDemandRange,
} from "../../data/mock/demandAnalytics.js";
import {
  demandCategories,
  demandQualityColor,
  getDemandCategory,
  getDemandCategoryColor,
  getLocalDateKey,
  summarizeDemand,
} from "../../utils/demandAnalytics.js";
import { calculateDemandUtilization } from "../../utils/energyIntelligence.js";
import { formatChartTimestamp, formatNumber, formatTimestamp } from "../../utils/formatters.js";
import "./ElectricalDemandMonitoring.css";

const timeRanges = [
  { value: "2h", label: "2 hours" },
  { value: "6h", label: "6 hours" },
  { value: "24h", label: "24 hours" },
];

function getReadingColor(reading, contractDemand) {
  if (reading.qualityStatus === "stale") return demandQualityColor;
  if (reading.qualityStatus !== "valid") return "#6684a5";
  const category = getDemandCategory(
    reading.value,
    contractDemand,
    reading.qualityStatus,
  );
  return category === "unconfigured"
    ? "#6684a5"
    : getDemandCategoryColor(category);
}

function formatDemandBlock(reading) {
  if (!reading?.intervalStart || !reading.intervalEnd) return "Interval unavailable";
  return `${formatChartTimestamp(reading.intervalStart, "performance")}–${formatChartTimestamp(reading.intervalEnd, "performance")}`;
}

function formatDemandStatus(status) {
  return {
    valid: "Valid sample",
    stale: "Stale sample",
    missing: "Missing reading",
    invalid: "Invalid reading",
    offline: "Meter offline",
  }[status] ?? "Unavailable";
}

function DemandTooltip({ active, payload, contractDemand }) {
  const reading = payload?.[0]?.payload;
  if (!active || !reading) return null;

  const category = getDemandCategory(
    reading.value,
    contractDemand,
    reading.qualityStatus,
  );
  const utilization =
    reading.qualityStatus === "valid" && contractDemand
      ? calculateDemandUtilization(reading.value, contractDemand).utilization
      : null;

  return (
    <div className="demand-chart-tooltip">
      <strong>{formatTimestamp(reading.timestamp)}</strong>
      <span>{formatDemandBlock(reading)} block</span>
      <b>
        {Number.isFinite(reading.value)
          ? `${formatNumber(reading.value, 1)} kVA`
          : "Demand unavailable"}
      </b>
      <span>{formatDemandStatus(reading.qualityStatus)}</span>
      {utilization !== null && (
        <span>
          {formatNumber(utilization, 1)}% ·{" "}
          {demandCategories.find((item) => item.id === category)?.label ?? category}
        </span>
      )}
      {reading.isPeak && <span className="demand-tooltip-peak">Today's valid peak</span>}
    </div>
  );
}

function DemandSummaryCard({
  icon: Icon,
  title,
  value,
  comparison,
  detail,
  status,
}) {
  return (
    <article className="demand-summary-card">
      <div className="demand-summary-heading">
        <span className="demand-summary-icon" aria-hidden="true">
          <Icon size={18} />
        </span>
        <span>{title}</span>
        {status && <span className={`demand-quality-tag quality-${status}`}>{formatDemandStatus(status)}</span>}
      </div>
      <strong className="demand-summary-value">{value}</strong>
      <span className="demand-summary-comparison">{comparison}</span>
      <span className="demand-summary-detail">{detail}</span>
    </article>
  );
}

function formatUtilization(value) {
  return value === null ? "Unavailable" : `${formatNumber(value, 1)}%`;
}

function ElectricalDemandMonitoring({
  selectedPlant,
  demandConfigurations = [],
}) {
  const [selectedMeterId, setSelectedMeterId] = useState("");
  const [selectedRange, setSelectedRange] = useState("6h");
  const meters = useMemo(() => getDemandMeters(selectedPlant), [selectedPlant]);
  const selectedMeter =
    meters.find((meter) => meter.meterId === selectedMeterId) ??
    meters.find((meter) => meter.isIncoming) ??
    meters[0] ??
    null;
  const series = useMemo(
    () =>
      getIllustrativeDemandSeries(selectedPlant, selectedMeter?.meterId),
    [selectedPlant, selectedMeter?.meterId],
  );
  const reportingDate = getLocalDateKey(series.snapshotTimestamp);
  const configuration = getApplicableDemandConfigurationForMeter(
    demandConfigurations,
    selectedPlant,
    selectedMeter,
    reportingDate,
  );
  const contractDemand =
    typeof configuration?.contractDemandKva === "number" &&
    Number.isFinite(configuration.contractDemandKva) &&
    configuration.contractDemandKva > 0
      ? configuration.contractDemandKva
      : null;
  const summary = summarizeDemand(series.data, contractDemand, reportingDate);
  const chartReadings = selectDemandRange(
    series.data,
    selectedRange,
    series.snapshotTimestamp,
  );
  const peakTimestamp = summary.todayPeakReading?.timestamp;
  const chartData = chartReadings.map((reading) => ({
    ...reading,
    isPeak: reading.timestamp === peakTimestamp,
  }));
  const chartHasValues = chartData.some((reading) => Number.isFinite(reading.value));
  const maximumDemand = Math.max(
    0,
    ...chartData
      .filter((reading) => Number.isFinite(reading.value))
      .map((reading) => reading.value),
    contractDemand ?? 0,
  );
  const chartMaximum = maximumDemand > 0 ? maximumDemand * 1.12 : "auto";
  const latest = summary.latestReading;
  const latestValue = Number.isFinite(latest?.value)
    ? `${formatNumber(latest.value, 1)} kVA`
    : "Unavailable";
  const peakValue = summary.todayPeakReading
    ? `${formatNumber(summary.todayPeakReading.value, 1)} kVA`
    : "Unavailable";
  const latestComparison =
    latest?.qualityStatus !== "valid"
      ? latest?.qualityStatus === "stale"
        ? "Utilization unavailable · stale sample"
        : "Utilization unavailable · no valid sample"
      : contractDemand === null
        ? "Contract demand not configured"
        : `${formatUtilization(summary.latestUtilization)} of contract demand`;
  const peakComparison =
    !summary.todayPeakReading
      ? "No valid reading available for today"
      : contractDemand === null
        ? "Contract demand not configured"
        : `${formatUtilization(summary.todayPeakUtilization)} of contract demand`;
  const intervalLabel = series.measurementIntervalMinutes
    ? `${series.measurementIntervalMinutes}-minute meter intervals`
    : "Measurement interval unavailable";
  const dataQualityMessage = [
    [summary.staleIntervalCount, "stale"],
    [summary.missingIntervalCount, "missing"],
    [summary.invalidIntervalCount, "invalid"],
    [summary.offlineIntervalCount, "offline"],
  ]
    .filter(([count]) => count > 0)
    .map(([count, label]) => `${count} ${label}`)
    .join(" · ");

  if (!selectedMeter) {
    return (
      <section className="overview-demand-section" aria-labelledby="demand-monitoring-heading">
        <div className="demand-empty-state">
          <h2 id="demand-monitoring-heading">Electrical Demand Monitoring</h2>
          <p>No configured electricity demand meters with kVA readings are available for this plant.</p>
        </div>
      </section>
    );
  }

  return (
    <section className="overview-demand-section" aria-labelledby="demand-monitoring-heading">
      <div className="demand-section-heading">
        <div>
          <p className="section-kicker">ELECTRICAL PERFORMANCE</p>
          <h2 id="demand-monitoring-heading">Electrical Demand Monitoring</h2>
          <p className="demand-meter-identity">
            {selectedMeter.name} <span aria-hidden="true">·</span>{" "}
            <code>{selectedMeter.meterId}</code>
            {selectedMeter.isIncoming && <span className="demand-incomer-tag">Incoming supply</span>}
          </p>
        </div>
        <label className="demand-meter-control">
          <span>Demand meter</span>
          <select
            aria-label="Select electrical incomer or demand meter"
            value={selectedMeter.meterId}
            onChange={(event) => setSelectedMeterId(event.target.value)}
          >
            {meters.map((meter) => (
              <option key={meter.meterId} value={meter.meterId}>
                {meter.name} · {meter.meterId}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* <div className="demand-demo-notice" role="note">
        <span className="demand-demo-dot" aria-hidden="true" />
        Illustrative demo data · not live readings. Generated intervals and quality gaps are examples only.
      </div> */}

      <div className="demand-summary-grid">
        <DemandSummaryCard
          icon={Zap}
          title="Latest Demand"
          value={latestValue}
          comparison={latestComparison}
          detail={
            latest
              ? `Block ${formatDemandBlock(latest)} · ${formatTimestamp(latest.timestamp)}`
              : "No demand sample is available."
          }
          status={latest?.qualityStatus}
        />
        <DemandSummaryCard
          icon={Gauge}
          title="Today's Peak Demand"
          value={peakValue}
          comparison={peakComparison}
          detail={
            summary.todayPeakReading
              ? `At ${formatChartTimestamp(summary.todayPeakReading.timestamp, "performance")} IST · through ${formatChartTimestamp(series.snapshotTimestamp, "performance")} IST`
              : "Peak unavailable until a valid reading is received."
          }
          status={summary.todayPeakReading ? "valid" : null}
        />
      </div>

      <div className="demand-chart-panel">
        <div className="demand-chart-heading">
          <div>
            <h3>Demand trend</h3>
            <p>{intervalLabel} <span aria-hidden="true">·</span> values in kVA</p>
          </div>
          <div className="demand-range-control" role="group" aria-label="Demand trend time range">
            {timeRanges.map((range) => (
              <button
                className={selectedRange === range.value ? "selected" : ""}
                key={range.value}
                onClick={() => setSelectedRange(range.value)}
                type="button"
                aria-pressed={selectedRange === range.value}
              >
                {range.label}
              </button>
            ))}
          </div>
        </div>

        {chartHasValues ? (
          <div className="demand-chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={chartData}
                margin={{ top: 18, right: 18, bottom: 4, left: 6 }}
                barCategoryGap={selectedRange === "24h" ? "18%" : "28%"}
              >
                <CartesianGrid stroke="#e8edf3" vertical={false} />
                <XAxis
                  dataKey="timestamp"
                  tickFormatter={(value) => formatChartTimestamp(value, "performance")}
                  tick={{ fill: "#738198", fontSize: 10 }}
                  tickLine={false}
                  axisLine={{ stroke: "#dce4ed" }}
                  minTickGap={30}
                  interval="preserveStartEnd"
                />
                <YAxis
                  domain={[0, chartMaximum]}
                  tickFormatter={(value) => formatNumber(value, 0)}
                  tick={{ fill: "#738198", fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                  width={55}
                  label={{
                    value: "Demand (kVA)",
                    angle: -90,
                    position: "insideLeft",
                    fill: "#738198",
                    fontSize: 10,
                    dx: -4,
                  }}
                />
                <Tooltip
                  content={<DemandTooltip contractDemand={contractDemand} />}
                  cursor={{ fill: "rgba(98, 125, 157, 0.08)" }}
                />
                {contractDemand !== null && (
                  <ReferenceLine
                    y={contractDemand}
                    stroke="#53667d"
                    strokeDasharray="6 4"
                    strokeWidth={1.5}
                    label={{
                      value: `Contract · ${formatNumber(contractDemand, 0)} kVA`,
                      position: "insideTopRight",
                      fill: "#53667d",
                      fontSize: 10,
                    }}
                  />
                )}
                <Bar dataKey="value" name="Demand" maxBarSize={24} radius={[3, 3, 0, 0]}>
                  {chartData.map((reading) => (
                    <Cell
                      key={reading.timestamp}
                      fill={getReadingColor(reading, contractDemand)}
                      stroke={reading.isPeak ? "#1c3653" : "none"}
                      strokeWidth={reading.isPeak ? 2 : 0}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="demand-chart-empty" role="status">
            <AlertTriangle size={18} aria-hidden="true" />
            <span>No numeric demand readings are available in this range. Missing or offline data is not treated as zero.</span>
          </div>
        )}

        <div className="demand-chart-legend" aria-label="Demand chart legend">
          {demandCategories.map((category) => (
            <span key={category.id}>
              <i style={{ backgroundColor: category.color }} />
              {category.label}
            </span>
          ))}
          <span>
            <i className="demand-legend-stale" />
            Stale sample
          </span>
          {contractDemand !== null ? (
            <span>
              <i className="demand-legend-contract" />
              Contract demand · {formatNumber(contractDemand, 0)} kVA
            </span>
          ) : (
            <span className="demand-legend-unavailable">
              <i className="demand-legend-contract" />
              Contract demand not configured
            </span>
          )}
        </div>
        <p className="demand-chart-footnote">
          {summary.validIntervalCount} valid intervals in the last 24 hours.
          {dataQualityMessage ? ` Quality exceptions: ${dataQualityMessage}; excluded from calculations.` : ""}
          {!contractDemand && " Utilization categories and the threshold line require an approved contract-demand value."}
        </p>
      </div>

      <div className="demand-analytics-grid">
        <article>
          <span><Clock3 size={14} /> Latest utilization</span>
          <strong>{formatUtilization(summary.latestUtilization)}</strong>
          <small>
            {summary.latestHeadroom === null
              ? contractDemand === null
                ? "Contract demand not configured"
                : "Unavailable for this reading quality"
              : `${formatNumber(summary.latestHeadroom, 1)} kVA headroom`}
          </small>
        </article>
        <article>
          <span><Gauge size={14} /> Today's peak utilization</span>
          <strong>{formatUtilization(summary.todayPeakUtilization)}</strong>
          <small>
            {summary.todayPeakHeadroom === null
              ? contractDemand === null
                ? "Contract demand not configured"
                : "No valid peak reading"
              : `${formatNumber(summary.todayPeakHeadroom, 1)} kVA headroom`}
          </small>
        </article>
        <article>
          <span><AlertTriangle size={14} /> Intervals over contract · 24h</span>
          <strong>
            {summary.intervalsAboveContract === null
              ? "Unavailable"
              : formatNumber(summary.intervalsAboveContract, 0)}
          </strong>
          <small>
            {summary.intervalsAboveContract === null
              ? "No approved contract-demand value"
              : "Valid intervals only"}
          </small>
        </article>
      </div>
    </section>
  );
}

export default ElectricalDemandMonitoring;
