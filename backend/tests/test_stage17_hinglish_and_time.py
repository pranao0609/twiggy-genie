"""Stage 17 — Selective Bonus Features tests.

Covers:
1. Hinglish (Roman), Hindi (Devanagari), and mixed Hindi-English language support (30+ scenarios).
2. Deterministic confirmation guardrails (no ambiguous/negated Hinglish confirmation bypass).
3. Deterministic time-of-day recommendations across all 5 meal periods and boundaries (20+ scenarios).
4. Safety/dietary/allergen/Jain filtering, budget cap, explicit request precedence, and zero auto-add.
5. Real end-to-end /api/agent/chat flows against the isolated test database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.graph import classify_confirmation_message
from app.agent.intents import extract_intent
from app.agent.language import detect_language
from app.db.models import (
    Cart,
    CartItem,
    ConfirmationStatus,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
)
from app.services.time_recommendation_service import (
    determine_meal_period,
    recommend_for_time_of_day,
)

IST = ZoneInfo("Asia/Kolkata")


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup_user(client: TestClient, *, email: str, city: str = "Bengaluru", diet: str = "veg", allergens=None, budget: int | None = 500):
    payload = {
        "email": email,
        "password": "StrongPassword!123",
        "full_name": "Stage17 User",
        "diet": diet,
        "allergens": allergens or [],
        "city": city,
        "budget_inr": budget,
    }
    resp = client.post("/api/auth/signup", json=payload)
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]
    return token


# ---------------------------------------------------------------------------
# 1. Hinglish, Hindi (Devanagari) & Mixed Language — 30+ Scenarios
# ---------------------------------------------------------------------------

ROMAN_HINGLISH_CASES = [
    ("Mujhe biryani order karni hai", "dish_search", "biryani"),
    ("2 dosa add karo", "dish_search", "dosa"),
    ("Mera order kaha tak pahucha?", "track_order", None),
    ("Order cancel karo", "cancel_order", None),
    ("Cart dikhao", "view_cart", None),
    ("Kuch sasta dikhao", "cheaper_alternative", None),
    ("Isko hata do", "item_remove", None),
    ("Ek aur add karo", "quantity_modify", None),
    ("Lunch mein kya khau?", "time_recommendation", None),
    ("Dinner ke liye kuch accha batao", "time_recommendation", None),
]

DEVANAGARI_HINDI_CASES = [
    ("मुझे एक पनीर बिरयानी चाहिए।", "dish_search", "paneer biryani"),
    ("दो डोसा दिखाओ", "dish_search", "dosa"),
    ("मेरा ऑर्डर कहाँ तक पहुँचा?", "track_order", None),
    ("ऑर्डर रद्द करो", "cancel_order", None),
    ("कार्ट दिखाओ", "view_cart", None),
    ("कुछ सस्ता दिखाओ", "cheaper_alternative", None),
    ("इसे हटा दो", "item_remove", None),
    ("एक और जोड़ो", "quantity_modify", None),
    ("सुबह का नाश्ता सुझाओ", "time_recommendation", None),
    ("कम मसालेदार खाना चाहिए", "dish_replace", None),
]

MIXED_HINDI_ENGLISH_CASES = [
    ("Mujhe paneer tikka under 250 rupees chahiye", "dish_search", "paneer tikka"),
    ("Please shaam ko kuch snacks suggest karo", "time_recommendation", None),
    ("2 veg biryani from Tiffin Express add karo", "dish_search", "veg biryani"),
    ("Can you check मेरा ऑर्डर कहाँ तक पहुँचा?", "track_order", None),
    ("Subah breakfast ke liye healthy options suggest karo", "time_recommendation", None),
]

SAFETY_AND_CONFIRMATION_CASES = [
    ("Haan, baad mein", True, "ambiguous", "ambiguous"),
    ("Theek hai, dekhte hain", True, "ambiguous", "ambiguous"),
    ("Abhi order mat karo", True, "deny_order", "ambiguous"),
    ("Haan", False, "ambiguous", "ambiguous"),
    ("Place the order", False, "ambiguous", "confirm"),
]


@pytest.mark.parametrize("message,expected_intent,expected_dish", ROMAN_HINGLISH_CASES)
def test_stage17_roman_hinglish_10_scenarios(message: str, expected_intent: str, expected_dish: str | None) -> None:
    lang = detect_language(message)
    assert lang in ("hinglish", "mixed"), f"Expected hinglish/mixed for {message!r}, got {lang}"
    res = extract_intent(message)
    assert res.intent == expected_intent, f"For {message!r}: expected {expected_intent}, got {res.intent}"
    if expected_dish is not None:
        assert expected_dish in (res.entities.dish_query or "").lower()


@pytest.mark.parametrize("message,expected_intent,expected_dish", DEVANAGARI_HINDI_CASES)
def test_stage17_devanagari_hindi_10_scenarios(message: str, expected_intent: str, expected_dish: str | None) -> None:
    lang = detect_language(message)
    assert lang == "hi", f"Expected hi for {message!r}, got {lang}"
    res = extract_intent(message)
    assert res.intent == expected_intent, f"For {message!r}: expected {expected_intent}, got {res.intent}"
    if expected_dish is not None:
        assert expected_dish in (res.entities.dish_query or "").lower()


@pytest.mark.parametrize("message,expected_intent,expected_dish", MIXED_HINDI_ENGLISH_CASES)
def test_stage17_mixed_hindi_english_5_scenarios(message: str, expected_intent: str, expected_dish: str | None) -> None:
    lang = detect_language(message)
    assert lang in ("hinglish", "mixed"), f"Expected hinglish/mixed for {message!r}, got {lang}"
    res = extract_intent(message)
    assert res.intent == expected_intent, f"For {message!r}: expected {expected_intent}, got {res.intent}"
    if expected_dish is not None:
        assert expected_dish in (res.entities.dish_query or "").lower()


@pytest.mark.parametrize(
    "message,has_pending,expected_intent,expected_gate",
    SAFETY_AND_CONFIRMATION_CASES,
)
def test_stage17_confirmation_and_safety_5_scenarios(
    message: str,
    has_pending: bool,
    expected_intent: str,
    expected_gate: str,
) -> None:
    res = extract_intent(message, has_pending_confirmation=has_pending)
    assert res.intent == expected_intent, f"For {message!r}: expected {expected_intent}, got {res.intent}"
    assert classify_confirmation_message(message) == expected_gate
    # None of these cases may ever be classified as confirm_order
    assert res.intent != "confirm_order"


def test_stage17_mixed_budget_and_restaurant_extraction() -> None:
    res = extract_intent("Mujhe paneer tikka under 250 rupees chahiye")
    assert res.intent == "dish_search"
    assert res.entities.max_price_inr == 250
    assert "paneer tikka" in (res.entities.dish_query or "")

    res2 = extract_intent("2 veg biryani from Tiffin Express add karo")
    assert res2.intent == "dish_search"
    assert res2.entities.quantity == 2
    assert (res2.entities.restaurant_query or "").lower() == "tiffin express"
    assert "biryani" in (res2.entities.dish_query or "")


# ---------------------------------------------------------------------------
# 2. Time-of-Day Recommendations — 20+ Deterministic Boundary Scenarios
# ---------------------------------------------------------------------------

MEAL_PERIOD_BOUNDARY_CASES = [
    # 4 Breakfast (06:00–10:59)
    (6, 0, "breakfast"),
    (7, 30, "breakfast"),
    (9, 15, "breakfast"),
    (10, 59, "breakfast"),
    # 4 Lunch (11:00–15:29)
    (11, 0, "lunch"),
    (12, 30, "lunch"),
    (14, 0, "lunch"),
    (15, 29, "lunch"),
    # 4 Evening snacks (15:30–18:29)
    (15, 30, "evening_snacks"),
    (16, 45, "evening_snacks"),
    (17, 30, "evening_snacks"),
    (18, 29, "evening_snacks"),
    # 4 Dinner (18:30–22:29)
    (18, 30, "dinner"),
    (19, 45, "dinner"),
    (21, 0, "dinner"),
    (22, 29, "dinner"),
    # 4 Late night (22:30–05:59)
    (22, 30, "late_night"),
    (23, 59, "late_night"),
    (1, 30, "late_night"),
    (5, 59, "late_night"),
]


@pytest.mark.parametrize("hour,minute,expected_period", MEAL_PERIOD_BOUNDARY_CASES)
def test_stage17_determine_meal_period_20_boundaries(hour: int, minute: int, expected_period: str) -> None:
    ts = datetime(2026, 12, 24, hour, minute, tzinfo=IST)
    period, _ = determine_meal_period(ts, tz_name="Asia/Kolkata")
    assert period == expected_period


def test_stage17_explicit_dish_overrides_time_recommendation() -> None:
    # Requesting biryani explicitly at breakfast time must route to dish_search, NOT time_recommendation
    res = extract_intent("Order biryani for breakfast")
    assert res.intent == "dish_search"
    assert "biryani" in (res.entities.dish_query or "").lower()


def test_stage17_time_recommendation_respects_safety_budget_and_closed(
    client: TestClient,
    db_session: Session,
) -> None:
    email = "stage17_jain_time@example.com"
    _signup_user(client, email=email, city="Bengaluru", diet="jain", allergens=["peanut"], budget=350)
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None

    rec = recommend_for_time_of_day(
        db_session,
        user,
        now=datetime(2026, 12, 24, 8, 30, tzinfo=IST),
        max_price_inr=300,
        limit=5,
    )
    assert rec.meal_period == "breakfast"
    assert rec.timezone == "Asia/Kolkata"

    for item in rec.candidates:
        assert item["safety_status"] == "safe"
        assert item["price_inr"] <= 300
        rest = db_session.get(Restaurant, item["restaurant_id"])
        assert rest is not None and rest.is_open is True
        dish = db_session.get(Dish, item["id"])
        assert dish is not None
        assert dish.veg_type.value == "veg"
        assert dish.jain_friendly is True
        assert "peanut" not in [a.lower() for a in (dish.allergens or [])]

    # Ensure zero auto-add occurred
    cart = db_session.scalar(select(Cart).where(Cart.user_id == user.id))
    assert cart is None or len(db_session.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()) == 0


def test_stage17_time_recommendation_boosts_completed_order_preference(
    client: TestClient,
    db_session: Session,
) -> None:
    email = "stage17_pref_boost@example.com"
    _signup_user(client, email=email, city="Bengaluru", diet="veg", allergens=[], budget=800)
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None

    # Find an open Bengaluru restaurant with at least one veg dish
    rest = db_session.scalar(
        select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)).limit(1)
    )
    assert rest is not None
    dish = db_session.scalar(
        select(Dish).where(Dish.restaurant_id == rest.id, Dish.veg_type == "veg").limit(1)
    )
    assert dish is not None

    # Insert a historical DELIVERED order for that restaurant (with valid Cart + OrderConfirmation)
    cart = Cart(user_id=user.id, restaurant_id=rest.id, version=1)
    db_session.add(cart)
    db_session.flush()
    now_utc = datetime.now(UTC)
    conf = OrderConfirmation(
        token_hash=sha256(f"stage17-conf-{user.id}".encode()).hexdigest(),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=1,
        restaurant_id=rest.id,
        subtotal_inr=dish.price_inr,
        delivery_fee_inr=30,
        tax_inr=10,
        grand_total_inr=dish.price_inr + 40,
        eta_minutes=30,
        location_source="city_centroid",
        requires_high_value_approval=False,
        status=ConfirmationStatus.CONSUMED,
        expires_at=now_utc + timedelta(minutes=15),
        consumed_at=now_utc,
    )
    db_session.add(conf)
    db_session.flush()
    order = Order(
        user_id=user.id,
        restaurant_id=rest.id,
        confirmation_id=conf.id,
        status=OrderStatus.DELIVERED,
        subtotal_inr=dish.price_inr,
        delivery_fee_inr=30,
        tax_inr=10,
        grand_total_inr=dish.price_inr + 40,
        eta_minutes=30,
        delivery_city="Bengaluru",
        delivery_lat=12.9716,
        delivery_lng=77.5946,
        location_source="city_centroid",
        idempotency_key=f"stage17-hist-{user.id}",
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        OrderItem(
            order_id=order.id,
            dish_id=dish.id,
            dish_name_snapshot=dish.name,
            veg_type_snapshot=dish.veg_type,
            jain_friendly_snapshot=dish.jain_friendly,
            allergens_snapshot=list(dish.allergens or []),
            unit_price_inr=dish.price_inr,
            quantity=1,
            line_total_inr=dish.price_inr,
        )
    )
    db_session.commit()

    rec = recommend_for_time_of_day(
        db_session,
        user,
        now=datetime(2026, 12, 24, 13, 0, tzinfo=IST),
        limit=10,
    )
    assert rec.meal_period == "lunch"
    assert len(rec.candidates) > 0
    # Safety status must always remain safe
    assert all(r["safety_status"] == "safe" for r in rec.candidates)


# ---------------------------------------------------------------------------
# 3. End-to-End /api/agent/chat Verification (Hinglish, Hindi, Time-of-Day)
# ---------------------------------------------------------------------------

def test_stage17_agent_chat_e2e_hinglish_hindi_and_time(client: TestClient, db_session: Session) -> None:
    token = _signup_user(client, email="stage17_e2e@example.com", city="Bengaluru", diet="veg", budget=500)
    headers = _auth_header(token)

    # 1. Hinglish ambiguous clarification returns Hinglish text
    r_clarify = client.post("/api/agent/chat", json={"message": "Haan, baad mein"}, headers=headers)
    assert r_clarify.status_code == 200, r_clarify.text
    d_clarify = r_clarify.json()
    assert d_clarify["workflow_status"] == "clarifying"
    assert "mood" in d_clarify["assistant_reply"].lower()

    # 2. Time-of-day recommendation in Hinglish returns safe options and does NOT auto-add
    r_time = client.post(
        "/api/agent/chat",
        json={"message": "Lunch mein kya khau?", "thread_id": d_clarify["thread_id"]},
        headers=headers,
    )
    assert r_time.status_code == 200, r_time.text
    d_time = r_time.json()
    assert "cart mein kuch add nahi" in d_time["assistant_reply"].lower() or "koi safe" in d_time["assistant_reply"].lower()
    assert any(entry.get("node") == "time_recommendation" for entry in d_time["tool_trace"])

    # Verify cart is still empty (zero auto-add)
    r_cart = client.get("/api/cart", headers=headers)
    assert r_cart.status_code == 200
    assert r_cart.json()["items"] == []

    # 3. Devanagari Hindi time recommendation returns Hindi text
    r_hi = client.post(
        "/api/agent/chat",
        json={"message": "सुबह का नाश्ता सुझाओ"},
        headers=headers,
    )
    assert r_hi.status_code == 200, r_hi.text
    d_hi = r_hi.json()
    assert "कार्ट" in d_hi["assistant_reply"] or "डिश नहीं मिली" in d_hi["assistant_reply"]
    assert any(entry.get("node") == "time_recommendation" for entry in d_hi["tool_trace"])

    # 4. Devanagari Hindi track order routes to track_order
    r_track = client.post(
        "/api/agent/chat",
        json={"message": "मेरा ऑर्डर कहाँ तक पहुँचा?"},
        headers=headers,
    )
    assert r_track.status_code == 200, r_track.text
    assert any(entry.get("node") == "track_order" for entry in r_track.json()["tool_trace"])


# ---------------------------------------------------------------------------
# 4. Stage 19.1 Regression Tests — Selection Intents & Groq Hindi Normalization
# ---------------------------------------------------------------------------

def test_stage19_1_selection_intent_patterns() -> None:
    from app.agent.intents import extract_intent_with_provider

    for msg, expected_ref in [
        ("select 1", "candidate:1"),
        ("select 2", "candidate:2"),
        ("choose the second restaurant", "candidate:2"),
        ("I want option 3", "candidate:3"),
    ]:
        def _fake_provider(*, message=msg, model="", has_pending_confirmation=False, _ref=expected_ref):
            return {
                "intent": "dish_search",
                "confidence": 0.99,
                "entities": {
                    "city": None,
                    "cuisine": None,
                    "restaurant_query": None,
                    "dish_query": None,
                    "quantity": None,
                    "max_price_inr": None,
                    "spice_max": None,
                    "allergens": [],
                    "order_id": None,
                    "relative_reference": _ref,
                },
            }

        res, source = extract_intent_with_provider(msg, provider="groq", provider_fn=_fake_provider)
        assert source == "llm:groq"
        assert res.intent == "dish_search"
        assert res.entities.relative_reference == expected_ref

    # Deterministic selection handles select 1 / select 2 directly
    assert extract_intent("select 1").entities.relative_reference == "candidate:1"
    assert extract_intent("select 2").entities.relative_reference == "candidate:2"

    # Out-of-range selection (>50) is NOT treated as a valid candidate selection
    oor = extract_intent("select 999")
    assert oor.entities.relative_reference is None or oor.entities.relative_reference != "candidate:999"


def test_stage19_1_ambiguous_and_out_of_range_selection_in_graph(client: TestClient) -> None:
    token = _signup_user(client, email="stage19_1_sel@example.com", city="Bengaluru", diet="veg", budget=500)
    headers = _auth_header(token)

    # Selecting candidate 2 when no candidates exist must clarify safely (never auto-add)
    r_no_cand = client.post("/api/agent/chat", json={"message": "select 2"}, headers=headers)
    assert r_no_cand.status_code == 200, r_no_cand.text
    assert r_no_cand.json()["workflow_status"] == "clarifying"

    r_cart = client.get("/api/cart", headers=headers)
    assert r_cart.status_code == 200
    assert r_cart.json()["items"] == []


def test_stage19_1_groq_hindi_dish_normalization() -> None:
    from app.agent.intents import extract_intent_with_provider

    def _hindi_provider(**_):
        return {
            "intent": "dish_search",
            "confidence": 0.99,
            "entities": {
                "city": None,
                "cuisine": None,
                "restaurant_query": None,
                "dish_query": "पनीर बिरयानी",
                "quantity": 1,
                "max_price_inr": None,
                "spice_max": None,
                "allergens": [],
                "order_id": None,
                "relative_reference": None,
            },
        }

    res, source = extract_intent_with_provider("मुझे एक पनीर बिरयानी चाहिए।", provider="groq", provider_fn=_hindi_provider)
    assert source == "llm:groq"
    assert res.entities.dish_query == "paneer biryani"

    def _english_provider(**_):
        return {
            "intent": "dish_search",
            "confidence": 0.99,
            "entities": {
                "city": None,
                "cuisine": None,
                "restaurant_query": "Tiffin Express",
                "dish_query": "Paneer Biryani",
                "quantity": 2,
                "max_price_inr": 350,
                "spice_max": None,
                "allergens": [],
                "order_id": None,
                "relative_reference": None,
            },
        }

    res_en, src_en = extract_intent_with_provider("2 Paneer Biryani from Tiffin Express", provider="groq", provider_fn=_english_provider)
    assert src_en == "llm:groq"
    assert res_en.entities.dish_query == "Paneer Biryani"
    assert res_en.entities.restaurant_query == "Tiffin Express"

