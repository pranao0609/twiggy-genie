export interface HealthResponse {
  status: string;
}

export interface ApiResult<T> {
  ok: true;
  data: T;
  latencyMs: number;
}

export interface ApiError {
  ok: false;
  message: string;
  statusCode?: number;
}

export function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL;
  if (!raw || !raw.trim()) {
    throw new Error("NEXT_PUBLIC_API_URL is not configured.");
  }
  return raw.trim().replace(/\/+$/, "");
}

export async function fetchBackendHealth(signal?: AbortSignal): Promise<ApiResult<HealthResponse> | ApiError> {
  let baseUrl: string;
  try {
    baseUrl = getApiBaseUrl();
  } catch (err) {
    return {
      ok: false,
      message: err instanceof Error ? err.message : "API URL configuration error.",
    };
  }

  const startedAt = performance.now();
  try {
    const response = await fetch(`${baseUrl}/health`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    });
    const latencyMs = Math.round(performance.now() - startedAt);

    if (!response.ok) {
      return {
        ok: false,
        statusCode: response.status,
        message: `Backend returned HTTP ${response.status}.`,
      };
    }

    const data = (await response.json()) as HealthResponse;
    if (typeof data?.status !== "string") {
      return {
        ok: false,
        statusCode: response.status,
        message: "Unexpected health response shape from backend.",
      };
    }

    return { ok: true, data, latencyMs };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      return { ok: false, message: "Health check cancelled." };
    }
    return {
      ok: false,
      message: err instanceof Error ? `Unable to reach backend: ${err.message}` : "Unable to reach backend.",
    };
  }
}
