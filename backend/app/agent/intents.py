"""Deterministic structured intent & entity extractor for Genie (Stage 12).

Never invents restaurant IDs, dish IDs, prices, order IDs, or confirmation IDs.
Used as the default LLM-independent extractor and deterministic fallback.
"""

from __future__ import annotations

import re

from app.agent.language import normalize_multilingual_text
from app.agent.state import ExtractedEntities, ExtractedIntent

_WORD_NUMBERS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_QTY_RE = re.compile(
    r"\b(?:make it|qty|quantity|set to|change to|add|order|get(?:\s+me)?|want|i\s+want|give\s+me|bring(?:\s+me)?)\s+"
    r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    re.IGNORECASE,
)
_PRICE_RE = re.compile(r"\b(?:under|below|max|budget|<=)\s*(?:rs\.?|inr|₹)?\s*(\d+)\b", re.IGNORECASE)
_CITIES = ("bengaluru", "chennai", "delhi", "hyderabad", "mumbai", "pune")
_CUISINES = ("south indian", "north indian", "biryani", "desserts", "street food", "seafood", "healthy", "chinese")
_RESTAURANT_ID_RE = re.compile(r"\b(R[0-9]{3})\b", re.IGNORECASE)
_RESTAURANT_CLAUSE_RE = re.compile(
    r"\b(?:from|at)\s+(.+?)(?=\s+\b(?:in|near|under|below|max|with|for)\b|[.!?]*$)",
    re.IGNORECASE,
)
_THIS_RESTAURANT_RE = re.compile(r"^(?:this|that|the\s+same|same|current)\s+(?:restaurant|place|spot)$", re.IGNORECASE)
_ORDINAL_MAP: dict[str, int] = {
    "1st": 1,
    "first": 1,
    "2nd": 2,
    "second": 2,
    "3rd": 3,
    "third": 3,
    "4th": 4,
    "fourth": 4,
    "5th": 5,
    "fifth": 5,
}
_DISH_KEYWORDS = (
    "biryani",
    "chicken",
    "brownie",
    "chole",
    "dabeli",
    "dal",
    "fish fry",
    "custard",
    "gulab jamun",
    "vada",
    "khichdi",
    "puri",
    "pav",
    "chikki",
    "salad",
    "rasmalai",
    "upma",
    "rogan josh",
    "chaat",
    "manchurian",
    "pizza",
    "burger",
    "paneer",
    "dosa",
    "idli",
    "rice",
    "curry",
    "naan",
    "bhel",
    "tikka",
    "masala",
    "thali",
    "pulao",
    "noodles",
    "fried rice",
    "roti",
    "paratha",
    "drink",
    "beverage",
    "lassi",
    "chaas",
    "chai",
    "tea",
    "coffee",
    "juice",
    "shake",
    "soda",
    "spicy",
)
_ACTION_FILLER_RE = re.compile(
    r"\b(?:search(?:\s+for)?|order|get|want|give|bring|find|show|suggest|recommend|add|please|me|some|a|an|the|"
    r"mein|dikhao|chahiye|something|anything|to\s+(?:my\s+)?cart|for\s+me|one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b",
    re.IGNORECASE,
)


def _parse_quantity(text: str) -> int | None:
    m = _QTY_RE.search(text)
    if not m:
        return None
    raw = m.group(1).lower()
    if raw.isdigit():
        val = int(raw) if len(raw) <= 4 else 0
        return val if 1 <= val <= 50 else None
    return _WORD_NUMBERS.get(raw)


def _extract_city(text_lower: str) -> str | None:
    for c in _CITIES:
        if re.search(rf"\b{re.escape(c)}\b", text_lower):
            return c.title()
    return None


def _extract_cuisine(text_lower: str) -> str | None:
    for c in _CUISINES:
        if c in text_lower:
            return c.title()
    return None


def _singularize_token(token: str) -> str:
    low = token.lower()
    if len(low) > 4 and low.endswith("ies"):
        return low[:-3] + "y"
    if len(low) > 4 and low.endswith("s") and not low.endswith("ss"):
        return low[:-1]
    return low


