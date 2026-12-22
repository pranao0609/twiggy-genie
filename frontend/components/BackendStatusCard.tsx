"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchBackendHealth, type HealthResponse } from "@/lib/api";

type StatusState =
  | { phase: "loading" }
  | { phase: "success"; data: HealthResponse; latencyMs: number; checkedAt: string }
  | { phase: "error"; message: string; statusCode?: number };

export function BackendStatusCard() {
  const [state, setState] = useState<StatusState>({ phase: "loading" });

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    setState({ phase: "loading" });
    const result = await fetchBackendHealth(signal);
    if (signal?.aborted) return;

    if (result.ok) {
      setState({
        phase: "success",
        data: result.data,
        latencyMs: result.latencyMs,
        checkedAt: new Date().toLocaleTimeString(),
      });
    } else {
      setState({
        phase: "error",
        message: result.message,
        statusCode: result.statusCode,
      });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void checkHealth(controller.signal);
    return () => controller.abort();
  }, [checkHealth]);

  return (
    <section className="status-card" aria-live="polite" aria-label="Backend connection status">
      <div className="status-header">
        <div>
          <h2 className="status-title">Backend Connection</h2>
          <p className="status-subtitle">Live health check against the Twiggy Commerce API</p>
        </div>
        <button
          type="button"
          className="refresh-button"
          onClick={() => void checkHealth()}
          disabled={state.phase === "loading"}
        >
          {state.phase === "loading" ? "Checking..." : "Retry"}
        </button>
      </div>

      {state.phase === "loading" && (
        <div className="status-body status-loading">
          <span className="dot dot-loading" aria-hidden="true" />
          <span>Checking backend health endpoint...</span>
        </div>
      )}

      {state.phase === "success" && (
        <div className="status-body status-ok">
          <span className="dot dot-ok" aria-hidden="true" />
          <div>
            <strong>Connected ({state.data.status})</strong>
            <p className="status-meta">
              Latency: {state.latencyMs} ms &middot; Last checked: {state.checkedAt}
            </p>
          </div>
        </div>
      )}

      {state.phase === "error" && (
        <div className="status-body status-error">
          <span className="dot dot-error" aria-hidden="true" />
          <div>
            <strong>Unavailable{state.statusCode ? ` (HTTP ${state.statusCode})` : ""}</strong>
            <p className="status-meta">{state.message}</p>
          </div>
        </div>
      )}
    </section>
  );
}
