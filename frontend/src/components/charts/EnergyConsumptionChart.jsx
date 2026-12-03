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
  Today: { scope: "hourly", title: "Hourly energy consumption" },
  Week: { scope: "daily", title: "Daily energy consumption" },
  Month: { scope: "monthly", title: "Monthly energy consumption" },
};

function EnergyTooltip({ active, payload, label, measurement }) {
  if (!active || !payload?.length) {
    return null;
  }

  const reading = payload[0].payload;

  return (
    <div className="electricity-chart-tooltip">
      <strong>{label}</strong>
      <span>
        {reading.plotValue === null
          ? "No numeric reading"
          : `${formatNumber(reading.plotValue, 1)} ${measurement}`}
      </span>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function EnergyConsumptionChart({
  readings,
  reportingPeriod,
  measurement = "kWh",
}) {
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
    <section className="electricity-panel consumption-panel" aria-labelledby="consumption-title">
      <div className="electricity-panel-heading">
        <div>
          <p className="electricity-kicker">ENERGY CONSUMPTION ANALYSIS</p>
          <h2 id="consumption-title">{details.title}</h2>
          <p className="panel-description">
            {reportingPeriod === "Today"
              ? "Hourly readings for the selected plant."
              : reportingPeriod === "Week"
                ? "Daily readings for the selected plant."
                : "Monthly readings for the selected plant."}
          </p>
        </div>
        <span className="chart-unit-label">{measurement}</span>
      </div>

      <div className="chart-legend" aria-label="Chart data quality legend">
        <span><i className="legend-swatch legend-valid" />Valid reading</span>
        <span><i className="legend-swatch legend-stale" />Stale reading</span>
        <span>Gaps indicate unavailable or invalid values</span>
      </div>

      <div className="electricity-chart-frame">
        {hasValues ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 8, right: 12, left: 3, bottom: 4 }}>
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
                width={64}
                tickFormatter={(value) => `${formatNumber(value, 0)} ${measurement}`}
                tick={{ fill: "#8290a3", fontSize: 9 }}
              />
              <Tooltip
                content={<EnergyTooltip measurement={measurement} />}
                cursor={{ fill: "#f3f7fc" }}
              />
              <Bar dataKey="plotValue" name="Energy consumption" radius={[4, 4, 0, 0]}>
                {chartData.map((reading) => (
                  <Cell
                    key={`${reading.meterId}-${reading.timestamp}`}
                    fill={reading.qualityStatus === "stale" ? "#d99a2b" : "#3478d6"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="chart-empty-state">No usable readings are available for this period.</p>
        )}
      </div>
    </section>
  );
}

export default EnergyConsumptionChart;