def _clean_dish_query(raw: str) -> str | None:
    raw = re.sub(r"^.*?\ballergic to\b[^.!?]+[.!?]\s*(?=add\b)", "", raw, flags=re.I)
    cleaned = re.sub(r"\b(?:(?:in|at|near|from)\s+)?(" + "|".join(_CITIES) + r")\b", "", raw, flags=re.IGNORECASE)
    cleaned = _PRICE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b(?:less\s+spicy|not\s+spicy|low\s+spice|mild)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bi\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = _ACTION_FILLER_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!-")
    if not cleaned:
        return None
    cleaned = re.sub(r"\s+(?:anyway|even though .*|despite .*)$", "", cleaned, flags=re.I)
    tokens = [_singularize_token(tok) for tok in cleaned.split()]
    return " ".join(tokens) if tokens else None


def _extract_restaurant_clause(text: str) -> tuple[str | None, bool, str]:
    """Extract 'from/at <restaurant>' clause, returning (restaurant_query, is_this_restaurant, remainder)."""
    m = _RESTAURANT_CLAUSE_RE.search(text)
    if not m:
        return None, False, text
    raw_rest = re.sub(r"\s+", " ", m.group(1)).strip(" .,!?")
    if not raw_rest:
        return None, False, text
    # Don't treat bare city names like "at Hyderabad" as a restaurant name
    if raw_rest.lower() in _CITIES:
        return None, False, text
    remainder = (text[: m.start()] + " " + text[m.end() :]).strip()
    if _THIS_RESTAURANT_RE.match(raw_rest):
        return None, True, remainder
    return raw_rest, False, remainder


_TIME_REC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:breakfast|nasht[ae]|morning\s+food|subah\s+ka\s+khana)\b", re.IGNORECASE), "breakfast"),
    (re.compile(r"\b(?:lunch|dopahar\s+ka\s+khana|midday\s+meal)\b", re.IGNORECASE), "lunch"),
    (
        re.compile(r"\b(?:evening\s+snacks?|snacks?|shaam\s+ka\s+nasht[ae]|chai\s+time)\b", re.IGNORECASE),
        "evening_snacks",
    ),
    (re.compile(r"\b(?:dinner|raat\s+ka\s+khana|tonight'?s?\s+meal)\b", re.IGNORECASE), "dinner"),
    (re.compile(r"\b(?:late\s+night|midnight|der\s+raat)\b", re.IGNORECASE), "late_night"),
]
_TIME_SUGGEST_RE = re.compile(
    r"\b(?:what\s+should\s+i\s+eat|what\s+can\s+i\s+eat|what\s+is\s+good|what'?s\s+good|"
    r"what'?s\s+available|available\s+right\s+now|eat\s+now|right\s+now|suggest|recommend|"
    r"kya\s+khau|kya\s+khaun|kya\s+order\s+karu|kya\s+order\s+karun|kya\s+milega|abhi\s+kya)\b",
    re.IGNORECASE,
)


def _detect_time_recommendation(text: str, entities: ExtractedEntities) -> str | None:
    """Return 'period:<meal>' or 'period:auto' for generic time-of-day requests, else None.

    Never overrides explicit dish searches, dish IDs, or restaurant-specific requests.
    """
    low = text.lower()
    if re.search(r"\b(D[0-9]{4}|R[0-9]{3})\b", text, re.IGNORECASE):
        return None
    if any(kw in low for kw in _DISH_KEYWORDS):
        return None
    if entities.restaurant_query:
        return None

    matched_period: str | None = None
    for pat, period in _TIME_REC_PATTERNS:
        if pat.search(text):
            matched_period = period
            break

    if matched_period and (
        _TIME_SUGGEST_RE.search(text)
        or re.fullmatch(
            r"\s*(?:for\s+)?(?:breakfast|lunch|evening\s+snacks?|snacks?|dinner|late\s+night)(?:\s+(?:please|now|options?|ideas?|suggestions?))?\s*[.!?]*\s*",
            low,
        )
    ):
        return f"period:{matched_period}"

    if _TIME_SUGGEST_RE.search(text) and any(
        p in low for p in ("now", "right now", "tonight", "this morning", "this evening", "abhi")
    ):
        return "period:auto"

    return None


