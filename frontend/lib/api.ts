import type {
  AddressResponse,
  AgentChatResponse,
  AgentStreamEvent,
  AuthResponse,
  CartSnapshot,
  ConversationDetail,
  ConversationSummary,
  OrderDetail,
  OrderListResponse,
  OrderPreviewResponse,
  ProfileDiet,
  ProfileResponse,
  RestaurantListResponse,
  RestaurantMenuResponse,
} from "./types";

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
  code?: string;
  statusCode?: number;
}

const TOKEN_STORAGE_KEY = "twiggy_genie_access_token";

export function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
  return raw.trim().replace(/\/+$/, "");
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    const cleaned = typeof token === "string" ? token.trim() : "";
    if (cleaned && cleaned !== "undefined" && cleaned !== "null") {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, cleaned);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    auth?: boolean;
    headers?: Record<string, string>;
    signal?: AbortSignal;
  } = {},
): Promise<ApiResult<T> | ApiError> {
  const baseUrl = getApiBaseUrl();
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options.headers || {}),
  };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  if (options.auth) {
    const token = getStoredToken();
    if (!token) {
      return { ok: false, statusCode: 401, code: "UNAUTHORIZED", message: "Please log in to continue." };
    }
    headers["Authorization"] = `Bearer ${token}`;
  }

  const startedAt = performance.now();
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
      signal: options.signal,
    });
    const latencyMs = Math.round(performance.now() - startedAt);

    if (response.status === 401 && options.auth) {
      setStoredToken(null);
    }

    if (response.status === 204) {
      return { ok: true, data: undefined as T, latencyMs };
    }

    const json = await response.json().catch(() => null);
    if (!response.ok) {
      const errObj = json?.error;
      const msg =
        (typeof errObj?.message === "string" && errObj.message) ||
        (typeof json?.detail === "string" && json.detail) ||
        `Request failed (HTTP ${response.status}).`;
      return {
        ok: false,
        statusCode: response.status,
        code: typeof errObj?.code === "string" ? errObj.code : undefined,
        message: msg,
      };
    }

    return { ok: true, data: json as T, latencyMs };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      return { ok: false, message: "Request cancelled." };
    }
    return {
      ok: false,
      message: err instanceof Error ? `Unable to reach backend: ${err.message}` : "Unable to reach backend.",
    };
  }
}

export async function fetchBackendHealth(signal?: AbortSignal): Promise<ApiResult<HealthResponse> | ApiError> {
  return apiRequest<HealthResponse>("/health", { signal });
}

export const authApi = {
  signup: (payload: {
    email: string;
    password: string;
    full_name?: string;
    city: string;
    diet: ProfileDiet;
    allergens: string[];
    budget_inr?: number | null;
  }) => apiRequest<AuthResponse>("/api/auth/signup", { method: "POST", body: payload }),

  login: (payload: { email: string; password: string }) =>
    apiRequest<AuthResponse>("/api/auth/login", { method: "POST", body: payload }),

  logout: () => apiRequest<{ message: string }>("/api/auth/logout", { method: "POST", auth: true }),
};

export const profileApi = {
  get: () => apiRequest<ProfileResponse>("/api/profile", { auth: true }),
  update: (payload: {
    diet?: ProfileDiet;
    allergens?: string[];
    city?: string;
    budget_inr?: number | null;
    default_address_id?: string | null;
  }) => apiRequest<ProfileResponse>("/api/profile", { method: "PATCH", body: payload, auth: true }),
  listAddresses: () => apiRequest<AddressResponse[]>("/api/addresses", { auth: true }),
  createAddress: (payload: {
    label: string;
    street_line: string;
    city: string;
    lat: number;
    lng: number;
    set_default: boolean;
  }) => apiRequest<AddressResponse>("/api/addresses", { method: "POST", body: payload, auth: true }),
  deleteAddress: (id: string) => apiRequest<void>(`/api/addresses/${id}`, { method: "DELETE", auth: true }),
};

