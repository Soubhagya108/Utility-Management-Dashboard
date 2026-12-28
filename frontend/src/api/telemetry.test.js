import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, buildApiUrl } from "./client.js";
import {
  APPROVED_PLANT_2011_PARAMETER_CODES,
  APPROVED_PLANT_2011_PARAMETERS,
  buildHistoricalWindowFromLatest,
  CUMULATIVE_ENERGY_PARAMETER_CODE,
  DEFAULT_CUMULATIVE_LEDGER_LIMIT,
  fetchCumulativeIntervals,
  fetchLatestTelemetryReading,
  fetchMeterPeriodConsumption,
  fetchMultiMeterPeriodConsumption,
  fetchMultiMeterTelemetrySeries,
  fetchPlantMeters,
  fetchTelemetryTimeSeries,
  PLANT_2011_CUMULATIVE_ARCHIVE_SPAN,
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

test("fetchMeterPeriodConsumption and fetchMultiMeterPeriodConsumption preserve E1/E2 semantics, null vs 0, and SLD blocks", async () => {
  const seenUrls = [];
  const fakeFetch = async (url) => {
    seenUrls.push(String(url));
    if (String(url).includes("/meters/2/parameters/energy_consumption/consumption")) {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        timezone: "Asia/Kolkata",
        parameter_code: "energy_consumption",
        parameter_display_name: "Energy Consumption",
        unit_code: "kWh",
        unit_symbol: "kWh",
        meter_id: "2",
        meter_name: "Plant_SSC_1",
        meter_parameter_id: 249,
        period_type: "custom",
        boundary_mode: "strict",
        period_anchor_source: "custom_utc_bounds",
        reference_date_local: null,
        requested_start_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
        requested_end_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
        requested_start_local: "2026-12-20T13:30:00+05:30",
        requested_end_local: "2026-12-21T12:38:26+05:30",
        expected_seconds: 83306,
        status: "complete",
        consumption_kwh: "0.00000000",
        actual_start_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
        actual_end_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
        covered_seconds: 83306,
        coverage_ratio: "1.0000",
        cadence_status: "unconfigured",
        is_continuous_verified: false,
        has_gap_intervals: true,
        gap_interval_count: 1,
        gap_seconds_total: 18000,
        quality_warnings: [
          "EXPECTED_INTERVAL_UNCONFIGURED",
          "PERIOD_CONTAINS_COMMUNICATION_GAPS",
        ],
        diagnostic_code: "PERIOD_CONTAINS_COMMUNICATION_GAPS",
        reason: "Unobserved outage gap inside period.",
      });
    }
    return makeJsonResponse({
      plant_id: "2011",
      plant_name: "Plant 2011",
      timezone: "Asia/Kolkata",
      parameter_code: "energy_consumption",
      parameter_display_name: "Energy Consumption",
      period_type: "yesterday",
      boundary_mode: "observed_span",
      period_anchor_source: "explicit_reference_date",
      reference_date_local: "2026-12-21",
      requested_start_utc: "2026-12-19T18:30:00Z",
      requested_end_utc: "2026-12-20T18:30:00Z",
      requested_start_local: "2026-12-20T00:00:00+05:30",
      requested_end_local: "2026-12-21T00:00:00+05:30",
      expected_seconds: 86400,
      requested_meter_ids: ["2", "22"],
      plant_total_kwh: null,
      plant_total_status: "blocked_pending_sld",
      plant_total_reason: "Blocked pending SLD topology.",
      selected_meters_total_kwh: null,
      selected_meters_total_status: "unavailable",
      selected_meters_is_continuous_verified: false,
      selected_meters_has_gap_intervals: false,
      selected_meters_hierarchy_verified: false,
      selected_meters_quality_warnings: ["UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION"],
      selected_meters_total_note: "Arithmetic sum without SLD deduplication.",
      requested_meter_count: 2,
      complete_count: 0,
      partial_count: 1,
      unavailable_count: 1,
      meters: [
        {
          meter_id: "2",
          meter_name: "Plant_SSC_1",
          status: "partial",
          consumption_kwh: "932.00000000",
          coverage_ratio: "0.4167",
          is_continuous_verified: false,
          diagnostic_code: "OBSERVED_SPAN_PARTIAL",
          reason: "Partial coverage.",
        },
        {
          meter_id: "22",
          meter_name: "Shade_Light",
          status: "unavailable",
          consumption_kwh: null,
          coverage_ratio: "0.0000",
          is_continuous_verified: false,
          diagnostic_code: "METER_PARAMETER_NOT_CONFIGURED",
          reason: "Not configured.",
        },
      ],
    });
  };

  assert.equal(APPROVED_PLANT_2011_PARAMETER_CODES.includes(CUMULATIVE_ENERGY_PARAMETER_CODE), false);

  const single = await fetchMeterPeriodConsumption({
    plantId: "2011",
    meterId: "2",
    periodType: "custom",
    startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
    endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
    fetchImpl: fakeFetch,
  });
  assert.equal(single.consumptionValue, 0);
  assert.equal(single.consumptionKwh, 0);
  assert.equal(single.status, "complete");
  assert.equal(single.isContinuousVerified, false);
  assert.equal(single.hasGapIntervals, true);

  const multi = await fetchMultiMeterPeriodConsumption({
    plantId: "2011",
    meterIds: ["2", "22", "2"],
    periodType: "yesterday",
    boundaryMode: "observed_span",
    referenceDateLocal: "2026-12-21",
    fetchImpl: fakeFetch,
  });
  assert.equal(multi.plantTotalValue, null);
  assert.equal(multi.plantTotalKwh, null);
  assert.equal(multi.plantTotalStatus, "blocked_pending_sld");
  assert.equal(multi.selectedMetersTotalValue, null);
  assert.equal(multi.selectedMetersTotalKwh, null);
  assert.equal(multi.selectedMetersTotalStatus, "unavailable");
  assert.equal(multi.meters[0].consumptionValue, 932);
  assert.equal(multi.meters[0].consumptionKwh, 932);
  assert.equal(multi.meters[1].consumptionValue, null);
  assert.equal(multi.meters[1].consumptionKwh, null);
  assert.match(seenUrls[1], /meter_ids=2&meter_ids=22/);
  assert.match(seenUrls[1], /reference_date_local=2026-12-21/);

  await assert.rejects(
    () =>
      fetchMultiMeterPeriodConsumption({
        plantId: "2011",
        meterIds: [],
        periodType: "yesterday",
        referenceDateLocal: "2026-12-21",
        fetchImpl: fakeFetch,
      }),
    /at least one meter ID/i,
  );
});

