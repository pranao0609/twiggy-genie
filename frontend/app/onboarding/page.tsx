"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { getStoredToken, profileApi } from "@/lib/api";
import { SUPPORTED_CITIES } from "@/lib/formatters";
import type { ProfileDiet } from "@/lib/types";

export default function OnboardingPage() {
  const router = useRouter();
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<ProfileDiet>("veg");
  const [allergensInput, setAllergensInput] = useState("");
  const [budget, setBudget] = useState("500");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    profileApi.get().then((res) => {
      if (res.ok) {
        setCity(res.data.city);
        setDiet(res.data.diet);
        setAllergensInput(res.data.allergens.join(", "));
        if (res.data.budget_inr) setBudget(String(res.data.budget_inr));
      }
    });
  }, [router]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    const allergens = allergensInput
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean);
    const res = await profileApi.update({
      city,
      diet,
      allergens,
      budget_inr: budget ? Number(budget) : null,
    });
    setSaving(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    router.push("/genie");
  }

  return (
    <div style={{ maxWidth: 520, margin: "2rem auto" }} className="card">
      <h1>Personalize your food profile</h1>
      <p className="muted text-sm mb-2">
        Twiggy Genie enforces your dietary and allergen preferences on every order server-side.
      </p>
      {error && <div className="alert alert-err mb-2" role="alert">{error}</div>}
      <form onSubmit={handleSubmit} className="form-stack">
        <div className="field">
          <label htmlFor="city">Delivery city</label>
          <select id="city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
            {SUPPORTED_CITIES.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="diet">Dietary preference</label>
          <select id="diet" className="select" value={diet} onChange={(e) => setDiet(e.target.value as ProfileDiet)}>
            <option value="veg">Vegetarian</option>
            <option value="jain">Jain</option>
            <option value="eggetarian">Eggetarian</option>
            <option value="nonveg">Non-vegetarian</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="allergens">Allergens (comma-separated, e.g. peanut, dairy, fish)</label>
          <input
            id="allergens"
            className="input"
            value={allergensInput}
            onChange={(e) => setAllergensInput(e.target.value)}
            placeholder="peanut, gluten"
          />
        </div>
        <div className="field">
          <label htmlFor="budget">Preferred soft budget (INR)</label>
          <input
            id="budget"
            type="number"
            min={50}
            className="input"
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
          />
        </div>
        <button type="submit" disabled={saving} className="btn btn-primary">
          {saving ? "Saving..." : "Save and start ordering"}
        </button>
      </form>
    </div>
  );
}
