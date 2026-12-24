import { APPROVED_PLANT_2011_PARAMETER_CODES } from "../api/telemetry.js";

const AVAILABLE_PARAMETER_SET = new Set(APPROVED_PLANT_2011_PARAMETER_CODES);

/**
 * Session-scoped catalog of the 10 electrical trend parameters for the quick selector.
 * Only validated telemetry parameters from the backend pilot are enabled; unintegrated
 * parameters stay explicitly disabled without fabricated or mock readings.
 */
export const ELECTRICITY_GRAPH_PARAMETERS = Object.freeze([
  {
    key: "current",
    label: "Current",
    unit: "A",
    isAvailable: AVAILABLE_PARAMETER_SET.has("current"),
    unavailableReason: "Pending Wave 2 validation",
  },
  {
    key: "voltage_p2p",
    label: "Phase-to-Phase Voltage",
    unit: "V",
    isAvailable: AVAILABLE_PARAMETER_SET.has("voltage_p2p"),
    unavailableReason: "Pending Wave 2 validation",
  },
  {
    key: "voltage_p2n",
    label: "Phase-to-Neutral Voltage",
    unit: "V",
    isAvailable: AVAILABLE_PARAMETER_SET.has("voltage_p2n"),
    unavailableReason: "Pending Wave 2 validation",
  },
  {
    key: "active_power",
    label: "Active Power",
    unit: "kW",
    isAvailable: AVAILABLE_PARAMETER_SET.has("active_power"),
    unavailableReason: null,
  },
  {
    key: "reactive_power",
    label: "Reactive Power",
    unit: "kVAr",
    isAvailable: AVAILABLE_PARAMETER_SET.has("reactive_power"),
    unavailableReason: null,
  },
  {
    key: "apparent_power",
    label: "Apparent Power",
    unit: "kVA",
    isAvailable: AVAILABLE_PARAMETER_SET.has("apparent_power"),
    unavailableReason: null,
  },
  {
    key: "mdi",
    label: "Maximum Demand Indicator",
    unit: "unitless",
    isAvailable: AVAILABLE_PARAMETER_SET.has("mdi"),
    unavailableReason: "Pending engineering validation",
  },
  {
    key: "frequency",
    label: "Frequency",
    unit: "Hz",
    isAvailable: AVAILABLE_PARAMETER_SET.has("frequency"),
    unavailableReason: null,
  },
  {
    key: "power_factor",
    label: "Power Factor",
    unit: "ratio",
    isAvailable: AVAILABLE_PARAMETER_SET.has("power_factor"),
    unavailableReason: null,
  },
  {
    key: "peak_hour_consumption",
    label: "Peak Hour Consumption",
    unit: "kWh",
    isAvailable: AVAILABLE_PARAMETER_SET.has("peak_hour_consumption"),
    unavailableReason: "Pending engineering validation",
  },
]);

export const AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS = Object.freeze(
  ELECTRICITY_GRAPH_PARAMETERS.filter((param) => param.isAvailable),
);

const PARAMETER_META_BY_KEY = Object.fromEntries(
  ELECTRICITY_GRAPH_PARAMETERS.map((param) => [param.key, param]),
);

export function createDefaultGraphSettings() {
  return Object.fromEntries(
    ELECTRICITY_GRAPH_PARAMETERS.map((param) => [
      param.key,
      {
        visible: param.isAvailable,
        thresholdEnabled: false,
        lowInput: "",
        highInput: "",
      },
    ]),
  );
}

export function cloneGraphSettings(settings) {
  const source = settings ?? createDefaultGraphSettings();
  return Object.fromEntries(
    ELECTRICITY_GRAPH_PARAMETERS.map((param) => {
      const existing = source[param.key];
      return [
        param.key,
        {
          visible: param.isAvailable ? Boolean(existing?.visible) : false,
          thresholdEnabled: param.isAvailable
            ? Boolean(existing?.thresholdEnabled)
            : false,
          lowInput:
            typeof existing?.lowInput === "string" ? existing.lowInput : "",
          highInput:
            typeof existing?.highInput === "string" ? existing.highInput : "",
        },
      ];
    }),
  );
}