export const catalogueApi = {
  listRestaurants: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    }
    const query = qs.toString();
    return apiRequest<RestaurantListResponse>(`/api/restaurants${query ? `?${query}` : ""}`, {
      auth: Boolean(getStoredToken()),
    });
  },
  getMenu: (restaurantId: string) =>
    apiRequest<RestaurantMenuResponse>(`/api/restaurants/${restaurantId}/menu`, {
      auth: Boolean(getStoredToken()),
    }),
};

export const cartApi = {
  get: () => apiRequest<CartSnapshot>("/api/cart", { auth: true }),
  addItem: (payload: {
    dish_id: string;
    quantity: number;
    replace_cart?: boolean;
    acknowledge_uncertain_allergen?: boolean;
  }) => apiRequest<CartSnapshot>("/api/cart/items", { method: "POST", body: payload, auth: true }),
  updateQuantity: (dishId: string, quantity: number) =>
    apiRequest<CartSnapshot>(`/api/cart/items/${dishId}`, {
      method: "PATCH",
      body: { quantity },
      auth: true,
    }),
  clear: () => apiRequest<CartSnapshot>("/api/cart", { method: "DELETE", auth: true }),
};

export const ordersApi = {
  preview: (explicitMaxBudgetInr?: number) =>
    apiRequest<OrderPreviewResponse>("/api/orders/preview", {
      method: "POST",
      body: explicitMaxBudgetInr ? { explicit_max_budget_inr: explicitMaxBudgetInr } : {},
      auth: true,
    }),
  approveHighValue: (confirmationId: string, expectedTotalInr: number) =>
    apiRequest<{
      high_value_approval_token: string;
      approved_total_inr: number;
      cart_version: number;
      expires_at: string;
    }>("/api/orders/high-value-approval", {
      method: "POST",
      body: { confirmation_id: confirmationId, expected_total_inr: expectedTotalInr },
      auth: true,
    }),
  place: (payload: {
    confirmation_id: string;
    high_value_approval_token?: string | null;
    idempotency_key: string;
  }) =>
    apiRequest<OrderDetail>("/api/orders", {
      method: "POST",
      body: {
        confirmation_id: payload.confirmation_id,
        ...(payload.high_value_approval_token
          ? { high_value_approval_token: payload.high_value_approval_token }
          : {}),
      },
      headers: { "Idempotency-Key": payload.idempotency_key },
      auth: true,
    }),
  list: (page = 1, pageSize = 20) =>
    apiRequest<OrderListResponse>(`/api/orders?page=${page}&page_size=${pageSize}`, { auth: true }),
  get: (orderId: string) => apiRequest<OrderDetail>(`/api/orders/${orderId}`, { auth: true }),
  cancel: (orderId: string, reason = "Cancelled by user") =>
    apiRequest<OrderDetail>(`/api/orders/${orderId}/cancel`, {
      method: "POST",
      body: { reason },
      auth: true,
    }),
  streamStatus: async (
    orderId: string,
    options: {
      lastEventId?: string | null;
      signal?: AbortSignal;
      onEvent: (payload: {
        event_id: string;
        order_id: string;
        safe_order_reference: string;
        status: string;
        previous_status: string | null;
        event_timestamp: string;
        actor: string;
        note: string | null;
        message: string;
        is_terminal: boolean;
      }) => void;
    },
  ): Promise<ApiResult<void> | ApiError> => {
    const token = getStoredToken();
    if (!token) {
      return { ok: false, statusCode: 401, code: "UNAUTHORIZED", message: "Please log in to continue." };
    }
    const headers: Record<string, string> = {
      Accept: "text/event-stream",
      Authorization: `Bearer ${token}`,
    };
    if (options.lastEventId) {
      headers["Last-Event-ID"] = options.lastEventId;
    }
    const startedAt = performance.now();
    try {
      const response = await fetch(`${getApiBaseUrl()}/api/orders/${orderId}/stream`, {
        method: "GET",
        headers,
        cache: "no-store",
        signal: options.signal,
      });
      if (response.status === 401) {
        setStoredToken(null);
      }
      if (!response.ok) {
        return {
          ok: false,
          statusCode: response.status,
          message: `Order stream failed (HTTP ${response.status}).`,
        };
      }
      if (!response.body) {
        return { ok: false, message: "Streaming body is unavailable." };
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const frame = buffer.slice(0, sepIdx);
          buffer = buffer.slice(sepIdx + 2);
          sepIdx = buffer.indexOf("\n\n");
          const dataLines: string[] = [];
          for (const rawLine of frame.split("\n")) {
            const line = rawLine.replace(/\r$/, "");
            if (!line || line.startsWith(":")) continue;
            if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
          }
          if (dataLines.length === 0) continue;
          try {
            options.onEvent(JSON.parse(dataLines.join("\n")));
          } catch {
            // Skip malformed frame
          }
        }
      }
      return { ok: true, data: undefined, latencyMs: Math.round(performance.now() - startedAt) };
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return { ok: false, code: "ABORTED", message: "Order stream closed." };
      }
      return {
        ok: false,
        message: err instanceof Error ? err.message : "Order stream disconnected.",
      };
    }
  },
};

