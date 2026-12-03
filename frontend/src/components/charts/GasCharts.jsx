import { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatChartTimestamp, formatNumber } from "../../utils/formatters";

const periodDetails = {
  Today: { scope: "hourly", title: "Hourly gas consumption" },
  Week: { scope: "daily", title: "Daily gas consumption" },
  Month: { scope: "monthly", title: "Monthly gas consumption" },
};

const meterColors = [
  "#3678c8",
  "#1593a2",
  "#866bc2",
  "#c4862d",
  "#438d71",
  "#c16464",
];
const previousColor = "#8a9bb0";

function qualityLabel(status) {
  return status ? status.charAt(0).toUpperCase() + status.slice(1) : "Unknown";
}

function ConsumptionTooltip({ active, payload, label, unit, scope }) {
  if (!active || !payload?.length) {
    return null;
  }

  const point = payload[0]?.payload;
  const windows = [
    { key: "currentValue", label: "Current sample window", color: "#3678c8" },
    { key: "previousValue", label: "Previous sample window", color: previousColor },
  ];

  return (
    <div className="gas-chart-tooltip">
      <strong>{formatChartTimestamp(label, scope)}</strong>
      {windows.map((window) => (
        <span key={window.key}>
          <span>
            <i style={{ backgroundColor: window.color }} />
            {window.label}
          </span>
          <b>
            {point[window.key] === null
              ? "Unavailable"
              : `${formatNumber(point[window.key], 1)} ${unit}`}
          </b>
          <small>
            {qualityLabel(point[`${window.key}Quality`])} ·{" "}
            {point[`${window.key}Coverage`] ?? 0} of {point.expectedCount} meters
          </small>
        </span>
      ))}
    </div>
  );
}

function buildConsumptionComparison(readings) {
  const expectedCount = new Set(readings.map((reading) => reading.meterId)).size;
  const pointsByIndex = new Map();
  const priorities = { valid: 0, stale: 1, missing: 2, invalid: 3, offline: 4 };

  readings.forEach((reading) => {
    const point = pointsByIndex.get(reading.intervalIndex) ?? {
      intervalIndex: reading.intervalIndex,
      timestamp: reading.timestamp,
      expectedCount,
      currentValue: 0,
      currentCoverage: 0,
      currentQuality: null,
      currentUnavailableQuality: null,
      previousValue: 0,
      previousCoverage: 0,
      previousQuality: null,
      previousUnavailableQuality: null,
    };
    const valueKey =
      reading.comparisonWindow === "previous"
        ? "previousValue"
        : "currentValue";
    const coverageKey =
      reading.comparisonWindow === "previous"
        ? "previousCoverage"
        : "currentCoverage";
    const qualityKey =
      reading.comparisonWindow === "previous"
        ? "previousQuality"
        : "currentQuality";
    const unavailableKey =
      reading.comparisonWindow === "previous"
        ? "previousUnavailableQuality"
        : "currentUnavailableQuality";

    if (
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
    ) {
      point[valueKey] += reading.value;
      point[coverageKey] += 1;
      point[qualityKey] =
        point[qualityKey] === "stale" || reading.qualityStatus === "stale"
          ? "stale"
          : "valid";
    } else if (
      !point[unavailableKey] ||
      priorities[reading.qualityStatus] > priorities[point[unavailableKey]]
    ) {
      point[unavailableKey] = reading.qualityStatus;
    }

    if (reading.comparisonWindow === "current") {
      point.timestamp = reading.timestamp;
    }
    pointsByIndex.set(reading.intervalIndex, point);
  });

  return [...pointsByIndex.values()]
    .sort((left, right) => left.intervalIndex - right.intervalIndex)
    .map((point) => ({
      ...point,
      currentValue: point.currentCoverage ? point.currentValue : null,
      currentQuality:
        point.currentQuality ?? point.currentUnavailableQuality ?? "missing",
      previousValue: point.previousCoverage ? point.previousValue : null,
      previousQuality:
        point.previousQuality ?? point.previousUnavailableQuality ?? "missing",
    }));
}

