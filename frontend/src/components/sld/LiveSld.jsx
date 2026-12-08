import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Search, Settings2, X } from "lucide-react";
import QualityStatusBadge from "../common/QualityStatusBadge";
import { getPlantSldData, getSldEquipmentHistory } from "../../data/sldData";
import {
  calculateElectricalReconciliation,
  calculateLoadUtilization,
  filterZeroLoadNodes,
  findSldSearchMatches,
} from "../../utils/singleLineDiagram";
import { formatNumber, formatTimestamp, formatChartTimestamp } from "../../utils/formatters";
import "./LiveSld.css";

function readOptionalNumber(value) {
  if (value === "" || value === null || value === undefined) return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function displayMeasurement(reading, precision = 1) {
  if (!Number.isFinite(reading?.value)) return "Unavailable";
  return `${formatNumber(reading.value, precision)}${reading.unit ? ` ${reading.unit}` : ""}`;
}

function StatusSummary({ status, label }) {
  return (
    <span className={`sld-connection-status ${status}`} role="status">
      <i aria-hidden="true" />
      {label}
    </span>
  );
}

function SldNodeCard({
  node,
  selectedNodeId,
  matchingIds,
  searchActive,
  onSelect,
}) {
  const isMatch = matchingIds.includes(node.id);
  return (
    <div className={`sld-node-group ${node.children?.length ? "has-children" : ""}`}>
      <button
        type="button"
        className={`sld-node-card ${selectedNodeId === node.id ? "selected" : ""} ${isMatch ? "search-match" : ""} ${searchActive && !isMatch ? "search-dimmed" : ""}`}
        aria-pressed={selectedNodeId === node.id}
        onClick={() => onSelect(node)}
      >
        <span className="sld-node-card-heading">
          <strong>{node.feederName ?? node.name}</strong>
          <QualityStatusBadge status={node.activePowerStatus ?? node.qualityStatus} />
        </span>
        <span className="sld-node-subtitle">
          {node.name}{node.feederId ? ` · ${node.feederId}` : ""}
        </span>
        <span className="sld-node-power">
          {displayMeasurement(node.measurements.activePower)}
        </span>
        <span className="sld-node-meta">
          <span>{node.meterId}</span>
          <span>{node.area}</span>
        </span>
        <span className="sld-node-footer">
          <span>Last communication</span>
          <span>{formatTimestamp(node.lastCommunication)}</span>
        </span>
      </button>
      {node.children?.length > 0 && (
        <div className="sld-child-nodes">
          {node.children.map((child) => (
            <SldNodeCard
              key={child.id}
              node={child}
              selectedNodeId={selectedNodeId}
              matchingIds={matchingIds}
              searchActive={searchActive}
              onSelect={onSelect}
            />
          ))}
        </div>
      )}
      {!node.children?.length && (
        <p className="sld-topology-unconfigured">
          Downstream transformer / panel mapping not configured
        </p>
      )}
    </div>
  );
}

function MainIncomer({ sld, power, utilization, onSelect, settings, setSettings }) {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const thresholdsConfigured =
    Number.isFinite(settings.warningPercent) &&
    Number.isFinite(settings.criticalPercent) &&
    settings.criticalPercent > settings.warningPercent;
  const meterWidth = Number.isFinite(utilization.utilizationPercent)
    ? `${Math.max(0, Math.min(utilization.utilizationPercent, 100))}%`
    : "0%";
  const meterStatus =
    utilization.status === "critical"
      ? "critical"
      : utilization.status === "warning"
        ? "warning"
        : utilization.status === "normal"
          ? "normal"
          : "unconfigured";

  return (
    <section className="sld-incomer-panel" aria-labelledby="sld-incomer-heading">
      <div className="sld-incomer-heading">
        <div>
          <p className="sld-kicker">MAIN ELECTRICAL INCOMER · ILLUSTRATIVE</p>
          <h3 id="sld-incomer-heading">
            {sld.incomer?.name ?? "Main incomer not configured"}
          </h3>
          <span className="sld-id">{sld.incomer?.meterId ?? "Meter ID unavailable"}</span>
        </div>
        <div className="sld-incomer-actions">
          <QualityStatusBadge status={power.qualityStatus} />
          <button
            type="button"
            className="sld-settings-button"
            aria-expanded={settingsOpen}
            onClick={() => setSettingsOpen((open) => !open)}
          >
            <Settings2 size={14} aria-hidden="true" />
            Load settings
          </button>
        </div>
      </div>

      <div className="sld-incomer-metrics">
        <div>
          <span>Active power</span>
          <strong>{displayMeasurement(power)}</strong>
        </div>
        <div>
          <span>Apparent power</span>
          <strong>Unavailable</strong>
          <small>No current apparent-power reading</small>
        </div>
        <div>
          <span>Power factor</span>
          <strong>{displayMeasurement(sld.incomingPowerFactor, 3)}</strong>
        </div>
        <div>
          <span>Sanctioned load</span>
          <strong>
            {Number.isFinite(settings.sanctionedLoadKw)
              ? `${formatNumber(settings.sanctionedLoadKw, 1)} kW`
              : "Not configured"}
          </strong>
        </div>
        <div>
          <span>Load utilization</span>
          <strong>
            {utilization.utilizationPercent === null
              ? "Unavailable"
              : `${formatNumber(utilization.utilizationPercent, 1)}%`}
          </strong>
        </div>
        <div>
          <span>Available headroom</span>
          <strong>
            {utilization.headroomKw === null
              ? "Unavailable"
              : `${formatNumber(utilization.headroomKw, 1)} kW`}
          </strong>
        </div>
      </div>

      <div
        className={`sld-load-gauge ${meterStatus}`}
        role="meter"
        aria-label="Main incomer load utilization"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={
          utilization.utilizationPercent === null
            ? undefined
            : Math.min(utilization.utilizationPercent, 100)
        }
        aria-valuetext={
          utilization.utilizationPercent === null
            ? "Load utilization unavailable"
            : `${formatNumber(utilization.utilizationPercent, 1)} percent`
        }
      >
        <div className="sld-load-gauge-fill" style={{ width: meterWidth }} />
      </div>
      <div className="sld-gauge-legend">
        <span><i className="normal" />Normal</span>
        <span><i className="warning" />Warning</span>
        <span><i className="critical" />Critical</span>
        {!thresholdsConfigured && <small>Thresholds not configured</small>}
      </div>

      {settingsOpen && (
        <div className="sld-load-settings">
          <strong>Temporary local configuration</strong>
          <p>
            Enter approved plant values to calculate utilization. These values
            are not saved to the plant configuration.
          </p>
          <label>
            Sanctioned load (kW)
            <input
              type="number"
              min="0"
              value={settings.sanctionedLoadKw ?? ""}
              onChange={(event) =>
                setSettings((current) => ({
                  ...current,
                  sanctionedLoadKw: readOptionalNumber(event.target.value),
                }))
              }
            />
          </label>
          <label>
            Warning threshold (%)
            <input
              type="number"
              min="0"
              max="1000"
              value={settings.warningPercent ?? ""}
              onChange={(event) =>
                setSettings((current) => ({
                  ...current,
                  warningPercent: readOptionalNumber(event.target.value),
                }))
              }
            />
          </label>
          <label>
            Critical threshold (%)
            <input
              type="number"
              min="0"
              max="1000"
              value={settings.criticalPercent ?? ""}
              onChange={(event) =>
                setSettings((current) => ({
                  ...current,
                  criticalPercent: readOptionalNumber(event.target.value),
                }))
              }
            />
          </label>
        </div>
      )}

      <div className="sld-incomer-last-reading">
        <span>Reading timestamp</span>
        <strong>{formatTimestamp(power.timestamp)}</strong>
        <button type="button" className="sld-card-detail-link" onClick={() => onSelect(sld.incomer)}>
          View incomer details
        </button>
      </div>
    </section>
  );
}

function EquipmentHistory({ history, unit }) {
  const chartData = history.map((reading) => ({
    label: formatChartTimestamp(reading.timestamp, "monthly"),
    value:
      ["valid", "stale"].includes(reading.qualityStatus) &&
      Number.isFinite(reading.value)
        ? reading.value
        : null,
    qualityStatus: reading.qualityStatus,
  }));
  if (!chartData.some((reading) => Number.isFinite(reading.value))) {
    return (
      <p className="sld-empty-history">
        Historical consumption is not available for this meter.
      </p>
    );
  }

  return (
    <div className="sld-detail-chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={chartData}>
          <CartesianGrid stroke="#e9eef4" strokeDasharray="3 3" />
          <XAxis dataKey="label" tick={{ fontSize: 9 }} minTickGap={20} />
          <YAxis
            tick={{ fontSize: 9 }}
            width={56}
            tickFormatter={(value) => formatNumber(value, 0)}
          />
          <Tooltip
            formatter={(value, _name, item) => [
              value === null ? "Unavailable" : `${formatNumber(value, 1)} ${unit}`,
              item.payload.qualityStatus,
            ]}
          />
          <Line
            type="monotone"
            dataKey="value"
            stroke="#3478d6"
            strokeWidth={2}
            dot={{ r: 3 }}
            connectNulls={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function EquipmentDetail({ node, selectedPlant, onClose, onNavigate }) {
  const history = useMemo(
    () => getSldEquipmentHistory(selectedPlant, node.meterId),
    [selectedPlant, node.meterId],
  );

  return (
    <aside className="sld-equipment-detail" aria-label={`${node.name} details`}>
      <header>
        <div>
          <p className="sld-kicker">EQUIPMENT DETAIL</p>
          <h3>{node.name}</h3>
        </div>
        <button
          type="button"
          className="sld-close-button"
          aria-label="Close equipment details"
          onClick={onClose}
        >
          <X size={17} aria-hidden="true" />
        </button>
      </header>
      <div className="sld-detail-grid">
        <div><span>Equipment ID</span><strong>{node.id}</strong></div>
        <div><span>Meter ID</span><strong>{node.meterId}</strong></div>
        <div><span>Parent</span><strong>{node.parentName ?? "Plant incomer"}</strong></div>
        <div><span>Active power</span><strong>{displayMeasurement(node.measurements.activePower)}</strong></div>
        <div><span>Power reading quality</span><QualityStatusBadge status={node.activePowerStatus} /></div>
        <div><span>Power factor</span><strong>{displayMeasurement(node.measurements.powerFactor, 3)}</strong></div>
        <div><span>Voltage</span><strong>{displayMeasurement(node.measurements.voltage)}</strong></div>
        <div><span>Current</span><strong>{displayMeasurement(node.measurements.current)}</strong></div>
        <div><span>Communication</span><QualityStatusBadge status={node.qualityStatus} /></div>
        <div><span>Last communication</span><strong>{formatTimestamp(node.lastCommunication)}</strong></div>
        <div>
          <span>Last successful power reading</span>
          <strong>
            {["valid", "stale"].includes(node.activePowerStatus) &&
            Number.isFinite(node.activePowerKw)
              ? formatTimestamp(node.activePowerTimestamp)
              : "Unavailable"}
          </strong>
        </div>
      </div>
      <h4>Historical energy consumption · kWh</h4>
      <EquipmentHistory history={history} unit="kWh" />
      {onNavigate && (
        <button
          type="button"
          className="sld-open-utility"
          onClick={() => onNavigate("Electricity")}
        >
          Open electricity monitoring
        </button>
      )}
    </aside>
  );
}

function containsNodeId(nodes, nodeId) {
  return nodes.some(
    (node) =>
      node.id === nodeId || containsNodeId(node.children ?? [], nodeId),
  );
}

function LiveSld({ selectedPlant, onNavigate }) {
  const sld = useMemo(() => getPlantSldData(selectedPlant), [selectedPlant]);
  const [query, setQuery] = useState("");
  const [hideZeroLoad, setHideZeroLoad] = useState(false);
  const [selectedNode, setSelectedNode] = useState(null);
  const [settingsByPlant, setSettingsByPlant] = useState({});
  const settings = settingsByPlant[selectedPlant] ?? {
    sanctionedLoadKw: null,
    warningPercent: null,
    criticalPercent: null,
  };
  const configuredSettings = {
    sanctionedLoadKw: settings.sanctionedLoadKw ?? sld.sanctionedLoadKw,
    warningPercent: settings.warningPercent ?? sld.loadThresholds?.warningPercent ?? null,
    criticalPercent: settings.criticalPercent ?? sld.loadThresholds?.criticalPercent ?? null,
  };
  const visibleFeeders = filterZeroLoadNodes(sld.feeders, hideZeroLoad);
  const matchingIds = findSldSearchMatches(
    sld.incomer ? [sld.incomer, ...sld.feeders] : sld.feeders,
    query,
  );
  const searchActive = Boolean(query.trim());
  const activePower = sld.incomingPower;
  const utilization = calculateLoadUtilization(
    activePower.value,
    configuredSettings.sanctionedLoadKw,
    {
      warningPercent: configuredSettings.warningPercent,
      criticalPercent: configuredSettings.criticalPercent,
    },
  );
  const reconciliation = calculateElectricalReconciliation({
    incomer: activePower,
    outgoing: sld.feeders.map((feeder) => ({
      value: feeder.activePowerKw,
      qualityStatus: feeder.activePowerStatus,
      unit: feeder.measurements.activePower.unit,
      timestamp: feeder.activePowerTimestamp,
    })),
    ...sld.reconciliation,
  });
  const selectedIsVisible =
    sld.incomer?.id === selectedNode?.id ||
    containsNodeId(visibleFeeders, selectedNode?.id);

  return (
    <div className="sld-view">
      <section className="sld-status-bar" aria-label="SLD connection context">
        <div className="sld-status-copy">
          <span>PLANT</span>
          <strong>{selectedPlant}</strong>
        </div>
        <div className="sld-status-copy">
          <span>CONNECTION</span>
          <StatusSummary status="disconnected" label="Not connected · illustrative data" />
        </div>
        <div className="sld-status-copy">
          <span>DATA SNAPSHOT TIMESTAMP</span>
          <strong>{formatTimestamp(sld.snapshotTimestamp)}</strong>
        </div>
        <div className="sld-status-copy">
          <span>SHIFT</span>
          <strong>Not configured</strong>
        </div>
        <span className="sld-demo-chip">MOCK DATA · NOT LIVE</span>
      </section>

      <section className="sld-controls" aria-label="SLD controls">
        <label className="sld-search">
          <Search size={16} aria-hidden="true" />
          <span className="sld-visually-hidden">Search meters, feeders, and equipment</span>
          <input
            type="search"
            value={query}
            placeholder="Search meter ID, feeder, equipment…"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <label className="sld-zero-toggle">
          <input
            type="checkbox"
            checked={!hideZeroLoad}
            onChange={(event) => setHideZeroLoad(!event.target.checked)}
          />
          Show zero-load feeder meters
        </label>
        <span className="sld-match-count" aria-live="polite">
          {searchActive
            ? `${matchingIds.length} matching items`
            : `${visibleFeeders.length} configured feeder meters`}
        </span>
      </section>

      <MainIncomer
        sld={sld}
        power={activePower}
        utilization={utilization}
        onSelect={setSelectedNode}
        settings={configuredSettings}
        setSettings={(update) =>
          setSettingsByPlant((current) => ({
            ...current,
            [selectedPlant]:
              typeof update === "function"
                ? update(current[selectedPlant] ?? configuredSettings)
                : update,
          }))
        }
      />

      <section className="sld-reconciliation" aria-live="polite">
        <strong>Electrical reconciliation</strong>
        {reconciliation.status === "insufficient_data" ? (
          <span>Insufficient data for reconciliation.</span>
        ) : (
          <span>
            Metering difference: {formatNumber(reconciliation.differenceKw, 1)} kW
            ({formatNumber(reconciliation.differencePercent, 1)}%). This is not
            classified as electrical loss.
          </span>
        )}
        <small>
          Synchronized readings, CT/PT multipliers, and measurement direction are
          required before a difference can be calculated.
        </small>
      </section>

      <section className="sld-diagram-panel" aria-labelledby="sld-diagram-heading">
        <div className="sld-diagram-heading">
          <div>
            <p className="sld-kicker">ELECTRICAL DISTRIBUTION</p>
            <h3 id="sld-diagram-heading">Single-line diagram</h3>
          </div>
          <span className="sld-topology-tag">Illustrative feeder connections · not plant-verified</span>
        </div>
        <p className="sld-data-note">
          Existing sample meter-to-feeder labels are shown below. Transformer,
          panel, downstream equipment, and verified connection mappings are not
          present in the source configuration.
        </p>
        {sld.incomer ? (
          <div className="sld-feeder-scroll">
            <div
              className="sld-diagram-board"
              style={{
                "--sld-board-min-width": `${Math.max(1, visibleFeeders.length) * 238}px`,
              }}
            >
              <button
                type="button"
                className={`sld-source-node ${selectedNode?.id === sld.incomer.id ? "selected" : ""} ${matchingIds.includes(sld.incomer.id) ? "search-match" : ""} ${searchActive && !matchingIds.includes(sld.incomer.id) ? "search-dimmed" : ""}`}
                onClick={() => setSelectedNode(sld.incomer)}
              >
                <span>MAIN INCOMER</span>
                <strong>{sld.incomer.name}</strong>
                <small>{sld.incomer.meterId}</small>
                <b>{displayMeasurement(activePower)}</b>
              </button>
              <div className="sld-incomer-link" aria-hidden="true" />
              <div className="sld-busbar">
                <span>{sld.busbar.label}</span>
              </div>
              <div className="sld-feeder-row">
                {visibleFeeders.map((feeder) => (
                  <div className="sld-feeder-branch" key={feeder.id}>
                    <SldNodeCard
                      node={feeder}
                      selectedNodeId={selectedNode?.id}
                      matchingIds={matchingIds}
                      searchActive={searchActive}
                      onSelect={setSelectedNode}
                    />
                  </div>
                ))}
              </div>
              {!visibleFeeders.length && (
                <p className="sld-no-feeders">
                  No feeder meters match the selected zero-load filter.
                </p>
              )}
            </div>
          </div>
        ) : (
          <p className="sld-no-feeders">
            No incoming meter mapping is configured for {selectedPlant}.
          </p>
        )}
      </section>

      {selectedNode && selectedIsVisible && (
        <EquipmentDetail
          node={selectedNode}
          selectedPlant={selectedPlant}
          onClose={() => setSelectedNode(null)}
          onNavigate={onNavigate}
        />
      )}
    </div>
  );
}

export default LiveSld;