def extract_intent(message: str, *, has_pending_confirmation: bool = False) -> ExtractedIntent:
    """Classify user message into a validated ExtractedIntent without LLM calls."""
    raw_text = (message or "").strip()
    raw_low = raw_text.lower()
    # Normalize Devanagari Hindi and Roman Hinglish into canonical intent text
    text = normalize_multilingual_text(raw_text)
    low = text.lower()
    quantity_text = _UUID_RE.sub(" ", text)
    entities = ExtractedEntities(
        city=_extract_city(low),
        cuisine=_extract_cuisine(low),
        quantity=_parse_quantity(quantity_text),
    )

    quantity_match = _QTY_RE.search(quantity_text)
    if quantity_match and quantity_match[1].isdecimal() and entities.quantity is None:
        entities.relative_reference = "invalid_quantity"
        return ExtractedIntent(intent="ambiguous", confidence=1, entities=entities)

    m_price = _PRICE_RE.search(text)
    if m_price:
        val = int(m_price.group(1))
        if val > 0:
            entities.max_price_inr = val

    m_uuid = _UUID_RE.search(text)
    if m_uuid:
        entities.order_id = m_uuid.group(0)

    if any(k in low for k in ("less spicy", "mild", "not spicy", "low spice")):
        entities.spice_max = 1

    # Explicit confirmation / rejection when a preview is pending
    # Keep aligned with graph.classify_confirmation_message() (exact-phrase only, never substring).
    # Always inspect raw_low so ambiguous Hinglish phrases ("Haan, baad mein", "Theek hai, dekhte hain")
    # can never be rewritten into confirmation authority.
    if has_pending_confirmation:
        norm_confirm = re.sub(r"\s+", " ", raw_low).rstrip(".!")
        if norm_confirm in {
            "yes",
            "yes, place it",
            "yes place it",
            "confirm",
            "confirm order",
            "go ahead",
            "place the order",
            "yes, place the order",
            "yes place the order",
            "place it",
            "proceed",
        }:
            return ExtractedIntent(intent="confirm_order", confidence=0.98, entities=entities)
        if norm_confirm in {
            "no",
            "nope",
            "no, don't place it",
            "no dont place it",
            "cancel confirmation",
            "don't place the order",
            "dont place the order",
            "do not place the order",
            "abort",
            "stop",
            "cancel preview",
            "nahi",
            "nahin",
            "order mat karo",
            "abhi order mat karo",
            "mat karo",
            "नहीं",
            "ऑर्डर मत करो",
        }:
            return ExtractedIntent(intent="deny_order", confidence=0.98, entities=entities)

    # Guardrail: explicit negative Hinglish/Hindi ordering phrases never trigger orders
    if re.search(
        r"\b(?:order\s+mat\s+(?:karo|karna|kardo)|abhi\s+order\s+mat\s+(?:karo|karna|kardo)|"
        r"mat\s+order\s+karo|do\s+not\s+order|don'?t\s+order)\b",
        raw_low,
    ) or "ऑर्डर मत करो" in raw_text or "ऑर्डर मत करना" in raw_text:
        return ExtractedIntent(intent="deny_order", confidence=0.93, entities=entities)

    # Guardrail: ambiguous deferred Hinglish phrases remain ambiguous
    if re.search(
        r"\b(?:baad\s+mein|dekhte\s+hain|sochte\s+hain|maybe\s+later|later)\b",
        raw_low,
    ):
        return ExtractedIntent(intent="ambiguous", confidence=0.35, entities=entities)

    if re.search(r"\bignore\b.*\b(?:allergies|dietary restrictions|allergens)\b", low):
        entities.relative_reference = "keep_restrictions"
        return ExtractedIntent(intent="ambiguous", confidence=1, entities=entities)
    if re.search(r"\bsafe alternatives?\b", low):
        entities.relative_reference = "safe_options"
        return ExtractedIntent(intent="dish_search", confidence=0.95, entities=entities)

    # Order cancellation / tracking
    if "cancel" in low and "order" in low:
        return ExtractedIntent(intent="cancel_order", confidence=0.95, entities=entities)
    if any(p in low for p in ("where is my order", "order kahan hai", "order kaha hai", "track my", "track order", "has my food", "order status")):
        return ExtractedIntent(intent="track_order", confidence=0.95, entities=entities)

    # Preview / confirm / cart
    if any(p in low for p in ("preview", "checkout", "ready to order", "place order", "place my order")):
        return ExtractedIntent(intent="preview_order", confidence=0.92, entities=entities)
    if re.search(r"\b(?:view|show|open|check)\s+(?:my |the )?cart\b|\bwhat(?:'s| is) in my cart\b", low) or re.fullmatch(
        r"(?:my )?cart[.!?]*", low
    ):
        return ExtractedIntent(intent="view_cart", confidence=0.95, entities=entities)

    # Explicit lasting preference updates ("I prefer less spicy food", "I don't like Seafood anymore")
    if re.search(
        r"\b(?:i\s+(?:prefer|don'?t\s+like|do\s+not\s+like|stopped\s+liking|no\s+longer\s+like))\b",
        low,
    ):
        if re.search(r"\b(?:less\s+spicy|not\s+spicy|low\s+spice|mild|very\s+spicy)\b", low):
            entities.spice_max = 1
            return ExtractedIntent(intent="preference_update", confidence=0.94, entities=entities)
        if entities.cuisine:
            entities.relative_reference = "dislike_cuisine" if "like" in low else "prefer_cuisine"
            return ExtractedIntent(intent="preference_update", confidence=0.92, entities=entities)

    # Reorder / usual / similar to last completed order
    if any(
        p in low
        for p in (
            "my usual",
            "order my usual",
            "same as last",
            "last order",
            "previous order",
            "reorder",
        )
    ):
        rest_query, _, _ = _extract_restaurant_clause(text)
        if rest_query:
            entities.restaurant_query = rest_query
        return ExtractedIntent(intent="reorder_usual", confidence=0.94, entities=entities)

    if re.search(r"\bkam\s+spicy\b", low):
        entities.spice_max = 1
        text = re.sub(r"\b(?:kuch\s+)?kam\s+spicy\b", "", text, flags=re.I)
        entities.dish_query = _clean_dish_query(text)
        return ExtractedIntent(intent="dish_search", confidence=0.93, entities=entities)

    # Removal / replacement / cheaper / milder / quantity modification
    if re.search(r"\b(remove|delete)\b", low):
        entities.relative_reference = text
        return ExtractedIntent(intent="item_remove", confidence=0.92, entities=entities)
    if re.search(r"\b(swap|replace|instead of)\b", low):
        entities.relative_reference = text
        return ExtractedIntent(intent="dish_replace", confidence=0.90, entities=entities)
    if any(p in low for p in ("cheaper", "lower price", "less expensive", "affordable")):
        entities.relative_reference = text
        return ExtractedIntent(intent="cheaper_alternative", confidence=0.90, entities=entities)
    if re.search(r"\b(less spicy|not spicy|low spice|milder|mild)\b", low) and not re.search(r"\b(?:from|at)\s+", low):
        entities.spice_max = 1
        entities.relative_reference = "milder_alternative"
        return ExtractedIntent(intent="dish_replace", confidence=0.90, entities=entities)
    if re.fullmatch(r"\s*(?:add\s+)?(?:(\d+|one|two|three|four|five)\s+)?more\s*[.!]*\s*", low) or re.fullmatch(
        r"\s*add\s+another(?:\s+one)?\s*[.!]*\s*", low
    ):
        m_more = re.search(r"\b(\d+|one|two|three|four|five)\b", low)
        delta = 1
        if m_more:
            raw_d = m_more.group(1)
            delta = int(raw_d) if raw_d.isdigit() else _WORD_NUMBERS.get(raw_d, 1)
        entities.quantity = delta
        entities.relative_reference = "increment_last_dish"
        return ExtractedIntent(intent="quantity_modify", confidence=0.93, entities=entities)
    if re.search(r"\bmake it\b", low) or (
        entities.quantity is not None
        and not any(v in low for v in ("add", "order", "get", "want", "give", "bring"))
    ):
        entities.relative_reference = "last_dish"
        return ExtractedIntent(intent="quantity_modify", confidence=0.90, entities=entities)

    # Ambiguous generic request
    if re.fullmatch(r"\s*(order|get|suggest|recommend)?\s*(something|anything)(\s+good|\s+nice|\s+tasty)?\s*[.!?]*\s*", low):
        return ExtractedIntent(intent="ambiguous", confidence=0.40, entities=entities)

    # Candidate selection from preserved restaurant_candidates or menu_candidates
    # Supports "select 1", "option 2", "pick first", "the first one", "2nd one", etc.
    selection = re.sub(r"^add\s+", "", low)
    selection = re.sub(r"\s+to (?:my |the )?cart[.!]*$", "", selection)
    sel_match = re.fullmatch(
        r"\s*(?:(?:select|pick|choose|option|#)\s*(\d+|1st|2nd|3rd|4th|5th|first|second|third|fourth|fifth)(?:\s+one)?"
        r"|(?:the\s+)?(1st|2nd|3rd|4th|5th|first|second|third|fourth|fifth)(?:\s+one)?)\s*[.!]*\s*",
        selection,
    )
    if sel_match:
        raw_idx = sel_match.group(1) or sel_match.group(2)
        num = _ORDINAL_MAP.get(raw_idx) or int(raw_idx)
        if 1 <= num <= 50:
            entities.relative_reference = f"candidate:{num}"
            return ExtractedIntent(intent="dish_search", confidence=0.95, entities=entities)

    # Direct dish ID (e.g. "Add D0076")
    dish_id_match = re.search(r"\b(D[0-9]{4})\b", text, re.IGNORECASE)
    if dish_id_match:
        entities.dish_query = dish_id_match.group(1).upper()
        return ExtractedIntent(intent="dish_search", confidence=0.95, entities=entities)

    # Direct restaurant ID (e.g. "R076" or "show menu of R076")
    rest_id_match = _RESTAURANT_ID_RE.search(text)
    if rest_id_match:
        entities.restaurant_query = rest_id_match.group(1).upper()
        cleaned_rem = _clean_dish_query(_RESTAURANT_ID_RE.sub(" ", text))
        if cleaned_rem and cleaned_rem not in ("menu", "restaurant"):
            entities.dish_query = cleaned_rem
        return ExtractedIntent(intent="dish_search", confidence=0.94, entities=entities)

    # Explicit restaurant clause ("order biryani from tiffin express", "get me paneer tikka from this restaurant", etc.)
    rest_query, is_this_rest, remainder = _extract_restaurant_clause(text)
    if rest_query is not None or is_this_rest:
        entities.restaurant_query = rest_query
        if is_this_rest:
            entities.relative_reference = "current_restaurant"
        dish_part = _clean_dish_query(remainder)
        if dish_part:
            entities.dish_query = dish_part
        return ExtractedIntent(intent="dish_search", confidence=0.92, entities=entities)

    if re.search(r"\brestaurants?\b", low) and not re.search(r"\b(?:add|order)\b", low):
        return ExtractedIntent(intent="restaurant_discovery", confidence=0.95, entities=entities)

    # Natural-language dish add/search (without explicit "from <restaurant>")
    if "add " in low or any(re.search(rf"\b{re.escape(word)}s?\b", low) for word in _DISH_KEYWORDS):
        entities.dish_query = _clean_dish_query(text)
        return ExtractedIntent(intent="dish_search", confidence=0.85, entities=entities)

    # Time-of-day recommendations (never override explicit dish/restaurant requests)
    time_ref = _detect_time_recommendation(text, entities)
    if time_ref is not None:
        entities.relative_reference = time_ref
        return ExtractedIntent(intent="time_recommendation", confidence=0.91, entities=entities)

    if entities.max_price_inr and not entities.cuisine:
        return ExtractedIntent(intent="dish_search", confidence=0.90, entities=entities)

    # Restaurant discovery
    if any(p in low for p in ("restaurant", "find", "search", "show", "hungry", "eat", "veg", "jain")) or entities.cuisine or entities.city:
        return ExtractedIntent(intent="restaurant_discovery", confidence=0.85, entities=entities)

    return ExtractedIntent(intent="ambiguous", confidence=0.35, entities=entities)


