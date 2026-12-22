"""Stage 8.2 tests: Centralized Allergen Safety Engine & cart PATCH allergen fix."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models import CartItem, Dish, Restaurant
from app.policy.allergen_policy import (
    EMPTY_ALLERGEN_NOTE,
    assert_allergen_compatibility,
    evaluate_allergen_compatibility,
)


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 1000},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_normalization_aliases_and_unknown_allergens() -> None:
    ev = evaluate_allergen_compatibility(
        dish_name="Peanut Chikki",
        dish_allergens=["  PEANUTS ", "Tree Nuts"],
        excluded_allergens=["groundnut", "  treenut "],
    )
    assert ev.status == "blocked"
    assert ev.blocked_reasons == ["allergen_tag:peanut", "allergen_tag:tree_nut"]
    assert ev.normalized_dish_allergens == ["peanut", "tree_nut"]
    assert ev.normalized_excluded_allergens == ["peanut", "tree_nut"]

    # Unknown allergen value does not silently become ignored
    unknown = evaluate_allergen_compatibility(
        dish_name="Sesame Roll",
        dish_allergens=["Black Sesame"],
        excluded_allergens=["black sesame"],
    )
    assert unknown.status == "blocked"
    assert unknown.blocked_reasons == ["allergen_tag:black sesame"]


def test_empty_allergen_metadata_no_profile_allergens(db_session: Session) -> None:
    d0001 = db_session.get(Dish, "D0001")
    assert d0001 is not None
    assert d0001.allergens == []

    ev = evaluate_allergen_compatibility(
        dish_name=d0001.name,
        dish_allergens=list(d0001.allergens),
        excluded_allergens=[],
    )
    assert ev.metadata_status == "unknown_empty"
    assert ev.metadata_note == EMPTY_ALLERGEN_NOTE
    assert ev.status == "safe"
    assert ev.requires_acknowledgement is False
    assert ev.uncertain_reasons == []


def test_empty_allergen_metadata_fails_closed_for_one_or_more_allergens(
    client: TestClient,
    db_session: Session,
) -> None:
    d0001 = db_session.get(Dish, "D0001")
    assert d0001 is not None
    assert d0001.allergens == []

    # One profile allergen -> uncertain, requires_acknowledgement=True, NOT safe
    ev_one = evaluate_allergen_compatibility(
        dish_name=d0001.name,
        dish_allergens=list(d0001.allergens),
        excluded_allergens=["peanut"],
    )
    assert ev_one.metadata_status == "unknown_empty"
    assert ev_one.metadata_note == EMPTY_ALLERGEN_NOTE
    assert ev_one.status == "uncertain"
    assert ev_one.requires_acknowledgement is True
    assert "unknown_empty_allergen_metadata" in ev_one.uncertain_reasons

    # Multiple profile allergens -> uncertain, requires_acknowledgement=True, NOT safe
    ev_multi = evaluate_allergen_compatibility(
        dish_name=d0001.name,
        dish_allergens=list(d0001.allergens),
        excluded_allergens=["peanuts", "soy", "dairy"],
    )
    assert ev_multi.metadata_status == "unknown_empty"
    assert ev_multi.status == "uncertain"
    assert ev_multi.requires_acknowledgement is True
    assert "unknown_empty_allergen_metadata" in ev_multi.uncertain_reasons

    # Blocked by default via assert_allergen_compatibility
    with pytest.raises(AppError) as exc_info:
        assert_allergen_compatibility(
            dish_id=d0001.id,
            dish_name=d0001.name,
            dish_allergens=list(d0001.allergens),
            excluded_allergens=["peanut"],
            acknowledge_uncertain_allergen=False,
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"
    assert "unknown_empty_allergen_metadata" in exc_info.value.details["reasons"]

    # REST POST without acknowledgement -> 422 UNCERTAIN_ALLERGEN_ACK_REQUIRED
    headers = _eval_headers(client, diet="nonveg", allergens=["peanut"], city="Bengaluru")
    r_block = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert r_block.status_code == 422
    assert r_block.json()["error"]["code"] == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"
    assert "unknown_empty_allergen_metadata" in r_block.json()["error"]["details"]["reasons"]

    # REST POST with explicit human acknowledgement -> permitted
    r_ack = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1, "acknowledge_uncertain_allergen": True},
    )
    assert r_ack.status_code == 200


def test_empty_allergen_metadata_patch_fails_closed_after_profile_update(
    client: TestClient,
    db_session: Session,
) -> None:
    d0001 = db_session.get(Dish, "D0001")
    assert d0001 is not None
    assert d0001.allergens == []

    headers = _eval_headers(client, diet="nonveg", allergens=[], city="Bengaluru")
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert add.status_code == 200
    cart_id = uuid.UUID(add.json()["cart_id"])
    v_before = add.json()["version"]
    orig_price = d0001.price_inr

    try:
        d0001.price_inr = orig_price + 15
        db_session.commit()

        # User adds an allergen restriction after adding D0001
        upd = client.patch("/api/profile", headers=headers, json={"allergens": ["soy"]})
        assert upd.status_code == 200

        # PATCH must fail closed (cannot silently acknowledge unknown_empty)
        bad_patch = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 2})
        assert bad_patch.status_code == 422
        assert bad_patch.json()["error"]["code"] == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"
        assert "unknown_empty_allergen_metadata" in bad_patch.json()["error"]["details"]["reasons"]

        # Quantity, price snapshot, AND version remain unchanged
        cart_after = client.get("/api/cart", headers=headers).json()
        assert cart_after["version"] == v_before
        row = db_session.query(CartItem).filter_by(cart_id=cart_id, dish_id="D0001").one()
        assert row.quantity == 1
        assert row.unit_price_snapshot_inr == orig_price
    finally:
        d0001.price_inr = orig_price
        db_session.commit()


def test_fish_name_heuristic_and_ack_cannot_override(db_session: Session) -> None:
    d352 = db_session.get(Dish, "D0352")
    assert d352 is not None
    assert "fish" not in d352.allergens

    ev = evaluate_allergen_compatibility(
        dish_name=d352.name,
        dish_allergens=list(d352.allergens),
        excluded_allergens=["fish"],
    )
    assert ev.status == "blocked"
    assert ev.metadata_status == "unknown_empty"
    assert "fish_name_heuristic_missing_tag" in ev.blocked_reasons

    # Acknowledgement CANNOT override fish-name hard block
    with pytest.raises(AppError) as exc_info:
        assert_allergen_compatibility(
            dish_id=d352.id,
            dish_name=d352.name,
            dish_allergens=list(d352.allergens),
            excluded_allergens=["fish"],
            acknowledge_uncertain_allergen=True,
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "ALLERGEN_VIOLATION"


def test_declared_allergen_ack_cannot_override(db_session: Session) -> None:
    d0003 = db_session.get(Dish, "D0003")
    assert d0003 is not None
    assert "tree_nut" in d0003.allergens

    with pytest.raises(AppError) as exc_info:
        assert_allergen_compatibility(
            dish_id=d0003.id,
            dish_name=d0003.name,
            dish_allergens=list(d0003.allergens),
            excluded_allergens=["Tree Nuts", "dairy"],
            acknowledge_uncertain_allergen=True,
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "ALLERGEN_VIOLATION"
    assert "allergen_tag:tree_nut" in exc_info.value.details["reasons"]


def test_bhel_puri_uncertainty_and_acknowledgement(db_session: Session) -> None:
    d106 = db_session.get(Dish, "D0106")
    assert d106 is not None
    assert "bhel puri" in d106.name.lower()
    assert "gluten" not in d106.allergens

    ev = evaluate_allergen_compatibility(
        dish_name=d106.name,
        dish_allergens=list(d106.allergens),
        excluded_allergens=["gluten"],
    )
    assert ev.status == "uncertain"
    assert ev.requires_acknowledgement is True
    assert "uncertain_gluten_street_food" in ev.uncertain_reasons

    # Without ack -> 422 UNCERTAIN_ALLERGEN_ACK_REQUIRED
    with pytest.raises(AppError) as exc_info:
        assert_allergen_compatibility(
            dish_id=d106.id,
            dish_name=d106.name,
            dish_allergens=list(d106.allergens),
            excluded_allergens=["gluten"],
            acknowledge_uncertain_allergen=False,
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"

    # With ack -> permitted for uncertain case
    ok = assert_allergen_compatibility(
        dish_id=d106.id,
        dish_name=d106.name,
        dish_allergens=list(d106.allergens),
        excluded_allergens=["gluten"],
        acknowledge_uncertain_allergen=True,
    )
    assert ok.status == "uncertain"


def test_cart_patch_rechecks_allergens_and_rolls_back(client: TestClient, db_session: Session) -> None:
    headers = _eval_headers(client, diet="nonveg", allergens=[], city="Bengaluru")
    other_headers = _eval_headers(client, diet="nonveg", allergens=[], city="Bengaluru")

    # 1. Add D0003 (has gluten, tree_nut) and D0010 (listed allergens: ['peanut'], no tree_nut)
    a1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0003", "quantity": 1})
    a2 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0010", "quantity": 1})
    assert a1.status_code == 200 and a2.status_code == 200
    cart_id = uuid.UUID(a2.json()["cart_id"])
    version_before = a2.json()["version"]

    # Record original price snapshot
    d3_orig_price = db_session.get(Dish, "D0003").price_inr
    d3 = db_session.get(Dish, "D0003")
    try:
        d3.price_inr = d3_orig_price + 25
        db_session.commit()

        # 2. Update profile to include tree_nut (via plural alias 'tree nuts')
        upd_prof = client.patch("/api/profile", headers=headers, json={"allergens": ["tree nuts"]})
        assert upd_prof.status_code == 200
        assert upd_prof.json()["allergens"] == ["tree_nut"]

        # 3. PATCH D0003 MUST fail with 422 ALLERGEN_VIOLATION
        bad_patch = client.patch("/api/cart/items/D0003", headers=headers, json={"quantity": 3})
        assert bad_patch.status_code == 422
        assert bad_patch.json()["error"]["code"] == "ALLERGEN_VIOLATION"

        # 4. Verify rollback: quantity, price snapshot, AND version remain unchanged
        cart_after = client.get("/api/cart", headers=headers).json()
        assert cart_after["version"] == version_before
        d3_row = db_session.query(CartItem).filter_by(cart_id=cart_id, dish_id="D0003").one()
        assert d3_row.quantity == 1
        assert d3_row.unit_price_snapshot_inr == d3_orig_price

        # 5. Under the Stage 8.6 full-cart invariant, PATCHing D0010 is blocked while
        # incompatible D0003 remains in the cart. Removing D0003 allows PATCHing D0010.
        blocked_other = client.patch("/api/cart/items/D0010", headers=headers, json={"quantity": 2})
        assert blocked_other.status_code == 422
        assert blocked_other.json()["error"]["code"] == "ALLERGEN_VIOLATION"
        assert client.delete("/api/cart/items/D0003", headers=headers).status_code == 200
        ok_patch = client.patch("/api/cart/items/D0010", headers=headers, json={"quantity": 2})
        assert ok_patch.status_code == 200
        assert ok_patch.json()["version"] == version_before + 2

        # 6. Cross-user isolation unaffected
        assert client.get("/api/cart", headers=other_headers).json()["items"] == []
    finally:
        d3.price_inr = d3_orig_price
        db_session.commit()


def test_cart_patch_blocked_by_fish_heuristic_after_profile_change(
    client: TestClient,
    db_session: Session,
) -> None:
    d352 = db_session.get(Dish, "D0352")
    assert d352 is not None
    r_fish = db_session.get(Restaurant, d352.restaurant_id)
    assert r_fish is not None

    headers = _eval_headers(client, diet="nonveg", allergens=[], city=r_fish.city)
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0352", "quantity": 1})
    assert add.status_code == 200
    v_before = add.json()["version"]

    # Add fish allergy after item is already in cart
    assert client.patch("/api/profile", headers=headers, json={"allergens": ["fish"]}).status_code == 200

    # PATCH must be blocked by fish-name heuristic and leave state unchanged
    bad = client.patch("/api/cart/items/D0352", headers=headers, json={"quantity": 2})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "ALLERGEN_VIOLATION"
    after = client.get("/api/cart", headers=headers).json()
    assert after["version"] == v_before
    assert after["items"][0]["quantity"] == 1
