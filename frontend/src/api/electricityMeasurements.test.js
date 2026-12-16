import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, requestJson } from "./client.js";
import {
  formatTimestamp,
  formatTrendTimestamp,
} from "../utils/formatters.js";
import {
  fetchElectricityMeasurements,
  fetchPerformanceTrends,
  getReportingPeriodRange,
  MAX_PAGE_SIZE,
  normalizeElectricityMeasurement,
  parseMeasurementValue,
} from "./electricityMeasurements.js";
import {
  createElectricityTrendsController,
  getElectricityTrendConfig,
  getUnitMismatchCount,
} from "../hooks/useElectricityMeasurements.js";

function makeJsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return body === null ? "" : JSON.stringify(body);
    },
  };
}

function makeMeasurementRow(overrides = {}) {
  return {
    id: 1,
    plant_id: "PLANT-A",
    equipment_id: "EQ-1",
    meter_id: "METER-1",
    scope: "meter",
    parameter: "voltage",
    value: "230.12500000",
    unit: "V",
    timestamp: "2026-12-14T08:30:00Z",
    quality_status: "valid",
    last_communication_at: "2026-12-14T08:29:00Z",
    source: "gateway-1",
    created_at: "2026-12-14T08:30:01Z",
    ...overrides,
  };
}

test("parseMeasurementValue parses decimal strings and preserves null", () => {
  assert.equal(parseMeasurementValue("230.12500000"), 230.125);
  assert.equal(parseMeasurementValue("0.9500"), 0.95);
  assert.equal(parseMeasurementValue("0"), 0);
  assert.equal(parseMeasurementValue(null), null);
  assert.equal(parseMeasurementValue(undefined), null);
});

test("parseMeasurementValue rejects invalid and non-finite inputs without turning them into zero", () => {
  for (const invalidValue of ["NaN", "Infinity", "-Infinity", "not-a-number", "", "   ", true]) {
    assert.equal(parseMeasurementValue(invalidValue), null);
  }
});

test("normalizeElectricityMeasurement preserves quality statuses, null values, and marks invalid numerics", () => {
  for (const qualityStatus of ["valid", "stale", "missing", "invalid", "offline"]) {
    const normalized = normalizeElectricityMeasurement(
      makeMeasurementRow({
        quality_status: qualityStatus,
        value: qualityStatus === "valid" || qualityStatus === "stale" ? "415.50000000" : null,
      }),
    );
    assert.equal(normalized.qualityStatus, qualityStatus);
  }

  const nullRow = normalizeElectricityMeasurement(
    makeMeasurementRow({ value: null, quality_status: "offline" }),
  );
  assert.equal(nullRow.value, null);
  assert.equal(nullRow.qualityStatus, "offline");

  const nonFiniteRow = normalizeElectricityMeasurement(
    makeMeasurementRow({ value: "NaN", quality_status: "valid" }),
  );
  assert.equal(nonFiniteRow.value, null);
  assert.equal(nonFiniteRow.qualityStatus, "invalid");
  assert.equal(nonFiniteRow.isInvalidNumeric, true);
});

test("getReportingPeriodRange converts Asia/Kolkata Today, Week, and Month boundaries to UTC ISO", () => {
  // 2026-12-14 01:00:00 IST == 2026-12-13 19:30:00 UTC
  const reference = new Date("2026-12-13T19:30:00.000Z");

  const today = getReportingPeriodRange("Today", reference);
  assert.equal(today.startTime, "2026-12-13T18:30:00.000Z"); // 2026-12-14 00:00 IST
  assert.equal(today.endTime, "2026-12-13T19:30:00.000Z");

  const week = getReportingPeriodRange("Week", reference);
  assert.equal(week.startTime, "2026-12-07T18:30:00.000Z"); // 2026-12-08 00:00 IST
  assert.equal(week.endTime, "2026-12-13T19:30:00.000Z");

  const month = getReportingPeriodRange("Month", reference);
  assert.equal(month.startTime, "2026-11-30T18:30:00.000Z"); // 2026-12-01 00:00 IST
  assert.equal(month.endTime, "2026-12-13T19:30:00.000Z");
});