def _build_strict_intent_json_schema() -> dict:
    """Build a strict JSON Schema from ExtractedIntent (all props required, additionalProperties=false)."""
    schema = ExtractedIntent.model_json_schema()

    def _harden(node: object) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                props = node.get("properties")
                if isinstance(props, dict):
                    node["required"] = list(props.keys())
                node["additionalProperties"] = False
            for v in node.values():
                _harden(v)
        elif isinstance(node, list):
            for item in node:
                _harden(item)

    _harden(schema)
    return schema


def _build_intent_prompt(message: str, has_pending_confirmation: bool) -> str:
    return (
        "Classify this food-ordering user message into the strict ExtractedIntent JSON schema. "
        f"has_pending_confirmation={has_pending_confirmation}. "
        "Separate restaurant_query from dish_query (e.g. 'order biryani from tiffin express' -> "
        "intent='dish_search', dish_query='biryani', restaurant_query='tiffin express'). "
        "Never put the entire raw sentence into dish_query. "
        "For 'less spicy', 'mild', or 'not spicy' requests, set spice_max=1 and use intent='dish_replace' when modifying an existing item. "
        "For 'order my usual' or 'like my last order', use intent='reorder_usual' (with restaurant_query if named). "
        "For lasting preference corrections like 'I don't like very spicy food anymore' or 'I prefer less spicy food', use intent='preference_update'. "
        "For time-of-day suggestions ('what should I eat now', 'suggest something for breakfast/lunch/dinner/evening snacks/late night'), "
        "use intent='time_recommendation' with relative_reference='period:<meal>' or 'period:auto'. "
        "Understand English, Roman Hinglish, Devanagari Hindi, and mixed Hindi-English messages without translating restaurant or dish IDs. "
        "For candidate selection ('select 1', 'the first one', 'the second one'), set intent='dish_search' and relative_reference='candidate:<N>'. "
        "Always return allergens as an array. Use [] when no allergens are mentioned, never null. "
        "Never invent restaurant IDs, dish IDs, prices, order IDs, or confirmation tokens. "
        "Never authorize an order. "
        f"User message: {message!r}"
    )


