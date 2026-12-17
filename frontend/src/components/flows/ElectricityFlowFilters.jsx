import { RotateCcw, Search } from "lucide-react";
import {
  FLOW_LEVEL_LABELS,
  FLOW_MEASUREMENT_OPTIONS,
  FLOW_PERIOD_OPTIONS,
} from "../../data/mock/electricityFlowData";
import { FLOW_DEPTH_OPTIONS } from "../../utils/electricityFlow";

function ElectricityFlowFilters({
  period,
  onPeriodChange,
  customRange,
  onCustomRangeChange,
  dateBounds,
  mode,
  onModeChange,
  depth,
  onDepthChange,
  departmentFilter,
  onDepartmentFilterChange,
  availableDepartments,
  searchQuery,
  onSearchQueryChange,
  breadcrumbs,
  onDrillDown,
  selectedNodeName,
  hasActiveSelection,
  onReset,
}) {
  return (
    <div className="flow-toolbar">
      <div className="flow-toolbar-row">
        <div className="flow-control-block">
          <span className="flow-control-label">Reporting period</span>
          <div className="flow-segmented" role="group" aria-label="Flow time period">
            {FLOW_PERIOD_OPTIONS.map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={period === option}
                className={period === option ? "selected" : ""}
                onClick={() => onPeriodChange(option)}
              >
                {option}
              </button>
            ))}
          </div>
        </div>

        <div className="flow-control-block">
          <span className="flow-control-label">Measurement unit</span>
          <div
            className="flow-segmented"
            role="radiogroup"
            aria-label="Flow measurement mode"
          >
            {FLOW_MEASUREMENT_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={mode === option.value}
                className={mode === option.value ? "selected" : ""}
                onClick={() => onModeChange(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <button
          type="button"
          className="flow-reset-button"
          disabled={!hasActiveSelection}
          onClick={onReset}
        >
          <RotateCcw size={14} aria-hidden="true" />
          Reset selection
        </button>
      </div>

      <div className="flow-toolbar-row flow-toolbar-secondary">
        <div className="flow-control-block">
          <span className="flow-control-label">Hierarchy depth</span>
          <div
            className="flow-segmented"
            role="radiogroup"
            aria-label="Hierarchy depth selector"
          >
            {FLOW_DEPTH_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={depth === option.value}
                className={depth === option.value ? "selected" : ""}
                onClick={() => onDepthChange(option.value)}
                title={option.shortLabel}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flow-toolbar-filters-right">
          <label className="flow-select-field">
            <span className="flow-control-label">Department filter</span>
            <select
              aria-label="Filter by department"
              value={departmentFilter}
              onChange={(event) => onDepartmentFilterChange(event.target.value)}
            >
              <option value="all">All departments</option>
              {availableDepartments.map((dept) => (
                <option key={dept.id} value={dept.id}>
                  {dept.name}
                </option>
              ))}
            </select>
          </label>

          <label className="flow-search-field">
            <span className="flow-control-label">Search node / meter</span>
            <span className="flow-search-input-wrap">
              <Search size={13} aria-hidden="true" />
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => onSearchQueryChange(event.target.value)}
                placeholder="Department, equipment, or meter…"
                aria-label="Search department or equipment"
              />
            </span>
          </label>
        </div>

        {period === "Custom Date Range" && (
          <div className="flow-custom-dates" aria-label="Custom flow date range">
            <label>
              <span>From</span>
              <input
                type="date"
                value={customRange.startDate}
                min={dateBounds.minDate}
                max={customRange.endDate || dateBounds.maxDate}
                onChange={(event) =>
                  onCustomRangeChange({
                    ...customRange,
                    startDate: event.target.value,
                  })
                }
              />
            </label>
            <label>
              <span>To</span>
              <input
                type="date"
                value={customRange.endDate}
                min={customRange.startDate || dateBounds.minDate}
                max={dateBounds.maxDate}
                onChange={(event) =>
                  onCustomRangeChange({
                    ...customRange,
                    endDate: event.target.value,
                  })
                }
              />
            </label>
          </div>
        )}
      </div>

      <div className="flow-breadcrumbs-row">
        <nav className="flow-breadcrumbs" aria-label="Hierarchy drill-down path">
          <button
            type="button"
            className={breadcrumbs.length === 0 ? "is-current" : ""}
            onClick={() => onDrillDown(null)}
          >
            All Plant Flow
          </button>
          {breadcrumbs.map((crumb, index) => {
            const isLast = index === breadcrumbs.length - 1;
            return (
              <span key={crumb.id} className="flow-breadcrumb-item">
                <span className="flow-breadcrumb-sep" aria-hidden="true">
                  /
                </span>
                <button
                  type="button"
                  className={isLast ? "is-current" : ""}
                  onClick={() => onDrillDown(crumb.id)}
                >
                  {crumb.name}
                  <small>{FLOW_LEVEL_LABELS[crumb.level] ?? crumb.level}</small>
                </button>
              </span>
            );
          })}
        </nav>

        {selectedNodeName && (
          <span className="flow-selection-pill">
            Highlighted flow: <strong>{selectedNodeName}</strong>
          </span>
        )}
      </div>
    </div>
  );
}

export default ElectricityFlowFilters;
