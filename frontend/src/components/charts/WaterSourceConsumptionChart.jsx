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

function SourceTooltip({ active, payload }) {
  if (!active || !payload?.length) {
    return null;
  }

  const source = payload[0].payload;

  return (
    <div className="water-chart-tooltip">
      <strong>{source.sourceName}</strong>
      <span>
        {source.plotValue === null
          ? "Consumption unavailable"
          : `${formatNumber(source.plotValue, 1)} KL`}
      </span>
      <small>
        Contribution: {formatNumber(source.contributionPercent, 1)}%
      </small>
      <small>Meter: {source.meterId}</small>
      <small>Data quality: {source.qualityStatus}</small>
    </div>
  );
}

function WaterSourceConsumptionChart({
  sources,
  selectedSourceId,
  onSelectSource,
}) {
  const chartData = sources.map((source) => ({
    ...source,
    chartLabel: source.sourceName.replace(/^Illustrative /, ""),
    plotValue:
      ["valid", "stale"].includes(source.qualityStatus) &&
      Number.isFinite(source.totalVolume)
        ? source.totalVolume
        : null,
  }));
  const hasValues = chartData.some((source) => source.plotValue !== null);

  return (
    <div className="water-source-chart-frame">
      {hasValues ? (
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={chartData}
            margin={{ top: 8, right: 12, left: 2, bottom: 8 }}
            onClick={(event) => {
              const sourceId = event?.activePayload?.[0]?.payload?.sourceId;
              if (sourceId) {
                onSelectSource(sourceId);
              }
            }}
          >
            <CartesianGrid vertical={false} stroke="#edf1f6" />
            <XAxis
              dataKey="chartLabel"
              axisLine={false}
              tickLine={false}
              interval={0}
              angle={-14}
              textAnchor="end"
              height={62}
              tick={{ fill: "#8290a3", fontSize: 8 }}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              width={58}
              tickFormatter={(value) => formatNumber(value, 0)}
              tick={{ fill: "#8290a3", fontSize: 9 }}
            />
            <Tooltip content={<SourceTooltip />} cursor={{ fill: "#f3f7fc" }} />
            <Bar
              dataKey="plotValue"
              name="Water consumption"
              radius={[4, 4, 0, 0]}
              isAnimationActive={false}
            >
              {chartData.map((source) => (
                <Cell
                  key={source.sourceId}
                  cursor="pointer"
                  onClick={() => onSelectSource(source.sourceId)}
                  fill={
                    source.sourceId === selectedSourceId
                      ? "#167f8c"
                      : source.qualityStatus === "stale"
                        ? "#d99a2b"
                        : "#76bcc2"
                  }
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      ) : (
        <p className="water-empty-state">
          No usable source-consumption readings are available.
        </p>
      )}
    </div>
  );
}

export default WaterSourceConsumptionChart;
