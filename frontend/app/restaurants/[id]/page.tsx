"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { cartApi, catalogueApi, getStoredToken } from "@/lib/api";
import { dietBadgeClass, dietLabel, formatInr } from "@/lib/formatters";
import type { DishResponse, RestaurantMenuResponse } from "@/lib/types";

export default function RestaurantMenuPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [addingId, setAddingId] = useState<string | null>(null);

  useEffect(() => {
    if (!params?.id) return;
    setLoading(true);
    catalogueApi.getMenu(params.id).then((res) => {
      setLoading(false);
      if (!res.ok) {
        setError(res.message);
        return;
      }
      setMenu(res.data);
    });
  }, [params?.id]);

  async function handleAdd(dish: DishResponse) {
    if (!getStoredToken()) {
      router.push("/login");
      return;
    }
    setFeedback(null);
    setError(null);
    setAddingId(dish.id);
    const res = await cartApi.addItem({ dish_id: dish.id, quantity: 1 });
    setAddingId(null);
    if (!res.ok) {
      setError(`${res.code ? `[${res.code}] ` : ""}${res.message}`);
      return;
    }
    setFeedback(`Added ${dish.name} to cart. Total: ${formatInr(res.data.grand_total_inr)}`);
  }

  if (loading) return <p className="muted">Loading menu...</p>;
  if (!menu) return <div className="alert alert-err">{error || "Restaurant not found."}</div>;

  const { restaurant, dishes, allergen_disclaimer } = menu;
  return (
    <div className="form-stack">
      <div className="card">
        <div className="row-between">
          <div>
            <h1>{restaurant.name}</h1>
            <p className="muted text-sm">{restaurant.cuisine} · {restaurant.city} · Hours {restaurant.open_hours}</p>
          </div>
          <div className="row">
            <span className={restaurant.availability.is_orderable ? "badge badge-green" : "badge badge-red"}>
              {restaurant.availability.is_orderable ? "Orderable" : restaurant.availability.status}
            </span>
            <Link href="/cart" className="btn btn-secondary btn-sm">View cart</Link>
          </div>
        </div>
        {/* Restaurant description is untrusted data: rendered strictly as escaped plain text */}
        <p className="text-xs muted mt-1">{restaurant.description}</p>
      </div>

      <div className="alert alert-warn text-xs">{allergen_disclaimer}</div>
      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {feedback && <div className="alert alert-ok" role="status">{feedback}</div>}

      <div className="grid-2">
        {dishes.map((d) => (
          <div key={d.id} className="card form-stack" style={{ gap: "0.5rem" }}>
            <div className="row-between">
              <strong>{d.name}</strong>
              <strong>{formatInr(d.price_inr)}</strong>
            </div>
            <div className="row">
              <span className={dietBadgeClass(d.veg_type)}>{dietLabel(d.veg_type)}</span>
              {d.jain_friendly && <span className="badge badge-green">Jain</span>}
              <span className="badge badge-neutral">Spice {d.spice_level}/5</span>
              <span className="badge badge-neutral">{d.prep_minutes} min</span>
            </div>
            <p className="text-xs muted">
              {d.allergen_metadata_status === "unknown_empty"
                ? "Allergens: not listed (unverified)"
                : `Allergens: ${d.allergens.join(", ")}`}
            </p>
            <div className="row-between mt-1">
              <span className="text-xs muted">Safety: {d.safety_status}</span>
              <button
                type="button"
                disabled={addingId === d.id || d.safety_status === "blocked"}
                onClick={() => handleAdd(d)}
                className="btn btn-primary btn-sm"
              >
                {addingId === d.id ? "Adding..." : d.safety_status === "blocked" ? "Blocked" : "Add to cart"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
