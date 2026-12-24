import { useCallback, useEffect, useState } from "react";
import { fetchPlants } from "../api/plants.js";

/**
 * Pure request controller for retrieving registered plants from the backend.
 * Manages AbortController cancellation and monotonic request IDs cleanly.
 */
export function createPlantsController({
  loadPlants = fetchPlants,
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
    isActive = true,
    limit,
    maxPages,
    enabled = true,
    baseUrl,
    fetchImpl,
  } = {}) {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const requestId = ++latestRequestId;
    if (!enabled) {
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
      const result = await loadPlants({
        isActive,
        limit,
        maxPages,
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
 * React hook retrieving registered plants from GET /api/v1/plants.
 */
export function usePlants({
  isActive = true,
  limit,
  maxPages,
  enabled = true,
  baseUrl,
  fetchImpl,
} = {}) {
  const [state, setState] = useState(() => ({
    status: enabled ? "loading" : "idle",
    data: null,
    error: null,
  }));
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = createPlantsController({
      onStateChange: setState,
    });

    controller.run({
      isActive,
      limit,
      maxPages,
      enabled,
      baseUrl,
      fetchImpl,
    });

    return () => {
      controller.abort();
    };
  }, [isActive, limit, maxPages, enabled, baseUrl, fetchImpl, reloadToken]);

  const refetch = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  return {
    ...state,
    refetch,
  };
}
