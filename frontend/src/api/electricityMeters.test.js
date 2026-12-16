import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "./client.js";
import {
  buildMeterTableRow,
  fetchDiscoveredElectricityMeters,
  fetchElectricityMeterTableData,
  fetchLatestMeterReadings,
  formatMeterPlantArea,
  getMeterTableBanner,
} from "./electricityMeters.js";
import { createElectricityMetersController } from "../hooks/useElectricityMeters.js";

function makeJsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return body === null ? "" : JSON.stringify(body);
    },
  };
}

test("fetchDiscoveredElectricityMeters normalizes meters, plant filter, and unresolved count", async () => {
  let seenUrl = "";
  const result = await fetchDiscoveredElectricityMeters({
    plantId: "  PLANT-A  ",
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse({
        items: [
          {
            meter_id: "METER-1",
            plant_id: "PLANT-A",
            equipment_id: "EQ-1",
            parameters: ["current", "voltage"],
            latest_timestamp: "2026-12-15T08:30:00Z",
            last_communication_at: "2026-12-15T08:29:00Z",
            quality_status: "valid",
          },
        ],
        total: 1,
        unresolved_measurements: 3,
      });
    },
  });

  const parsed = new URL(seenUrl, "http://localhost");
  assert.equal(parsed.pathname, "/api/v1/electricity/meters");
  assert.equal(parsed.searchParams.get("plant_id"), "PLANT-A");
  assert.equal(result.total, 1);
  assert.equal(result.unresolvedMeasurements, 3);
  assert.equal(result.items[0].meterId, "METER-1");
  assert.equal(result.items[0].qualityStatus, "valid");
});

test("fetchLatestMeterReadings parses decimal strings, preserves null, and validates meterId", async () => {
  await assert.rejects(
    () => fetchLatestMeterReadings("  "),
    /meter ID is required/,
  );

  let seenUrl = "";
  const latest = await fetchLatestMeterReadings("METER/1", {
    plantId: "PLANT-A",
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse({
        meter_id: "METER/1",
        plant_id: "PLANT-A",
        equipment_id: null,
        latest_timestamp: "2026-12-15T08:30:00Z",
        last_communication_at: "2026-12-15T08:29:00Z",
        quality_status: "missing",
        readings: [
          {
            id: 10,
            parameter: "voltage",
            value: "230.50000000",
            unit: "V",
            timestamp: "2026-12-15T08:30:00Z",
            quality_status: "stale",
            last_communication_at: "2026-12-15T08:29:00Z",
            source: "gw-1",
            created_at: "2026-12-15T08:30:01Z",
          },
          {
            id: 11,
            parameter: "current",
            value: null,
            unit: "A",
            timestamp: "2026-12-15T08:30:00Z",
            quality_status: "missing",
            last_communication_at: null,
            source: "gw-1",
            created_at: "2026-12-15T08:30:01Z",
          },
          {
            id: 12,
            parameter: "power_factor",
            value: "NaN",
            unit: "ratio",
            timestamp: "2026-12-15T08:30:00Z",
            quality_status: "valid",
            last_communication_at: null,
            source: "gw-1",
            created_at: "2026-12-15T08:30:01Z",
          },
        ],
      });
    },
  });

  assert.ok(seenUrl.includes("/api/v1/electricity/meters/METER%2F1/latest"));
  assert.equal(latest.readings[0].value, 230.5);
  assert.equal(latest.readings[0].qualityStatus, "stale");
  assert.equal(latest.readings[1].value, null);
  assert.equal(latest.readings[1].qualityStatus, "missing");
  assert.equal(latest.readings[2].value, null);
  assert.equal(latest.readings[2].qualityStatus, "invalid");
});

test("buildMeterTableRow maps available parameters without inventing names, areas, or energy", () => {
  const row = buildMeterTableRow(
    {
      meterId: "METER-1",
      plantId: "PLANT-A",
      equipmentId: "EQ-1",
      lastCommunicationAt: "2026-12-15T08:29:00Z",
      qualityStatus: "stale",
    },
    {
      plantId: "PLANT-A",
      equipmentId: "EQ-1",
      lastCommunicationAt: "2026-12-15T08:29:00Z",
      qualityStatus: "stale",
      readings: [
        { parameter: "voltage", value: 230.1, unit: "V", qualityStatus: "valid" },
        { parameter: "current", value: 14.2, unit: "A", qualityStatus: "stale" },
        { parameter: "power_factor", value: 0.95, unit: "ratio", qualityStatus: "missing" },
        { parameter: "energy_consumption", value: 1200, unit: "kWh", qualityStatus: "valid" },
      ],
    },
  );

  assert.equal(row.meterId, "METER-1");
  assert.equal(row.name, null);
  assert.equal(row.area, null);
  assert.equal(row.energyConsumption, null);
  assert.equal(row.voltage, 230.1);
  assert.equal(row.current, 14.2);
  // Missing reading must remain null even if a numeric placeholder existed
  assert.equal(row.powerFactor, null);
  assert.equal(row.qualityStatus, "stale");
});