export function toggleParameterVisibility(settings, key, nextVisible) {
  const meta = PARAMETER_META_BY_KEY[key];
  if (!meta || !meta.isAvailable) {
    return settings;
  }
  const current = settings[key] ?? {
    visible: false,
    thresholdEnabled: false,
    lowInput: "",
    highInput: "",
  };
  return {
    ...settings,
    [key]: {
      ...current,
      visible:
        typeof nextVisible === "boolean" ? nextVisible : !current.visible,
    },
  };
}

export function toggleAllAvailableGraphs(settings, enableAll) {
  const next = cloneGraphSettings(settings);
  for (const param of AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS) {
    next[param.key] = {
      ...next[param.key],
      visible: Boolean(enableAll),
    };
  }
  return next;
}

export function toggleParameterThreshold(settings, key, nextEnabled) {
  const meta = PARAMETER_META_BY_KEY[key];
  if (!meta || !meta.isAvailable) {
    return settings;
  }
  const current = settings[key] ?? {
    visible: true,
    thresholdEnabled: false,
    lowInput: "",
    highInput: "",
  };
  return {
    ...settings,
    [key]: {
      ...current,
      thresholdEnabled:
        typeof nextEnabled === "boolean"
          ? nextEnabled
          : !current.thresholdEnabled,
    },
  };
}

export function updateParameterThresholdInput(settings, key, field, rawValue) {
  const meta = PARAMETER_META_BY_KEY[key];
  if (!meta || !meta.isAvailable || !["lowInput", "highInput"].includes(field)) {
    return settings;
  }
  const current = settings[key] ?? {
    visible: true,
    thresholdEnabled: false,
    lowInput: "",
    highInput: "",
  };
  return {
    ...settings,
    [key]: {
      ...current,
      [field]: String(rawValue ?? ""),
    },
  };
}

function parseFiniteThresholdNumber(rawText) {
  const cleaned = typeof rawText === "string" ? rawText.trim() : "";
  if (!cleaned) {
    return null;
  }
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : Number.NaN;
}

/**
 * Validate threshold settings across all available parameters in a draft configuration.
 */
export function validateGraphSettingsDraft(draftSettings) {
  const errors = {};
  const settings = draftSettings ?? {};

  for (const param of AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS) {
    const entry = settings[param.key];
    if (!entry || !entry.thresholdEnabled) {
      continue;
    }

    const low = parseFiniteThresholdNumber(entry.lowInput);
    const high = parseFiniteThresholdNumber(entry.highInput);

    if (low === null || high === null) {
      errors[param.key] = "Enter both Low and High threshold values.";
      continue;
    }
    if (Number.isNaN(low) || Number.isNaN(high)) {
      errors[param.key] = "Low and High thresholds must be valid numbers.";
      continue;
    }
    if (low >= high) {
      errors[param.key] = "Low threshold must be strictly less than High threshold.";
    }
  }

  return {
    isValid: Object.keys(errors).length === 0,
    errors,
  };
}

export function getAppliedThresholds(settings, parameterKey) {
  const meta = PARAMETER_META_BY_KEY[parameterKey];
  if (!meta || !meta.isAvailable) {
    return null;
  }
  const entry = settings?.[parameterKey];
  if (!entry || !entry.thresholdEnabled) {
    return null;
  }
  const low = parseFiniteThresholdNumber(entry.lowInput);
  const high = parseFiniteThresholdNumber(entry.highInput);
  if (
    low === null ||
    high === null ||
    Number.isNaN(low) ||
    Number.isNaN(high) ||
    low >= high
  ) {
    return null;
  }
  return { low, high };
}

export function countSelectedAvailableGraphs(settings) {
  return AVAILABLE_ELECTRICITY_GRAPH_PARAMETERS.filter((param) =>
    Boolean(settings?.[param.key]?.visible),
  ).length;
}
