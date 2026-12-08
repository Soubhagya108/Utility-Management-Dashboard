import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import {
  getHistoricalConsumptionData,
  historicalConsumptionRanges,
  normalizeHistoricalConsumptionResponse,
} from "../../data/mock/historicalConsumptionData";
import { formatNumber } from "../../utils/formatters";
import "./HistoricalConsumptionAnalytics.css";

const utilities = ["Electricity", "Water", "Compressed air", "Gas", "Diesel"];

function formatPeriod(value, period) {
  if (!value) return "—";
  const date = new Date(
    period === "monthly" ? `${value}-01T00:00:00Z` : `${value}T00:00:00Z`,
  );
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-IN", {
    month: period === "monthly" ? "short" : undefined,
    year: period === "monthly" ? "2-digit" : undefined,
    day: period === "daily" ? "numeric" : undefined,
    timeZone: "UTC",
  }).format(date);
}

function getBarColor(item) {
  if (item.status === "month_to_date" || item.status === "day_to_date") {
    return "#1196a8";
  }
  if (item.qualityStatus === "stale" || item.qualityStatus === "partial") {
    return "#d99a2b";
  }
  return "#3478d6";
}

function ConsumptionTooltip({ active, payload, unit, period }) {
  const item = payload?.[0]?.payload;
  if (!active || !item) return null;

  return (
    <div className="historical-tooltip">
      <strong>{formatPeriod(item.period, period)}</strong>
      <span>
        {item.consumption === null
          ? "Consumption unavailable"
          : `${formatNumber(item.consumption, 1)} ${unit}`}
      </span>
      <small>
        Reporting status: {item.status.replaceAll("_", " ")}
      </small>
      <small>
        Data quality: {item.qualityStatus}
        {item.unavailableCount ? ` · ${item.unavailableCount} excluded` : ""}
      </small>
    </div>
  );
}

function ValueLabel({ x, y, value, index, data }) {
  if (!Number.isFinite(value)) return null;
  const item = data[index];
  return (
    <text
      x={x}
      y={y - 7}
      fill={item?.status === "month_to_date" ? "#087e8d" : "#52647b"}
      fontSize={10}
      textAnchor="middle"
    >
      {formatNumber(value, 1)}
    </text>
  );
}

function ComparisonCards({ comparison, unit }) {
  const hasChange = Number.isFinite(comparison.percentChange);
  const isIncrease = hasChange && comparison.percentChange > 0;
  const isDecrease = hasChange && comparison.percentChange < 0;
  const ChangeIcon = isIncrease ? ArrowUpRight : isDecrease ? ArrowDownRight : Minus;

  return (
    <div className="historical-comparison-grid" aria-label="Equivalent period comparison">
      <article className="historical-comparison-card">
        <span>Current month · MTD</span>
        <strong>
          {comparison.currentConsumption === null
            ? "Unavailable"
            : formatNumber(comparison.currentConsumption, 1)}
          {comparison.currentConsumption !== null && <small> {unit}</small>}
        </strong>
      </article>
      <article className="historical-comparison-card">
        <span>Selected range reported subtotal</span>
        <strong>
          {comparison.selectedRangeConsumption === null
            ? "Unavailable"
            : formatNumber(comparison.selectedRangeConsumption, 1)}
          {comparison.selectedRangeConsumption !== null && <small> {unit}</small>}
        </strong>
        <small>
          {comparison.unavailablePeriods
            ? `${comparison.unavailablePeriods} periods unavailable; excluded`
            : "All periods reported"}
        </small>
      </article>
      <article className="historical-comparison-card">
        <span>Previous equivalent period</span>
        <strong>
          {comparison.previousConsumption === null
            ? "Unavailable"
            : formatNumber(comparison.previousConsumption, 1)}
          {comparison.previousConsumption !== null && <small> {unit}</small>}
        </strong>
        <small>{comparison.previousPeriod}</small>
      </article>
      <article
        className={`historical-comparison-card historical-change ${isIncrease ? "increase" : ""} ${isDecrease ? "decrease" : ""}`}
      >
        <span>Change for equivalent period</span>
        <strong>
          <ChangeIcon size={16} aria-hidden="true" />
          {hasChange
            ? `${comparison.percentChange > 0 ? "+" : ""}${formatNumber(comparison.percentChange, 1)}%`
            : "Unavailable"}
        </strong>
        <small>
          {hasChange
            ? `${comparison.currentPeriod} vs ${comparison.previousPeriod}`
            : "No equivalent-period data supplied"}
        </small>
      </article>
    </div>
  );
}

