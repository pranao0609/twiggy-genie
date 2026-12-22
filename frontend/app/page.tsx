import { BackendStatusCard } from "@/components/BackendStatusCard";

export default function HomePage() {
  return (
    <main className="page-shell">
      <div className="content-wrap">
        <header className="hero">
          <span className="badge">India AI Open &middot; Round 2</span>
          <h1 className="brand-title">Twiggy Genie</h1>
          <p className="brand-tagline">
            An MCP-native, AI-powered food-ordering assistant designed with strict dietary,
            allergen, budget, and transactional guardrails.
          </p>
        </header>

        <BackendStatusCard />

        <section className="stage-grid" aria-label="Platform foundation">
          <article className="info-card">
            <h3>Stage 2 Foundation</h3>
            <p>
              FastAPI backend, PostgreSQL schema with Alembic migrations, Argon2id authentication,
              user profiles, and isolated evaluation tokens are ready.
            </p>
          </article>
          <article className="info-card">
            <h3>Next: Genie &amp; MCP</h3>
            <p>
              This workspace is prepared for upcoming catalog search, cart preview, Streamable
              HTTP MCP tools, and multi-turn Genie agent streaming.
            </p>
          </article>
        </section>
      </div>
    </main>
  );
}
