"""Deterministic Hinglish, Hindi (Devanagari), and mixed-language helpers (Stage 17).

Zero external translation APIs or dependencies.
Never alters restaurant IDs, dish IDs, prices, or order status values.
Never weakens the deterministic confirmation authorization gate.
"""

from __future__ import annotations

import re
from typing import Literal

DetectedLanguage = Literal["en", "hi", "hinglish", "mixed"]

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD_RE = re.compile(r"[a-zA-Z]{2,}")

# High-precision Roman Hinglish tokens (unlikely to collide with ordinary English).
_STRONG_HINGLISH_MARKERS = frozenset(
    {
        "mujhe",
        "chahiye",
        "karni",
        "karna",
        "karo",
        "kaha",
        "pahucha",
        "pahuncha",
        "mera",
        "meri",
        "mere",
        "aaj",
        "shaam",
        "subah",
        "raat",
        "khau",
        "khaun",
        "khana",
        "nashta",
        "batao",
        "dikhao",
        "sasta",
        "halka",
        "hata",
        "thoda",
        "kuch",
        "abhi",
        "nahi",
        "haan",
        "theek",
        "baad",
        "dekhte",
        "accha",
        "achha",
        "masaledar",
        "behtar",
        "kaunsa",
        "kaunsi",
        "kitna",
        "dila",
        "bhejo",
        "isko",
        "isey",
        "bhai",
        "yaar",
        "rupaye",
        "rupees",
    }
)

_SECONDARY_HINGLISH_MARKERS = frozenset(
    {
        "ek",
        "do",
        "teen",
        "char",
        "paanch",
        "aur",
        "mein",
        "ke",
        "andar",
        "kam",
        "mat",
        "kya",
        "hai",
        "hain",
        "ko",
        "se",
        "par",
        "kar",
        "gaya",
        "gayi",
    }
)

# Devanagari -> canonical English phrase replacements for deterministic intent extraction.
_DEVANAGARI_MAP: list[tuple[str, str]] = [
    ("मेरा ऑर्डर कहाँ तक पहुँचा", "track my order"),
    ("मेरा ऑर्डर कहां तक पहुंचा", "track my order"),
    ("मेरा ऑर्डर कहाँ है", "track my order"),
    ("मेरा ऑर्डर कहां है", "track my order"),
    ("चेन्नई", "Chennai"),
    ("हैदराबाद", "Hyderabad"),
    ("मुंबई", "Mumbai"),
    ("दिल्ली", "Delhi"),
    ("पुणे", "Pune"),
    ("बेंगलुरु", "Bengaluru"),
    ("साउथ इंडियन", "south indian"),
    ("उत्तर भारतीय", "north indian"),
    ("रेस्टोरेंट", "restaurant"),
    ("मसाला", "masala"),
    ("क्या खाऊँ", "what should i eat"),
    ("क्या खाऊं", "what should i eat"),
    ("ऑर्डर ट्रैक करो", "track my order"),
    ("ऑर्डर रद्द करो", "cancel order"),
    ("ऑर्डर कैंसल करो", "cancel order"),
    ("कार्ट दिखाओ", "view cart"),
    ("मेरा कार्ट", "view cart"),
    ("कम मसालेदार", "mild"),
    ("तीखा कम", "mild"),
    ("पनीर बिरयानी", "paneer biryani"),
    ("पनीर टिक्का", "paneer tikka"),
    ("वेज बिरयानी", "veg biryani"),
    ("बिरयानी", "biryani"),
    ("डोसा", "dosa"),
    ("इडली", "idli"),
    ("पोहा", "poha"),
    ("उपमा", "upma"),
    ("समोसा", "samosa"),
    ("चाट", "chaat"),
    ("पनीर", "paneer"),
    ("जैन खाना", "jain food"),
    ("जैन", "jain"),
    ("शाकाहारी", "vegetarian"),
    ("खाना", "food"),
    ("नाश्ता", "breakfast"),
    ("लंच", "lunch"),
    ("डिनर", "dinner"),
    ("शाम", "evening snacks"),
    ("रात", "late night"),
    ("सस्ता", "cheaper"),
    ("हटा दो", "remove that"),
    ("एक और जोड़ो", "add one more"),
    ("एक और", "one more"),
    ("चेकआउट", "checkout"),
    ("ऑर्डर मत करो", "no, don't place it"),
    ("ऑर्डर मत करना", "no, don't place it"),
    ("हाँ, ऑर्डर करो", "yes, place the order"),
    ("नहीं", "no"),
    ("एक", "1"),
    ("दो", "2"),
    ("तीन", "3"),
    ("चाहिए", "want"),
    ("मुझे", "i want"),
    ("दिखाओ", "show"),
    ("सुझाओ", "suggest"),
    ("रुपये", "rs"),
    ("के अंदर", "under"),
    ("से कम", "under"),
]

