"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { catalogueApi } from "@/lib/api";
import { SUPPORTED_CITIES } from "@/lib/formatters";
import type { RestaurantItem } from "@/lib/types";

export default function RestaurantsPage() {
  const [items, setItems] = useState<RestaurantItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 18;
  const [query, setQuery] = useState("");
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [minRating, setMinRating] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [sortBy, setSortBy] = useState("relevance");
  const [onlyOpen, setOnlyOpen] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (targetPage = page) => {
    setLoading(true);
    setError(null);
    const res = await catalogueApi.listRestaurants({
      query: query.trim() || undefined,
      city: city || undefined,
      cuisine: cuisine.trim() || undefined,
      max_price_inr: maxPrice ? Number(maxPrice) : undefined,
      min_rating: minRating ? Number(minRating) : undefined,
      max_eta_minutes: maxEta ? Number(maxEta) : undefined,
      sort_by: sortBy,
      only_open: onlyOpen,
      page: targetPage,
      page_size: pageSize,
    });
    setLoading(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setItems(res.data.items);
    setTotal(res.data.total);
    setPage(res.data.page);
  }, [query, city, cuisine, maxPrice, minRating, maxEta, sortBy, onlyOpen, page]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const c = new URLSearchParams(window.location.search).get("cuisine");
      if (c && !cuisine) {
        setCuisine(c);
        return;
      }
    }
    void load(1);
  }, [city, sortBy, onlyOpen]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (cuisine) {
      void load(1);
    }
  }, [cuisine]); // eslint-disable-line react-hooks/exhaustive-deps

  function clearFilters() {
    setQuery("");
    setCity("");
    setCuisine("");
    setMaxPrice("");
    setMinRating("");
    setMaxEta("");
    setSortBy("relevance");
    setOnlyOpen(true);
    setPage(1);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="form-stack">
      <div className="row-between">
        <div>
          <h1>Explore Restaurants</h1>
          <p className="muted text-sm">Live availability, estimated delivery time, and profile-aware dietary checks.</p>
        </div>
        <Link href="/genie" className="btn btn-primary btn-sm">Ask Genie</Link>
      </div>

      <div className="card grid-3">
        <div className="field">
          <label htmlFor="r-query">Search dish or restaurant</label>
          <input id="r-query" className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. Paneer Biryani" />
        </div>
        <div className="field">
          <label htmlFor="r-city">City</label>
          <select id="r-city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
            <option value="">All cities (or profile city)</option>
            {SUPPORTED_CITIES.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="r-cuisine">Cuisine</label>
          <input id="r-cuisine" className="input" value={cuisine} onChange={(e) => setCuisine(e.target.value)} placeholder="e.g. South Indian" />
        </div>
        <div className="field">
          <label htmlFor="r-price">Max price (INR)</label>
          <input id="r-price" type="number" min={50} className="input" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} placeholder="e.g. 350" />
        </div>
        <div className="field">
          <label htmlFor="r-rating">Min rating</label>
          <input id="r-rating" type="number" min={1} max={5} step={0.1} className="input" value={minRating} onChange={(e) => setMinRating(e.target.value)} placeholder="e.g. 4.0" />
        </div>
        <div className="field">
          <label htmlFor="r-eta">Max ETA (min)</label>
          <input id="r-eta" type="number" min={10} max={240} className="input" value={maxEta} onChange={(e) => setMaxEta(e.target.value)} placeholder="e.g. 45" />
        </div>
        <div className="field">
          <label htmlFor="r-sort">Sort by</label>
          <select id="r-sort" className="select" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            <option value="relevance">Relevance</option>
            <option value="rating">Rating</option>
            <option value="eta">Fastest ETA</option>
            <option value="price">Lowest price</option>
          </select>
        </div>
        <label className="row text-sm" style={{ alignSelf: "end", paddingBottom: "0.5rem" }}>
          <input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} />
          Orderable only
        </label>
        <div className="row" style={{ alignSelf: "end" }}>
          <button type="button" onClick={() => void load(1)} className="btn btn-primary btn-sm">Apply filters</button>
          <button type="button" onClick={clearFilters} className="btn btn-secondary btn-sm">Clear</button>
        </div>
      </div>

      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {loading ? (
        <p className="muted">Loading restaurants...</p>
      ) : items.length === 0 ? (
        <div className="card muted">No restaurants matched your current filters.</div>
      ) : (
        <>
          <div className="grid-3">
            {items.map((r) => (
              <Link key={r.id} href={`/restaurants/${r.id}`} className="card card-interactive form-stack" style={{ gap: "0.5rem" }}>
                <div className="row-between">
                  <strong>{r.name}</strong>
                  <span className={r.availability.is_orderable ? "badge badge-green" : "badge badge-red"}>
                    {r.availability.is_orderable ? "Open" : "Closed"}
                  </span>
                </div>
                <p className="muted text-sm">{r.cuisine} · {r.city}</p>
                <div className="row text-xs muted tabular">
                  <span>★ {r.rating.toFixed(1)}</span>
                  {r.eta_minutes !== null && (
                    <span title="Fastest matching dish: travel time plus shortest prep time. Final ETA depends on selected dishes.">
                      · From {r.eta_minutes} min
                    </span>
                  )}
                  <span>· {r.open_hours}</span>
                </div>
                {r.within_profile_budget === true && (
                  <span className="badge badge-green" style={{ width: "fit-content" }}>Within budget</span>
                )}
              </Link>
            ))}
          </div>

          <div className="row-between mt-1">
            <span className="text-xs muted">
              Showing page {page} of {totalPages} ({total} restaurants)
            </span>
            <div className="row">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={page <= 1}
                onClick={() => void load(page - 1)}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={page >= totalPages}
                onClick={() => void load(page + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
