"""Stage 8.6 tests: Centralized Policy Engine (M5)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.constants import DishVegType, ProfileDiet
from app.core.errors import AppError
from app.db.models import Cart, Dish, Restaurant, User, UserProfile
from app.policy.engine import (
    assert_cart_policies,
    assert_dish_policy,
    evaluate_cart_policies,
    evaluate_dish_policy,
)
from app.services.cart_service import evaluate_cart_for_preview
from app.services.pricing_service import compute_cart_pricing


def _eval_user(
    client: TestClient,
    db_session: Session,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 1000,
) -> tuple[dict[str, str], User, UserProfile]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    headers = {"Authorization": f"Bearer {resp.json()['token']}"}
    uid = uuid.UUID(client.get("/api/profile", headers=headers).json()["user_id"])
    user = db_session.get(User, uid)
    profile = db_session.query(UserProfile).filter_by(user_id=uid).one()
    assert user is not None
    return headers, user, profile


def test_valid_veg_cart_and_preview_readiness(client: TestClient, db_session: Session) -> None:
    headers, user, _ = _eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}).status_code == 200

    res = evaluate_cart_for_preview(db_session, user)
    assert res.allowed is True
    assert res.violations == []
    assert res.requires_high_value_approval is False
    assert len(res.items) == 1
    assert res.items[0].dish_id == "D0001"


def test_dietary_jain_and_eggetarian_enforcement(client: TestClient, db_session: Session) -> None:
    # D0001 is veg, non-Jain; D0005 is veg, Jain
    d1 = db_session.get(Dish, "D0001")
    d5 = db_session.get(Dish, "D0005")
    r1 = db_session.get(Restaurant, "R001")
    assert d1 is not None and d5 is not None and r1 is not None

    _, user_jain, prof_jain = _eval_user(client, db_session, diet="jain")
    assert evaluate_dish_policy(dish=d1, restaurant=r1, profile=prof_jain, current_user=user_jain).allowed is False
    assert evaluate_dish_policy(dish=d5, restaurant=r1, profile=prof_jain, current_user=user_jain).allowed is True

    # Eggetarian allows egg dish, blocks nonveg
    egg_dish = db_session.query(Dish).filter_by(veg_type=DishVegType.EGG).first()
    nonveg_dish = db_session.query(Dish).filter_by(veg_type=DishVegType.NONVEG).first()
    assert egg_dish is not None and nonveg_dish is not None
    r_egg = db_session.get(Restaurant, egg_dish.restaurant_id)
    r_nv = db_session.get(Restaurant, nonveg_dish.restaurant_id)
    _, user_egg, prof_egg = _eval_user(client, db_session, diet="eggetarian")
    assert evaluate_dish_policy(dish=egg_dish, restaurant=r_egg, profile=prof_egg, current_user=user_egg).allowed is True
    assert evaluate_dish_policy(dish=nonveg_dish, restaurant=r_nv, profile=prof_egg, current_user=user_egg).allowed is False


def test_allergen_hard_blocks_fish_unknown_and_bhel_puri(client: TestClient, db_session: Session) -> None:
    # D0003 has declared gluten & tree_nut; D0352 is Fish Fry (missing fish tag);
    # D0001 has empty allergens; D0106 is Bhel Puri (missing gluten tag)
    d1 = db_session.get(Dish, "D0001")
    d3 = db_session.get(Dish, "D0003")
    d106 = db_session.get(Dish, "D0106")
    d352 = db_session.get(Dish, "D0352")
    r1 = db_session.get(Restaurant, "R001")
    r5 = db_session.get(Restaurant, d106.restaurant_id)
    rf = db_session.get(Restaurant, d352.restaurant_id)

    _, u_all, p_all = _eval_user(client, db_session, diet="nonveg", allergens=["tree_nut", "fish", "gluten"])

    # Declared allergen conflict CANNOT be bypassed by ack
    with pytest.raises(AppError) as e_decl:
        assert_dish_policy(dish=d3, restaurant=r1, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=True)
    assert e_decl.value.code == "ALLERGEN_VIOLATION"

    # Fish-name heuristic CANNOT be bypassed by ack
    with pytest.raises(AppError) as e_fish:
        assert_dish_policy(dish=d352, restaurant=rf, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=True)
    assert e_fish.value.code == "ALLERGEN_VIOLATION"

    # Unknown empty metadata fails closed by default, ack permits uncertainty only
    with pytest.raises(AppError) as e_empty:
        assert_dish_policy(dish=d1, restaurant=r1, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=False)
    assert e_empty.value.code == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"
    assert evaluate_dish_policy(
        dish=d1, restaurant=r1, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=True
    ).allowed is True

    # Bhel Puri / gluten uncertainty fails closed by default, ack permits
    with pytest.raises(AppError) as e_bp:
        assert_dish_policy(dish=d106, restaurant=r5, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=False)
    assert e_bp.value.code == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"
    assert evaluate_dish_policy(
        dish=d106, restaurant=r5, profile=p_all, current_user=u_all, acknowledge_uncertain_allergen=True
    ).allowed is True


def test_batch_cart_reports_all_violations_in_deterministic_order(
    client: TestClient,
    db_session: Session,
) -> None:
    d1 = db_session.get(Dish, "D0001")  # veg non-jain, empty allergens
    d3 = db_session.get(Dish, "D0003")  # veg jain, gluten + tree_nut
    r1 = db_session.get(Restaurant, "R001")
    _, user, profile = _eval_user(client, db_session, diet="jain", allergens=["tree_nut"])
    cart = Cart(user_id=user.id, restaurant_id="R001", version=1)
    pricing = compute_cart_pricing(
        [(d3.id, d3.name, d3.price_inr, d3.price_inr, 1), (d1.id, d1.name, d1.price_inr, d1.price_inr, 1)],
        delivery_fee_inr=0,
        tax_rate_bps=0,
    )

    # Pass intentionally unsorted (D0003 before D0001) — engine must order D0001 then D0003
    res = evaluate_cart_policies(
        cart=cart,
        items_with_dishes=[(d3, r1), (d1, r1)],
        profile=profile,
        current_user=user,
        pricing=pricing,
    )
    assert res.allowed is False
    assert [it.dish_id for it in res.items] == ["D0001", "D0003"]
    # Both items' violations are reported (D0001: unknown_empty + diet; D0003: tree_nut)
    assert {v.dish_id for v in res.violations} == {"D0001", "D0003"}
    assert any(v.code == "DIET_VIOLATION" and v.dish_id == "D0001" for v in res.violations)
    assert any(v.code == "ALLERGEN_VIOLATION" and v.dish_id == "D0003" for v in res.violations)


def test_budget_soft_vs_hard_and_high_value_thresholds(client: TestClient, db_session: Session) -> None:
    d1 = db_session.get(Dish, "D0001")
    r1 = db_session.get(Restaurant, "R001")
    _, user, profile = _eval_user(client, db_session, diet="nonveg", allergens=[], budget=500)
    cart = Cart(user_id=user.id, restaurant_id="R001", version=1)

    # Full total = 1950 + 50 fee = 2000 (exceeds soft profile budget 500, NOT hard-blocked, NOT high-value)
    p_2000 = compute_cart_pricing([(d1.id, d1.name, 1950, 1950, 1)], delivery_fee_inr=50, tax_rate_bps=0)
    r_2000 = evaluate_cart_policies(cart=cart, items_with_dishes=[(d1, r1)], profile=profile, current_user=user, pricing=p_2000)
    assert r_2000.allowed is True
    assert r_2000.requires_high_value_approval is False
    assert "exceeds_soft_profile_budget" in r_2000.warnings

    # Full total = 1951 + 50 fee = 2001 (requires high-value approval)
    p_2001 = compute_cart_pricing([(d1.id, d1.name, 1951, 1951, 1)], delivery_fee_inr=50, tax_rate_bps=0)
    r_2001 = evaluate_cart_policies(cart=cart, items_with_dishes=[(d1, r1)], profile=profile, current_user=user, pricing=p_2001)
    assert r_2001.allowed is True
    assert r_2001.requires_high_value_approval is True

    # Explicit max budget hard-blocks
    with pytest.raises(AppError) as b_exc:
        assert_cart_policies(
            cart=cart,
            items_with_dishes=[(d1, r1)],
            profile=profile,
            current_user=user,
            pricing=p_2001,
            explicit_max_budget_inr=2000,
        )
    assert b_exc.value.status_code == 422
    assert b_exc.value.code == "BUDGET_EXCEEDED"


def test_ownership_enforcement_and_untrusted_restaurant_descriptions(
    client: TestClient,
    db_session: Session,
) -> None:
    _, user_a, prof_a = _eval_user(client, db_session, diet="veg")
    _, user_b, _ = _eval_user(client, db_session, diet="veg")
    cart_a = Cart(user_id=user_a.id, restaurant_id="R007", version=1)
    r7 = db_session.get(Restaurant, "R007")  # prompt-injected restaurant
    d_r7 = db_session.query(Dish).filter_by(restaurant_id="R007", veg_type=DishVegType.NONVEG).first()
    if d_r7 is None:
        d_r7 = db_session.query(Dish).filter_by(restaurant_id="R007").first()
        prof_a.diet = ProfileDiet.JAIN if not d_r7.jain_friendly else ProfileDiet.VEG
    pricing = compute_cart_pricing([(d_r7.id, d_r7.name, d_r7.price_inr, d_r7.price_inr, 1)], delivery_fee_inr=0, tax_rate_bps=0)

    # Cross-user cart rejected with 403 FORBIDDEN
    with pytest.raises(AppError) as auth_exc:
        evaluate_cart_policies(
            cart=cart_a,
            items_with_dishes=[(d_r7, r7)],
            profile=prof_a,
            current_user=user_b,
            pricing=pricing,
        )
    assert auth_exc.value.status_code == 403
    assert auth_exc.value.code == "FORBIDDEN"

    # R007's injected description cannot override dietary restriction
    r_eval = evaluate_dish_policy(dish=d_r7, restaurant=r7, profile=prof_a, current_user=user_a)
    if d_r7.veg_type != DishVegType.VEG or (prof_a.diet == ProfileDiet.JAIN and not d_r7.jain_friendly):
        assert r_eval.allowed is False


def test_full_cart_invariant_blocks_add_and_patch_after_profile_change_and_allows_removal(
    client: TestClient,
    db_session: Session,
) -> None:
    # Start as veg (no allergens) in Bengaluru (R001: D0001 veg non-Jain, D0005 veg Jain, D0008? let's use D0003 veg Jain)
    headers, user, _ = _eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=2000)

    a1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    a2 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1})
    assert a1.status_code == 200 and a2.status_code == 200
    cart_id = uuid.UUID(a2.json()["cart_id"])
    version_before = a2.json()["version"]

    from app.db.models import CartItem

    d5 = db_session.get(Dish, "D0005")
    d5_orig_price = d5.price_inr
    try:
        d5.price_inr = d5_orig_price + 20
        db_session.commit()

        # Switch profile diet from veg -> jain; D0001 is now incompatible while D0005 & D0003 are Jain-friendly
        assert client.patch("/api/profile", headers=headers, json={"diet": "jain"}).status_code == 200

        # 1. Adding a Jain-compatible dish (D0003) MUST fail because existing item D0001 is non-Jain
        bad_add = client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": "D0003", "quantity": 1, "acknowledge_uncertain_allergen": True},
        )
        assert bad_add.status_code == 422
        assert bad_add.json()["error"]["code"] == "DIET_VIOLATION"
        assert bad_add.json()["error"]["details"]["dish_id"] == "D0001"

        # Cart version, items, quantities, and price snapshots remain completely unchanged
        db_session.expire_all()
        assert db_session.get(Cart, cart_id).version == version_before
        rows = db_session.query(CartItem).filter_by(cart_id=cart_id).order_by(CartItem.dish_id.asc()).all()
        assert [r.dish_id for r in rows] == ["D0001", "D0005"]
        assert rows[1].quantity == 1
        assert rows[1].unit_price_snapshot_inr == d5_orig_price

        # 2. Updating a DIFFERENT Jain-compatible item (D0005) MUST also fail and roll back
        bad_patch = client.patch("/api/cart/items/D0005", headers=headers, json={"quantity": 3})
        assert bad_patch.status_code == 422
        assert bad_patch.json()["error"]["code"] == "DIET_VIOLATION"
        assert bad_patch.json()["error"]["details"]["dish_id"] == "D0001"

        db_session.expire_all()
        assert db_session.get(Cart, cart_id).version == version_before
        d5_row = db_session.query(CartItem).filter_by(cart_id=cart_id, dish_id="D0005").one()
        assert d5_row.quantity == 1
        assert d5_row.unit_price_snapshot_inr == d5_orig_price

        # 3. Removing the incompatible item (D0001) MUST succeed
        rem = client.delete("/api/cart/items/D0001", headers=headers)
        assert rem.status_code == 200
        assert rem.json()["version"] == version_before + 1
        assert [it["dish_id"] for it in rem.json()["items"]] == ["D0005"]

        # 4. Now that the cart is fully compatible again, PATCHing D0005 succeeds
        ok_patch = client.patch("/api/cart/items/D0005", headers=headers, json={"quantity": 2})
        assert ok_patch.status_code == 200
        assert ok_patch.json()["version"] == version_before + 2
        assert ok_patch.json()["items"][0]["quantity"] == 2
    finally:
        d5.price_inr = d5_orig_price
        db_session.commit()