# Roman Hinglish -> English normalization rules for deterministic extraction (order-sensitive!).
_HINGLISH_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:abhi\s+)?order\s+mat\s+(?:karo|karna|kardo)\b", re.IGNORECASE), "no, don't place it"),
    (re.compile(r"\b(?:mera\s+)?order\s+kaha(?:n)?\s+(?:tak\s+)?pahu(?:n)?cha\b", re.IGNORECASE), "track my order"),
    (re.compile(r"\b(?:mera\s+)?order\s+track\s+(?:karo|kardo)\b", re.IGNORECASE), "track my order"),
    (re.compile(r"\b(?:mera\s+)?order\s+cancel\s+(?:karo|kardo)\b", re.IGNORECASE), "cancel order"),
    (re.compile(r"\b(?:ek|1)\s+aur\s+(?:add\s+)?(?:karo|kardo|daalo)?\b", re.IGNORECASE), "add one more"),
    (re.compile(r"\b(?:isko|isey|ye|yeh)\s+hata\s+(?:do|de)\b", re.IGNORECASE), "remove that"),
    (re.compile(r"\b(?:kuch\s+)?sasta\s+(?:dikhao|batao|suggest\s+karo)?\b", re.IGNORECASE), "find something cheaper"),
    (re.compile(r"\b(?:thoda\s+|kam\s+)?(?:less\s+spicy|masaledar\s+kam|kam\s+masaledar|kam\s+tikha)\b", re.IGNORECASE), "less spicy"),
    (re.compile(r"\b(?:cart\s+dikhao|mera\s+cart)\b", re.IGNORECASE), "view cart"),
    (re.compile(r"\b(\d+)\s*(?:rupees|rupaye|rs\.?)\s+ke\s+andar\b", re.IGNORECASE), r"under \1"),
    (re.compile(r"\bunder\s+(\d+)\s*(?:rupees|rupaye|rs\.?)\b", re.IGNORECASE), r"under \1"),
    (re.compile(r"\b(\d+|ek|do|teen|char|paanch)\s+([a-z][a-z\s]{1,40}?)\s+add\s+(?:karo|kar\s+do|kardo)\b", re.IGNORECASE), r"add \1 \2"),
    (re.compile(r"\badd\s+(?:karo|kar\s+do|kardo)\b", re.IGNORECASE), ""),
    (re.compile(r"\bmujhe\s+(.+?)\s+(?:order\s+karni\s+hai|order\s+karna\s+hai|chahiye)\b", re.IGNORECASE), r"order \1"),
    (re.compile(r"\b(?:aaj\s+)?lunch\s+mein\s+kya\s+(?:khau|khaun|hai)\b", re.IGNORECASE), "suggest something for lunch"),
    (re.compile(r"\b(?:shaam\s+ko|sham\s+ko)\s+(?:kuch\s+)?snacks?\s+(?:suggest\s+karo|batao|chahiye)\b", re.IGNORECASE), "suggest evening snacks"),
    (re.compile(r"\bdinner\s+ke\s+liye\s+kuch\s+(?:accha|achha|batao|suggest\s+karo)\b", re.IGNORECASE), "suggest something for dinner"),
    (re.compile(r"\braat\s+ko\s+(?:halka\s+)?(?:khana|food)\s*(?:chahiye|suggest\s+karo|batao)?\b", re.IGNORECASE), "suggest late night food"),
    (re.compile(r"\bsubah\s+(?:ka\s+)?(?:nashta|breakfast)\b(?:\s+(?:suggest\s+karo|batao|chahiye))?", re.IGNORECASE), "suggest something for breakfast"),
    (re.compile(r"\babhi\s+kya\s+(?:available\s+hai|khau|khaun)\b", re.IGNORECASE), "what should i eat now"),
    (re.compile(r"\b(?:kya\s+is\s+restaurant\s+mein\s+)?jain\s+food\s+(?:available\s+hai|chahiye)\b", re.IGNORECASE), "jain food"),
    (re.compile(r"\b(?:ek)\b", re.IGNORECASE), "one"),
    (re.compile(r"\b(?:do)\b(?=\s+(?:dosa|idli|biryani|paneer|paratha|naan|roti|coffee|chai))", re.IGNORECASE), "two"),
    (re.compile(r"\b(?:teen)\b(?=\s+(?:dosa|idli|biryani|paneer|paratha|naan|roti))", re.IGNORECASE), "three"),
]


def detect_language(message: str | None) -> DetectedLanguage:
    """Deterministically detect English, Hindi (Devanagari), Roman Hinglish, or mixed input."""
    text = (message or "").strip()
    if not text:
        return "en"

    has_devanagari = bool(_DEVANAGARI_RE.search(text))
    latin_words = [w.lower() for w in _LATIN_WORD_RE.findall(text)]

    if has_devanagari:
        if len(latin_words) >= 2:
            return "mixed"
        return "hi"

    if not latin_words:
        return "en"

    strong_hits = sum(1 for w in latin_words if w in _STRONG_HINGLISH_MARKERS)
    secondary_hits = sum(1 for w in latin_words if w in _SECONDARY_HINGLISH_MARKERS)

    if strong_hits >= 1 or secondary_hits >= 2:
        # Distinguish heavily English mixed sentences vs predominantly Hinglish
        if strong_hits == 1 and len(latin_words) >= 5 and secondary_hits == 0:
            return "mixed"
        return "hinglish"
    return "en"


def normalize_multilingual_text(message: str) -> str:
    """Normalize Hindi (Devanagari) and Roman Hinglish phrasing for intent extraction.

    Preserves restaurant names, dish names, IDs, and prices.
    Explicitly leaves ambiguous phrases like 'Haan, baad mein' or 'Theek hai, dekhte hain'
    untranslated to confirm so they NEVER bypass the deterministic confirmation gate.
    """
    text = (message or "").strip()
    if not text:
        return text

    if _DEVANAGARI_RE.search(text):
        out = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
        for src, dst in _DEVANAGARI_MAP:
            if src in out:
                out = out.replace(src, f" {dst} ")
        out = re.sub(r"(\d+)\s+rs\s+under\b", r"under \1", out)
        return re.sub(r"\s+", " ", out).strip()

    out = text
    for pattern, repl in _HINGLISH_RULES:
        out = pattern.sub(repl, out)
    return re.sub(r"\s+", " ", out).strip()


def localize_reply(lang: DetectedLanguage | str | None, *, en: str, hinglish: str, hi: str) -> str:
    """Pick the matching language response template while keeping IDs/names/prices intact."""
    if lang == "hi":
        return hi
    if lang in ("hinglish", "mixed"):
        return hinglish
    return en
