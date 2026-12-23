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

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlightRef = useRef(false);

  const loadOrder = useCallback(async () => {
    if (!params?.id || inFlightRef.current) return;
    inFlightRef.current = true;
    const res = await ordersApi.get(params.id);
    inFlightRef.current = false;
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
  }, [params?.id, router]);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    void loadOrder();
  }, [loadOrder, router]);

  // Non-overlapping chained polling until terminal state (DELIVERED or CANCELLED)
  useEffect(() => {
    if (!order || order.status === "DELIVERED" || order.status === "CANCELLED") return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      if (!cancelled) await loadOrder();
    }, 5000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [order, loadOrder]);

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
  }

  if (loading) return <p className="muted">Loading order details...</p>;
  if (!order) return <div className="alert alert-err">{error || "Order not found."}</div>;

  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";
  const currentStepIdx = LIFECYCLE_STEPS.indexOf(order.status);

  return (
    <div className="form-stack" style={{ maxWidth: 740, margin: "0 auto" }}>
      <div className="row-between">
        <div>
          <h1>{order.restaurant_name}</h1>
          <p className="text-xs muted">Order ID: {order.order_id}</p>
        </div>
        <span className={orderStatusBadgeClass(order.status)}>{order.status}</span>
      </div>

      {order.status !== "CANCELLED" && (
        <div className="card" aria-label="Order progress">
          <div className="row" style={{ gap: "0.4rem", flexWrap: "wrap" }}>
            {LIFECYCLE_STEPS.map((step, idx) => {
              const reached = currentStepIdx >= idx;
              return (
                <span
                  key={step}
                  className={reached ? "badge badge-green" : "badge badge-neutral"}
                  aria-current={order.status === step ? "step" : undefined}
                >
                  {step.replaceAll("_", " ")}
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
            <div key={i} className="timeline-item">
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
