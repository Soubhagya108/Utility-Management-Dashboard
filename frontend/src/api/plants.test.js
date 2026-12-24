import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "./client.js";
import { fetchPlantById, fetchPlants, normalizeRegisteredPlant } from "./plants.js";
import { createPlantsController } from "../hooks/usePlants.js";
import {
  findSelectedPlantRecord,
  normalizePlantId,
  pickDefaultRegisteredPlant,
  resolveSelectedPlantId,
} from "../utils/plantSelection.js";

function makeJsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "Error",
    headers: {
      get: (name) =>
        name.toLowerCase() === "content-type" ? "application/json" : null,
    },
    text: async () => JSON.stringify(body),
  };
}

test("fetchPlants retrieves paginated registered plants and preserves string plantId without hardcoded fixtures", async () => {
  const requestedUrls = [];
  const fetchImpl = async (url) => {
    requestedUrls.push(String(url));
    if (String(url).includes("offset=0")) {
      return makeJsonResponse({
        items: [
          {
            plant_id: "2011",
            plant_code: "2011",
            plant_name: "Plant 2011",
            timezone: "Asia/Kolkata",
            location: null,
            is_active: true,
            created_at: "2026-12-22T00:00:00Z",
            updated_at: "2026-12-22T00:00:00Z",
          },
        ],
        total: 2,
        limit: 1,
        offset: 0,
        has_more: true,
      });
    }
    return makeJsonResponse({
      items: [
        {
          plant_id: "2012",
          plant_code: "P2012",
          plant_name: "Plant 2012",
          timezone: "Asia/Kolkata",
          location: "Block B",
          is_active: true,
          created_at: "2026-12-22T00:00:00Z",
          updated_at: "2026-12-22T00:00:00Z",
        },
      ],
      total: 2,
      limit: 1,
      offset: 1,
      has_more: false,
    });
  };

  const result = await fetchPlants({ limit: 1, fetchImpl });
  assert.equal(requestedUrls.length, 2);
  assert.match(requestedUrls[0], /\/api\/v1\/plants\?is_active=true&limit=1&offset=0$/);
  assert.equal(result.total, 2);
  assert.equal(result.hasMore, false);
  assert.equal(result.items.length, 2);
  assert.strictEqual(typeof result.items[0].plantId, "string");
  assert.equal(result.items[0].plantId, "2011");
  assert.equal(result.items[0].plantName, "Plant 2011");
  assert.equal(result.items[1].plantId, "2012");
});

test("fetchPlantById validates and normalizes a single plant record", async () => {
  const fetchImpl = async () =>
    makeJsonResponse({
      plant_id: "2011",
      plant_code: "2011",
      plant_name: "Plant 2011",
      timezone: "Asia/Kolkata",
      location: null,
      is_active: true,
    });

  const plant = await fetchPlantById({ plantId: "2011", fetchImpl });
  assert.equal(plant.plantId, "2011");
  assert.equal(plant.timezone, "Asia/Kolkata");
  assert.throws(() => normalizeRegisteredPlant({ plant_id: "" }), ApiError);
});

test("createPlantsController manages loading, success, empty, error, and idle states", async () => {
  const states = [];
  const controller = createPlantsController({
    loadPlants: async () => ({
      items: [{ plantId: "2011", plantName: "Plant 2011", isActive: true }],
      total: 1,
      hasMore: false,
    }),
    onStateChange: (next) => states.push(next),
  });

  await controller.run();
  assert.deepEqual(
    states.map((s) => s.status),
    ["loading", "success"],
  );
  assert.equal(states[1].data.items[0].plantId, "2011");

  const emptyStates = [];
  const emptyController = createPlantsController({
    loadPlants: async () => ({ items: [], total: 0, hasMore: false }),
    onStateChange: (next) => emptyStates.push(next),
  });
  await emptyController.run();
  assert.deepEqual(
    emptyStates.map((s) => s.status),
    ["loading", "empty"],
  );

  const errorStates = [];
  const errorController = createPlantsController({
    loadPlants: async () => {
      throw new ApiError("Backend unavailable", { status: 503 });
    },
    onStateChange: (next) => errorStates.push(next),
  });
  await errorController.run();
  assert.deepEqual(
    errorStates.map((s) => s.status),
    ["loading", "error"],
  );
  assert.equal(errorStates[1].error.status, 503);

  const idleStates = [];
  const idleController = createPlantsController({
    onStateChange: (next) => idleStates.push(next),
  });
  await idleController.run({ enabled: false });
  assert.deepEqual(
    idleStates.map((s) => s.status),
    ["idle"],
  );
});

test("createPlantsController cancels older requests and ignores stale responses", async () => {
  let resolveFirst;
  const abortedSignals = [];
  const states = [];

  const controller = createPlantsController({
    loadPlants: ({ signal }) => {
      const idx = abortedSignals.length;
      abortedSignals.push(signal);
      if (idx === 0) {
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      }
      return Promise.resolve({
        items: [{ plantId: "2012", plantName: "Fresh Plant", isActive: true }],
        total: 1,
        hasMore: false,
      });
    },
    onStateChange: (next) => states.push(next),
  });

  const firstRun = controller.run();
  const secondRun = controller.run();

  assert.equal(abortedSignals[0].aborted, true);
  assert.equal(abortedSignals[1].aborted, false);

  await secondRun;
  resolveFirst({
    items: [{ plantId: "9999", plantName: "Stale Plant", isActive: true }],
    total: 1,
    hasMore: false,
  });
  await firstRun;

  const finalState = states[states.length - 1];
  assert.equal(finalState.status, "success");
  assert.equal(finalState.data.items[0].plantId, "2012");
});

test("plantSelection helpers initialize active plant IDs as strings and update shared selection cleanly", () => {
  assert.equal(normalizePlantId(2011), "2011");
  assert.equal(normalizePlantId(" 2011 "), "2011");
  assert.equal(normalizePlantId(""), null);

  const plants = [
    { plantId: "1001", plantName: "Inactive Site", isActive: false },
    { plantId: "2011", plantName: "Plant 2011", isActive: true },
    { plantId: "2020", plantName: "Plant 2020", isActive: true },
  ];

  assert.equal(pickDefaultRegisteredPlant(plants).plantId, "2011");
  assert.equal(
    resolveSelectedPlantId({ requestedPlantId: null, plants, plantsStatus: "success" }),
    "2011",
  );
  assert.equal(
    resolveSelectedPlantId({ requestedPlantId: "2020", plants, plantsStatus: "success" }),
    "2020",
  );
  assert.equal(
    resolveSelectedPlantId({ requestedPlantId: "Chakan", plants, plantsStatus: "success" }),
    "2011",
  );
  assert.equal(
    resolveSelectedPlantId({ requestedPlantId: null, plants: [], plantsStatus: "empty" }),
    null,
  );
  assert.equal(findSelectedPlantRecord(plants, "2020").plantName, "Plant 2020");
});
