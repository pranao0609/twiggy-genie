# Stage 13 — Twiggy Genie Frontend Architecture

## Stack & Structure
- **Framework:** Next.js 15.2.8 (App Router), React 19, TypeScript 5.7 (zero additional npm packages required).
- **Layout:** `frontend/app/` (routes), `frontend/components/` (reusable UI), `frontend/lib/` (types, formatters, API client).
- **Design System:** Light theme (`#faf9f6` warm off-white canvas, `#1c1917` deep charcoal typography, `#16a34a` fresh emerald accent), pure CSS custom properties in `app/globals.css`.

## Routes
| Route | Auth | Purpose |
| :--- | :--- | :--- |
| `/` | Public | Landing page, hero, CTAs, feature highlights |
| `/login` | Public | Email/password login (`POST /api/auth/login`) |
| `/signup` | Public | Account signup (`POST /api/auth/signup`) → `/onboarding` |
| `/onboarding` | Auth | City, diet, allergens, budget, default address |
| `/profile` | Auth | Profile editor, address manager, logout (`POST /api/auth/logout`) |
| `/genie` | Auth | Multi-turn LangGraph Genie chat + tool trace + inline preview/confirmation |
| `/restaurants` | Optional | Restaurant discovery with search and filters |
| `/restaurants/[id]` | Optional | Menu with dietary/Jain/spice/allergen badges + Add to Cart |
| `/cart` | Auth | Backend-synchronized cart, qty/remove, pricing breakdown |
| `/orders/preview` | Auth | Authoritative preview, explicit HV approval (`> ₹2,000`), explicit confirmation |
| `/orders` | Auth | Paginated order history |
| `/orders/[id]` | Auth | Order detail, timeline, cancel (`PLACED`/`ACCEPTED`), bounded live polling |

## Security Architecture
- Bearer JWT stored in `sessionStorage` (never hardcoded, cleared on logout or tab close, cleared on HTTP 401).
- `high_value_approval_token` is held **exclusively in React component memory** — never persisted in `localStorage` or `sessionStorage`.
- All prices, totals, dietary/allergen checks, confirmations, and order statuses come strictly from the backend API.
- Restaurant descriptions are rendered strictly as escaped React text (never `dangerouslySetInnerHTML`).