export const agentApi = {
  chat: (payload: {
    thread_id?: string | null;
    message: string;
    high_value_approval_token?: string | null;
  }) => apiRequest<AgentChatResponse>("/api/agent/chat", { method: "POST", body: payload, auth: true }),
  streamChat: async (
    payload: {
      thread_id?: string | null;
      message: string;
      high_value_approval_token?: string | null;
    },
    options: {
      signal?: AbortSignal;
      onEvent: (event: AgentStreamEvent) => void;
    },
  ): Promise<ApiResult<void> | ApiError> => {
    const token = getStoredToken();
    if (!token) {
      return { ok: false, statusCode: 401, code: "UNAUTHORIZED", message: "Please log in to continue." };
    }
    const baseUrl = getApiBaseUrl();
    const startedAt = performance.now();
    try {
      const response = await fetch(`${baseUrl}/api/agent/chat/stream`, {
        method: "POST",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
        cache: "no-store",
        signal: options.signal,
      });

      if (response.status === 401) {
        setStoredToken(null);
      }

      if (!response.ok) {
        const json = await response.json().catch(() => null);
        const errObj = json?.error;
        const msg =
          (typeof errObj?.message === "string" && errObj.message) ||
          (typeof json?.detail === "string" && json.detail) ||
          `Stream failed (HTTP ${response.status}).`;
        return {
          ok: false,
          statusCode: response.status,
          code: typeof errObj?.code === "string" ? errObj.code : undefined,
          message: msg,
        };
      }

      if (!response.body) {
        return { ok: false, message: "Streaming body is unavailable in this browser." };
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const frame = buffer.slice(0, sepIdx);
          buffer = buffer.slice(sepIdx + 2);
          sepIdx = buffer.indexOf("\n\n");

          const dataLines: string[] = [];
          for (const rawLine of frame.split("\n")) {
            const line = rawLine.replace(/\r$/, "");
            if (!line || line.startsWith(":")) continue;
            if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trimStart());
            }
          }
          if (dataLines.length === 0) continue;
          const jsonText = dataLines.join("\n");
          try {
            const parsed = JSON.parse(jsonText) as AgentStreamEvent;
            options.onEvent(parsed);
          } catch {
            // Skip malformed partial frame
          }
        }
      }

      return { ok: true, data: undefined, latencyMs: Math.round(performance.now() - startedAt) };
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return { ok: false, code: "ABORTED", message: "Stream stopped." };
      }
      return {
        ok: false,
        message: err instanceof Error ? `Unable to reach backend stream: ${err.message}` : "Unable to reach backend stream.",
      };
    }
  },
  listConversations: () =>
    apiRequest<ConversationSummary[]>("/api/agent/conversations", { auth: true }),
  getConversation: (threadId: string) =>
    apiRequest<ConversationDetail>(`/api/agent/conversations/${threadId}`, { auth: true }),
  deleteConversation: (threadId: string) =>
    apiRequest<void>(`/api/agent/conversations/${threadId}`, { method: "DELETE", auth: true }),
};
