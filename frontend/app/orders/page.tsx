"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { getStoredToken, ordersApi } from "@/lib/api";
import { formatDateTime, formatInr, orderStatusBadgeClass } from "@/lib/formatters";
import type { OrderSummary } from "@/lib/types";

export default function OrdersPage() {
  const router = useRouter();
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    ordersApi.list().then((res) => {
      setLoading(false);
      if (!res.ok) {
        if (res.statusCode === 401) {
          router.replace("/login");
          return;
        }
        setError(res.message);
        return;
      }
      setOrders(res.data.items);
    });
  }, [router]);

  return (
    <div className="form-stack">
      <h1>Your Orders</h1>
      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {loading ? (
        <p className="muted">Loading order history...</p>
      ) : orders.length === 0 ? (
        <div className="card form-stack">
          <p className="muted">You haven&apos;t placed any orders yet.</p>
          <Link href="/genie" className="btn btn-primary btn-sm" style={{ width: "fit-content" }}>Start ordering</Link>
        </div>
      ) : (
        <div className="form-stack">
          {orders.map((o) => (
            <Link key={o.order_id} href={`/orders/${o.order_id}`} className="card card-interactive row-between">
              <div>
                <strong>{o.restaurant_name}</strong>
                <p className="text-xs muted">{formatDateTime(o.created_at)} · {o.delivery_city}</p>
              </div>
              <div className="row">
                <strong className="tabular">{formatInr(o.grand_total_inr)}</strong>
                <span className={orderStatusBadgeClass(o.status)}>{o.status}</span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
