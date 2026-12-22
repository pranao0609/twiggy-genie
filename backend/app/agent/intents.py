"""Deterministic structured intent & entity extractor for Genie (Stage 12).

Never invents restaurant IDs, dish IDs, prices, order IDs, or confirmation IDs.
Used as the default LLM-independent extractor and deterministic fallback.
"""

from __future__ import annotations

import re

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
_QTY_RE = re.compile(r"\b(?:make it|qty|quantity|set to|change to|add|order)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"\b(?:under|below|max|budget|<=)\s*(?:rs\.?|inr|₹)?\s*(\d+)\b", re.IGNORECASE)
_CITIES = ("bengaluru", "chennai", "delhi", "hyderabad", "mumbai", "pune")
_CUISINES = ("south indian", "north indian", "biryani", "desserts", "street food", "seafood", "healthy", "chinese")


def _parse_quantity(text: str) -> int | None:
    m = _QTY_RE.search(text)
    if not m:
        return None
    raw = m.group(1).lower()
    if raw.isdigit():
        val = int(raw)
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


def extract_intent(message: str, *, has_pending_confirmation: bool = False) -> ExtractedIntent:
    """Classify user message into a validated ExtractedIntent without LLM calls."""
    text = (message or "").strip()
    low = text.lower()
    entities = ExtractedEntities(
        city=_extract_city(low),
        cuisine=_extract_cuisine(low),
        quantity=_parse_quantity(text),
    )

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
    if has_pending_confirmation:
        if re.fullmatch(r"\s*(yes|yep|yeah|confirm|place it|yes,?\s*place it|go ahead|proceed)\s*[.!]*\s*", low):
            return ExtractedIntent(intent="confirm_order", confidence=0.98, entities=entities)
        if re.fullmatch(r"\s*(no|nope|stop|don't|do not|cancel preview|abort)\s*[.!]*\s*", low):
            return ExtractedIntent(intent="deny_order", confidence=0.98, entities=entities)

    # Order cancellation / tracking
    if "cancel" in low and "order" in low:
        return ExtractedIntent(intent="cancel_order", confidence=0.95, entities=entities)
    if any(p in low for p in ("where is my order", "track my", "track order", "has my food", "order status")):
        return ExtractedIntent(intent="track_order", confidence=0.95, entities=entities)

    # Preview / confirm / cart
    if any(p in low for p in ("preview", "checkout", "ready to order", "place order", "place my order")):
        return ExtractedIntent(intent="preview_order", confidence=0.92, entities=entities)
    if any(p in low for p in ("view cart", "show cart", "what's in my cart", "my cart")):
        return ExtractedIntent(intent="view_cart", confidence=0.95, entities=entities)

    # Removal / replacement / cheaper / quantity modification
    if re.search(r"\b(remove|delete)\b", low):
        entities.relative_reference = text
        return ExtractedIntent(intent="item_remove", confidence=0.92, entities=entities)
    if re.search(r"\b(swap|replace|instead of)\b", low):
        entities.relative_reference = text
        return ExtractedIntent(intent="dish_replace", confidence=0.90, entities=entities)
    if any(p in low for p in ("cheaper", "lower price", "less expensive", "affordable")):
        entities.relative_reference = text
        return ExtractedIntent(intent="cheaper_alternative", confidence=0.90, entities=entities)
    if re.search(r"\bmake it\b", low) or (entities.quantity is not None and "add" not in low and "order" not in low):
        entities.relative_reference = "last_dish"
        return ExtractedIntent(intent="quantity_modify", confidence=0.90, entities=entities)

    # Ambiguous generic request
    if re.fullmatch(r"\s*(order|get|suggest|recommend)?\s*(something|anything)(\s+good|\s+nice|\s+tasty)?\s*[.!?]*\s*", low):
        return ExtractedIntent(intent="ambiguous", confidence=0.40, entities=entities)

    # Candidate selection from preserved menu_candidates (e.g. "select 1", "option 2", "pick first")
    sel_match = re.fullmatch(
        r"\s*(?:select|pick|choose|option|#)\s*(\d+|first|second|third|fourth|fifth)(?:\s+one)?\s*[.!]*\s*",
        low,
    )
    if sel_match:
        raw_idx = sel_match.group(1)
        idx_map = {"first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5"}
        num = int(idx_map.get(raw_idx, raw_idx))
        if 1 <= num <= 50:
            entities.relative_reference = f"candidate:{num}"
            return ExtractedIntent(intent="dish_search", confidence=0.95, entities=entities)

    # Dish add/search
    dish_id_match = re.search(r"\b(D[0-9]{4})\b", text, re.IGNORECASE)
    if dish_id_match:
        entities.dish_query = dish_id_match.group(1).upper()
        return ExtractedIntent(intent="dish_search", confidence=0.95, entities=entities)
    if any(p in low for p in ("add ", "biryani", "paneer", "dosa", "idli", "rice", "curry", "naan", "bhel")):
        cleaned = re.sub(r"\b(?:in|at|near)\s+(" + "|".join(_CITIES) + r")\b", "", low)
        cleaned = re.sub(r"\b(add|a|an|please|me|one|to cart|find|show)\b", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!")
        entities.dish_query = cleaned or text
        return ExtractedIntent(intent="dish_search", confidence=0.85, entities=entities)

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
    provider_fn=None,
) -> tuple[ExtractedIntent, str]:
    """Extract structured intent using Groq (only external provider) with deterministic fallback.

    Returns (ExtractedIntent, source) where source is 'llm:groq', 'deterministic', or 'deterministic_fallback'.
    Never logs or exposes api_key; validates all model outputs via Pydantic ExtractedIntent.
    """
    norm_provider = (provider or "deterministic").strip().lower()
    if norm_provider != "groq" and provider_fn is None:
        return extract_intent(message, has_pending_confirmation=has_pending_confirmation), "deterministic"
    if provider_fn is None and not (api_key and api_key.strip()):
        return extract_intent(message, has_pending_confirmation=has_pending_confirmation), "deterministic"

    try:
        if provider_fn is not None:
            raw = provider_fn(message=message, model=model, has_pending_confirmation=has_pending_confirmation)
        else:
            raw = _call_groq_structured(
                message=message,
                model=model,
                api_key=api_key.strip(),  # type: ignore[union-attr]
                base_url=base_url,
                has_pending_confirmation=has_pending_confirmation,
                temperature=temperature,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
            )
        if isinstance(raw, ExtractedIntent):
            return raw, f"llm:{norm_provider}"
        validated = ExtractedIntent.model_validate(raw)
        return validated, f"llm:{norm_provider}"
    except Exception:
        return extract_intent(message, has_pending_confirmation=has_pending_confirmation), "deterministic_fallback"
