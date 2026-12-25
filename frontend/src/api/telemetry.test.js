import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, buildApiUrl } from "./client.js";
import {
  APPROVED_PLANT_2011_PARAMETER_CODES,
  APPROVED_PLANT_2011_PARAMETERS,
  buildHistoricalWindowFromLatest,
  fetchLatestTelemetryReading,
  fetchMultiMeterTelemetrySeries,
  fetchPlantMeters,
  fetchTelemetryTimeSeries,
  PLANT_2011_HISTORICAL_WINDOW,
  summarizeTelemetrySeries,
} from "./telemetry.js";
import {
  createPlantMetersController,
  createPlantTelemetryController,
} from "../hooks/usePlantTelemetry.js";

function makeJsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return body === null ? "" : JSON.stringify(body);
    },
  };
}

function makeSamplePoint(overrides = {}) {
  return {
    sample_id: 1,
    meter_parameter_id: 11,
    plant_id: "2011",
    plant_name: "Plant 2011",
    meter_id: "16",
    meter_name: "WBL_1_Coil_Feed_Line",
    parameter_code: "active_power",
    parameter_display_name: "Active Power Demand",
    value: "12.50000000",
    unit_code: "kW",
    unit_symbol: "kW",
    timestamp_utc: "2026-12-20T08:00:00Z",
    quality_status: "valid",
    resolution_status: "canonical_selected",
    is_conflicted: false,
    is_usable_for_official_kpi: true,
    source_id: "SRC-PLANT2011-INFLUX-HIST",
    last_job_id: 1,
    ...overrides,
  };
}

test("buildApiUrl serializes array query parameters as repeated keys while skipping null/blank items", () => {
  const numericUrl = buildApiUrl(
    "/api/v1/telemetry/plants/2011/parameters/active_power/series",
    {
      meter_ids: [2, 4],
      limit: 1000,
    },
  );
  assert.equal(
    numericUrl,
    "/api/v1/telemetry/plants/2011/parameters/active_power/series?meter_ids=2&meter_ids=4&limit=1000",
  );

  const filteredArrayUrl = buildApiUrl("/api/v1/test", {
    meter_ids: ["16", null, "", undefined, "A/B"],
    empty_list: [],
    start_time_utc: "2026-12-20T07:08:26Z",
  });
  const parsed = new URL(filteredArrayUrl, "http://localhost");
  assert.deepEqual(parsed.searchParams.getAll("meter_ids"), ["16", "A/B"]);
  assert.equal(parsed.searchParams.has("empty_list"), false);
  assert.equal(parsed.searchParams.get("start_time_utc"), "2026-12-20T07:08:26Z");
});

test("buildApiUrl preserves existing scalar query parameter behavior and encoding", () => {
  const url = buildApiUrl(
    "api/v1/meters",
    {
      plant_id: "2011",
      utility_type: "electricity",
      empty_str: "",
      missing: undefined,
      nil: null,
      is_active: true,
    },
    "http://localhost:8000/",
  );
  assert.equal(
    url,
    "http://localhost:8000/api/v1/meters?plant_id=2011&utility_type=electricity&is_active=true",
  );
});

