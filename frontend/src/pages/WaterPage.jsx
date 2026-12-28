import { useMemo } from "react";
import { Droplets, RefreshCw } from "lucide-react";
import { useOptionalPlantSelection } from "../context/plantSelectionContext";
import { usePlantMeters } from "../hooks/usePlantTelemetry";
import { normalizePlantId } from "../utils/plantSelection";
import "./WaterPage.css";

export function WaterPageView({
  activePlantId = "",
  activePlantName = "",
  metersStatus = "idle",
  registeredMeters = [],
  metersError = null,
  onRetry,
}) {
  const metersList = Array.isArray(registeredMeters) ? registeredMeters : [];
  const hasPlant = Boolean(activePlantId);

  const registrySummaryText = !hasPlant
    ? "Plant selection required"
    : metersStatus === "loading"
      ? "Loading…"
      : metersStatus === "error"
        ? "Unavailable"
        : metersStatus === "success"
          ? `${metersList.length} active`
          : "0 registered";

  return (
    <div className="water-page">
      <section className="water-context" aria-label="Water page context">
        <div className="water-context-copy">
          <span className="water-context-label">SELECTED PLANT</span>
          <strong>
            {hasPlant ? `${activePlantName} (ID: ${activePlantId})` : "No plant selected"}
          </strong>
        </div>
        <span className="water-context-divider" aria-hidden="true" />
        <div className="water-context-copy">
          <span className="water-context-label">WATER METER REGISTRY</span>
          <strong>{registrySummaryText}</strong>
        </div>
        <span className="water-context-divider water-context-last-divider" aria-hidden="true" />
        <div className="water-context-copy water-last-updated">
          <span className="water-context-label">TELEMETRY STATUS</span>
          <strong>Awaiting Water telemetry onboarding</strong>
        </div>
      </section>

      <section className="water-panel" aria-labelledby="water-registry-title">
        <div className="water-panel-heading">
          <div>
            <p className="water-kicker">BACKEND MASTER DATA · UTILITY_TYPE=WATER</p>
            <h2 id="water-registry-title">Registered Water meter inventory</h2>
            <p className="water-panel-description">
              Retrieves active Water meters for the selected plant from{" "}
              <code>GET /api/v1/meters</code>. No mock, synthetic, or estimated readings
              are substituted when meters or telemetry are absent.
            </p>
          </div>
          <span className="water-unit-label">
            <Droplets size={13} aria-hidden="true" />
            <span>Water</span>
          </span>
        </div>

        <div className="water-registry-body">
          {!hasPlant && (
            <div className="water-status-banner is-unconfigured" role="status">
              <div className="water-status-copy">
                <strong>Plant selection required</strong>
                <span>
                  Select an active registered plant from the top header to inspect
                  registered Water meters.
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "loading" && (
            <div
              className="water-status-banner is-loading"
              role="status"
              aria-live="polite"
            >
              <div className="water-status-copy">
                <strong>Loading {activePlantName} water meters</strong>
                <span>
                  Fetching active Water meters from{" "}
                  <code>
                    GET /api/v1/meters?plant_id={activePlantId}&amp;utility_type=water
                  </code>
                  …
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "error" && (
            <div className="water-status-banner is-error" role="alert">
              <div className="water-status-copy">
                <strong>Unable to load {activePlantName} water meters</strong>
                <span>
                  {metersError?.message ||
                    "Failed to retrieve Water meter inventory from the backend."}
                </span>
              </div>
              {typeof onRetry === "function" && (
                <button
                  type="button"
                  className="water-retry-button"
                  onClick={onRetry}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>Retry</span>
                </button>
              )}
            </div>
          )}

          {hasPlant && metersStatus === "empty" && (
            <div className="water-status-banner is-empty" role="status">
              <div className="water-status-copy">
                <strong>
                  Zero active Water meters registered for {activePlantName}
                </strong>
                <span>
                  The backend returned <code>0</code> active meters with{" "}
                  <code>utility_type=&quot;water&quot;</code> for plant ID{" "}
                  <code>{activePlantId}</code>. Flow-rate charts, consumption KPIs,
                  and totals are withheld rather than displaying mock or fabricated
                  readings.
                </span>
              </div>
            </div>
          )}

          {hasPlant && metersStatus === "success" && (
            <>
              <div className="water-status-banner is-info" role="status">
                <div className="water-status-copy">
                  <strong>
                    {metersList.length} registered Water meter
                    {metersList.length === 1 ? "" : "s"} loaded
                  </strong>
                  <span>
                    Telemetry charts and cumulative consumption panels will be enabled
                    after Water source mapping and telemetry onboarding (Phase W2). No
                    meter readings are invented.
                  </span>
                </div>
              </div>

              <div className="water-meter-grid" aria-label="Registered Water meters">
                {metersList.map((meter) => (
                  <article className="water-meter-card" key={meter.meterId}>
                    <div className="water-meter-card-head">
                      <span className="water-meter-id">#{meter.meterId}</span>
                      <span className="water-meter-scope">
                        {meter.scopeType || "unscoped"}
                      </span>
                    </div>
                    <strong className="water-meter-name">{meter.meterName}</strong>
                    <dl className="water-meter-meta">
                      <div>
                        <dt>Role</dt>
                        <dd>{meter.meterRole || "Unassigned"}</dd>
                      </div>
                      <div>
                        <dt>Parent meter</dt>
                        <dd>{meter.parentMeterId || "None"}</dd>
                      </div>
                      <div>
                        <dt>Telemetry</dt>
                        <dd>Pending onboarding</dd>
                      </div>
                    </dl>
                  </article>
                ))}
              </div>
            </>
          )}
        </div>
      </section>
    </div>
  );
}

function WaterPage({ plantId: propPlantId } = {}) {
  const sharedPlant = useOptionalPlantSelection();

  const activePlantId = useMemo(() => {
    const explicitProp = normalizePlantId(propPlantId);
    if (explicitProp) {
      return explicitProp;
    }
    if (sharedPlant) {
      return normalizePlantId(sharedPlant.selectedPlantId) ?? "";
    }
    return "";
  }, [propPlantId, sharedPlant]);

  const activePlantName =
    sharedPlant?.selectedPlant?.plantName ??
    (activePlantId
      ? `Plant ${activePlantId}`
      : sharedPlant?.plantsStatus === "error"
        ? "Plant unavailable"
        : sharedPlant?.plantsStatus === "empty"
          ? "No registered plant"
          : "No plant selected");

  const meters = usePlantMeters({
    plantId: activePlantId,
    utilityType: "water",
    enabled: Boolean(activePlantId),
  });

  const registeredMeters = useMemo(
    () => (Array.isArray(meters.data?.items) ? meters.data.items : []),
    [meters.data],
  );

  return (
    <WaterPageView
      activePlantId={activePlantId}
      activePlantName={activePlantName}
      metersStatus={meters.status}
      registeredMeters={registeredMeters}
      metersError={meters.error}
      onRetry={meters.refetch}
    />
  );
}

export default WaterPage;
