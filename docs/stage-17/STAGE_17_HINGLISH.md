# Stage 17 — Hinglish & Hindi (Devanagari) Language Support

## Overview

`backend/app/agent/language.py` provides deterministic, dependency-free multilingual support for:

- **English** (`en`)
- **Hindi in Devanagari script** (`hi`)
- **Roman Hinglish** (`hinglish`)
- **Mixed Hindi-English** (`mixed`)

## Detection Rules

`detect_language(message)`:

1. Detects Devanagari Unicode range (`\u0900-\u097F`).
   - If 2+ Latin words are also present → `mixed`.
   - Otherwise → `hi`.
2. Counts strong Roman Hinglish markers (e.g., `mujhe`, `chahiye`, `karni`, `karo`, `mera`, `shaam`, `subah`, `khau`, `dikhao`, `sasta`, `hata`, `haan`, `theek`, `nahi`) and secondary markers (`ek`, `do`, `teen`, `mein`, `andar`, `kam`, `mat`, `kya`, `hai`).
   - If `strong_hits >= 1` or `secondary_hits >= 2`:
     - Predominantly English sentence with a single Hinglish marker → `mixed`.
     - Otherwise → `hinglish`.
3. Otherwise → `en`.

## Normalization Rules

`normalize_multilingual_text(message)` maps common Devanagari and Roman Hinglish ordering phrases into canonical intent phrasing while:

- Preserving restaurant names, dish names, dish/restaurant IDs (`Dxxxx`, `Rxxx`), and numeric prices.
- Converting quantity-prefixed Hinglish add phrases (e.g., `2 veg biryani from Tiffin Express add karo` → `add 2 veg biryani from Tiffin Express`).
- Converting budget phrases (e.g., `under 250 rupees` / `250 rupaye ke andar` → `under 250`).
- Preserving word boundaries on meal-period phrases (`\bsubah (?:ka )?(?:nashta|breakfast)\b`).

## Confirmation & Safety Guardrails

Ambiguous or negated Hinglish/Hindi expressions are explicitly prevented from bypassing the confirmation gate:

| Input | Pending Confirmation | Extracted Intent | Confirmation Gate |
| --- | --- | --- | --- |
| `Haan, baad mein` | `True` | `ambiguous` | `ambiguous` |
| `Theek hai, dekhte hain` | `True` | `ambiguous` | `ambiguous` |
| `Abhi order mat karo` | `True` | `deny_order` | `ambiguous` |
| `Haan` | `False` | `ambiguous` | `ambiguous` |
| `Place the order` | `False` | `ambiguous` | `confirm` (not triggered without pending confirmation) |

The independent `classify_confirmation_message()` function in `backend/app/agent/graph.py` operates strictly on the raw user message and never trusts normalized text or LLM output as confirmation proof.

## Localized Responses

`localize_reply(lang, en=..., hinglish=..., hi=...)` returns:

- English templates verbatim for `en` (zero regressions to existing English tests).
- Hinglish templates for `hinglish` and `mixed`.
- Devanagari Hindi templates for `hi`.

All returned dish IDs, dish names, restaurant names, and `Rs.` prices remain unaltered.
