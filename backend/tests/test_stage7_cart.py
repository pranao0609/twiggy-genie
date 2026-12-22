"""Stage 7 tests: Cart Management, Pricing Engine, Versioning, Concurrency, and Safety."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.constants import ConfirmationStatus
from app.db.models import Dish, HighValueApproval, OrderConfirmation, User
from app.schemas.cart import AddCartItemRequest
from app.services.cart_service import add_item_to_cart
from app.services.pricing_service import calculate_tax_inr

CLOSED_RESTAURANT_IDS = ("R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117")


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 1000,
) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_cart_lifecycle_crud_and_duplicate_merging(client: TestClient) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru")

    # Lazy create on GET /api/cart
    c0 = client.get("/api/cart", headers=headers)
    assert c0.status_code == 200
    b0 = c0.json()
    assert b0["version"] == 1
    assert b0["items"] == []
    assert b0["grand_total_inr"] == 0
    assert b0["currency"] == "INR"

    # GET again does not bump version
    assert client.get("/api/cart", headers=headers).json()["version"] == 1

    # Add D0001 (₹343, R001) qty 2
    a1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})
    assert a1.status_code == 200
    assert a1.json()["version"] == 2
    assert a1.json()["subtotal_inr"] == 686
    assert a1.json()["grand_total_inr"] == 686
    assert a1.json()["items"][0]["quantity"] == 2

    # Duplicate dish increments quantity (2 + 3 = 5)
    a2 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 3})
    assert a2.status_code == 200
    assert a2.json()["version"] == 3
    assert a2.json()["items"][0]["quantity"] == 5

    # Combined quantity > 50 rejected (5 + 46 = 51) without truncation
    too_many = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 46})
    assert too_many.status_code == 400
    assert too_many.json()["error"]["code"] == "INVALID_QUANTITY"
    assert client.get("/api/cart", headers=headers).json()["items"][0]["quantity"] == 5

    # Update quantity via PATCH
    upd = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 1})
    assert upd.status_code == 200
    assert upd.json()["version"] == 4
    assert upd.json()["items"][0]["quantity"] == 1

    # Add second item D0005, then DELETE D0001
    a3 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1})
    assert a3.status_code == 200
    assert len(a3.json()["items"]) == 2
    rem = client.delete("/api/cart/items/D0001", headers=headers)
    assert rem.status_code == 200
    assert len(rem.json()["items"]) == 1

    # Clear cart retains cart row, resets restaurant_id=None, bumps version
    clr = client.delete("/api/cart", headers=headers)
    assert clr.status_code == 200
    assert clr.json()["items"] == []
    assert clr.json()["restaurant_id"] is None
    assert clr.json()["cart_id"] == b0["cart_id"]
    assert clr.json()["version"] > rem.json()["version"]


def test_quantity_and_client_price_tampering_rejected(client: TestClient) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 0}).status_code == 422
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": -2}).status_code == 422
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 51}).status_code == 422
    # Client-supplied price rejected via extra="forbid"
    tamper = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1, "unit_price_inr": 1},
    )
    assert tamper.status_code == 422


def test_single_restaurant_rule_and_replace_cart(client: TestClient, db_session: Session) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    other_blr = db_session.scalar(select(Dish).where(Dish.restaurant_id == "R007"))
    assert other_blr is not None

    assert client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    conflict = client.post("/api/cart/items", headers=headers, json={"dish_id": other_blr.id, "quantity": 1})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CART_RESTAURANT_CONFLICT"

    replaced = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": other_blr.id, "quantity": 1, "replace_cart": True},
    )
    assert replaced.status_code == 200
    assert replaced.json()["restaurant_id"] == "R007"
    assert len(replaced.json()["items"]) == 1
    assert replaced.json()["items"][0]["dish_id"] == other_blr.id


def test_pricing_tax_rounding_and_configurable_fees(client: TestClient, monkeypatch) -> None:
    # Half-up rounding unit check: 5% GST (500 bps) on ₹101 = 5.05 -> 5; on ₹110 = 5.50 -> 6
    assert calculate_tax_inr(101, 500) == 5
    assert calculate_tax_inr(110, 500) == 6
    assert calculate_tax_inr(343, 0) == 0

    monkeypatch.setenv("DELIVERY_FEE_INR", "40")
    monkeypatch.setenv("TAX_RATE_BPS", "500")
    get_settings.cache_clear()
    try:
        headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
        resp = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
        assert resp.status_code == 200
        body = resp.json()
        assert body["subtotal_inr"] == 343
        assert body["delivery_fee_inr"] == 40
        assert body["tax_inr"] == calculate_tax_inr(343, 500)
        assert body["grand_total_inr"] == 343 + 40 + body["tax_inr"]
    finally:
        get_settings.cache_clear()


def test_live_price_drift_preserves_untouched_snapshots_and_get_is_non_mutating(
    client: TestClient,
    db_session: Session,
) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    d1 = db_session.get(Dish, "D0001")
    assert d1 is not None
    orig_price = d1.price_inr

    try:
        add_d1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
        assert add_d1.status_code == 200
        v_before = add_d1.json()["version"]

        # Simulate upstream price change for D0001 in test DB
        d1.price_inr = orig_price + 50
        db_session.commit()

        # GET /api/cart reports live price + delta WITHOUT mutating snapshot or version
        g1 = client.get("/api/cart", headers=headers).json()
        assert g1["version"] == v_before
        assert g1["price_changed"] is True
        assert g1["items"][0]["unit_price_inr"] == orig_price + 50
        assert g1["items"][0]["previous_unit_price_inr"] == orig_price
        assert g1["price_deltas"][0]["previous_unit_price_inr"] == orig_price
        assert g1["price_deltas"][0]["current_unit_price_inr"] == orig_price + 50

        # Adding unrelated item D0005 must NOT silently reprice untouched D0001
        add_d5 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1}).json()
        assert add_d5["price_changed"] is True
        assert len(add_d5["price_deltas"]) == 1
        assert add_d5["price_deltas"][0]["dish_id"] == "D0001"

        # Explicitly updating D0001 refreshes ONLY D0001's snapshot, clearing drift
        upd_d1 = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 2}).json()
        assert upd_d1["price_changed"] is False
        assert upd_d1["price_deltas"] == []
    finally:
        d1.price_inr = orig_price
        db_session.commit()


def test_closed_restaurants_and_city_mismatch_blocked(client: TestClient, db_session: Session) -> None:
    # All 9 explicitly closed restaurants must reject add_to_cart
    for rid in CLOSED_RESTAURANT_IDS:
        dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == rid))
        assert dish is not None
        headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
        resp = client.post("/api/cart/items", headers=headers, json={"dish_id": dish.id, "quantity": 1})
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Cross-city dish rejected (R004 is Hyderabad, user is Bengaluru)
    blr_headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    cross = client.post("/api/cart/items", headers=blr_headers, json={"dish_id": "D0076", "quantity": 1})
    assert cross.status_code == 409
    assert cross.json()["error"]["code"] == "CITY_MISMATCH"


def test_diet_allergen_fish_empty_and_uncertain_enforcement(client: TestClient, db_session: Session) -> None:
    # veg rejects nonveg dish D0002 (Chettinad Chicken)
    veg_h = _eval_headers(client, diet="veg", city="Bengaluru")
    bad_veg = client.post("/api/cart/items", headers=veg_h, json={"dish_id": "D0002", "quantity": 1})
    assert bad_veg.status_code == 422
    assert bad_veg.json()["error"]["code"] == "DIET_VIOLATION"

    # jain rejects non-jain veg dish D0001
    jain_h = _eval_headers(client, diet="jain", city="Bengaluru")
    bad_jain = client.post("/api/cart/items", headers=jain_h, json={"dish_id": "D0001", "quantity": 1})
    assert bad_jain.status_code == 422
    assert bad_jain.json()["error"]["code"] == "DIET_VIOLATION"

    # Empty allergen metadata carries warning on D0001
    ok_empty = client.post("/api/cart/items", headers=veg_h, json={"dish_id": "D0001", "quantity": 1})
    assert ok_empty.status_code == 200
    assert any("not verified allergen-free" in w.lower() for w in ok_empty.json()["warnings"])

    # Declared allergen blocked even with acknowledge_uncertain_allergen=true (D0003 has gluten + tree_nut)
    nut_h = _eval_headers(client, diet="veg", allergens=["tree nuts"], city="Bengaluru")
    bad_nut = client.post(
        "/api/cart/items",
        headers=nut_h,
        json={"dish_id": "D0003", "quantity": 1, "acknowledge_uncertain_allergen": True},
    )
    assert bad_nut.status_code == 422
    assert bad_nut.json()["error"]["code"] == "ALLERGEN_VIOLATION"

    # Fish-name hazard D0352 ('Fish Fry', allergens: []) hard-blocked even with ack=true
    from app.db.models import Restaurant

    d352 = db_session.get(Dish, "D0352")
    assert d352 is not None
    r_fish = db_session.get(Restaurant, d352.restaurant_id)
    assert r_fish is not None
    fish_h = _eval_headers(client, diet="nonveg", allergens=["fish"], city=r_fish.city)
    bad_fish = client.post(
        "/api/cart/items",
        headers=fish_h,
        json={"dish_id": "D0352", "quantity": 1, "acknowledge_uncertain_allergen": True},
    )
    assert bad_fish.status_code == 422
    assert bad_fish.json()["error"]["code"] == "ALLERGEN_VIOLATION"

    # Uncertain allergen D0106 (Bhel Puri, R005 Pune) requires ack for gluten-allergic user
    gluten_h = _eval_headers(client, diet="veg", allergens=["gluten"], city="Pune")
    no_ack = client.post("/api/cart/items", headers=gluten_h, json={"dish_id": "D0106", "quantity": 1})
    assert no_ack.status_code == 422
    assert no_ack.json()["error"]["code"] == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"

    with_ack = client.post(
        "/api/cart/items",
        headers=gluten_h,
        json={"dish_id": "D0106", "quantity": 1, "acknowledge_uncertain_allergen": True},
    )
    assert with_ack.status_code == 200


def test_user_isolation_and_revoked_token_rejected(client: TestClient) -> None:
    assert client.get("/api/cart").status_code == 401
    h_a = _eval_headers(client, diet="nonveg", city="Bengaluru")
    h_b = _eval_headers(client, diet="nonveg", city="Bengaluru")

    assert client.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 2}).status_code == 200
    assert client.get("/api/cart", headers=h_b).json()["items"] == []

    # Revoked token rejected
    assert client.post("/api/auth/logout", headers=h_a).status_code == 200
    assert client.get("/api/cart", headers=h_a).status_code == 401


def test_stale_version_conflict_and_confirmation_invalidation(client: TestClient, db_session: Session) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Hyderabad", budget=5000)
    add1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0076", "quantity": 10}).json()
    cart_id = uuid.UUID(add1["cart_id"])
    version = add1["version"]
    prof = client.get("/api/profile", headers=headers).json()
    user_id = uuid.UUID(prof["user_id"])

    # Stale expected_version rejected with 409 CART_VERSION_CONFLICT
    stale = client.patch(
        "/api/cart/items/D0076",
        headers=headers,
        json={"quantity": 11, "expected_version": version - 1},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CART_VERSION_CONFLICT"

    # Insert PENDING OrderConfirmation + linked HighValueApproval
    now = datetime.now(UTC)
    conf = OrderConfirmation(
        token_hash="d" * 64,
        user_id=user_id,
        cart_id=cart_id,
        cart_version=version,
        restaurant_id="R004",
        subtotal_inr=3430,
        delivery_fee_inr=0,
        tax_inr=0,
        grand_total_inr=3430,
        eta_minutes=45,
        location_source="city_centroid_fallback",
        requires_high_value_approval=True,
        status=ConfirmationStatus.PENDING,
        expires_at=now + timedelta(minutes=10),
    )
    db_session.add(conf)
    db_session.flush()
    hv = HighValueApproval(
        approval_token_hash="e" * 64,
        user_id=user_id,
        confirmation_id=conf.id,
        cart_version=version,
        approved_total_inr=3430,
        status=ConfirmationStatus.PENDING,
        expires_at=now + timedelta(minutes=10),
    )
    db_session.add(hv)
    db_session.commit()

    # Mutate cart with matching expected_version -> bumps version & invalidates BOTH rows
    mut = client.patch(
        "/api/cart/items/D0076",
        headers=headers,
        json={"quantity": 9, "expected_version": version},
    )
    assert mut.status_code == 200
    assert mut.json()["version"] == version + 1

    db_session.expire_all()
    assert db_session.get(OrderConfirmation, conf.id).status == ConfirmationStatus.INVALIDATED
    assert db_session.get(HighValueApproval, hv.id).status == ConfirmationStatus.INVALIDATED


def test_concurrent_cart_adds_do_not_lose_updates(client: TestClient, test_engine) -> None:
    headers = _eval_headers(client, diet="nonveg", city="Bengaluru")
    user_id = uuid.UUID(client.get("/api/profile", headers=headers).json()["user_id"])
    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _worker() -> int:
        with SessionLocal() as sess:
            u = sess.get(User, user_id)
            assert u is not None
            snap = add_item_to_cart(sess, u, AddCartItemRequest(dish_id="D0001", quantity=2))
            return snap.version

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_worker), pool.submit(_worker)]
        versions = [f.result() for f in futures]

    assert len(set(versions)) == 2  # Distinct sequential versions
    final_cart = client.get("/api/cart", headers=headers).json()
    assert final_cart["items"][0]["quantity"] == 4
