import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  formatNumber,
  formatTimestamp,
  formatTrendTimestamp,
} from "../../utils/formatters";

function TrendTooltip({ active, payload, unit }) {
  if (!active || !payload?.length) {
    return null;
  }

  const reading = payload[0].payload;

  return (
    <div className="electricity-chart-tooltip">
      <strong>{formatTimestamp(reading.timestamp)}</strong>
      <span>
        {reading.plotValue === null
          ? "No numeric reading"
          : `${formatNumber(reading.plotValue, 2)} ${unit}`}
      </span>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function ElectricalTrendChart({
  title,
  unit,
  axisUnit = unit,
  color,
  readings,
  reportingPeriod = "Today",
}) {
  const chartData = readings.map((reading) => ({
    ...reading,
    plotValue:
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
        ? reading.value
        : null,
  }));
  const hasValues = chartData.some((reading) => reading.plotValue !== null);
  const numericValues = chartData
    .map((reading) => reading.plotValue)
    .filter((value) => value !== null);
  const minimumValue = Math.min(...numericValues);
  const maximumValue = Math.max(...numericValues);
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
        fill={payload.qualityStatus === "stale" ? "#d99a2b" : color}
        stroke="#fff"
        strokeWidth={1.5}
      />
    );
  };

  return (
    <section className="electricity-panel trend-panel" aria-label={`${title} trend`}>
      <div className="trend-heading">
        <span className="trend-indicator" style={{ backgroundColor: color }} />
        <div>
          <h3>{title}</h3>
          <span>{unit}</span>
        </div>
      </div>
      <div className="trend-chart-frame">
        {hasValues ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 7, right: 8, left: -18, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#edf1f6" />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(value) => formatTrendTimestamp(value, reportingPeriod)}
                axisLine={false}
                tickLine={false}
                minTickGap={22}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                width={54}
                tickFormatter={(value) =>
                  axisUnit
                    ? `${formatNumber(value, 2)} ${axisUnit}`
                    : formatNumber(value, 2)
                }
                domain={yDomain}
                tick={{ fill: "#8290a3", fontSize: 8 }}
              />
              <Tooltip content={<TrendTooltip unit={unit} />} />
              <Line
                type="monotone"
                dataKey="plotValue"
                name={title}
                stroke={color}
                strokeWidth={2}
                dot={renderDot}
                activeDot={{ r: 4, fill: color, stroke: "#fff", strokeWidth: 2 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="chart-empty-state">No usable readings are available.</p>
        )}
      </div>
    </section>
  );
}

export default ElectricalTrendChart;
