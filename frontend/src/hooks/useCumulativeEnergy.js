import { useCallback, useEffect, useRef, useState } from "react";
import {
  CUMULATIVE_ENERGY_PARAMETER_CODE,
  DEFAULT_CUMULATIVE_LEDGER_LIMIT,
  fetchCumulativeIntervals,
  fetchMeterPeriodConsumption,
  fetchMultiMeterPeriodConsumption,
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

function isRegisteredMeterNotConfiguredError(error, isRegisteredMeter) {
  return Boolean(isRegisteredMeter && error?.status === 404);
}

function isUnconfiguredCadenceFilterError(error) {
  if (error?.status !== 422) {
    return false;
  }
  const msg = String(error?.message ?? "");
  const detail = typeof error?.detail === "string" ? error.detail : "";
  return (
    msg.includes("EXPECTED_INTERVAL_UNCONFIGURED") ||
    detail.includes("EXPECTED_INTERVAL_UNCONFIGURED")
  );
}

/**
 * Pure request controller for single-meter (Step E1) and multi-meter (Step E2)
 * cumulative period consumption queries.
 */
export function createPeriodConsumptionController({
  loadSingle = fetchMeterPeriodConsumption,
  loadMulti = fetchMultiMeterPeriodConsumption,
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
    utilityType = "electricity",
    plantId,
    meterIds,
    parameterCode,
    periodType,
    boundaryMode = "strict",
    referenceDateLocal,
    useLiveClock = false,
    startTimeUtc,
    endTimeUtc,
    isRegisteredMeter = true,
    enabled = true,
    baseUrl,
    fetchImpl,
  } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    const isElectricity = utilityType === "electricity";
    const rawPlantId =
      plantId === undefined ? (isElectricity ? PLANT_2011_ID : "") : plantId;
    const rawParamCode =
      parameterCode === undefined
        ? isElectricity
          ? CUMULATIVE_ENERGY_PARAMETER_CODE
          : ""
        : parameterCode;
    const cleanPlantId = typeof rawPlantId === "string" ? rawPlantId.trim() : "";
    const cleanParamCode = typeof rawParamCode === "string" ? rawParamCode.trim() : "";
    const normalizedMeterIds = normalizeIdList(meterIds);

    if (
      !enabled ||
      !cleanPlantId ||
      !cleanParamCode ||
      normalizedMeterIds.length === 0 ||
      !periodType
    ) {
      onStateChange({
        status: "idle",
        mode: null,
        data: null,
        error: null,
      });
      return null;
    }

    if (
      periodType === "custom" &&
      (!startTimeUtc || !endTimeUtc || Date.parse(startTimeUtc) >= Date.parse(endTimeUtc))
    ) {
      onStateChange({
        status: "idle",
        mode: null,
        data: null,
        error: null,
      });
      return null;
    }

    if (periodType !== "custom" && !referenceDateLocal && !useLiveClock) {
      onStateChange({
        status: "idle",
        mode: null,
        data: null,
        error: null,
      });
      return null;
    }

    const isMulti = normalizedMeterIds.length > 1;
    const mode = isMulti ? "multi_meter" : "single_meter";
    const controller = new AbortController();
    activeController = controller;

    onStateChange({
      status: "loading",
      mode,
      data: null,
      error: null,
    });

    try {
      const payload = isMulti
        ? await loadMulti({
            plantId: cleanPlantId,
            parameterCode: cleanParamCode,
            meterIds: normalizedMeterIds,
            periodType,
            boundaryMode,
            referenceDateLocal,
            useLiveClock,
            startTimeUtc,
            endTimeUtc,
            signal: controller.signal,
            baseUrl,
            fetchImpl,
          })
        : await loadSingle({
            plantId: cleanPlantId,
            meterId: normalizedMeterIds[0],
            parameterCode: cleanParamCode,
            periodType,
            boundaryMode,
            referenceDateLocal,
            useLiveClock,
            startTimeUtc,
            endTimeUtc,
            signal: controller.signal,
            baseUrl,
            fetchImpl,
          });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      onStateChange({
        status: "success",
        mode,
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

      if (!isMulti && isRegisteredMeterNotConfiguredError(error, isRegisteredMeter)) {
        onStateChange({
          status: "not_configured",
          mode,
          data: null,
          error,
        });
        return null;
      }

      onStateChange({
        status: "error",
        mode,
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
 * Pure request controller for keyset-paginated single-meter interval ledger (Step E2),
 * appending 100 rows per request via next_cursor.
 */
export function createCumulativeIntervalsController({
  loadIntervals = fetchCumulativeIntervals,
  onStateChange,
}) {
  let latestRequestId = 0;
  let activeController = null;
  let lastRunParams = null;
  let currentData = null;
  let isLoadingMore = false;

  function abort() {
    latestRequestId += 1;
    isLoadingMore = false;
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
  }

  async function run({
    plantId = PLANT_2011_ID,
    meterId,
    parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE,
    startTimeUtc,
    endTimeUtc,
    calculationStatuses,
    standardIntervalsOnly = false,
    limit = DEFAULT_CUMULATIVE_LEDGER_LIMIT,
    isRegisteredMeter = true,
    enabled = true,
    baseUrl,
    fetchImpl,
  } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    isLoadingMore = false;
    currentData = null;

    const cleanPlantId = typeof plantId === "string" ? plantId.trim() : "";
    const cleanMeterId = typeof meterId === "string" ? meterId.trim() : "";
    const normalizedStatuses = normalizeIdList(calculationStatuses);

    if (
      !enabled ||
      !cleanPlantId ||
      !cleanMeterId ||
      !startTimeUtc ||
      !endTimeUtc ||
      Date.parse(startTimeUtc) >= Date.parse(endTimeUtc)
    ) {
      lastRunParams = null;
      onStateChange({
        status: "idle",
        data: null,
        error: null,
        isLoadingMore: false,
        appendError: null,
      });
      return null;
    }

    lastRunParams = {
      plantId: cleanPlantId,
      meterId: cleanMeterId,
      parameterCode,
      startTimeUtc,
      endTimeUtc,
      calculationStatuses: normalizedStatuses.length > 0 ? normalizedStatuses : undefined,
      standardIntervalsOnly: Boolean(standardIntervalsOnly),
      limit,
      isRegisteredMeter,
      baseUrl,
      fetchImpl,
    };

    const controller = new AbortController();
    activeController = controller;

    onStateChange({
      status: "loading",
      data: null,
      error: null,
      isLoadingMore: false,
      appendError: null,
    });

    try {
      const payload = await loadIntervals({
        ...lastRunParams,
        cursor: undefined,
        signal: controller.signal,
      });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      currentData = payload;
      onStateChange({
        status: payload.intervals.length > 0 ? "success" : "empty",
        data: payload,
        error: null,
        isLoadingMore: false,
        appendError: null,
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

      if (isRegisteredMeterNotConfiguredError(error, isRegisteredMeter)) {
        onStateChange({
          status: "not_configured",
          data: null,
          error,
          isLoadingMore: false,
          appendError: null,
        });
        return null;
      }

      if (isUnconfiguredCadenceFilterError(error)) {
        onStateChange({
          status: "cadence_unsupported",
          data: null,
          error,
          isLoadingMore: false,
          appendError: null,
        });
        return null;
      }

      onStateChange({
        status: "error",
        data: null,
        error,
        isLoadingMore: false,
        appendError: null,
      });
      return null;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  }

  async function loadMore() {
    if (
      !lastRunParams ||
      !currentData ||
      !currentData.hasMore ||
      !currentData.nextCursor ||
      isLoadingMore
    ) {
      return null;
    }

    const requestId = ++latestRequestId;
    const controller = new AbortController();
    activeController = controller;
    isLoadingMore = true;

    onStateChange({
      status: currentData.intervals.length > 0 ? "success" : "empty",
      data: currentData,
      error: null,
      isLoadingMore: true,
      appendError: null,
    });

    try {
      const nextPage = await loadIntervals({
        ...lastRunParams,
        cursor: currentData.nextCursor,
        signal: controller.signal,
      });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      const existingIds = new Set(
        currentData.intervals.map((item) => item.intervalId),
      );
      const mergedIntervals = [
        ...currentData.intervals,
        ...nextPage.intervals.filter((item) => !existingIds.has(item.intervalId)),
      ];

      const mergedObserved = Array.from(
        new Set([
          ...(currentData.observedDurationsSeconds ?? []),
          ...(nextPage.observedDurationsSeconds ?? []),
        ]),
      ).sort((a, b) => a - b);

      const mergedWarnings = Array.from(
        new Set([
          ...(currentData.qualityWarnings ?? []),
          ...(nextPage.qualityWarnings ?? []),
        ]),
      );

      currentData = {
        ...nextPage,
        observedDurationsSeconds: mergedObserved,
        qualityWarnings: mergedWarnings,
        returnedCount: mergedIntervals.length,
        intervals: mergedIntervals,
      };
      isLoadingMore = false;

      onStateChange({
        status: mergedIntervals.length > 0 ? "success" : "empty",
        data: currentData,
        error: null,
        isLoadingMore: false,
        appendError: null,
      });
      return currentData;
    } catch (error) {
      if (
        error?.name === "AbortError" ||
        requestId !== latestRequestId ||
        controller.signal.aborted
      ) {
        return null;
      }

      isLoadingMore = false;
      onStateChange({
        status: currentData.intervals.length > 0 ? "success" : "empty",
        data: currentData,
        error: null,
        isLoadingMore: false,
        appendError: error,
      });
      return null;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  }

  return { run, loadMore, abort };
}

/**
 * React hook for E1/E2 period cumulative consumption.
 */
export function usePeriodConsumption({
  utilityType = "electricity",
  plantId,
  meterIds,
  parameterCode,
  periodType,
  boundaryMode = "strict",
  referenceDateLocal,
  useLiveClock = false,
  startTimeUtc,
  endTimeUtc,
  isRegisteredMeter = true,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  const isElectricity = utilityType === "electricity";
  const effectivePlantId =
    plantId === undefined ? (isElectricity ? PLANT_2011_ID : "") : plantId;
  const effectiveParamCode =
    parameterCode === undefined
      ? isElectricity
        ? CUMULATIVE_ENERGY_PARAMETER_CODE
        : ""
      : parameterCode;

  const meterIdsKey = normalizeIdList(meterIds).join(",");
  const [state, setState] = useState(() => ({
    status:
      enabled && effectivePlantId && effectiveParamCode && meterIdsKey
        ? "loading"
        : "idle",
    mode: null,
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const normalizedMeters = meterIdsKey ? meterIdsKey.split(",") : [];
    const controller = createPeriodConsumptionController({
      onStateChange: setState,
    });

    controller.run({
      utilityType,
      plantId: effectivePlantId,
      meterIds: normalizedMeters,
      parameterCode: effectiveParamCode,
      periodType,
      boundaryMode,
      referenceDateLocal,
      useLiveClock,
      startTimeUtc,
      endTimeUtc,
      isRegisteredMeter,
      enabled,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [
    utilityType,
    effectivePlantId,
    meterIdsKey,
    effectiveParamCode,
    periodType,
    boundaryMode,
    referenceDateLocal,
    useLiveClock,
    startTimeUtc,
    endTimeUtc,
    isRegisteredMeter,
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

/**
 * Utility-neutral cumulative consumption hook (Milestone W1B).
 * Prevents non-Electricity callers from silently inheriting Plant 2011 Electricity
 * plantId or energy_consumption defaults when required inputs are omitted.
 */
export function useCumulativeConsumption({
  utilityType = "water",
  plantId,
  meterIds,
  parameterCode,
  periodType,
  boundaryMode = "strict",
  referenceDateLocal,
  useLiveClock = false,
  startTimeUtc,
  endTimeUtc,
  isRegisteredMeter = true,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  return usePeriodConsumption({
    utilityType,
    plantId,
    meterIds,
    parameterCode,
    periodType,
    boundaryMode,
    referenceDateLocal,
    useLiveClock,
    startTimeUtc,
    endTimeUtc,
    isRegisteredMeter,
    enabled,
    baseUrl,
    fetchImpl,
  });
}

/**
 * React hook for Step E2 keyset-paginated interval ledger (100 rows/request append).
 */
export function useCumulativeIntervals({
  plantId = PLANT_2011_ID,
  meterId,
  parameterCode = CUMULATIVE_ENERGY_PARAMETER_CODE,
  startTimeUtc,
  endTimeUtc,
  calculationStatuses,
  standardIntervalsOnly = false,
  limit = DEFAULT_CUMULATIVE_LEDGER_LIMIT,
  isRegisteredMeter = true,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  const statusesKey = normalizeIdList(calculationStatuses).join(",");
  const controllerRef = useRef(null);
  const [state, setState] = useState(() => ({
    status:
      enabled && plantId && meterId && startTimeUtc && endTimeUtc
        ? "loading"
        : "idle",
    data: null,
    error: null,
    isLoadingMore: false,
    appendError: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const normalizedStatuses = statusesKey ? statusesKey.split(",") : undefined;
    const controller = createCumulativeIntervalsController({
      onStateChange: setState,
    });
    controllerRef.current = controller;

    controller.run({
      plantId,
      meterId,
      parameterCode,
      startTimeUtc,
      endTimeUtc,
      calculationStatuses: normalizedStatuses,
      standardIntervalsOnly,
      limit,
      isRegisteredMeter,
      enabled,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
      if (controllerRef.current === controller) {
        controllerRef.current = null;
      }
    };
  }, [
    plantId,
    meterId,
    parameterCode,
    startTimeUtc,
    endTimeUtc,
    statusesKey,
    standardIntervalsOnly,
    limit,
    isRegisteredMeter,
    enabled,
    baseUrl,
    fetchImpl,
    reloadToken,
  ]);

  const loadMore = useCallback(() => {
    return controllerRef.current ? controllerRef.current.loadMore() : null;
  }, []);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    loadMore,
    refetch,
  };
}
