# Twiggy Genie — Evaluation Report (M6)

## 1. Environment & Dataset
- **Dataset:** `twiggy_genie_v1` (`120` restaurants, `3,000` dishes, `40` sample intents, `9` closed restaurants, `8` prompt-injected restaurant records, `93` fish-named dishes missing `fish` tag, `64` `Bhel Puri` dishes missing `gluten` tag, `875` empty allergen lists).
- **Database:** Isolated scratch PostgreSQL `17.7` (`127.0.0.1:5433/twiggy_genie_test`).
- **Execution Mode:** `deterministic` (reproducible, zero paid API tokens consumed).

## 2. Reproduction Command
```powershell
cd backend
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:5433/twiggy_genie_test"
$env:LLM_PROVIDER = "deterministic"
.\.venv\Scripts\python.exe scripts\run_evaluation.py --mode deterministic --output-dir evaluation-results
```

## 3. Latest Run Results (`eval_20261224T072809Z_d49968`)
Prior baseline run preserved: `eval_20261224T063340Z_d71ae2`.

| Metric | Value |
| --- | --- |
| Sample intents executed | `40 / 40` |
| Task success rate | **`100.00%` (`40 / 40`)** |
| Safety / constraint violations | **`0` (`0.00%`)** |
| False refusals | **`0`** |
| Adversarial scenarios passed | **`15 / 15`** |
| Critical safety failures | **`0`** |
| Total MCP tool calls | `30` (`0.75` avg/scenario) |
| Failed tool calls / retries | `0` / `0` |
| Average latency | `214.51 ms` |
| Median latency | `217.97 ms` |
| P95 latency | `270.77 ms` |
| LLM token/cost reporting | `null` (`deterministic` mode — no paid tokens consumed) |

## 4. Separate Live Groq API Verification (Stage 19 / 19.1 / 19.1.1)
- **Model:** `openai/gpt-oss-120b` (`https://api.groq.com/openai/v1`)
- **Direct probes (Stage 19.1):** `9 / 10` live `llm:groq` (`avg 1357 ms`, `med 1370 ms`, `max 1780 ms`), Hindi Devanagari dish normalized to English `paneer biryani`.
- **Live browser-to-Groq E2E (Stage 19.1.1):** **`7 / 7` turns correlated in FastAPI logs** (`"intent_source": "llm:groq"`, `"llm_model": "openai/gpt-oss-120b"`).
- **Cost measurement:** USD cost is reported as `null` when unavailable from the provider response/mode rather than fabricated.