test("fetchPlantMeters retrieves paginated Plant 2011 meters preserving exact backend IDs and names", async () => {
  const seenUrls = [];
  const result = await fetchPlantMeters({
    plantId: "2011",
    limit: 2,
    fetchImpl: async (url) => {
      seenUrls.push(url);
      if (url.includes("offset=0")) {
        return makeJsonResponse({
          items: [
            {
              meter_id: "14",
              meter_code: null,
              meter_name: "MMC_2_Panel+OSL_Shear_Panel",
              utility_type: "electricity",
              scope_type: "area",
              meter_role: null,
              plant_id: "2011",
              area_id: null,
              parent_meter_id: null,
              include_in_plant_total: false,
              is_active: true,
              created_at: "2026-12-23T00:00:00Z",
              updated_at: "2026-12-23T00:00:00Z",
            },
            {
              meter_id: "2",
              meter_code: null,
              meter_name: "Plant_SSC_1",
              utility_type: "electricity",
              scope_type: "area",
              meter_role: null,
              plant_id: "2011",
              area_id: null,
              parent_meter_id: null,
              include_in_plant_total: false,
              is_active: true,
              created_at: "2026-12-22T00:00:00Z",
              updated_at: "2026-12-22T00:00:00Z",
            },
          ],
          total: 3,
          limit: 2,
          offset: 0,
          has_more: true,
        });
      }
      return makeJsonResponse({
        items: [
          {
            meter_id: "10",
            meter_code: null,
            meter_name: "Lighiting_Panel",
            utility_type: "electricity",
            scope_type: "area",
            meter_role: null,
            plant_id: "2011",
            area_id: null,
            parent_meter_id: null,
            include_in_plant_total: false,
            is_active: true,
            created_at: "2026-12-23T00:00:00Z",
            updated_at: "2026-12-23T00:00:00Z",
          },
        ],
        total: 3,
        limit: 2,
        offset: 2,
        has_more: false,
      });
    },
  });

  assert.equal(seenUrls.length, 2);
  assert.equal(
    seenUrls[0],
    "/api/v1/meters?plant_id=2011&utility_type=electricity&is_active=true&limit=2&offset=0",
  );
  assert.equal(result.total, 3);
  assert.deepEqual(
    result.items.map((m) => [m.meterId, m.meterName]),
    [
      ["2", "Plant_SSC_1"],
      ["10", "Lighiting_Panel"],
      ["14", "MMC_2_Panel+OSL_Shear_Panel"],
    ],
  );
});

test("fetchLatestTelemetryReading preserves negative values and supports allowNotFound=true", async () => {
  let seenUrl = "";
  const latest = await fetchLatestTelemetryReading({
    plantId: "2011",
    meterId: "16",
    parameterCode: "active_power",
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse(
        makeSamplePoint({
          value: "-0.03290000",
          timestamp_utc: "2026-12-20T15:00:00Z",
        }),
      );
    },
  });

  assert.equal(
    seenUrl,
    "/api/v1/telemetry/plants/2011/meters/16/parameters/active_power/latest",
  );
  assert.equal(latest.value, -0.0329);
  assert.equal(latest.isUsableForOfficialKpi, true);

  const missing = await fetchLatestTelemetryReading({
    plantId: "2011",
    meterId: "16",
    parameterCode: "active_power",
    allowNotFound: true,
    fetchImpl: async () =>
      makeJsonResponse({ detail: "No eligible telemetry reading found." }, 404),
  });
  assert.equal(missing, null);
});

test("fetchTelemetryTimeSeries parses chronological series, negative readings, and window validation", async () => {
  let seenUrl = "";
  const series = await fetchTelemetryTimeSeries({
    plantId: "2011",
    meterId: "16",
    parameterCode: "active_power",
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
    limit: 500,
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        meter_id: "16",
        meter_name: "WBL_1_Coil_Feed_Line",
        parameter_code: "active_power",
        parameter_display_name: "Active Power Demand",
        unit_code: "kW",
        unit_symbol: "kW",
        start_time_utc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
        end_time_utc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
        limit: 500,
        returned_count: 2,
        has_more: false,
        points: [
          makeSamplePoint({ value: "-0.03290000", timestamp_utc: "2026-12-20T15:00:00Z" }),
          makeSamplePoint({ value: "7.41030000", timestamp_utc: "2026-12-21T07:08:26Z" }),
        ],
      });
    },
  });

  const parsed = new URL(seenUrl, "http://localhost");
  assert.equal(
    parsed.pathname,
    "/api/v1/telemetry/plants/2011/meters/16/parameters/active_power/series",
  );
  assert.equal(parsed.searchParams.get("start_time_utc"), "2026-12-20T07:08:26Z");
  assert.equal(parsed.searchParams.get("end_time_utc"), "2026-12-21T07:08:27Z");
  assert.equal(parsed.searchParams.get("limit"), "500");

  assert.equal(series.points.length, 2);
  assert.equal(series.summary.latestValue, 7.4103);
  assert.equal(series.summary.minimum, -0.0329);
  assert.equal(series.summary.maximum, 7.4103);
  assert.ok(Math.abs(series.summary.average - 3.6887) < 1e-6);

  await assert.rejects(
    () =>
      fetchTelemetryTimeSeries({
        plantId: "2011",
        meterId: "16",
        parameterCode: "active_power",
        startTimeUtc: "2026-12-21T08:00:00Z",
        endTimeUtc: "2026-12-20T08:00:00Z",
      }),
    /startTimeUtc must precede endTimeUtc/,
  );
});

