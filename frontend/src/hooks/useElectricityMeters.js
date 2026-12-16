import { useCallback, useEffect, useState } from "react";
import { fetchElectricityMeterTableData } from "../api/electricityMeters.js";
import { getElectricityTrendConfig } from "./useElectricityMeasurements.js";

export function createElectricityMetersController({
  loadMeters = fetchElectricityMeterTableData,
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

  async function run({ plantId, baseUrl, fetchImpl } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    const normalizedPlantId =
      typeof plantId === "string" ? plantId.trim() : "";

    const controller = new AbortController();
    activeController = controller;

    onStateChange({
      status: "loading",
      data: null,
      error: null,
    });

    try {
      const result = await loadMeters({
        plantId: normalizedPlantId || undefined,
        signal: controller.signal,
        baseUrl,
        fetchImpl,
      });

      if (requestId !== latestRequestId || controller.signal.aborted) {
        return null;
      }

      onStateChange({
        status: result.rows.length > 0 ? "success" : "empty",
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

export function useElectricityMeters({
  plantId: overridePlantId,
  baseUrl,
  fetchImpl,
} = {}) {
  const defaultConfig = getElectricityTrendConfig();
  const plantId =
    overridePlantId !== undefined
      ? String(overridePlantId ?? "").trim()
      : defaultConfig.plantId;

  const [state, setState] = useState(() => ({
    status: "loading",
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = createElectricityMetersController({
      onStateChange: setState,
    });

    controller.run({
      plantId,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [plantId, baseUrl, fetchImpl, reloadToken]);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    config: {
      plantId,
    },
    refetch,
  };
}