function HistoricalConsumptionAnalytics({
  selectedPlant,
  utility: fixedUtility,
  showUtilitySelector = false,
  analyticsResponse = null,
}) {
  const [selectedUtility, setSelectedUtility] = useState(fixedUtility ?? "Electricity");
  const [range, setRange] = useState("12m");
  const utility = fixedUtility ?? selectedUtility;
  const analytics = useMemo(
    () =>
      analyticsResponse
        ? normalizeHistoricalConsumptionResponse(analyticsResponse, range)
        : getHistoricalConsumptionData({ plantId: selectedPlant, utility, range }),
    [analyticsResponse, selectedPlant, utility, range],
  );
  const chartData = useMemo(
    () =>
      analytics.data.map((item) => ({
        ...item,
        label: formatPeriod(item.period, analytics.period),
      })),
    [analytics.data, analytics.period],
  );
  const currentMonth = analytics.comparison.currentConsumption;
  const hasChartData = chartData.some((item) => Number.isFinite(item.consumption));
  const isMonthly = analytics.period === "monthly";

  return (
    <section
      className="historical-analytics-panel"
      aria-labelledby={`historical-title-${utility.replaceAll(" ", "-").toLowerCase()}`}
    >
      <div className="historical-analytics-heading">
        <div>
          <p className="historical-analytics-kicker">
            {fixedUtility ? "HISTORICAL UTILITY ANALYSIS" : "CONSUMPTION ANALYSIS"}
          </p>
          <h2 id={`historical-title-${utility.replaceAll(" ", "-").toLowerCase()}`}>
            {fixedUtility ? `${utility} consumption history` : "Historical Consumption Trends"}
          </h2>
          <p>
            {selectedPlant} · {utility}
            {isMonthly ? " · Monthly consumption" : " · Daily consumption"}
          </p>
        </div>
        <div className="historical-analytics-controls">
          {showUtilitySelector && (
            <label>
              <span>Utility</span>
              <select
                value={selectedUtility}
                onChange={(event) => setSelectedUtility(event.target.value)}
                aria-label="Select utility for historical trend"
              >
                {utilities.map((option) => (
                  <option key={option} value={option}>{option}</option>
                ))}
              </select>
            </label>
          )}
          <label>
            <span>Reporting range</span>
            <select
              value={range}
              onChange={(event) => setRange(event.target.value)}
              aria-label="Select historical reporting range"
            >
              {historicalConsumptionRanges.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <ComparisonCards comparison={analytics.comparison} unit={analytics.unit} />
      <p className="historical-selected-range">
        Selected range: {analytics.rangeLabel}
      </p>

      <div className="historical-chart-legend">
        <span><i className="historical-legend-swatch completed" />Completed period</span>
        <span><i className="historical-legend-swatch mtd" />Current month · MTD</span>
        <span><i className="historical-legend-swatch stale" />Stale or partial readings</span>
        <span className="historical-source-label">
          {analytics.source === "illustrative_demo" ? "Illustrative demo data" : "Backend data"}
        </span>
      </div>

      <div className="historical-chart-frame">
        {hasChartData ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={chartData}
              margin={{ top: 24, right: 12, left: 3, bottom: 4 }}
              barCategoryGap={isMonthly ? "26%" : "18%"}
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
                width={64}
                tickFormatter={(value) => formatNumber(value, 0)}
                tick={{ fill: "#8290a3", fontSize: 9 }}
                label={{
                  value: analytics.unit,
                  angle: -90,
                  position: "insideLeft",
                  fill: "#8290a3",
                  fontSize: 10,
                }}
              />
              <Tooltip
                content={<ConsumptionTooltip unit={analytics.unit} period={analytics.period} />}
                cursor={{ fill: "#f3f7fc" }}
              />
              <Bar dataKey="consumption" name={`Consumption (${analytics.unit})`} radius={[4, 4, 0, 0]}>
                {chartData.map((item) => (
                  <Cell key={item.period} fill={getBarColor(item)} />
                ))}
                <LabelList
                  dataKey="consumption"
                  content={(props) => (
                    <ValueLabel {...props} data={chartData} />
                  )}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <div className="historical-empty-state" role="status">
            <strong>
              {analytics.coverageStatus === "unavailable"
                ? "Historical readings unavailable for this range"
                : "No valid consumption readings"}
            </strong>
            <span>
              {analytics.unavailableReason ??
                "Missing, invalid, and offline readings are not represented as zero."}
            </span>
          </div>
        )}
      </div>

      <div className="historical-chart-footnote">
        <span>
          {currentMonth === null
            ? "Month-to-date value is unavailable."
            : `Current month-to-date: ${formatNumber(currentMonth, 1)} ${analytics.unit}.`}
        </span>
        <span>
          Equivalent-period change is shown only when matching comparison data is available;
          an incomplete month is never compared with a full previous month.
        </span>
      </div>
    </section>
  );
}

export default HistoricalConsumptionAnalytics;
