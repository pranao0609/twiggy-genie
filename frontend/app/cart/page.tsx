"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { cartApi, getStoredToken } from "@/lib/api";
import { formatInr } from "@/lib/formatters";
import type { CartSnapshot } from "@/lib/types";

export default function CartPage() {
  const router = useRouter();
  const [cart, setCart] = useState<CartSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCart = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await cartApi.get();
    setLoading(false);
    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    setCart(res.data);
  }, [router]);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    void loadCart();
  }, [loadCart, router]);

  async function updateQty(dishId: string, qty: number) {
    if (mutating) return;
    setError(null);
    setMutating(true);
    const res = await cartApi.updateQuantity(dishId, Math.max(0, qty));
    setMutating(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setCart(res.data);
  }

  async function handleClear() {
    if (mutating) return;
    setError(null);
    setMutating(true);
    const res = await cartApi.clear();
    setMutating(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setCart(res.data);
  }

  if (loading) return <p className="muted">Loading cart...</p>;

  return (
    <div className="form-stack">
      <div className="row-between">
        <h1>Your Cart</h1>
        {cart && cart.items.length > 0 && (
          <button type="button" disabled={mutating} onClick={handleClear} className="btn btn-danger btn-sm">
            Clear cart
          </button>
        )}
      </div>

      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {cart?.price_changed && (
        <div className="alert alert-warn" role="alert">
          <strong>Prices updated:</strong> One or more dish prices changed since being added. Review the updated server-calculated total before confirming.
          {cart.price_deltas && cart.price_deltas.length > 0 && (
            <ul style={{ marginLeft: "1.1rem", marginTop: "0.35rem" }} className="text-xs">
              {cart.price_deltas.map((d) => (
                <li key={d.dish_id}>
                  {d.name}: {formatInr(d.previous_unit_price_inr)} → {formatInr(d.current_unit_price_inr)}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {cart?.warnings?.map((w, i) => (
        <div key={i} className="alert alert-warn text-xs">{w}</div>
      ))}

      {!cart || cart.items.length === 0 ? (
        <div className="card form-stack">
          <p className="muted">Your cart is empty.</p>
          <div className="row">
            <Link href="/genie" className="btn btn-primary btn-sm">Chat with Genie</Link>
            <Link href="/restaurants" className="btn btn-secondary btn-sm">Browse restaurants</Link>
          </div>
        </div>
      ) : (
        <div className="grid-2">
          <div className="card form-stack">
            <div className="row-between">
              <strong>{cart.restaurant_name}</strong>
              <span className="badge badge-neutral">Cart v{cart.version}</span>
            </div>
            {cart.items.map((item) => (
              <div key={item.dish_id} className="row-between" style={{ borderTop: "1px solid var(--border)", paddingTop: "0.75rem" }}>
                <div>
                  <strong>{item.name}</strong>
                  <p className="text-xs muted">{formatInr(item.unit_price_inr)} each</p>
                </div>
                <div className="row">
                  <button type="button" disabled={mutating} onClick={() => updateQty(item.dish_id, item.quantity - 1)} className="btn btn-secondary btn-sm" aria-label={`Decrease quantity of ${item.name}`}>−</button>
                  <span>{item.quantity}</span>
                  <button type="button" disabled={mutating} onClick={() => updateQty(item.dish_id, item.quantity + 1)} className="btn btn-secondary btn-sm" aria-label={`Increase quantity of ${item.name}`}>+</button>
                  <button type="button" disabled={mutating} onClick={() => updateQty(item.dish_id, 0)} className="btn btn-danger btn-sm">Remove</button>
                </div>
              </div>
            ))}
          </div>

          <div className="card form-stack">
            <h2>Price Summary</h2>
            <div className="row-between text-sm"><span>Subtotal</span><span>{formatInr(cart.subtotal_inr)}</span></div>
            <div className="row-between text-sm"><span>Delivery fee</span><span>{formatInr(cart.delivery_fee_inr)}</span></div>
            <div className="row-between text-sm"><span>Tax</span><span>{formatInr(cart.tax_inr)}</span></div>
            <div className="row-between" style={{ borderTop: "1px solid var(--border)", paddingTop: "0.65rem" }}>
              <strong>Total</strong>
              <strong>{formatInr(cart.grand_total_inr)}</strong>
            </div>
            {cart.eta_minutes !== null && (
              <p className="text-xs muted">Estimated delivery (selected dishes): {cart.eta_minutes} min</p>
            )}
            <Link href="/orders/preview" className="btn btn-primary mt-1">
              Proceed to order preview
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
