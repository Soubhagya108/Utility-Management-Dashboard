import { useCallback, useEffect, useState } from "react";
import { fetchPerformanceTrends } from "../api/electricityMeasurements.js";

export function getElectricityTrendConfig(env = import.meta.env ?? {}) {
  const meterId = typeof env.VITE_ELECTRICITY_METER_ID === "string"
    ? env.VITE_ELECTRICITY_METER_ID.trim()
    : "";
  const plantId = typeof env.VITE_ELECTRICITY_PLANT_ID === "string"
    ? env.VITE_ELECTRICITY_PLANT_ID.trim()
    : "";

  return {
    meterId,
    plantId,
  };
}

export function createElectricityTrendsController({
  loadTrends = fetchPerformanceTrends,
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
    meterId,
    plantId,
    reportingPeriod,
    baseUrl,
    fetchImpl,
  }) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    const normalizedMeterId = typeof meterId === "string" ? meterId.trim() : "";
    const normalizedPlantId =
      typeof plantId === "string" ? plantId.trim() : "";

    if (!normalizedMeterId) {
      onStateChange({
        status: "unconfigured",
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
      const result = await loadTrends({
        meterId: normalizedMeterId,
        plantId: normalizedPlantId || undefined,
        reportingPeriod,
        signal: controller.signal,
        baseUrl,
        fetchImpl,
      });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      const hasAnyRecords =
        result.series.voltage.length > 0 ||
        result.series.current.length > 0 ||
        result.series.powerFactor.length > 0;

      onStateChange({
        status: hasAnyRecords ? "success" : "empty",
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

export function getUnitMismatchCount(data) {
  if (!data?.unitMismatches) {
    return 0;
  }
  return Object.values(data.unitMismatches).reduce(
    (sum, count) => sum + (Number.isFinite(count) ? count : 0),
    0,
  );
}

export function useElectricityMeasurements(
  reportingPeriod,
  { meterId: overrideMeterId, plantId: overridePlantId, baseUrl, fetchImpl } = {},
) {
  const defaultConfig = getElectricityTrendConfig();
  const meterId =
    overrideMeterId !== undefined
      ? String(overrideMeterId ?? "").trim()
      : defaultConfig.meterId;
  const plantId =
    overridePlantId !== undefined
      ? String(overridePlantId ?? "").trim()
      : defaultConfig.plantId;

  const [state, setState] = useState(() => ({
    status: meterId ? "loading" : "unconfigured",
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = createElectricityTrendsController({
      onStateChange: setState,
    });

    controller.run({
      meterId,
      plantId,
      reportingPeriod,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [meterId, plantId, reportingPeriod, baseUrl, fetchImpl, reloadToken]);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    config: {
      meterId,
      plantId,
    },
    refetch,
  };
}
