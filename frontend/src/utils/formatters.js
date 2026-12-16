const DISPLAY_TIME_ZONE = "Asia/Kolkata";

export function formatNumber(value, maximumFractionDigits = 1) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }

  return new Intl.NumberFormat("en-IN", {
    maximumFractionDigits,
    minimumFractionDigits: 0,
  }).format(value);
}

export function formatTimestamp(value) {
  if (!value) {
    return "—";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  return `${new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: DISPLAY_TIME_ZONE,
  }).format(date)} IST`;
}

export function formatChartTimestamp(value, period) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  const options = {
    hourly: { hour: "2-digit", minute: "2-digit" },
    daily: { day: "2-digit", month: "short" },
    monthly: { month: "short", year: "2-digit" },
    performance: { hour: "2-digit", minute: "2-digit" },
  }[period];

  return new Intl.DateTimeFormat("en-GB", {
    ...options,
    timeZone: DISPLAY_TIME_ZONE,
  }).format(date);
}

export function formatTrendTimestamp(value, reportingPeriod = "Today") {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  const optionsByPeriod = {
    Today: { hour: "2-digit", minute: "2-digit" },
    Week: { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" },
    Month: { day: "2-digit", month: "short" },
  };
  const options = optionsByPeriod[reportingPeriod] ?? optionsByPeriod.Today;

  return new Intl.DateTimeFormat("en-GB", {
    ...options,
    timeZone: DISPLAY_TIME_ZONE,
  }).format(date);
}
