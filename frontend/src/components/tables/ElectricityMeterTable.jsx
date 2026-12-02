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

const columns = [
  { key: "meterId", label: "Meter ID", type: "text" },
  { key: "name", label: "Meter name", type: "text" },
  { key: "area", label: "Plant / area", type: "text" },
  { key: "energyConsumption", label: "Energy (kWh)", type: "number", digits: 0 },
  { key: "voltage", label: "Voltage (V)", type: "number", digits: 1 },
  { key: "current", label: "Current (A)", type: "number", digits: 1 },
  { key: "powerFactor", label: "Power factor", type: "number", digits: 2 },
  { key: "lastCommunication", label: "Last communication", type: "date" },
  { key: "qualityStatus", label: "Data quality", type: "text" },
];

const qualityFilters = ["valid", "stale", "missing", "invalid", "offline"];

function getSortValue(row, column) {
  if (column === "lastCommunication") {
    return row.lastCommunication ? new Date(row.lastCommunication).getTime() : null;
  }
  if (column === "area") {
    return `${row.plantId} ${row.area}`;
  }
  return row[column];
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
  if (column.key === "area") {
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

function ElectricityMeterTable({ rows }) {
  const [search, setSearch] = useState("");
  const [qualityFilter, setQualityFilter] = useState("all");
  const [sortColumn, setSortColumn] = useState("meterId");
  const [sortDirection, setSortDirection] = useState("ascending");
  const [page, setPage] = useState(1);

  const filteredRows = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();

    return rows.filter((row) => {
      const matchesSearch =
        !normalizedSearch ||
        [row.meterId, row.name, row.plantId, row.area]
          .join(" ")
          .toLowerCase()
          .includes(normalizedSearch);
      const matchesQuality =
        qualityFilter === "all" || row.qualityStatus === qualityFilter;

      return matchesSearch && matchesQuality;
    });
  }, [rows, search, qualityFilter]);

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

  function updateSearch(value) {
    setSearch(value);
    setPage(1);
  }

  function updateQualityFilter(value) {
    setQualityFilter(value);
    setPage(1);
  }

  function sortBy(column) {
    if (sortColumn === column) {
      setSortDirection((direction) =>
        direction === "ascending" ? "descending" : "ascending",
      );
    } else {
      setSortColumn(column);
      setSortDirection("ascending");
    }
  }

  return (
    <section className="electricity-panel meter-panel" aria-labelledby="meter-table-title">
      <div className="electricity-panel-heading meter-panel-heading">
        <div>
          <p className="electricity-kicker">METER MONITORING</p>
          <h2 id="meter-table-title">Electrical meters</h2>
          <p className="panel-description">
            Sample meter snapshots with communication and data-quality status.
          </p>
        </div>
        <span className="record-count">{rows.length} meters</span>
      </div>

      <div className="table-toolbar">
        <label className="meter-search">
          <Search size={16} aria-hidden="true" />
          <span className="visually-hidden">Search meters</span>
          <input
            type="search"
            value={search}
            onChange={(event) => updateSearch(event.target.value)}
            placeholder="Search meter, name, or area"
            aria-label="Search meters"
          />
        </label>

        <label className="quality-filter">
          <span>Data quality</span>
          <select
            value={qualityFilter}
            onChange={(event) => updateQualityFilter(event.target.value)}
            aria-label="Filter by data quality"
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

      <div className="meter-table-scroll">
        <table className="meter-table">
          <thead>
            <tr>
              {columns.map((column) => {
                const isSorted = sortColumn === column.key;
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
                      onClick={() => sortBy(column.key)}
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
                <td className="meter-empty-cell" colSpan={columns.length}>
                  No meters match the current search or quality filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="meter-table-footer">
        <span>
          Showing {firstItem}–{lastItem} of {sortedRows.length} meters
        </span>
        <div className="pagination-controls" aria-label="Meter table pagination">
          <button
            type="button"
            aria-label="Previous page"
            onClick={() => setPage(currentPage - 1)}
            disabled={currentPage <= 1}
          >
            <ChevronLeft size={15} aria-hidden="true" />
          </button>
          <span>Page {currentPage} of {pageCount}</span>
          <button
            type="button"
            aria-label="Next page"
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

export default ElectricityMeterTable;
