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

const compressorColors = [
  "#3678c8",
  "#1593a2",
  "#866bc2",
  "#c4862d",
  "#438d71",
  "#c16464",
  "#527f9f",
  "#a0648d",
];
const supplyColor = "#203b5e";
const periodScopes = { Today: "hourly", Week: "daily", Month: "monthly" };

function qualityLabel(status) {
  return status ? status.charAt(0).toUpperCase() + status.slice(1) : "Unknown";
}

function ChartTooltip({ active, payload, label, unit, mode }) {
  if (!active || !payload?.length) {
    return null;
  }

  if (mode === "trend") {
    const point = payload[0]?.payload;
    const series = payload
      .map((item) => ({
        name: item.name,
        value: item.value,
        status: point?.[`${item.dataKey}Quality`],
      }))
      .filter((item) => item.value !== null && item.value !== undefined);

    return (
      <div className="air-chart-tooltip">
        <strong>{formatChartTimestamp(label, "performance")}</strong>
        {series.map((item) => (
          <span key={item.name}>
            <span>
              <i style={{ backgroundColor: item.color }} />
              {item.name}
            </span>
            <b>
              {formatNumber(item.value, 2)} {unit}
            </b>
            <small>{qualityLabel(item.status)} sample</small>
          </span>
        ))}
      </div>
    );
  }

  if (mode === "efficiency") {
    const point = payload[0]?.payload;
    return (
      <div className="air-chart-tooltip">
        <strong>{point?.name ?? label}</strong>
        <span>
          <span>Specific power</span>
          <b>{formatNumber(point?.value, 2)} {unit}</b>
          <small>Valid paired sample readings</small>
        </span>
      </div>
    );
  }

  const point = payload[0]?.payload;
  return (
    <div className="air-chart-tooltip">
      <strong>{formatChartTimestamp(label, periodScopes[mode] ?? "hourly")}</strong>
      <span>
        <span>Available sample readings</span>
        <b>
          {point?.value === null || point?.value === undefined
            ? "Unavailable"
            : `${formatNumber(point.value, 1)} ${unit}`}
        </b>
        <small>
          {qualityLabel(point?.qualityStatus)}
          {point?.availableCount !== undefined
            ? ` · ${point.availableCount} of ${point.expectedCount} compressors`
            : ""}
        </small>
      </span>
    </div>
  );
}

function buildConsumptionSeries(readings) {
  const expectedCount = new Set(
    readings.map((reading) => reading.compressorId).filter(Boolean),
  ).size;
  const pointsByTimestamp = new Map();

  readings.forEach((reading) => {
    const point = pointsByTimestamp.get(reading.timestamp) ?? {
      timestamp: reading.timestamp,
      value: 0,
      availableCount: 0,
      expectedCount,
      qualityStatus: null,
      unavailableQuality: null,
    };

    if (
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
    ) {
      point.value += reading.value;
      point.availableCount += 1;
      if (reading.qualityStatus === "stale") {
        point.qualityStatus = "stale";
      } else if (!point.qualityStatus) {
        point.qualityStatus = "valid";
      }
    } else if (
      !point.unavailableQuality ||
      ["missing", "invalid", "offline"].indexOf(reading.qualityStatus) >
        ["missing", "invalid", "offline"].indexOf(point.unavailableQuality)
    ) {
      point.unavailableQuality = reading.qualityStatus;
    }

    pointsByTimestamp.set(reading.timestamp, point);
  });

  return [...pointsByTimestamp.values()]
    .sort((left, right) => left.timestamp.localeCompare(right.timestamp))
    .map((point) => ({
      ...point,
      value: point.availableCount ? point.value : null,
      qualityStatus:
        point.qualityStatus ?? point.unavailableQuality ?? "missing",
    }));
}

