import { useCallback, useEffect, useMemo, useState } from "react";
import { usePlants } from "../hooks/usePlants.js";
import {
  findSelectedPlantRecord,
  normalizePlantId,
  resolveSelectedPlantId,
} from "../utils/plantSelection.js";
import {
  readSavedPlantId,
  writeSavedPlantId,
} from "../utils/previewWorkspaceStorage.js";
import { PlantSelectionContext } from "./plantSelectionContext.js";

function PlantSelectionProvider({
  children,
  initialPlantId = null,
  isActive = true,
  enabled = true,
  baseUrl,
  fetchImpl,
  persistSelection = true,
  storage,
}) {
  const [requestedPlantId, setRequestedPlantId] = useState(() => {
    const explicit = normalizePlantId(initialPlantId);
    if (explicit) {
      return explicit;
    }
    return persistSelection ? readSavedPlantId(storage) : null;
  });

  const plantsQuery = usePlants({
    isActive,
    enabled,
    baseUrl,
    fetchImpl,
  });

  const plants = useMemo(
    () => (plantsQuery.status === "success" ? plantsQuery.data.items : []),
    [plantsQuery.status, plantsQuery.data],
  );

  const selectedPlantId = useMemo(
    () =>
      resolveSelectedPlantId({
        requestedPlantId,
        plants,
        plantsStatus: plantsQuery.status,
      }),
    [requestedPlantId, plants, plantsQuery.status],
  );

  const selectedPlant = useMemo(
    () => findSelectedPlantRecord(plants, selectedPlantId),
    [plants, selectedPlantId],
  );

  useEffect(() => {
    if (!persistSelection) {
      return;
    }
    if (plantsQuery.status === "success") {
      writeSavedPlantId(selectedPlantId, storage);
    }
  }, [persistSelection, plantsQuery.status, selectedPlantId, storage]);

  const selectPlant = useCallback(
    (nextPlantId) => {
      const normalized = normalizePlantId(nextPlantId);
      setRequestedPlantId(normalized);
      if (persistSelection) {
        writeSavedPlantId(normalized, storage);
      }
    },
    [persistSelection, storage],
  );

  const value = useMemo(
    () => ({
      plants,
      plantsStatus: plantsQuery.status,
      plantsError: plantsQuery.error,
      selectedPlantId,
      selectedPlant,
      selectPlant,
      setSelectedPlantId: selectPlant,
      refetchPlants: plantsQuery.refetch,
    }),
    [
      plants,
      plantsQuery.status,
      plantsQuery.error,
      selectedPlantId,
      selectedPlant,
      selectPlant,
      plantsQuery.refetch,
    ],
  );

  return (
    <PlantSelectionContext.Provider value={value}>
      {children}
    </PlantSelectionContext.Provider>
  );
}

export default PlantSelectionProvider;