test("fetchCumulativeIntervals enforces default 100-row cursor pagination, statuses, and 422 validation errors", async () => {
  const seenUrls = [];
  const fakeFetch = async (url) => {
    seenUrls.push(String(url));
    if (String(url).includes("standard_intervals_only=true")) {
      return makeJsonResponse(
        {
          detail:
            "EXPECTED_INTERVAL_UNCONFIGURED: standard_intervals_only=true is unsupported.",
        },
        422,
      );
    }
    return makeJsonResponse({
      plant_id: "2011",
      plant_name: "Plant 2011",
      timezone: "Asia/Kolkata",
      meter_id: "24",
      meter_name: "MBL",
      meter_parameter_id: 266,
      parameter_code: "energy_consumption",
      parameter_display_name: "Energy Consumption",
      unit_code: "kWh",
      unit_symbol: "kWh",
      start_time_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
      end_time_utc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.ledgerEndTimeUtc,
      expected_interval_seconds: null,
      cadence_status: "unconfigured",
      standard_interval_filtering_supported: false,
      observed_durations_seconds: [506, 3600, 36000],
      standard_intervals_only: false,
      calculation_statuses: ["computed", "gap_computed"],
      pagination_mode: "keyset_cursor",
      limit: DEFAULT_CUMULATIVE_LEDGER_LIMIT,
      returned_count: 1,
      has_more: true,
      next_cursor: "cur-page-2",
      quality_warnings: ["EXPECTED_INTERVAL_UNCONFIGURED"],
      peak_standard_interval_delta: null,
      peak_standard_interval_end_utc: null,
      intervals: [
        {
          interval_id: 501,
          meter_id: "24",
          meter_parameter_id: 266,
          parameter_code: "energy_consumption",
          interval_start_utc: "2026-12-21T07:00:00Z",
          interval_end_utc: "2026-12-21T07:08:26Z",
          duration_seconds: 506,
          previous_value: "100.00000000",
          current_value: "104.00000000",
          consumption_delta: "4.00000000",
          unit_code: "kWh",
          unit_symbol: "kWh",
          calculation_status: "computed",
          interval_classification: "duration_unverified",
          diagnostic_code: "NORMAL_INCREMENT",
          diagnostic_flags: ["NON_UNIFORM_INTERVAL_DURATION"],
          reset_applied: false,
          rollover_applied: false,
          is_usable_for_period_total: true,
          is_usable_for_rate_kpi: false,
          previous_sample_id: 5599,
          current_sample_id: 5600,
          previous_observation_id: 5599,
          current_observation_id: 5600,
          ingestion_job_id: 5,
          reason: "Computed 506s slice.",
        },
      ],
    });
  };

  const page = await fetchCumulativeIntervals({
    plantId: "2011",
    meterId: "24",
    startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
    endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.ledgerEndTimeUtc,
    calculationStatuses: ["computed", "gap_computed"],
    cursor: "cur-page-1",
    fetchImpl: fakeFetch,
  });

  assert.equal(page.limit, 100);
  assert.equal(page.hasMore, true);
  assert.equal(page.nextCursor, "cur-page-2");
  assert.equal(page.standardIntervalFilteringSupported, false);
  assert.equal(page.peakStandardIntervalDelta, null);
  assert.equal(page.intervals[0].durationSeconds, 506);
  assert.equal(page.intervals[0].consumptionDelta, 4);
  assert.equal(page.intervals[0].ingestionJobId, 5);
  assert.match(seenUrls[0], /limit=100/);
  assert.match(seenUrls[0], /cursor=cur-page-1/);
  assert.match(seenUrls[0], /calculation_statuses=computed&calculation_statuses=gap_computed/);

  await assert.rejects(
    () =>
      fetchCumulativeIntervals({
        plantId: "2011",
        meterId: "24",
        startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
        endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.ledgerEndTimeUtc,
        standardIntervalsOnly: true,
        fetchImpl: fakeFetch,
      }),
    (err) => err.status === 422 && err.isValidationError === true,
  );
});

