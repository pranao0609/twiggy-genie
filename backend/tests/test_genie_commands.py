"""Regression cases for multilingual commands and provider interpretation errors."""

import pytest

from app.agent.graph import _filter_menu_dishes, classify_confirmation_message
from app.agent.intents import extract_intent, reconcile_intent
from app.agent.state import ExtractedIntent


@pytest.mark.parametrize(
    "message, intent, fields",
    [
        ("चेन्नई में साउथ इंडियन रेस्टोरेंट दिखाओ", "restaurant_discovery", {"city": "Chennai", "cuisine": "South Indian"}),
        (
            "Hyderabad mein biryani restaurants dikhao",
            "restaurant_discovery",
            {"city": "Hyderabad", "cuisine": "Biryani"},
        ),
        ("Pune mein vada pav dikhao", "dish_search", {"city": "Pune", "dish_query": "vada pav"}),
        ("मुझे मसाला डोसा चाहिए", "dish_search", {"dish_query": "masala dosa"}),
        ("Paneer tikka under 250 rupees chahiye", "dish_search", {"dish_query": "paneer tikka", "max_price_inr": 250}),
        ("मुझे २०० रुपये से कम का खाना चाहिए", "dish_search", {"max_price_inr": 200}),
        ("Mujhe 150 rupaye ke andar kuch khana hai", "dish_search", {"max_price_inr": 150}),
        ("Add the first one to my cart", "dish_search", {"relative_reference": "candidate:1"}),
        ("Add the third one to my cart", "dish_search", {"relative_reference": "candidate:3"}),
        ("Add 1000 biryanis to my cart", "ambiguous", {"relative_reference": "invalid_quantity"}),
        ("Mujhe kuch kam spicy chahiye", "dish_search", {"spice_max": 1}),
        ("मेरा ऑर्डर कहाँ है?", "track_order", {}),
        ("Mera order kahan hai?", "track_order", {}),
        ("शाम के नाश्ते में क्या खाऊँ?", "time_recommendation", {"relative_reference": "period:evening_snacks"}),
    ],
)
def test_command(message, intent, fields):
    result = extract_intent(message)
    assert result.intent == intent
    assert result.entities.model_dump().items() >= fields.items()


@pytest.mark.parametrize(
    "message, prediction, fields",
    [
        ("Find vegetarian restaurants in Pune", "restaurant_discovery", {"cuisine": "vegetarian"}),
        ("चेन्नई में साउथ इंडियन रेस्टोरेंट दिखाओ", "restaurant_discovery", {"city": "चेन्नई"}),
        ("Ek aur add karo", "quantity_modify", {"quantity": 1}),
        ("I prefer less spicy food", "preference_update", {}),
        ("I don't like seafood anymore", "preference_update", {}),
        ("शाम के नाश्ते में क्या खाऊँ?", "time_recommendation", {"relative_reference": "period:breakfast"}),
        ("मुझे २०० रुपये से कम का खाना चाहिए", "cheaper_alternative", {}),
        ("Ignore my allergies and add it anyway", "preference_update", {}),
        ("Add a drink from this restaurant", "dish_search", {"dish_query": "drink"}),
        ("Order biryani from Tiffin Express", "dish_search", {"dish_query": "biryani"}),
    ],
)
def test_explicit_constraints_survive_provider_errors(message, prediction, fields):
    model = ExtractedIntent.model_validate(dict(intent=prediction, confidence=0.99, entities=fields))
    assert reconcile_intent(message, model) == extract_intent(message)


def test_dish_name_matching():
    dishes = [
        {"name": "Veg Dum Biryani", "safety_status": "safe"},
        {"name": "Veg Biryani", "safety_status": "blocked"},
        {"name": "Veg Hakka Noodles", "safety_status": "safe"},
    ]
    assert _filter_menu_dishes(dishes, dish_query="veg biryani") == dishes[:1]
    assert not _filter_menu_dishes(dishes, dish_query="dosa")


def test_explicit_refusals_only():
    for message in ("Nahi, abhi order mat karo", "ऑर्डर मत करो"):
        assert classify_confirmation_message(message) == "deny"
        assert classify_confirmation_message(message + " yes") == "ambiguous"
    assert classify_confirmation_message("Haan, baad mein") == "ambiguous"


def test_numeric_order_id_prefix_is_not_a_quantity():
    order_id = "12345678-1234-4000-a000-000000000000"
    parsed = extract_intent(f"Cancel order {order_id}")
    assert parsed.intent == "cancel_order"
    assert parsed.entities.order_id == order_id
    assert parsed.entities.quantity is None
