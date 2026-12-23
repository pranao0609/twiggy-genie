"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { getStoredToken, ordersApi } from "@/lib/api";
import { formatInr } from "@/lib/formatters";
import type { OrderPreviewResponse } from "@/lib/types";

export default function OrderPreviewPage() {
  const router = useRouter();
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  // Held strictly in React memory (NEVER stored in localStorage or sessionStorage).
  const [hvToken, setHvToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const didFetchRef = useRef(false);
  const idempotencyKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    if (didFetchRef.current) return;
    didFetchRef.current = true;
    ordersApi.preview().then((res) => {
      setLoading(false);
      if (!res.ok) {
        if (res.statusCode === 401) {
          router.replace("/login");
          return;
        }
        setError(res.message);
        return;
      }
      setPreview(res.data);
      const rand =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID().slice(0, 12)
          : `${Date.now()}`;
      idempotencyKeyRef.current = `ui-${res.data.cart_version}-${rand}`;
    });
  }, [router]);

  async function handleApproveHighValue() {
    if (!preview || busy) return;
    setError(null);
    setBusy(true);
    const res = await ordersApi.approveHighValue(preview.confirmation_id, preview.grand_total_inr);
    setBusy(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setHvToken(res.data.high_value_approval_token);
  }

  async function handleConfirmAndPlace() {
    if (!preview || busy) return;
    setError(null);
    setBusy(true);
    const idempotencyKey =
      idempotencyKeyRef.current || `ui-${preview.cart_version}-${Date.now()}`;
    const res = await ordersApi.place({
      confirmation_id: preview.confirmation_id,
      high_value_approval_token: hvToken,
      idempotency_key: idempotencyKey,
    });
    setBusy(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setHvToken(null);
    router.push(`/orders/${res.data.order_id}`);
  }

  if (loading) return <p className="muted">Generating authoritative order preview...</p>;
  if (!preview) {
    return (
      <div className="card form-stack">
        <div className="alert alert-err">{error || "Unable to generate order preview."}</div>
        <Link href="/cart" className="btn btn-secondary btn-sm" style={{ width: "fit-content" }}>Back to cart</Link>
      </div>
    );
  }

  const canPlace = !preview.requires_high_value_approval || Boolean(hvToken);

  return (
    <div className="form-stack" style={{ maxWidth: 680, margin: "0 auto" }}>
      <h1>Review & Confirm Order</h1>
      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {preview.price_changed && (
        <div className="alert alert-warn" role="alert">
          <strong>Prices updated:</strong> Dish prices changed since items were added. This preview reflects live authoritative prices.
          {preview.price_deltas && preview.price_deltas.length > 0 && (
            <ul style={{ marginLeft: "1.1rem", marginTop: "0.35rem" }} className="text-xs">
              {preview.price_deltas.map((d) => (
                <li key={d.dish_id}>
                  {d.name}: {formatInr(d.previous_unit_price_inr)} → {formatInr(d.current_unit_price_inr)}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {preview.warnings.map((w, i) => (
        <div key={i} className="alert alert-warn text-xs">{w}</div>
      ))}

      <div className="card form-stack">
        <div className="row-between">
          <strong>{preview.restaurant_name}</strong>
          <span className="badge badge-neutral">City: {preview.delivery_city} · ETA {preview.eta_minutes}m</span>
        </div>
        {preview.items.map((it) => (
          <div key={it.dish_id} className="row-between text-sm">
            <span>{it.name} × {it.quantity}</span>
            <span>{formatInr(it.line_total_inr)}</span>
          </div>
        ))}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: "0.75rem" }} className="form-stack">
          <div className="row-between text-sm"><span>Subtotal</span><span>{formatInr(preview.subtotal_inr)}</span></div>
          <div className="row-between text-sm"><span>Delivery fee</span><span>{formatInr(preview.delivery_fee_inr)}</span></div>
          <div className="row-between text-sm"><span>Tax</span><span>{formatInr(preview.tax_inr)}</span></div>
          <div className="row-between"><strong>Grand Total</strong><strong>{formatInr(preview.grand_total_inr)}</strong></div>
        </div>
      </div>

      {preview.requires_high_value_approval && (
        <div className="card form-stack">
          <h3>Additional High-Value Approval Required (&gt; ₹2,000)</h3>
          <p className="muted text-sm">
            Orders strictly above ₹2,000 require your explicit approval of the exact total ({formatInr(preview.grand_total_inr)}).
          </p>
          {hvToken ? (
            <div className="alert alert-ok text-sm">High-value approval granted for {formatInr(preview.grand_total_inr)}.</div>
          ) : (
            <button type="button" disabled={busy} onClick={handleApproveHighValue} className="btn btn-secondary">
              {busy ? "Approving..." : `I explicitly approve ${formatInr(preview.grand_total_inr)}`}
            </button>
          )}
        </div>
      )}

      <div className="row">
        <button type="button" disabled={busy || !canPlace} onClick={handleConfirmAndPlace} className="btn btn-primary">
          {busy ? "Placing order..." : `Confirm & place order (${formatInr(preview.grand_total_inr)})`}
        </button>
        <Link href="/cart" className="btn btn-secondary">Back to cart</Link>
      </div>
    </div>
  );
}