test("W1B: single & multi-meter period consumption prefers generic value/units and preserves legacy Electricity fallback", async () => {
  let scenario = "water_single";
  const fakeFetch = async () => {
    if (scenario === "water_single") {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        timezone: "Asia/Kolkata",
        parameter_code: "total_volume",
        parameter_display_name: "Total Water Volume",
        unit_code: "KL",
        unit_symbol: "KL",
        meter_id: "W1",
        meter_name: "Fresh_Intake",
        meter_parameter_id: 301,
        period_type: "yesterday",
        boundary_mode: "strict",
        period_anchor_source: "explicit_reference_date",
        reference_date_local: "2026-12-21",
        requested_start_utc: "2026-12-19T18:30:00Z",
        requested_end_utc: "2026-12-20T18:30:00Z",
        requested_start_local: "2026-12-20T00:00:00+05:30",
        requested_end_local: "2026-12-21T00:00:00+05:30",
        expected_seconds: 86400,
        status: "complete",
        consumption_value: "85.50000000",
        consumption_kwh: null,
        coverage_ratio: "1.0000",
        cadence_status: "configured",
        is_continuous_verified: true,
        has_gap_intervals: false,
        diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
        reason: "Verified KL total.",
      });
    }
    if (scenario === "legacy_elec_single") {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        timezone: "Asia/Kolkata",
        parameter_code: "energy_consumption",
        parameter_display_name: "Energy Consumption",
        unit_code: "kWh",
        unit_symbol: "kWh",
        meter_id: "2",
        meter_name: "Plant_SSC_1",
        meter_parameter_id: 249,
        period_type: "custom",
        boundary_mode: "strict",
        period_anchor_source: "custom_utc_bounds",
        status: "complete",
        consumption_kwh: "125.00000000",
        diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
        reason: "Legacy payload without consumption_value.",
      });
    }
    if (scenario === "water_multi_partial") {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        timezone: "Asia/Kolkata",
        parameter_code: "total_volume",
        parameter_display_name: "Total Water Volume",
        unit_code: "KL",
        unit_symbol: "KL",
        period_type: "yesterday",
        boundary_mode: "observed_span",
        period_anchor_source: "explicit_reference_date",
        requested_meter_ids: ["W1", "W2"],
        plant_total_value: null,
        plant_total_kwh: null,
        plant_total_status: "blocked_pending_sld",
        plant_total_reason: "Pending SLD.",
        selected_meters_total_value: "125.75000000",
        selected_meters_total_kwh: null,
        selected_meters_total_status: "partial",
        selected_meters_quality_warnings: [
          "UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION",
          "PARTIAL_PERIOD_COVERAGE",
        ],
        requested_meter_count: 2,
        complete_count: 1,
        partial_count: 1,
        unavailable_count: 0,
        meters: [
          {
            meter_id: "W1",
            meter_name: "Fresh_Intake",
            unit_code: "KL",
            unit_symbol: "KL",
            status: "complete",
            consumption_value: "85.50000000",
            consumption_kwh: null,
            diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
            reason: "Complete.",
          },
          {
            meter_id: "W2",
            meter_name: "Cooling_Makeup",
            unit_code: "KL",
            unit_symbol: "KL",
            status: "partial",
            consumption_value: "40.25000000",
            consumption_kwh: null,
            diagnostic_code: "OBSERVED_SPAN_PARTIAL",
            reason: "Partial.",
          },
        ],
      });
    }
    if (scenario === "legacy_elec_multi") {
      return makeJsonResponse({
        plant_id: "2011",
        plant_name: "Plant 2011",
        timezone: "Asia/Kolkata",
        parameter_code: "energy_consumption",
        parameter_display_name: "Energy Consumption",
        period_type: "custom",
        boundary_mode: "strict",
        requested_meter_ids: ["2", "3"],
        plant_total_kwh: null,
        plant_total_status: "blocked_pending_sld",
        selected_meters_total_kwh: "250.00000000",
        selected_meters_total_status: "complete",
        requested_meter_count: 2,
        complete_count: 2,
        partial_count: 0,
        unavailable_count: 0,
        meters: [
          {
            meter_id: "2",
            meter_name: "M2",
            unit_code: "kWh",
            unit_symbol: "kWh",
            status: "complete",
            consumption_kwh: "100.00000000",
            diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
            reason: "OK",
          },
          {
            meter_id: "3",
            meter_name: "M3",
            unit_code: "kWh",
            unit_symbol: "kWh",
            status: "complete",
            consumption_kwh: "150.00000000",
            diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
            reason: "OK",
          },
        ],
      });
    }
    return makeJsonResponse({
      plant_id: "2011",
      plant_name: "Plant 2011",
      timezone: "Asia/Kolkata",
      parameter_code: "total_volume",
      parameter_display_name: "Total Water Volume",
      unit_code: null,
      unit_symbol: null,
      period_type: "yesterday",
      boundary_mode: "strict",
      requested_meter_ids: ["W1", "W3"],
      plant_total_value: null,
      plant_total_kwh: null,
      plant_total_status: "blocked_pending_sld",
      selected_meters_total_value: "999.00000000",
      selected_meters_total_kwh: null,
      selected_meters_total_status: "unavailable",
      selected_meters_quality_warnings: [
        "UNVERIFIED_HIERARCHY_NO_SLD_DEDUPLICATION",
        "UNIT_MISMATCH_ACROSS_SELECTED_METERS",
      ],
      requested_meter_count: 2,
      complete_count: 2,
      partial_count: 0,
      unavailable_count: 0,
      meters: [
        {
          meter_id: "W1",
          meter_name: "Fresh_Intake",
          unit_code: "KL",
          unit_symbol: "KL",
          status: "complete",
          consumption_value: "85.50000000",
          consumption_kwh: null,
          diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
          reason: "OK",
        },
        {
          meter_id: "W3",
          meter_name: "Other_Liters",
          unit_code: "L",
          unit_symbol: "L",
          status: "complete",
          consumption_value: "12500.00000000",
          consumption_kwh: null,
          diagnostic_code: "PERIOD_CONSUMPTION_COMPLETE",
          reason: "OK",
        },
      ],
    });
  };

  const waterSingle = await fetchMeterPeriodConsumption({
    plantId: "2011",
    meterId: "W1",
    parameterCode: "total_volume",
    periodType: "yesterday",
    referenceDateLocal: "2026-12-21",
    fetchImpl: fakeFetch,
  });
  assert.equal(waterSingle.consumptionValue, 85.5);
  assert.equal(waterSingle.consumptionValueRaw, "85.50000000");
  assert.equal(waterSingle.consumptionKwh, null);
  assert.equal(waterSingle.unitCode, "KL");
  assert.equal(waterSingle.unitSymbol, "KL");

  scenario = "legacy_elec_single";
  const elecSingle = await fetchMeterPeriodConsumption({
    plantId: "2011",
    meterId: "2",
    periodType: "custom",
    startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
    endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
    fetchImpl: fakeFetch,
  });
  assert.equal(elecSingle.consumptionValue, 125);
  assert.equal(elecSingle.consumptionKwh, 125);
  assert.equal(elecSingle.unitCode, "kWh");

  scenario = "water_multi_partial";
  const waterMulti = await fetchMultiMeterPeriodConsumption({
    plantId: "2011",
    parameterCode: "total_volume",
    meterIds: ["W1", "W2"],
    periodType: "yesterday",
    boundaryMode: "observed_span",
    referenceDateLocal: "2026-12-21",
    fetchImpl: fakeFetch,
  });
  assert.equal(waterMulti.unitCode, "KL");
  assert.equal(waterMulti.unitSymbol, "KL");
  assert.equal(waterMulti.plantTotalValue, null);
  assert.equal(waterMulti.plantTotalKwh, null);
  assert.equal(waterMulti.selectedMetersTotalStatus, "partial");
  assert.equal(waterMulti.selectedMetersTotalValue, 125.75);
  assert.equal(waterMulti.selectedMetersTotalKwh, null);
  assert.equal(waterMulti.meters[0].consumptionValue, 85.5);
  assert.equal(waterMulti.meters[1].consumptionValue, 40.25);

  scenario = "legacy_elec_multi";
  const elecMulti = await fetchMultiMeterPeriodConsumption({
    plantId: "2011",
    meterIds: ["2", "3"],
    periodType: "custom",
    startTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.startTimeUtc,
    endTimeUtc: PLANT_2011_CUMULATIVE_ARCHIVE_SPAN.endTimeUtc,
    fetchImpl: fakeFetch,
  });
  assert.equal(elecMulti.unitCode, "kWh");
  assert.equal(elecMulti.unitSymbol, "kWh");
  assert.equal(elecMulti.selectedMetersTotalValue, 250);
  assert.equal(elecMulti.selectedMetersTotalKwh, 250);
  assert.equal(elecMulti.plantTotalValue, null);

  scenario = "water_mixed_units";
  const mixedMulti = await fetchMultiMeterPeriodConsumption({
    plantId: "2011",
    parameterCode: "total_volume",
    meterIds: ["W1", "W3"],
    periodType: "yesterday",
    referenceDateLocal: "2026-12-21",
    fetchImpl: fakeFetch,
  });
  assert.equal(mixedMulti.unitCode, null);
  assert.equal(mixedMulti.unitSymbol, null);
  assert.equal(mixedMulti.selectedMetersTotalStatus, "unavailable");
  assert.equal(mixedMulti.selectedMetersTotalValue, null);
  assert.equal(mixedMulti.selectedMetersTotalKwh, null);
});

