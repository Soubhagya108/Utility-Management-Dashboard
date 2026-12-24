import { useEffect, useState } from "react";
import { ChevronDown, SlidersHorizontal, X } from "lucide-react";
import {
  AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS,
  cloneGraphSettings,
  countSelectedAvailableGraphs,
  ELECTRICITY_GRAPH_PARAMETERS,
  toggleAllAvailableGraphs,
  toggleParameterThreshold,
  toggleParameterVisibility,
  updateParameterThresholdInput,
  validateGraphSettingsDraft,
} from "../../utils/electricityGraphSettings";

function GraphThresholdSelector({
  isOpen,
  onOpenChange,
  appliedSettings,
  onApply,
}) {
  const [draftSettings, setDraftSettings] = useState(() =>
    cloneGraphSettings(appliedSettings),
  );
  const [validationErrors, setValidationErrors] = useState({});

  const visibleCount = countSelectedAvailableGraphs(appliedSettings);
  const totalAvailableCount = AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS.length;

  const draftSelectedCount = countSelectedAvailableGraphs(draftSettings);
  const allAvailableSelected = draftSelectedCount === totalAvailableCount;

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setValidationErrors({});
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onOpenChange]);

  function openSelector() {
    setDraftSettings(cloneGraphSettings(appliedSettings));
    setValidationErrors({});
    onOpenChange(true);
  }

  function handleCancel() {
    setValidationErrors({});
    onOpenChange(false);
  }

  function handleApplySubmit(event) {
    event.preventDefault();
    const result = validateGraphSettingsDraft(draftSettings);
    if (!result.isValid) {
      setValidationErrors(result.errors);
      return;
    }
    setValidationErrors({});
    onApply(cloneGraphSettings(draftSettings));
    onOpenChange(false);
  }

  function handleThresholdToggle(key) {
    setDraftSettings((current) => toggleParameterThreshold(current, key));
    setValidationErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
  }

  function handleThresholdInput(key, field, value) {
    setDraftSettings((current) =>
      updateParameterThresholdInput(current, key, field, value),
    );
    setValidationErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
  }

  const hasErrors = Object.keys(validationErrors).length > 0;

  return (
    <div className="graph-selector-wrapper">
      <button
        type="button"
        className={`graph-selector-trigger${isOpen ? " is-open" : ""}`}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        onClick={() => (isOpen ? handleCancel() : openSelector())}
      >
        <SlidersHorizontal size={14} aria-hidden="true" />
        <span>
          Graphs &amp; Thresholds ({visibleCount}/{totalAvailableCount})
        </span>
        <ChevronDown size={14} aria-hidden="true" />
      </button>

      {isOpen && (
        <>
          <div
            className="graph-selector-backdrop"
            aria-hidden="true"
            onClick={handleCancel}
          />
          <form
            className="graph-selector-popover"
            role="dialog"
            aria-label="Graph visibility and quick threshold settings"
            onSubmit={handleApplySubmit}
          >
            <div className="graph-selector-header">
              <div>
                <strong>Graphs &amp; quick thresholds</strong>
                <small>Session visual check only · resets on refresh</small>
              </div>
              <button
                type="button"
                className="graph-selector-close"
                aria-label="Close graph settings"
                onClick={handleCancel}
              >
                <X size={15} aria-hidden="true" />
              </button>
            </div>

            <div className="graph-selector-master-row">
              <label className="graph-checkbox-label">
                <input
                  type="checkbox"
                  checked={allAvailableSelected}
                  onChange={(event) =>
                    setDraftSettings((current) =>
                      toggleAllAvailableGraphs(current, event.target.checked),
                    )
                  }
                />
                <span>Show all available graphs</span>
              </label>
              <span className="graph-master-count">
                {draftSelectedCount} of {totalAvailableCount} selected
              </span>
            </div>

            <div className="graph-selector-list">
              {ELECTRICITY_GRAPH_PARAMETERS.map((param) => {
                const entry = draftSettings[param.key] ?? {
                  visible: false,
                  thresholdEnabled: false,
                  lowInput: "",
                  highInput: "",
                };
                const errorText = validationErrors[param.key] ?? null;

                return (
                  <div
                    key={param.key}
                    className={`graph-param-item${param.isAvailable ? "" : " is-unavailable"}${
                      errorText ? " has-error" : ""
                    }`}
                  >
                    <div className="graph-param-top">
                      <label className="graph-checkbox-label">
                        <input
                          type="checkbox"
                          checked={param.isAvailable ? entry.visible : false}
                          disabled={!param.isAvailable}
                          aria-disabled={!param.isAvailable}
                          onChange={(event) =>
                            setDraftSettings((current) =>
                              toggleParameterVisibility(
                                current,
                                param.key,
                                event.target.checked,
                              ),
                            )
                          }
                        />
                        <span className="graph-param-name">{param.label}</span>
                        <span className="graph-param-unit">{param.unit}</span>
                      </label>

                      {param.isAvailable ? (
                        <label className="graph-threshold-toggle">
                          <input
                            type="checkbox"
                            checked={entry.thresholdEnabled}
                            onChange={() => handleThresholdToggle(param.key)}
                          />
                          <span>Enable Threshold</span>
                        </label>
                      ) : (
                        <span className="graph-unavailable-badge">
                          Unavailable · {param.unavailableReason}
                        </span>
                      )}
                    </div>

                    {param.isAvailable && entry.thresholdEnabled && (
                      <div className="graph-threshold-inputs">
                        <label>
                          <span>Low ({param.unit})</span>
                          <input
                            type="number"
                            step="any"
                            placeholder="Low"
                            aria-label={`${param.label} Low threshold`}
                            value={entry.lowInput}
                            onChange={(event) =>
                              handleThresholdInput(
                                param.key,
                                "lowInput",
                                event.target.value,
                              )
                            }
                          />
                        </label>
                        <label>
                          <span>High ({param.unit})</span>
                          <input
                            type="number"
                            step="any"
                            placeholder="High"
                            aria-label={`${param.label} High threshold`}
                            value={entry.highInput}
                            onChange={(event) =>
                              handleThresholdInput(
                                param.key,
                                "highInput",
                                event.target.value,
                              )
                            }
                          />
                        </label>
                      </div>
                    )}

                    {errorText && (
                      <p className="graph-param-error" role="alert">
                        {errorText}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="graph-selector-footer">
              {hasErrors && (
                <span className="graph-footer-error" role="alert">
                  Fix highlighted threshold range(s) before applying.
                </span>
              )}
              <div className="graph-footer-buttons">
                <button
                  type="button"
                  className="graph-cancel-button"
                  onClick={handleCancel}
                >
                  Cancel
                </button>
                <button type="submit" className="graph-apply-button">
                  Apply
                </button>
              </div>
            </div>
          </form>
        </>
      )}
    </div>
  );
}

export default GraphThresholdSelector;
