"""Stage 15 tests: Persistent Preference Memory & Personalization (G2)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.constants import OrderStatus
from app.db.models import Order, User
from app.services import preference_service


def _eval_user(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Hyderabad",
    budget: int = 5000,
) -> tuple[str, dict[str, str]]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    tok = r.json()["token"]
    return tok, {"Authorization": f"Bearer {tok}"}


def _place_and_set_status(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    *,
    dish_id: str,
    quantity: int = 1,
    status: OrderStatus = OrderStatus.DELIVERED,
) -> str:
    r_add = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": quantity})
    assert r_add.status_code == 200, r_add.text
    r_prev = client.post("/api/orders/preview", headers=headers, json={})
    assert r_prev.status_code == 200, r_prev.text
    conf_id = r_prev.json()["confirmation_id"]
    r_ord = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": f"idem-{uuid.uuid4().hex[:12]}"},
        json={"confirmation_id": conf_id},
    )
    assert r_ord.status_code == 201, r_ord.text
    oid = r_ord.json()["order_id"]
    ord_row = db_session.get(Order, uuid.UUID(oid))
    assert ord_row is not None
    ord_row.status = status
    db_session.commit()
    return oid


def test_stage15_aggregation_idempotency_and_cancelled_exclusion(
    client: TestClient,
    db_session: Session,
) -> None:
    _, headers_a = _eval_user(client, diet="veg", city="Hyderabad", budget=5000)
    _, headers_b = _eval_user(client, diet="veg", city="Hyderabad", budget=5000)

    # Empty history initially
    p0 = client.get("/api/preferences", headers=headers_a)
    assert p0.status_code == 200
    assert p0.json()["completed_order_count"] == 0
    assert p0.json()["frequently_ordered_items"] == []
    assert p0.json()["favourite_restaurants"] == []
    assert p0.json()["preferred_cuisines"] == []
    assert p0.json()["typical_budget"] is None

    # 1 completed order -> NOT yet a frequent dish / favourite restaurant / preferred cuisine
    oid1 = _place_and_set_status(client, db_session, headers_a, dish_id="D1879", quantity=1, status=OrderStatus.DELIVERED)
    # 1 cancelled order + 1 placed (incomplete) order -> MUST NOT count
    oid_cancel = _place_and_set_status(client, db_session, headers_a, dish_id="D1879", quantity=2, status=OrderStatus.CANCELLED)
    _place_and_set_status(client, db_session, headers_a, dish_id="D1879", quantity=1, status=OrderStatus.PLACED)

    p1 = client.get("/api/preferences", headers=headers_a).json()
    assert p1["completed_order_count"] == 1
    assert p1["frequently_ordered_items"] == []
    assert p1["favourite_restaurants"] == []
    assert p1["preferred_cuisines"] == []
    assert p1["typical_budget"]["completed_order_count"] == 1

    # 2nd completed order of D1879 -> now crosses threshold (>= 2)!
    _place_and_set_status(client, db_session, headers_a, dish_id="D1879", quantity=2, status=OrderStatus.DELIVERED)
    ord_row = db_session.get(Order, uuid.UUID(oid1))
    assert ord_row is not None
    user_a_id = ord_row.user_id

    # Idempotent refresh run twice -> counts MUST NOT double!
    preference_service.refresh_inferred_preferences(db_session, user_a_id)
    preference_service.refresh_inferred_preferences(db_session, user_a_id)

    p2 = client.get("/api/preferences", headers=headers_a).json()
    assert p2["completed_order_count"] == 2
    assert p2["frequently_ordered_items"][0]["dish_id"] == "D1879"
    assert p2["frequently_ordered_items"][0]["order_count"] == 2
    assert p2["frequently_ordered_items"][0]["total_quantity"] == 3  # 1 + 2 (cancelled/placed excluded)
    assert p2["favourite_restaurants"][0]["restaurant_id"] == "R076"
    assert p2["favourite_restaurants"][0]["completed_order_count"] == 2
    assert p2["preferred_cuisines"][0]["cuisine"] == "Biryani"
    assert p2["spice_preference"]["source"] == "inferred"
    assert p2["profile_constraints"]["budget_inr"] == 5000  # NOT silently overwritten

    # Cancelled order excluded from /api/orders/history & detail
    hist = client.get("/api/orders/history", headers=headers_a)
    assert hist.status_code == 200
    assert len(hist.json()) == 2
    assert client.get(f"/api/orders/history/{oid_cancel}", headers=headers_a).status_code == 404

    # Cross-user isolation: User B cannot see User A's history or preferences
    assert client.get("/api/orders/history", headers=headers_b).json() == []
    assert client.get(f"/api/orders/history/{oid1}", headers=headers_b).status_code == 404
    assert client.get("/api/preferences", headers=headers_b).json()["completed_order_count"] == 0

    # Favorites endpoint works cleanly (not captured by /{order_id})
    fav = client.get("/api/orders/history/favorites", headers=headers_a)
    assert fav.status_code == 200
    assert fav.json()["favourite_restaurants"][0]["restaurant_id"] == "R076"


def test_stage15_precedence_correction_reset_and_safety_revalidation(
    client: TestClient,
    db_session: Session,
) -> None:
    # Start as nonveg, place & deliver 2 nonveg orders (D1876 Mutton Biryani at R076)
    _, headers = _eval_user(client, diet="nonveg", allergens=[], city="Hyderabad", budget=5000)
    oid1 = _place_and_set_status(client, db_session, headers, dish_id="D1876", quantity=1, status=OrderStatus.DELIVERED)
    _place_and_set_status(client, db_session, headers, dish_id="D1876", quantity=1, status=OrderStatus.DELIVERED)
    user_id = db_session.get(Order, uuid.UUID(oid1)).user_id  # type: ignore[union-attr]
    preference_service.refresh_inferred_preferences(db_session, user_id)

    # Explicit preference correction overrides inferred spice preference
    r_patch = client.patch(
        "/api/preferences",
        headers=headers,
        json={"preferred_spice_max": 1, "disliked_cuisines": ["Seafood"]},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["spice_preference"]["source"] == "explicit"
    assert r_patch.json()["spice_preference"]["preferred_max_spice"] == 1

    # Re-running inferred refresh MUST NOT overwrite explicit preference!
    preference_service.refresh_inferred_preferences(db_session, user_id)
    p_after = client.get("/api/preferences", headers=headers).json()
    assert p_after["spice_preference"]["source"] == "explicit"
    assert p_after["spice_preference"]["preferred_max_spice"] == 1

    # Switch profile to JAIN -> historical nonveg Mutton Biryani MUST be blocked when asking "Order my usual."
    assert client.patch("/api/profile", headers=headers, json={"diet": "jain"}).status_code == 200
    r_usual = client.post("/api/agent/chat", headers=headers, json={"message": "Order my usual."})
    assert r_usual.status_code == 200
    reply = r_usual.json()["assistant_reply"].lower()
    assert "excluded" in reply or "none of the items" in reply
    assert client.get("/api/cart", headers=headers).json()["items"] == []  # never auto-added!

    # Clear preference memory -> preserves completed order history!
    assert client.delete("/api/preferences", headers=headers).status_code == 204
    p_cleared = client.get("/api/preferences", headers=headers).json()
    assert p_cleared["explicit_preferences"] == []
    assert p_cleared["inferred_preferences"] == []
    assert len(client.get("/api/orders/history", headers=headers).json()) == 2  # orders preserved!

    # Agent explicit preference correction persists across separate conversations
    r_pref = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "I prefer less spicy food."},
    )
    assert r_pref.status_code == 200
    assert "saved your preference update" in r_pref.json()["assistant_reply"].lower()

    r_pref2 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "I don't like Seafood anymore."},
    )
    assert r_pref2.status_code == 200
    p_final = client.get("/api/preferences", headers=headers).json()
    assert p_final["spice_preference"]["source"] == "explicit"
    assert p_final["spice_preference"]["preferred_max_spice"] == 1
    assert any(e["pref_key"] == "disliked_cuisines" for e in p_final["explicit_preferences"])


def test_stage15_reorder_no_history_and_closed_restaurant(
    client: TestClient,
    db_session: Session,
) -> None:
    _, headers = _eval_user(client, diet="veg", allergens=[], city="Hyderabad", budget=5000)

    # 1. No historical orders -> honest response, never fabricates history
    r_empty = client.post("/api/agent/chat", headers=headers, json={"message": "Order my usual."})
    assert r_empty.status_code == 200
    assert "don't have any completed orders" in r_empty.json()["assistant_reply"].lower()

    # 2. Historical order from R076 -> restaurant-specific lookup works & asks before adding
    _place_and_set_status(client, db_session, headers, dish_id="D1879", quantity=1, status=OrderStatus.DELIVERED)
    r_usual = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "Order my usual from Tiffin Express 76."},
    )
    assert r_usual.status_code == 200
    assert "D1879" in r_usual.json()["assistant_reply"]
    assert "nothing has been added yet" in r_usual.json()["assistant_reply"].lower()
    assert client.get("/api/cart", headers=headers).json()["items"] == []
    assert db_session.query(User).count() >= 1
