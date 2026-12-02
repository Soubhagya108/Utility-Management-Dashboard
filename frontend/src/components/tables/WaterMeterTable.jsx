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
  { key: "sourceName", label: "Source", type: "text" },
  { key: "area", label: "Plant / area", type: "text" },
  { key: "totalVolume", label: "Total volume (KL)", type: "number", digits: 1 },
  { key: "flowRate", label: "Flow rate (KL/hr)", type: "number", digits: 2 },
  { key: "lastCommunication", label: "Last communication", type: "date" },
  { key: "qualityStatus", label: "Data quality", type: "text" },
];

const qualityFilters = ["valid", "stale", "missing", "invalid", "offline"];

function compareRows(left, right, column, direction) {
  const leftValue =
    column === "lastCommunication"
      ? left.lastCommunication
        ? new Date(left.lastCommunication).getTime()
        : null
      : column === "area"
        ? `${left.plantId} ${left.area}`
        : left[column];
  const rightValue =
    column === "lastCommunication"
      ? right.lastCommunication
        ? new Date(right.lastCommunication).getTime()
        : null
      : column === "area"
        ? `${right.plantId} ${right.area}`
        : right[column];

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

function WaterMeterTable({ rows, sources }) {
  const [search, setSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [qualityFilter, setQualityFilter] = useState("all");
  const [sortColumn, setSortColumn] = useState("meterId");
  const [sortDirection, setSortDirection] = useState("ascending");
  const [page, setPage] = useState(1);

  const filteredRows = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();

    return rows.filter((row) => {
      const matchesSearch =
        !normalizedSearch ||
        [
          row.meterId,
          row.name,
          row.sourceName,
          row.plantId,
          row.area,
        ]
          .join(" ")
          .toLowerCase()
          .includes(normalizedSearch);
      const matchesSource =
        sourceFilter === "all" || row.sourceId === sourceFilter;
      const matchesQuality =
        qualityFilter === "all" || row.qualityStatus === qualityFilter;

      return matchesSearch && matchesSource && matchesQuality;
    });
  }, [rows, search, sourceFilter, qualityFilter]);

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
    <section className="water-panel water-meter-panel" aria-labelledby="water-meter-title">
      <div className="water-panel-heading">
        <div>
          <p className="water-kicker">METER MONITORING</p>
          <h2 id="water-meter-title">Water meters</h2>
          <p className="water-panel-description">
            Sample meter snapshots with communication and data-quality status.
          </p>
        </div>
        <span className="water-record-count">{rows.length} meters</span>
      </div>

      <div className="water-table-toolbar">
        <label className="water-meter-search">
          <Search size={16} aria-hidden="true" />
          <span className="water-visually-hidden">Search water meters</span>
          <input
            type="search"
            value={search}
            onChange={(event) =>
              updateFilters(() => setSearch(event.target.value))
            }
            placeholder="Search meter, source, or area"
            aria-label="Search water meters"
          />
        </label>

        <div className="water-table-filters">
          <label>
            <span>Source</span>
            <select
              value={sourceFilter}
              onChange={(event) =>
                updateFilters(() => setSourceFilter(event.target.value))
              }
              aria-label="Filter by water source"
            >
              <option value="all">All sources</option>
              {sources.map((source) => (
                <option key={source.sourceId} value={source.sourceId}>
                  {source.sourceName}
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
              aria-label="Filter water meters by data quality"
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

      <div className="water-table-scroll">
        <table className="water-meter-table">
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
                <td className="water-meter-empty" colSpan={columns.length}>
                  No meters match the current search or filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="water-table-footer">
        <span>Showing {firstItem}–{lastItem} of {sortedRows.length} meters</span>
        <div className="water-pagination" aria-label="Water meter table pagination">
          <button
            type="button"
            aria-label="Previous water meter page"
            onClick={() => setPage(currentPage - 1)}
            disabled={currentPage <= 1}
          >
            <ChevronLeft size={15} aria-hidden="true" />
          </button>
          <span>Page {currentPage} of {pageCount}</span>
          <button
            type="button"
            aria-label="Next water meter page"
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

export default WaterMeterTable;