test("fetchElectricityMeasurements paginates via has_more and respects max page size 500", async () => {
  const seenUrls = [];
  const fetchImpl = async (url) => {
    seenUrls.push(url);
    const parsed = new URL(url, "http://localhost");
    const offset = Number(parsed.searchParams.get("offset"));
    assert.equal(parsed.searchParams.get("limit"), String(MAX_PAGE_SIZE));

    if (offset === 0) {
      return makeJsonResponse({
        items: [
          makeMeasurementRow({ id: 2, timestamp: "2026-12-14T09:00:00Z" }),
        ],
        total: 2,
        limit: MAX_PAGE_SIZE,
        offset: 0,
        has_more: true,
      });
    }

    return makeJsonResponse({
      items: [
        makeMeasurementRow({ id: 1, timestamp: "2026-12-14T08:00:00Z" }),
      ],
      total: 2,
      limit: MAX_PAGE_SIZE,
      offset: 1,
      has_more: false,
    });
  };

  const result = await fetchElectricityMeasurements({
    meterId: "METER-1",
    plantId: "PLANT-A",
    parameter: "voltage",
    fetchImpl,
  });

  assert.equal(seenUrls.length, 2);
  assert.equal(result.total, 2);
  assert.equal(result.items.length, 2);
});

test("fetchElectricityMeasurements stops on maxPages to prevent infinite loops", async () => {
  const fetchImpl = async () =>
    makeJsonResponse({
      items: [makeMeasurementRow()],
      total: 999,
      limit: 500,
      offset: 0,
      has_more: true,
    });

  await assert.rejects(
    () =>
      fetchElectricityMeasurements({
        meterId: "METER-1",
        parameter: "voltage",
        maxPages: 2,
        fetchImpl,
      }),
    /2-page client safety limit/,
  );
});

test("fetchPerformanceTrends filters by meter, optional plant, parameter, and sorts chronologically", async () => {
  const capturedQueries = [];
  const fetchImpl = async (url) => {
    const parsed = new URL(url, "http://localhost");
    const parameter = parsed.searchParams.get("parameter");
    capturedQueries.push(Object.fromEntries(parsed.searchParams.entries()));

    if (parameter === "voltage") {
      return makeJsonResponse({
        items: [
          makeMeasurementRow({
            id: 20,
            parameter: "voltage",
            unit: "V",
            value: "416.2",
            timestamp: "2026-12-14T09:00:00Z",
            quality_status: "stale",
          }),
          makeMeasurementRow({
            id: 19,
            parameter: "voltage",
            unit: "kV",
            value: "0.415",
            timestamp: "2026-12-14T08:30:00Z",
            quality_status: "valid",
          }),
          makeMeasurementRow({
            id: 18,
            parameter: "voltage",
            unit: "V",
            value: "415.1",
            timestamp: "2026-12-14T08:00:00Z",
            quality_status: "valid",
          }),
        ],
        total: 3,
        limit: 500,
        offset: 0,
        has_more: false,
      });
    }

    if (parameter === "current") {
      return makeJsonResponse({
        items: [
          makeMeasurementRow({
            id: 30,
            parameter: "current",
            unit: "A",
            value: null,
            timestamp: "2026-12-14T08:30:00Z",
            quality_status: "missing",
          }),
        ],
        total: 1,
        limit: 500,
        offset: 0,
        has_more: false,
      });
    }

    return makeJsonResponse({
      items: [
        makeMeasurementRow({
          id: 40,
          parameter: "power_factor",
          unit: "ratio",
          value: "0.9450",
          timestamp: "2026-12-14T08:15:00Z",
          quality_status: "valid",
        }),
      ],
      total: 1,
      limit: 500,
      offset: 0,
      has_more: false,
    });
  };

  const result = await fetchPerformanceTrends({
    meterId: "METER-1",
    plantId: "PLANT-A",
    reportingPeriod: "Today",
    now: new Date("2026-12-14T10:00:00Z"),
    fetchImpl,
  });

  assert.deepEqual(
    capturedQueries.map((query) => query.parameter),
    ["voltage", "current", "power_factor"],
  );
  for (const query of capturedQueries) {
    assert.equal(query.meter_id, "METER-1");
    assert.equal(query.plant_id, "PLANT-A");
    assert.ok(query.start_time.endsWith("Z"));
    assert.ok(query.end_time.endsWith("Z"));
  }

  // Chronological ascending order and mismatched unit exclusion
  assert.deepEqual(
    result.series.voltage.map((row) => [row.timestamp, row.value, row.qualityStatus]),
    [
      ["2026-12-14T08:00:00Z", 415.1, "valid"],
      ["2026-12-14T09:00:00Z", 416.2, "stale"],
    ],
  );
  assert.equal(result.unitMismatches.voltage, 1);
  assert.equal(result.series.current[0].value, null);
  assert.equal(result.series.current[0].qualityStatus, "missing");
  assert.equal(result.series.powerFactor[0].value, 0.945);
});