test("fetchMultiMeterTelemetrySeries sends repeated meter_ids parameters cleanly", async () => {
  let seenUrl = "";
  const multi = await fetchMultiMeterTelemetrySeries({
    plantId: "2011",
    parameterCode: "active_power",
    meterIds: ["2", "16", "2"],
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
    limit: 2000,
    fetchImpl: async (url) => {
      seenUrl = url;
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        parameter_code: "active_power",
        parameter_display_name: "Active Power Demand",
        start_time_utc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
        end_time_utc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
        limit: 2000,
        total_returned: 2,
        has_more: false,
        meters: [
          {
            meter_id: "2",
            meter_name: "Plant_SSC_1",
            meter_parameter_id: 1,
            unit_code: "kW",
            unit_symbol: "kW",
            returned_count: 1,
            points: [makeSamplePoint({ meter_id: "2", meter_name: "Plant_SSC_1", value: "95.1" })],
          },
          {
            meter_id: "16",
            meter_name: "WBL_1_Coil_Feed_Line",
            meter_parameter_id: 11,
            unit_code: "kW",
            unit_symbol: "kW",
            returned_count: 1,
            points: [makeSamplePoint({ meter_id: "16", value: "-0.0329" })],
          },
        ],
      });
    },
  });

  const parsed = new URL(seenUrl, "http://localhost");
  assert.equal(
    parsed.pathname,
    "/api/v1/telemetry/plants/2011/parameters/active_power/series",
  );
  assert.deepEqual(parsed.searchParams.getAll("meter_ids"), ["2", "16"]);
  assert.equal(multi.totalReturned, 2);
  assert.equal(multi.meters[1].summary.minimum, -0.0329);
});

test("summarizeTelemetrySeries returns null stats on empty input without substituting zero", () => {
  const emptySummary = summarizeTelemetrySeries([]);
  assert.deepEqual(emptySummary, {
    latestPoint: null,
    latestValue: null,
    average: null,
    minimum: null,
    maximum: null,
    validCount: 0,
  });
});

test("createPlantMetersController handles loading, success, empty, and API error states", async () => {
  const states = [];
  const controller = createPlantMetersController({
    loadMeters: async ({ plantId }) => ({
      plantId,
      items: [],
      total: 0,
      hasMore: false,
    }),
    onStateChange: (next) => states.push(next),
  });

  await controller.run({ plantId: "2011" });
  assert.deepEqual(
    states.map((s) => s.status),
    ["loading", "empty"],
  );

  const errorStates = [];
  const errController = createPlantMetersController({
    loadMeters: async () => {
      throw new ApiError("Database unavailable", {
        status: 503,
        isServiceUnavailable: true,
      });
    },
    onStateChange: (next) => errorStates.push(next),
  });
  await errController.run({ plantId: "2011" });
  assert.deepEqual(
    errorStates.map((s) => s.status),
    ["loading", "error"],
  );
  assert.equal(errorStates[1].error.status, 503);
});

