import { useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Search,
} from "lucide-react";
import QualityStatusBadge from "../common/QualityStatusBadge";
import { formatNumber, formatTimestamp } from "../../utils/formatters";

const pageSize = 5;
const qualityFilters = ["valid", "stale", "missing", "invalid", "offline"];

function getSortValue(row, column) {
  if (column.key === "lastCommunication") {
    return row.lastCommunication
      ? new Date(row.lastCommunication).getTime()
      : null;
  }
  if (column.key === "plantArea") {
    return `${row.plantId} ${row.area}`;
  }
  return row[column.key];
}

function compareRows(left, right, column, direction) {
  const leftValue = getSortValue(left, column);
  const rightValue = getSortValue(right, column);

  if (leftValue === null || leftValue === undefined) {
    return rightValue === null || rightValue === undefined ? 0 : 1;
  }
  if (rightValue === null || rightValue === undefined) {
    return -1;
  }

  const comparison =
    typeof leftValue === "string"
      ? leftValue.localeCompare(rightValue, undefined, { numeric: true })
      : leftValue - rightValue;

  return direction === "ascending" ? comparison : -comparison;
}

function renderCell(row, column) {
  if (column.key === "plantArea") {
    return `${row.plantId} / ${row.area}`;
  }
  if (column.key === "lastCommunication") {
    return formatTimestamp(row.lastCommunication);
  }
  if (column.key === "qualityStatus") {
    return <QualityStatusBadge status={row.qualityStatus} />;
  }
  if (column.type === "number") {
    return formatNumber(row[column.key], column.digits);
  }
  return row[column.key] ?? "—";
}