test("fetchPerformanceTrends requires a valid meterId and omits blank plantId", async () => {
  await assert.rejects(
    () => fetchPerformanceTrends({ meterId: "   ", reportingPeriod: "Today" }),
    /meter ID is required/,
  );

  let seenUrl = "";
  await fetchPerformanceTrends({
    meterId: "METER-9",
    plantId: "  ",
    reportingPeriod: "Today",
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse({ items: [], total: 0, limit: 500, offset: 0, has_more: false });
    },
  });

  const parsed = new URL(seenUrl, "http://localhost");
  assert.equal(parsed.searchParams.get("meter_id"), "METER-9");
  assert.equal(parsed.searchParams.has("plant_id"), false);
});

test("createElectricityTrendsController handles unconfigured, loading, empty, and error states", async () => {
  const states = [];
  const controller = createElectricityTrendsController({
    onStateChange: (next) => states.push(next),
  });

  await controller.run({ meterId: "", reportingPeriod: "Today" });
  assert.equal(states.at(-1).status, "unconfigured");

  await controller.run({
    meterId: "METER-1",
    reportingPeriod: "Today",
    fetchImpl: async () =>
      makeJsonResponse({ items: [], total: 0, limit: 500, offset: 0, has_more: false }),
  });
  assert.deepEqual(
    states.slice(-2).map((state) => state.status),
    ["loading", "empty"],
  );

  await controller.run({
    meterId: "METER-1",
    reportingPeriod: "Today",
    fetchImpl: async () => makeJsonResponse({ detail: "The database is unavailable." }, 503),
  });
  assert.equal(states.at(-1).status, "error");
  assert.ok(states.at(-1).error instanceof ApiError);
  assert.equal(states.at(-1).error.isServiceUnavailable, true);
  assert.equal(states.at(-1).error.message, "The database is unavailable.");
});

test("createElectricityTrendsController cancels older requests and ignores stale responses", async () => {
  const states = [];
  let resolveFirst;
  let firstSignal;
  let callCount = 0;

  const controller = createElectricityTrendsController({
    loadTrends: ({ meterId, signal }) => {
      callCount += 1;
      if (callCount === 1) {
        firstSignal = signal;
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      }
      return Promise.resolve({
        meterId,
        plantId: null,
        reportingPeriod: "Week",
        series: {
          voltage: [normalizeElectricityMeasurement(makeMeasurementRow({ meter_id: meterId }))],
          current: [],
          powerFactor: [],
        },
        totals: { voltage: 1, current: 0, powerFactor: 0 },
        unitMismatches: { voltage: 0, current: 0, powerFactor: 0 },
      });
    },
    onStateChange: (next) => states.push(next),
  });

  const firstPromise = controller.run({ meterId: "METER-OLD", reportingPeriod: "Today" });
  const secondPromise = controller.run({ meterId: "METER-NEW", reportingPeriod: "Week" });

  assert.equal(firstSignal.aborted, true);
  await secondPromise;

  // Resolving the aborted older request afterward must not overwrite the newer result.
  resolveFirst({
    meterId: "METER-OLD",
    plantId: null,
    reportingPeriod: "Today",
    series: { voltage: [], current: [], powerFactor: [] },
    totals: { voltage: 0, current: 0, powerFactor: 0 },
    unitMismatches: { voltage: 0, current: 0, powerFactor: 0 },
  });
  await firstPromise;

  assert.equal(states.at(-1).status, "success");
  assert.equal(states.at(-1).data.meterId, "METER-NEW");
});

