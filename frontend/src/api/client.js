export class ApiError extends Error {
  constructor(
    message,
    {
      status = 0,
      detail = null,
      isNetworkError = false,
      isServiceUnavailable = false,
      isValidationError = false,
    } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
    this.isServiceUnavailable = isServiceUnavailable;
    this.isValidationError = isValidationError;
  }
}

export function getApiBaseUrl(explicitBaseUrl) {
  const raw =
    explicitBaseUrl !== undefined
      ? explicitBaseUrl
      : import.meta.env?.VITE_API_BASE_URL ?? "";
  return String(raw).trim().replace(/\/+$/, "");
}

export function buildApiUrl(path, query = {}, explicitBaseUrl) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const baseUrl = getApiBaseUrl(explicitBaseUrl);
  const searchParams = new URLSearchParams();

  Object.entries(query).forEach(([key, value]) => {
    if (Array.isArray(value)) {
      value.forEach((item) => {
        if (item !== undefined && item !== null && item !== "") {
          searchParams.append(key, String(item));
        }
      });
      return;
    }
    if (value !== undefined && value !== null && value !== "") {
      searchParams.set(key, String(value));
    }
  });

  const queryString = searchParams.toString();
  const suffix = queryString ? `?${queryString}` : "";
  return `${baseUrl}${normalizedPath}${suffix}`;
}

function parseJsonSafely(text) {
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

const SERVICE_UNAVAILABLE_STATUSES = new Set([502, 503, 504]);

function formatErrorDetail(detail, status) {
  if (typeof detail === "string" && detail.trim()) {
    return detail.trim();
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (typeof first?.msg === "string" && first.msg.trim()) {
      const location = Array.isArray(first.loc) ? first.loc.join(".") : "";
      return location ? `${location}: ${first.msg}` : first.msg;
    }
  }
  if (SERVICE_UNAVAILABLE_STATUSES.has(status)) {
    return "The backend service or database is unavailable.";
  }
  return `Request failed with HTTP ${status}.`;
}

export async function requestJson(
  path,
  {
    query = {},
    signal,
    baseUrl,
    fetchImpl = globalThis.fetch,
  } = {},
) {
  if (typeof fetchImpl !== "function") {
    throw new ApiError("Fetch API is not available in this environment.", {
      isNetworkError: true,
    });
  }

  const url = buildApiUrl(path, query, baseUrl);
  let response;

  try {
    response = await fetchImpl(url, {
      method: "GET",
      headers: {
        Accept: "application/json",
      },
      signal,
    });
  } catch (error) {
    if (error?.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      "Unable to reach the backend API. Verify the FastAPI server is running.",
      {
        status: 0,
        isNetworkError: true,
      },
    );
  }

  const rawText = await response.text();
  const payload = parseJsonSafely(rawText);

  if (!response.ok) {
    const detail = payload?.detail ?? null;
    throw new ApiError(formatErrorDetail(detail, response.status), {
      status: response.status,
      detail,
      isServiceUnavailable: SERVICE_UNAVAILABLE_STATUSES.has(response.status),
      isValidationError: response.status === 422,
    });
  }

  if (rawText && payload === null) {
    throw new ApiError("Received invalid JSON from the backend API.", {
      status: response.status,
    });
  }

  return payload;
}
