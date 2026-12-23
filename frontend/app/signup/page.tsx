"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { authApi, setStoredToken } from "@/lib/api";
import { SUPPORTED_CITIES } from "@/lib/formatters";
import type { ProfileDiet } from "@/lib/types";

export default function SignupPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<ProfileDiet>("veg");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    const res = await authApi.signup({
      email: email.trim(),
      password,
      full_name: fullName.trim() || undefined,
      city,
      diet,
      allergens: [],
    });
    setLoading(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    if (!res.data.token) {
      setError("Account created but no auth token was returned by the server.");
      return;
    }
    setStoredToken(res.data.token);
    router.push("/onboarding");
  }

  return (
    <div style={{ maxWidth: 460, margin: "2rem auto" }} className="card">
      <h1>Create your account</h1>
      <p className="muted text-sm mb-2">Start ordering safely with personalized dietary guardrails.</p>

      {error && <div className="alert alert-err mb-2" role="alert">{error}</div>}

      <form onSubmit={handleSubmit} className="form-stack">
        <div className="field">
          <label htmlFor="fullName">Full name</label>
          <input id="fullName" className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" required className="input" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            required
            minLength={8}
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="city">City</label>
            <select id="city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="diet">Diet</label>
            <select id="diet" className="select" value={diet} onChange={(e) => setDiet(e.target.value as ProfileDiet)}>
              <option value="veg">Vegetarian</option>
              <option value="jain">Jain</option>
              <option value="eggetarian">Eggetarian</option>
              <option value="nonveg">Non-vegetarian</option>
            </select>
          </div>
        </div>
        <button type="submit" disabled={loading} className="btn btn-primary">
          {loading ? "Creating account..." : "Sign up"}
        </button>
      </form>

      <p className="muted text-sm mt-2">
        Already have an account? <Link href="/login" style={{ color: "var(--accent)", fontWeight: 600 }}>Log in</Link>
      </p>
    </div>
  );
}