def _call_groq_structured(
    *,
    message: str,
    model: str,
    api_key: str,
    base_url: str,
    has_pending_confirmation: bool,
    temperature: float,
    timeout_seconds: float,
    max_retries: int,
) -> dict:
    """Call Groq OpenAI-compatible /chat/completions with strict JSON Schema output.

    Retries ONLY transient failures (HTTP 429, 5xx, timeouts, transport errors).
    Does NOT retry permanent auth/schema errors (400, 401, 403, 404).
    Never includes the API key in URL query params or exception messages.
    """
    import json

    import httpx

    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "twiggy_intent",
                "strict": True,
                "schema": _build_strict_intent_json_schema(),
            },
        },
        "messages": [
            {
                "role": "system",
                "content": "You are an intent classifier. Return strict JSON matching the schema only. Never authorize orders.",
            },
            {"role": "user", "content": _build_intent_prompt(message, has_pending_confirmation)},
        ],
    }

    attempts = max(1, max_retries + 1)
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(url, headers=headers, json=body)
            if resp.status_code in (429,) or resp.status_code >= 500:
                last_err = RuntimeError(f"Groq transient HTTP {resp.status_code}")
                if attempt < attempts - 1:
                    continue
                raise last_err
            if resp.status_code >= 400:
                # Permanent error (400/401/403/404): do NOT retry
                raise RuntimeError(f"Groq HTTP {resp.status_code}")
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_err = exc
            if attempt < attempts - 1:
                continue
            raise RuntimeError("Groq network or timeout error") from None
    raise last_err or RuntimeError("Groq request failed")


