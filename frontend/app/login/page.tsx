"use client";

import { AuthStartupNotice } from "@/components/AuthStartupNotice";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { BrandMarkIcon, EyeIcon, EyeOffIcon } from "@/components/Icons";
import { authApi, setStoredToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (loading) return;
    setError(null);
    setLoading(true);
    const res = await authApi.login({ email: email.trim(), password });
    setLoading(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    if (!res.data?.token) {
      setError("Login succeeded but no auth token was returned by the server.");
      return;
    }
    setStoredToken(res.data.token);
    router.push("/genie");
  }

  return (
    <div className="auth-wrap">
      <div className="card" style={{ padding: "2rem 1.8rem" }}>
        <div className="auth-header">
          <BrandMarkIcon className="brand-icon" width={36} height={36} />
          <h1>Welcome back</h1>
          <p className="muted text-sm">Log in to manage your cart, preferences, and orders.</p>
        </div>

        <form onSubmit={handleSubmit} className="form-stack">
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
                autoComplete="current-password"
                required
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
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

          <AuthStartupNotice loading={loading} />
          {error && (
            <div className="alert alert-err" role="alert">
              {error}
            </div>
          )}
          <button type="submit" disabled={loading} className="btn btn-primary btn-lg mt-1">
            {loading ? "Signing in..." : "Log in"}
          </button>
        </form>

        <p className="muted text-sm mt-2" style={{ textAlign: "center" }}>
          New to Twiggy Genie?{" "}
          <Link href="/signup" style={{ color: "var(--accent)", fontWeight: 600 }}>
            Create an account
          </Link>
        </p>
      </div>
    </div>
  );
}