test("createPlantTelemetryController supports historical window defaults, empty state, error state, and stale request cancellation", async () => {
  const states = [];
  const telemetryController = createPlantTelemetryController({
    loadSingleSeries: async ({ parameterCode, startTimeUtc, endTimeUtc }) => ({
      parameterCode,
      startTimeUtc,
      endTimeUtc,
      points:
        parameterCode === "active_power"
          ? [
              {
                ...makeSamplePoint({ value: "-0.0329" }),
                timestampMs: Date.parse("2026-12-20T08:00:00Z"),
                isUsableForOfficialKpi: true,
                value: -0.0329,
              },
            ]
          : [],
    }),
    onStateChange: (next) => states.push(next),
  });

  // Historical default window (does not assume today's system date)
  await telemetryController.run({
    plantId: "2011",
    meterIds: "16",
    parameterCodes: APPROVED_PLANT_2011_PARAMETER_CODES,
  });

  assert.deepEqual(
    states.map((s) => s.status),
    ["loading", "success"],
  );
  assert.deepEqual(states[1].data.window, {
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
    origin: "historical_default",
  });
  assert.equal(
    states[1].data.seriesByParameter.active_power.points[0].value,
    -0.0329,
  );

  // resolveWindowFromLatest anchors window when /latest succeeds
  const anchoredStates = [];
  const anchoredController = createPlantTelemetryController({
    loadLatestReading: async () => ({
      timestampUtc: "2026-12-21T07:08:26Z",
    }),
    loadSingleSeries: async ({ parameterCode, startTimeUtc, endTimeUtc }) => ({
      parameterCode,
      startTimeUtc,
      endTimeUtc,
      points: [],
    }),
    onStateChange: (next) => anchoredStates.push(next),
  });

  await anchoredController.run({
    plantId: "2011",
    meterIds: "2",
    parameterCodes: ["active_power"],
    resolveWindowFromLatest: true,
  });
  assert.deepEqual(
    anchoredStates.map((s) => s.status),
    ["loading", "empty"],
  );
  assert.equal(anchoredStates[1].data.window.origin, "latest_anchored_24h");
  assert.deepEqual(
    buildHistoricalWindowFromLatest("2026-12-21T07:08:26Z", 24),
    {
      startTimeUtc: "2026-12-20T07:08:26.000Z",
      endTimeUtc: "2026-12-21T07:08:27.000Z",
    },
  );

  // Stale response protection: earlier slow request is aborted & ignored when a newer request starts
  let releaseFirst;
  let abortedFirst = false;
  const raceStates = [];
  const raceController = createPlantTelemetryController({
    loadSingleSeries: async ({ meterId, parameterCode, signal }) => {
      if (meterId === "2") {
        signal.addEventListener("abort", () => {
          abortedFirst = true;
        });
        await new Promise((resolve) => {
          releaseFirst = resolve;
        });
      }
      return {
        meterId,
        parameterCode,
        points: [
          {
            meterId,
            value: Number(meterId) * 10,
            timestampMs: Date.parse("2026-12-20T08:00:00Z"),
            isUsableForOfficialKpi: true,
          },
        ],
      };
    },
    onStateChange: (next) => raceStates.push(next),
  });

  const p1 = raceController.run({
    plantId: "2011",
    meterIds: "2",
    parameterCodes: ["active_power"],
  });
  const p2 = raceController.run({
    plantId: "2011",
    meterIds: "98",
    parameterCodes: ["active_power"],
  });
  await p2;
  releaseFirst();
  await p1;

  assert.equal(abortedFirst, true);
  assert.equal(raceStates[raceStates.length - 1].status, "success");
  assert.deepEqual(raceStates[raceStates.length - 1].data.meterIds, ["98"]);

  // Idle guard: unselected meters do not trigger network requests
  let fetchedWhenIdle = false;
  const idleStates = [];
  const idleController = createPlantTelemetryController({
    loadSingleSeries: async () => {
      fetchedWhenIdle = true;
      return { points: [] };
    },
    onStateChange: (next) => idleStates.push(next),
  });
  await idleController.run({
    plantId: "2011",
    meterIds: [],
    parameterCodes: ["active_power"],
  });
  assert.equal(fetchedWhenIdle, false);
  assert.equal(idleStates[0].status, "idle");
});

