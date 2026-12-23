import Link from "next/link";

export default function HomePage() {
  return (
    <div>
      <section className="hero-section">
        <span className="badge badge-green">YOUR PERSONAL AI FOOD ASSISTANT</span>
        <h1 className="hero-title">Order safely with conversation, backed by real guardrails.</h1>
        <p className="hero-subtitle">
          Twiggy Genie pairs a LangGraph multi-turn assistant and an eight-tool remote MCP server with
          deterministic dietary, allergen, budget, and confirmation protections.
        </p>
        <div className="row mt-1">
          <Link href="/genie" className="btn btn-primary">
            Start ordering with Genie
          </Link>
          <Link href="/restaurants" className="btn btn-secondary">
            Explore restaurants
          </Link>
        </div>
      </section>

      <section className="grid-3 mt-2">
        <div className="card">
          <h3>Multi-turn Genie Chat</h3>
          <p className="muted text-sm mt-1">
            Search dishes, compare milder or cheaper options, modify quantities, and confirm orders naturally.
          </p>
        </div>
        <div className="card">
          <h3>Allergen & Diet Guardrails</h3>
          <p className="muted text-sm mt-1">
            Server-side enforcement for Veg, Jain, Eggetarian, Non-Veg, fish heuristics, and unknown allergen metadata.
          </p>
        </div>
        <div className="card">
          <h3>Verified Confirmations</h3>
          <p className="muted text-sm mt-1">
            Every order requires an explicit preview confirmation — and orders above ₹2,000 require separate approval.
          </p>
        </div>
      </section>

      <section className="card mt-3">
        <h2 className="mb-1">How it works</h2>
        <div className="grid-3 mt-2">
          <div>
            <strong>1. Set your profile</strong>
            <p className="muted text-sm mt-1">Save your city, diet, allergens, and preferred budget.</p>
          </div>
          <div>
            <strong>2. Chat or browse</strong>
            <p className="muted text-sm mt-1">Discover verified restaurants and build a server-priced cart.</p>
          </div>
          <div>
            <strong>3. Confirm & track</strong>
            <p className="muted text-sm mt-1">Approve the live preview explicitly and track every order stage.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
