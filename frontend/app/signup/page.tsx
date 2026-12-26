"use client";

import { AuthStartupNotice } from "@/components/AuthStartupNotice";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { BrandMarkIcon, EyeIcon, EyeOffIcon } from "@/components/Icons";
import { authApi, setStoredToken } from "@/lib/api";
import { SUPPORTED_CITIES } from "@/lib/formatters";
import type { ProfileDiet } from "@/lib/types";

export default function SignupPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<ProfileDiet>("veg");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (loading) return;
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
    if (!res.data?.token) {
      setError("Account created but no auth token was returned by the server.");
      return;
    }
    setStoredToken(res.data.token);
    router.push("/onboarding");
  }

  return (
    <div className="auth-wrap" style={{ maxWidth: 490 }}>
      <div className="card" style={{ padding: "2rem 1.8rem" }}>
        <div className="auth-header">
          <BrandMarkIcon className="brand-icon" width={36} height={36} />
          <h1>Create your account</h1>
          <p className="muted text-sm">Personalize your dining profile for safer, faster ordering.</p>
        </div>

        <form onSubmit={handleSubmit} className="form-stack">
          <div className="field">
            <label htmlFor="fullName">Full name</label>
            <input
              id="fullName"
              autoComplete="name"
              className="input"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Your name"
            />
          </div>
          <div className="field">
            <label htmlFor="email">Email address</label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              required
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div className="input-password-wrap">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={8}
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
              />
              <button
                type="button"
                className="password-toggle-btn"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOffIcon width={17} height={17} /> : <EyeIcon width={17} height={17} />}
              </button>
            </div>
          </div>
          <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
            <div className="field">
              <label htmlFor="city">City</label>
              <select id="city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
                {SUPPORTED_CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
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
          <AuthStartupNotice loading={loading} />
          {error && (
            <div className="alert alert-err" role="alert">
              {error}
            </div>
          )}
          <button type="submit" disabled={loading} className="btn btn-primary btn-lg mt-1">
            {loading ? "Creating account..." : "Create account"}
          </button>
        </form>

        <p className="muted text-sm mt-2" style={{ textAlign: "center" }}>
          Already have an account?{" "}
          <Link href="/login" style={{ color: "var(--accent)", fontWeight: 600 }}>
            Log in
          </Link>
        </p>
      </div>
    </div>
  );
}