export function GasConsumptionComparisonChart({
  readings,
  reportingPeriod,
  unit,
}) {
  const data = useMemo(
    () => buildConsumptionComparison(readings),
    [readings],
  );
  const details = periodDetails[reportingPeriod] ?? periodDetails.Today;
  const hasValues = data.some(
    (point) =>
      Number.isFinite(point.currentValue) ||
      Number.isFinite(point.previousValue),
  );

  return (
    <section className="gas-panel" aria-labelledby="gas-consumption-title">
      <div className="gas-panel-heading">
        <div>
          <p className="gas-kicker">CONSUMPTION ANALYSIS</p>
          <h2 id="gas-consumption-title">{details.title}</h2>
          <p className="gas-panel-description">
            Compare current and previous illustrative sample windows. The
            selected plant&apos;s configured gas unit is used throughout.
          </p>
        </div>
        <span className="gas-unit-label">{unit}</span>
      </div>

      <div className="gas-chart-legend">
        <span>
          <i className="gas-legend-current" />
          Current sample window
        </span>
        <span>
          <i className="gas-legend-previous" />
          Previous sample window
        </span>
        <span>
          <i className="gas-legend-stale" />
          Includes stale data
        </span>
        <span className="gas-coverage-note">
          Tooltips show contributing meter coverage.
        </span>
      </div>

      <div className="gas-consumption-chart-frame">
        {hasValues ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              margin={{ top: 8, right: 12, left: 3, bottom: 4 }}
              barGap={3}
            >
              <CartesianGrid vertical={false} stroke="#edf1f6" />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(value) =>
                  formatChartTimestamp(value, details.scope)
                }
                axisLine={false}
                tickLine={false}
                minTickGap={20}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                width={63}
                tickFormatter={(value) => formatNumber(value, 0)}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <Tooltip
                content={
                  <ConsumptionTooltip unit={unit} scope={details.scope} />
                }
                cursor={{ fill: "#f3f7fc" }}
              />
              <Bar
                dataKey="currentValue"
                name="Current sample window"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              >
                {data.map((point) => (
                  <Cell
                    key={`current-${point.intervalIndex}`}
                    fill={
                      point.currentQuality === "stale" ? "#d99a2b" : "#3678c8"
                    }
                  />
                ))}
              </Bar>
              <Bar
                dataKey="previousValue"
                name="Previous sample window"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              >
                {data.map((point) => (
                  <Cell
                    key={`previous-${point.intervalIndex}`}
                    fill={
                      point.previousQuality === "stale"
                        ? "#d99a2b"
                        : previousColor
                    }
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="gas-empty-state">
            No usable consumption readings are available for this period.
          </p>
        )}
      </div>
    </section>
  );
}

function buildTrendSeries(readings, meters) {
  const pointsByTimestamp = new Map();
  const availableKeys = new Set();

  readings.forEach((reading) => {
    const point = pointsByTimestamp.get(reading.timestamp) ?? {
      timestamp: reading.timestamp,
    };
    const hasValue =
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value);

    point[reading.meterId] = hasValue ? reading.value : null;
    point[`${reading.meterId}Quality`] = reading.qualityStatus;
    if (hasValue) {
      availableKeys.add(reading.meterId);
    }
    pointsByTimestamp.set(reading.timestamp, point);
  });

  const series = meters
    .map((meter, index) => ({
      key: meter.meterId,
      name: meter.name,
      color: meterColors[index % meterColors.length],
    }))
    .filter((item) => availableKeys.has(item.key));
  const data = [...pointsByTimestamp.values()].sort((left, right) =>
    left.timestamp.localeCompare(right.timestamp),
  );

  return { data, series };
}

function TrendTooltip({ active, payload, label, unit }) {
  if (!active || !payload?.length) {
    return null;
  }

  const point = payload[0]?.payload;
  const values = payload
    .map((item) => ({
      name: item.name,
      color: item.color,
      value: item.value,
      quality: point[`${item.dataKey}Quality`],
    }))
    .filter((item) => item.value !== null && item.value !== undefined);

  return (
    <div className="gas-chart-tooltip">
      <strong>{formatChartTimestamp(label, "performance")}</strong>
      {values.map((item) => (
        <span key={item.name}>
          <span>
            <i style={{ backgroundColor: item.color }} />
            {item.name}
          </span>
          <b>
            {formatNumber(item.value, 2)} {unit}
          </b>
          <small>{qualityLabel(item.quality)} sample</small>
        </span>
      ))}
    </div>
  );
}

