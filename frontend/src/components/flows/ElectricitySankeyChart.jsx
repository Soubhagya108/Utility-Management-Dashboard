import { useEffect, useMemo, useRef, useState } from "react";
import { GitBranch, Info } from "lucide-react";
import { computeSankeyLayout } from "../../utils/electricityFlow";
import { formatNumber } from "../../utils/formatters";
import QualityStatusBadge from "../common/QualityStatusBadge";

const CATEGORY_COLORS = {
  source_grid: "#1d5fa7",
  source_renewable: "#168572",
  incomer: "#247696",
  feeder: "#4768b5",
  department: "#14828f",
  equipment: "#54657d",
  unallocated: "#c47f17",
  unallocated_incomplete: "#b55828",
};

const LEGEND_ITEMS = [
  { key: "source_grid", label: "Incoming Sources", color: CATEGORY_COLORS.source_grid },
  { key: "incomer", label: "Transformers / Incomers", color: CATEGORY_COLORS.incomer },
  { key: "feeder", label: "Main Feeders", color: CATEGORY_COLORS.feeder },
  { key: "department", label: "Departments", color: CATEGORY_COLORS.department },
  { key: "equipment", label: "Equipment / Lines", color: CATEGORY_COLORS.equipment },
  { key: "unallocated", label: "Unmetered / Unallocated", color: CATEGORY_COLORS.unallocated },
];

function resolveNodeColor(node) {
  if (node?.qualityStatus === "stale") {
    return "#d4942a";
  }
  return CATEGORY_COLORS[node?.category] ?? CATEGORY_COLORS[node?.level] ?? "#3276df";
}

function truncateLabel(text, maxChars) {
  if (!text || text.length <= maxChars) {
    return text;
  }
  return `${text.slice(0, maxChars - 1)}…`;
}

function FlowHoverTooltip({ hovered, unit }) {
  if (!hovered) {
    return null;
  }

  const { kind, data, x, y, containerWidth } = hovered;
  const placeLeft = x > containerWidth * 0.62;
  const style = {
    left: placeLeft ? undefined : Math.max(12, x + 16),
    right: placeLeft ? Math.max(12, containerWidth - x + 16) : undefined,
    top: Math.max(12, y - 10),
  };

  if (kind === "link") {
    return (
      <div className="flow-floating-tooltip" style={style} role="status">
        <span className="flow-tooltip-kicker">
          {data.isUnallocated ? "RESIDUAL / UNALLOCATED FLOW" : "DISTRIBUTION CONNECTION"}
        </span>
        <strong>
          {data.sourceName} → {data.targetName}
        </strong>
        <div className="flow-tooltip-metrics">
          <span>
            Flow: <b>{formatNumber(data.value, 1)} {unit}</b>
          </span>
          {data.percentOfSource !== null && data.percentOfSource !== undefined && (
            <span>Share of source: <b>{formatNumber(data.percentOfSource, 1)}%</b></span>
          )}
          {data.percentOfTotal !== null && data.percentOfTotal !== undefined && (
            <span>Share of plant incoming: <b>{formatNumber(data.percentOfTotal, 1)}%</b></span>
          )}
        </div>
      </div>
    );
  }

  const val = data.measuredValue ?? data.value;
  return (
    <div className="flow-floating-tooltip" style={style} role="status">
      <span className="flow-tooltip-kicker">{data.levelLabel}</span>
      <strong>{data.name}</strong>
      <div className="flow-tooltip-metrics">
        <span>
          Measured: <b>{val === null || val === undefined ? "Unavailable" : `${formatNumber(val, 1)} ${unit}`}</b>
        </span>
        {data.percent !== null && data.percent !== undefined && (
          <span>Contribution: <b>{formatNumber(data.percent, 1)}% of incoming</b></span>
        )}
        {data.parentName && (
          <span>Parent node: <b>{data.parentName}</b></span>
        )}
        {data.meterId && (
          <span>Meter ID: <b>{data.meterId}</b></span>
        )}
        <span>Quality status: <b>{data.qualityStatus}</b></span>
      </div>
      {Array.isArray(data.residualOrigins) && data.residualOrigins.length > 0 && (
        <div className="flow-tooltip-origins">
          <small>Attributed parents:</small>
          {data.residualOrigins.slice(0, 4).map((origin) => (
            <span key={origin.parentId}>
              {origin.parentName}: <b>{formatNumber(origin.residual, 1)} {unit}</b>
            </span>
          ))}
        </div>
      )}
      {data.hasChildren && (
        <small className="flow-tooltip-hint">Click to highlight · Double-click to drill down</small>
      )}
    </div>
  );
}

