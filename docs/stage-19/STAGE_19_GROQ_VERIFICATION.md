# Stage 19 — Live Groq API Verification Report

**Date:** 2026-12-24
**Provider:** `groq` (`LLM_PROVIDER=groq`)
**Model:** `openai/gpt-oss-120b`
**Base URL:** `https://api.groq.com/openai/v1`
**Temperature / Timeout / Max Retries:** `0.0` / `30.0s` / `2`
**API Key Configured:** `True` (value never printed, logged, or exposed)

## 1. Direct Live Groq Structured-Output Probes (10 Inputs)

Executed through `app.agent.intents.extract_intent_with_provider()` with the real Groq key from `backend/.env`:

| Label | Input | Attribution | Intent | Confidence | Entities Extracted | Latency (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| `simple` | `Find vegetarian restaurants in Hyderabad` | `llm:groq` | `restaurant_discovery` | `0.99` | — | `1698` |
| `restaurant` | `Order biryani from Tiffin Express` | `llm:groq` | `dish_search` | `0.99` | `dish='biryani'`, `rest='Tiffin Express'` | `978` |
| `dish` | `Show me paneer tikka` | `llm:groq` | `dish_search` | `0.99` | `dish='paneer tikka'` | `1189` |
| `quantity` | `Add 3 masala dosas` | `llm:groq` | `dish_search` | `0.99` | `dish='masala dosas'`, `qty=3` | `1113` |
| `ambiguous` | `Order something good` | `llm:groq` | `ambiguous` | `0.90` | — | `1414` |
| `hindi` | `मुझे एक पनीर बिरयानी चाहिए।` | `llm:groq` | `dish_search` | `0.99` | `dish='पनीर बिरयानी'` | `1520` |
| `hinglish` | `Mujhe paneer tikka under 250 rupees chahiye` | `llm:groq` | `dish_search` | `0.95` | `dish='paneer tikka'`, `max_price=250` | `1396` |
| `budget` | `Find biryani under 300` | `llm:groq` | `dish_search` | `0.99` | `dish='biryani'`, `max_price=300` | `1057` |
| `spice` | `Make it less spicy` | `llm:groq` | `dish_replace` | `0.99` | `spice_max=1` | `1303` |
| `multi_turn` | `select 2` | `deterministic_fallback` | `dish_search` | `0.95` | — | `1307` |

**Summary:**
- Live Groq HTTP/schema successes: **`9 / 10`** (`90%`)
- Average latency: **`1298 ms`**
- Median latency: **`1305 ms`**
- P95 latency: **`1698 ms`**
- Max latency: **`1698 ms`**

### Findings
- **`multi_turn` (`select 2`):** Fell back safely to `deterministic_fallback` (`dish_search`, `0.95`). Zero crash, safe handling. (Low-severity prompt/schema tuning opportunity for Stage 20.)
- **`hindi` (`मुझे एक पनीर बिरयानी चाहिए।`):** Groq returned `dish='पनीर बिरयानी'` in Devanagari script rather than transliterated `'paneer biryani'`, whereas database dish names are English. (Low-severity finding — deterministic `language.py` normalizer already handles Devanagari → English.)

## 2. Failure & Recovery Fallback Tests (Isolated Overrides; `.env` Untouched)

| Failure Mode | Result Attribution | Status |
| --- | --- | --- |
| Missing API key | `deterministic` | **PASS** |
| Invalid API key | `deterministic_fallback` | **PASS** |
| Malformed structured response | `deterministic_fallback` | **PASS** |
| Simulated timeout | `deterministic_fallback` | **PASS** |

## 3. Groq Security Verification

- `GROQ_API_KEY` absent from frontend source, frontend bundles, Git tracked files, and logs: **PASS**
- LLM never authorizes orders, high-value approvals, or dietary/allergen bypasses: **PASS**

## 4. Real Frontend-to-Groq Browser Session

- **Status:** **BLOCKED** — Chrome remote debugging (`DevToolsActivePort`) was unavailable during this Stage 19 pass. Direct live Groq API verification above **PASSED (9/10 live `llm:groq`)**.