function GasMeterTable({
  rows,
  reportingPeriod,
  consumptionUnit,
  flowRateUnit,
  pressureUnit,
}) {
  const [search, setSearch] = useState("");
  const [areaFilter, setAreaFilter] = useState("all");
  const [qualityFilter, setQualityFilter] = useState("all");
  const [sortColumn, setSortColumn] = useState({
    key: "meterId",
    label: "Meter ID",
  });
  const [sortDirection, setSortDirection] = useState("ascending");
  const [page, setPage] = useState(1);
  const columns = [
    { key: "meterId", label: "Meter ID", type: "text" },
    { key: "name", label: "Meter name", type: "text" },
    { key: "gasType", label: "Gas type", type: "text" },
    { key: "plantArea", label: "Plant / area", type: "text" },
    {
      key: "consumption",
      label: `Consumption (${consumptionUnit})`,
      type: "number",
      digits: 1,
    },
    {
      key: "flowRate",
      label: `Flow rate (${flowRateUnit})`,
      type: "number",
      digits: 2,
    },
    {
      key: "pressure",
      label: `Pressure (${pressureUnit})`,
      type: "number",
      digits: 2,
    },
    { key: "lastCommunication", label: "Last communication", type: "date" },
    { key: "qualityStatus", label: "Data quality", type: "text" },
  ];
  const areas = useMemo(
    () =>
      [...new Map(rows.map((row) => [row.sourceId, row])).values()].sort(
        (left, right) => left.area.localeCompare(right.area),
      ),
    [rows],
  );

  const filteredRows = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();

    return rows.filter((row) => {
      const matchesSearch =
        !normalizedSearch ||
        [
          row.meterId,
          row.name,
          row.gasType,
          row.plantId,
          row.area,
          row.sourceName,
        ]
          .join(" ")
          .toLowerCase()
          .includes(normalizedSearch);
      const matchesArea =
        areaFilter === "all" || row.sourceId === areaFilter;
      const matchesQuality =
        qualityFilter === "all" || row.qualityStatus === qualityFilter;

      return matchesSearch && matchesArea && matchesQuality;
    });
  }, [rows, search, areaFilter, qualityFilter]);

  const sortedRows = useMemo(
    () =>
      [...filteredRows].sort((left, right) =>
        compareRows(left, right, sortColumn, sortDirection),
      ),
    [filteredRows, sortColumn, sortDirection],
  );
  const pageCount = Math.max(1, Math.ceil(sortedRows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const visibleRows = sortedRows.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize,
  );
  const firstItem = sortedRows.length ? (currentPage - 1) * pageSize + 1 : 0;
  const lastItem = Math.min(currentPage * pageSize, sortedRows.length);

  function updateFilters(update) {
    update();
    setPage(1);
  }

  function sortBy(column) {
    if (sortColumn.key === column.key) {
      setSortDirection((direction) =>
        direction === "ascending" ? "descending" : "ascending",
      );
    } else {
      setSortColumn(column);
      setSortDirection("ascending");
    }
  }

  return (
    <section className="gas-panel gas-meter-panel" aria-labelledby="gas-meter-title">
      <div className="gas-panel-heading">
        <div>
          <p className="gas-kicker">GAS METER MONITORING</p>
          <h2 id="gas-meter-title">Gas meters</h2>
          <p className="gas-panel-description">
            {reportingPeriod} sample totals in the configured gas type and unit.
            Unavailable readings remain blank.
          </p>
        </div>
        <span className="gas-record-count">{rows.length} meters</span>
      </div>

      <div className="gas-table-toolbar">
        <label className="gas-table-search">
          <Search size={16} aria-hidden="true" />
          <span className="gas-visually-hidden">Search gas meters</span>
          <input
            type="search"
            value={search}
            onChange={(event) =>
              updateFilters(() => setSearch(event.target.value))
            }
            placeholder="Search meter, gas type, source, or area"
            aria-label="Search gas meters"
          />
        </label>

        <div className="gas-table-filters">
          <label>
            <span>Area</span>
            <select
              value={areaFilter}
              onChange={(event) =>
                updateFilters(() => setAreaFilter(event.target.value))
              }
              aria-label="Filter gas meters by area"
            >
              <option value="all">All areas</option>
              {areas.map((area) => (
                <option key={area.sourceId} value={area.sourceId}>
                  {area.area}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>Data quality</span>
            <select
              value={qualityFilter}
              onChange={(event) =>
                updateFilters(() => setQualityFilter(event.target.value))
              }
              aria-label="Filter gas meters by data quality"
            >
              <option value="all">All statuses</option>
              {qualityFilters.map((status) => (
                <option key={status} value={status}>
                  {status.charAt(0).toUpperCase() + status.slice(1)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="gas-table-scroll">
        <table className="gas-meter-table">
          <thead>
            <tr>
              {columns.map((column) => {
                const isSorted = sortColumn.key === column.key;
                const SortIcon = isSorted
                  ? sortDirection === "ascending"
                    ? ArrowUp
                    : ArrowDown
                  : ArrowUpDown;

                return (
                  <th
                    key={column.key}
                    scope="col"
                    aria-sort={
                      isSorted
                        ? sortDirection === "ascending"
                          ? "ascending"
                          : "descending"
                        : "none"
                    }
                  >
                    <button
                      type="button"
                      onClick={() => sortBy(column)}
                      aria-label={`Sort by ${column.label}`}
                    >
                      {column.label}
                      <SortIcon size={12} aria-hidden="true" />
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {visibleRows.length ? (
              visibleRows.map((row) => (
                <tr key={row.meterId}>
                  {columns.map((column) => (
                    <td key={column.key}>{renderCell(row, column)}</td>
                  ))}
                </tr>
              ))
            ) : (
              <tr>
                <td className="gas-table-empty" colSpan={columns.length}>
                  No meters match the current search or filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="gas-table-footer">
        <span>
          Showing {firstItem}–{lastItem} of {sortedRows.length} meters
        </span>
        <div className="gas-pagination" aria-label="Gas meter table pagination">
          <button
            type="button"
            aria-label="Previous gas meter page"
            onClick={() => setPage(currentPage - 1)}
            disabled={currentPage <= 1}
          >
            <ChevronLeft size={15} aria-hidden="true" />
          </button>
          <span>Page {currentPage} of {pageCount}</span>
          <button
            type="button"
            aria-label="Next gas meter page"
            onClick={() => setPage(currentPage + 1)}
            disabled={currentPage >= pageCount}
          >
            <ChevronRight size={15} aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}

export default GasMeterTable;
