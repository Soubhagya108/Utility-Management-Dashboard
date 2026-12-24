import { useCallback, useEffect, useState } from "react";
import {
  APPROVED_PLANT_2011_PARAMETER_CODES,
  buildHistoricalWindowFromLatest,
  fetchLatestTelemetryReading,
  fetchMultiMeterTelemetrySeries,
  fetchPlantMeters,
  fetchTelemetryTimeSeries,
  PLANT_2011_HISTORICAL_WINDOW,
  PLANT_2011_ID,
} from "../api/telemetry.js";

function normalizeIdList(rawValue) {
  if (Array.isArray(rawValue)) {
    return Array.from(
      new Set(
        rawValue
          .map((item) => (item === null || item === undefined ? "" : String(item).trim()))
          .filter(Boolean),
      ),
    );
  }
  if (typeof rawValue === "string") {
    const cleaned = rawValue.trim();
    return cleaned ? [cleaned] : [];
  }
  if (typeof rawValue === "number" && Number.isFinite(rawValue)) {
    return [String(rawValue)];
  }
  return [];
}

/**
 * Pure request controller for retrieving registered Plant 2011 meters.
 * Manages abort/stale-response protection cleanly without requiring React DOM in tests.
 */
export function createPlantMetersController({
  loadMeters = fetchPlantMeters,
  onStateChange,
}) {
  let latestRequestId = 0;
  let activeController = null;

  function abort() {
    latestRequestId += 1;
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
  }

  async function run({
    plantId = PLANT_2011_ID,
    utilityType = "electricity",
    isActive = true,
    enabled = true,
    baseUrl,
    fetchImpl,
  } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    const cleanPlantId = typeof plantId === "string" ? plantId.trim() : "";
    if (!enabled || !cleanPlantId) {
      onStateChange({
        status: "idle",
        data: null,
        error: null,
      });
      return null;
    }

    const controller = new AbortController();
    activeController = controller;

    onStateChange({
      status: "loading",
      data: null,
      error: null,
    });

    try {
      const result = await loadMeters({
        plantId: cleanPlantId,
        utilityType,
        isActive,
        signal: controller.signal,
        baseUrl,
        fetchImpl,
      });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      onStateChange({
        status: result.items.length > 0 ? "success" : "empty",
        data: result,
        error: null,
      });
      return result;
    } catch (error) {
      if (
        error?.name === "AbortError" ||
        requestId !== latestRequestId ||
        controller.signal.aborted
      ) {
        return null;
      }

      onStateChange({
        status: "error",
        data: null,
        error,
      });
      return null;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  }

  return { run, abort };
}

/**
 * Pure request controller for Plant 2011 telemetry retrieval.
 *
 * - Supports single-meter (`meterIds = ["16"]` or `"16"`) via single-meter series endpoints
 *   and multi-meter (`meterIds = ["2", "16"]`) via multi-meter series endpoints.
 * - Uses explicit historical bounds (defaulting to PLANT_2011_HISTORICAL_WINDOW, or optionally
 *   anchoring a 24h window from /latest when resolveWindowFromLatest is enabled).
 * - Protects against stale out-of-order responses with request IDs and AbortController.
 */
export function createPlantTelemetryController({
  loadSingleSeries = fetchTelemetryTimeSeries,
  loadMultiSeries = fetchMultiMeterTelemetrySeries,
  loadLatestReading = fetchLatestTelemetryReading,
  onStateChange,
}) {
  let latestRequestId = 0;
  let activeController = null;

  function abort() {
    latestRequestId += 1;
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
  }

  async function run({
    plantId = PLANT_2011_ID,
    meterIds,
    parameterCodes = APPROVED_PLANT_2011_PARAMETER_CODES,
    startTimeUtc,
    endTimeUtc,
    resolveWindowFromLatest = false,
    limit,
    enabled = true,
    baseUrl,
    fetchImpl,
  } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    const cleanPlantId = typeof plantId === "string" ? plantId.trim() : "";
    const normalizedMeterIds = normalizeIdList(meterIds);
    const normalizedParamCodes = normalizeIdList(parameterCodes);

    if (
      !enabled ||
      !cleanPlantId ||
      normalizedMeterIds.length === 0 ||
      normalizedParamCodes.length === 0
    ) {
      onStateChange({
        status: "idle",
        data: null,
        error: null,
      });
      return null;
    }

    const controller = new AbortController();
    activeController = controller;

    onStateChange({
      status: "loading",
      data: null,
      error: null,
    });

    try {
      let effectiveStart =
        typeof startTimeUtc === "string" && startTimeUtc.trim()
          ? startTimeUtc.trim()
          : PLANT_2011_HISTORICAL_WINDOW.startTimeUtc;
      let effectiveEnd =
        typeof endTimeUtc === "string" && endTimeUtc.trim()
          ? endTimeUtc.trim()
          : PLANT_2011_HISTORICAL_WINDOW.endTimeUtc;
      let windowOrigin =
        startTimeUtc && endTimeUtc ? "explicit" : "historical_default";

      if (resolveWindowFromLatest && !startTimeUtc && !endTimeUtc) {
        const latestSample = await loadLatestReading({
          plantId: cleanPlantId,
          meterId: normalizedMeterIds[0],
          parameterCode: normalizedParamCodes[0],
          allowNotFound: true,
          signal: controller.signal,
          baseUrl,
          fetchImpl,
        });
        if (requestId !== latestRequestId || controller.signal.aborted) {
          return null;
        }
        if (latestSample?.timestampUtc) {
          const anchored = buildHistoricalWindowFromLatest(latestSample.timestampUtc, 24);
          effectiveStart = anchored.startTimeUtc;
          effectiveEnd = anchored.endTimeUtc;
          windowOrigin = "latest_anchored_24h";
        }
      }

      const isMultiMeter = normalizedMeterIds.length > 1;
      const seriesByParameter = {};
      let hasAnyPoints = false;

      if (isMultiMeter) {
        const results = await Promise.all(
          normalizedParamCodes.map((paramCode) =>
            loadMultiSeries({
              plantId: cleanPlantId,
              parameterCode: paramCode,
              startTimeUtc: effectiveStart,
              endTimeUtc: effectiveEnd,
              meterIds: normalizedMeterIds,
              limit,
              signal: controller.signal,
              baseUrl,
              fetchImpl,
            }),
          ),
        );

        if (requestId !== latestRequestId || controller.signal.aborted) {
          return null;
        }

        for (const result of results) {
          seriesByParameter[result.parameterCode] = result;
          if (result.totalReturned > 0) {
            hasAnyPoints = true;
          }
        }
      } else {
        const targetMeterId = normalizedMeterIds[0];
        const results = await Promise.all(
          normalizedParamCodes.map((paramCode) =>
            loadSingleSeries({
              plantId: cleanPlantId,
              meterId: targetMeterId,
              parameterCode: paramCode,
              startTimeUtc: effectiveStart,
              endTimeUtc: effectiveEnd,
              limit,
              signal: controller.signal,
              baseUrl,
              fetchImpl,
            }),
          ),
        );

        if (requestId !== latestRequestId || controller.signal.aborted) {
          return null;
        }

        for (const result of results) {
          seriesByParameter[result.parameterCode] = result;
          if (result.points.length > 0) {
            hasAnyPoints = true;
          }
        }
      }

      const payload = {
        plantId: cleanPlantId,
        meterIds: normalizedMeterIds,
        parameterCodes: normalizedParamCodes,
        mode: isMultiMeter ? "multi_meter" : "single_meter",
        window: {
          startTimeUtc: effectiveStart,
          endTimeUtc: effectiveEnd,
          origin: windowOrigin,
        },
        seriesByParameter,
      };

      onStateChange({
        status: hasAnyPoints ? "success" : "empty",
        data: payload,
        error: null,
      });
      return payload;
    } catch (error) {
      if (
        error?.name === "AbortError" ||
        requestId !== latestRequestId ||
        controller.signal.aborted
      ) {
        return null;
      }

      onStateChange({
        status: "error",
        data: null,
        error,
      });
      return null;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  }

  return { run, abort };
}

/**
 * React hook retrieving registered active meters for a plant (default Plant 2011).
 */
export function usePlantMeters({
  plantId = PLANT_2011_ID,
  utilityType = "electricity",
  isActive = true,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  const [state, setState] = useState(() => ({
    status: enabled && plantId ? "loading" : "idle",
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = createPlantMetersController({
      onStateChange: setState,
    });

    controller.run({
      plantId,
      utilityType,
      isActive,
      enabled,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [plantId, utilityType, isActive, enabled, baseUrl, fetchImpl, reloadToken]);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    refetch,
  };
}

/**
 * React hook retrieving persisted historical Plant 2011 telemetry for selected meter(s) and parameters.
 */
export function usePlantTelemetry({
  plantId = PLANT_2011_ID,
  meterIds,
  parameterCodes = APPROVED_PLANT_2011_PARAMETER_CODES,
  startTimeUtc,
  endTimeUtc,
  resolveWindowFromLatest = false,
  limit,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  const meterIdsKey = normalizeIdList(meterIds).join(",");
  const paramCodesKey = normalizeIdList(parameterCodes).join(",");

  const [state, setState] = useState(() => ({
    status:
      enabled && plantId && meterIdsKey && paramCodesKey ? "loading" : "idle",
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const normalizedMeters = meterIdsKey ? meterIdsKey.split(",") : [];
    const normalizedParams = paramCodesKey ? paramCodesKey.split(",") : [];
    const controller = createPlantTelemetryController({
      onStateChange: setState,
    });

    controller.run({
      plantId,
      meterIds: normalizedMeters,
      parameterCodes: normalizedParams,
      startTimeUtc,
      endTimeUtc,
      resolveWindowFromLatest,
      limit,
      enabled,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [
    plantId,
    meterIdsKey,
    paramCodesKey,
    startTimeUtc,
    endTimeUtc,
    resolveWindowFromLatest,
    limit,
    enabled,
    baseUrl,
    fetchImpl,
    reloadToken,
  ]);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    refetch,
  };
}
