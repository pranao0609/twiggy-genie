"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { authApi, getStoredToken, profileApi, setStoredToken } from "@/lib/api";
import { SUPPORTED_CITIES } from "@/lib/formatters";
import type { AddressResponse, ProfileDiet, ProfileResponse } from "@/lib/types";

export default function ProfilePage() {
  const router = useRouter();
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [addresses, setAddresses] = useState<AddressResponse[]>([]);
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<ProfileDiet>("veg");
  const [allergensInput, setAllergensInput] = useState("");
  const [budget, setBudget] = useState("");
  const [addrLabel, setAddrLabel] = useState("");
  const [addrStreet, setAddrStreet] = useState("");
  const [addrCity, setAddrCity] = useState("Bengaluru");
  const [addrLat, setAddrLat] = useState("");
  const [addrLng, setAddrLng] = useState("");
  const [addressBusy, setAddressBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    Promise.all([profileApi.get(), profileApi.listAddresses()]).then(([p, a]) => {
      if (!p.ok) {
        if (p.statusCode === 401) {
          router.replace("/login");
          return;
        }
        setError(p.message);
        return;
      }
      setProfile(p.data);
      setCity(p.data.city);
      setAddrCity(p.data.city);
      setDiet(p.data.diet);
      setAllergensInput(p.data.allergens.join(", "));
      setBudget(p.data.budget_inr ? String(p.data.budget_inr) : "");
      if (a.ok) setAddresses(a.data);
    });
  }, [router]);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setStatus(null);
    setError(null);
    const allergens = allergensInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const res = await profileApi.update({
      city,
      diet,
      allergens,
      budget_inr: budget ? Number(budget) : null,
    });
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setProfile(res.data);
    setStatus("Profile saved.");
  }

  async function refreshProfileAndAddresses() {
    const [p, a] = await Promise.all([profileApi.get(), profileApi.listAddresses()]);
    if (!p.ok) {
      if (p.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(p.message);
      return;
    }
    setProfile(p.data);
    setCity(p.data.city);
    setAddrCity(p.data.city);
    setDiet(p.data.diet);
    setAllergensInput(p.data.allergens.join(", "));
    setBudget(p.data.budget_inr ? String(p.data.budget_inr) : "");
    if (a.ok) {
      setAddresses(a.data);
    } else if (a.statusCode === 401) {
      router.replace("/login");
    } else {
      setError(a.message);
    }
  }

  async function handleAddAddress(e: FormEvent) {
    e.preventDefault();
    if (addressBusy) return;
    setStatus(null);
    setError(null);
    const latRaw = addrLat.trim();
    const lngRaw = addrLng.trim();
    const lat = Number(latRaw);
    const lng = Number(lngRaw);
    if (!latRaw || !lngRaw || !Number.isFinite(lat) || !Number.isFinite(lng)) {
      setError("Please enter valid latitude and longitude coordinates for this address.");
      return;
    }
    if (lat < -90 || lat > 90 || lng < -180 || lng > 180) {
      setError("Latitude must be between -90 and 90, and longitude between -180 and 180.");
      return;
    }
    setAddressBusy(true);
    const res = await profileApi.createAddress({
      label: addrLabel.trim(),
      street_line: addrStreet.trim(),
      city: addrCity,
      lat,
      lng,
      set_default: addresses.length === 0,
    });
    if (!res.ok) {
      setAddressBusy(false);
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    setAddrLabel("");
    setAddrStreet("");
    setAddrLat("");
    setAddrLng("");
    await refreshProfileAndAddresses();
    setAddressBusy(false);
    setStatus("Address added.");
  }

  async function handleSetDefaultAddress(addressId: string) {
    if (addressBusy || profile?.default_address_id === addressId) return;
    setStatus(null);
    setError(null);
    setAddressBusy(true);
    const res = await profileApi.update({ default_address_id: addressId });
    setAddressBusy(false);
    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    setProfile(res.data);
    setStatus("Default delivery address updated.");
  }

  async function handleDeleteAddress(id: string) {
    if (addressBusy) return;
    setStatus(null);
    setError(null);
    setAddressBusy(true);
    const res = await profileApi.deleteAddress(id);
    if (!res.ok) {
      setAddressBusy(false);
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    await refreshProfileAndAddresses();
    setAddressBusy(false);
    setStatus("Address deleted.");
  }

  async function handleLogout() {
    await authApi.logout();
    setStoredToken(null);
    router.push("/login");
  }

  return (
    <div className="form-stack">
      <div className="row-between">
        <div>
          <h1>Your Profile</h1>
          {profile && <p className="muted text-sm">{profile.email}</p>}
        </div>
        <button type="button" onClick={handleLogout} className="btn btn-secondary btn-sm">
          Logout
        </button>
      </div>

      {error && <div className="alert alert-err" role="alert">{error}</div>}
      {status && <div className="alert alert-ok" role="status">{status}</div>}

      <div className="grid-2">
        <form onSubmit={handleSave} className="card form-stack">
          <h2>Preferences</h2>
          <div className="field">
            <label htmlFor="p-city">City</label>
            <select id="p-city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="p-diet">Diet</label>
            <select id="p-diet" className="select" value={diet} onChange={(e) => setDiet(e.target.value as ProfileDiet)}>
              <option value="veg">Vegetarian</option>
              <option value="jain">Jain</option>
              <option value="eggetarian">Eggetarian</option>
              <option value="nonveg">Non-vegetarian</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="p-allergens">Allergens (comma-separated)</label>
            <input
              id="p-allergens"
              className="input"
              value={allergensInput}
              onChange={(e) => setAllergensInput(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="p-budget">Preferred budget (INR)</label>
            <input
              id="p-budget"
              type="number"
              min={50}
              className="input"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary">Save changes</button>
        </form>

        <div className="card form-stack">
          <h2>Saved Addresses</h2>
          {addresses.length === 0 ? (
            <p className="muted text-sm">No saved addresses yet. City-centroid fallback will be used for ETAs.</p>
          ) : (
            addresses.map((addr) => {
              const isDefault = profile?.default_address_id === addr.id;
              return (
                <div key={addr.id} className="card" style={{ padding: "0.85rem", boxShadow: "none" }}>
                  <div className="row-between">
                    <strong>{addr.label}</strong>
                    <div className="row">
                      {isDefault ? (
                        <span className="badge badge-green">Default</span>
                      ) : (
                        <button
                          type="button"
                          disabled={addressBusy}
                          onClick={() => void handleSetDefaultAddress(addr.id)}
                          className="btn btn-secondary btn-sm"
                        >
                          Set as Default
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={addressBusy}
                        onClick={() => void handleDeleteAddress(addr.id)}
                        className="btn btn-danger btn-sm"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                  <p className="muted text-sm">{addr.street_line}, {addr.city}</p>
                </div>
              );
            })
          )}

          <form onSubmit={handleAddAddress} className="form-stack" style={{ borderTop: "1px solid var(--border)", paddingTop: "0.85rem" }}>
            <h3>Add new address</h3>
            <div className="grid-2">
              <div className="field">
                <label htmlFor="addr-label">Label</label>
                <input id="addr-label" required className="input" value={addrLabel} onChange={(e) => setAddrLabel(e.target.value)} placeholder="Home / Work" />
              </div>
              <div className="field">
                <label htmlFor="addr-city">City</label>
                <select id="addr-city" className="select" value={addrCity} onChange={(e) => setAddrCity(e.target.value)}>
                  {SUPPORTED_CITIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="addr-street">Street address</label>
              <input id="addr-street" required className="input" value={addrStreet} onChange={(e) => setAddrStreet(e.target.value)} placeholder="Street, area, landmark" />
            </div>
            <p className="text-xs muted">
              Enter accurate coordinates for this address (automatic geocoding is not enabled). Without a saved default address, ETA uses the city centroid.
            </p>
            <div className="grid-2">
              <div className="field">
                <label htmlFor="addr-lat">Latitude</label>
                <input id="addr-lat" type="number" step="any" min={-90} max={90} required className="input" value={addrLat} onChange={(e) => setAddrLat(e.target.value)} placeholder="e.g. 17.4435" />
              </div>
              <div className="field">
                <label htmlFor="addr-lng">Longitude</label>
                <input id="addr-lng" type="number" step="any" min={-180} max={180} required className="input" value={addrLng} onChange={(e) => setAddrLng(e.target.value)} placeholder="e.g. 78.3772" />
              </div>
            </div>
            <button type="submit" disabled={addressBusy} className="btn btn-secondary">
              {addressBusy ? "Updating..." : "Add address"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
