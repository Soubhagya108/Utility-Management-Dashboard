import { createContext, useContext } from "react";

export const PlantSelectionContext = createContext(null);

export function useOptionalPlantSelection() {
  return useContext(PlantSelectionContext);
}

export function usePlantSelection() {
  const context = useContext(PlantSelectionContext);
  if (!context) {
    throw new Error(
      "usePlantSelection must be used within a PlantSelectionProvider.",
    );
  }
  return context;
}
