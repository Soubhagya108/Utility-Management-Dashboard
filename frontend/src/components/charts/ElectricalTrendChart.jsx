import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatTimestamp, formatTrendTimestamp } from "../../utils/formatters";
import {
  buildMultiSeriesChartData,
  buildSingleSeriesChartData,
  formatTelemetryAxisTick,
  formatTelemetryTickTime,
  formatTelemetryValue,
} from "../../utils/telemetryChart";

function SingleTrendTooltip({ active, payload, unit, parameterCode }) {
  if (!active || !payload?.length) {
    return null;
  }

  const reading = payload[0].payload;
  const formatted =
    reading.plotValue === null
      ? "No numeric reading"
      : `${formatTelemetryValue(reading.plotValue, parameterCode)} ${unit}`.trim();

  return (
    <div className="electricity-chart-tooltip">
      <strong>{formatTimestamp(reading.timestamp)}</strong>
      <small className="tooltip-utc">{reading.timestamp}</small>
      <span>{formatted}</span>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function MultiTrendTooltip({ active, payload, seriesMeta, unit, parameterCode }) {
  if (!active || !payload?.length) {
    return null;
  }

  const row = payload[0].payload;

  return (
    <div className="electricity-chart-tooltip is-multi">
      <strong>{formatTimestamp(row.timestamp)}</strong>
      <small className="tooltip-utc">{row.timestamp}</small>
      <div className="tooltip-series-list">
        {seriesMeta.map((series) => {
          const val = row[series.seriesKey];
          const quality = row.qualityBySeries?.[series.seriesKey] ?? "missing";
          const valueText =
            typeof val === "number" && Number.isFinite(val)
              ? `${formatTelemetryValue(val, parameterCode)} ${unit}`.trim()
              : "Missing reading";

          return (
            <div className="tooltip-series-row" key={series.seriesKey}>
              <span
                className="tooltip-series-dot"
                style={{ backgroundColor: series.color }}
              />
              <span className="tooltip-series-name">{series.label}</span>
              <strong>{valueText}</strong>
              <small>({quality})</small>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ElectricalTrendChart({
  title,
  unit,
  axisUnit = unit,
  parameterCode = "",
  color = "#3478d6",
  readings = [],
  seriesList = null,
  thresholds = null,
  reportingPeriod = "Today",
  spanHours = 24,
  emptyMessage = "No usable readings are available.",
}) {
  const isMultiMode = Array.isArray(seriesList);
  const singleModel = !isMultiMode
    ? buildSingleSeriesChartData(readings, thresholds)
    : null;
  const multiModel = isMultiMode
    ? buildMultiSeriesChartData(seriesList, thresholds)
    : null;

  const hasValidThresholds =
    thresholds &&
    typeof thresholds.low === "number" &&
    typeof thresholds.high === "number" &&
    Number.isFinite(thresholds.low) &&
    Number.isFinite(thresholds.high) &&
    thresholds.low < thresholds.high;

  const chartData = isMultiMode ? multiModel.rows : singleModel.rows;
  const hasValues = isMultiMode ? multiModel.hasValues : singleModel.hasValues;
  const yDomain = isMultiMode ? multiModel.yDomain : singleModel.yDomain;
  const crossesZero =
    typeof yDomain[0] === "number" &&
    typeof yDomain[1] === "number" &&
    yDomain[0] < 0 &&
    yDomain[1] > 0;

  const renderSingleDot = ({ cx, cy, payload }) => {
    if (payload.plotValue === null || payload.isGapPlaceholder) {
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
        <div className="trend-heading-copy">
          <h3>{title}</h3>
          <span>{unit}</span>
        </div>
        {isMultiMode && multiModel.hasNegativeValues && (
          <span className="trend-badge-negative">Includes negative values</span>
        )}
        {!isMultiMode && singleModel.hasNegativeValues && (
          <span className="trend-badge-negative">Includes negative values</span>
        )}
      </div>

      {((isMultiMode && multiModel.seriesMeta.length > 0) || hasValidThresholds) && (
        <div className="trend-series-legend" aria-label={`${title} meter legend`}>
          {isMultiMode &&
            multiModel.seriesMeta.map((series) => (
              <span className="trend-series-legend-item" key={series.seriesKey}>
                <span
                  className="legend-swatch"
                  style={{ backgroundColor: series.color }}
                />
                {series.label}
              </span>
            ))}
          {hasValidThresholds && (
            <>
              <span className="trend-series-legend-item trend-threshold-low">
                <span className="legend-line-swatch is-low" />
                Low threshold: {formatTelemetryValue(thresholds.low, parameterCode)}{" "}
                {unit}
              </span>
              <span className="trend-series-legend-item trend-threshold-high">
                <span className="legend-line-swatch is-high" />
                High threshold: {formatTelemetryValue(thresholds.high, parameterCode)}{" "}
                {unit}
              </span>
            </>
          )}
        </div>
      )}

      <div className="trend-chart-frame">
        {hasValues ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 8, right: 10, left: -12, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#edf1f6" />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(value) =>
                  isMultiMode
                    ? formatTelemetryTickTime(value, spanHours)
                    : formatTrendTimestamp(value, reportingPeriod)
                }
                axisLine={false}
                tickLine={false}
                minTickGap={22}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                width={62}
                tickFormatter={(value) => formatTelemetryAxisTick(value, axisUnit)}
                domain={yDomain}
                tick={{ fill: "#8290a3", fontSize: 8 }}
              />
              {crossesZero && (
                <ReferenceLine y={0} stroke="#cbd5e1" strokeDasharray="3 3" />
              )}
              {hasValidThresholds && (
                <>
                  <ReferenceLine
                    y={thresholds.low}
                    stroke="#0284c7"
                    strokeDasharray="6 4"
                    strokeWidth={1.75}
                    ifOverflow="extendDomain"
                  />
                  <ReferenceLine
                    y={thresholds.high}
                    stroke="#dc2626"
                    strokeDasharray="4 3"
                    strokeWidth={1.75}
                    ifOverflow="extendDomain"
                  />
                </>
              )}
              <Tooltip
                content={
                  isMultiMode ? (
                    <MultiTrendTooltip
                      seriesMeta={multiModel.seriesMeta}
                      unit={unit}
                      parameterCode={parameterCode}
                    />
                  ) : (
                    <SingleTrendTooltip unit={unit} parameterCode={parameterCode} />
                  )
                }
              />
              {isMultiMode ? (
                multiModel.seriesMeta.map((series) => (
                  <Line
                    key={series.seriesKey}
                    type="monotone"
                    dataKey={series.seriesKey}
                    name={series.label}
                    stroke={series.color}
                    strokeWidth={2}
                    dot={{ r: 2.5, fill: series.color, stroke: "#fff", strokeWidth: 1 }}
                    activeDot={{ r: 4, fill: series.color, stroke: "#fff", strokeWidth: 2 }}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                ))
              ) : (
                <Line
                  type="monotone"
                  dataKey="plotValue"
                  name={title}
                  stroke={color}
                  strokeWidth={2}
                  dot={renderSingleDot}
                  activeDot={{ r: 4, fill: color, stroke: "#fff", strokeWidth: 2 }}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              )}
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="chart-empty-state">{emptyMessage}</p>
        )}
      </div>
    </section>
  );
}

export default ElectricalTrendChart;
