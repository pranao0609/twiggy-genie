# Twiggy Genie — Demo Walkthrough & Architecture Guide

A crisp 5-minute walkthrough script for evaluators and reviewers.

## 1. Architecture at a Glance
- **Frontend:** Next.js `15.5.31` (App Router, warm food-commerce design system, zero secrets in client bundle).
- **Backend:** FastAPI modular monolith (shared service layer for REST **and** MCP).
- **Database:** PostgreSQL 17/18 (SQLAlchemy 2.x, Alembic head `0005_extend_user_preferences`, `120` restaurants, `3,000` dishes, `40` intents).
- **MCP Server:** Official Python MCP SDK, Streamable HTTP at `/mcp/`, Bearer JWT auth, **exact 8 tools**:
  `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Agent & LLM:** LangGraph multi-turn workflow using **Groq (`openai/gpt-oss-120b`)** with automatic deterministic fallback (note: OpenAI/Gemini were intentionally removed in Stage 12 to keep a single fast provider with zero-dependency fallback).
- **Safety Engine:** Deterministic server-side enforcement for Vegetarian / Jain / Eggetarian / Non-Veg, allergens + empty-metadata fail-closed checks, persistent explicit total budgets (`quantity × price`), prompt-injection stripping, single-use confirmation IDs, and extra REST-only high-value approval (`> ₹2,000`).

## 2. Live 5-Minute Walkthrough Script

1. **Landing & Onboarding (`/`, `/signup`, `/onboarding`)**
   - Show the commercial storefront, cuisine discovery, and dietary/allergen profile setup.
2. **Restaurant Discovery & Safety (`/restaurants`, `/restaurants/R004`)**
   - Show live availability, ETAs, and blocked non-compliant dishes for a vegetarian/Jain user.
3. **Genie Multi-Turn Ordering + Budget Persistence (`/genie`)**
   - Prompt: `Find paneer biryani under 400` → shows eligible safe dishes (no auto-add).
   - Prompt: `select 1` → adds dish, updates Cart badge live, **preserves the ₹400 budget across turns**.
   - Prompt: `make it 2` → safely blocked because `2 × price > ₹400` (cart unchanged!).
   - Prompt: `Preview my order` → generates authoritative single-use confirmation preview.
   - Prompt: `Maybe later` → safely refused (**0 orders placed**).
   - Prompt: `Yes, place it` → places **exactly 1 order**, resets cart, links to live tracking.
4. **Hinglish & Hindi Support (`/genie`)**
   - Prompt: `Mujhe paneer tikka chahiye` → understands Hinglish, shows safe options (no auto-add).
   - Prompt: `मुझे एक पनीर बिरयानी चाहिए।` → normalizes Devanagari entity to English `paneer biryani`.
   - Prompt: `ऑर्डर मत करो` → safely blocks order placement.
5. **Live Order Tracking SSE (`/orders/[id]`)**
   - Show authenticated SSE stream (`Live` badge), 5-stage lifecycle stepper, and timeline.
6. **High-Value (`> ₹2,000`) & External MCP Verification**
   - Fixture: `R004` / `D0076` × 10 = `₹3,430` → requires separate REST approval at `POST /api/orders/high-value-approval`.
   - Connect MCP Inspector (`Streamable HTTP` → `/mcp/`, `Authorization: Bearer <EVAL_TOKEN>`) → verify exact 8 tools, auth rejection (`401`), confirmation reuse rejection (`CONFIRMATION_ALREADY_USED`), and cross-user isolation (`ORDER_NOT_FOUND`).

## 3. Verified Baseline Links & Metrics
- **GitHub Repository:** https://github.com/pranao0609/twiggy-genie
- **Database (Neon Free):** Migrated to `0005_extend_user_preferences`, `120` restaurants, `3,000` dishes, `0` orphans (`9.21 MB` / `1.80%` of free tier).
- **Render Free Backend & Vercel Hobby Frontend:** Blueprints ready ([`render.free.yaml`](../render.free.yaml), [`frontend/vercel.json`](../frontend/vercel.json)); live URLs to be added once deployed.
- **Stage 18 Deterministic Evaluation:** `40/40` (`100.00%`), `0.00%` violations, `15/15` adversarial passed.
- **Live Groq Verification:** `7/7` browser turns correlated in FastAPI logs as `llm:groq` (`openai/gpt-oss-120b`).
