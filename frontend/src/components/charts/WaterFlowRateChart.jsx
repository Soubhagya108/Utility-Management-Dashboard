import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import QualityStatusBadge from "../common/QualityStatusBadge";
import {
  formatChartTimestamp,
  formatNumber,
  formatTimestamp,
} from "../../utils/formatters";

function FlowRateTooltip({ active, payload, label }) {
  if (!active || !payload?.length) {
    return null;
  }

  const reading = payload[0].payload;

  return (
    <div className="water-chart-tooltip">
      <strong>{label}</strong>
      <span>
        {reading.plotValue === null
          ? "Unavailable reading"
          : `${formatNumber(reading.plotValue, 2)} ${reading.unit}`}
      </span>
      <small>{reading.sourceName} · {reading.meterId}</small>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function WaterFlowRateChart({ readings, selectedSource }) {
  const chartData = readings.map((reading) => ({
    ...reading,
    label: formatChartTimestamp(reading.timestamp, "performance"),
    plotValue:
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
        ? reading.value
        : null,
  }));
  const numericValues = chartData
    .map((reading) => reading.plotValue)
    .filter(Number.isFinite);
  const hasValues = numericValues.length > 0;
  const minimumValue = hasValues ? Math.min(...numericValues) : 0;
  const maximumValue = hasValues ? Math.max(...numericValues) : 0;
  const padding =
    minimumValue === maximumValue
      ? Math.abs(maximumValue) * 0.02 || 1
      : (maximumValue - minimumValue) * 0.15;
  const yDomain = [
    Math.max(0, minimumValue - padding),
    maximumValue + padding,
  ];

  const renderDot = ({ cx, cy, payload }) => {
    if (payload.plotValue === null) {
      return null;
    }

    return (
      <circle
        cx={cx}
        cy={cy}
        r={3}
        fill={payload.qualityStatus === "stale" ? "#d99a2b" : "#1593a2"}
        stroke="#fff"
        strokeWidth={1.5}
      />
    );
  };

  return (
    <section className="water-panel" aria-labelledby="water-flow-title">
      <div className="water-panel-heading">
        <div>
          <p className="water-kicker">FLOW RATE ANALYSIS</p>
          <h2 id="water-flow-title">Hourly flow-rate trend</h2>
          <p className="water-panel-description">
            Illustrative sample trend for the selected source. No approved operating
            limits are configured.
          </p>
        </div>
        <span className="water-unit-label">KL/hr</span>
      </div>

      <div className="water-flow-layout">
        <div className="water-flow-chart-frame">
          {hasValues ? (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={chartData}
                margin={{ top: 8, right: 12, left: 2, bottom: 0 }}
              >
                <CartesianGrid vertical={false} stroke="#edf1f6" />
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  minTickGap={22}
                  tick={{ fill: "#8290a3", fontSize: 9 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  width={65}
                  tickFormatter={(value) => formatNumber(value, 2)}
                  domain={yDomain}
                  tick={{ fill: "#8290a3", fontSize: 8 }}
                />
                <Tooltip content={<FlowRateTooltip />} />
                <Line
                  type="monotone"
                  dataKey="plotValue"
                  name="Flow rate"
                  stroke="#1593a2"
                  strokeWidth={2}
                  dot={renderDot}
                  activeDot={{ r: 4, fill: "#1593a2", stroke: "#fff", strokeWidth: 2 }}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <p className="water-empty-state">
              No usable flow-rate history is available for this source.
            </p>
          )}
        </div>

        <aside className="water-detail-card" aria-label="Selected source flow details">
          <p className="water-detail-label">SELECTED SOURCE</p>
          <strong className="water-detail-source">
            {selectedSource?.sourceName ?? "No source selected"}
          </strong>
          <div className="water-primary-reading">
            <span>Latest flow rate</span>
            <strong>
              {selectedSource?.flowRate === null ||
              selectedSource?.flowRate === undefined
                ? "Unavailable"
                : formatNumber(selectedSource.flowRate, 2)}
              {Number.isFinite(selectedSource?.flowRate) && (
                <small> KL/hr</small>
              )}
            </strong>
          </div>
          <div className="water-detail-row">
            <span>Timestamp</span>
            <strong>{formatTimestamp(selectedSource?.lastCommunication)}</strong>
          </div>
          <div className="water-detail-row">
            <span>Meter</span>
            <strong>{selectedSource?.meterId ?? "Unavailable"}</strong>
          </div>
          <div className="water-detail-row water-detail-quality">
            <span>Data quality</span>
            {selectedSource ? (
              <QualityStatusBadge status={selectedSource.qualityStatus} />
            ) : (
              <span>Unavailable</span>
            )}
          </div>
          <p className="water-detail-note">
            The plot and detail values are simulated and are not live telemetry.
          </p>
        </aside>
      </div>
    </section>
  );
}

export default WaterFlowRateChart;
