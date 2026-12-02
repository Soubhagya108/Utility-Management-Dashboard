import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatChartTimestamp, formatNumber } from "../../utils/formatters";

const periodDetails = {
  Today: { scope: "hourly", title: "Hourly water consumption" },
  Week: { scope: "daily", title: "Daily water consumption" },
  Month: { scope: "monthly", title: "Monthly water consumption" },
};

function ConsumptionTooltip({ active, payload, label }) {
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
          : `${formatNumber(reading.plotValue, 1)} KL`}
      </span>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function WaterConsumptionChart({ readings, reportingPeriod }) {
  const details = periodDetails[reportingPeriod] ?? periodDetails.Today;
  const chartData = readings.map((reading) => ({
    ...reading,
    label: formatChartTimestamp(reading.timestamp, details.scope),
    plotValue:
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
        ? reading.value
        : null,
  }));
  const hasValues = chartData.some((reading) => reading.plotValue !== null);

  return (
    <section className="water-panel" aria-labelledby="water-consumption-title">
      <div className="water-panel-heading">
        <div>
          <p className="water-kicker">WATER CONSUMPTION ANALYSIS</p>
          <h2 id="water-consumption-title">{details.title}</h2>
          <p className="water-panel-description">
            {reportingPeriod === "Today"
              ? "Hourly sample volumes for the selected plant."
              : reportingPeriod === "Week"
                ? "Daily sample volumes for the selected plant."
                : "Monthly sample volumes for the selected plant."}
          </p>
        </div>
        <span className="water-unit-label">KL</span>
      </div>

      <div className="water-chart-legend" aria-label="Chart data quality legend">
        <span><i className="water-legend-valid" />Valid reading</span>
        <span><i className="water-legend-stale" />Stale reading</span>
        <span>Gaps indicate unavailable or invalid data</span>
      </div>

      <div className="water-consumption-chart-frame">
        {hasValues ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={chartData}
              margin={{ top: 8, right: 12, left: 3, bottom: 4 }}
            >
              <CartesianGrid vertical={false} stroke="#edf1f6" />
              <XAxis
                dataKey="label"
                axisLine={false}
                tickLine={false}
                minTickGap={20}
                tick={{ fill: "#8290a3", fontSize: 10 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                width={58}
                tickFormatter={(value) => formatNumber(value, 0)}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <Tooltip
                content={<ConsumptionTooltip />}
                cursor={{ fill: "#f3f7fc" }}
              />
              <Bar
                dataKey="plotValue"
                name="Water consumption"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              >
                {chartData.map((reading) => (
                  <Cell
                    key={`${reading.meterId}-${reading.timestamp}`}
                    fill={reading.qualityStatus === "stale" ? "#d99a2b" : "#1593a2"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="water-empty-state">
            No usable water readings are available for this period.
          </p>
        )}
      </div>
    </section>
  );
}

export default WaterConsumptionChart;
