# Stage 19 — Performance & Reliability Report

**Date:** 2026-12-24
**Target:** Running FastAPI Uvicorn server (`127.0.0.1:8000`) + isolated scratch PostgreSQL `17.7` (`127.0.0.1:5433/twiggy_genie_test`)

## 1. Endpoint Latency Benchmarks

| Endpoint | Requests (`n`) | OK | Errors | Avg (ms) | Median (ms) | P95 (ms) | Max (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /health` | `15` | `15` | `0` | `2.8` | `2.8` | `3.2` | `3.3` |
| `GET /api/restaurants?city=Hyderabad&page_size=10` | `10` | `10` | `0` | `27.3` | `26.6` | `32.6` | `32.6` |
| `GET /api/restaurants/R004/menu` | `10` | `10` | `0` | `16.6` | `16.7` | `18.2` | `18.2` |
| `GET /api/cart` | `10` | `10` | `0` | `12.1` | `10.3` | `30.0` | `30.0` |
| `GET /api/orders` | `10` | `10` | `0` | `11.2` | `9.7` | `22.0` | `22.0` |

## 2. LLM & Evaluation Latency

- **Live Groq `openai/gpt-oss-120b` (10 probes):** avg `1298 ms`, median `1305 ms`, P95 `1698 ms`, max `1698 ms`.
- **Stage 18 deterministic evaluation (`eval_20261224T072809Z_d49968`, 40 scenarios):** avg `214.51 ms`, median `217.97 ms`, P95 `270.77 ms`, `0` failed tool calls, `0` retries.

## 3. Observations

- Zero HTTP errors (`0%` error rate) across all 55 benchmark requests.
- Commerce and read endpoints consistently respond well under `35 ms` locally.
- Concurrency race (`2` simultaneous high-value order placements) cleanly serialized to `[201, 409]` with zero duplicate orders.