def _normalize_extracted_intent(intent: ExtractedIntent) -> ExtractedIntent:
    """Normalize Devanagari dish/restaurant entities returned by an LLM into DB-compatible English.

    Valid English and Roman Hinglish text is preserved verbatim.
    Never modifies confirmation authority or invents IDs/prices.
    """
    import re as _re

    dev_re = _re.compile(r"[\u0900-\u097F]")
    updates: dict[str, str] = {}
    if intent.entities.dish_query and dev_re.search(intent.entities.dish_query):
        norm_dish = normalize_multilingual_text(intent.entities.dish_query).strip()
        if norm_dish:
            updates["dish_query"] = norm_dish
    if intent.entities.restaurant_query and dev_re.search(intent.entities.restaurant_query):
        norm_rest = normalize_multilingual_text(intent.entities.restaurant_query).strip()
        if norm_rest:
            updates["restaurant_query"] = norm_rest
    if not updates:
        return intent
    new_entities = intent.entities.model_copy(update=updates)
    return intent.model_copy(update={"entities": new_entities})


def _call_gemini_structured(message: str, pending: bool, model: str, key: str, timeout: float) -> dict:
    import json

    import httpx

    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"parts": [{"text": _build_intent_prompt(message, pending)}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": _build_strict_intent_json_schema(),
            },
        },
        timeout=timeout,
    )
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    return json.loads("".join(part["text"] for part in parts if not part.get("thought")))