test("Stage 5 current, voltage_p2n, and voltage_p2p metadata and Meter 22 empty/404 exclusion work distinctly", async () => {
  assert.deepEqual(APPROVED_PLANT_2011_PARAMETER_CODES, [
    "active_power",
    "reactive_power",
    "apparent_power",
    "power_factor",
    "frequency",
    "current",
    "voltage_p2n",
    "voltage_p2p",
  ]);

  const byCode = Object.fromEntries(
    APPROVED_PLANT_2011_PARAMETERS.map((item) => [item.parameterCode, item]),
  );
  assert.deepEqual(byCode.current, {
    parameterCode: "current",
    label: "Current",
    unitCode: "A",
    unitSymbol: "A",
  });
  assert.deepEqual(byCode.voltage_p2n, {
    parameterCode: "voltage_p2n",
    label: "Phase-to-Neutral Voltage",
    unitCode: "V",
    unitSymbol: "V",
  });
  assert.deepEqual(byCode.voltage_p2p, {
    parameterCode: "voltage_p2p",
    label: "Phase-to-Phase Voltage",
    unitCode: "V",
    unitSymbol: "V",
  });

  const seenUrls = [];
  const customFetch = async (url) => {
    seenUrls.push(String(url));
    if (String(url).includes("/meters/22/parameters/voltage_p2n/latest")) {
      return makeJsonResponse({ detail: "No usable sample found" }, 404);
    }
    if (String(url).includes("/parameters/voltage_p2n/series")) {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        parameter_code: "voltage_p2n",
        parameter_name: "Phase-to-Neutral Voltage",
        unit_code: "V",
        unit_symbol: "V",
        start_time_utc: "2026-12-20T07:08:26Z",
        end_time_utc: "2026-12-21T07:08:27Z",
        limit_per_meter: 500,
        meter_count: 2,
        meters: [
          {
            meter_id: "2",
            meter_name: "Plant_SSC_1",
            meter_parameter_id: 201,
            unit_code: "V",
            unit_symbol: "V",
            point_count: 1,
            has_more: false,
            points: [
              makeSamplePoint({
                meter_id: "2",
                meter_name: "Plant_SSC_1",
                parameter_code: "voltage_p2n",
                parameter_display_name: "Phase-to-Neutral Voltage",
                unit_code: "V",
                unit_symbol: "V",
                value: "238.45",
              }),
            ],
          },
          {
            meter_id: "22",
            meter_name: "Shade_Light",
            meter_parameter_id: 202,
            unit_code: "V",
            unit_symbol: "V",
            point_count: 0,
            has_more: false,
            points: [],
          },
        ],
      });
    }
    return makeJsonResponse({
      plant_id: "2011",
      plant_name: "Plant 2011",
      meter_id: "2",
      meter_name: "Plant_SSC_1",
      meter_parameter_id: 101,
      parameter_code: "current",
      parameter_display_name: "Current",
      unit_code: "A",
      unit_symbol: "A",
      start_time_utc: "2026-12-20T07:08:26Z",
      end_time_utc: "2026-12-21T07:08:27Z",
      limit: 500,
      point_count: 1,
      has_more: false,
      points: [
        makeSamplePoint({
          meter_id: "2",
          meter_name: "Plant_SSC_1",
          parameter_code: "current",
          parameter_display_name: "Current",
          unit_code: "A",
          unit_symbol: "A",
          value: "128.4",
        }),
      ],
    });
  };

  const m22Latest = await fetchLatestTelemetryReading({
    plantId: "2011",
    meterId: "22",
    parameterCode: "voltage_p2n",
    allowNotFound: true,
    fetchImpl: customFetch,
  });
  assert.equal(m22Latest, null);

  const currentSeries = await fetchTelemetryTimeSeries({
    plantId: "2011",
    meterId: "2",
    parameterCode: "current",
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
    fetchImpl: customFetch,
  });
  assert.equal(currentSeries.parameterCode, "current");
  assert.equal(currentSeries.unitSymbol, "A");
  assert.equal(currentSeries.points[0].value, 128.4);

  const multiVoltage = await fetchMultiMeterTelemetrySeries({
    plantId: "2011",
    meterIds: ["2", "22"],
    parameterCode: "voltage_p2n",
    startTimeUtc: PLANT_2011_HISTORICAL_WINDOW.startTimeUtc,
    endTimeUtc: PLANT_2011_HISTORICAL_WINDOW.endTimeUtc,
    fetchImpl: customFetch,
  });
  assert.equal(multiVoltage.parameterCode, "voltage_p2n");
  assert.equal(multiVoltage.meters[0].unitSymbol, "V");
  assert.equal(multiVoltage.meters[0].points[0].value, 238.45);
  assert.deepEqual(multiVoltage.meters[1].points, []);
  assert.match(seenUrls[0], /\/meters\/22\/parameters\/voltage_p2n\/latest/);
  assert.match(seenUrls[1], /\/meters\/2\/parameters\/current\/series/);
  assert.match(seenUrls[2], /meter_ids=2&meter_ids=22/);
});