test("createElectricityTrendsController surfaces unit mismatches even when resulting chart series are empty", async () => {
  const states = [];
  const controller = createElectricityTrendsController({
    onStateChange: (next) => states.push(next),
  });

  await controller.run({
    meterId: "METER-1",
    reportingPeriod: "Today",
    fetchImpl: async (url) => {
      const parsed = new URL(url, "http://localhost");
      const parameter = parsed.searchParams.get("parameter");
      if (parameter === "voltage") {
        return makeJsonResponse({
          items: [
            makeMeasurementRow({
              id: 51,
              parameter: "voltage",
              unit: "kV",
              value: "11.0",
            }),
          ],
          total: 1,
          limit: 500,
          offset: 0,
          has_more: false,
        });
      }
      return makeJsonResponse({
        items: [],
        total: 0,
        limit: 500,
        offset: 0,
        has_more: false,
      });
    },
  });

  const latest = states.at(-1);
  assert.equal(latest.status, "empty");
  assert.deepEqual(latest.data.series, {
    voltage: [],
    current: [],
    powerFactor: [],
  });
  assert.equal(getUnitMismatchCount(latest.data), 1);
});

test("getElectricityTrendConfig trims configured Vite environment variables", () => {
  assert.deepEqual(
    getElectricityTrendConfig({
      VITE_ELECTRICITY_METER_ID: "  METER-101  ",
      VITE_ELECTRICITY_PLANT_ID: "  PLANT-1  ",
    }),
    { meterId: "METER-101", plantId: "PLANT-1" },
  );
  assert.deepEqual(getElectricityTrendConfig({}), { meterId: "", plantId: "" });
});

test("requestJson classifies 502, 503, and 504 as service unavailable while preserving network and 4xx errors", async () => {
  for (const status of [502, 504]) {
    await assert.rejects(
      () =>
        requestJson("/api/v1/electricity/measurements", {
          fetchImpl: async () => ({
            ok: false,
            status,
            async text() {
              return "";
            },
          }),
        }),
      (error) => {
        assert.ok(error instanceof ApiError);
        assert.equal(error.status, status);
        assert.equal(error.isServiceUnavailable, true);
        assert.equal(error.isNetworkError, false);
        assert.equal(error.message, "The backend service or database is unavailable.");
        return true;
      },
    );
  }

  await assert.rejects(
    () =>
      requestJson("/api/v1/electricity/measurements", {
        fetchImpl: async () =>
          makeJsonResponse({ detail: "The database is unavailable." }, 503),
      }),
    (error) => {
      assert.equal(error.status, 503);
      assert.equal(error.isServiceUnavailable, true);
      assert.equal(error.message, "The database is unavailable.");
      return true;
    },
  );

  await assert.rejects(
    () =>
      requestJson("/api/v1/electricity/measurements", {
        fetchImpl: async () =>
          makeJsonResponse({ detail: [{ loc: ["query", "limit"], msg: "too large" }] }, 422),
      }),
    (error) => {
      assert.equal(error.status, 422);
      assert.equal(error.isServiceUnavailable, false);
      assert.equal(error.isValidationError, true);
      assert.equal(error.message, "query.limit: too large");
      return true;
    },
  );

  await assert.rejects(
    () =>
      requestJson("/api/v1/electricity/measurements", {
        fetchImpl: async () => makeJsonResponse({ detail: "Internal error" }, 500),
      }),
    (error) => {
      assert.equal(error.status, 500);
      assert.equal(error.isServiceUnavailable, false);
      assert.equal(error.isNetworkError, false);
      return true;
    },
  );

  await assert.rejects(
    () =>
      requestJson("/api/v1/electricity/measurements", {
        fetchImpl: async () => {
          throw new TypeError("Failed to fetch");
        },
      }),
    (error) => {
      assert.equal(error.status, 0);
      assert.equal(error.isNetworkError, true);
      assert.equal(error.isServiceUnavailable, false);
      return true;
    },
  );
});

test("formatTrendTimestamp formats Today, Week, and Month labels in Asia/Kolkata", () => {
  const sampleUtc = "2026-12-14T08:30:00Z"; // 14 Dec 2026, 14:00 IST

  assert.equal(formatTrendTimestamp(sampleUtc, "Today"), "14:00");
  assert.equal(formatTrendTimestamp(sampleUtc, "Week"), "14 Dec, 14:00");
  assert.equal(formatTrendTimestamp(sampleUtc, "Month"), "14 Dec");
  assert.equal(formatTrendTimestamp("invalid-date", "Week"), "—");
  assert.equal(formatTimestamp(sampleUtc), "14 Dec 2026, 14:00 IST");
});
