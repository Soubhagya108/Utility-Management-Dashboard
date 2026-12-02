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
import { formatNumber } from "../../utils/formatters";

function FeederTooltip({ active, payload }) {
  if (!active || !payload?.length) {
    return null;
  }

  const reading = payload[0].payload;

  return (
    <div className="electricity-chart-tooltip">
      <strong>{reading.feederName}</strong>
      <span>
        {reading.plotValue === null
          ? "No numeric reading"
          : `${formatNumber(reading.plotValue, 1)} kWh`}
      </span>
      <small>Data quality: {reading.qualityStatus}</small>
    </div>
  );
}

function FeederConsumptionChart({ feeders, selectedFeederId, onSelectFeeder }) {
  const chartData = feeders.map((feeder) => ({
    ...feeder,
    plotValue:
      ["valid", "stale"].includes(feeder.qualityStatus) &&
      Number.isFinite(feeder.value)
        ? feeder.value
        : null,
  }));
  const hasValues = chartData.some((feeder) => feeder.plotValue !== null);

  return (
    <div className="feeder-chart-frame">
      {hasValues ? (
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={chartData}
            margin={{ top: 8, right: 12, left: 2, bottom: 8 }}
            onClick={(event) => {
              const feederId = event?.activePayload?.[0]?.payload?.feederId;
              if (feederId) {
                onSelectFeeder(feederId);
              }
            }}
          >
            <CartesianGrid vertical={false} stroke="#edf1f6" />
            <XAxis
              dataKey="feederName"
              axisLine={false}
              tickLine={false}
              interval={0}
              angle={-12}
              textAnchor="end"
              height={52}
              tick={{ fill: "#8290a3", fontSize: 9 }}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              width={64}
              tickFormatter={(value) => `${formatNumber(value, 0)} kWh`}
              tick={{ fill: "#8290a3", fontSize: 9 }}
            />
            <Tooltip content={<FeederTooltip />} cursor={{ fill: "#f3f7fc" }} />
            <Bar dataKey="plotValue" name="Feeder energy" radius={[4, 4, 0, 0]}>
              {chartData.map((feeder) => (
                <Cell
                  key={feeder.feederId}
                  cursor="pointer"
                  fill={
                    feeder.feederId === selectedFeederId
                      ? "#1f5fae"
                      : feeder.qualityStatus === "stale"
                        ? "#d99a2b"
                        : "#79a9e3"
                  }
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      ) : (
        <p className="chart-empty-state">No usable feeder readings are available.</p>
      )}
    </div>
  );
}

export default FeederConsumptionChart;
