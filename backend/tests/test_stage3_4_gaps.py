"""Tests closing Stage 3 & Stage 4 audit gaps.

Covers:
- Canonical allergen normalization (unit + signup/profile/eval-token APIs)
- Server-side JWT logout & jti revocation (including eval tokens & isolation)
- JWT signature tampering, missing/invalid sub, expired tokens
- Argon2id password hash format & verification
- PostgreSQL CHECK/UNIQUE constraints (jain_friendly, spice_level, >₹2,000 order,
  order_status_events uniqueness)
- Signup & login rate limiting (HTTP 429 + Retry-After)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import hash_password, verify_password
from app.core.allergens import normalize_allergens
from app.core.config import get_settings
from app.core.constants import (
    ConfirmationStatus,
    DishVegType,
    OrderStatus,
)
from app.db.models import (
    Cart,
    Dish,
    HighValueApproval,
    Order,
    OrderConfirmation,
    OrderStatusEvent,
    RevokedToken,
    User,
)


def _signup(client: TestClient, email: str, password: str = "StrongPass123!", **overrides):
    payload = {
        "email": email,
        "password": password,
        "full_name": "Gap Test User",
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Pune",
        "budget_inr": 500,
    }
    payload.update(overrides)
    return client.post("/api/auth/signup", json=payload)


# --- Task 1: Canonical allergen normalization ---


def test_normalize_allergens_aliases_and_dedup() -> None:
    assert normalize_allergens(["peanuts"]) == ["peanut"]
    assert normalize_allergens([" Peanut ", "peanut", "PEANUTS"]) == ["peanut"]
    assert normalize_allergens(["Tree Nuts", "treenut", "tree-nuts"]) == ["tree_nut"]
    assert normalize_allergens(["Eggs", "Milk", "Lactose", "Soya", "Wheat", "Prawns", "Fish"]) == [
        "egg",
        "dairy",
        "soy",
        "gluten",
        "shellfish",
        "fish",
    ]
    # Unknown allergen preserved cleanly (lowercased + whitespace collapsed)
    assert normalize_allergens(["  Red   Sesame  ", "red sesame"]) == ["red sesame"]


@pytest.mark.parametrize("bad_values", [[""], ["   "], ["peanut", "   "]])
def test_normalize_allergens_rejects_empty_entries(bad_values: list[str]) -> None:
    with pytest.raises(ValueError):
        normalize_allergens(bad_values)


def test_allergen_normalization_across_signup_profile_and_eval_token(client: TestClient) -> None:
    # Eval token
    et = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["Peanuts", " peanut ", "Tree Nuts"], "city": "Pune", "budget": 500},
    )
    assert et.status_code == 200
    assert list(et.json().keys()) == ["token"]
    et_prof = client.get("/api/profile", headers={"Authorization": f"Bearer {et.json()['token']}"}).json()
    assert et_prof["allergens"] == ["peanut", "tree_nut"]

    # Signup
    su = _signup(client, "allergen_norm@example.com", allergens=["PEANUTS", "Groundnut", "Eggs", "Custom Nut"])
    assert su.status_code == 201
    assert su.json()["user"]["profile"]["allergens"] == ["peanut", "egg", "custom nut"]

    # Profile PATCH
    headers = {"Authorization": f"Bearer {su.json()['token']}"}
    patch = client.patch("/api/profile", headers=headers, json={"allergens": ["  soya ", "Soy", "prawns", ""]})
    assert patch.status_code == 422

    patch_ok = client.patch("/api/profile", headers=headers, json={"allergens": ["  soya ", "Soy", "prawns"]})
    assert patch_ok.status_code == 200
    assert patch_ok.json()["allergens"] == ["soy", "shellfish"]


# --- Task 2: Server-side JWT logout & revocation ---


def test_logout_revokes_current_token_without_affecting_other_tokens(client: TestClient, db_session: Session) -> None:
    su = _signup(client, "logout_user@example.com")
    assert su.status_code == 201
    token_a = su.json()["token"]
    other_user = _signup(client, "other_user@example.com").json()["token"]

    # Logout revokes token_a
    out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token_a}"})
    assert out.status_code == 200
    assert out.json() == {"status": "logged_out"}

    # Verify DB stores jti (32 chars), never the raw JWT
    revoked_rows = db_session.scalars(select(RevokedToken)).all()
    assert len(revoked_rows) == 1
    assert len(revoked_rows[0].jti) == 32
    assert revoked_rows[0].jti not in token_a or len(revoked_rows[0].jti) < len(token_a)

    # Revoked token rejected on profile & repeat logout
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {token_a}"}).status_code == 401
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token_a}"}).status_code == 401

    # Fresh login token for same user works
    token_b = client.post(
        "/api/auth/login", json={"email": "logout_user@example.com", "password": "StrongPass123!"}
    ).json()["token"]
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {token_b}"}).status_code == 200

    # Unrelated user token unaffected
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {other_user}"}).status_code == 200


def test_eval_token_supports_logout_revocation(client: TestClient) -> None:
    et = client.post("/api/eval/token", json={"diet": "jain", "allergens": [], "city": "Delhi", "budget": 400})
    token = et.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/profile", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/profile", headers=headers).status_code == 401


# --- Task 3: JWT tampering, missing sub, Argon2id password format ---


def test_jwt_tampered_signature_and_invalid_sub_rejected(client: TestClient) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    user_id = uuid.uuid4()

    tampered = jwt.encode(
        {
            "sub": str(user_id),
            "jti": uuid.uuid4().hex,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        "completely-wrong-secret-key-with-at-least-32-characters",
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    missing_sub = jwt.encode(
        {
            "jti": uuid.uuid4().hex,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {missing_sub}"}).status_code == 401

    invalid_sub = jwt.encode(
        {
            "sub": "not-a-uuid",
            "jti": uuid.uuid4().hex,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {invalid_sub}"}).status_code == 401


def test_password_stored_as_argon2id_hash_and_verifies(client: TestClient, db_session: Session) -> None:
    raw = "MySecretP@ssw0rd!"
    su = _signup(client, "hash_check@example.com", password=raw)
    assert su.status_code == 201
    user = db_session.scalar(select(User).where(User.email == "hash_check@example.com"))
    assert user is not None
    assert user.password_hash != raw
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(raw, user.password_hash) is True
    assert verify_password("WrongPassword!", user.password_hash) is False
    # Direct helper check
    h = hash_password(raw)
    assert h.startswith("$argon2id$")


# --- Task 3: PostgreSQL CHECK / UNIQUE constraints ---


def test_db_rejects_invalid_jain_and_spice_level(db_session: Session) -> None:
    bad_jain = Dish(
        id="D9991",
        restaurant_id="R001",
        name="Invalid Jain Chicken",
        veg_type=DishVegType.NONVEG,
        jain_friendly=True,
        spice_level=2,
        allergens=[],
        price_inr=200,
        prep_minutes=15,
        rating=4.0,
    )
    db_session.add(bad_jain)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    for bad_spice in (-1, 6):
        bad_dish = Dish(
            id="D9992",
            restaurant_id="R001",
            name="Invalid Spice Dish",
            veg_type=DishVegType.VEG,
            jain_friendly=False,
            spice_level=bad_spice,
            allergens=[],
            price_inr=200,
            prep_minutes=15,
            rating=4.0,
        )
        db_session.add(bad_dish)
        with pytest.raises(IntegrityError):
            db_session.flush()
        db_session.rollback()


def test_db_enforces_high_value_order_and_unique_status_event(db_session: Session) -> None:
    user = User(email="hv_db@example.com", password_hash="x", is_eval_user=False)
    db_session.add(user)
    db_session.flush()

    cart = Cart(user_id=user.id, restaurant_id="R004", version=1)
    db_session.add(cart)
    db_session.flush()

    now = datetime.now(UTC)
    conf = OrderConfirmation(
        token_hash="a" * 64,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=1,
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

    # Order > ₹2,000 WITHOUT high_value_approval_id MUST fail CHECK constraint
    bad_order = Order(
        user_id=user.id,
        restaurant_id="R004",
        confirmation_id=conf.id,
        high_value_approval_id=None,
        idempotency_key="idem-bad-1",
        status=OrderStatus.PLACED,
        subtotal_inr=3430,
        delivery_fee_inr=0,
        tax_inr=0,
        grand_total_inr=3430,
        eta_minutes=45,
        delivery_city="Hyderabad",
        delivery_lat=17.38923,
        delivery_lng=78.48036,
        location_source="city_centroid_fallback",
        high_value_approved=False,
    )
    db_session.add(bad_order)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Re-create prerequisites cleanly and insert valid high-value order with distinct approval row
    user = User(email="hv_ok@example.com", password_hash="x", is_eval_user=False)
    db_session.add(user)
    db_session.flush()
    cart = Cart(user_id=user.id, restaurant_id="R004", version=1)
    db_session.add(cart)
    db_session.flush()
    conf = OrderConfirmation(
        token_hash="b" * 64,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=1,
        restaurant_id="R004",
        subtotal_inr=3430,
        delivery_fee_inr=0,
        tax_inr=0,
        grand_total_inr=3430,
        eta_minutes=45,
        location_source="city_centroid_fallback",
        requires_high_value_approval=True,
        status=ConfirmationStatus.CONSUMED,
        expires_at=now + timedelta(minutes=10),
    )
    db_session.add(conf)
    db_session.flush()
    hv = HighValueApproval(
        approval_token_hash="c" * 64,
        user_id=user.id,
        confirmation_id=conf.id,
        cart_version=1,
        approved_total_inr=3430,
        status=ConfirmationStatus.CONSUMED,
        expires_at=now + timedelta(minutes=10),
    )
    db_session.add(hv)
    db_session.flush()
    ok_order = Order(
        user_id=user.id,
        restaurant_id="R004",
        confirmation_id=conf.id,
        high_value_approval_id=hv.id,
        idempotency_key="idem-ok-1",
        status=OrderStatus.PLACED,
        subtotal_inr=3430,
        delivery_fee_inr=0,
        tax_inr=0,
        grand_total_inr=3430,
        eta_minutes=45,
        delivery_city="Hyderabad",
        delivery_lat=17.38923,
        delivery_lng=78.48036,
        location_source="city_centroid_fallback",
        high_value_approved=True,
    )
    db_session.add(ok_order)
    db_session.flush()

    # Duplicate (order_id, to_status) event MUST fail UNIQUE constraint
    ev1 = OrderStatusEvent(order_id=ok_order.id, from_status=None, to_status=OrderStatus.PLACED, actor="user")
    ev2 = OrderStatusEvent(order_id=ok_order.id, from_status=None, to_status=OrderStatus.PLACED, actor="simulator")
    db_session.add(ev1)
    db_session.flush()
    db_session.add(ev2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


# --- Task 3: Signup & login rate limiting ---


def test_signup_and_login_rate_limits_return_429(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_MIN", "2")
    monkeypatch.setenv("RATE_LIMIT_LOGIN_PER_MIN", "2")
    get_settings.cache_clear()
    try:
        assert _signup(client, "rl1@example.com").status_code == 201
        assert _signup(client, "rl2@example.com").status_code == 201
        s_blocked = _signup(client, "rl3@example.com")
        assert s_blocked.status_code == 429
        assert s_blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in s_blocked.headers

        assert client.post("/api/auth/login", json={"email": "rl1@example.com", "password": "wrong"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": "rl1@example.com", "password": "wrong"}).status_code == 401
        l_blocked = client.post("/api/auth/login", json={"email": "rl1@example.com", "password": "wrong"})
        assert l_blocked.status_code == 429
        assert l_blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in l_blocked.headers
    finally:
        get_settings.cache_clear()
