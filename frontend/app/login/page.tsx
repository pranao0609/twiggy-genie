"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { authApi, setStoredToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    const res = await authApi.login({ email: email.trim(), password });
    setLoading(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    if (!res.data.token) {
      setError("Login succeeded but no auth token was returned by the server.");
      return;
    }
    setStoredToken(res.data.token);
    router.push("/genie");
  }

  return (
    <div style={{ maxWidth: 440, margin: "2.5rem auto" }} className="card">
      <h1>Welcome back</h1>
      <p className="muted text-sm mb-2">Log in to continue ordering with Twiggy Genie.</p>

      {error && <div className="alert alert-err mb-2" role="alert">{error}</div>}

      <form onSubmit={handleSubmit} className="form-stack">
        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            required
            className="input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
          />
        </div>

        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            required
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
          />
        </div>

        <button type="submit" disabled={loading} className="btn btn-primary">
          {loading ? "Signing in..." : "Log in"}
        </button>
      </form>

      <p className="muted text-sm mt-2">
        New here? <Link href="/signup" style={{ color: "var(--accent)", fontWeight: 600 }}>Create an account</Link>
      </p>
    </div>
  );
}