function ElectricitySankeyChart({
  model,
  selectedNodeId,
  onSelectNode,
  onDrillDown,
}) {
  const containerRef = useRef(null);
  const [containerWidth, setContainerWidth] = useState(1120);
  const [hovered, setHovered] = useState(null);

  useEffect(() => {
    const element = containerRef.current;
    if (!element || typeof ResizeObserver !== "function") {
      return undefined;
    }

    const updateWidth = () => {
      const next = Math.round(element.getBoundingClientRect().width);
      if (next > 240) {
        setContainerWidth(next);
      }
    };

    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const isCompactWidth = containerWidth < 860;
  const svgWidth = Math.max(760, containerWidth);

  const layout = useMemo(
    () =>
      computeSankeyLayout({
        sankeyData: model.sankeyData,
        width: svgWidth,
        nodeWidth: 14,
        minNodeHeight: 38,
        nodePadding: 14,
        headerHeight: 38,
        paddingLeft: 18,
        paddingRight: isCompactWidth ? 185 : 215,
      }),
    [model.sankeyData, svgWidth, isCompactWidth],
  );

  const selectedNode =
    model.sankeyData.nodes.find((node) => node.id === selectedNodeId) ?? null;

  if (model.status === "unavailable") {
    return (
      <div className="flow-empty-card is-warning" role="status">
        <Info size={20} aria-hidden="true" />
        <div>
          <strong>Flow calculation unavailable</strong>
          <p>{model.unavailableReason}</p>
        </div>
      </div>
    );
  }

  if (model.status === "empty" || model.sankeyData.links.length === 0) {
    return (
      <div className="flow-empty-card" role="status">
        <GitBranch size={20} aria-hidden="true" />
        <div>
          <strong>No electricity flow data available</strong>
          <p>
            No valid flow connections match the current plant, measurement mode (
            {model.mode}), hierarchy depth, or filter criteria. Unavailable
            readings are never substituted with zero.
          </p>
        </div>
      </div>
    );
  }

  const hasSelection = Boolean(
    model.highlight.activeNodeId || model.highlight.nodeIds?.size > 0,
  );
  const maxLabelChars = layout.columns.length >= 5 ? 20 : 25;

  function handlePointerMove(event, kind, data) {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setHovered({
      kind,
      data,
      x: event.clientX - rect.left,
      y: event.clientY - rect.top,
      containerWidth: rect.width,
    });
  }

  return (
    <div className="flow-chart-card" ref={containerRef}>
      <div className="flow-chart-header">
        <div className="flow-legend" aria-label="Hierarchy tier legend">
          {LEGEND_ITEMS.filter(
            (item) =>
              item.key === "unallocated" ||
              layout.columns.some(
                (col) =>
                  (item.key === "source_grid" && col.level === "source") ||
                  col.level === item.key,
              ),
          ).map((item) => (
            <span key={item.key} className="flow-legend-item">
              <span
                className="flow-legend-swatch"
                style={{ backgroundColor: item.color }}
                aria-hidden="true"
              />
              {item.label}
            </span>
          ))}
        </div>
        <span className="flow-unit-badge">Unit: {model.unit}</span>
      </div>

      {selectedNode && (
        <div className="flow-selected-bar" role="region" aria-label="Selected flow node">
          <div className="flow-selected-meta">
            <span>Selected:</span>
            <strong>{selectedNode.name}</strong>
            <span className="flow-selected-reading">
              {(selectedNode.measuredValue ?? selectedNode.value) === null
                ? "Unavailable"
                : `${formatNumber(selectedNode.measuredValue ?? selectedNode.value, 1)} ${model.unit}`}
              {selectedNode.percent !== null
                ? ` · ${formatNumber(selectedNode.percent, 1)}% of incoming`
                : ""}
            </span>
            <QualityStatusBadge status={selectedNode.qualityStatus} />
          </div>
          <div className="flow-selected-actions">
            {selectedNode.hasChildren && (
              <button
                type="button"
                className="flow-drilldown-btn"
                onClick={() => onDrillDown(selectedNode.id)}
              >
                Drill down into {selectedNode.name}
              </button>
            )}
            <button
              type="button"
              className="flow-clear-node-btn"
              onClick={() => onSelectNode(null)}
            >
              Clear highlight
            </button>
          </div>
        </div>
      )}

      <div
        className="flow-svg-wrap"
        onMouseLeave={() => setHovered(null)}
        onClick={() => {
          if (selectedNodeId) {
            onSelectNode(null);
          }
        }}
      >
        <svg
          className="flow-sankey-svg"
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          width="100%"
          height={layout.height}
          role="img"
          aria-label={`Electricity flow Sankey diagram in ${model.unit}`}
        >
          {/* Tier column headers and vertical guides */}
          {layout.columns.map((col) => (
            <g key={col.level} className="flow-col-header">
              <line
                x1={col.x + 7}
                y1={32}
                x2={col.x + 7}
                y2={layout.height - 10}
                stroke="#f0f4f8"
                strokeWidth={1}
              />
              <text
                x={col.x}
                y={18}
                textAnchor="start"
                className="flow-col-title"
              >
                {col.shortLabel.toUpperCase()}
              </text>
            </g>
          ))}

          {/* Smooth translucent flow ribbons */}
          <g className="flow-links-layer">
            {layout.links.map((link) => {
              const linkKey = `${link.sourceId}->${link.targetId}`;
              const isHighlighted =
                !hasSelection || model.highlight.linkKeys.has(linkKey);
              const isHovered =
                hovered?.kind === "link" &&
                `${hovered.data.sourceId}->${hovered.data.targetId}` === linkKey;

              const midX = (link.sourceX + link.targetX) / 2;
              const d = `M${link.sourceX},${link.sourceY} C${midX},${link.sourceY} ${midX},${link.targetY} ${link.targetX},${link.targetY}`;
              const color = link.isUnallocated
                ? "#d48f22"
                : resolveNodeColor(link.sourceNode);
              const opacity = isHovered
                ? 0.78
                : isHighlighted
                  ? link.isUnallocated
                    ? 0.34
                    : 0.32
                  : 0.08;

              return (
                <path
                  key={linkKey}
                  d={d}
                  fill="none"
                  stroke={color}
                  strokeWidth={Math.max(2, link.linkWidth)}
                  strokeOpacity={opacity}
                  strokeDasharray={link.isUnallocated ? "6 4" : undefined}
                  onMouseMove={(event) => handlePointerMove(event, "link", link)}
                  onMouseEnter={(event) => handlePointerMove(event, "link", link)}
                  style={{ cursor: "pointer", transition: "stroke-opacity 140ms ease" }}
                />
              );
            })}
          </g>

          {/* Column-aligned nodes with clean non-overlapping labels */}
          <g className="flow-nodes-layer">
            {layout.nodes.map((node) => {
              const isSelected = selectedNodeId === node.id;
              const isHighlighted =
                !hasSelection || model.highlight.nodeIds.has(node.id);
              const fill = resolveNodeColor(node);
              const val = node.measuredValue ?? node.value;
              const valText =
                val === null || val === undefined
                  ? "Unavailable"
                  : `${formatNumber(val, 0)} ${model.unit}`;
              const labelX = node.x + node.width + 9;
              const centerY = node.y + node.height / 2;

              return (
                <g
                  key={node.id}
                  className={`flow-sankey-node${isSelected ? " is-selected" : ""}`}
                  tabIndex={0}
                  role="button"
                  aria-label={`${node.name}: ${valText}`}
                  aria-pressed={isSelected}
                  onMouseMove={(event) => handlePointerMove(event, "node", node)}
                  onMouseEnter={(event) => handlePointerMove(event, "node", node)}
                  onClick={(event) => {
                    event.stopPropagation();
                    onSelectNode(node.id === selectedNodeId ? null : node.id);
                  }}
                  onDoubleClick={(event) => {
                    event.stopPropagation();
                    if (node.hasChildren) {
                      onDrillDown(node.id);
                    }
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelectNode(node.id === selectedNodeId ? null : node.id);
                    }
                  }}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    x={node.x}
                    y={node.y}
                    width={node.width}
                    height={node.height}
                    rx={3}
                    fill={fill}
                    fillOpacity={isHighlighted ? 0.94 : 0.25}
                    stroke={
                      isSelected
                        ? "#0f172a"
                        : node.isUnallocated
                          ? "#945a0c"
                          : "#ffffff"
                    }
                    strokeWidth={isSelected ? 2 : 1}
                  />
                  <text
                    x={labelX}
                    y={centerY - 5}
                    textAnchor="start"
                    dominantBaseline="middle"
                    className="flow-node-title"
                    opacity={isHighlighted ? 1 : 0.35}
                  >
                    {truncateLabel(node.name, maxLabelChars)}
                  </text>
                  <text
                    x={labelX}
                    y={centerY + 9}
                    textAnchor="start"
                    dominantBaseline="middle"
                    className="flow-node-value"
                    opacity={isHighlighted ? 1 : 0.35}
                  >
                    {valText}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>

        <FlowHoverTooltip hovered={hovered} unit={model.unit} />
      </div>

      <p className="flow-chart-hint">
        Hover any node or ribbon for full name, contribution %, parent origin, and
        data quality. Click a node to isolate connected paths; double-click any
        transformer, feeder, or department to drill down.
      </p>
    </div>
  );
}

export default ElectricitySankeyChart;
