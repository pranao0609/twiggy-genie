import Link from "next/link";
import {
  ArrowRightIcon,
  CheckCircleIcon,
  ClockIcon,
  SearchIcon,
  ShieldCheckIcon,
  SparkIcon,
} from "@/components/Icons";

const POPULAR_CATEGORIES = [
  { label: "South Indian", href: "/restaurants?cuisine=South+Indian" },
  { label: "North Indian", href: "/restaurants?cuisine=North+Indian" },
  { label: "Biryani", href: "/restaurants?cuisine=Biryani" },
  { label: "Chinese", href: "/restaurants?cuisine=Chinese" },
  { label: "Street Food", href: "/restaurants?cuisine=Street+Food" },
  { label: "Desserts", href: "/restaurants?cuisine=Desserts" },
  { label: "Healthy", href: "/restaurants?cuisine=Healthy" },
  { label: "Seafood", href: "/restaurants?cuisine=Seafood" },
];

export default function HomePage() {
  return (
    <div className="form-stack" style={{ gap: "2rem" }}>
      <section className="hero-panel">
        <div className="form-stack" style={{ gap: "1.1rem" }}>
          <span className="hero-eyebrow">
            <SparkIcon width={14} height={14} />
            Personal food ordering
          </span>
          <h1 className="hero-title">Good food, matched to your diet and budget.</h1>
          <p className="hero-subtitle">
            Browse local kitchens or tell Genie what you feel like eating. Every dish is checked
            against your dietary preferences, allergens, and delivery availability before you
            confirm checkout.
          </p>
          <div className="row mt-1">
            <Link href="/restaurants" className="btn btn-primary btn-lg">
              <span>Explore restaurants</span>
              <ArrowRightIcon width={17} height={17} />
            </Link>
            <Link href="/genie" className="btn btn-secondary btn-lg">
              <SparkIcon width={17} height={17} />
              <span>Order with Genie</span>
            </Link>
          </div>
        </div>

        <div className="hero-preview-card" aria-label="Ordering highlights">
          <div className="row-between">
            <strong className="text-sm">Built for confident checkout</strong>
            <span className="badge badge-green">Verified</span>
          </div>
          <div className="hero-sample-row">
            <span className="row" style={{ gap: "0.5rem" }}>
              <ShieldCheckIcon width={17} height={17} style={{ color: "var(--ok)" }} />
              <span>Diet &amp; allergen checks</span>
            </span>
            <span className="badge badge-neutral">Active</span>
          </div>
          <div className="hero-sample-row">
            <span className="row" style={{ gap: "0.5rem" }}>
              <SearchIcon width={17} height={17} style={{ color: "var(--accent)" }} />
              <span>English, Hinglish &amp; Hindi</span>
            </span>
            <span className="badge badge-accent">Supported</span>
          </div>
          <div className="hero-sample-row">
            <span className="row" style={{ gap: "0.5rem" }}>
              <CheckCircleIcon width={17} height={17} style={{ color: "var(--ok)" }} />
              <span>Explicit order confirmation</span>
            </span>
            <span className="badge badge-neutral">Required</span>
          </div>
          <div className="hero-sample-row">
            <span className="row" style={{ gap: "0.5rem" }}>
              <ClockIcon width={17} height={17} style={{ color: "var(--accent)" }} />
              <span>Live order status updates</span>
            </span>
            <span className="badge badge-accent">Real time</span>
          </div>
        </div>
      </section>

      <section className="form-stack" style={{ gap: "0.9rem" }}>
        <div className="row-between">
          <h2>Browse by cuisine</h2>
          <Link href="/restaurants" className="text-sm" style={{ color: "var(--accent)", fontWeight: 600 }}>
            View all restaurants
          </Link>
        </div>
        <div className="grid-4">
          {POPULAR_CATEGORIES.map((cat) => (
            <Link key={cat.label} href={cat.href} className="category-chip">
              <span>{cat.label}</span>
              <ArrowRightIcon width={15} height={15} />
            </Link>
          ))}
        </div>
      </section>

      <section className="grid-3">
        <div className="card form-stack" style={{ gap: "0.6rem" }}>
          <span className="icon-box">
            <SparkIcon width={19} height={19} />
          </span>
          <h3>Conversational ordering</h3>
          <p className="muted text-sm">
            Ask for a dish, a budget cap, milder spice, or meal ideas for breakfast, lunch, snacks,
            dinner, or late night.
          </p>
        </div>
        <div className="card form-stack" style={{ gap: "0.6rem" }}>
          <span className="icon-box icon-box-ok">
            <ShieldCheckIcon width={19} height={19} />
          </span>
          <h3>Transparent dietary checks</h3>
          <p className="muted text-sm">
            Supports Vegetarian, Jain, Eggetarian, and Non-Veg profiles with strict allergen
            exclusion and clear metadata flags.
          </p>
        </div>
        <div className="card form-stack" style={{ gap: "0.6rem" }}>
          <span className="icon-box">
            <ClockIcon width={19} height={19} />
          </span>
          <h3>Clear pricing &amp; tracking</h3>
          <p className="muted text-sm">
            Review itemized subtotals, delivery fees, taxes, and ETAs before confirming — then
            follow every delivery milestone live.
          </p>
        </div>
      </section>

      <section className="card">
        <h2 className="mb-2">How ordering works</h2>
        <div className="grid-3">
          <div>
            <span className="step-index">1</span>
            <h3>Set your preferences</h3>
            <p className="muted text-sm mt-1">
              Save your delivery city, addresses, dietary profile, allergens, and optional budget.
            </p>
          </div>
          <div>
            <span className="step-index">2</span>
            <h3>Discover &amp; build cart</h3>
            <p className="muted text-sm mt-1">
              Explore menus directly or chat with Genie to compare safe dishes and add items.
            </p>
          </div>
          <div>
            <span className="step-index">3</span>
            <h3>Confirm &amp; track live</h3>
            <p className="muted text-sm mt-1">
              Approve your live order preview explicitly. Orders above ₹2,000 require an extra
              approval step for protection.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