export function GasTrendChart({
  title,
  readings,
  meters,
  selectedMeterId,
  unit,
  parameter,
}) {
  const { data, series } = useMemo(
    () => buildTrendSeries(readings, meters),
    [readings, meters],
  );
  const chartId = `gas-trend-${parameter}`;

  return (
    <section className="gas-panel" aria-labelledby={chartId}>
      <div className="gas-panel-heading">
        <div>
          <p className="gas-kicker">METER-WISE PERFORMANCE</p>
          <h2 id={chartId}>{title}</h2>
          <p className="gas-panel-description">
            Illustrative hourly trends. No safety limits or alarm thresholds are
            configured.
          </p>
        </div>
        <span className="gas-unit-label">{unit}</span>
      </div>

      {series.length ? (
        <>
          <div className="gas-series-legend" aria-label={`${title} meter series`}>
            {series.map((item) => (
              <span key={item.key}>
                <i style={{ backgroundColor: item.color }} />
                {item.name}
              </span>
            ))}
          </div>
          <div className="gas-trend-chart-frame">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={data}
                margin={{ top: 8, right: 12, left: 3, bottom: 4 }}
              >
                <CartesianGrid vertical={false} stroke="#edf1f6" />
                <XAxis
                  dataKey="timestamp"
                  tickFormatter={(value) =>
                    formatChartTimestamp(value, "performance")
                  }
                  axisLine={false}
                  tickLine={false}
                  minTickGap={20}
                  tick={{ fill: "#8290a3", fontSize: 9 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  width={55}
                  domain={["auto", "auto"]}
                  tickFormatter={(value) => formatNumber(value, 1)}
                  tick={{ fill: "#8290a3", fontSize: 9 }}
                />
                <Tooltip content={<TrendTooltip unit={unit} />} />
                {series.map((item) => {
                  const selected = item.key === selectedMeterId;
                  return (
                    <Line
                      key={item.key}
                      type="monotone"
                      dataKey={item.key}
                      name={item.name}
                      stroke={item.color}
                      strokeWidth={selected ? 2.5 : 1.5}
                      strokeOpacity={selected ? 1 : 0.65}
                      dot={false}
                      activeDot={{ r: 4, strokeWidth: 0 }}
                      connectNulls={false}
                      isAnimationActive={false}
                    />
                  );
                })}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </>
      ) : (
        <p className="gas-empty-state">No usable trend readings are available.</p>
      )}
    </section>
  );
}

function AreaTooltip({ active, payload, unit }) {
  if (!active || !payload?.length) {
    return null;
  }

  const area = payload[0]?.payload;
  return (
    <div className="gas-chart-tooltip">
      <strong>{area.area}</strong>
      <span>
        <span>Consumption</span>
        <b>
          {area.consumption === null
            ? "Unavailable"
            : `${formatNumber(area.consumption, 1)} ${unit}`}
        </b>
        <small>
          {qualityLabel(area.qualityStatus)} · {area.sourceName}
        </small>
      </span>
    </div>
  );
}

export function GasAreaConsumptionChart({
  areas,
  selectedAreaId,
  onSelectArea,
  unit,
}) {
  const chartData = areas.filter((area) => Number.isFinite(area.consumption));

  return (
    <section className="gas-panel" aria-labelledby="gas-area-chart-title">
      <div className="gas-panel-heading">
        <div>
          <p className="gas-kicker">AREA &amp; SOURCE ANALYSIS</p>
          <h2 id="gas-area-chart-title">Gas consumption by mapped area</h2>
          <p className="gas-panel-description">
            Select an illustrative area to view its source and associated meter.
          </p>
        </div>
        <span className="gas-unit-label">{unit}</span>
      </div>

      <p className="gas-area-disclaimer">
        Area and source names are illustrative mappings, not confirmed plant
        infrastructure. Contribution is based on available valid or stale samples.
      </p>

      <div className="gas-area-chart-frame">
        {chartData.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={chartData}
              layout="vertical"
              margin={{ top: 8, right: 16, left: 7, bottom: 3 }}
              barCategoryGap="24%"
            >
              <CartesianGrid horizontal={false} stroke="#edf1f6" />
              <XAxis
                type="number"
                axisLine={false}
                tickLine={false}
                tickFormatter={(value) => formatNumber(value, 0)}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <YAxis
                type="category"
                dataKey="area"
                width={112}
                axisLine={false}
                tickLine={false}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <Tooltip content={<AreaTooltip unit={unit} />} />
              <Bar
                dataKey="consumption"
                name="Gas consumption"
                radius={[0, 4, 4, 0]}
                isAnimationActive={false}
              >
                {chartData.map((area) => (
                  <Cell
                    key={area.areaId}
                    fill={
                      area.areaId === selectedAreaId ? "#3678c8" : "#82a2c6"
                    }
                    cursor="pointer"
                    onClick={() => onSelectArea(area.areaId)}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="gas-empty-state">No area consumption is available.</p>
        )}
      </div>
    </section>
  );
}
