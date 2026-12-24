"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { getStoredToken, ordersApi } from "@/lib/api";
import { formatDateTime, formatInr, orderStatusBadgeClass } from "@/lib/formatters";
import type { OrderDetail, OrderStatus } from "@/lib/types";

const LIFECYCLE_STEPS: OrderStatus[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

type ConnectionState = "connecting" | "live" | "reconnecting" | "completed" | "polling";

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [connState, setConnState] = useState<ConnectionState>("connecting");
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const lastEventIdRef = useRef<string | null>(null);
  const seenStatusesRef = useRef<Set<string>>(new Set());

  const loadOrder = useCallback(async () => {
    if (!params?.id) return;
    const res = await ordersApi.get(params.id);
    setLoading(false);
    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    setOrder(res.data);
    for (const ev of res.data.timeline) {
      seenStatusesRef.current.add(ev.to_status);
    }
    if (res.data.status === "DELIVERED" || res.data.status === "CANCELLED") {
      setConnState("completed");
    }
  }, [params?.id, router]);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    void loadOrder();
  }, [loadOrder, router]);

  // Authenticated SSE subscription with Last-Event-ID replay & bounded exponential backoff
  useEffect(() => {
    const orderId = params?.id;
    if (!orderId || !order || order.status === "DELIVERED" || order.status === "CANCELLED") {
      return;
    }
    const controller = new AbortController();
    let cancelled = false;
    let retries = 0;

    async function connect() {
      if (cancelled || !orderId) return;
      setConnState(retries === 0 ? "live" : "reconnecting");
      const res = await ordersApi.streamStatus(orderId, {
        lastEventId: lastEventIdRef.current,
        signal: controller.signal,
        onEvent: (payload) => {
          lastEventIdRef.current = payload.event_id;
          const nextStatus = payload.status as OrderStatus;
          setOrder((prev) => {
            if (!prev) return prev;
            const alreadyInTimeline = prev.timeline.some((ev) => ev.to_status === nextStatus);
            seenStatusesRef.current.add(nextStatus);
            return {
              ...prev,
              status: nextStatus,
              updated_at: payload.event_timestamp,
              timeline: alreadyInTimeline
                ? prev.timeline
                : [
                    ...prev.timeline,
                    {
                      from_status: payload.previous_status as OrderStatus | null,
                      to_status: nextStatus,
                      actor: payload.actor,
                      note: payload.note || payload.message,
                      created_at: payload.event_timestamp,
                    },
                  ],
            };
          });
          if (payload.is_terminal) {
            setConnState("completed");
          }
        },
      });
      if (cancelled || res.ok) return;
      if (!res.ok && res.code === "ABORTED") return;
      if (!res.ok && res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      retries += 1;
      if (retries <= 4) {
        const delayMs = Math.min(8000, 1000 * 2 ** (retries - 1));
        setConnState("reconnecting");
        window.setTimeout(() => {
          if (!cancelled) void connect();
        }, delayMs);
      } else {
        setConnState("polling");
      }
    }

    void connect();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [params?.id, order?.status, router]); // eslint-disable-line react-hooks/exhaustive-deps

  // Bounded polling fallback ONLY when SSE enters polling mode after retries exhaust
  useEffect(() => {
    if (connState !== "polling" || !order || order.status === "DELIVERED" || order.status === "CANCELLED") {
      return;
    }
    const timer = window.setTimeout(() => {
      void loadOrder();
    }, 5000);
    return () => window.clearTimeout(timer);
  }, [connState, order, loadOrder]);

  async function handleCancel() {
    if (!order) return;
    setError(null);
    setCancelling(true);
    const res = await ordersApi.cancel(order.order_id, "Cancelled by user");
    setCancelling(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setOrder(res.data);
    setConnState("completed");
  }

  if (loading) return <p className="muted">Loading order details...</p>;
  if (!order) return <div className="alert alert-err">{error || "Order not found."}</div>;

  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";
  const currentStepIdx = LIFECYCLE_STEPS.indexOf(order.status);
  const connLabel =
    connState === "live"
      ? "Live"
      : connState === "reconnecting"
        ? "Reconnecting..."
        : connState === "completed"
          ? "Completed"
          : connState === "polling"
            ? "Polling fallback"
            : "Connecting...";

  return (
    <div className="form-stack" style={{ maxWidth: 740, margin: "0 auto" }}>
      <div className="row-between">
        <div>
          <h1>{order.restaurant_name}</h1>
          <p className="text-xs muted">
            Order #TG-{order.order_id.slice(0, 8).toUpperCase()} · {order.order_id}
          </p>
        </div>
        <div className="row">
          <span className={connState === "live" ? "badge badge-green" : "badge badge-neutral"}>
            {connLabel}
          </span>
          <span className={orderStatusBadgeClass(order.status)}>{order.status}</span>
        </div>
      </div>

      {order.status !== "CANCELLED" && (
        <div className="card" aria-label="Order progress">
          <div className="row" style={{ gap: "0.45rem", flexWrap: "wrap" }}>
            {LIFECYCLE_STEPS.map((step, idx) => {
              const completed = currentStepIdx > idx || order.status === "DELIVERED";
              const active = currentStepIdx === idx && order.status !== "DELIVERED";
              const marker = completed ? "✓" : active ? "●" : "○";
              return (
                <span
                  key={step}
                  className={completed || active ? "badge badge-green" : "badge badge-neutral"}
                  aria-current={active ? "step" : undefined}
                >
                  {marker} {step.replaceAll("_", " ")}
                </span>
              );
            })}
          </div>
        </div>
      )}

      {error && <div className="alert alert-err" role="alert">{error}</div>}

      <div className="card form-stack">
        <h2>Items & Total</h2>
        {order.items.map((it) => (
          <div key={it.dish_id} className="row-between text-sm">
            <span>{it.dish_name_snapshot} × {it.quantity}</span>
            <span>{formatInr(it.line_total_inr)}</span>
          </div>
        ))}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: "0.65rem" }} className="form-stack">
          <div className="row-between text-sm"><span>Subtotal</span><span>{formatInr(order.subtotal_inr)}</span></div>
          <div className="row-between text-sm"><span>Delivery fee</span><span>{formatInr(order.delivery_fee_inr)}</span></div>
          <div className="row-between text-sm"><span>Tax</span><span>{formatInr(order.tax_inr)}</span></div>
          <div className="row-between">
            <strong>Grand Total</strong>
            <strong>{formatInr(order.grand_total_inr)}</strong>
          </div>
        </div>
        <p className="text-xs muted">
          Delivery city: {order.delivery_city}
          {order.delivery_address_snapshot ? ` · ${order.delivery_address_snapshot}` : ""}
          {" · "}ETA: {order.eta_minutes} min
        </p>
      </div>

      <div className="card">
        <h2>Order Timeline</h2>
        <div className="timeline">
          {order.timeline.map((ev, i) => (
            <div key={`${ev.to_status}-${i}`} className="timeline-item">
              <strong>{ev.to_status}</strong>
              <p className="text-xs muted">
                {formatDateTime(ev.created_at)}
                {ev.note ? ` · ${ev.note}` : ""}
              </p>
            </div>
          ))}
        </div>
      </div>

      <div className="row">
        {canCancel && (
          <button type="button" disabled={cancelling} onClick={handleCancel} className="btn btn-danger">
            {cancelling ? "Cancelling..." : "Cancel order"}
          </button>
        )}
        <button type="button" onClick={loadOrder} className="btn btn-secondary">Refresh status</button>
        <Link href="/orders" className="btn btn-secondary">Back to orders</Link>
      </div>
    </div>
  );
}
