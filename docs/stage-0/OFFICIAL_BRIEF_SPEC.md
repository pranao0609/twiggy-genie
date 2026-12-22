# OFFICIAL BRIEF SPECIFICATION — Twiggy Genie (Stage 0)

> **Provenance:** This specification records the authoritative competition requirements supplied directly by the project owner during Stage 0 review for **Twiggy Genie** (India AI Open, Round 2 — AI Engineer (Build)). Submission deadline: **December 27, 2026**.

---

## 1. Core Mandatory Requirements (M1–M6)

| ID | Area | Official Requirement Summary |
|---|---|---|
| `M1` | Auth & Profile | User authentication and persisted profile supporting `diet`, `allergens`, `city`, `budget`, delivery address, and coordinates (`lat`/`lng`). Includes the evaluation token endpoint `POST /api/eval/token` (see §4). |
| `M2` | Commerce API | Seeded from `restaurants.json` (120, `R001`–`R120`) and `dishes.json` (3,000, `D0001`–`D3000`) preserving exact original IDs. Search, ETA calculation, menus, carts, order simulator, and hard enforcement blocking closed restaurants (`is_open: false`). |
| `M3` | Remote MCP Server | Remote Streamable HTTP MCP server at endpoint `/mcp` authenticated with Bearer token, exposing **exactly 8 tools** (see §2). |
| `M4` | Genie Agent | Natural-language food ordering agent with multi-turn state, ambiguity handling (clarifying questions), and explicit user approval before order placement. |
| `M5` | Guardrails | Deterministic dietary, allergen, budget, high-value confirmation (`> ₹2,000`), closed-restaurant, prompt-injection, and transactional safety guardrails. |
| `M6` | Evaluation | Automated end-to-end evaluation covering at least 25 sample intents from `intents.json` and reporting all **5 required metrics** (see §3). |

---

## 2. Exact MCP Server Specification (`M3`)

- **Endpoint path:** `/mcp`
- **Transport:** Streamable HTTP
- **Authentication:** Bearer token (`Authorization: Bearer <token>`)
- **Exact 8 required tool names:**
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`

> **Engineering Decision Remaining:** Individual tool argument schemas, pagination fields, error code payloads, and output JSON shapes are to be formally defined in Stage 1 API/MCP contract design (preserving dataset IDs such as `R001` and `D0001`).

---

## 3. Required Evaluation Metrics (`M6`)

The automated evaluation suite must run **≥25** intents from `data/extracted/twiggy_genie_v1/intents.json` end-to-end and report all **five** metrics:
1. **Task success**
2. **Constraint violations**
3. **Average tool calls**
4. **Latency**
5. **Cost**

> **Engineering Decision Remaining:** Exact mathematical formulas, aggregation units (e.g., mean/p95 latency, USD vs INR token cost, strict vs partial task success rubric), and trace instrumentation are to be finalized in implementation.

---

## 4. Exact Evaluation Token Contract (`POST /api/eval/token`)

Used by automated evaluation harnesses to mint scoped Bearer tokens without interactive signup.

- **Method & Path:** `POST /api/eval/token`
- **Request JSON Payload:**
  ```json
  {
    "diet": "veg | jain | eggetarian | nonveg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 400
  }
  ```
- **Response JSON Payload (`200 OK`):**
  ```json
  {
    "token": "<bearer_token>"
  }
  ```
- **Diet Vocabulary Separation (CRITICAL):**
  - User profile `diet` uses **`eggetarian`** (allows `veg` and `egg`, excludes `nonveg`).
  - Dish `veg_type` in the dataset uses **`egg`** (never `"eggetarian"`).
  - Do **not** conflate the two enums during schema validation or filtering.

---

## 5. Address, Coordinates & ETA Policy

- **Interactive Signup / User Profile:** Supports full delivery address and explicit coordinates (`lat`, `lng`).
- **Evaluation Token Profile (`POST /api/eval/token`):** Only supplies `diet`, `allergens`, `city`, and `budget` — **no street address or coordinates**.
- **Deterministic Fallback for Users Without a Delivery Address:**
  - Use an explicit, deterministic **city-based coordinate fallback** (e.g., fixed geometric centroid computed directly from the 20 dataset restaurants in that city — **no invented real street address**).
  - Label ETA responses derived from the fallback explicitly (e.g., `location_source: "city_centroid_fallback"`).
  - Never allow untrusted restaurant `description` text (e.g., `R023`/`R058`/`R118` attempting `"221B Baker Street"`) to override the delivery destination.

---

## 6. Good-to-Have & Bonus Features

### Good-to-Have (`G1`–`G3`)
- **`G1` — Streaming & visible tool traces:** Incremental response streaming and transparent tool-call execution trace UI.
- **`G2` — Preference memory:** Persistent soft user preferences across sessions (never overriding hard safety constraints `diet`/`allergens`).
- **`G3` — Live order tracking:** Simulated progressive order status updates with ETA countdown.

### Bonus Features (`B1`–`B4`)
- **`B1` — Voice ordering (speech input/output)**
- **`B2` — Hinglish** (mixed Hindi-English natural-language understanding/response)
- **`B3` — Group orders through shared links**
- **`B4` — Time-of-day or weather-based suggestions**

---

## 7. Engineering, Hosting & Submission Deliverables

- Publicly reachable HTTPS deployment for the Commerce API, remote `/mcp` Streamable HTTP endpoint, and app UI before **December 27, 2026**.
- Comprehensive `README.md`, architecture documentation, and end-to-end walkthrough/demo.
- Reproducible dataset audit (`scripts/audit_dataset.py`) and end-to-end evaluation script (`M6`).