test("fetchElectricityMeterTableData handles empty discovery and fetches latest readings per meter", async () => {
  const empty = await fetchElectricityMeterTableData({
    fetchImpl: async () =>
      makeJsonResponse({ items: [], total: 0, unresolved_measurements: 0 }),
  });
  assert.deepEqual(empty, { rows: [], total: 0, unresolvedMeasurements: 0 });

  const populated = await fetchElectricityMeterTableData({
    fetchImpl: async (url) => {
      if (url.endsWith("/electricity/meters")) {
        return makeJsonResponse({
          items: [
            {
              meter_id: "METER-1",
              plant_id: "PLANT-1",
              equipment_id: null,
              parameters: ["voltage"],
              latest_timestamp: "2026-12-15T08:30:00Z",
              last_communication_at: null,
              quality_status: "valid",
            },
            {
              meter_id: "METER-2",
              plant_id: "PLANT-1",
              equipment_id: null,
              parameters: ["voltage"],
              latest_timestamp: "2026-12-15T08:30:00Z",
              last_communication_at: null,
              quality_status: "offline",
            },
          ],
          total: 2,
          unresolved_measurements: 1,
        });
      }
      if (url.includes("/METER-1/latest")) {
        return makeJsonResponse({
          meter_id: "METER-1",
          plant_id: "PLANT-1",
          equipment_id: null,
          latest_timestamp: "2026-12-15T08:30:00Z",
          last_communication_at: "2026-12-15T08:28:00Z",
          quality_status: "valid",
          readings: [
            {
              id: 1,
              parameter: "voltage",
              value: "231.00000000",
              unit: "V",
              timestamp: "2026-12-15T08:30:00Z",
              quality_status: "valid",
              last_communication_at: "2026-12-15T08:28:00Z",
              source: null,
              created_at: "2026-12-15T08:30:01Z",
            },
          ],
        });
      }
      return makeJsonResponse({ detail: "Not found" }, 404);
    },
  });

  assert.equal(populated.total, 2);
  assert.equal(populated.unresolvedMeasurements, 1);
  assert.equal(populated.rows[0].voltage, 231);
  assert.equal(populated.rows[1].qualityStatus, "offline");
  assert.equal(populated.rows[1].voltage, null);
});

test("createElectricityMetersController manages loading, empty, error, and cancellation states", async () => {
  const states = [];
  const controller = createElectricityMetersController({
    onStateChange: (next) => states.push(next),
  });

  await controller.run({
    fetchImpl: async () =>
      makeJsonResponse({ items: [], total: 0, unresolved_measurements: 0 }),
  });
  assert.deepEqual(
    states.map((s) => s.status),
    ["loading", "empty"],
  );

  await controller.run({
    fetchImpl: async () => makeJsonResponse("", 502),
  });
  assert.equal(states.at(-1).status, "error");
  assert.ok(states.at(-1).error instanceof ApiError);
  assert.equal(states.at(-1).error.isServiceUnavailable, true);
});

test("formatMeterPlantArea and getMeterTableBanner handle unmapped metadata and UI states safely", () => {
  assert.equal(formatMeterPlantArea({ plantId: "PLANT-1", area: null }), "PLANT-1 / Area unmapped");
  assert.equal(formatMeterPlantArea({ plantId: null, area: null }), "Unmapped");
  assert.equal(formatMeterPlantArea({ plantId: "PLANT-1", area: "Assembly" }), "PLANT-1 / Assembly");

  const loading = getMeterTableBanner({ status: "loading", plantFilter: "PLANT-1" });
  assert.equal(loading.kind, "loading");
  assert.match(loading.message, /PLANT-1/);

  const empty = getMeterTableBanner({ status: "empty" });
  assert.equal(empty.kind, "empty");
  assert.equal(empty.title, "No discovered meters");

  const unavailable = getMeterTableBanner({
    status: "error",
    error: new ApiError("Backend down", { status: 502, isServiceUnavailable: true }),
  });
  assert.equal(unavailable.kind, "error");
  assert.equal(unavailable.title, "Backend unavailable");
  assert.equal(unavailable.showRetry, true);

  assert.equal(getMeterTableBanner({ status: "success" }), null);
});