export function CompressedAirConsumptionChart({
  readings,
  reportingPeriod,
}) {
  const data = useMemo(() => buildConsumptionSeries(readings), [readings]);

  return (
    <section className="air-panel" aria-labelledby="air-consumption-title">
      <div className="air-panel-heading">
        <div>
          <p className="air-kicker">CONSUMPTION ANALYSIS</p>
          <h2 id="air-consumption-title">
            {reportingPeriod === "Today"
              ? "Hourly air consumption"
              : reportingPeriod === "Week"
                ? "Daily air consumption"
                : "Monthly air consumption"}
          </h2>
          <p className="air-panel-description">
            Available valid and stale sample compressor readings, grouped by
            interval. Unavailable channels are not replaced with zero.
          </p>
        </div>
        <span className="air-unit-label">Nm³</span>
      </div>

      <div className="air-chart-legend">
        <span>
          <i className="air-legend-valid" />
          Valid sample
        </span>
        <span>
          <i className="air-legend-stale" />
          Stale sample
        </span>
        <span className="air-coverage-note">
          Partial coverage is shown in each tooltip.
        </span>
      </div>

      <div className="air-consumption-chart-frame">
        {data.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              margin={{ top: 10, right: 12, left: 0, bottom: 3 }}
              barCategoryGap="24%"
            >
              <CartesianGrid stroke="#edf1f6" vertical={false} />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(value) =>
                  formatChartTimestamp(value, periodScopes[reportingPeriod])
                }
                tick={{ fill: "#8290a3", fontSize: 9 }}
                axisLine={{ stroke: "#dce3ec" }}
                tickLine={false}
                minTickGap={20}
              />
              <YAxis
                tick={{ fill: "#8290a3", fontSize: 9 }}
                axisLine={false}
                tickLine={false}
                width={52}
                tickFormatter={(value) => formatNumber(value, 0)}
              />
              <Tooltip
                content={
                  <ChartTooltip
                    unit="Nm³"
                    mode={reportingPeriod}
                  />
                }
                cursor={{ fill: "rgba(54, 120, 200, 0.06)" }}
              />
              <Bar dataKey="value" name="Air consumption" radius={[4, 4, 0, 0]}>
                {data.map((point) => (
                  <Cell
                    key={point.timestamp}
                    fill={point.qualityStatus === "stale" ? "#d99a2b" : "#3678c8"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="air-empty-state">No consumption readings are available.</p>
        )}
      </div>
    </section>
  );
}

function buildTrendSeries(readings, compressors) {
  const pointsByTimestamp = new Map();
  const availableKeys = new Set();

  readings.forEach((reading) => {
    const key = reading.compressorId ?? "supplyPressure";
    const point = pointsByTimestamp.get(reading.timestamp) ?? {
      timestamp: reading.timestamp,
    };
    const hasValue =
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value);

    point[key] = hasValue ? reading.value : null;
    point[`${key}Quality`] = reading.qualityStatus;
    if (hasValue) {
      availableKeys.add(key);
    }
    pointsByTimestamp.set(reading.timestamp, point);
  });

  const data = [...pointsByTimestamp.values()].sort((left, right) =>
    left.timestamp.localeCompare(right.timestamp),
  );
  const series = compressors
    .map((compressor, index) => ({
      key: compressor.compressorId,
      name: compressor.name,
      color: compressorColors[index % compressorColors.length],
      compressorId: compressor.compressorId,
    }))
    .filter((item) => availableKeys.has(item.key));

  if (availableKeys.has("supplyPressure")) {
    series.push({
      key: "supplyPressure",
      name: "Sample supply header",
      color: supplyColor,
      compressorId: null,
    });
  }

  return { data, series };
}

export function CompressedAirTrendChart({
  title,
  description,
  readings,
  compressors,
  selectedCompressorId,
  unit,
  parameter,
}) {
  const { data, series } = useMemo(
    () => buildTrendSeries(readings, compressors),
    [readings, compressors],
  );
  const chartId = `air-trend-${parameter}`;

  return (
    <section className="air-panel" aria-labelledby={chartId}>
      <div className="air-panel-heading">
        <div>
          <p className="air-kicker">PRESSURE &amp; FLOW ANALYSIS</p>
          <h2 id={chartId}>{title}</h2>
          <p className="air-panel-description">{description}</p>
        </div>
        <span className="air-unit-label">{unit}</span>
      </div>

      {series.length ? (
        <>
          <div className="air-series-legend" aria-label={`${title} series`}>
            {series.map((item) => (
              <span key={item.key}>
                <i style={{ backgroundColor: item.color }} />
                {item.name}
              </span>
            ))}
          </div>
          <div className="air-trend-chart-frame">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={data}
                margin={{ top: 10, right: 12, left: 0, bottom: 3 }}
              >
                <CartesianGrid stroke="#edf1f6" vertical={false} />
                <XAxis
                  dataKey="timestamp"
                  tickFormatter={(value) =>
                    formatChartTimestamp(value, "performance")
                  }
                  tick={{ fill: "#8290a3", fontSize: 9 }}
                  axisLine={{ stroke: "#dce3ec" }}
                  tickLine={false}
                  minTickGap={20}
                />
                <YAxis
                  tick={{ fill: "#8290a3", fontSize: 9 }}
                  axisLine={false}
                  tickLine={false}
                  width={48}
                  domain={["auto", "auto"]}
                  tickFormatter={(value) => formatNumber(value, 1)}
                />
                <Tooltip
                  content={<ChartTooltip unit={unit} mode="trend" />}
                  cursor={{ stroke: "#cfd8e5", strokeDasharray: "3 3" }}
                />
                {series.map((item) => {
                  const isSelected =
                    item.compressorId === selectedCompressorId;
                  return (
                    <Line
                      key={item.key}
                      type="monotone"
                      dataKey={item.key}
                      name={item.name}
                      stroke={item.color}
                      strokeWidth={item.compressorId === null || isSelected ? 2.4 : 1.4}
                      strokeOpacity={
                        item.compressorId === null || isSelected ? 1 : 0.62
                      }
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
        <p className="air-empty-state">No valid trend readings are available.</p>
      )}
    </section>
  );
}

export function CompressedAirEfficiencyChart({
  compressors,
  selectedCompressorId,
}) {
  const data = useMemo(
    () =>
      compressors
        .filter((compressor) => Number.isFinite(compressor.specificPower))
        .map((compressor) => ({
          compressorId: compressor.compressorId,
          name: compressor.name,
          value: compressor.specificPower,
        })),
    [compressors],
  );

  return (
    <section className="air-panel" aria-labelledby="air-efficiency-title">
      <div className="air-panel-heading">
        <div>
          <p className="air-kicker">ENERGY EFFICIENCY</p>
          <h2 id="air-efficiency-title">Specific power by compressor</h2>
          <p className="air-panel-description">
            Calculated only from valid paired power-demand and positive airflow
            readings. No leakage diagnostic is inferred.
          </p>
        </div>
        <span className="air-unit-label">kW / (Nm³/min)</span>
      </div>

      <div className="air-efficiency-chart-frame">
        {data.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              margin={{ top: 10, right: 12, left: 0, bottom: 5 }}
              barCategoryGap="32%"
            >
              <CartesianGrid stroke="#edf1f6" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fill: "#8290a3", fontSize: 9 }}
                axisLine={{ stroke: "#dce3ec" }}
                tickLine={false}
                interval={0}
                tickFormatter={(name) => name.replace("Sample compressor ", "")}
              />
              <YAxis
                tick={{ fill: "#8290a3", fontSize: 9 }}
                axisLine={false}
                tickLine={false}
                width={48}
                tickFormatter={(value) => formatNumber(value, 1)}
              />
              <Tooltip
                content={<ChartTooltip unit="kW / (Nm³/min)" mode="efficiency" />}
                cursor={{ fill: "rgba(54, 120, 200, 0.06)" }}
              />
              <Bar dataKey="value" name="Specific power" radius={[4, 4, 0, 0]}>
                {data.map((item) => (
                  <Cell
                    key={item.compressorId}
                    fill={
                      item.compressorId === selectedCompressorId
                        ? "#3678c8"
                        : "#86a2c2"
                    }
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="air-empty-state">
            Specific power is unavailable because no valid paired measurements exist.
          </p>
        )}
      </div>
    </section>
  );
}