test("W1B: createPlantTelemetryController blocks Water from inheriting Electricity parameters or archive window fallback", async () => {
  const waterCalls = [];
  const waterStates = [];
  const waterCtrl = createPlantTelemetryController({
    loadLatestReading: async () => null,
    loadSingleSeries: async (args) => {
      waterCalls.push(args);
      return { meterId: args.meterId, parameterCode: args.parameterCode, points: [] };
    },
    loadMultiSeries: async (args) => {
      waterCalls.push(args);
      return { parameterCode: args.parameterCode, totalReturned: 0, meters: [] };
    },
    onStateChange: (s) => waterStates.push(s),
  });

  // 1. Omitting parameterCodes for Water stays idle and never inherits APPROVED_PLANT_2011_PARAMETER_CODES
  await waterCtrl.run({
    plantId: "2011",
    utilityType: "water",
    meterIds: ["W1"],
  });
  assert.equal(waterStates.at(-1).status, "idle");
  assert.equal(waterCalls.length, 0);

  // 2. Providing Water parameter without explicit window (even with resolveWindowFromLatest returning null)
  // emits honest empty state without falling back to PLANT_2011_HISTORICAL_WINDOW
  await waterCtrl.run({
    plantId: "2011",
    utilityType: "water",
    meterIds: ["W1"],
    parameterCodes: ["water_flow_rate"],
    resolveWindowFromLatest: true,
  });
  assert.equal(waterStates.at(-1).status, "empty");
  assert.equal(waterCalls.length, 0);

  // 3. Disabling archive fallback explicitly on Electricity also emits honest empty when no bounds exist
  await waterCtrl.run({
    plantId: "2012",
    utilityType: "electricity",
    meterIds: ["M1"],
    parameterCodes: ["active_power"],
    allowElectricityArchiveFallback: false,
  });
  assert.equal(waterStates.at(-1).status, "empty");
  assert.equal(waterCalls.length, 0);

  // 4. Default Electricity call still preserves PLANT_2011_HISTORICAL_WINDOW archive fallback
  const elecCalls = [];
  const elecStates = [];
  const elecCtrl = createPlantTelemetryController({
    loadSingleSeries: async (args) => {
      elecCalls.push(args);
      return { meterId: args.meterId, parameterCode: args.parameterCode, points: [{ value: 10 }] };
    },
    onStateChange: (s) => elecStates.push(s),
  });
  await elecCtrl.run({
    plantId: "2011",
    meterIds: ["2"],
    parameterCodes: ["active_power"],
  });
  assert.equal(elecStates.at(-1).status, "success");
  assert.equal(elecCalls.length, 1);
  assert.equal(elecCalls[0].startTimeUtc, PLANT_2011_HISTORICAL_WINDOW.startTimeUtc);
  assert.equal(elecCalls[0].endTimeUtc, PLANT_2011_HISTORICAL_WINDOW.endTimeUtc);
});