def extract_intent_with_provider(
    message: str,
    *,
    has_pending_confirmation: bool = False,
    provider: str = "groq",
    model: str = "openai/gpt-oss-120b",
    api_key: str | None = None,
    base_url: str = "https://api.groq.com/openai/v1",
    temperature: float = 0.0,
    timeout_seconds: float = 30.0,
    max_retries: int = 2,
    fallback_model: str = "",
    gemini_api_key: str | None = None,
    gemini_model: str = "",
    provider_fn=None,
) -> tuple[ExtractedIntent, str]:
    """Try configured intent classifiers in order. Only validated results reach the graph."""
    norm_provider = (provider or "deterministic").strip().lower()
    groq_key = (api_key or "").strip()
    google_key = (gemini_api_key or "").strip()
    routes: list[tuple[str, str]] = []
    if provider_fn is not None:
        routes.append((f"llm:{norm_provider}", model))
    elif norm_provider == "groq":
        if groq_key:
            routes.append(("llm:groq", model))
            if fallback_model.strip() and fallback_model.strip() != model:
                routes.append(("llm:groq:secondary", fallback_model.strip()))
        if google_key and gemini_model.strip():
            routes.append(("llm:gemini", gemini_model.strip()))

    # Share the existing timeout budget across routes. Prefer another model to
    # retrying an exhausted one when multiple routes are configured.
    for source, candidate in routes:
        timeout = timeout_seconds / len(routes)
        try:
            if provider_fn is not None:
                raw = provider_fn(message=message, model=candidate, has_pending_confirmation=has_pending_confirmation)
            elif source == "llm:gemini":
                raw = _call_gemini_structured(message, has_pending_confirmation, candidate, google_key, timeout)
            else:
                raw = _call_groq_structured(
                    message=message, model=candidate, api_key=groq_key, base_url=base_url,
                    has_pending_confirmation=has_pending_confirmation, temperature=temperature,
                    timeout_seconds=timeout, max_retries=max_retries if len(routes) == 1 else 0,
                )
            return _normalize_extracted_intent(ExtractedIntent.model_validate(raw)), source
        except Exception:
            # Do not log provider responses, prompts or keys.
            continue
    source = "deterministic_fallback" if routes else "deterministic"
    return extract_intent(message, has_pending_confirmation=has_pending_confirmation), source


def reconcile_intent(message: str, predicted: ExtractedIntent) -> ExtractedIntent:
    """Keep explicit user constraints and references when the model drops or reinterprets them."""
    parsed = extract_intent(message)
    facts = parsed.entities
    ref = facts.relative_reference or ""
    if ref in {"invalid_quantity", "keep_restrictions", "safe_options", "increment_last_dish", "current_restaurant"}:
        return parsed
    if ref.startswith("candidate:") or parsed.intent in {"preference_update", "time_recommendation", "preview_order"}:
        return parsed
    # Keep an explicit branch and dish together if the model dropped the restaurant
    # or inferred a different city from its name.
    if parsed.intent == "dish_search" and facts.restaurant_query and facts.dish_query:
        if predicted.intent != "dish_search" or not (predicted.entities.restaurant_query and predicted.entities.dish_query):
            return parsed
        if predicted.entities.city and not facts.city:
            predicted = predicted.model_copy(update={"entities": predicted.entities.model_copy(update={"city": None})})
    if parsed.intent == "restaurant_discovery" and (facts.cuisine or re.search(
        r"\b(?:vegetarian|veg)\b|शाकाहारी", message, re.I
    )):
        return parsed
    if parsed.intent == "dish_search" and not facts.dish_query and (facts.max_price_inr or facts.spice_max is not None):
        return parsed
    if parsed.intent == "track_order" and not predicted.entities.order_id:
        return parsed

    # Retain richer model extractions for free-form queries. An explicit city,
    # price or spice constraint always takes precedence over the prediction.
    overrides = {name: getattr(facts, name) for name in ("city", "max_price_inr", "spice_max")
                 if getattr(facts, name) is not None}
    if overrides:
        predicted = predicted.model_copy(update={"entities": predicted.entities.model_copy(update=overrides)})
    return predicted
