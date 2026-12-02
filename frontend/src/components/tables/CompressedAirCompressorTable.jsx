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
const statusFilters = ["Running", "Standby", "Maintenance", "Unavailable"];
const columns = [
  { key: "compressorId", label: "Compressor ID", type: "text" },
  { key: "name", label: "Compressor name", type: "text" },
  { key: "operatingStatus", label: "Operating status", type: "text" },
  { key: "airDelivery", label: "Air delivery (Nm³)", type: "number", digits: 0 },
  {
    key: "energyConsumption",
    label: "Energy (kWh)",
    type: "number",
    digits: 0,
  },
  {
    key: "operatingPressure",
    label: "Pressure (bar)",
    type: "number",
    digits: 2,
  },
  { key: "flowRate", label: "Flow (Nm³/hr)", type: "number", digits: 0 },
  { key: "runtimeHours", label: "Runtime (hr)", type: "number", digits: 1 },
  { key: "loadedHours", label: "Loaded (hr)", type: "number", digits: 1 },
  { key: "unloadedHours", label: "Unloaded (hr)", type: "number", digits: 1 },
  {
    key: "specificPower",
    label: "Specific power",
    type: "number",
    digits: 2,
  },
  { key: "lastCommunication", label: "Last communication", type: "date" },
  { key: "qualityStatus", label: "Data quality", type: "text" },
];

function compareRows(left, right, column, direction) {
  const leftValue =
    column === "lastCommunication"
      ? left.lastCommunication
        ? new Date(left.lastCommunication).getTime()
        : null
      : left[column.key];
  const rightValue =
    column === "lastCommunication"
      ? right.lastCommunication
        ? new Date(right.lastCommunication).getTime()
        : null
      : right[column.key];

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
  if (column.key === "operatingStatus") {
    const status = row.operatingStatus ?? "Unavailable";
    return (
      <span
        className={`air-operating-status air-operating-status-${status.toLowerCase()}`}
      >
        <i aria-hidden="true" />
        {status}
      </span>
    );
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

function CompressedAirCompressorTable({ rows, reportingPeriod }) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [qualityFilter, setQualityFilter] = useState("all");
  const [sortColumn, setSortColumn] = useState(columns[0]);
  const [sortDirection, setSortDirection] = useState("ascending");
  const [page, setPage] = useState(1);

  const filteredRows = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();

    return rows.filter((row) => {
      const matchesSearch =
        !normalizedSearch ||
        [
          row.compressorId,
          row.meterId,
          row.name,
          row.plantId,
          row.operatingStatus,
        ]
          .join(" ")
          .toLowerCase()
          .includes(normalizedSearch);
      const matchesStatus =
        statusFilter === "all" ||
        (statusFilter === "Unavailable"
          ? !row.operatingStatus
          : row.operatingStatus === statusFilter);
      const matchesQuality =
        qualityFilter === "all" || row.qualityStatus === qualityFilter;

      return matchesSearch && matchesStatus && matchesQuality;
    });
  }, [rows, search, statusFilter, qualityFilter]);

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
    <section className="air-panel air-compressor-panel" aria-labelledby="air-compressor-table-title">
      <div className="air-panel-heading">
        <div>
          <p className="air-kicker">COMPRESSOR MONITORING</p>
          <h2 id="air-compressor-table-title">Compressor performance</h2>
          <p className="air-panel-description">
            {reportingPeriod} sample totals with operating snapshot, runtime and
            data-quality status.
          </p>
        </div>
        <span className="air-record-count">{rows.length} compressors</span>
      </div>

      <div className="air-table-toolbar">
        <label className="air-table-search">
          <Search size={16} aria-hidden="true" />
          <span className="air-visually-hidden">Search compressors</span>
          <input
            type="search"
            value={search}
            onChange={(event) =>
              updateFilters(() => setSearch(event.target.value))
            }
            placeholder="Search ID, name, or meter"
            aria-label="Search compressors"
          />
        </label>

        <div className="air-table-filters">
          <label>
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(event) =>
                updateFilters(() => setStatusFilter(event.target.value))
              }
              aria-label="Filter compressors by operating status"
            >
              <option value="all">All statuses</option>
              {statusFilters.map((status) => (
                <option key={status} value={status}>
                  {status}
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
              aria-label="Filter compressors by data quality"
            >
              <option value="all">All qualities</option>
              {qualityFilters.map((status) => (
                <option key={status} value={status}>
                  {status.charAt(0).toUpperCase() + status.slice(1)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="air-table-scroll">
        <table className="air-compressor-table">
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
                <tr key={row.compressorId}>
                  {columns.map((column) => (
                    <td key={column.key}>{renderCell(row, column)}</td>
                  ))}
                </tr>
              ))
            ) : (
              <tr>
                <td className="air-table-empty" colSpan={columns.length}>
                  No compressors match the current search or filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="air-table-footer">
        <span>
          Showing {firstItem}–{lastItem} of {sortedRows.length} compressors
        </span>
        <div className="air-pagination" aria-label="Compressor table pagination">
          <button
            type="button"
            aria-label="Previous compressor page"
            onClick={() => setPage(currentPage - 1)}
            disabled={currentPage <= 1}
          >
            <ChevronLeft size={15} aria-hidden="true" />
          </button>
          <span>Page {currentPage} of {pageCount}</span>
          <button
            type="button"
            aria-label="Next compressor page"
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

export default CompressedAirCompressorTable;
